"""Wake screen: original 2-column clinical transcript + right ledger, keyboard-only controls, and multi-turn /btw."""

from __future__ import annotations

import threading
from typing import Any

from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Input, RichLog, Static

from lucid.context import estimate_tokens
from lucid.contracts import Event
from lucid.ui.palette import LucidPalette
from lucid.ui.sessions import ConfirmModal

_WAKE_COMMANDS: tuple[tuple[str, str], ...] = (
    ("/btw", "Ask an isolated side question (or /btw clear)"),
    ("/fork", "Branch this session into a new fork"),
    ("/subagent", "Run an isolated read-only research subagent"),
    ("/accept", "Mark the last episode accepted for /dream"),
    ("/reject", "Mark the last episode rejected"),
    ("/models", "Switch local GGUF model or reasoning effort"),
    ("/skills", "List or install skills (/skills [install <src>])"),
    ("/mcp", "List or test MCP servers (/mcp [test <name>])"),
    ("/effort", "Set reasoning effort: low | medium | high"),
    ("/compact", "Compact session context into a rolling checkpoint"),
    ("/theme", "Switch theme: auto | light | dark"),
    ("/sessions", "Manage, reopen, or delete sessions"),
    ("/dream", "Open the sleep consolidation chamber"),
    ("/new", "Start a new session"),
    ("/delete", "Delete the current session"),
    ("/clear", "Clear visible transcript view"),
)


def _render_budget_bar(used: int, budget: int, palette: LucidPalette, width: int = 26) -> Text:
    ratio = max(0.0, min(1.0, (used / budget) if budget > 0 else 0.0))
    filled = int(round(ratio * width))
    empty = max(0, width - filled)
    bar_style = palette.alert if ratio >= 0.9 else (palette.cyan if ratio >= 0.75 else palette.cobalt)
    t = Text()
    t.append("━" * filled, style=bar_style)
    t.append("─" * empty, style=palette.rule)
    t.append(f"\n{used:,} / {budget:,} tok ({int(ratio * 100)}%)", style=palette.muted)
    return t


