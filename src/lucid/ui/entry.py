"""Entry screen: clinical calibration bar, half-block pixel neural logo, and keyboard-first session prompt."""

from __future__ import annotations

from typing import Any

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Input, ListItem, ListView, Static

from lucid import __version__
from lucid.ui.palette import LucidPalette, render_pixel_logo
from lucid.ui.sessions import ConfirmModal

_ENTRY_COMMANDS: tuple[tuple[str, str], ...] = (
    ("/models", "Switch local GGUF model or reasoning effort"),
    ("/skills", "Show available progressive skills"),
    ("/mcp", "Show configured MCP servers"),
    ("/sessions", "Browse, fork, rename, or delete sessions"),
    ("/dream", "Open the sleep consolidation chamber"),
    ("/theme", "Switch theme: auto | light | dark"),
    ("/help", "Show keyboard shortcuts"),
    ("/quit", "Exit Lucid"),
)


class _RecentSessionItem(ListItem):
    """Single flat row in the recent sessions ledger."""

    def __init__(self, row: dict[str, Any], palette: LucidPalette) -> None:
        super().__init__()
        self.session_id = int(row["id"])
        self._row = row
        self._palette = palette

    def compose(self) -> ComposeResult:
        p = self._palette
        row = self._row
        prefix = "└─ " if row.get("kind") == "fork" else ""
        title = f"{prefix}{row['title']}"
        if len(title) > 50:
            title = title[:49] + "…"
        domain = str(row.get("domain") or "")
        eps = int(row.get("episode_count") or 0)
        ready = int(row.get("ready_count") or 0)
        cons = int(row.get("consolidated_count") or 0)

        if ready > 0:
            state_txt, state_style = f"{ready} ready", p.cobalt
        elif cons > 0:
            state_txt, state_style = "consolidated", p.pass_c
        else:
            state_txt, state_style = f"{eps} ep", p.muted

        line = Text()
        line.append(f"{title:<52}", style=p.ink)
        line.append(f"  {domain:<10}", style=p.muted)
        line.append(f"  {state_txt}", style=state_style)
        yield Static(line)


