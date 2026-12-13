"""Unit tests for Braille telemetry renderers, CLI commands, and headless Textual UI flows."""

from __future__ import annotations

from pathlib import Path
import pytest
from rich.text import Text
from textual.widgets import Input, ListView, Static

from lucid.cli import main as cli_main
from lucid.config import LucidConfig
from lucid.db import LucidDB
from lucid.trainer import SimulatedTrainer
from lucid.ui.app import LucidApp
from lucid.ui.braille import (
    COBALT,
    GHOST,
    render_oscilloscope,
    render_sparkline,
    render_synaptic_matrix,
)
from lucid.ui.dream import DreamScreen
from lucid.ui.entry import EntryScreen
from lucid.ui.models import ModelsModal
from lucid.ui.palette import (
    LUCID_DARK_THEME,
    LUCID_LIGHT_THEME,
    _parse_osc11_dark,
    detect_terminal_dark,
    render_pixel_logo,
)
from lucid.ui.sessions import ConfirmModal, SessionsScreen
from lucid.ui.wake import WakeScreen


# --- Braille & Matrix Unit Tests ---


def test_oscilloscope_renders_cobalt_live_and_ghost_reference() -> None:
    live = [1.8, 1.4, 1.0, 0.72, 0.51]
    ghost = [2.1, 1.9, 1.6, 1.4, 1.3]
    out = render_oscilloscope(live, ghost, width=32, height=6)
    assert isinstance(out, Text)

    plain = out.plain
    assert "│" in plain
    assert "└" in plain
    assert "step 5" in plain
    assert any("\u2801" <= ch <= "\u28ff" for ch in plain)

    styles = {str(span.style) for span in out.spans}
    assert any(COBALT in s for s in styles)
    assert any(GHOST in s for s in styles)


def test_oscilloscope_handles_empty_and_constant_series() -> None:
    empty = render_oscilloscope([], None, width=20, height=4)
    assert "awaiting signal" in empty.plain
    assert "│" in empty.plain

    const = render_oscilloscope([0.5, 0.5, 0.5], [float("nan")], width=20, height=4)
    assert "step 3" in const.plain
    assert any("\u2801" <= ch <= "\u28ff" for ch in const.plain)


def test_sparkline_width_and_edge_cases() -> None:
    s_empty = render_sparkline([], width=16)
    assert len(s_empty) == 16
    assert all(ch == "\u2800" for ch in s_empty)

    s_vals = render_sparkline([0.1, 0.4, 0.9, 0.2, 0.6], width=12)
    assert len(s_vals) == 12
    assert all("\u2800" <= ch <= "\u28ff" for ch in s_vals)
    assert any(ch != "\u2800" for ch in s_vals)

    s_const = render_sparkline([1.0, 1.0], width=8)
    assert len(s_const) == 8
    assert render_sparkline([1.0], width=0) == ""


def test_synaptic_matrix_is_deterministic_and_locks_on_absorption() -> None:
    m_a = render_synaptic_matrix(rows=4, cols=12, grad_norm=1.2, absorbed_ratio=0.25, step=7)
    m_b = render_synaptic_matrix(rows=4, cols=12, grad_norm=1.2, absorbed_ratio=0.25, step=7)
    assert m_a.plain == m_b.plain
    assert len(m_a.plain.splitlines()) == 4

    m_locked = render_synaptic_matrix(rows=3, cols=6, grad_norm=0.0, absorbed_ratio=1.0, step=10)
    assert m_locked.plain.count("⣿") == 18
    assert all(COBALT in str(sp.style) for sp in m_locked.spans if sp.style)

    m_idle = render_synaptic_matrix(rows=2, cols=4, grad_norm=0.0, absorbed_ratio=0.0, step=0)
    assert m_idle.plain.count("⣿") == 0


