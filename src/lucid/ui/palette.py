"""Adaptive light/dark clinical theme system, terminal auto-detection, and half-block pixel logo."""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import sys
import time

from rich.text import Text
from textual.theme import Theme


@dataclass(frozen=True)
class LucidPalette:
    name: str
    dark: bool
    canvas: str
    recessed: str
    input_bg: str
    btw_bg: str
    rule: str
    ink: str
    muted: str
    cobalt: str
    cyan: str
    thought: str
    ghost: str
    ghost_trace: str
    pass_c: str
    alert: str


LIGHT_PALETTE = LucidPalette(
    name="lucid-light",
    dark=False,
    canvas="#F4F6F8",
    recessed="#E6EBF0",
    input_bg="#FFFFFF",
    btw_bg="#EDF3FA",
    rule="#CBD4DF",
    ink="#141A24",
    muted="#526072",
    cobalt="#1652F0",
    cyan="#0A8FF5",
    thought="#5A84F2",
    ghost="#DCE6FF",
    ghost_trace="#9EB6F5",
    pass_c="#157A4B",
    alert="#B42318",
)

DARK_PALETTE = LucidPalette(
    name="lucid-dark",
    dark=True,
    canvas="#0E131B",
    recessed="#161D28",
    input_bg="#121822",
    btw_bg="#132033",
    rule="#2A3546",
    ink="#E8EEF6",
    muted="#8C99AE",
    cobalt="#3B7BFF",
    cyan="#22E4FF",
    thought="#7BA5FF",
    ghost="#1D2C4A",
    ghost_trace="#4A6AA8",
    pass_c="#27BE76",
    alert="#F97066",
)


def _to_textual_theme(p: LucidPalette) -> Theme:
    return Theme(
        name=p.name,
        primary=p.cobalt,
        secondary=p.cyan,
        accent=p.cobalt,
        foreground=p.ink,
        background=p.canvas,
        surface=p.recessed,
        panel=p.input_bg,
        success=p.pass_c,
        error=p.alert,
        warning=p.cyan,
        dark=p.dark,
        variables={
            "canvas": p.canvas,
            "recessed": p.recessed,
            "input-bg": p.input_bg,
            "btw-bg": p.btw_bg,
            "rule": p.rule,
            "ink": p.ink,
            "muted": p.muted,
            "cobalt": p.cobalt,
            "cyan": p.cyan,
            "ghost": p.ghost,
            "pass": p.pass_c,
            "alert": p.alert,
        },
    )


LUCID_LIGHT_THEME = _to_textual_theme(LIGHT_PALETTE)
LUCID_DARK_THEME = _to_textual_theme(DARK_PALETTE)

_OSC11_RE = re.compile(r"rgb:([0-9a-fA-F]{2,4})/([0-9a-fA-F]{2,4})/([0-9a-fA-F]{2,4})")


def _parse_osc11_dark(response: str) -> bool | None:
    m = _OSC11_RE.search(response)
    if not m:
        return None
    vals = []
    for grp in m.groups():
        denom = float((16 ** len(grp)) - 1)
        vals.append(int(grp, 16) / denom)
    luminance = 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]
    return luminance < 0.5


