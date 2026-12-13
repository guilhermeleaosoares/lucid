"""Tests for workspace jail, atomic patching, search, timeouts, and output truncation."""

from __future__ import annotations

from pathlib import Path
import sys

from lucid.config import ToolsConfig
from lucid.tools import WorkspaceTools, truncate_output


def test_workspace_jail_blocks_escape_and_secrets(tmp_path: Path) -> None:
    ws = tmp_path / "repo"
    ws.mkdir()
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    (ws / ".env").write_text("API_KEY=123", encoding="utf-8")
    (ws / "key.pem").write_text("PRIVATE", encoding="utf-8")

    tools = WorkspaceTools(ws)
    for bad in ("../secret.txt", ".env", "key.pem"):
        res = tools.execute("read_lines", {"path": bad})
        assert not res.ok
        assert "Blocked" in res.shown_output


def test_atomic_patch_and_read_only_mode(tmp_path: Path) -> None:
    tools = WorkspaceTools(tmp_path)
    create = tools.execute("patch_file", {"path": "app.py", "target": "", "replacement": "x = 1\ny = 2\n"})
    assert create.ok
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "x = 1\ny = 2\n"

    # Ambiguous match rejected
    (tmp_path / "dup.py").write_text("a = 1\na = 1\n", encoding="utf-8")
    amb = tools.execute("patch_file", {"path": "dup.py", "target": "a = 1", "replacement": "a = 2"})
    assert not amb.ok

    # Clean unique patch succeeds
    ok = tools.execute("patch_file", {"path": "app.py", "target": "x = 1", "replacement": "x = 42"})
    assert ok.ok
    assert "x = 42" in (tmp_path / "app.py").read_text(encoding="utf-8")

    # Read-only subagent cannot patch or run commands
    blocked = tools.execute("patch_file", {"path": "app.py", "target": "x = 42", "replacement": "x = 0"}, read_only=True)
    assert not blocked.ok
    found = tools.execute("search", {"pattern": "x = 42"}, read_only=True)
    assert found.ok and "app.py:1" in found.shown_output


def test_run_cmd_timeout_and_truncation(tmp_path: Path) -> None:
    tools = WorkspaceTools(tmp_path, ToolsConfig(command_timeout_sec=1))
    res = tools.execute("run_cmd", {"command": f'"{sys.executable}" -c "import time; time.sleep(3)"'})
    assert not res.ok
    assert "timed out" in res.shown_output

    noisy = "\n".join([*(f"info line {i}" for i in range(40)), "AssertionError: expected 2", *(f"tail {i}" for i in range(20))])
    short = truncate_output(noisy, max_lines=12, log_ref="turn#9")
    assert "AssertionError: expected 2" in short
    assert "turn#9" in short
    assert len(short.splitlines()) <= 12


def test_read_lines_preserves_full_slice_and_search_supports_path_glob(tmp_path: Path) -> None:
    sub = tmp_path / "tests"
    sub.mkdir()
    code = "\n".join(f"line_{i} = 'assert error' if {i} == 5 else {i}" for i in range(1, 66))
    (sub / "test_sample.py").write_text(code + "\n", encoding="utf-8")

    tools = WorkspaceTools(tmp_path)
    read_res = tools.execute("read_lines", {"path": "tests/test_sample.py", "start": 1, "end": 80})
    assert read_res.ok
    assert "lines omitted" not in read_res.shown_output
    assert "65: line_65" in read_res.shown_output

    search_res = tools.execute("search", {"pattern": "line_60", "glob": "tests/test_sample.py"})
    assert search_res.ok
    assert "tests/test_sample.py:60:" in search_res.shown_output


def test_patch_file_rejects_python_syntax_error_and_run_cmd_uses_venv_path(tmp_path: Path) -> None:
    tools = WorkspaceTools(tmp_path)
    (tmp_path / "mod.py").write_text('def f():\n    """ok"""\n    return 1\n', encoding="utf-8")

    bad = tools.execute("patch_file", {"path": "mod.py", "target": '"""ok"""', "replacement": '"""broken"'})
    assert not bad.ok
    assert "SyntaxError" in bad.shown_output
    assert '"""ok"""' in (tmp_path / "mod.py").read_text(encoding="utf-8")

    # Mismatch hint surfaces closest actual lines when target quotes differ
    miss = tools.execute("patch_file", {"path": "mod.py", "target": 'def f():\n    """ok"\n', "replacement": "def f():\n    return 2\n"})
    assert not miss.ok
    assert "Closest lines starting at line 1" in miss.shown_output
    assert '"""ok"""' in miss.shown_output

    cmd_res = tools.execute("run_cmd", {"command": "python -c \"import sys; print(sys.executable)\""})
    assert cmd_res.ok
    assert str(Path(sys.executable).parent).lower() in cmd_res.raw_output.lower()

    # write_file creates, overwrites, validates Python syntax, and is blocked in read_only mode
    w_ok = tools.execute("write_file", {"path": "sub/game.py", "content": "def run():\n    return 42\n"})
    assert w_ok.ok and (tmp_path / "sub" / "game.py").is_file()
    w_bad = tools.execute("write_file", {"path": "sub/game.py", "content": "def broken(:\n"})
    assert not w_bad.ok and "SyntaxError" in w_bad.shown_output
    assert "return 42" in (tmp_path / "sub" / "game.py").read_text(encoding="utf-8")
    w_ro = tools.execute("write_file", {"path": "sub/ro.py", "content": "x = 1\n"}, read_only=True)
    assert not w_ro.ok
    w_bin = tools.execute("write_file", {"path": "assets/player.png", "content": "data:image/png;base64,abc"})
    assert not w_bin.ok and "only writes text files" in w_bin.shown_output