class EntryScreen(Screen[None]):
    """Keyboard-only clinical landing screen with synaptic pixel logo and recent sessions ledger."""

    BINDINGS = [
        Binding("ctrl+s", "open_sessions", "Sessions", show=False),
        Binding("ctrl+m", "open_models", "Models", show=False),
        Binding("ctrl+d", "open_dream", "Dream lab", show=False),
        Binding("ctrl+q", "quit_app", "Quit", show=False),
    ]

    def compose(self) -> ComposeResult:
        with Horizontal(classes="calibration-bar"):
            yield Static("Lucid", classes="cal-brand")
            yield Static("", id="entry-cal-workspace", classes="cal-item")
            yield Static("", id="entry-cal-adapter", classes="cal-item")
            yield Static("", classes="cal-spacer")
            yield Static("", id="entry-cal-ready", classes="cal-ready")

        with Vertical(id="entry-body"):
            with Horizontal(id="entry-hero"):
                yield Static("", id="entry-logo")
                yield Static("", id="entry-info")

            yield Static("New session", id="entry-new-label")
            with Vertical(id="entry-prompt-wrap"):
                with Horizontal(classes="prompt-box"):
                    yield Static("❯", classes="prompt-glyph")
                    yield Input(
                        placeholder="Describe a task to start a session, or type / for commands",
                        id="entry-input",
                        classes="prompt-input",
                    )
                yield Static("", id="entry-cmd-suggest", classes="cmd-suggest")

            yield Static("", id="entry-recent-header")
            yield Static(
                "No sessions recorded yet. Type a task above and press Enter, or run /dream.",
                id="entry-empty",
            )
            yield ListView(id="recent-list")

        yield Static("", id="entry-keybar", classes="keybar")

    def on_mount(self) -> None:
        self.refresh_view()
        self.query_one("#entry-input", Input).focus()

    def on_screen_resume(self) -> None:
        self.refresh_view()
        self.query_one("#entry-input", Input).focus()

    def refresh_view(self) -> None:
        app = self.app  # type: ignore[assignment]
        p: LucidPalette = app.palette
        summary = app.calibration_summary()

        self.query_one("#entry-cal-workspace", Static).update(str(summary["workspace"]))
        self.query_one("#entry-cal-adapter", Static).update(
            f"adapter {summary['adapter']}   {summary['model']} ({summary['effort']})"
        )
        self.query_one("#entry-cal-ready", Static).update(f"{summary['ready_count']} ready")

        self.query_one("#entry-logo", Static).update(render_pixel_logo(dark=p.dark))

        info = Text()
        info.append(f"Lucid {__version__}", style=f"bold {p.cobalt}")
        if summary["demo_mode"]:
            info.append("  [demo]", style=f"bold {p.cyan}")
        info.append(f"\n{summary['model']} ({summary['effort']} effort)", style=p.ink)
        info.append(f"\nadapter {summary['adapter']}   {summary['workspace']}", style=p.muted)
        info.append(f"\n{summary['hardware']}", style=p.muted)
        self.query_one("#entry-info", Static).update(info)

        sessions = app.db.list_sessions(status="open", limit=12)
        list_view = self.query_one("#recent-list", ListView)
        empty = self.query_one("#entry-empty", Static)
        hdr = Text()
        hdr.append("Recent sessions", style=f"bold {p.muted}")
        if sessions:
            hdr.append("   ↓ select   Enter open   x delete", style=p.muted)
        self.query_one("#entry-recent-header", Static).update(hdr)

        list_view.clear()
        if not sessions:
            empty.display = True
            list_view.display = False
        else:
            empty.display = False
            list_view.display = True
            for row in sessions:
                list_view.append(_RecentSessionItem(row, p))

        kb = Text()
        for key, desc in (
            ("Enter", "start"),
            ("Tab", "complete /cmd"),
            ("↓", "sessions"),
            ("^M", "models"),
            ("^S", "all sessions"),
            ("^D", "dream"),
            ("^Q", "quit"),
        ):
            kb.append(key, style=f"bold {p.cobalt}")
            kb.append(f" {desc}   ", style=p.muted)
        self.query_one("#entry-keybar", Static).update(kb)

    def _update_command_hints(self, value: str) -> None:
        box = self.query_one("#entry-cmd-suggest", Static)
        stripped = value.strip()
        if not stripped.startswith("/") or " " in stripped:
            box.remove_class("visible")
            return
        token = stripped.lower()
        matches = [(c, d) for c, d in _ENTRY_COMMANDS if c.startswith(token)]
        if not matches:
            box.remove_class("visible")
            return
        p: LucidPalette = self.app.palette  # type: ignore[attr-defined]
        out = Text()
        for idx, (cmd, desc) in enumerate(matches):
            if idx:
                out.append("\n")
            out.append(f"{cmd:<11}", style=f"bold {p.cobalt}")
            out.append(desc, style=p.muted)
        box.update(out)
        box.add_class("visible")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "entry-input":
            self._update_command_hints(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "entry-input":
            return
        raw = event.value.strip()
        event.input.value = ""
        self.query_one("#entry-cmd-suggest", Static).remove_class("visible")
        app = self.app  # type: ignore[assignment]

        if raw == "/dream" or raw.startswith("/dream "):
            parts = raw.split(maxsplit=1)
            domain = parts[1].strip() if len(parts) > 1 and parts[1].strip() else app.domain
            app.open_dream(domain)
            return
        if raw == "/sessions":
            app.open_sessions()
            return
        if raw == "/models":
            app.open_models()
            return
        if raw == "/skills":
            names = ", ".join(f"{s.name}({s.scope})" for s in app.harness.skills.list_skills()) or "none"
            self.notify(f"Skills: {names}")
            return
        if raw == "/mcp":
            names = ", ".join(s.name for s in app.harness.mcp.list_servers()) or "none configured"
            self.notify(f"MCP servers: {names}")
            return
        if raw == "/theme" or raw.startswith("/theme "):
            arg = raw[6:].strip().lower()
            if not arg:
                arg = "light" if app.palette.dark else "dark"
            try:
                resolved = app.set_theme_mode(arg)
                self.notify(f"Theme set to {arg} ({resolved})")
            except ValueError as exc:
                self.notify(str(exc))
            return
        if raw in ("/quit", "/exit"):
            app.exit()
            return
        if raw == "/help":
            self.notify("Shortcuts: ^M models, ^S sessions, ^D dream, /theme light|dark|auto, ↓ pick session, x delete")
            return

        title = raw[:64] if raw else "Untitled session"
        active_adapter = app.db.get_active_adapter(app.domain)
        adapter_id = int(active_adapter["id"]) if active_adapter else None
        sid = app.db.create_session(
            title=title,
            workspace_path=app.config.workspace,
            domain=app.domain,
            adapter_id=adapter_id,
        )
        app.open_wake(sid, initial_prompt=raw or None)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, _RecentSessionItem):
            self.app.open_wake(event.item.session_id)  # type: ignore[attr-defined]

    def on_key(self, event: events.Key) -> None:
        entry_input = self.query_one("#entry-input", Input)
        list_view = self.query_one("#recent-list", ListView)
        if event.key == "tab" and entry_input.has_focus:
            val = entry_input.value.strip()
            if val.startswith("/") and " " not in val:
                matches = [c for c, _ in _ENTRY_COMMANDS if c.startswith(val.lower())]
                if matches:
                    suffix = " " if matches[0] == "/theme" else ""
                    entry_input.value = matches[0] + suffix
                    entry_input.cursor_position = len(entry_input.value)
                    event.stop()
                    return
        if event.key == "down" and entry_input.has_focus and list_view.display and len(list_view.children) > 0:
            list_view.focus()
            list_view.index = 0
            event.stop()
        elif event.key == "up" and list_view.has_focus and (list_view.index is None or list_view.index == 0):
            entry_input.focus()
            event.stop()
        elif list_view.has_focus:
            if event.key in ("x", "d", "delete"):
                self.action_delete_selected()
                event.stop()
            elif event.key == "escape":
                entry_input.focus()
                event.stop()
            elif event.key == "s":
                self.action_open_sessions()
                event.stop()
            elif event.key == "m":
                self.action_open_models()
                event.stop()
            elif event.key == "q":
                self.action_quit_app()
                event.stop()

    def action_open_sessions(self) -> None:
        self.app.open_sessions()  # type: ignore[attr-defined]

    def action_open_models(self) -> None:
        self.app.open_models()  # type: ignore[attr-defined]

    def action_delete_selected(self) -> None:
        lv = self.query_one("#recent-list", ListView)
        item = lv.highlighted_child
        if not isinstance(item, _RecentSessionItem):
            return
        sid = item.session_id
        title = str(item._row["title"])
        app = self.app  # type: ignore[assignment]

        def _confirm(confirmed: bool) -> None:
            if confirmed:
                app.db.delete_session(sid)
                self.refresh_view()
                self.notify("Deleted session")

        app.push_screen(
            ConfirmModal(
                "Delete session",
                f"Permanently delete '{title}' and its recorded episodes?",
                confirm_label="Delete",
            ),
            _confirm,
        )

    def action_open_dream(self) -> None:
        self.app.open_dream()  # type: ignore[attr-defined]

    def action_quit_app(self) -> None:
        self.app.exit()