def _extract_outcome_text(outcome: Any) -> str:
    for attr in ("final_answer", "final_text", "answer", "response", "content", "summary"):
        val = getattr(outcome, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


class WakeScreen(Screen[None]):
    """Keyboard-only 2-column clinical wake screen with transcript, isolated /btw side chat, and right ledger."""

    BINDINGS = [
        Binding("escape", "dismiss_or_back", "Dismiss / Back", show=False),
        Binding("ctrl+b", "toggle_side_chat", "Side chat", show=False),
        Binding("ctrl+m", "open_models", "Models", show=False),
        Binding("ctrl+s", "open_sessions", "Sessions", show=False),
        Binding("ctrl+d", "open_dream", "Dream", show=False),
    ]

    def __init__(self, session_id: int, initial_prompt: str | None = None) -> None:
        super().__init__()
        self.session_id = session_id
        self._initial_prompt = initial_prompt
        self._busy = False
        self._cancel_event: threading.Event | None = None
        self._side_mode = False
        self._last_error: str | None = None
        self._last_episode_id: int | None = None
        self._injected_memory_ids: list[int] = []
        self._btw_history: list[dict[str, str]] = []
        self._tokens_used = 0

    def _palette(self) -> LucidPalette:
        return self.app.palette  # type: ignore[attr-defined]

    def compose(self) -> ComposeResult:
        with Horizontal(classes="calibration-bar"):
            yield Static("Lucid", classes="cal-brand")
            yield Static("", id="wake-cal-session", classes="cal-item")
            yield Static("", id="wake-cal-adapter", classes="cal-item")
            yield Static("", classes="cal-spacer")
            yield Static("", id="wake-cal-ready", classes="cal-ready")

        with Horizontal(id="wake-main"):
            with Vertical(id="wake-left"):
                yield RichLog(id="wake-transcript", wrap=True, highlight=False, markup=False)

                with Vertical(id="wake-btw-panel"):
                    yield Static(
                        "Side chat (isolated)    ^B toggle prompt    /btw clear    Esc close",
                        id="wake-btw-header",
                    )
                    yield RichLog(id="wake-btw-log", wrap=True, highlight=False, markup=False)

                yield Static("", id="wake-status-line")
                yield Static("", id="wake-cmd-suggest", classes="cmd-suggest")

                with Vertical(id="wake-input-wrap"):
                    with Horizontal(id="wake-prompt-box", classes="prompt-box"):
                        yield Static("❯", id="wake-prompt-glyph", classes="prompt-glyph")
                        yield Input(
                            placeholder="Enter task or /btw /fork /subagent /accept /models /sessions /dream",
                            id="wake-input",
                            classes="prompt-input",
                        )

            with Vertical(id="wake-ledger"):
                yield Static("Working memory (0 / 3)", id="ledger-mem-title", classes="ledger-heading")
                yield Static("", id="ledger-mem-body", classes="ledger-body")
                yield Static("", classes="ledger-sep")
                yield Static("Context budget", id="ledger-budget-title", classes="ledger-heading")
                yield Static("", id="ledger-budget-body", classes="ledger-body")
                yield Static("", classes="ledger-sep")
                yield Static("Hardware baseline", id="ledger-hw-title", classes="ledger-heading")
                yield Static("", id="ledger-hw-body", classes="ledger-body")

        yield Static("", id="wake-keybar", classes="keybar")

    def on_mount(self) -> None:
        self._load_session_history()
        self.refresh_ledger()
        self.query_one("#wake-input", Input).focus()
        if self._initial_prompt:
            prompt = self._initial_prompt
            self._initial_prompt = None
            self._dispatch_input(prompt)

    def on_screen_resume(self) -> None:
        self.refresh_ledger()
        self.query_one("#wake-input", Input).focus()

    def refresh_theme(self) -> None:
        """Re-render transcript, side chat, ledger, and keybar after a light/dark switch."""
        self._load_session_history()
        btw_log = self.query_one("#wake-btw-log", RichLog)
        btw_log.clear()
        for i in range(0, len(self._btw_history), 2):
            q = self._btw_history[i]["content"]
            a = self._btw_history[i + 1]["content"] if i + 1 < len(self._btw_history) else ""
            self._render_btw_entry(q, a)
        self.refresh_ledger()

    def _session_row(self) -> dict[str, Any]:
        row = self.app.db.get_session(self.session_id)  # type: ignore[attr-defined]
        if row is None:
            return {"id": self.session_id, "title": "Session", "domain": self.app.domain}  # type: ignore[attr-defined]
        return row

    def _load_session_history(self) -> None:
        app = self.app  # type: ignore[assignment]
        p = self._palette()
        log = self.query_one("#wake-transcript", RichLog)
        log.clear()

        episodes = app.db.list_episodes(session_id=self.session_id, kind="task")
        self._last_episode_id = int(episodes[-1]["id"]) if episodes else None

        turns = app.db.get_session_turns(self.session_id, include_btw=False, limit=60)
        if not turns:
            log.write(Text("Ready. Type a task below, press ^B for side chat, or type / for commands.", style=p.muted))
            self._tokens_used = 0
            return

        total_tok = 0
        for t in turns:
            role = str(t["role"])
            content = str(t.get("content") or "")
            total_tok += int(t.get("token_est") or estimate_tokens(content))
            if t.get("injected_memory_ids"):
                self._injected_memory_ids = [int(i) for i in t["injected_memory_ids"]]
            if role == "user":
                self._write_user_line(content)
            elif role == "tool":
                tname = str(t.get("tool_name") or "tool")
                shown = str(t.get("tool_output_shown") or content)
                first = shown.strip().splitlines()[0][:100] if shown.strip() else "ok"
                self._write_tool_result(tname, first, ok=True)
            elif role == "assistant":
                if t.get("tool_name"):
                    if content.strip():
                        self._write_thought_line(content)
                else:
                    self._write_assistant_line(content)
        self._tokens_used = min(total_tok, app.config.context.active_budget_tokens)

    def _write_user_line(self, text: str) -> None:
        p = self._palette()
        log = self.query_one("#wake-transcript", RichLog)
        for line in (text.strip() or "").splitlines():
            block = Text()
            block.append("│ ", style=f"bold {p.cobalt}")
            block.append(line, style=f"bold {p.ink}")
            log.write(block)

    def _write_assistant_line(self, text: str) -> None:
        p = self._palette()
        log = self.query_one("#wake-transcript", RichLog)
        log.write(Text(text.strip() or "(no response)", style=p.ink))
        log.write(Text(""))

    def _write_tool_call(self, tool_name: str, summary: str) -> None:
        p = self._palette()
        log = self.query_one("#wake-transcript", RichLog)
        block = Text()
        block.append("  ● ", style=p.cobalt)
        block.append(f"{tool_name:<11}", style=f"bold {p.ink}")
        block.append(summary.strip().splitlines()[0][:88], style=p.muted)
        log.write(block)

    def _write_tool_result(self, tool_name: str, summary: str, *, ok: bool = True) -> None:
        p = self._palette()
        log = self.query_one("#wake-transcript", RichLog)
        block = Text()
        block.append("  ✓ " if ok else "  ✗ ", style=p.pass_c if ok else p.alert)
        block.append(f"{tool_name:<11}", style=p.muted)
        block.append(summary.strip().splitlines()[0][:88], style=p.muted if ok else p.alert)
        log.write(block)

    def _write_thought_line(self, thought: str) -> None:
        p = self._palette()
        log = self.query_one("#wake-transcript", RichLog)
        cleaned = thought.strip()
        if not cleaned:
            return
        for line in cleaned.splitlines()[:6]:
            block = Text()
            block.append("  ┊ ", style=p.thought)
            block.append(line, style=f"italic {p.muted}")
            log.write(block)

    def _write_system_note(self, text: str, style: str | None = None) -> None:
        p = self._palette()
        log = self.query_one("#wake-transcript", RichLog)
        log.write(Text(f"  {text}", style=style or p.muted))

    def refresh_ledger(self) -> None:
        app = self.app  # type: ignore[assignment]
        p = self._palette()
        row = self._session_row()
        domain = str(row["domain"])
        title = str(row["title"])
        if len(title) > 36:
            title = title[:35] + "…"
        summary = app.calibration_summary(domain=domain)

        self.query_one("#wake-cal-session", Static).update(f"session {title}")
        self.query_one("#wake-cal-adapter", Static).update(
            f"adapter {summary['adapter']}   {summary['model']} ({summary['effort']})"
        )
        self.query_one("#wake-cal-ready", Static).update(f"{summary['ready_count']} ready")

        # Working memory ledger
        budget = app.config.context.active_budget_tokens
        max_mem = app.config.context.max_active_memories
        active_mems = app.db.list_memories(domain=domain, status="active")
        shown_mems = active_mems[:max_mem]

        self.query_one("#ledger-mem-title", Static).update(f"Working memory ({len(shown_mems)} / {max_mem})")
        mem_text = Text()
        if not shown_mems:
            mem_text.append("No active memories.\nLessons captured after errors appear here.", style=p.muted)
        else:
            injected = set(self._injected_memory_ids)
            for idx, m in enumerate(shown_mems):
                if idx:
                    mem_text.append("\n")
                mid = int(m["id"])
                marker = "● " if mid in injected else "○ "
                lesson = str(m["lesson"]).splitlines()[0]
                if len(lesson) > 28:
                    lesson = lesson[:27] + "…"
                mem_text.append(marker, style=p.cobalt if mid in injected else p.muted)
                mem_text.append(lesson, style=p.ink)
        self.query_one("#ledger-mem-body", Static).update(mem_text)

        # Context budget
        self.query_one("#ledger-budget-body", Static).update(_render_budget_bar(self._tokens_used, budget, p, width=26))

        # Hardware baseline
        tel = app.last_telemetry
        hw = Text()
        if tel.available and tel.vram_total_mb > 0:
            temp = f" {tel.temp_c}°C" if tel.temp_c is not None else ""
            hw.append(f"{tel.name}\n", style=f"bold {p.ink}")
            hw.append(f"{tel.vram_used_gb:.1f}/{tel.vram_total_gb:.1f}GB{temp}\n", style=p.ink)
        else:
            hw.append(f"{tel.name}\n", style=f"bold {p.ink}")
        hw.append(f"{summary['model']} ({summary['effort']})", style=p.muted)
        self.query_one("#ledger-hw-body", Static).update(hw)

        # Bottom keyboard-only hint bar
        kb = Text()
        for k, d in (
            ("^B", "side chat"),
            ("^M", "models"),
            ("^S", "sessions"),
            ("^D", "dream"),
            ("Tab", "complete /cmd"),
            ("Esc", "back"),
        ):
            kb.append(k, style=f"bold {p.cobalt}")
            kb.append(f" {d}   ", style=p.muted)
        self.query_one("#wake-keybar", Static).update(kb)

    def _set_side_mode(self, active: bool) -> None:
        self._side_mode = active
        box = self.query_one("#wake-prompt-box", Horizontal)
        glyph = self.query_one("#wake-prompt-glyph", Static)
        inp = self.query_one("#wake-input", Input)
        panel = self.query_one("#wake-btw-panel", Vertical)
        if active:
            box.add_class("side-mode")
            glyph.add_class("side-mode")
            glyph.update("btw ❯")
            inp.placeholder = "Ask an isolated side question (^B or Esc to return)"
            panel.add_class("visible")
        else:
            box.remove_class("side-mode")
            glyph.remove_class("side-mode")
            glyph.update("❯")
            inp.placeholder = "Enter task or /btw /fork /subagent /accept /models /sessions /dream"

    def _render_btw_entry(self, question: str, answer: str, *, is_error: bool = False) -> None:
        p = self._palette()
        log = self.query_one("#wake-btw-log", RichLog)
        q_line = Text()
        q_line.append("btw ❯ ", style=f"bold {p.cyan}")
        q_line.append(question.strip(), style=f"bold {p.ink}")
        log.write(q_line)
        log.write(Text(answer.strip() or "(no answer)", style=p.alert if is_error else p.ink))
        log.write(Text(""))

    def _append_btw(self, question: str, answer: str, *, is_error: bool = False) -> None:
        panel = self.query_one("#wake-btw-panel", Vertical)
        self._render_btw_entry(question, answer, is_error=is_error)
        panel.add_class("visible")

    def _hide_btw(self) -> bool:
        panel = self.query_one("#wake-btw-panel", Vertical)
        changed = False
        if self._side_mode:
            self._set_side_mode(False)
            changed = True
        if panel.has_class("visible"):
            panel.remove_class("visible")
            changed = True
        return changed

    def _set_status(self, message: str) -> None:
        self.query_one("#wake-status-line", Static).update(message)

    def _update_command_hints(self, value: str) -> None:
        box = self.query_one("#wake-cmd-suggest", Static)
        stripped = value.strip()
        if not stripped.startswith("/") or " " in stripped:
            box.remove_class("visible")
            return
        matches = [(c, d) for c, d in _WAKE_COMMANDS if c.startswith(stripped.lower())]
        if not matches:
            box.remove_class("visible")
            return
        p = self._palette()
        out = Text()
        for idx, (cmd, desc) in enumerate(matches[:6]):
            if idx:
                out.append("\n")
            out.append(f"{cmd:<11}", style=f"bold {p.cobalt}")
            out.append(desc, style=p.muted)
        box.update(out)
        box.add_class("visible")

    def _handle_event(self, event: Event) -> None:
        if not self.is_mounted:
            return
        p = self._palette()
        if event.data.get("side_chat"):
            if event.kind == "status":
                self._set_status(event.message)
            return
        if event.kind == "thought":
            self._write_thought_line(event.message)
        elif event.kind == "tool":
            tname = str(event.data.get("tool") or event.data.get("tool_name") or "tool")
            self._write_tool_call(tname, event.message)
        elif event.kind == "tool_result":
            tname = str(event.data.get("tool") or "tool")
            self._write_tool_result(tname, event.message, ok=bool(event.data.get("ok", True)))
        elif event.kind == "memory":
            mids = event.data.get("memory_ids") or event.data.get("injected_memory_ids")
            if isinstance(mids, list):
                self._injected_memory_ids = [int(i) for i in mids]
            self.refresh_ledger()
        elif event.kind in ("status", "metric"):
            tok = event.data.get("total_tokens") or event.data.get("tokens")
            if isinstance(tok, int):
                self._tokens_used = tok
                self.refresh_ledger()
            if event.data.get("compacted"):
                self._write_system_note(f"◈ {event.message}", style=p.cyan)
            self._set_status(event.message)
        elif event.kind == "error":
            if not event.message.startswith("Episode #"):
                tname = str(event.data.get("tool") or "")
                if tname:
                    self._write_tool_result(tname, event.message, ok=False)
                else:
                    self._write_system_note(f"Error: {event.message}", style=p.alert)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "wake-input":
            self._update_command_hints(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "wake-input":
            return
        raw = event.value.strip()
        event.input.value = ""
        self.query_one("#wake-cmd-suggest", Static).remove_class("visible")
        if not raw:
            return
        self._dispatch_input(raw)

    def on_key(self, event: events.Key) -> None:
        inp = self.query_one("#wake-input", Input)
        if event.key == "tab" and inp.has_focus:
            val = inp.value.strip()
            if val.startswith("/") and " " not in val:
                matches = [c for c, _ in _WAKE_COMMANDS if c.startswith(val.lower())]
                if matches:
                    suffix = " " if matches[0] in ("/btw", "/fork", "/subagent", "/effort", "/theme", "/new", "/skills", "/mcp") else ""
                    inp.value = matches[0] + suffix
                    inp.cursor_position = len(inp.value)
                    event.stop()

    def _dispatch_input(self, raw: str) -> None:
        app = self.app  # type: ignore[assignment]
        p = self._palette()
        row = self._session_row()
        domain = str(row["domain"])

        if raw == "/sessions":
            app.open_sessions()
            return
        if raw == "/models":
            app.open_models()
            return
        if raw == "/skills" or raw.startswith("/skills "):
            arg = raw[7:].strip()
            if arg.lower().startswith("install "):
                src = arg[8:].strip().strip('"').strip("'")
                try:
                    info = app.harness.skills.install_skill(src)
                    self._write_system_note(f"◈ Installed skill '{info.name}' ({info.scope}) at {info.path.name}", style=p.pass_c)
                except Exception as exc:  # noqa: BLE001
                    self._write_system_note(f"Skill install failed: {exc}", style=p.alert)
                return
            skills = app.harness.skills.list_skills()
            if not skills:
                self._write_system_note("No skills available.")
            else:
                self._write_system_note("Available skills (loaded on demand via load_skill):", style=p.cobalt)
                for s in skills:
                    self._write_system_note(f"  {s.name} [{s.scope}] — {s.description}")
            return
        if raw == "/mcp" or raw.startswith("/mcp "):
            arg = raw[4:].strip()
            if arg.lower().startswith("test "):
                name = arg[5:].strip()
                ok, msg, tools = app.harness.mcp.test_server(name)
                self._write_system_note(msg, style=p.pass_c if ok else p.alert)
                for t in tools[:10]:
                    self._write_system_note(f"  - {t.exposed_name}: {t.description}")
                return
            servers = app.harness.mcp.list_servers()
            if not servers:
                self._write_system_note("No MCP servers configured. Ask Lucid to install an MCP or edit .lucid/mcp.json.")
            else:
                self._write_system_note("Configured MCP servers (.lucid/mcp.json):", style=p.cobalt)
                for s in servers:
                    target = s.url if s.transport == "http" else " ".join([s.command, *s.args])
                    self._write_system_note(f"  {s.name} [{s.scope}, {s.transport}] — {target}")
            return
        if raw == "/clear":
            self.query_one("#wake-transcript", RichLog).clear()
            return
        if raw == "/compact":
            if self._busy:
                self._set_status("Wait for the current turn to finish before compacting.")
                return
            summary = app.harness.compact_session(self.session_id)
            self._tokens_used = estimate_tokens(summary)
            self._write_system_note("◈ Compacted session context into rolling checkpoint.", style=p.cyan)
            self.refresh_ledger()
            return
        if raw == "/theme" or raw.startswith("/theme "):
            arg = raw[6:].strip().lower()
            if not arg:
                arg = "light" if app.palette.dark else "dark"
            try:
                resolved = app.set_theme_mode(arg)
                self.notify(f"Theme set to {arg} ({resolved})")
            except ValueError as exc:
                self._set_status(str(exc))
            return
        if raw.startswith("/effort"):
            level = raw[7:].strip().lower()
            try:
                app.harness.set_effort(level)
                self._write_system_note(f"Reasoning effort set to {level}.", style=p.cobalt)
                self.refresh_ledger()
            except ValueError:
                self._set_status("Usage: /effort low | medium | high")
            return
        if raw == "/delete":
            self._confirm_delete_current()
            return
        if raw == "/dream" or raw.startswith("/dream "):
            parts = raw.split(maxsplit=1)
            target_domain = parts[1].strip() if len(parts) > 1 and parts[1].strip() else domain
            app.open_dream(target_domain)
            return
        if raw == "/new" or raw.startswith("/new "):
            parts = raw.split(maxsplit=1)
            title = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "Untitled session"
            active_ad = app.db.get_active_adapter(domain)
            ad_id = int(active_ad["id"]) if active_ad else None
            sid = app.db.create_session(title=title, workspace_path=app.config.workspace, domain=domain, adapter_id=ad_id)
            app.open_wake(sid)
            return
        if raw == "/fork" or raw.startswith("/fork "):
            parts = raw.split(maxsplit=1)
            fork_title = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
            new_sid = app.harness.fork_session(self.session_id, title=fork_title)
            self.notify("Forked session")
            app.open_wake(new_sid)
            return
        if raw == "/accept":
            if self._last_episode_id is None:
                self._write_system_note("No completed episode to mark accepted.")
                return
            app.harness.set_user_signal(self._last_episode_id, "accepted")
            self._write_system_note(f"✓ Marked episode #{self._last_episode_id} accepted for consolidation.", style=p.pass_c)
            self.refresh_ledger()
            return
        if raw == "/reject":
            if self._last_episode_id is None:
                self._write_system_note("No completed episode to mark rejected.")
                return
            app.harness.set_user_signal(self._last_episode_id, "rejected")
            self._write_system_note(f"✗ Marked episode #{self._last_episode_id} rejected.", style=p.alert)
            self.refresh_ledger()
            return

        if raw == "/btw clear":
            self._btw_history.clear()
            self.query_one("#wake-btw-log", RichLog).clear()
            self._set_status("Side chat history cleared.")
            return

        if raw == "/btw":
            self.action_toggle_side_chat()
            return

        if self._busy:
            self._set_status("Turn in progress — please wait for the current step to finish.")
            return

        if raw.startswith("/btw "):
            question = raw[5:].strip()
            if not question:
                self.action_toggle_side_chat()
                return
            self._busy = True
            self._set_status("Answering in side chat...")
            self._run_btw_worker(app, question)
            return

        if self._side_mode and not raw.startswith("/"):
            self._busy = True
            self._set_status("Answering in side chat...")
            self._run_btw_worker(app, raw)
            return

        if raw.startswith("/subagent"):
            subtask = raw[9:].strip()
            if not subtask:
                self._set_status("Usage: /subagent <read-only research task>")
                return
            self._busy = True
            self._write_user_line(f"/subagent {subtask}")
            self._set_status("Running read-only subagent...")
            self._run_subagent_worker(app, subtask)
            return

        # Standard Wake task (unlimited steps with 75% auto-compaction & Esc cancel)
        self._busy = True
        self._cancel_event = threading.Event()
        self._write_user_line(raw)
        self._set_status("Running wake turn... (Esc to stop)")
        self._run_task_worker(app, raw, self._cancel_event)

    def _safe_call(self, app: Any, fn: Any, *args: Any, **kwargs: Any) -> None:
        try:
            app.call_from_thread(fn, *args, **kwargs)
        except Exception:  # noqa: BLE001
            pass

    @work(thread=True)
    def _run_task_worker(self, app: Any, prompt: str, cancel_event: threading.Event) -> None:
        def _emit(ev: Event) -> None:
            self._safe_call(app, self._handle_event, ev)

        try:
            outcome = app.harness.run_task(self.session_id, prompt, cancel_event=cancel_event, emit=_emit)
            self._safe_call(app, self._finish_task, outcome, None)
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)
            self._safe_call(app, self._finish_task, None, str(exc))

    def _finish_task(self, outcome: Any, error: str | None) -> None:
        p = self._palette()
        self._busy = False
        self._cancel_event = None
        self._last_error = error
        self._set_status("")
        if error is not None:
            self._write_system_note(f"Task failed: {error}", style=p.alert)
            self.refresh_ledger()
            return

        ep_id = getattr(outcome, "episode_id", None)
        if ep_id is not None:
            self._last_episode_id = int(ep_id)
        mids = getattr(outcome, "injected_memory_ids", None)
        if isinstance(mids, list):
            self._injected_memory_ids = [int(i) for i in mids]
        tok = getattr(outcome, "tokens_used", None) or getattr(outcome, "total_tokens", None) or getattr(outcome, "prompt_tokens", None)
        if isinstance(tok, int) and tok > 0:
            self._tokens_used = tok
        else:
            turns = self.app.db.get_session_turns(self.session_id, include_btw=False, limit=60)  # type: ignore[attr-defined]
            total_tok = sum(int(t.get("token_est") or estimate_tokens(str(t.get("content") or ""))) for t in turns)
            self._tokens_used = min(total_tok, self.app.config.context.active_budget_tokens)  # type: ignore[attr-defined]

        answer = _extract_outcome_text(outcome)
        self._write_assistant_line(answer)
        cap_mem = getattr(outcome, "captured_memory_id", None)
        if cap_mem is not None:
            self._write_system_note(f"◆ Captured working memory #{cap_mem}.", style=p.cobalt)
        self.refresh_ledger()

    @work(thread=True)
    def _run_btw_worker(self, app: Any, question: str) -> None:
        history_snapshot = list(self._btw_history[-6:])

        def _emit(ev: Event) -> None:
            self._safe_call(app, self._handle_event, ev)

        try:
            answer = app.harness.run_btw(self.session_id, question, btw_history=history_snapshot, emit=_emit)
            self._safe_call(app, self._finish_btw, question, answer, None)
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)
            self._safe_call(app, self._finish_btw, question, "", str(exc))

    def _finish_btw(self, question: str, answer: str, error: str | None) -> None:
        self._busy = False
        self._last_error = error
        self._set_status("")
        if error is not None:
            self._append_btw(question, f"Failed: {error}", is_error=True)
        else:
            self._btw_history.append({"role": "user", "content": question})
            self._btw_history.append({"role": "assistant", "content": answer})
            self._append_btw(question, answer)

    @work(thread=True)
    def _run_subagent_worker(self, app: Any, subtask: str) -> None:
        def _emit(ev: Event) -> None:
            self._safe_call(app, self._handle_event, ev)

        try:
            summary = app.harness.run_subagent(self.session_id, subtask, emit=_emit)
            self._safe_call(app, self._finish_subagent, summary, None)
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)
            self._safe_call(app, self._finish_subagent, "", str(exc))

    def _finish_subagent(self, summary: str, error: str | None) -> None:
        p = self._palette()
        self._busy = False
        self._set_status("")
        if error is not None:
            self._write_system_note(f"Subagent failed: {error}", style=p.alert)
        else:
            self._write_assistant_line(f"[subagent]\n{summary}")
        self.refresh_ledger()

    def action_toggle_side_chat(self) -> None:
        self._set_side_mode(not self._side_mode)
        self.query_one("#wake-input", Input).focus()

    def action_dismiss_or_back(self) -> None:
        if self._busy and self._cancel_event is not None:
            self._cancel_event.set()
            self._set_status("Stopping after current step...")
            return
        box = self.query_one("#wake-cmd-suggest", Static)
        if box.has_class("visible"):
            box.remove_class("visible")
            return
        if self._hide_btw():
            self.query_one("#wake-input", Input).focus()
            return
        if len(self.app.screen_stack) > 1:
            self.app.pop_screen()
        else:
            self.app.open_entry()  # type: ignore[attr-defined]

    def action_open_models(self) -> None:
        self.app.open_models()  # type: ignore[attr-defined]

    def _confirm_delete_current(self) -> None:
        app = self.app  # type: ignore[assignment]
        row = self._session_row()
        sid = self.session_id

        def _confirm(confirmed: bool) -> None:
            if confirmed:
                app.db.delete_session(sid)
                self.notify("Deleted session")
                app.call_later(app.open_entry)

        app.push_screen(
            ConfirmModal(
                "Delete session",
                f"Permanently delete '{row['title']}' and its recorded episodes?",
                confirm_label="Delete",
            ),
            _confirm,
        )

    def action_open_sessions(self) -> None:
        self.app.open_sessions()  # type: ignore[attr-defined]

    def action_open_dream(self) -> None:
        row = self._session_row()
        self.app.open_dream(str(row["domain"]))  # type: ignore[attr-defined]
