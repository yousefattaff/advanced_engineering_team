#!/usr/bin/env python
"""CLI entry point for the Advanced Engineering Team CrewAI pipeline."""

from __future__ import annotations

import argparse
import sys
import warnings
from dataclasses import asdict
from pathlib import Path

warnings.filterwarnings("ignore", category=SyntaxWarning, module="pysbd")

from .crew import build_crew  # noqa: E402
from .llm import get_all_agent_models, load_env, validate_environment  # noqa: E402
from .observability import RunTracer, configure_langfuse  # noqa: E402
from .postprocess import (  # noqa: E402
    clean_output_files,
    normalize_module_name,
    run_generated_tests,
    validate_class_name,
    verify_generated_artifacts,
    write_run_report,
)
from .tools import check_docker_available  # noqa: E402

DEFAULT_REQUIREMENTS = (
    "A simple account management system for a trading simulation platform.\n"
    "The system should allow users to create an account, deposit funds, and withdraw funds.\n"
    "The system should allow users to record that they have bought or sold shares, "
    "providing a quantity.\n"
    "The system should calculate the total value of the user's portfolio, and the profit or "
    "loss from the initial deposit.\n"
    "The system should be able to report the holdings of the user at any point in time.\n"
    "The system should be able to report the profit or loss of the user at any point in time.\n"
    "The system should be able to list the transactions that the user has made over time.\n"
    "The system should prevent the user from withdrawing funds that would leave them with a "
    "negative balance, or from buying more shares than they can afford, or selling shares "
    "that they don't have.\n"
    "The system has access to a function get_share_price(symbol) which returns the current "
    "price of a share, and includes a test implementation that returns fixed prices for "
    "AAPL, TSLA, GOOGL."
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Advanced Engineering Team — multi-agent software development",
    )
    parser.add_argument(
        "--requirements",
        "-r",
        type=str,
        default=None,
        help="Custom requirements. If omitted, reads stdin (when piped) or uses default spec.",
    )
    parser.add_argument(
        "--module",
        "-m",
        type=str,
        default="accounts.py",
        help="Output Python module filename (default: accounts.py)",
    )
    parser.add_argument(
        "--class-name",
        "-c",
        type=str,
        default="Account",
        help="Primary class name (default: Account)",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=str,
        default="output",
        help="Target directory for generated artifacts (default: output)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate environment variables, configured models, and Docker daemon status.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print resolved inputs, target paths, and models without calling LLMs.",
    )
    parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Execute the generated unittest suite locally after AST verification.",
    )
    return parser.parse_args(argv)


def _run_preflight_check() -> int:
    errors = validate_environment()
    docker_ok, docker_info = check_docker_available()

    print("Preflight Check — Advanced Engineering Team")
    print("-" * 52)
    if errors:
        print("Environment : FAIL")
        for err in errors:
            print(f"  - {err}")
    else:
        print("Environment : OK")
        for role, model in get_all_agent_models().items():
            print(f"  - {role}: {model}")

    docker_status = f"OK ({docker_info})" if docker_ok else f"UNAVAILABLE ({docker_info})"
    print(f"Docker      : {docker_status}")
    return 1 if errors else 0


def _run_dry_run(
    inputs: dict[str, str], output_dir: Path, module_stem: str, module_name: str
) -> int:
    errors = validate_environment()
    print("Dry Run — Advanced Engineering Team (no LLM calls)")
    print("-" * 52)
    print(f"Module      : {module_name} (stem: {module_stem})")
    print(f"Class       : {inputs['class_name']}")
    print(f"Output dir  : {output_dir}")
    print("Targets     :")
    print(f"  - {output_dir / f'{module_stem}_design.md'}")
    print(f"  - {output_dir / module_name}")
    print(f"  - {output_dir / 'app.py'}")
    print(f"  - {output_dir / f'test_{module_name}'}")
    req_preview = inputs["requirements"][:120]
    suffix = "..." if len(inputs["requirements"]) > 120 else ""
    print(f"Requirements: {req_preview}{suffix}")
    if not errors:
        print("Models      :")
        for role, model in get_all_agent_models().items():
            print(f"  - {role}: {model}")
    else:
        print("Models      : (incomplete env configuration)")
        for err in errors:
            print(f"  - {err}")
    return 0


def run(argv: list[str] | None = None) -> int:
    load_env()
    args = parse_args(argv)

    try:
        module_name, module_stem = normalize_module_name(args.module)
        class_name = validate_class_name(args.class_name)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.check:
        return _run_preflight_check()

    requirements = args.requirements
    if not requirements and not sys.stdin.isatty():
        requirements = sys.stdin.read().strip()
    if not requirements:
        requirements = DEFAULT_REQUIREMENTS

    output_dir = Path(args.output_dir)
    inputs = {
        "requirements": requirements.strip(),
        "module_name": module_name,
        "module_stem": module_stem,
        "class_name": class_name,
        "output_dir": str(output_dir),
    }

    if args.dry_run:
        return _run_dry_run(inputs, output_dir, module_stem, module_name)

    errors = validate_environment()
    if errors:
        print("Configuration error:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)
    langfuse_enabled = configure_langfuse()
    tracer = RunTracer(langfuse_enabled=langfuse_enabled)

    print(f"\n{'=' * 60}")
    print("  Advanced Engineering Team")
    print(f"  Module: {module_name}  |  Class: {class_name}  |  Output: {output_dir}")
    print(f"{'=' * 60}\n")

    try:
        crew_instance = build_crew(output_dir=str(output_dir), tracer=tracer)
        crew_instance.kickoff(inputs=inputs)
    except Exception as exc:
        print(f"\nError running crew: {exc}", file=sys.stderr)
        return 1

    cleaned = clean_output_files(output_dir, module_name)
    checks = verify_generated_artifacts(output_dir, module_name)

    tests_passed: bool | None = None
    test_output = ""
    if args.run_tests:
        tests_passed, test_output = run_generated_tests(output_dir, module_name)

    report = {
        "module_name": module_name,
        "class_name": class_name,
        "output_dir": str(output_dir),
        "cleaned_files": cleaned,
        "artifacts": [asdict(c) for c in checks],
        "tests_passed": tests_passed,
        "test_output": test_output,
        "trace": tracer.to_dict(),
    }
    report_path = write_run_report(output_dir, report)

    print("\nArtifact Verification:")
    for chk in checks:
        status = "OK" if chk.syntax_ok else f"FAIL ({chk.error})"
        print(f"  - {chk.path}: {status}")
    if args.run_tests:
        print(f"Generated Unit Tests: {'PASSED' if tests_passed else 'FAILED'}")
    print(f"Run Report          : {report_path}")

    all_syntax_ok = all(chk.syntax_ok for chk in checks)
    if not all_syntax_ok or (args.run_tests and not tests_passed):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
