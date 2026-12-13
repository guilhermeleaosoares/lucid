"""Shared pytest isolation so global ~/.lucid/skills and ~/.lucid/mcp.json never affect tests."""

from __future__ import annotations

from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def _isolate_lucid_global_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUCID_GLOBAL_DIR", str(tmp_path / "_isolated_global_lucid"))
