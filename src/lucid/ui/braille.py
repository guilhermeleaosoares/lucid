"""2x4 Unicode Braille canvas and deterministic LoRA matrix renderers for clinical telemetry."""

from __future__ import annotations

import math
from rich.text import Text

# Unicode Braille (U+2800..U+28FF) dot bitmask indexed by [sub_row 0..3][sub_col 0..1]
_DOT_BITS: tuple[tuple[int, int], ...] = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)

# Bottom-up fill bitmasks for 1-row Braille sparklines (left sub-col, right sub-col)
_COL_LEVELS_L: tuple[int, ...] = (0x00, 0x40, 0x44, 0x46, 0x47)
_COL_LEVELS_R: tuple[int, ...] = (0x00, 0x80, 0xA0, 0xB0, 0xB8)

# Clinical palette tokens
COBALT = "#1652F0"
COBALT_MID = "#5A84F2"
GHOST = "#9EB6F5"
RULE = "#CBD4DF"
MUTED = "#526072"


def _clean_values(values: list[float] | None) -> list[float]:
    if not values:
        return []
    return [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(float(v))]


def _resample(values: list[float], target_len: int) -> list[float]:
    """Linearly resample values to target_len points for continuous plotting."""
    if not values or target_len <= 0:
        return []
    if len(values) == 1:
        return [values[0]] * target_len
    if len(values) == target_len:
        return list(values)
    last_src = len(values) - 1
    last_dst = max(1, target_len - 1)
    out: list[float] = []
    for i in range(target_len):
        pos = (i / last_dst) * last_src
        lo = int(math.floor(pos))
        hi = min(last_src, lo + 1)
        frac = pos - lo
        out.append(values[lo] * (1.0 - frac) + values[hi] * frac)
    return out


def _plot_series(
    series: list[float],
    px_w: int,
    px_h: int,
    y_min: float,
    y_max: float,
    *,
    full_span: bool = True,
) -> list[list[int]]:
    """Rasterize a 1D float series into a [height][width] grid of Braille bitmasks."""
    width = px_w // 2
    height = px_h // 4
    grid = [[0] * width for _ in range(height)]
    if not series or px_w <= 0 or px_h <= 0:
        return grid

    span = max(1e-9, y_max - y_min)
    pts = _resample(series, px_w) if full_span else series[:px_w]

    def _to_y(val: float) -> int:
        norm = max(0.0, min(1.0, (val - y_min) / span))
        return max(0, min(px_h - 1, int(round((1.0 - norm) * (px_h - 1)))))

    prev_y: int | None = None
    for x, val in enumerate(pts):
        y = _to_y(val)
        y_start, y_end = (y, y) if prev_y is None else (min(prev_y, y), max(prev_y, y))
        for py in range(y_start, y_end + 1):
            cell_r, sub_r = divmod(py, 4)
            cell_c, sub_c = divmod(x, 2)
            grid[cell_r][cell_c] |= _DOT_BITS[sub_r][sub_c]
        prev_y = y
    return grid


