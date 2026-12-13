"""Tests for strict token budgets, JIT hint eviction, folding, and MemoryEngine precedence."""

from __future__ import annotations

from pathlib import Path

from lucid.config import ContextConfig
from lucid.context import ContextAssembler
from lucid.db import LucidDB
from lucid.memory import MemoryEngine


def test_context_budget_and_jit_hint_placement(tmp_path: Path) -> None:
    cfg = ContextConfig(active_budget_tokens=1200, system_budget_tokens=200, memory_budget_tokens=80, max_active_memories=2, raw_turns_kept=2)
    asm = ContextAssembler(cfg)

    history = [
        {"role": "user", "content": f"Step {i} " + ("x" * 200), "tool_args": {"path": f"src/f{i}.py"}}
        for i in range(8)
    ]
    memories = [
        {"id": 1, "lesson": "Run pytest via uv run"},
        {"id": 2, "lesson": "Keep changes minimal"},
        {"id": 3, "lesson": "Should be excluded by max_active_memories"},
    ]
    built = asm.assemble(
        domain="coding",
        goal="Fix parser edge case",
        tool_schemas=[{"name": "read_lines", "desc": "Read file lines", "args": {"path": "str"}}],
        history_turns=history,
        active_memories=memories,
        current_user_input="Now verify tests",
    )
    assert built.total_tokens <= cfg.active_budget_tokens
    assert built.injected_memory_ids == [1, 2]
    assert "<hints>" in built.messages[-1]["content"]
    assert "Session state:" in built.messages[1]["content"]
    assert "src/f0.py" in built.folded_state


def test_memory_trigger_precedence_and_recovery_dedup(tmp_path: Path) -> None:
    db = LucidDB(tmp_path / "lucid.db")
    try:
        mem = MemoryEngine(db, ContextConfig(max_active_memories=2))
        m_fts = db.add_memory("coding", "General pytest tip", trigger_type="fts")
        m_tool = db.add_memory("coding", "Tool tip for run_cmd", trigger_type="tool", trigger_value="run_cmd")
        m_err = db.add_memory("coding", "Install missing pkg via uv", trigger_type="error", trigger_value="ModuleNotFoundError")

        picked = mem.retrieve(
            "coding",
            "pytest failed",
            active_tool="run_cmd",
            last_error="ModuleNotFoundError: No module named foo",
        )
        assert [p["id"] for p in picked] == [m_err, m_tool]
        assert m_fts not in [p["id"] for p in picked]

        s = db.create_session("Test", tmp_path, "coding")
        ep = db.create_episode(s, "coding", "Run tests")
        id1 = mem.capture_from_recovery(
            domain="coding",
            episode_id=ep,
            failed_error="ModuleNotFoundError: No module named bar",
            winning_action="uv run pytest",
        )
        id2 = mem.capture_from_recovery(
            domain="coding",
            episode_id=ep,
            failed_error="ModuleNotFoundError: No module named bar",
            winning_action="uv run pytest",
        )
        assert id1 is not None and id1 == id2
    finally:
        db.close()
