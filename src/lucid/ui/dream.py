"""Dream screen: keyboard-first clinical sleep consolidation chamber with adaptive Braille oscilloscope."""

from __future__ import annotations

from typing import Any

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import RichLog, Static

from lucid.contracts import EvalSummary, Event, GpuTelemetry
from lucid.gpu_lock import read_gpu_telemetry
from lucid.ui.braille import (
    render_oscilloscope,
    render_sparkline,
    render_synaptic_matrix,
)
from lucid.ui.palette import LucidPalette

_STAGES: tuple[tuple[str, str], ...] = (
    ("curate", "N1 Curation"),
    ("distill", "N2 Distillation"),
    ("train", "REM Weight Update"),
    ("eval", "Recall Gate"),
)

_STAGE_INDEX = {
    "curate": 0,
    "distill": 1,
    "train": 2,
    "export": 2,
    "eval": 3,
}


def _render_vram_bar(tel: GpuTelemetry, palette: LucidPalette, width: int = 20) -> Text:
    out = Text()
    if not tel.available or tel.vram_total_mb <= 0:
        out.append(f"{tel.name}\n", style=palette.ink)
        out.append("─" * width, style=palette.rule)
        out.append("\nno nvidia telemetry", style=palette.muted)
        return out
    ratio = max(0.0, min(1.0, tel.vram_used_mb / tel.vram_total_mb))
    filled = int(round(ratio * width))
    bar_style = palette.alert if ratio >= 0.9 else palette.cobalt
    temp_str = f"  {tel.temp_c}°C" if tel.temp_c is not None else ""
    out.append(f"{tel.name[:26]}\n", style=palette.ink)
    out.append("━" * filled, style=bar_style)
    out.append("─" * max(0, width - filled), style=palette.rule)
    out.append(f"\n{tel.vram_used_gb:.1f} / {tel.vram_total_gb:.1f} GB{temp_str}", style=palette.muted)
    return out


