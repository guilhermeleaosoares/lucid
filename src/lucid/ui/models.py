"""Keyboard-only modal for selecting base GGUF models, validated Lucid LoRA versions, and reasoning effort."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import ListItem, ListView, Static

from lucid.config import EFFORT_PRESETS, VALID_EFFORTS
from lucid.inference import clean_model_name, gguf_total_size_bytes
from lucid.ui.palette import LucidPalette


class _ModelRow(ListItem):
    """Single row representing a local base GGUF model candidate."""

    def __init__(self, path: Path, palette: LucidPalette, *, is_current: bool) -> None:
        super().__init__()
        self.model_path = path
        self._palette = palette
        self._is_current = is_current

    def compose(self) -> ComposeResult:
        p = self._palette
        exists = self.model_path.is_file()
        size_lbl = f"{gguf_total_size_bytes(self.model_path) / (1024 ** 3):.2f} GB" if exists else "not downloaded"
        marker = "● " if self._is_current else "○ "
        line = Text()
        line.append(marker, style=p.cobalt if self._is_current else p.muted)
        line.append(f"{clean_model_name(self.model_path):<38}", style=p.ink if exists else p.muted)
        line.append(f"  {size_lbl}", style=p.pass_c if exists else p.alert)
        yield Static(line)


class _AdapterRow(ListItem):
    """Single row representing Base (no LoRA) or a Recall-Gate-validated Lucid adapter version."""

    def __init__(
        self,
        adapter: dict[str, Any] | None,
        palette: LucidPalette,
        *,
        is_current: bool,
    ) -> None:
        super().__init__()
        self.adapter_id: int | None = int(adapter["id"]) if adapter is not None else None
        self._adapter = adapter
        self._palette = palette
        self._is_current = is_current

    def compose(self) -> ComposeResult:
        p = self._palette
        marker = "● " if self._is_current else "○ "
        line = Text()
        line.append(marker, style=p.cobalt if self._is_current else p.muted)

        if self._adapter is None:
            line.append(f"{'Base (unadapted)':<24}", style=p.ink)
            line.append(f"{'no LoRA':<16}", style=p.muted)
            if self._is_current:
                line.append("  active", style=f"bold {p.cobalt}")
            yield Static(line)
            return

        ad = self._adapter
        label = f"{ad['domain']} v{ad['version']}"
        score_pct = int(round(float(ad.get("eval_score") or 0.0) * 100))
        gguf_raw = str(ad.get("gguf_path") or "").strip()
        gguf_file = Path(gguf_raw) if gguf_raw else None
        if gguf_file is not None and gguf_file.is_file():
            sz_mb = gguf_file.stat().st_size / (1024 * 1024)
            art_lbl = f"{sz_mb:.1f} MB gguf" if sz_mb >= 0.1 else "gguf"
            art_style = p.pass_c
        else:
            art_lbl = "peft only"
            art_style = p.muted

        line.append(f"{label:<24}", style=f"bold {p.ink}" if self._is_current else p.ink)
        line.append(f"recall {score_pct:>3}%   ", style=p.pass_c if score_pct >= 50 else p.muted)
        line.append(f"{art_lbl:<13}", style=art_style)
        if self._is_current:
            line.append(" active", style=f"bold {p.cobalt}")
        yield Static(line)


class ModelsModal(ModalScreen[tuple[str, int | None, str] | None]):
    """Pure keyboard selector for base GGUF model, validated Lucid adapter version, and effort."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False),
        Binding("enter", "apply", "Apply", show=False),
        Binding("tab", "switch_section", "Switch section", show=False),
        Binding("shift+tab", "switch_section", "Switch section", show=False),
        Binding("left", "prev_effort", "Lower effort", show=False),
        Binding("right", "next_effort", "Higher effort", show=False),
        Binding("1", "effort_low", "Low", show=False),
        Binding("2", "effort_medium", "Medium", show=False),
        Binding("3", "effort_high", "High", show=False),
    ]

    def __init__(
        self,
        models: list[Path],
        current_gguf: str,
        current_effort: str,
        *,
        domain: str = "coding",
        adapters: list[dict[str, Any]] | None = None,
        active_adapter_id: int | None = None,
        demo_mode: bool = False,
    ) -> None:
        super().__init__()
        self._models = models
        self._selected_gguf = current_gguf
        self._selected_effort = current_effort if current_effort in VALID_EFFORTS else "medium"
        self._domain = domain
        self._adapters = list(adapters or [])
        self._active_adapter_id = active_adapter_id
        self._selected_adapter_id = active_adapter_id
        self._demo_mode = demo_mode

    def _palette(self) -> LucidPalette:
        return self.app.palette  # type: ignore[attr-defined]

    def compose(self) -> ComposeResult:
        with Vertical(id="models-dialog"):
            yield Static("Models, adapted versions, and effort", id="modal-title")

            yield Static("Base model (models/*.gguf)", classes="ledger-heading")
            if self._models:
                yield ListView(id="models-list")
            else:
                yield Static(
                    "No local .gguf files found in models/.\n"
                    "Drop .gguf models into models/ to switch between them here.",
                    id="models-empty",
                    classes="muted",
                )

            yield Static(f"Lucid adapted version ({self._domain})", classes="ledger-heading")
            yield ListView(id="adapters-list")
            if not self._adapters:
                yield Static(
                    "No validated versions yet. Run /dream to train and validate your first adapter.",
                    id="adapters-empty",
                    classes="muted",
                )

            yield Static("Reasoning effort", classes="ledger-heading")
            yield Static("", id="models-effort-row")
            yield Static("", id="models-effort-desc", classes="muted")
            yield Static("", id="modal-keys")

    def on_mount(self) -> None:
        p = self._palette()
        models_lv: ListView | None = None
        if self._models:
            models_lv = self.query_one("#models-list", ListView)
            cur_norm = str(Path(self._selected_gguf).resolve()).lower() if self._selected_gguf else ""
            sel_idx = 0
            for idx, path in enumerate(self._models):
                is_cur = bool(cur_norm) and str(path.resolve()).lower() == cur_norm
                models_lv.append(_ModelRow(path, p, is_current=is_cur))
                if is_cur:
                    sel_idx = idx
            models_lv.index = sel_idx
            self._selected_gguf = str(self._models[sel_idx])

        adapters_lv = self.query_one("#adapters-list", ListView)
        adapters_lv.append(_AdapterRow(None, p, is_current=(self._active_adapter_id is None)))
        ad_sel_idx = 0
        for idx, ad in enumerate(self._adapters, start=1):
            is_cur = self._active_adapter_id is not None and int(ad["id"]) == self._active_adapter_id
            adapters_lv.append(_AdapterRow(ad, p, is_current=is_cur))
            if is_cur:
                ad_sel_idx = idx
        adapters_lv.index = ad_sel_idx

        # Focus adapted versions directly when validated adapters exist; otherwise base models.
        if self._adapters or models_lv is None:
            adapters_lv.focus()
        else:
            models_lv.focus()

        self._render_effort()
        keys = Text()
        hints = [("↑↓", "select")]
        if self._models:
            hints.append(("Tab", "section"))
        hints.extend([("←→ / 1-3", "effort"), ("Enter", "apply"), ("Esc", "cancel")])
        for k, d in hints:
            keys.append(k, style=f"bold {p.cobalt}")
            keys.append(f" {d}  ", style=p.muted)
        self.query_one("#modal-keys", Static).update(keys)

    def _render_effort(self) -> None:
        p = self._palette()
        row = Text()
        for idx, eff in enumerate(VALID_EFFORTS, start=1):
            active = eff == self._selected_effort
            if active:
                row.append(f"● {idx} {eff.capitalize()}", style=f"bold {p.cobalt}")
            else:
                row.append(f"○ {idx} {eff.capitalize()}", style=p.muted)
            row.append("     ")
        self.query_one("#models-effort-row", Static).update(row)

        preset = EFFORT_PRESETS[self._selected_effort]
        demo_note = "   (demo mode)" if self._demo_mode else ""
        self.query_one("#models-effort-desc", Static).update(
            f"{preset['hint']}  Max {preset['max_tokens']} tok, temp {preset['temperature']}.{demo_note}"
        )

    def _set_effort(self, effort: str) -> None:
        if effort in VALID_EFFORTS:
            self._selected_effort = effort
            self._render_effort()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, _ModelRow):
            self._selected_gguf = str(event.item.model_path)
        elif isinstance(event.item, _AdapterRow):
            self._selected_adapter_id = event.item.adapter_id

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, _ModelRow):
            self._selected_gguf = str(event.item.model_path)
            self.action_apply()
        elif isinstance(event.item, _AdapterRow):
            self._selected_adapter_id = event.item.adapter_id
            self.action_apply()

    def on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            self.action_apply()
            event.stop()

    def action_switch_section(self) -> None:
        if not self._models:
            return
        models_lv = self.query_one("#models-list", ListView)
        adapters_lv = self.query_one("#adapters-list", ListView)
        if models_lv.has_focus:
            adapters_lv.focus()
        else:
            models_lv.focus()

    def action_prev_effort(self) -> None:
        idx = VALID_EFFORTS.index(self._selected_effort)
        self._set_effort(VALID_EFFORTS[(idx - 1) % len(VALID_EFFORTS)])

    def action_next_effort(self) -> None:
        idx = VALID_EFFORTS.index(self._selected_effort)
        self._set_effort(VALID_EFFORTS[(idx + 1) % len(VALID_EFFORTS)])

    def action_effort_low(self) -> None:
        self._set_effort("low")

    def action_effort_medium(self) -> None:
        self._set_effort("medium")

    def action_effort_high(self) -> None:
        self._set_effort("high")

    def action_apply(self) -> None:
        self.dismiss((self._selected_gguf, self._selected_adapter_id, self._selected_effort))

    def action_cancel(self) -> None:
        self.dismiss(None)
