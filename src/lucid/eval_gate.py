"""Recall Gate: no-memory evaluation, anchor regression check, adapter promotion, and memory pruning."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any, Iterator

from lucid.config import LucidConfig
from lucid.contracts import EvalSummary, Event, EventSink, InferenceBackend
from lucid.db import LucidDB
from lucid.harness import WakeHarness
from lucid.tools import WorkspaceTools


class RecallGate:
    """Evaluates a candidate LoRA adapter with fast memory OFF before promoting or rolling back."""

    def __init__(
        self,
        config: LucidConfig,
        db: LucidDB,
        backend: InferenceBackend,
        tools: WorkspaceTools | None = None,
    ) -> None:
        self.config = config
        self.db = db
        self.backend = backend
        self.tools = tools or WorkspaceTools(
            config.workspace,
            config.tools,
            max_output_lines=config.context.tool_output_max_lines,
        )

    @staticmethod
    def _emit(
        emit: EventSink | None,
        kind: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        if emit is not None:
            emit(Event(stage="eval", kind=kind, message=message, data=data or {}))

    def evaluate_adapter(
        self,
        domain: str,
        candidate_adapter_id: int,
        *,
        emit: EventSink | None = None,
    ) -> EvalSummary:
        candidate = self.db.get_adapter(candidate_adapter_id)
        if candidate is None:
            raise KeyError(f"Adapter {candidate_adapter_id} not found")
        if candidate["domain"] != domain:
            raise ValueError(
                f"Adapter {candidate_adapter_id} belongs to domain '{candidate['domain']}', not '{domain}'"
            )

        active = self.db.get_active_adapter(domain)
        prev_adapter_id = int(active["id"]) if active is not None else None
        prev_results = self.db.get_eval_results(prev_adapter_id, domain)
        previous_passed = sum(1 for ok in prev_results.values() if ok)

        cases = self.db.list_eval_cases(domain)
        self._emit(
            emit,
            "status",
            f"Evaluating adapter v{candidate['version']} on {len(cases)} case(s) with memory OFF",
            {"adapter_id": candidate_adapter_id, "domain": domain, "cases": len(cases)},
        )

        was_running = self.backend.is_running()
        prev_backend_adapter = self.backend.active_adapter()
        cand_path = _resolve_adapter_path(candidate)

        results: dict[int, bool] = {}

        try:
            self.backend.start(cand_path)
            for case in cases:
                case_id = int(case["id"])
                t0 = time.perf_counter()

                with self._isolated_case_tools() as (case_workspace, case_tools):
                    setup_cmd = str(case["setup_cmd"] or "").strip()
                    if setup_cmd:
                        setup_res = case_tools.execute("run_cmd", {"command": setup_cmd}, read_only=False)
                        if not setup_res.ok:
                            duration_ms = int((time.perf_counter() - t0) * 1000)
                            self.db.record_eval_run(
                                candidate_adapter_id,
                                case_id,
                                False,
                                retries=0,
                                duration_ms=duration_ms,
                            )
                            results[case_id] = False
                            self._emit(
                                emit,
                                "error",
                                f"Eval case #{case_id} setup failed",
                                {"case_id": case_id, "error": setup_res.error or ""},
                            )
                            continue

                    eval_sid = self.db.create_session(
                        title=f"Eval case #{case_id}",
                        workspace_path=case_workspace,
                        domain=domain,
                        kind="subagent",
                        adapter_id=candidate_adapter_id,
                    )
                    case_harness = WakeHarness(self.config, self.db, self.backend, tools=case_tools)
                    try:
                        outcome = case_harness.run_task(
                            eval_sid,
                            case["prompt"],
                            verifier_cmd=case["verify_cmd"],
                            max_steps=12,
                            use_memory=False,
                            emit=emit,
                        )
                        self.db.mark_episodes_curated([outcome.episode_id], "skipped")
                    finally:
                        self.db.update_session(eval_sid, status="archived")

                duration_ms = int((time.perf_counter() - t0) * 1000)
                case_passed = bool(outcome.verifier_passed)
                retries = max(0, outcome.steps - 1)
                self.db.record_eval_run(
                    candidate_adapter_id,
                    case_id,
                    case_passed,
                    retries=retries,
                    duration_ms=duration_ms,
                )
                results[case_id] = case_passed
                self._emit(
                    emit,
                    "metric",
                    f"Eval case #{case_id}: {'PASS' if case_passed else 'FAIL'}",
                    {
                        "case_id": case_id,
                        "passed": case_passed,
                        "is_anchor": bool(case["is_anchor"]),
                        "duration_ms": duration_ms,
                    },
                )
        except Exception:
            self._restore_backend(was_running, prev_backend_adapter)
            raise

        total = len(cases)
        passed = sum(1 for ok in results.values() if ok)
        score = (passed / total) if total else 0.0
        anchor_regressions = sum(
            1
            for case in cases
            if case["is_anchor"]
            and prev_results.get(int(case["id"]), False)
            and not results.get(int(case["id"]), False)
        )

        promoted = (anchor_regressions == 0) and (passed >= previous_passed)
        pruned_memory_ids: list[int] = []

        if promoted:
            self.db.promote_adapter(candidate_adapter_id, score)
            active_mem_ids = {int(m["id"]) for m in self.db.list_memories(domain=domain, status="active")}
            failed_linked = {
                int(c["linked_memory_id"])
                for c in cases
                if c["linked_memory_id"] is not None and not results.get(int(c["id"]), False)
            }
            for case in cases:
                lid = case["linked_memory_id"]
                if lid is None:
                    continue
                mem_id = int(lid)
                if (
                    mem_id in active_mem_ids
                    and mem_id not in failed_linked
                    and results.get(int(case["id"]), False)
                    and mem_id not in pruned_memory_ids
                ):
                    pruned_memory_ids.append(mem_id)
            if pruned_memory_ids:
                self.db.mark_memories_consolidated(pruned_memory_ids, candidate_adapter_id)
        else:
            self.db.reject_adapter(candidate_adapter_id, score)
            self._restore_backend(was_running, prev_backend_adapter)

        summary = EvalSummary(
            adapter_id=candidate_adapter_id,
            domain=domain,
            version=int(candidate["version"]),
            total=total,
            passed=passed,
            previous_passed=previous_passed,
            anchor_regressions=anchor_regressions,
            promoted=promoted,
            pruned_memory_ids=pruned_memory_ids,
        )
        self._emit(
            emit,
            "done",
            f"Adapter v{summary.version} {'promoted' if promoted else 'rejected'} ({passed}/{total})",
            {
                "adapter_id": candidate_adapter_id,
                "passed": passed,
                "total": total,
                "previous_passed": previous_passed,
                "anchor_regressions": anchor_regressions,
                "promoted": promoted,
                "pruned_memory_ids": pruned_memory_ids,
            },
        )
        return summary

    @contextmanager
    def _isolated_case_tools(self) -> Iterator[tuple[Path, WorkspaceTools]]:
        """Run each Recall Gate case in a temp copy so candidate edits never mutate the real workspace."""
        skip = {".lucid", ".git", ".venv", "__pycache__", "node_modules", ".pytest_cache", ".tmp_pytest"}
        src = self.config.workspace.resolve()
        with tempfile.TemporaryDirectory(prefix="lucid_eval_") as tmp:
            dst = Path(tmp) / (src.name or "workspace")
            shutil.copytree(
                src,
                dst,
                ignore=lambda _dir, names: [n for n in names if n in skip],
            )
            sandbox_tools = WorkspaceTools(
                dst,
                self.config.tools,
                max_output_lines=self.config.context.tool_output_max_lines,
            )
            yield dst, sandbox_tools

    def _restore_backend(self, was_running: bool, prev_adapter: Path | None) -> None:
        if was_running:
            self.backend.start(prev_adapter)
        else:
            self.backend.stop()


def _resolve_adapter_path(adapter: dict[str, Any]) -> Path | None:
    gguf = str(adapter.get("gguf_path") or "").strip()
    if gguf:
        return Path(gguf)
    return None