def test_theme_detection_and_pixel_logo(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _parse_osc11_dark("\x1b]11;rgb:0c0c/0c0c/0c0c\x1b\\") is True
    assert _parse_osc11_dark("\x1b]11;rgb:f4f4/f6f6/f8f8\x07") is False
    assert _parse_osc11_dark("garbage") is None

    monkeypatch.delenv("LUCID_THEME", raising=False)
    monkeypatch.setenv("COLORFGBG", "15;0")
    assert detect_terminal_dark() is True
    monkeypatch.setenv("COLORFGBG", "0;15")
    assert detect_terminal_dark() is False

    monkeypatch.setenv("LUCID_THEME", "dark")
    assert detect_terminal_dark() is True
    monkeypatch.setenv("LUCID_THEME", "light")
    assert detect_terminal_dark() is False

    logo_light = render_pixel_logo(dark=False)
    logo_dark = render_pixel_logo(dark=True)
    assert len(logo_light.plain.splitlines()) == 6
    assert len(logo_dark.plain.splitlines()) == 6
    assert any(ch in logo_dark.plain for ch in ("▀", "▄", "█"))


# --- Headless Textual Pilot End-to-End Navigation ---


async def _wait_idle(pilot, app: LucidApp) -> None:
    await pilot.pause()
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


@pytest.mark.asyncio
async def test_tui_entry_wake_btw_fork_sessions_dream_flow(tmp_path: Path) -> None:
    cfg = LucidConfig(workspace=tmp_path)
    db = LucidDB(cfg.db_path)
    # Seed a prior active adapter with a ghost loss curve so DreamScreen renders both traces
    v1 = db.register_adapter(
        "coding",
        1,
        peft_path=tmp_path / "v1_peft",
        status="active",
        eval_score=0.5,
        loss_curve=[2.0, 1.7, 1.4, 1.15],
    )
    db.promote_adapter(v1, 0.5)
    db.add_memory("coding", "Run pytest via uv run pytest", trigger_type="tool", trigger_value="run_cmd")

    app = LucidApp(
        cfg,
        domain="coding",
        demo_mode=True,
        db=db,
        trainer=SimulatedTrainer(steps=8, delay_sec=0.0),
    )

    try:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            # 1. Entry screen: pixel logo rendered, slogan removed, zero buttons, New session input focused
            assert isinstance(app.screen, EntryScreen)
            assert list(app.screen.query("Button")) == []
            entry_info = str(app.screen.query_one("#entry-info", Static).render())
            assert "learns while it sleeps" not in entry_info.lower()
            entry_logo = str(app.screen.query_one("#entry-logo", Static).render())
            assert any(ch in entry_logo for ch in ("▀", "▄", "█"))
            entry_input = app.screen.query_one("#entry-input", Input)
            assert entry_input.has_focus
            assert app.screen.query_one("#entry-empty", Static).display is True

            # 2. Submit new session prompt -> WakeScreen
            entry_input.value = "Fix timezone rounding in billing"
            await pilot.press("enter")
            await _wait_idle(pilot, app)

            assert isinstance(app.screen, WakeScreen)
            assert app.screen._last_error is None
            parent_sid = app.screen.session_id
            assert len(db.list_episodes(session_id=parent_sid, kind="task")) == 1

            # 3. Mark episode accepted via /accept so Dream has trainable data
            wake_input = app.screen.query_one("#wake-input", Input)
            wake_input.value = "/accept"
            await pilot.press("enter")
            await pilot.pause()
            assert db.count_ready_episodes("coding") == 1

            # 4. Transient /btw side question
            wake_input.value = "/btw Why does ZoneInfo beat pytz?"
            await pilot.press("enter")
            await _wait_idle(pilot, app)

            btw_panel = app.screen.query_one("#wake-btw-panel")
            assert btw_panel.has_class("visible")
            # /btw must not pollute main task turns
            main_turns = db.get_session_turns(parent_sid, include_btw=False)
            assert all("ZoneInfo beat pytz" not in t["content"] for t in main_turns)

            # Escape dismisses /btw panel without leaving WakeScreen
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, WakeScreen)
            assert not btw_panel.has_class("visible")

            # 5. /fork creates child fork and switches WakeScreen to it
            wake_input = app.screen.query_one("#wake-input", Input)
            wake_input.value = "/fork ZoneInfo experiment"
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, WakeScreen)
            fork_sid = app.screen.session_id
            assert fork_sid != parent_sid
            fork_row = db.get_session(fork_sid)
            assert fork_row is not None and fork_row["kind"] == "fork"

            # 6. /sessions opens SessionsScreen with fork indentation & Delete modal
            wake_input = app.screen.query_one("#wake-input", Input)
            wake_input.value = "/sessions"
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, SessionsScreen)
            lv = app.screen.query_one("#sessions-list", ListView)
            assert len(lv.children) == 2
            # Trigger delete modal on selected session, then cancel with Escape
            lv.focus()
            await pilot.press("x")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmModal)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, SessionsScreen)
            assert len(db.list_sessions()) == 2

            # Return to WakeScreen, then open DreamScreen via /dream
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, WakeScreen)

            wake_input = app.screen.query_one("#wake-input", Input)
            wake_input.value = "/dream"
            await pilot.press("enter")
            await pilot.pause()

            # 7. DreamScreen: run consolidation cycle and verify live telemetry & promotion
            assert isinstance(app.screen, DreamScreen)
            dream_screen = app.screen
            assert dream_screen._ghost_loss == [2.0, 1.7, 1.4, 1.15]

            await pilot.press("r")
            await _wait_idle(pilot, app)

            assert dream_screen._started_runs == 1
            assert dream_screen._last_error is None
            assert dream_screen._last_status == "promoted"
            assert len(dream_screen._live_loss) == 8
            active = db.get_active_adapter("coding")
            assert active is not None
            assert active["version"] == 2
    finally:
        db.close()


