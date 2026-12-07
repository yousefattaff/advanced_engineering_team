"""Post-processing, input normalization, AST verification, and run reports."""

from __future__ import annotations

import ast
import json
import keyword
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_THINK_BLOCK_RE = re.compile(r"(?s)<think>.*?</think>")
_FENCE_OPEN_RE = re.compile(r"^```([A-Za-z0-9_-]*)\s*$")


@dataclass(frozen=True)
class ArtifactCheck:
    """Syntax and existence verification result for one generated Python artifact."""

    path: str
    exists: bool
    syntax_ok: bool
    error: str | None = None


def normalize_module_name(raw: str) -> tuple[str, str]:
    """Validate a module name and return `(filename.py, module_stem)`."""
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Module name cannot be empty.")
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise ValueError(f"Module name must not contain path separators or '..': {raw!r}")

    stem = cleaned[:-3] if cleaned.endswith(".py") else cleaned
    if not stem.isidentifier() or keyword.iskeyword(stem):
        raise ValueError(f"Module stem must be a valid Python identifier: {stem!r}")
    return f"{stem}.py", stem


def validate_class_name(raw: str) -> str:
    """Validate that a target class name is a valid, non-keyword Python identifier."""
    cleaned = raw.strip()
    if not cleaned or not cleaned.isidentifier() or keyword.iskeyword(cleaned):
        raise ValueError(f"Class name must be a valid Python identifier: {raw!r}")
    return cleaned


def _parse_fenced_blocks(text: str) -> list[tuple[str, str]]:
    """Extract `(language_tag, code_body)` pairs from fenced blocks (handles unclosed fences)."""
    blocks: list[tuple[str, str]] = []
    in_block = False
    lang = ""
    current: list[str] = []

    for line in text.splitlines():
        stripped = line.strip()
        if not in_block:
            match = _FENCE_OPEN_RE.match(stripped)
            if match:
                in_block = True
                lang = match.group(1).lower()
                current = []
        else:
            if stripped == "```":
                blocks.append((lang, "\n".join(current).strip()))
                in_block = False
                lang = ""
                current = []
            else:
                current.append(line)

    if in_block and current:
        blocks.append((lang, "\n".join(current).strip()))

    return [(tag, body) for tag, body in blocks if body]


def _find_valid_python(lines: list[str]) -> str:
    """Return the longest syntactically valid Python prefix from `lines`."""
    for idx in range(len(lines), 0, -1):
        candidate = "\n".join(lines[:idx]).strip()
        if not candidate:
            continue
        try:
            ast.parse(candidate)
            return candidate
        except SyntaxError:
            continue
    return "\n".join(lines).strip()


def extract_python_code(text: str) -> str:
    """Strip `<think>` tags and extract Python code from fenced blocks or prose."""
    cleaned = _THINK_BLOCK_RE.sub("", text).strip()
    if not cleaned:
        return ""

    blocks = _parse_fenced_blocks(cleaned)
    if blocks:
        python_blocks = [body for tag, body in blocks if tag in {"python", "py"}]
        if python_blocks:
            return max(python_blocks, key=len)

        non_doc_blocks = [body for tag, body in blocks if tag not in {"markdown", "md", "text"}]
        if non_doc_blocks:
            return max(non_doc_blocks, key=len)

        return max((body for _, body in blocks), key=len)

    lines = [line for line in cleaned.splitlines() if not line.strip().startswith("```")]
    code_lines: list[str] = []
    seen_code = False
    for line in lines:
        if re.match(r"^(import |from |def |class |@)", line):
            seen_code = True
        if seen_code:
            code_lines.append(line)

    if code_lines:
        return _find_valid_python(code_lines)

    return "\n".join(lines).strip()


def expected_python_files(output_dir: Path, module_name: str) -> list[Path]:
    """Return the three expected Python output paths for a run."""
    return [
        output_dir / module_name,
        output_dir / "app.py",
        output_dir / f"test_{module_name}",
    ]


def clean_output_files(output_dir: Path, module_name: str) -> list[str]:
    """Strip LLM prose/markdown fences from generated `.py` artifacts in UTF-8."""
    cleaned_paths: list[str] = []
    for path in expected_python_files(output_dir, module_name):
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8")
        extracted = extract_python_code(raw)
        if extracted and extracted != raw:
            path.write_text(extracted + "\n", encoding="utf-8")
            cleaned_paths.append(str(path))
    return cleaned_paths


def verify_generated_artifacts(output_dir: Path, module_name: str) -> list[ArtifactCheck]:
    """Verify existence and Python AST syntax of every expected `.py` output file."""
    checks: list[ArtifactCheck] = []
    for path in expected_python_files(output_dir, module_name):
        if not path.exists():
            checks.append(
                ArtifactCheck(path=str(path), exists=False, syntax_ok=False, error="File missing")
            )
            continue
        source = path.read_text(encoding="utf-8")
        if not source.strip():
            checks.append(
                ArtifactCheck(path=str(path), exists=True, syntax_ok=False, error="File is empty")
            )
            continue
        try:
            ast.parse(source, filename=str(path))
            checks.append(ArtifactCheck(path=str(path), exists=True, syntax_ok=True))
        except SyntaxError as exc:
            checks.append(
                ArtifactCheck(
                    path=str(path),
                    exists=True,
                    syntax_ok=False,
                    error=f"Line {exc.lineno}: {exc.msg}",
                )
            )
    return checks


def run_generated_tests(
    output_dir: Path,
    module_name: str,
    timeout: int = 30,
) -> tuple[bool, str]:
    """Execute the generated `unittest` file inside `output_dir`."""
    test_pattern = f"test_{module_name}"
    env = {**os.environ, "PYTHONPATH": str(output_dir.resolve())}
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                str(output_dir),
                "-p",
                test_pattern,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        output = "\n".join(
            part.strip() for part in (result.stdout, result.stderr) if part and part.strip()
        )
        return result.returncode == 0, output or "(No output)"
    except subprocess.TimeoutExpired:
        return False, f"Generated unit tests timed out after {timeout}s"


def write_run_report(output_dir: Path, report: dict[str, Any]) -> Path:
    """Persist structured run telemetry and verification status to `run_report.json`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "run_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report_path
