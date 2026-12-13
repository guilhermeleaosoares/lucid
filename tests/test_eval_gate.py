"""Tests for RecallGate promotion, automatic memory pruning, and anchor regression rollback."""

from __future__ import annotations

import json
from pathlib import Path
import sys

from lucid.config import LucidConfig
from lucid.contracts import Event
from lucid.db import LucidDB
from lucid.eval_gate import RecallGate
from lucid.inference import MockBackend


def _py_cmd(code: str) -> str:
    return f'"{sys.executable}" -c "{code}"'


def test_recall_gate_promotes_and_prunes_consolidated_memories(tmp_path: Path) -> None:
    cfg = LucidConfig(workspace=tmp_path)
    db = LucidDB(cfg.db_path)
    try:
        # Register an active v1 adapter that passed the anchor case but failed the new case.
        v1_path = tmp_path / "v1.gguf"
        v1_path.write_text("v1", encoding="utf-8")
        v1_id = db.register_adapter("coding", 1, gguf_path=v1_path, status="active", eval_score=0.5)

        mem_id = db.add_memory(
            "coding",
            "Write 'OK' into answer.txt to pass case 2",
            trigger_type="fts",
            trigger_value="answer",
        )

        anchor_case = db.add_eval_case(
            "coding",
            prompt="Ensure anchor.txt has ANCHOR",
            setup_cmd=_py_cmd("from pathlib import Path; Path('anchor.txt').write_text('BAD')"),
            verify_cmd=_py_cmd("from pathlib import Path; assert Path('anchor.txt').read_text() == 'ANCHOR'"),
            is_anchor=True,
        )
        mem_case = db.add_eval_case(
            "coding",
            prompt="Ensure answer.txt has OK",
            setup_cmd=_py_cmd("from pathlib import Path; Path('answer.txt').write_text('OLD')"),
            verify_cmd=_py_cmd("from pathlib import Path; assert Path('answer.txt').read_text() == 'OK'"),
            linked_memory_id=mem_id,
            is_anchor=False,
        )

        # Record prior active v1 results: anchor passed, linked memory case failed.
        db.record_eval_run(v1_id, anchor_case, True)
        db.record_eval_run(v1_id, mem_case, False)

        # Candidate v2 adapter solves both cases without memory hints.
        v2_path = tmp_path / "v2.gguf"
        v2_path.write_text("v2", encoding="utf-8")
        v2_id = db.register_adapter("coding", 2, parent_id=v1_id, gguf_path=v2_path, status="candidate")

        scripted = [
            # Case 1 (anchor, ordered first by is_anchor DESC)
            json.dumps(
                {
                    "thought": "Fix anchor.txt",
                    "tool_call": {
                        "name": "patch_file",
                        "arguments": {"path": "anchor.txt", "target": "BAD", "replacement": "ANCHOR"},
                    },
                    "final": None,
                }
            ),
            json.dumps({"thought": "done", "tool_call": None, "final": "Fixed anchor."}),
            # Case 2 (linked memory case)
            json.dumps(
                {
                    "thought": "Fix answer.txt",
                    "tool_call": {
                        "name": "patch_file",
                        "arguments": {"path": "answer.txt", "target": "OLD", "replacement": "OK"},
                    },
                    "final": None,
                }
            ),
            json.dumps({"thought": "done", "tool_call": None, "final": "Fixed answer."}),
        ]

        backend = MockBackend(scripted)
        backend.start(v1_path)
        gate = RecallGate(cfg, db, backend)

        events: list[Event] = []
        summary = gate.evaluate_adapter("coding", v2_id, emit=events.append)

        assert summary.promoted is True
        assert summary.total == 2
        assert summary.passed == 2
        assert summary.previous_passed == 1
        assert summary.anchor_regressions == 0
        assert summary.pruned_memory_ids == [mem_id]

        # Fast memory was strictly OFF on every eval call
        for call in backend.calls:
            joined = "\n".join(m["content"] for m in call["messages"])
            assert "<hints>" not in joined

        # Adapter v2 promoted, v1 retired, backend stays on v2
        v1_row = db.get_adapter(v1_id)
        v2_row = db.get_adapter(v2_id)
        assert v1_row is not None and v1_row["status"] == "retired"
        assert v2_row is not None and v2_row["status"] == "active"
        assert v2_row["eval_score"] == 1.0
        assert backend.active_adapter() == v2_path

        # Linked memory pruned to consolidated
        assert db.list_memories(domain="coding", status="active") == []
        consolidated = db.list_memories(domain="coding", status="consolidated")
        assert len(consolidated) == 1
        assert consolidated[0]["id"] == mem_id
        assert consolidated[0]["consolidated_adapter_id"] == v2_id

        # Eval runs recorded for v2
        assert db.get_eval_results(v2_id, "coding") == {anchor_case: True, mem_case: True}
        assert any(e.stage == "eval" and e.kind == "done" for e in events)
        # Recall Gate ran in an isolated temp copy and never polluted the real workspace
        assert not (tmp_path / "anchor.txt").exists()
        assert not (tmp_path / "answer.txt").exists()
    finally:
        db.close()


