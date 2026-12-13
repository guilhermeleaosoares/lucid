"""Sleep cycle orchestrator: N1/N2 curation -> VRAM handoff & REM QLoRA -> Recall Gate."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from lucid.config import LucidConfig
from lucid.contracts import EvalSummary, Event, EventSink, InferenceBackend, TrainArtifact, Trainer
from lucid.curate import CuratedBundle, Curator
from lucid.db import LucidDB
from lucid.eval_gate import RecallGate
from lucid.gpu_lock import GpuLock
from lucid.tools import WorkspaceTools


@dataclass(frozen=True)
class DreamResult:
    domain: str
    adapter_id: int | None
    version: int | None
    curated: CuratedBundle
    train: TrainArtifact | None
    eval_summary: EvalSummary | None
    status: str  # "promoted" | "rejected" | "skipped_no_data"


def _emit(emit: EventSink | None, event: Event) -> None:
    if emit is not None:
        emit(event)


def _adapter_runtime_path(adapter: dict | None) -> Path | None:
    if not adapter:
        return None
    gguf = str(adapter.get("gguf_path") or "").strip()
    if gguf:
        return Path(gguf)
    return None


class DreamOrchestrator:
    """Runs one end-to-end Sleep Cycle for a domain with strict single-GPU handoff."""

    def __init__(
        self,
        config: LucidConfig,
        db: LucidDB,
        backend: InferenceBackend,
        trainer: Trainer,
        gpu_lock: GpuLock | None = None,
        tools: WorkspaceTools | None = None,
    ) -> None:
        self.config = config
        self.db = db
        self.backend = backend
        self.trainer = trainer
        self.gpu_lock = gpu_lock or GpuLock(config.lock_path)
        self.tools = tools

    def dream(
        self,
        domain: str,
        *,
        emit: EventSink | None = None,
    ) -> DreamResult:
        was_running = self.backend.is_running()
        prior_adapter = self.backend.active_adapter()
        version = self.db.next_adapter_version(domain)
        version_dir = self.config.adapters_dir / domain / f"v{version:03d}"
        dataset_dir = version_dir / "dataset"

        # 1. N1 Curation & N2 Distillation on warm backend (before stopping llama-server)
        _emit(
            emit,
            Event(
                stage="curate",
                kind="status",
                message=f"Starting Sleep Cycle for '{domain}' (target v{version:03d})",
                data={"domain": domain, "version": version},
            ),
        )
        curator = Curator(self.config, self.db, backend=self.backend)
        bundle = curator.curate(domain, dataset_dir, emit=emit)

        if bundle.sft_count == 0 and bundle.dpo_count == 0:
            self.db.mark_episodes_curated(bundle.skipped_episode_ids, "skipped")
            _emit(
                emit,
                Event(
                    stage="system",
                    kind="done",
                    message=f"Sleep skipped for '{domain}': no trainable episodes.",
                    data={
                        "domain": domain,
                        "status": "skipped_no_data",
                        "skipped_count": len(bundle.skipped_episode_ids),
                    },
                ),
            )
            return DreamResult(
                domain=domain,
                adapter_id=None,
                version=None,
                curated=bundle,
                train=None,
                eval_summary=None,
                status="skipped_no_data",
            )

        active_before = self.db.get_active_adapter(domain)
        parent_id = int(active_before["id"]) if active_before is not None else None
        init_peft: Path | None = None
        if active_before and active_before.get("peft_path"):
            cand_init = Path(str(active_before["peft_path"]))
            if cand_init.exists():
                init_peft = cand_init

        try:
            # 2. Stop Wake backend to free 100% VRAM -> acquire exclusive GPU lock -> REM QLoRA
            if self.backend.is_running():
                self.backend.stop()

            with self.gpu_lock.hold("sleep"):
                _emit(
                    emit,
                    Event(
                        stage="train",
                        kind="status",
                        message=f"GPU lock acquired (sleep); training {domain} v{version:03d}",
                        data={"domain": domain, "version": version, "owner": "sleep"},
                    ),
                )
                artifact = self.trainer.run(
                    dataset_dir=bundle.dataset_dir,
                    base_model_id=self.config.model.hf_model_id,
                    init_peft_path=init_peft,
                    out_dir=version_dir,
                    emit=emit,
                )

            # 3. Register candidate adapter with recorded loss curve
            candidate_id = self.db.register_adapter(
                domain,
                version,
                parent_id=parent_id,
                peft_path=artifact.peft_path,
                gguf_path=artifact.gguf_path or "",
                status="candidate",
                eval_score=0.0,
                loss_curve=artifact.loss_curve,
            )

            # 4. Recall Gate (evaluates candidate with fast memory OFF, promotes/rejects & prunes)
            gate = RecallGate(self.config, self.db, self.backend, tools=self.tools)
            eval_summary = gate.evaluate_adapter(domain, candidate_id, emit=emit)

            # Defensive sync in case a custom RecallGate stub did not update adapter status.
            cand_row = self.db.get_adapter(candidate_id)
            if eval_summary.promoted and cand_row and cand_row["status"] != "active":
                self.db.promote_adapter(candidate_id, eval_summary.pass_rate)
            elif not eval_summary.promoted and cand_row and cand_row["status"] != "rejected":
                self.db.reject_adapter(candidate_id, eval_summary.pass_rate)

            # 5. Update episode consolidation states
            status = "promoted" if eval_summary.promoted else "rejected"
            kept_status = "consolidated" if eval_summary.promoted else "curated"
            self.db.mark_episodes_curated(bundle.kept_episode_ids, kept_status)
            self.db.mark_episodes_curated(bundle.skipped_episode_ids, "skipped")
        finally:
            self._reconcile_backend(domain, was_running=was_running, prior_adapter=prior_adapter)

        _emit(
            emit,
            Event(
                stage="system",
                kind="done",
                message=f"Sleep Cycle complete for '{domain}': {status} (v{version:03d})",
                data={
                    "domain": domain,
                    "adapter_id": candidate_id,
                    "version": version,
                    "status": status,
                    "sft_count": bundle.sft_count,
                    "dpo_count": bundle.dpo_count,
                    "replay_count": bundle.replay_count,
                    "passed": eval_summary.passed,
                    "total": eval_summary.total,
                    "pruned_memory_ids": list(eval_summary.pruned_memory_ids),
                },
            ),
        )
        return DreamResult(
            domain=domain,
            adapter_id=candidate_id,
            version=version,
            curated=bundle,
            train=artifact,
            eval_summary=eval_summary,
            status=status,
        )

    def _reconcile_backend(
        self,
        domain: str,
        *,
        was_running: bool,
        prior_adapter: Path | None,
    ) -> None:
        """Leave backend stopped if it was stopped before Dream, or running on the active adapter."""
        if not was_running:
            if self.backend.is_running():
                self.backend.stop()
            return

        active = self.db.get_active_adapter(domain)
        desired = _adapter_runtime_path(active) if active is not None else prior_adapter
        if not self.backend.is_running():
            self.backend.start(desired)
        elif self.backend.active_adapter() != desired:
            self.backend.stop()
            self.backend.start(desired)
