"""Hardened sandboxed Docker code execution tool for CrewAI agents."""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import tempfile
import uuid

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

_PIP_SPEC_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?([<>=!~]=?[A-Za-z0-9._*+-]+)?$"
)


def validate_pip_packages(libraries: str) -> list[str]:
    """Validate comma-separated pip package specs against shell injection and flags."""
    if not libraries or not libraries.strip():
        return []
    packages: list[str] = []
    for raw in libraries.split(","):
        spec = raw.strip()
        if not spec:
            continue
        if not _PIP_SPEC_RE.match(spec):
            raise ValueError(f"Invalid package specification: {spec!r}")
        packages.append(spec)
    return packages


def check_docker_available(timeout: int = 5) -> tuple[bool, str]:
    """Return `(is_running, server_version_or_reason)` for the local Docker daemon."""
    try:
        result = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode == 0:
            version = result.stdout.strip() or "available"
            return True, version
        reason = result.stderr.strip() or result.stdout.strip() or "Docker daemon is not running"
        return False, reason
    except FileNotFoundError:
        return False, "Docker CLI not found in PATH"
    except subprocess.TimeoutExpired:
        return False, f"Docker health check timed out after {timeout}s"
    except Exception as exc:
        return False, str(exc)


class DockerExecutorInput(BaseModel):
    """Input schema for Docker code execution."""

    code: str = Field(
        ...,
        description="Python 3 code to execute. Print any final results or test summaries.",
    )
    libraries: str = Field(
        default="",
        description="Comma-separated pip packages to install, e.g. 'requests,pydantic>=2.0'.",
    )


class DockerCodeExecutor(BaseTool):
    """Execute Python code inside an isolated, resource-capped Docker container."""

    name: str = "Docker Code Executor"
    description: str = (
        "Executes Python code inside an isolated Docker container and returns the output. "
        "Use this to test and validate Python code."
    )
    args_schema: type[BaseModel] = DockerExecutorInput

    workspace_dir: str | None = None
    base_image: str = "python:3.12-slim"
    memory_limit: str = "256m"
    cpu_limit: str = "1"
    pids_limit: int = 64
    run_timeout: int = 60
    build_timeout: int = 120
    max_output_chars: int = 8000

    def _build_run_cmd(
        self,
        image: str,
        script_dir: str,
        script_name: str,
        *,
        mount_script: bool,
    ) -> list[str]:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            f"--memory={self.memory_limit}",
            f"--cpus={self.cpu_limit}",
            f"--pids-limit={self.pids_limit}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
        ]
        if self.workspace_dir and os.path.isdir(self.workspace_dir):
            abs_ws = os.path.abspath(self.workspace_dir)
            cmd.extend(["-v", f"{abs_ws}:/workspace:ro", "-e", "PYTHONPATH=/workspace"])

        if mount_script:
            abs_script_dir = os.path.abspath(script_dir)
            cmd.extend(
                ["-v", f"{abs_script_dir}:/work:ro", image, "python", f"/work/{script_name}"]
            )
        else:
            cmd.append(image)
        return cmd

    def _format_output(self, result: subprocess.CompletedProcess[str]) -> str:
        parts: list[str] = []
        if result.returncode != 0:
            parts.append(f"Exit code: {result.returncode}")
        if result.stdout and result.stdout.strip():
            parts.append(result.stdout.strip())
        if result.stderr and result.stderr.strip():
            parts.append(f"(Stderr: {result.stderr.strip()})")
        combined = "\n".join(parts) if parts else "(No output)"
        if len(combined) > self.max_output_chars:
            return combined[: self.max_output_chars] + "\n... [truncated]"
        return combined

    def _run(self, code: str, libraries: str = "") -> str:
        try:
            pkgs = validate_pip_packages(libraries)
        except ValueError as exc:
            return f"Error: {exc}"

        image_tag: str | None = None
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                script_name = "script.py"
                script_path = os.path.join(tmpdir, script_name)
                with open(script_path, "w", encoding="utf-8") as handle:
                    handle.write(code)

                if not pkgs:
                    cmd = self._build_run_cmd(
                        self.base_image,
                        tmpdir,
                        script_name,
                        mount_script=True,
                    )
                    run_result = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=self.run_timeout,
                    )
                    return self._format_output(run_result)

                image_tag = f"crew-exec-{uuid.uuid4().hex[:12]}"
                pkg_args = " ".join(pkgs)
                dockerfile = "\n".join(
                    [
                        f"FROM {self.base_image}",
                        f"RUN pip install --no-cache-dir {pkg_args}",
                        "COPY script.py /script.py",
                        'CMD ["python", "/script.py"]',
                    ]
                )
                with open(os.path.join(tmpdir, "Dockerfile"), "w", encoding="utf-8") as handle:
                    handle.write(dockerfile)

                build_result = subprocess.run(
                    ["docker", "build", "-q", "-t", image_tag, tmpdir],
                    capture_output=True,
                    text=True,
                    timeout=self.build_timeout,
                )
                if build_result.returncode != 0:
                    err = build_result.stderr.strip() or build_result.stdout.strip()
                    return f"Build error:\n{err[: self.max_output_chars]}"

                cmd = self._build_run_cmd(
                    image_tag,
                    tmpdir,
                    script_name,
                    mount_script=False,
                )
                run_result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.run_timeout,
                )
                return self._format_output(run_result)

        except subprocess.TimeoutExpired:
            return "Error: Execution timed out"
        except FileNotFoundError:
            return "Error: Docker not found. Is Docker running?"
        except Exception as exc:
            return f"Error: {exc}"
        finally:
            if image_tag:
                with contextlib.suppress(Exception):
                    subprocess.run(
                        ["docker", "rmi", "-f", image_tag],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
