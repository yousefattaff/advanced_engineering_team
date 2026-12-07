from pathlib import Path

from crewai import Process

from advanced_engineering_team.crew import build_crew
from advanced_engineering_team.observability import RunTracer
from advanced_engineering_team.tools import DockerCodeExecutor


def test_crew_wiring_and_domain_agnostic_tasks(valid_env, tmp_path):
    tracer = RunTracer()
    crew_instance = build_crew(output_dir=str(tmp_path), tracer=tracer)

    assert crew_instance.process == Process.sequential
    assert len(crew_instance.agents) == 4
    assert len(crew_instance.tasks) == 4
    assert crew_instance.task_callback == tracer.on_task_complete

    backend_tools = crew_instance.agents[1].tools
    test_tools = crew_instance.agents[3].tools
    assert any(
        isinstance(t, DockerCodeExecutor) and t.workspace_dir == str(tmp_path)
        for t in backend_tools
    )
    assert any(
        isinstance(t, DockerCodeExecutor) and t.workspace_dir == str(tmp_path) for t in test_tools
    )

    tasks_yaml = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "advanced_engineering_team"
        / "config"
        / "tasks.yaml"
    ).read_text(encoding="utf-8")
    assert "get_share_price" not in tasks_yaml
    assert "AAPL" not in tasks_yaml
    assert "insufficient funds" not in tasks_yaml