# --- CLI Smoke Tests ---


def test_cli_status_memory_run_and_dream_plain(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ws = str(tmp_path)

    assert cli_main(["memory", "add", "Prefer pathlib over os.path", "--workspace", ws, "--domain", "coding"]) == 0
    out = capsys.readouterr().out
    assert "Added memory #1" in out

    assert cli_main(["memory", "list", "--workspace", ws, "--domain", "coding"]) == 0
    assert "Prefer pathlib over os.path" in capsys.readouterr().out

    assert cli_main(["run", "Verify demo task", "--plain", "--demo", "--accept", "--workspace", ws]) == 0
    assert "[demo]" in capsys.readouterr().out

    assert cli_main(["status", "--demo", "--workspace", ws]) == 0
    status_out = capsys.readouterr().out
    assert "1 ready for sleep consolidation" in status_out

    assert cli_main(["dream", "--plain", "--demo", "--workspace", ws]) == 0
    dream_out = capsys.readouterr().out
    assert "Dream promoted: coding v1" in dream_out


@pytest.mark.asyncio
async def test_models_modal_and_wake_delete_session(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    m_path = models_dir / "Qwen3-4B-Q4_K_M.gguf"
    m_path.write_bytes(b"GGUF")

    cfg = LucidConfig(workspace=tmp_path)
    db = LucidDB(cfg.db_path)
    # Seed validated v1 (retired), validated v2 (active), and unvalidated v3 (rejected)
    v1_gguf = tmp_path / "v1.gguf"
    v2_gguf = tmp_path / "v2.gguf"
    v1_gguf.write_bytes(b"GGUF")
    v2_gguf.write_bytes(b"GGUF")
    v1_id = db.register_adapter("coding", 1, peft_path=tmp_path / "v1", gguf_path=v1_gguf)
    db.promote_adapter(v1_id, 0.75)
    v2_id = db.register_adapter("coding", 2, parent_id=v1_id, peft_path=tmp_path / "v2", gguf_path=v2_gguf)
    db.promote_adapter(v2_id, 1.0)
    v3_rej = db.register_adapter("coding", 3, parent_id=v2_id, peft_path=tmp_path / "v3")
    db.reject_adapter(v3_rej, 0.25)

    app = LucidApp(cfg, domain="coding", demo_mode=True, db=db)
    try:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            # Open /models from Entry: only Base + validated v2 & v1 appear (rejected v3 hidden)
            entry_input = app.screen.query_one("#entry-input", Input)
            entry_input.value = "/models"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ModelsModal)
            assert list(app.screen.query("Button")) == []
            adapters_lv = app.screen.query_one("#adapters-list", ListView)
            assert len(adapters_lv.children) == 3  # Base, coding v2 (active), coding v1 (retired)
            assert adapters_lv.has_focus

            # Select coding v1 (one step down from v2) + High effort ('3') + Enter
            await pilot.press("down")
            await pilot.pause()
            await pilot.press("3")
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, EntryScreen)
            assert app.harness.effort == "high"
            assert app.config.model.gguf_path == str(m_path)
            assert app.active_adapter_label("coding") == "coding v1"

            # Re-open /models and switch back to Base (unadapted) via keyboard
            entry_input = app.screen.query_one("#entry-input", Input)
            entry_input.value = "/models"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ModelsModal)
            await pilot.press("up")
            await pilot.press("up")
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert app.active_adapter_label("coding") == "coding base"

            # Create a session, test restored 2-column ledger, Ctrl+B side-chat, /theme switch, then /delete
            entry_input = app.screen.query_one("#entry-input", Input)
            entry_input.value = "Temporary session"
            await pilot.press("enter")
            await _wait_idle(pilot, app)
            assert isinstance(app.screen, WakeScreen)
            assert list(app.screen.query("Button")) == []
            assert app.screen.query_one("#wake-ledger") is not None
            assert len(db.list_sessions()) == 1

            # Switch between dark and light themes via /theme
            wake_input = app.screen.query_one("#wake-input", Input)
            wake_input.value = "/theme dark"
            await pilot.press("enter")
            await pilot.pause()
            assert app.theme == LUCID_DARK_THEME.name
            assert app.palette.dark is True

            wake_input.value = "/theme light"
            await pilot.press("enter")
            await pilot.pause()
            assert app.theme == LUCID_LIGHT_THEME.name
            assert app.palette.dark is False

            # Toggle side chat with Ctrl+B and send a direct side-chat question without /btw prefix
            await pilot.press("ctrl+b")
            await pilot.pause()
            assert app.screen._side_mode is True
            wake_input = app.screen.query_one("#wake-input", Input)
            wake_input.value = "Follow-up side question"
            await pilot.press("enter")
            await _wait_idle(pilot, app)
            assert len(app.screen._btw_history) == 2

            # Escape closes side chat without leaving WakeScreen
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, WakeScreen)
            assert app.screen._side_mode is False

            wake_input = app.screen.query_one("#wake-input", Input)
            wake_input.value = "/delete"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmModal)
            assert list(app.screen.query("Button")) == []
            await pilot.press("y")
            await pilot.pause()
            await pilot.pause()

            assert isinstance(app.screen, EntryScreen)
            assert db.list_sessions() == []
    finally:
        db.close()


@pytest.mark.asyncio
async def test_control_file_drives_live_tui(tmp_path: Path) -> None:
    cfg = LucidConfig(workspace=tmp_path)
    db = LucidDB(cfg.db_path)
    ctrl = tmp_path / "control.jsonl"
    ctrl.write_text("Build hello script\n", encoding="utf-8")
    app = LucidApp(cfg, domain="coding", demo_mode=True, db=db, control_file=ctrl)
    try:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.35)
            await _wait_idle(pilot, app)
            assert isinstance(app.screen, WakeScreen)
            assert len(db.list_episodes(kind="task")) == 1

            # Append a follow-up slash command to the live control file
            with ctrl.open("a", encoding="utf-8") as fh:
                fh.write("/accept\n")
            await pilot.pause(0.35)
            await _wait_idle(pilot, app)
            assert db.count_ready_episodes("coding") == 1
    finally:
        db.close()
