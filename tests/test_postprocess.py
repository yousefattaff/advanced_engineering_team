import pytest

from advanced_engineering_team.postprocess import (
    clean_output_files,
    extract_python_code,
    normalize_module_name,
    run_generated_tests,
    validate_class_name,
    verify_generated_artifacts,
)


def test_normalize_module_name_valid_and_invalid():
    assert normalize_module_name("accounts.py") == ("accounts.py", "accounts")
    assert normalize_module_name("todo") == ("todo.py", "todo")

    for bad in ("", "../evil.py", "foo/bar.py", "foo\\bar.py", "123bad.py", "class.py"):
        with pytest.raises(ValueError):
            normalize_module_name(bad)


def test_validate_class_name():
    assert validate_class_name("TodoList") == "TodoList"
    for bad in ("", "123Class", "return", "my-class"):
        with pytest.raises(ValueError):
            validate_class_name(bad)


def test_extract_python_code_prefers_python_fence_and_strips_think():
    raw = """
<think>internal reasoning that should never leak</think>
Here is a quick summary:
```markdown
# This markdown block is intentionally much longer than the python snippet below!
Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt.
```
```python
class TodoList:
    def add(self, item: str) -> None:
        pass
```
"""
    extracted = extract_python_code(raw)
    assert "<think>" not in extracted
    assert "Lorem ipsum" not in extracted
    assert extracted.startswith("class TodoList:")


def test_extract_python_code_handles_unclosed_fence_and_trailing_prose():
    unclosed = "```python\ndef add(a, b):\n    return a + b\n"
    assert extract_python_code(unclosed) == "def add(a, b):\n    return a + b"

    prose_after = "Sure!\ndef greet():\n    return 'hi'\n\nHope that helps!"
    assert extract_python_code(prose_after) == "def greet():\n    return 'hi'"


def test_clean_verify_and_run_generated_tests(tmp_path):
    (tmp_path / "todo.py").write_text(
        "```python\n"
        "# Note — UTF-8 em-dash preserved\n"
        "class TodoList:\n"
        "    def __init__(self):\n"
        "        self.items = []\n"
        "    def add(self, item: str) -> None:\n"
        "        self.items.append(item)\n"
        "```\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text("import todo\n", encoding="utf-8")
    (tmp_path / "test_todo.py").write_text(
        "import unittest\n"
        "from todo import TodoList\n\n"
        "class TestTodo(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        t = TodoList()\n"
        "        t.add('ship')\n"
        "        self.assertEqual(t.items, ['ship'])\n",
        encoding="utf-8",
    )

    cleaned = clean_output_files(tmp_path, "todo.py")
    assert str(tmp_path / "todo.py") in cleaned
    assert "—" in (tmp_path / "todo.py").read_text(encoding="utf-8")

    checks = verify_generated_artifacts(tmp_path, "todo.py")
    assert all(c.exists and c.syntax_ok for c in checks)

    passed, output = run_generated_tests(tmp_path, "todo.py")
    assert passed is True
    assert "OK" in output

    # Syntax error + failing test verification
    (tmp_path / "app.py").write_text("def broken(:\n", encoding="utf-8")
    bad_checks = verify_generated_artifacts(tmp_path, "todo.py")
    assert bad_checks[1].syntax_ok is False
    assert bad_checks[1].error is not None

    (tmp_path / "test_todo.py").write_text(
        "import unittest\n"
        "class TestFail(unittest.TestCase):\n"
        "    def test_fail(self):\n"
        "        self.assertEqual(1, 2)\n",
        encoding="utf-8",
    )
    failed, _ = run_generated_tests(tmp_path, "todo.py")
    assert failed is False
