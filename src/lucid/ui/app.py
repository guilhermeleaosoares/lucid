"""Main Textual application wiring shared Lucid runtime state and clinical sleep-lab screens."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re
from typing import Any

from textual import work
from textual.app import App
from textual.widgets import Input

from lucid.config import LucidConfig, load_config
from lucid.contracts import GpuTelemetry, InferenceBackend, InferenceResponse, Trainer
from lucid.db import LucidDB
from lucid.gpu_lock import GpuLock, read_gpu_telemetry
from lucid.harness import WakeHarness
from lucid.inference import LlamaServerBackend, MockBackend, clean_model_name, discover_gguf_models
from lucid.sleep import DreamOrchestrator
from lucid.tools import WorkspaceTools
from lucid.trainer import SimulatedTrainer, SubprocessQLoRATrainer
from lucid.ui.dream import DreamScreen
from lucid.ui.entry import EntryScreen
from lucid.ui.models import ModelsModal
from lucid.ui.palette import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    LUCID_DARK_THEME,
    LUCID_LIGHT_THEME,
    LucidPalette,
    detect_terminal_dark,
)
from lucid.ui.sessions import SessionsScreen
from lucid.ui.wake import WakeScreen


def _demo_responder(
    messages: list[dict[str, str]],
    json_schema: dict[str, Any] | None = None,
    _adapter: Path | None = None,
) -> InferenceResponse:
    """Contextual offline responder for `lucid --demo` Wake, /btw, and subagent turns."""
    last_user = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last_user = str(m.get("content") or "").strip()
            break
    prompt_line = last_user.splitlines()[0][:100] if last_user else "task"

    if json_schema is None:
        answer = (
            f"Demo side-note on '{prompt_line}': "
            "this answer runs out-of-band without changing your session transcript or folded state."
        )
        return InferenceResponse(content=answer, prompt_tokens=96, completion_tokens=28)

    if isinstance(json_schema.get("properties"), dict) and "keep_turn_ids" in json_schema["properties"]:
        ids = [int(m) for m in re.findall(r"-\s+id=(\d+)\b", last_user)]
        curated_json = json.dumps({"domain": "coding", "quality": 4, "keep_turn_ids": ids})
        return InferenceResponse(content=curated_json, prompt_tokens=120, completion_tokens=24)

    reasoning = f"Checking scope and constraints for '{prompt_line}' before producing a minimal answer."
    final_msg = (
        f"[demo] Inspected workspace for '{prompt_line}'. "
        "Verified minimal scope and prepared ready-to-consolidate summary. "
        "Use /accept to mark this episode ready for /dream."
    )
    payload = json.dumps({"thought": reasoning, "tool_call": None, "final": final_msg})
    return InferenceResponse(
        content=final_msg,
        tool_calls=(),
        reasoning=reasoning,
        prompt_tokens=160,
        completion_tokens=42,
        raw={"raw_json": payload},
    )


class LucidApp(App[None]):
    """Pure Textual clinical sleep-lab frontend for Lucid."""

    TITLE = "Lucid"
    CSS_PATH = Path(__file__).with_name("theme.tcss")

    def __init__(
        self,
        config: LucidConfig | None = None,
        *,
        domain: str | None = None,
        demo_mode: bool = False,
        db: LucidDB | None = None,
        backend: InferenceBackend | None = None,
        trainer: Trainer | None = None,
        harness: WakeHarness | None = None,
        orchestrator: DreamOrchestrator | None = None,
        gpu_lock: GpuLock | None = None,
        start_screen: str = "entry",
        theme_mode: str | None = None,
        control_file: Path | None = None,
    ) -> None:
        super().__init__()
        self._control_file = control_file
        self._control_offset = 0
        self._control_queue: list[str] = []
        self.register_theme(LUCID_LIGHT_THEME)
        self.register_theme(LUCID_DARK_THEME)
        self._theme_mode = (theme_mode or "auto").strip().lower()
        if self._theme_mode == "dark":
            self.theme = LUCID_DARK_THEME.name
        elif self._theme_mode == "light":
            self.theme = LUCID_LIGHT_THEME.name
        else:
            self._theme_mode = "auto"
            self.theme = LUCID_DARK_THEME.name if detect_terminal_dark() else LUCID_LIGHT_THEME.name

        self.config = config or load_config()
        self.domain = (domain or self.config.paths.default_domain).strip() or "coding"
        self.demo_mode = demo_mode
        self._start_screen = start_screen

        self._owns_db = db is None
        self.db = db or LucidDB(self.config.db_path)
        self.gpu_lock = gpu_lock or GpuLock(self.config.lock_path)
        self.tools = WorkspaceTools(
            self.config.workspace,
            self.config.tools,
            max_output_lines=self.config.context.tool_output_max_lines,
        )

        if backend is not None:
            self.backend = backend
        elif demo_mode:
            self.backend = MockBackend(_demo_responder)
        else:
            self.backend = LlamaServerBackend(self.config.model)

        if trainer is not None:
            self.trainer = trainer
        elif demo_mode:
            self.trainer = SimulatedTrainer(steps=20, delay_sec=0.02)
        else:
            self.trainer = SubprocessQLoRATrainer(
                self.config.sleep,
                base_gguf_path=self.config.model.gguf_path or None,
            )

        self.harness = harness or WakeHarness(
            self.config,
            self.db,
            self.backend,
            tools=self.tools,
            gpu_lock=self.gpu_lock,
        )
        self.orchestrator = orchestrator or DreamOrchestrator(
            self.config,
            self.db,
            self.backend,
            self.trainer,
            gpu_lock=self.gpu_lock,
            tools=self.tools,
        )
        self.last_telemetry = GpuTelemetry(
            available=False,
            name="Demo simulated GPU" if demo_mode else "Local CPU/Metal",
        )

    def on_mount(self) -> None:
        if self._start_screen == "dream":
            self.push_screen(DreamScreen(self.domain, auto_start=False))
        elif self._start_screen == "sessions":
            self.push_screen(SessionsScreen())
        else:
            self.push_screen(EntryScreen())
        if not self.demo_mode:
            self._probe_hardware()
        if self._control_file is not None:
            self.set_interval(0.25, self._poll_control_file)

    def _poll_control_file(self) -> None:
        """Read appended lines from an opt-in local control file and drive the live TUI."""
        if self._control_file is None:
            return
        if self._control_file.is_file():
            try:
                data = self._control_file.read_bytes()
            except OSError:
                data = b""
            if len(data) < self._control_offset:
                self._control_offset = 0
            if len(data) > self._control_offset:
                chunk = data[self._control_offset :].decode("utf-8", errors="ignore").lstrip("\ufeff")
                self._control_offset = len(data)
                for line in chunk.splitlines():
                    text = line.strip()
                    if text:
                        self._control_queue.append(text)
        if not self._control_queue:
            return
        try:
            scr = self.screen
        except Exception:  # noqa: BLE001
            return
        if isinstance(scr, WakeScreen) and scr._busy:
            return
        raw = self._control_queue.pop(0)
        action = ""
        text = raw
        if raw.startswith("{"):
            try:
                obj = json.loads(raw)
                if isinstance(obj, dict):
                    action = str(obj.get("action") or "").strip().lower()
                    text = str(obj.get("text") or "").strip()
            except json.JSONDecodeError:
                pass
        if action == "quit":
            self.exit()
            return
        if action == "dream_run" and isinstance(scr, DreamScreen):
            scr.action_run_dream()
            return
        if not text:
            return
        if isinstance(scr, EntryScreen):
            inp = scr.query_one("#entry-input", Input)
            inp.value = text
            inp.post_message(Input.Submitted(inp, text))
        elif isinstance(scr, WakeScreen):
            inp = scr.query_one("#wake-input", Input)
            inp.value = text
            inp.post_message(Input.Submitted(inp, text))

    def on_unmount(self) -> None:
        try:
            self.harness.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.backend.is_running():
                self.backend.stop()
        except Exception:  # noqa: BLE001
            pass
        if self._owns_db:
            self.db.close()

    @work(thread=True)
    def _probe_hardware(self) -> None:
        tel = read_gpu_telemetry(timeout_sec=1.5)
        self.last_telemetry = tel
        try:
            self.call_from_thread(self._refresh_current_screen)
        except RuntimeError:
            pass

    @property
    def palette(self) -> LucidPalette:
        return DARK_PALETTE if self.theme == LUCID_DARK_THEME.name else LIGHT_PALETTE

    def set_theme_mode(self, mode: str) -> str:
        norm = mode.strip().lower()
        if norm not in ("light", "dark", "auto"):
            raise ValueError(f"Unsupported theme '{mode}'. Use light, dark, or auto.")
        self._theme_mode = norm
        is_dark = detect_terminal_dark() if norm == "auto" else (norm == "dark")
        self.theme = LUCID_DARK_THEME.name if is_dark else LUCID_LIGHT_THEME.name
        self._refresh_current_screen(reload_content=True)
        return "dark" if is_dark else "light"

    def _refresh_current_screen(self, *, reload_content: bool = False) -> None:
        try:
            scr = self.screen
        except Exception:  # noqa: BLE001
            return
        if isinstance(scr, EntryScreen):
            scr.refresh_view()
        elif isinstance(scr, WakeScreen):
            if reload_content:
                scr.refresh_theme()
            else:
                scr.refresh_ledger()
        elif isinstance(scr, SessionsScreen):
            scr.refresh_view()
        elif isinstance(scr, DreamScreen):
            scr.refresh_view()

    def active_adapter_label(self, domain: str | None = None) -> str:
        dom = domain or self.domain
        active = self.db.get_active_adapter(dom)
        if active is None:
            return f"{dom} base"
        return f"{dom} v{active['version']}"

    def telemetry_text(self) -> str:
        tel = self.last_telemetry
        if tel.available and tel.vram_total_mb > 0:
            temp = f" {tel.temp_c}°C" if tel.temp_c is not None else ""
            return f"{tel.name}  {tel.vram_used_gb:.1f}/{tel.vram_total_gb:.1f}GB{temp}"
        return tel.name

    def calibration_summary(self, domain: str | None = None) -> dict[str, Any]:
        dom = domain or self.domain
        return {
            "workspace": self.config.workspace.name or str(self.config.workspace),
            "domain": dom,
            "adapter": self.active_adapter_label(dom),
            "model": self.config.model.base_name,
            "effort": self.harness.effort,
            "hardware": self.telemetry_text(),
            "ready_count": self.db.count_ready_episodes(dom),
            "demo_mode": self.demo_mode,
        }

    def _current_domain(self) -> str:
        try:
            scr = self.screen
        except Exception:  # noqa: BLE001
            return self.domain
        if isinstance(scr, WakeScreen):
            row = self.db.get_session(scr.session_id)
            if row and row.get("domain"):
                return str(row["domain"])
        elif isinstance(scr, DreamScreen):
            return scr.domain
        return self.domain

    def open_models(self) -> None:
        dom = self._current_domain()
        models = discover_gguf_models(self.config.workspace, self.config.model.gguf_path)
        validated = self.db.list_validated_adapters(dom)
        active = self.db.get_active_adapter(dom)
        active_id = int(active["id"]) if active is not None else None

        def _apply(choice: tuple[str, int | None, str] | None) -> None:
            if choice is None:
                return
            gguf_str, adapter_id, effort = choice
            old_gguf = self.config.model.gguf_path
            switched_base = bool(gguf_str and old_gguf and Path(gguf_str).resolve() != Path(old_gguf).resolve())
            if switched_base and adapter_id == active_id:
                adapter_id = None
            self.harness.set_effort(effort)
            new_model = replace(
                self.config.model,
                effort=effort,
                gguf_path=gguf_str,
                base_name=clean_model_name(Path(gguf_str)) if gguf_str else self.config.model.base_name,
            )
            self.config = replace(self.config, model=new_model)
            self.harness.config = self.config
            if gguf_str and hasattr(self.trainer, "base_gguf_path"):
                self.trainer.base_gguf_path = Path(gguf_str)  # type: ignore[attr-defined]
            if gguf_str and hasattr(self.backend, "set_model_path"):
                self.backend.set_model_path(Path(gguf_str))  # type: ignore[attr-defined]

            selected_ad = self.db.select_adapter(dom, adapter_id)
            desired_gguf = (
                Path(str(selected_ad["gguf_path"]))
                if selected_ad and str(selected_ad.get("gguf_path") or "").strip()
                and Path(str(selected_ad["gguf_path"])).is_file()
                else None
            )
            if self.backend.is_running() and self.backend.active_adapter() != desired_gguf:
                self.backend.stop()

            self._refresh_current_screen()
            ad_lbl = self.active_adapter_label(dom)
            self.notify(f"Active: {new_model.base_name} · {ad_lbl} ({effort} effort)")

        self.push_screen(
            ModelsModal(
                models=models,
                current_gguf=self.config.model.gguf_path,
                current_effort=self.harness.effort,
                domain=dom,
                adapters=validated,
                active_adapter_id=active_id,
                demo_mode=self.demo_mode,
            ),
            _apply,
        )

    def open_entry(self) -> None:
        while len(self.screen_stack) > 2 and not isinstance(self.screen, EntryScreen):
            self.pop_screen()
        if isinstance(self.screen, EntryScreen):
            self.screen.refresh_view()
        elif len(self.screen_stack) > 1:
            self.switch_screen(EntryScreen())
        else:
            self.push_screen(EntryScreen())

    def open_sessions(self) -> None:
        if isinstance(self.screen, SessionsScreen):
            self.screen.refresh_sessions()
            return
        self.push_screen(SessionsScreen())

    def open_wake(self, session_id: int, initial_prompt: str | None = None) -> None:
        target = WakeScreen(session_id, initial_prompt=initial_prompt)
        if isinstance(self.screen, WakeScreen):
            self.switch_screen(target)
        else:
            self.push_screen(target)

    def open_dream(self, domain: str | None = None, *, auto_start: bool = False) -> None:
        target = DreamScreen(domain or self.domain, auto_start=auto_start)
        if isinstance(self.screen, DreamScreen):
            self.switch_screen(target)
        else:
            self.push_screen(target)
