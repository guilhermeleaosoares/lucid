"""Tests for Milestone 4: two-stage Curator, QLoRA/Simulated Trainer, and DreamOrchestrator."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

from lucid.config import LucidConfig, SleepConfig
from lucid.context import estimate_tokens
from lucid.contracts import Event, InferenceResponse, ToolCall, TrainArtifact
from lucid.curate import Curator, strip_hints
from lucid.db import LucidDB
from lucid.gpu_lock import GpuLock
from lucid.inference import MockBackend
from lucid.sleep import DreamOrchestrator
from lucid.trainer import SimulatedTrainer, _parse_event_line


def _make_config(tmp_path: Path, **sleep_overrides: Any) -> LucidConfig:
    return LucidConfig(
        workspace=tmp_path,
        sleep=SleepConfig(**sleep_overrides),
    )


def _add_episode(
    db: LucidDB,
    session_id: int,
    domain: str,
    prompt: str,
    turns: list[dict[str, Any]],
    *,
    status: str = "completed",
    verifier_passed: bool | None = True,
    user_signal: str = "none",
    curated_status: str = "pending",
) -> tuple[int, list[int]]:
    ep_id = db.create_episode(session_id, domain, prompt)
    turn_ids: list[int] = []
    for idx, t in enumerate(turns, start=1):
        tid = db.add_turn(
            ep_id,
            idx,
            t["role"],
            t.get("content", ""),
            tool_name=t.get("tool_name", ""),
            tool_args=t.get("tool_args"),
            tool_output_raw=t.get("tool_output_raw", ""),
            tool_output_shown=t.get("tool_output_shown", ""),
        )
        turn_ids.append(tid)
    db.finish_episode(ep_id, status=status, verifier_passed=verifier_passed, user_signal=user_signal)
    if curated_status != "pending":
        db.mark_episodes_curated([ep_id], curated_status)
    return ep_id, turn_ids


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_stage_a_deterministic_triage_and_intra_episode_dpo(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, replay_ratio=0.0)
    db = LucidDB(cfg.db_path)
    try:
        sid = db.create_session("Main", tmp_path, "coding")

        # 1. Verified win with intra-episode tool failure -> recovery
        win_ep, _ = _add_episode(
            db,
            sid,
            "coding",
            "Fix failing unit test in calc.py",
            [
                {"role": "user", "content": "Fix failing unit test in calc.py"},
                {
                    "role": "assistant",
                    "content": "Trying wrong patch",
                    "tool_name": "patch_file",
                    "tool_args": {"path": "calc.py", "target": "bad", "replacement": "worse"},
                },
                {
                    "role": "tool",
                    "tool_name": "patch_file",
                    "tool_output_shown": "Target text not found in calc.py.",
                },
                {
                    "role": "assistant",
                    "content": "Applying exact patch",
                    "tool_name": "patch_file",
                    "tool_args": {"path": "calc.py", "target": "a - b", "replacement": "a + b"},
                },
                {
                    "role": "tool",
                    "tool_name": "patch_file",
                    "tool_output_shown": "Patched calc.py (-1 / +1 lines)",
                },
                {"role": "assistant", "content": "Fixed add() in calc.py and verified tests pass."},
            ],
            verifier_passed=True,
        )

        # 2. User-accepted win (no verifier)
        accepted_ep, _ = _add_episode(
            db,
            sid,
            "coding",
            "Add docstring to helper",
            [
                {"role": "user", "content": "Add docstring to helper"},
                {"role": "assistant", "content": "Added concise docstring to helper()."},
            ],
            verifier_passed=None,
            user_signal="accepted",
        )

        # 3. Duplicate of #2 (same prompt + final response) -> deduped
        dup_ep, _ = _add_episode(
            db,
            sid,
            "coding",
            "Add docstring to helper",
            [
                {"role": "user", "content": "Add docstring to helper"},
                {"role": "assistant", "content": "Added concise docstring to helper()."},
            ],
            verifier_passed=True,
        )

        # 4. Aborted run -> dropped
        aborted_ep, _ = _add_episode(
            db,
            sid,
            "coding",
            "Aborted task",
            [
                {"role": "user", "content": "Aborted task"},
                {"role": "assistant", "content": "Partial output"},
            ],
            status="aborted",
            verifier_passed=None,
        )

        # 5. Empty run (no assistant turn) -> dropped
        empty_ep, _ = _add_episode(
            db,
            sid,
            "coding",
            "Empty task",
            [{"role": "user", "content": "Empty task"}],
            verifier_passed=True,
        )

        out_dir = tmp_path / "curated"
        bundle = Curator(cfg, db, backend=None).curate("coding", out_dir)

        assert bundle.sft_count == 2
        assert bundle.dpo_count == 1
        assert bundle.replay_count == 0
        assert set(bundle.kept_episode_ids) == {win_ep, accepted_ep}
        assert {aborted_ep, empty_ep, dup_ep}.issubset(set(bundle.skipped_episode_ids))

        sft_rows = _read_jsonl(out_dir / "sft.jsonl")
        dpo_rows = _read_jsonl(out_dir / "dpo.jsonl")
        assert len(sft_rows) == 2
        assert len(dpo_rows) == 1
        assert dpo_rows[0]["source"] == "intra_episode"
        assert "bad" in dpo_rows[0]["rejected"]
        assert "a + b" in dpo_rows[0]["chosen"]
        assert (out_dir / "manifest.json").is_file()
    finally:
        db.close()


def test_fork_based_dpo_pair_extraction(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, replay_ratio=0.0)
    db = LucidDB(cfg.db_path)
    try:
        parent_sid = db.create_session("Parent", tmp_path, "coding")
        _add_episode(
            db,
            parent_sid,
            "coding",
            "Inspect repository",
            [
                {"role": "user", "content": "Inspect repository"},
                {"role": "assistant", "content": "Located parser.py"},
            ],
            verifier_passed=True,
            curated_status="consolidated",
        )

        # Sibling forks sharing the same (parent_session_id, fork_turn_id)
        branch_a = db.fork_session(parent_sid, title="Branch A (regex)")
        branch_b = db.fork_session(parent_sid, title="Branch B (ast)")

        sess_a = db.get_session(branch_a)
        sess_b = db.get_session(branch_b)
        assert sess_a is not None and sess_b is not None
        assert sess_a["parent_session_id"] == sess_b["parent_session_id"] == parent_sid
        assert sess_a["fork_turn_id"] == sess_b["fork_turn_id"]

        fail_ep, _ = _add_episode(
            db,
            branch_a,
            "coding",
            "Fix nested token parsing",
            [
                {"role": "user", "content": "Fix nested token parsing"},
                {"role": "assistant", "content": "Used naive regex split; tests failed."},
            ],
            status="failed",
            verifier_passed=False,
        )
        pass_ep, _ = _add_episode(
            db,
            branch_b,
            "coding",
            "Fix nested token parsing",
            [
                {"role": "user", "content": "Fix nested token parsing"},
                {"role": "assistant", "content": "Replaced with recursive descent parser; all tests pass."},
            ],
            status="completed",
            verifier_passed=True,
        )

        out_dir = tmp_path / "fork_ds"
        bundle = Curator(cfg, db).curate("coding", out_dir)

        assert bundle.sft_count == 1
        assert bundle.dpo_count == 1
        assert set(bundle.kept_episode_ids) == {fail_ep, pass_ep}

        dpo_rows = _read_jsonl(out_dir / "dpo.jsonl")
        assert len(dpo_rows) == 1
        pair = dpo_rows[0]
        assert pair["source"] == "fork"
        assert pair["fork_parent_session_id"] == parent_sid
        assert "recursive descent" in pair["chosen"]
        assert "naive regex" in pair["rejected"]
    finally:
        db.close()


def test_stage_b_curator_turn_id_validation_and_hint_stripping(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, replay_ratio=0.0)
    db = LucidDB(cfg.db_path)
    try:
        sid = db.create_session("Distill", tmp_path, "coding")
        ep1, ep1_turns = _add_episode(
            db,
            sid,
            "coding",
            "Run pytest cleanly\n\n<hints>\n- #1: Always pass -q\n</hints>",
            [
                {"role": "user", "content": "Run pytest cleanly\n\n<hints>\n- #1: Always pass -q\n</hints>"},
                {"role": "assistant", "content": "Noisy intermediate note"},
                {"role": "assistant", "content": "Ran pytest -q and all 12 tests passed."},
            ],
            verifier_passed=True,
        )
        ep2, _ = _add_episode(
            db,
            sid,
            "coding",
            "Fix lint warning",
            [
                {"role": "user", "content": "Fix lint warning"},
                {"role": "assistant", "content": "Removed unused import."},
            ],
            verifier_passed=True,
        )
        ep3, _ = _add_episode(
            db,
            sid,
            "coding",
            "Fix type error",
            [
                {"role": "user", "content": "Fix type error"},
                {"role": "assistant", "content": "Narrowed Optional before attribute access."},
            ],
            verifier_passed=True,
        )

        # Response 1: valid IDs + hallucinated turn IDs (99999, "bad", True)
        # Response 2: invalid JSON -> falls back deterministically
        # Response 3: quality < 2 -> falls back deterministically
        responses = [
            json.dumps(
                {
                    "domain": "coding",
                    "quality": 5,
                    "keep_turn_ids": [ep1_turns[0], ep1_turns[2], 99999, 88888],
                }
            ),
            "not valid json {{{",
            json.dumps({"domain": "coding", "quality": 1, "keep_turn_ids": [99999]}),
        ]
        backend = MockBackend(responses)
        backend.start()

        events: list[Event] = []
        out_dir = tmp_path / "distilled"
        bundle = Curator(cfg, db, backend=backend).curate("coding", out_dir, emit=events.append)

        assert bundle.sft_count == 3
        assert set(bundle.kept_episode_ids) == {ep1, ep2, ep3}
        assert any("Rejected 2 hallucinated turn ID" in e.message for e in events)

        sft_rows = _read_jsonl(out_dir / "sft.jsonl")
        row_by_ep = {r["episode_id"]: r for r in sft_rows}

        # Episode 1 kept only turns [0] and [2] (dropped turn [1]), and stripped <hints>
        ep1_contents = [m["content"] for m in row_by_ep[ep1]["messages"]]
        assert all("<hints>" not in c and "</hints>" not in c and "Always pass -q" not in c for c in ep1_contents)
        assert not any("Noisy intermediate note" in c for c in ep1_contents)
        assert any("all 12 tests passed" in c for c in ep1_contents)

        # Episodes 2 and 3 fell back cleanly to deterministic selection
        assert any("Removed unused import" in m["content"] for m in row_by_ep[ep2]["messages"])
        assert any("Narrowed Optional" in m["content"] for m in row_by_ep[ep3]["messages"])

        assert strip_hints("Do X\n\n<hints>\n- #7: secret\n</hints>\n") == "Do X"
    finally:
        db.close()


def test_stage_c_replay_buffer_mixing_and_seq_limit(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, replay_ratio=0.25, max_seq_length=256)
    db = LucidDB(cfg.db_path)
    try:
        sid = db.create_session("Replay", tmp_path, "coding")

        # Seed 3 previously consolidated verified episodes
        old_ids: set[int] = set()
        for i in range(3):
            eid, _ = _add_episode(
                db,
                sid,
                "coding",
                f"Old consolidated task {i}",
                [
                    {"role": "user", "content": f"Old consolidated task {i}"},
                    {"role": "assistant", "content": f"Verified old solution {i}"},
                ],
                verifier_passed=True,
                curated_status="consolidated",
            )
            old_ids.add(eid)

        # Add 3 new pending episodes (one very long to exercise max_seq_length trimming)
        for i in range(3):
            long_body = ("x" * 2000) if i == 0 else f"New clean solution {i}"
            _add_episode(
                db,
                sid,
                "coding",
                f"New pending task {i}",
                [
                    {"role": "user", "content": f"New pending task {i}"},
                    {"role": "assistant", "content": long_body},
                ],
                verifier_passed=True,
            )

        out_dir = tmp_path / "replay_ds"
        bundle = Curator(cfg, db).curate("coding", out_dir)

        # 3 new + round(3 * 0.25 / 0.75) = 1 replay => 4 SFT total
        assert bundle.replay_count == 1
        assert bundle.sft_count == 4

        sft_rows = _read_jsonl(out_dir / "sft.jsonl")
        replay_rows = [r for r in sft_rows if r["is_replay"]]
        assert len(replay_rows) == 1
        assert replay_rows[0]["episode_id"] in old_ids

        for row in sft_rows:
            total_toks = sum(estimate_tokens(m["content"]) for m in row["messages"])
            assert total_toks <= cfg.sleep.max_seq_length + 12  # small margin for "[... trimmed]" marker
    finally:
        db.close()


def test_dream_orchestrator_end_to_end_promotion_and_memory_pruning(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, replay_ratio=0.0)
    db = LucidDB(cfg.db_path)
    gpu_lock = GpuLock(cfg.lock_path)
    try:
        sid = db.create_session("Work", tmp_path, "coding")
        kept_ep, _ = _add_episode(
            db,
            sid,
            "coding",
            "Write ok to flag.txt",
            [
                {"role": "user", "content": "Write ok to flag.txt"},
                {"role": "assistant", "content": "Created flag.txt with ok."},
            ],
            verifier_passed=True,
        )
        skipped_ep, _ = _add_episode(
            db,
            sid,
            "coding",
            "Aborted experiment",
            [{"role": "user", "content": "Aborted experiment"}],
            status="aborted",
            verifier_passed=None,
        )

        # Active memory linked to an eval case so RecallGate prunes it upon promotion
        mem_id = db.add_memory(
            "coding",
            "Write exact string 'ok' into flag.txt",
            trigger_type="path",
            trigger_value="flag.txt",
            source_episode_id=kept_ep,
        )
        verify_cmd = (
            f'"{sys.executable}" -c '
            '"import pathlib, sys; p = pathlib.Path(\'flag.txt\'); '
            'sys.exit(0 if p.is_file() and p.read_text(encoding=\'utf-8\').strip() == \'ok\' else 1)"'
        )
        db.add_eval_case(
            "coding",
            "Create flag.txt containing ok",
            verify_cmd,
            linked_memory_id=mem_id,
            is_anchor=True,
        )

        # Scripted backend handles both Stage B Curator calls and RecallGate WakeHarness calls
        def _handler(messages: list[dict[str, str]], json_schema: dict[str, Any] | None) -> InferenceResponse:
            if json_schema and "keep_turn_ids" in json_schema.get("properties", {}):
                # Force deterministic fallback or return quality=4 with empty/invalid to verify resilience
                return InferenceResponse(content=json.dumps({"domain": "coding", "quality": 4, "keep_turn_ids": []}))
            # WakeHarness step 1: create flag.txt; step 2: finish
            if not (tmp_path / "flag.txt").is_file():
                return InferenceResponse(
                    content="Creating flag.txt",
                    tool_calls=(
                        ToolCall(
                            name="patch_file",
                            arguments={"path": "flag.txt", "target": "", "replacement": "ok\n"},
                        ),
                    ),
                )
            return InferenceResponse(content="Created flag.txt with ok.")

        backend = MockBackend(_handler)
        backend.start()  # Warm backend before Sleep starts

        # Spy wrapper around SimulatedTrainer to assert strict VRAM handoff & GPU lock ownership
        inner_trainer = SimulatedTrainer(steps=6, delay_sec=0.0)
        observations: dict[str, Any] = {}

        class _SpyTrainer:
            def run(
                self,
                dataset_dir: Path,
                base_model_id: str,
                init_peft_path: Path | None,
                out_dir: Path,
                emit: Any = None,
            ) -> TrainArtifact:
                observations["backend_running_during_train"] = backend.is_running()
                observations["lock_owner_during_train"] = gpu_lock.owner
                observations["out_dir"] = out_dir
                return inner_trainer.run(dataset_dir, base_model_id, init_peft_path, out_dir, emit=emit)

        events: list[Event] = []
        orch = DreamOrchestrator(cfg, db, backend, _SpyTrainer(), gpu_lock=gpu_lock)
        result = orch.dream("coding", emit=events.append)

        # Verify strict GPU handoff
        assert observations["backend_running_during_train"] is False
        assert observations["lock_owner_during_train"] == "sleep"
        assert gpu_lock.owner is None
        assert observations["out_dir"].name == "v001"

        # Verify promotion, registration, loss curve, and artifacts
        assert result.status == "promoted"
        assert result.version == 1
        assert result.adapter_id is not None
        assert result.train is not None
        assert result.train.peft_path.is_dir()
        assert result.train.gguf_path is not None and result.train.gguf_path.is_file()
        assert len(result.train.loss_curve) == 6

        active = db.get_active_adapter("coding")
        assert active is not None
        assert active["id"] == result.adapter_id
        assert active["loss_curve"] == result.train.loss_curve

        # Verify Recall Gate pruned the linked memory
        assert result.eval_summary is not None
        assert result.eval_summary.promoted is True
        assert result.eval_summary.passed == 1
        assert mem_id in result.eval_summary.pruned_memory_ids
        assert db.list_memories(domain="coding", status="active") == []
        consolidated_mems = db.list_memories(domain="coding", status="consolidated")
        assert [m["id"] for m in consolidated_mems] == [mem_id]

        # Verify episode consolidation statuses
        assert db.get_episode(kept_ep)["curated_status"] == "consolidated"  # type: ignore[index]
        assert db.get_episode(skipped_ep)["curated_status"] == "skipped"  # type: ignore[index]

        # Verify backend restarted cleanly on the newly promoted adapter
        assert backend.is_running() is True
        assert backend.active_adapter() == result.train.gguf_path

        # Verify event stream coverage
        stages = {e.stage for e in events}
        assert {"curate", "distill", "train", "export", "eval", "system"}.issubset(stages)
        assert events[-1].stage == "system" and events[-1].kind == "done"

        # Second dream with no pending episodes skips cleanly
        second = orch.dream("coding")
        assert second.status == "skipped_no_data"
        assert second.adapter_id is None
        assert second.train is None
    finally:
        db.close()


def test_parse_event_line_handles_valid_and_noise() -> None:
    ev = Event(stage="train", kind="metric", message="step 1", data={"loss": 1.23})
    parsed = _parse_event_line(ev.to_json())
    assert parsed is not None
    assert parsed.stage == "train"
    assert parsed.kind == "metric"
    assert parsed.data["loss"] == 1.23
    assert _parse_event_line("UserWarning: ignoring non-json log line") is None
    assert _parse_event_line('{"incomplete": true}') is None
