from advanced_engineering_team import main as cli_main
from advanced_engineering_team.llm import config as llm_config


def test_cli_dry_run_skips_llm_and_resolves_paths(valid_env, tmp_path, capsys, monkeypatch):
    called = False

    def fail_build_crew(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("build_crew must not be called on --dry-run")

    monkeypatch.setattr(cli_main, "build_crew", fail_build_crew)
    out_dir = tmp_path / "todo_out"

    rc = cli_main.run(
        [
            "--dry-run",
            "--module",
            "todo.py",
            "--class-name",
            "TodoList",
            "--output-dir",
            str(out_dir),
            "--requirements",
            "Build a todo manager",
        ]
    )
    assert rc == 0
    assert called is False
    stdout = capsys.readouterr().out
    assert "todo_design.md" in stdout
    assert "test_todo.py" in stdout
    assert "TodoList" in stdout


def test_cli_check_validates_env_and_docker(monkeypatch, capsys, valid_env):
    monkeypatch.setattr(cli_main, "check_docker_available", lambda: (False, "daemon stopped"))
    rc = cli_main.run(["--check"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Environment : OK" in out
    assert "UNAVAILABLE" in out

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(llm_config, "load_dotenv", lambda **kwargs: None)
    rc_bad = cli_main.run(["--check"])
    assert rc_bad == 1


def test_cli_rejects_path_traversal_module(valid_env, capsys):
    rc = cli_main.run(["--dry-run", "--module", "../evil.py"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "path separators" in err