class DreamScreen(Screen[None]):
    """Keyboard-only sleep consolidation lab visualizing memory-to-weight transfer and live LoRA loss."""

    BINDINGS = [
        Binding("r", "run_dream", "Run cycle", show=False),
        Binding("enter", "run_dream", "Run cycle", show=False),
        Binding("escape", "go_back", "Return", show=False),
    ]

    def __init__(self, domain: str | None = None, *, auto_start: bool = False) -> None:
        super().__init__()
        self._domain = domain
        self._auto_start = auto_start
        self._dream_active = False
        self._started_runs = 0
        self._last_error: str | None = None
        self._last_status: str = ""
        self._stage_idx = -1
        self._live_loss: list[float] = []
        self._ghost_loss: list[float] = []
        self._plasticity: list[float] = []
        self._grad_norm = 0.0
        self._absorbed_ratio = 0.0
        self._step = 0
        self._target_version = 1
        self._active_memories: list[dict[str, Any]] = []
        self._pruned_ids: set[int] = set()
        self._last_summary: EvalSummary | None = None
        self._telemetry = GpuTelemetry(available=False, name="Local CPU/Metal")

    @property
    def domain(self) -> str:
        return self._domain or self.app.domain  # type: ignore[attr-defined]

    def _palette(self) -> LucidPalette:
        return self.app.palette  # type: ignore[attr-defined]

    def compose(self) -> ComposeResult:
        with Horizontal(classes="calibration-bar"):
            yield Static("Lucid", classes="cal-brand")
            yield Static("", id="dream-cal-domain", classes="cal-item")
            yield Static("", id="dream-cal-adapter", classes="cal-item")
            yield Static("", classes="cal-spacer")
            yield Static("standby", id="dream-cal-state", classes="cal-ready")

        with Horizontal(id="dream-stage-bar"):
            for idx, (_, label) in enumerate(_STAGES):
                yield Static(f"○ {label}", id=f"stage-pill-{idx}", classes="stage-pill")

        with Vertical(id="dream-body"):
            with Horizontal(id="dream-transfer-row"):
                with Vertical(id="dream-memories-col"):
                    yield Static("Working memory", classes="ledger-heading")
                    yield Static("", id="dream-memories-body")

                with Vertical(id="dream-matrix-col"):
                    yield Static("LoRA rank transfer", id="dream-matrix-heading", classes="ledger-heading")
                    yield Static("", id="dream-matrix-body")

                with Vertical(id="dream-adapter-col"):
                    yield Static("Adapter core", classes="ledger-heading")
                    yield Static("", id="dream-adapter-body")

            with Horizontal(id="dream-telemetry-row"):
                with Vertical(id="dream-scope-col"):
                    yield Static("Consolidation loss", id="dream-scope-heading", classes="ledger-heading")
                    yield Static("", id="dream-scope-body")

                with Vertical(id="dream-metrics-col"):
                    yield Static("Plasticity signal", classes="ledger-heading")
                    yield Static("", id="dream-spark-body")
                    yield Static("", classes="ledger-heading")
                    yield Static("GPU headroom", classes="ledger-heading")
                    yield Static("", id="dream-vram-body")

            with Horizontal(id="dream-bottom-row"):
                yield RichLog(id="dream-log", wrap=True, highlight=False, markup=False)
                with Vertical(id="dream-gate-col"):
                    yield Static("Recall gate", classes="ledger-heading")
                    yield Static("", id="dream-gate-body")

        yield Static("", id="dream-keybar", classes="keybar")

    def on_mount(self) -> None:
        self._load_baseline()
        self.refresh_view()
        if self._auto_start:
            self.action_run_dream()

    def refresh_view(self) -> None:
        p = self._palette()
        self._render_all()
        kb = Text()
        for k, d in (("r / Enter", "run consolidation cycle"), ("Esc", "return")):
            kb.append(k, style=f"bold {p.cobalt}")
            kb.append(f" {d}    ", style=p.muted)
        self.query_one("#dream-keybar", Static).update(kb)

    def _load_baseline(self) -> None:
        app = self.app  # type: ignore[assignment]
        dom = self.domain
        active = app.db.get_active_adapter(dom)
        self._ghost_loss = list(active["loss_curve"]) if active and active.get("loss_curve") else []
        self._target_version = app.db.next_adapter_version(dom)
        self._active_memories = app.db.list_memories(domain=dom, status="active")[:6]
        self._telemetry = app.last_telemetry

        summary = app.calibration_summary(domain=dom)
        self.query_one("#dream-cal-domain", Static).update(f"dream lab   {dom}")
        self.query_one("#dream-cal-adapter", Static).update(
            f"active {summary['adapter']}   target v{self._target_version}"
        )

    def _render_stages(self) -> None:
        for idx, (_, label) in enumerate(_STAGES):
            pill = self.query_one(f"#stage-pill-{idx}", Static)
            pill.remove_class("active", "done")
            if self._stage_idx > idx:
                pill.add_class("done")
                pill.update(f"● {label}")
            elif self._stage_idx == idx:
                pill.add_class("active")
                pill.update(f"◉ {label}")
            else:
                pill.update(f"○ {label}")

    def _render_transfer_field(self) -> None:
        p = self._palette()
        mem_txt = Text()
        if not self._active_memories:
            mem_txt.append("No active working memories.\nEpisodes still consolidate into weights.", style=p.muted)
        else:
            for m in self._active_memories[:4]:
                mid = int(m["id"])
                lesson = str(m["lesson"]).splitlines()[0]
                if len(lesson) > 26:
                    lesson = lesson[:25] + "…"
                if mid in self._pruned_ids:
                    mem_txt.append("✓ ", style=p.pass_c)
                    mem_txt.append(f"{lesson}\n", style=p.muted)
                else:
                    mem_txt.append("▸ ", style=p.cobalt)
                    mem_txt.append(f"{lesson}\n", style=p.ink)
        self.query_one("#dream-memories-body", Static).update(mem_txt)

        cfg = self.app.config.sleep  # type: ignore[attr-defined]
        pct = int(round(self._absorbed_ratio * 100))
        self.query_one("#dream-matrix-heading", Static).update(
            f"LoRA rank r={cfg.lora_r}  α={cfg.lora_alpha}  lock {pct}%"
        )
        matrix = render_synaptic_matrix(
            rows=4,
            cols=12,
            grad_norm=self._grad_norm,
            absorbed_ratio=self._absorbed_ratio,
            step=self._step,
            cobalt=p.cobalt,
            cobalt_mid=p.thought,
            ghost_color=p.ghost_trace,
            rule=p.rule,
        )
        self.query_one("#dream-matrix-body", Static).update(matrix)

        ad_txt = Text()
        ad_txt.append(f"{self.domain} v{self._target_version}\n", style=f"bold {p.cobalt}")
        status_lbl = "consolidating" if self._dream_active else ("locked" if self._absorbed_ratio >= 1.0 else "standby")
        ad_txt.append(f"state   {status_lbl}\n", style=p.ink)
        ad_txt.append(f"step    {self._step}\n", style=p.muted)
        ad_txt.append(f"grad    {self._grad_norm:.3f}\n", style=p.muted)
        if self._live_loss:
            ad_txt.append(f"loss    {self._live_loss[-1]:.3f}", style=p.cobalt)
        else:
            ad_txt.append("loss    —", style=p.muted)
        self.query_one("#dream-adapter-body", Static).update(ad_txt)

    def _render_telemetry(self) -> None:
        p = self._palette()
        legend = Text("Consolidation loss   ", style=p.muted)
        legend.append("━ live", style=p.cobalt)
        if self._ghost_loss:
            legend.append("   ━ prior cycle", style=p.ghost_trace)
        self.query_one("#dream-scope-heading", Static).update(legend)

        scope = render_oscilloscope(
            self._live_loss,
            self._ghost_loss or None,
            width=54,
            height=5,
            cobalt=p.cobalt,
            ghost_color=p.ghost_trace,
            rule=p.rule,
            muted=p.muted,
        )
        self.query_one("#dream-scope-body", Static).update(scope)

        spark_str = render_sparkline(self._plasticity, width=24)
        spark_txt = Text()
        spark_txt.append(spark_str + "\n", style=p.cobalt if self._plasticity else p.rule)
        if self._plasticity:
            spark_txt.append(f"latest {self._plasticity[-1]:.3f}  peak {max(self._plasticity):.3f}", style=p.muted)
        else:
            spark_txt.append("awaiting gradient trace", style=p.muted)
        self.query_one("#dream-spark-body", Static).update(spark_txt)

        self.query_one("#dream-vram-body", Static).update(_render_vram_bar(self._telemetry, p))

    def _render_gate(self, summary: EvalSummary | None = None, note: str = "") -> None:
        p = self._palette()
        active_summary = summary if summary is not None else self._last_summary
        out = Text()
        if active_summary is None:
            out.append(note or "Press r or Enter to begin sleep consolidation.", style=p.muted)
            self.query_one("#dream-gate-body", Static).update(out)
            return

        verdict = "Promoted" if active_summary.promoted else "Rejected"
        v_style = f"bold {p.pass_c}" if active_summary.promoted else f"bold {p.alert}"
        out.append(f"{verdict}  {active_summary.domain} v{active_summary.version}\n\n", style=v_style)
        out.append(f"Recall      {active_summary.passed} / {active_summary.total} ({int(active_summary.pass_rate * 100)}%)\n", style=p.ink)
        out.append(f"Previous    {active_summary.previous_passed} / {active_summary.total}\n", style=p.muted)
        out.append(
            f"Regressions {active_summary.anchor_regressions}\n",
            style=p.alert if active_summary.anchor_regressions else p.pass_c,
        )
        out.append(f"Pruned mem  {len(active_summary.pruned_memory_ids)}", style=p.cobalt)
        self.query_one("#dream-gate-body", Static).update(out)

    def _render_all(self) -> None:
        self._render_stages()
        self._render_transfer_field()
        self._render_telemetry()
        self._render_gate()

    def _append_log(self, stage: str, message: str, style: str | None = None) -> None:
        p = self._palette()
        log = self.query_one("#dream-log", RichLog)
        line = Text()
        line.append(f"{stage:<8} ", style=p.cobalt)
        line.append(message, style=style or p.ink)
        log.write(line)

    def _handle_event(self, event: Event) -> None:
        if not self.is_mounted:
            return
        p = self._palette()
        if event.stage in _STAGE_INDEX:
            idx = _STAGE_INDEX[event.stage]
            if idx > self._stage_idx:
                self._stage_idx = idx
                self._render_stages()

        if event.kind == "metric" and isinstance(event.data.get("loss"), (int, float)):
            loss = float(event.data["loss"])
            prev = self._live_loss[-1] if self._live_loss else loss
            self._live_loss.append(loss)
            delta = abs(prev - loss)
            gn = event.data.get("grad_norm")
            if isinstance(gn, (int, float)):
                self._grad_norm = float(gn)
                self._plasticity.append(float(gn))
            else:
                self._grad_norm = max(0.05, delta * 4.0)
                self._plasticity.append(self._grad_norm)

            vram_mb = event.data.get("vram_mb")
            if isinstance(vram_mb, (int, float)) and vram_mb > 0:
                if self._telemetry.available:
                    self._telemetry = GpuTelemetry(
                        available=True,
                        name=self._telemetry.name,
                        vram_used_mb=int(vram_mb),
                        vram_total_mb=self._telemetry.vram_total_mb,
                        temp_c=self._telemetry.temp_c,
                    )
                else:
                    self._telemetry = GpuTelemetry(
                        available=True,
                        name="Simulated 8GB GPU",
                        vram_used_mb=int(vram_mb),
                        vram_total_mb=8192,
                        temp_c=64,
                    )

            step = event.data.get("step")
            total_steps = event.data.get("total_steps") or event.data.get("steps")
            self._step = step if isinstance(step, int) else len(self._live_loss)
            if isinstance(total_steps, int) and total_steps > 0:
                self._absorbed_ratio = min(1.0, self._step / total_steps)
            elif self._live_loss:
                self._absorbed_ratio = min(0.95, len(self._live_loss) / max(8, len(self._live_loss) + 2))

            self._render_transfer_field()
            self._render_telemetry()
            return

        if event.kind == "memory":
            pruned = event.data.get("pruned_memory_ids") or event.data.get("memory_ids") or []
            if isinstance(pruned, list):
                self._pruned_ids.update(int(i) for i in pruned)
                self._render_transfer_field()

        style = p.alert if event.kind == "error" else (p.pass_c if event.kind == "done" else p.ink)
        if event.message:
            self._append_log(event.stage, event.message, style=style)

    def _safe_call(self, app: Any, fn: Any, *args: Any, **kwargs: Any) -> None:
        try:
            app.call_from_thread(fn, *args, **kwargs)
        except RuntimeError:
            pass
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"{fn.__name__}: {exc}"

    def action_run_dream(self) -> None:
        if self._dream_active:
            return
        self._dream_active = True
        self._started_runs += 1
        self._last_error = None
        self._last_status = "running"
        self._last_summary = None
        self._stage_idx = 0
        self._live_loss = []
        self._plasticity = []
        self._grad_norm = 0.0
        self._absorbed_ratio = 0.0
        self._step = 0
        self._pruned_ids = set()
        self._load_baseline()
        self.query_one("#dream-cal-state", Static).update("consolidating...")
        self._render_all()
        self._render_gate(note="Cycle running...")
        self._append_log("system", f"Starting consolidation cycle for domain '{self.domain}'.")
        self._dream_worker(self.app, self.domain)

    @work(thread=True)
    def _dream_worker(self, app: Any, domain: str) -> None:
        if not app.demo_mode:
            tel = read_gpu_telemetry(timeout_sec=1.0)
            self._safe_call(app, self._update_telemetry, tel)

        def _emit(ev: Event) -> None:
            self._safe_call(app, self._handle_event, ev)

        try:
            result = app.orchestrator.dream(domain, emit=_emit)
            self._safe_call(app, self._finish_dream, result, None)
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)
            self._safe_call(app, self._finish_dream, None, str(exc))

    def _update_telemetry(self, tel: GpuTelemetry) -> None:
        self._telemetry = tel
        self.app.last_telemetry = tel  # type: ignore[attr-defined]
        if self.is_mounted:
            self.query_one("#dream-vram-body", Static).update(_render_vram_bar(tel, self._palette()))

    def _finish_dream(self, result: Any, error: str | None) -> None:
        p = self._palette()
        self._dream_active = False
        self._last_error = error
        self._last_status = "error" if error is not None else str(getattr(result, "status", "done"))
        if not self.is_mounted:
            return

        if error is not None:
            self.query_one("#dream-cal-state", Static).update("halted")
            self._append_log("error", error, style=p.alert)
            self._render_gate(note=f"Cycle halted: {error}")
            return

        eval_summary: EvalSummary | None = getattr(result, "eval_summary", None)
        artifact = getattr(result, "train", None)
        if artifact is not None and not self._live_loss:
            curve = getattr(artifact, "loss_curve", None)
            if isinstance(curve, list) and curve:
                self._live_loss = [float(x) for x in curve]
                self._step = len(self._live_loss)

        if eval_summary is not None:
            self._last_summary = eval_summary
            self._stage_idx = len(_STAGES)
            self._absorbed_ratio = 1.0 if eval_summary.promoted else self._absorbed_ratio
            self._pruned_ids.update(eval_summary.pruned_memory_ids)
            self.query_one("#dream-cal-state", Static).update("promoted" if eval_summary.promoted else "rejected")
            self._render_stages()
            self._render_transfer_field()
            self._render_telemetry()
            self._render_gate(eval_summary)
            verdict = "Promoted" if eval_summary.promoted else "Rejected"
            self._append_log(
                "eval",
                f"{verdict} {eval_summary.domain} v{eval_summary.version} "
                f"({eval_summary.passed}/{eval_summary.total} passed, {len(eval_summary.pruned_memory_ids)} memories pruned).",
                style=p.pass_c if eval_summary.promoted else p.alert,
            )
        else:
            status = getattr(result, "status", "skipped_no_data")
            self.query_one("#dream-cal-state", Static).update("standby")
            msg = (
                "No eligible episodes ready for consolidation.\nMark a wake episode with /accept or pass a verifier first."
                if status == "skipped_no_data"
                else f"Cycle finished ({status})."
            )
            self._stage_idx = -1
            self._render_stages()
            self._render_transfer_field()
            self._render_telemetry()
            self._render_gate(note=msg)
            self._append_log("system", msg.replace("\n", " "), style=p.muted)

        self._load_baseline()

    def action_go_back(self) -> None:
        if len(self.app.screen_stack) > 1:
            self.app.pop_screen()
        else:
            self.app.open_entry()  # type: ignore[attr-defined]