def render_oscilloscope(
    live_values: list[float],
    ghost_values: list[float] | None = None,
    width: int = 56,
    height: int = 8,
    *,
    cobalt: str = COBALT,
    ghost_color: str = GHOST,
    rule: str = RULE,
    muted: str = MUTED,
) -> Text:
    """Render a calibrated 2x4 Braille oscilloscope with Cobalt live trace and Ghost reference."""
    width = max(8, width)
    height = max(3, height)
    live = _clean_values(live_values)
    ghost = _clean_values(ghost_values)
    combined = live + ghost

    if combined:
        raw_lo = min(combined)
        raw_hi = max(combined)
        if raw_hi - raw_lo < 1e-4:
            pad = max(0.25, abs(raw_hi) * 0.15)
            y_min, y_max = max(0.0, raw_lo - pad), raw_hi + pad
        else:
            pad = (raw_hi - raw_lo) * 0.08
            y_min, y_max = max(0.0, raw_lo - pad), raw_hi + pad
    else:
        y_min, y_max = 0.0, 2.0

    px_w = width * 2
    px_h = height * 4
    ghost_grid = _plot_series(ghost, px_w, px_h, y_min, y_max, full_span=True)
    live_grid = _plot_series(live, px_w, px_h, y_min, y_max, full_span=True)

    mid_row = height // 2
    y_mid = (y_min + y_max) / 2.0
    out = Text()

    for r in range(height):
        if r == 0:
            tick = f"{y_max:5.2f} "
        elif r == mid_row:
            tick = f"{y_mid:5.2f} "
        elif r == height - 1:
            tick = f"{y_min:5.2f} "
        else:
            tick = "      "
        out.append(tick, style=muted)
        out.append("│", style=rule)

        # Find rightmost column with live signal on this row for focal emphasis
        for c in range(width):
            l_mask = live_grid[r][c]
            g_mask = ghost_grid[r][c]
            mask = l_mask | g_mask
            ch = chr(0x2800 | mask)
            if l_mask:
                style = f"bold {cobalt}" if c >= width - 2 else cobalt
            elif g_mask:
                style = ghost_color
            else:
                style = rule
            out.append(ch, style=style)
        out.append("\n")

    # Calibrated X-axis baseline
    out.append("      └", style=rule)
    out.append("─" * width, style=rule)
    out.append("\n")

    # Subtle axis legend row
    if live:
        left_lbl = "step 1"
        right_lbl = f"step {len(live)}  loss {live[-1]:.3f}"
    elif ghost:
        left_lbl = "prior cycle"
        right_lbl = f"{len(ghost)} pts"
    else:
        left_lbl = "awaiting signal"
        right_lbl = ""
    gap = max(1, width - len(left_lbl) - len(right_lbl))
    out.append("       ", style=muted)
    out.append(left_lbl, style=muted)
    out.append(" " * gap, style=muted)
    out.append(right_lbl, style=cobalt if live else muted)
    return out


def render_sparkline(values: list[float], width: int = 24) -> str:
    """Render a compact 1-row 2x4 Braille sparkline (2 horizontal bins per cell)."""
    if width <= 0:
        return ""
    clean = _clean_values(values)
    if not clean:
        return "\u2800" * width

    bins = _resample(clean, width * 2)
    lo = min(bins)
    hi = max(bins)
    span = hi - lo

    chars: list[str] = []
    for c in range(width):
        v_left = bins[c * 2]
        v_right = bins[c * 2 + 1]
        if span < 1e-9:
            lvl_l = lvl_r = 2 if hi > 0 else 1
        else:
            lvl_l = max(1, min(4, int(round(((v_left - lo) / span) * 3)) + 1))
            lvl_r = max(1, min(4, int(round(((v_right - lo) / span) * 3)) + 1))
        mask = _COL_LEVELS_L[lvl_l] | _COL_LEVELS_R[lvl_r]
        chars.append(chr(0x2800 | mask))
    return "".join(chars)


def render_synaptic_matrix(
    rows: int = 4,
    cols: int = 12,
    grad_norm: float = 0.0,
    absorbed_ratio: float = 0.0,
    step: int = 0,
    *,
    cobalt: str = COBALT,
    cobalt_mid: str = COBALT_MID,
    ghost_color: str = GHOST,
    rule: str = RULE,
) -> Text:
    """Render a deterministic LoRA rank transfer matrix driven by grad_norm and absorption."""
    rows = max(1, rows)
    cols = max(1, cols)
    total = rows * cols
    ratio = max(0.0, min(1.0, float(absorbed_ratio)))
    norm = max(0.0, min(5.0, float(grad_norm)))
    locked_count = int(round(ratio * total))

    # Deterministic left-to-right diagonal wave order so weight lock-in flows toward Adapter core
    ordered = sorted(
        ((r, c) for r in range(rows) for c in range(cols)),
        key=lambda rc: (rc[1] * 2 + rc[0], rc[0], rc[1]),
    )
    locked = set(ordered[:locked_count])

    out = Text()
    for r in range(rows):
        for c in range(cols):
            if (r, c) in locked:
                out.append("⣿", style=f"bold {cobalt}")
            else:
                # Deterministic phase field modulated by real grad_norm and training step
                phase = math.sin((c * 0.75) + (r * 1.15) + (step * 0.65)) * 0.5 + 0.5
                energy = (norm / 1.5) * (0.35 + 0.65 * phase)
                if energy >= 0.85:
                    out.append("⣷", style=cobalt)
                elif energy >= 0.45:
                    out.append("⣤", style=cobalt_mid)
                elif energy >= 0.15:
                    out.append("⣀", style=ghost_color)
                else:
                    out.append("⠂", style=rule)
            if c < cols - 1:
                out.append(" ")
        if r < rows - 1:
            out.append("\n")
    return out