def test_recall_gate_rejects_and_rolls_back_on_anchor_regression(tmp_path: Path) -> None:
    cfg = LucidConfig(workspace=tmp_path)
    db = LucidDB(cfg.db_path)
    try:
        v1_path = tmp_path / "v1.gguf"
        v1_path.write_text("v1", encoding="utf-8")
        v1_id = db.register_adapter("coding", 1, gguf_path=v1_path, status="active", eval_score=0.5)

        mem_id = db.add_memory("coding", "Write OK into answer.txt", trigger_type="fts", trigger_value="answer")

        anchor_case = db.add_eval_case(
            "coding",
            prompt="Keep anchor passing",
            setup_cmd=_py_cmd("from pathlib import Path; Path('anchor.txt').write_text('BAD')"),
            verify_cmd=_py_cmd("from pathlib import Path; assert Path('anchor.txt').read_text() == 'ANCHOR'"),
            is_anchor=True,
        )
        mem_case = db.add_eval_case(
            "coding",
            prompt="Solve answer.txt",
            setup_cmd=_py_cmd("from pathlib import Path; Path('answer.txt').write_text('OLD')"),
            verify_cmd=_py_cmd("from pathlib import Path; assert Path('answer.txt').read_text() == 'OK'"),
            linked_memory_id=mem_id,
            is_anchor=False,
        )

        # Previous v1 passed anchor, failed mem_case (total passed = 1).
        db.record_eval_run(v1_id, anchor_case, True)
        db.record_eval_run(v1_id, mem_case, False)

        # Candidate v2 FAILS anchor but PASSES mem_case (total passed = 1 == previous_passed,
        # yet anchor_regressions == 1 so it MUST be rejected and rolled back).
        v2_path = tmp_path / "v2.gguf"
        v2_path.write_text("v2", encoding="utf-8")
        v2_id = db.register_adapter("coding", 2, parent_id=v1_id, gguf_path=v2_path, status="candidate")

        scripted = [
            # Case 1 (anchor): candidate fails to patch anchor.txt
            json.dumps({"thought": "skip", "tool_call": None, "final": "Did nothing on anchor."}),
            # Case 2 (linked memory): candidate succeeds
            json.dumps(
                {
                    "thought": "Fix answer.txt",
                    "tool_call": {
                        "name": "patch_file",
                        "arguments": {"path": "answer.txt", "target": "OLD", "replacement": "OK"},
                    },
                    "final": None,
                }
            ),
            json.dumps({"thought": "done", "tool_call": None, "final": "Fixed answer."}),
        ]

        backend = MockBackend(scripted)
        backend.start(v1_path)
        gate = RecallGate(cfg, db, backend)

        summary = gate.evaluate_adapter("coding", v2_id)

        assert summary.promoted is False
        assert summary.total == 2
        assert summary.passed == 1
        assert summary.previous_passed == 1
        assert summary.anchor_regressions == 1
        assert summary.pruned_memory_ids == []

        # Candidate rejected, v1 remains active, backend rolled back to v1
        v1_row = db.get_adapter(v1_id)
        v2_row = db.get_adapter(v2_id)
        assert v1_row is not None and v1_row["status"] == "active"
        assert v2_row is not None and v2_row["status"] == "rejected"
        assert backend.active_adapter() == v1_path

        # Linked memory stays active (not pruned on rejected adapter)
        active_mems = db.list_memories(domain="coding", status="active")
        assert [m["id"] for m in active_mems] == [mem_id]
    finally:
        db.close()


def test_recall_gate_rejects_when_score_drops(tmp_path: Path) -> None:
    cfg = LucidConfig(workspace=tmp_path)
    db = LucidDB(cfg.db_path)
    try:
        v1_id = db.register_adapter("coding", 1, status="active", eval_score=1.0)
        c1 = db.add_eval_case(
            "coding",
            prompt="Write PASS to out.txt",
            setup_cmd=_py_cmd("from pathlib import Path; Path('out.txt').write_text('FAIL')"),
            verify_cmd=_py_cmd("from pathlib import Path; assert Path('out.txt').read_text() == 'PASS'"),
            is_anchor=False,
        )
        db.record_eval_run(v1_id, c1, True)

        v2_id = db.register_adapter("coding", 2, parent_id=v1_id, status="candidate")
        backend = MockBackend([json.dumps({"thought": "oops", "tool_call": None, "final": "No change."})])
        gate = RecallGate(cfg, db, backend)

        summary = gate.evaluate_adapter("coding", v2_id)
        assert summary.promoted is False
        assert summary.passed == 0
        assert summary.previous_passed == 1
        assert summary.anchor_regressions == 0
        assert db.get_adapter(v2_id)["status"] == "rejected"
        assert db.get_adapter(v1_id)["status"] == "active"
    finally:
        db.close()