def _query_osc11_background(timeout_sec: float = 0.08) -> bool | None:
    """Query active terminal background RGB via OSC 11 without leaving garbage in stdin."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return None

    if os.name == "nt":
        # Only query OSC 11 on VT-capable Windows terminals (Windows Terminal, VS Code, WezTerm, etc.)
        if not (os.environ.get("WT_SESSION") or os.environ.get("TERM_PROGRAM") or os.environ.get("ANSICON")):
            return None
        try:
            import ctypes
            import msvcrt

            kernel32 = ctypes.windll.kernel32
            h_in = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
            h_out = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            old_in = ctypes.c_uint32()
            old_out = ctypes.c_uint32()
            if not kernel32.GetConsoleMode(h_in, ctypes.byref(old_in)):
                return None
            if not kernel32.GetConsoleMode(h_out, ctypes.byref(old_out)):
                return None

            ENABLE_VT_INPUT = 0x0200
            ENABLE_VT_OUTPUT = 0x0004
            try:
                # Disable line input & echo temporarily while reading OSC 11 reply
                kernel32.SetConsoleMode(h_in, ENABLE_VT_INPUT)
                kernel32.SetConsoleMode(h_out, old_out.value | ENABLE_VT_OUTPUT)
                sys.stdout.write("\x1b]11;?\x1b\\")
                sys.stdout.flush()

                buf: list[str] = []
                deadline = time.monotonic() + timeout_sec
                while time.monotonic() < deadline:
                    if msvcrt.kbhit():
                        ch = msvcrt.getwch()
                        buf.append(ch)
                        joined = "".join(buf)
                        if "\x07" in joined or "\x1b\\" in joined:
                            break
                    else:
                        time.sleep(0.005)
                return _parse_osc11_dark("".join(buf))
            finally:
                kernel32.SetConsoleMode(h_in, old_in.value)
                kernel32.SetConsoleMode(h_out, old_out.value)
        except Exception:  # noqa: BLE001
            return None

    # POSIX (macOS / Linux)
    try:
        import select
        import termios
        import tty

        fd = sys.stdin.fileno()
        old_attrs = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            sys.stdout.write("\x1b]11;?\x1b\\")
            sys.stdout.flush()
            buf = []
            deadline = time.monotonic() + timeout_sec
            while time.monotonic() < deadline:
                remaining = max(0.0, deadline - time.monotonic())
                ready, _, _ = select.select([fd], [], [], remaining)
                if not ready:
                    break
                chunk = os.read(fd, 64).decode("ascii", errors="ignore")
                if not chunk:
                    break
                buf.append(chunk)
                joined = "".join(buf)
                if "\x07" in joined or "\x1b\\" in joined:
                    break
            return _parse_osc11_dark("".join(buf))
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
    except Exception:  # noqa: BLE001
        return None


def detect_terminal_dark() -> bool:
    """Auto-detect whether the host terminal uses a dark or light background."""
    override = os.environ.get("LUCID_THEME", "").strip().lower()
    if override in ("dark", "lucid-dark"):
        return True
    if override in ("light", "lucid-light"):
        return False

    colorfgbg = os.environ.get("COLORFGBG", "").strip()
    if ";" in colorfgbg:
        parts = [p.strip() for p in colorfgbg.split(";") if p.strip().isdigit()]
        if parts:
            bg_idx = int(parts[-1])
            return bg_idx < 7 or bg_idx == 8

    osc = _query_osc11_background()
    if osc is not None:
        return osc

    # Non-interactive / headless fallback: keep light-field clinical default unless terminal hints dark.
    if os.environ.get("WT_SESSION"):
        return True
    return False


# 20x12 pixel bitmap of Lucid's synaptic action-potential neural wave (20 cols x 6 rows via half-blocks)
_WAVE_BITMAP: tuple[str, ...] = (
    "......##............",
    ".....####...........",
    "....##..##..........",
    "....##...#..........",
    "...##...............",
    ".###.....oo.....####",
    "####.....oo....####.",
    "..............##....",
    "..........#...##....",
    "..........##..##....",
    "...........####.....",
    "............##......",
)


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> str:
    t = max(0.0, min(1.0, t))
    r = int(round(c1[0] + (c2[0] - c1[0]) * t))
    g = int(round(c1[1] + (c2[1] - c1[1]) * t))
    b = int(round(c1[2] + (c2[2] - c1[2]) * t))
    return f"#{r:02x}{g:02x}{b:02x}"


def _pixel_color(ch: str, row: int, col: int, rows: int, cols: int, *, dark: bool) -> str | None:
    if ch == ".":
        return None
    if ch == "o":
        return "#4AEBFF" if dark else "#0A8FF5"
    u = col / max(1, cols - 1)
    v = row / max(1, rows - 1)
    t = 0.72 * u + 0.28 * v
    if dark:
        stops = ((34, 228, 255), (26, 168, 255), (59, 123, 255))
    else:
        stops = ((0, 198, 240), (10, 143, 245), (22, 82, 240))
    if t < 0.5:
        return _lerp_rgb(stops[0], stops[1], t * 2.0)
    return _lerp_rgb(stops[1], stops[2], (t - 0.5) * 2.0)


def render_pixel_logo(*, dark: bool = False) -> Text:
    """Render Lucid's cyan-to-cobalt synaptic neural wave in half-block pixel art (20x6 cells)."""
    out = Text()
    rows = len(_WAVE_BITMAP)
    cols = len(_WAVE_BITMAP[0])
    for r in range(0, rows, 2):
        top_row = _WAVE_BITMAP[r]
        bot_row = _WAVE_BITMAP[r + 1] if r + 1 < rows else "." * cols
        for c in range(cols):
            tc = _pixel_color(top_row[c], r, c, rows, cols, dark=dark)
            bc = _pixel_color(bot_row[c], r + 1, c, rows, cols, dark=dark)
            if tc and bc:
                if tc == bc:
                    out.append("█", style=tc)
                else:
                    out.append("▀", style=f"{tc} on {bc}")
            elif tc:
                out.append("▀", style=tc)
            elif bc:
                out.append("▄", style=bc)
            else:
                out.append(" ")
        if r + 2 < rows:
            out.append("\n")
    return out
