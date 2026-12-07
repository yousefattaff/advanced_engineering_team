import subprocess

import pytest

from advanced_engineering_team.tools import docker_executor as de
from advanced_engineering_team.tools.docker_executor import (
    DockerCodeExecutor,
    check_docker_available,
    validate_pip_packages,
)


def test_validate_pip_packages_accepts_valid_and_rejects_injection():
    assert validate_pip_packages("") == []
    assert validate_pip_packages("requests, pydantic>=2.0, foo[extra]==1.2") == [
        "requests",
        "pydantic>=2.0",
        "foo[extra]==1.2",
    ]

    for malicious in (
        "requests; rm -rf /",
        "--index-url=http://evil.invalid",
        "a && b",
        "$(whoami)",
        "pkg | cat /etc/passwd",
    ):
        with pytest.raises(ValueError):
            validate_pip_packages(malicious)


def test_docker_executor_fast_path_skips_build_and_hardens_flags(tmp_path, monkeypatch):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="hello sandbox", stderr="")

    monkeypatch.setattr(de.subprocess, "run", fake_run)

    tool = DockerCodeExecutor(workspace_dir=str(tmp_path))
    out = tool._run("print('hello sandbox')")
    assert out == "hello sandbox"
    assert len(calls) == 1

    run_cmd = calls[0]
    assert run_cmd[:3] == ["docker", "run", "--rm"]
    assert "--network=none" in run_cmd
    assert "--memory=256m" in run_cmd
    assert "--cpus=1" in run_cmd
    assert "--pids-limit=64" in run_cmd
    assert "--cap-drop=ALL" in run_cmd
    assert "--security-opt=no-new-privileges" in run_cmd
    assert any(arg.endswith(":/workspace:ro") for arg in run_cmd)
    assert "PYTHONPATH=/workspace" in run_cmd
    assert any(arg.endswith(":/work:ro") for arg in run_cmd)


def test_docker_executor_with_packages_cleans_up_image_even_on_failure(monkeypatch):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[:2] == ["docker", "build"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="sha256:abc", stderr="")
        if cmd[:2] == ["docker", "run"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(de.subprocess, "run", fake_run)

    tool = DockerCodeExecutor(max_output_chars=50)
    out = tool._run("raise RuntimeError('boom')", libraries="requests==2.32.0")

    assert "Exit code: 1" in out
    assert "boom" in out
    assert any(c[:2] == ["docker", "build"] for c in calls)
    assert any(c[:2] == ["docker", "run"] and "--network=none" in c for c in calls)
    assert any(c[:3] == ["docker", "rmi", "-f"] for c in calls)


def test_docker_executor_truncates_output_and_handles_missing_docker(monkeypatch):
    def fake_run_long(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="x" * 200, stderr="")

    monkeypatch.setattr(de.subprocess, "run", fake_run_long)
    tool = DockerCodeExecutor(max_output_chars=40)
    out = tool._run("print('x'*200)")
    assert out.endswith("... [truncated]")
    assert len(out) <= 60

    def fake_missing(cmd, **kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(de.subprocess, "run", fake_missing)
    ok, reason = check_docker_available()
    assert ok is False
    assert "Docker CLI not found" in reason
