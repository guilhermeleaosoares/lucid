"""Keyboard-only sessions browser, fork tree ledger, specimen inspector, and modals."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, ListItem, ListView, Static

from lucid.ui.palette import LucidPalette

_FILTERS: tuple[tuple[str, str, str], ...] = (
    ("1", "all", "All"),
    ("2", "open", "Open"),
    ("3", "ready", "Ready"),
    ("4", "consolidated", "Consolidated"),
)


class ConfirmModal(ModalScreen[bool]):
    """Keyboard-only confirmation modal (y / Enter confirm, n / Esc cancel)."""

    BINDINGS = [
        Binding("y", "confirm", "Confirm", show=False),
        Binding("enter", "confirm", "Confirm", show=False),
        Binding("n", "cancel", "Cancel", show=False),
        Binding("escape", "cancel", "Cancel", show=False),
    ]

    def __init__(self, title: str, message: str, confirm_label: str = "Delete") -> None:
        super().__init__()
        self._title = title
        self._message = message
        self._confirm_label = confirm_label

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-dialog"):
            yield Static(self._title, id="modal-title")
            yield Static(self._message, id="modal-message")
            yield Static("", id="modal-keys")

    def on_mount(self) -> None:
        p: LucidPalette = self.app.palette  # type: ignore[attr-defined]
        keys = Text()
        keys.append("y / Enter", style=f"bold {p.alert}")
        keys.append(f" {self._confirm_label.lower()}    ", style=p.muted)
        keys.append("n / Esc", style=f"bold {p.cobalt}")
        keys.append(" cancel", style=p.muted)
        self.query_one("#modal-keys", Static).update(keys)

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


class RenameModal(ModalScreen[str | None]):
    """Keyboard-only modal to rename a session (Enter save, Esc cancel)."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, current_title: str) -> None:
        super().__init__()
        self._current_title = current_title

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-dialog"):
            yield Static("Rename session", id="modal-title")
            with Horizontal(id="rename-wrap"):
                yield Static("❯", classes="prompt-glyph")
                yield Input(value=self._current_title, id="rename-input", placeholder="Session name", classes="prompt-input")
            yield Static("", id="modal-keys")

    def on_mount(self) -> None:
        p: LucidPalette = self.app.palette  # type: ignore[attr-defined]
        keys = Text()
        keys.append("Enter", style=f"bold {p.cobalt}")
        keys.append(" save    ", style=p.muted)
        keys.append("Esc", style=f"bold {p.cobalt}")
        keys.append(" cancel", style=p.muted)
        self.query_one("#modal-keys", Static).update(keys)
        self.query_one("#rename-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        val = event.value.strip()
        self.dismiss(val if val else None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class _SessionRow(ListItem):
    """Tabular session list row with fork indentation."""

    def __init__(self, row: dict[str, Any], palette: LucidPalette, *, is_child: bool = False) -> None:
        super().__init__()
        self.session_id = int(row["id"])
        self.row = row
        self._palette = palette
        self._is_child = is_child

    def compose(self) -> ComposeResult:
        p = self._palette
        row = self.row
        prefix = "  └─ " if self._is_child or row.get("kind") == "fork" else ""
        title = f"{prefix}{row['title']}"
        if len(title) > 36:
            title = title[:35] + "…"

        domain = str(row.get("domain") or "")[:10]
        eps = int(row.get("episode_count") or 0)
        ready = int(row.get("ready_count") or 0)
        cons = int(row.get("consolidated_count") or 0)
        archived = row.get("status") == "archived"

        if archived:
            state_lbl, state_style = "archived", p.muted
        elif ready > 0:
            state_lbl, state_style = f"{ready} ready", p.cobalt
        elif cons > 0:
            state_lbl, state_style = "consolidated", p.pass_c
        else:
            state_lbl, state_style = "open", p.muted

        line = Text()
        line.append(f"{title:<38}", style=p.muted if archived else p.ink)
        line.append(f" {domain:<10}", style=p.muted)
        line.append(f" {eps:>2} ep", style=p.muted)
        line.append(f"  {state_lbl}", style=state_style)
        yield Static(line)


def _order_with_forks(rows: list[dict[str, Any]]) -> list[tuple[dict[str, Any], bool]]:
    """Place child forks immediately beneath their visible parent while preserving recency."""
    by_id = {int(r["id"]): r for r in rows}
    children: dict[int, list[dict[str, Any]]] = {}
    roots: list[dict[str, Any]] = []
    for r in rows:
        pid = r.get("parent_session_id")
        if r.get("kind") == "fork" and pid in by_id:
            children.setdefault(int(pid), []).append(r)
        else:
            roots.append(r)

    ordered: list[tuple[dict[str, Any], bool]] = []
    seen: set[int] = set()

    def _visit(node: dict[str, Any], is_child: bool) -> None:
        nid = int(node["id"])
        if nid in seen:
            return
        seen.add(nid)
        ordered.append((node, is_child))
        for ch in children.get(nid, []):
            _visit(ch, True)

    for root in roots:
        _visit(root, root.get("kind") == "fork")
    for r in rows:
        if int(r["id"]) not in seen:
            _visit(r, r.get("kind") == "fork")
    return ordered


class SessionsScreen(Screen[None]):
    """Keyboard-only session manager with inline filter tabs, fork tree, and inspector."""

    BINDINGS = [
        Binding("escape", "escape_or_back", "Return", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._state_filter = "all"
        self._query = ""
        self._rows: list[tuple[dict[str, Any], bool]] = []

    def _palette(self) -> LucidPalette:
        return self.app.palette  # type: ignore[attr-defined]

    def compose(self) -> ComposeResult:
        with Horizontal(classes="calibration-bar"):
            yield Static("Lucid", classes="cal-brand")
            yield Static("Sessions", classes="cal-item")
            yield Static("", id="sessions-cal-count", classes="cal-item")
            yield Static("", classes="cal-spacer")
            yield Static("", id="sessions-cal-adapter", classes="cal-item")

        with Horizontal(id="sessions-filter-bar"):
            yield Static("/", id="sessions-filter-prefix")
            yield Input(placeholder="filter by name or domain", id="sessions-filter-input")
            yield Static("", id="sessions-filter-tabs")

        with Horizontal(id="sessions-split"):
            with Vertical(id="sessions-list-pane"):
                yield ListView(id="sessions-list")
            with Vertical(id="sessions-inspector"):
                yield Static("Session details", id="inspector-title")
                yield Static("", id="inspector-body")

        yield Static("", id="sessions-keybar", classes="keybar")

    def on_mount(self) -> None:
        self.refresh_view()
        self.query_one("#sessions-list", ListView).focus()

    def on_screen_resume(self) -> None:
        self.refresh_view()
        self.query_one("#sessions-list", ListView).focus()

    def refresh_view(self) -> None:
        self._render_filter_tabs()
        self._render_keybar()
        self.refresh_sessions()

    def _render_filter_tabs(self) -> None:
        p = self._palette()
        tabs = Text()
        for key, code, label in _FILTERS:
            if code == self._state_filter:
                tabs.append(f"● {key} {label}", style=f"bold {p.cobalt}")
            else:
                tabs.append(f"○ {key} {label}", style=p.muted)
            tabs.append("   ")
        self.query_one("#sessions-filter-tabs", Static).update(tabs)

    def _render_keybar(self) -> None:
        p = self._palette()
        kb = Text()
        for k, d in (
            ("Enter", "open"),
            ("/", "search"),
            ("1-4", "filter"),
            ("n", "new"),
            ("f", "fork"),
            ("r", "rename"),
            ("a", "archive"),
            ("x", "delete"),
            ("Esc", "back"),
        ):
            kb.append(k, style=f"bold {p.cobalt}")
            kb.append(f" {d}   ", style=p.muted)
        self.query_one("#sessions-keybar", Static).update(kb)

    def _selected_session_id(self) -> int | None:
        lv = self.query_one("#sessions-list", ListView)
        if lv.highlighted_child and isinstance(lv.highlighted_child, _SessionRow):
            return lv.highlighted_child.session_id
        if lv.index is not None and 0 <= lv.index < len(self._rows):
            return int(self._rows[lv.index][0]["id"])
        if self._rows:
            return int(self._rows[0][0]["id"])
        return None

    def refresh_sessions(self, select_id: int | None = None) -> None:
        app = self.app  # type: ignore[assignment]
        p = self._palette()
        summary = app.calibration_summary()
        self.query_one("#sessions-cal-adapter", Static).update(f"adapter {summary['adapter']}")

        db_status = "open" if self._state_filter == "open" else None
        raw = app.db.list_sessions(status=db_status, query=self._query, limit=100)
        if self._state_filter == "ready":
            raw = [r for r in raw if int(r.get("ready_count") or 0) > 0]
        elif self._state_filter == "consolidated":
            raw = [r for r in raw if int(r.get("consolidated_count") or 0) > 0]

        self._rows = _order_with_forks(raw)
        self.query_one("#sessions-cal-count", Static).update(f"{len(self._rows)} shown")

        lv = self.query_one("#sessions-list", ListView)
        lv.clear()
        target_idx = 0
        for idx, (row, is_child) in enumerate(self._rows):
            lv.append(_SessionRow(row, p, is_child=is_child))
            if select_id is not None and int(row["id"]) == select_id:
                target_idx = idx

        if self._rows:
            lv.index = target_idx
            self._render_inspector(int(self._rows[target_idx][0]["id"]))
        else:
            self._render_inspector(None)

    def _render_inspector(self, session_id: int | None) -> None:
        p = self._palette()
        body = self.query_one("#inspector-body", Static)
        if session_id is None:
            body.update(Text("No matching sessions.\nPress 1 to reset filters or n to create a new session.", style=p.muted))
            return

        app = self.app  # type: ignore[assignment]
        row = app.db.get_session(session_id)
        if row is None:
            body.update(Text("Session no longer exists.", style=p.muted))
            return

        adapter_lbl = "base"
        if row.get("adapter_id"):
            ad = app.db.get_adapter(int(row["adapter_id"]))
            if ad:
                adapter_lbl = f"{ad['domain']} v{ad['version']}"

        episodes = app.db.list_episodes(session_id=session_id, kind="task")
        ready = sum(
            1
            for e in episodes
            if e["curated_status"] == "pending"
            and (e["verifier_passed"] == 1 or e["user_signal"] in ("accepted", "edited"))
        )
        cons = sum(1 for e in episodes if e["curated_status"] == "consolidated")
        memories = app.db.list_memories(session_id=session_id, status=None)
        turns = app.db.get_session_turns(session_id, include_btw=False, limit=4)

        ws_name = Path(str(row["workspace_path"])).name or str(row["workspace_path"])
        out = Text()
        out.append(f"{row['title']}\n", style=f"bold {p.ink}")
        if row.get("kind") == "fork" and row.get("parent_session_id"):
            out.append(f"Fork of session #{row['parent_session_id']}\n", style=p.cobalt)
        out.append("\n")

        fields = [
            ("Workspace", ws_name),
            ("Domain", str(row["domain"])),
            ("Adapter", adapter_lbl),
            ("Status", str(row["status"])),
            ("Episodes", f"{len(episodes)} total, {ready} ready, {cons} consolidated"),
            ("Memories", f"{len(memories)} captured"),
        ]
        for key, val in fields:
            out.append(f"{key:<11}", style=p.muted)
            out.append(f"{val}\n", style=p.ink)

        if memories:
            out.append("\nCaptured lessons\n", style=p.muted)
            for m in memories[:2]:
                snippet = str(m["lesson"]).splitlines()[0][:58]
                out.append(f"  {snippet}\n", style=p.ink)

        out.append("\nLast exchange\n", style=p.muted)
        if not turns:
            out.append("  No turns recorded yet.\n", style=p.muted)
        else:
            for t in turns[-2:]:
                role = str(t["role"])
                txt = str(t.get("content") or t.get("tool_output_shown") or "").strip().splitlines()
                first = txt[0][:64] if txt else ""
                style = p.cobalt if role == "user" else p.ink
                out.append(f"  {role}: ", style=p.muted)
                out.append(f"{first}\n", style=style)

        body.update(out)

    def _set_filter(self, name: str) -> None:
        self._state_filter = name
        self._render_filter_tabs()
        self.refresh_sessions()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "sessions-filter-input":
            self._query = event.value
            self.refresh_sessions()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "sessions-filter-input":
            self.query_one("#sessions-list", ListView).focus()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, _SessionRow):
            self._render_inspector(event.item.session_id)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, _SessionRow):
            self.app.open_wake(event.item.session_id)  # type: ignore[attr-defined]

    def on_key(self, event: events.Key) -> None:
        flt = self.query_one("#sessions-filter-input", Input)
        lv = self.query_one("#sessions-list", ListView)
        if flt.has_focus:
            if event.key == "down":
                lv.focus()
                event.stop()
            return

        if event.key == "slash":
            flt.focus()
            event.stop()
        elif event.key in ("1", "2", "3", "4"):
            self._set_filter(_FILTERS[int(event.key) - 1][1])
            event.stop()
        elif event.key == "n":
            self.action_new_session()
            event.stop()
        elif event.key == "f":
            self.action_fork_selected()
            event.stop()
        elif event.key == "r":
            self.action_rename_selected()
            event.stop()
        elif event.key == "a":
            self.action_archive_selected()
            event.stop()
        elif event.key in ("x", "d", "delete"):
            self.action_delete_selected()
            event.stop()

    def action_reopen_selected(self) -> None:
        sid = self._selected_session_id()
        if sid is not None:
            self.app.open_wake(sid)  # type: ignore[attr-defined]

    def action_new_session(self) -> None:
        app = self.app  # type: ignore[assignment]
        active_adapter = app.db.get_active_adapter(app.domain)
        adapter_id = int(active_adapter["id"]) if active_adapter else None
        sid = app.db.create_session(
            title="Untitled session",
            workspace_path=app.config.workspace,
            domain=app.domain,
            adapter_id=adapter_id,
        )
        app.open_wake(sid)

    def action_fork_selected(self) -> None:
        sid = self._selected_session_id()
        if sid is None:
            return
        app = self.app  # type: ignore[assignment]
        new_id = app.harness.fork_session(sid)
        self.refresh_sessions(select_id=new_id)
        self.notify("Forked session")

    def action_rename_selected(self) -> None:
        sid = self._selected_session_id()
        if sid is None:
            return
        app = self.app  # type: ignore[assignment]
        row = app.db.get_session(sid)
        if row is None:
            return

        def _apply(new_title: str | None) -> None:
            if new_title:
                app.db.update_session(sid, title=new_title)
                self.refresh_sessions(select_id=sid)
                self.notify("Renamed session")

        self.app.push_screen(RenameModal(str(row["title"])), _apply)

    def action_archive_selected(self) -> None:
        sid = self._selected_session_id()
        if sid is None:
            return
        app = self.app  # type: ignore[assignment]
        row = app.db.get_session(sid)
        if row is None:
            return
        new_status = "open" if row["status"] == "archived" else "archived"
        app.db.update_session(sid, status=new_status)
        self.refresh_sessions()
        self.notify("Archived session" if new_status == "archived" else "Restored session")

    def action_delete_selected(self) -> None:
        sid = self._selected_session_id()
        if sid is None:
            return
        app = self.app  # type: ignore[assignment]
        row = app.db.get_session(sid)
        if row is None:
            return

        def _confirm(confirmed: bool) -> None:
            if confirmed:
                app.db.delete_session(sid)
                self.refresh_sessions()
                self.notify("Deleted session")

        self.app.push_screen(
            ConfirmModal(
                "Delete session",
                f"Permanently delete '{row['title']}' and its recorded episodes?",
                confirm_label="Delete",
            ),
            _confirm,
        )

    def action_escape_or_back(self) -> None:
        flt = self.query_one("#sessions-filter-input", Input)
        if flt.has_focus:
            if flt.value:
                flt.value = ""
            self.query_one("#sessions-list", ListView).focus()
            return
        if len(self.app.screen_stack) > 1:
            self.app.pop_screen()
        else:
            self.app.open_entry()  # type: ignore[attr-defined]
