"""Tests for versioned SQLite store, session forks, FTS5 memories, and adapter promotion."""

from __future__ import annotations

from pathlib import Path
import pytest

from lucid.db import LucidDB


def test_schema_and_session_fork_lineage(tmp_path: Path) -> None:
    db = LucidDB(tmp_path / "lucid.db")
    try:
        assert db.schema_version() == 1
        s1 = db.create_session("Fix billing timezone", tmp_path, "coding")
        ep1 = db.create_episode(s1, "coding", "Fix UTC bug")
        t1 = db.add_turn(ep1, 1, "user", "Fix UTC bug")
        t2 = db.add_turn(ep1, 2, "assistant", "Inspecting close_day.py")
        db.finish_episode(ep1, status="completed", verifier_passed=True)

        # Fork right after t2
        s2 = db.fork_session(s1, "Try ZoneInfo approach")
        fork_row = db.get_session(s2)
        assert fork_row is not None
        assert fork_row["kind"] == "fork"
        assert fork_row["parent_session_id"] == s1
        assert fork_row["fork_turn_id"] == t2

        # Additional turn on parent after fork must NOT leak into forked session
        ep_after = db.create_episode(s1, "coding", "Unrelated parent turn")
        db.add_turn(ep_after, 1, "user", "Only on parent")

        # Ephemeral /btw on fork must not appear unless include_btw=True
        btw_ep = db.create_episode(s2, "coding", "What is ZoneInfo?", kind="btw")
        db.add_turn(btw_ep, 1, "user", "What is ZoneInfo?")

        ep_fork = db.create_episode(s2, "coding", "Use ZoneInfo")
        db.add_turn(ep_fork, 1, "user", "Use ZoneInfo")

        fork_turns = db.get_session_turns(s2, include_btw=False)
        contents = [t["content"] for t in fork_turns]
        assert contents == ["Fix UTC bug", "Inspecting close_day.py", "Use ZoneInfo"]
        assert "Only on parent" not in contents
        assert "What is ZoneInfo?" not in contents

        all_fork_turns = db.get_session_turns(s2, include_btw=True)
        assert "What is ZoneInfo?" in [t["content"] for t in all_fork_turns]
        assert db.count_ready_episodes("coding") == 1
        assert t1 < t2
    finally:
        db.close()


def test_fts_memory_and_adapter_promotion(tmp_path: Path) -> None:
    db = LucidDB(tmp_path / "lucid.db")
    try:
        m1 = db.add_memory("coding", "Always invoke pytest via uv run", trigger_type="tool", trigger_value="run_cmd")
        m2 = db.add_memory("coding", "Use ZoneInfo Europe/Berlin for billing dates", trigger_type="fts")
        hits = db.search_memories_fts("coding", "billing ZoneInfo")
        assert [h["id"] for h in hits] == [m2]

        v1 = db.register_adapter("coding", 1, peft_path="a/v1", gguf_path="a/v1.gguf")
        db.promote_adapter(v1, eval_score=0.7)
        assert db.get_active_adapter("coding")["id"] == v1

        v2 = db.register_adapter("coding", 2, parent_id=v1, peft_path="a/v2", gguf_path="a/v2.gguf", loss_curve=[1.2, 0.7])
        db.promote_adapter(v2, eval_score=0.85)
        assert db.get_active_adapter("coding")["id"] == v2
        assert db.get_adapter(v1)["status"] == "retired"
        assert db.get_adapter(v2)["loss_curve"] == [1.2, 0.7]

        db.mark_memories_consolidated([m1], v2)
        active = db.list_memories(domain="coding", status="active")
        assert [m["id"] for m in active] == [m2]

        # Unvalidated (rejected / candidate) adapters are excluded from validated list & cannot be selected
        v3_rej = db.register_adapter("coding", 3, parent_id=v2, peft_path="a/v3", gguf_path="a/v3.gguf")
        db.reject_adapter(v3_rej, eval_score=0.2)
        v4_cand = db.register_adapter("coding", 4, parent_id=v2, peft_path="a/v4", gguf_path="a/v4.gguf")

        validated = db.list_validated_adapters("coding")
        assert [a["id"] for a in validated] == [v2, v1]

        with pytest.raises(ValueError, match="not passed validation"):
            db.select_adapter("coding", v3_rej)
        with pytest.raises(ValueError, match="not passed validation"):
            db.select_adapter("coding", v4_cand)

        # User can switch freely between validated versions and Base (None) without losing eval scores
        db.select_adapter("coding", v1)
        assert db.get_active_adapter("coding")["id"] == v1
        assert db.get_adapter(v1)["eval_score"] == 0.7
        assert db.get_adapter(v2)["status"] == "retired"
        assert db.get_adapter(v2)["eval_score"] == 0.85

        db.select_adapter("coding", None)
        assert db.get_active_adapter("coding") is None
        assert [a["id"] for a in db.list_validated_adapters("coding")] == [v2, v1]
    finally:
        db.close()


def test_empty_memory_rejected(tmp_path: Path) -> None:
    db = LucidDB(tmp_path / "lucid.db")
    try:
        with pytest.raises(ValueError):
            db.add_memory("coding", "   ")
    finally:
        db.close()


def test_concurrent_thread_access_is_safe(tmp_path: Path) -> None:
    import threading

    db = LucidDB(tmp_path / "lucid.db")
    try:
        sid = db.create_session("Concurrent", tmp_path, "coding")
        errors: list[Exception] = []

        def writer() -> None:
            try:
                for i in range(40):
                    ep = db.create_episode(sid, "coding", f"task {i}")
                    db.add_turn(ep, 1, "user", f"u{i}")
                    db.finish_episode(ep, status="completed", verifier_passed=True)
            except Exception as exc:
                errors.append(exc)

        def reader() -> None:
            try:
                for _ in range(80):
                    row = db.get_session(sid)
                    assert row is not None and row["workspace_path"] == str(tmp_path)
                    db.list_memories(domain="coding", status="active")
                    db.count_ready_episodes("coding")
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=writer), threading.Thread(target=reader), threading.Thread(target=reader)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors
        assert len(db.list_episodes(session_id=sid)) == 40
    finally:
        db.close()
