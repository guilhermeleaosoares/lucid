"""Tiny integer-cents lab ledger with strict project conventions for testing Lucid /dream."""

from __future__ import annotations

from dataclasses import dataclass

ALLOWED_TAGS = frozenset({"OPS", "LAB", "DEV"})


@dataclass(frozen=True)
class Entry:
    date: str       # YYYY-MM-DD (UTC ISO date)
    tag: str        # Must be in ALLOWED_TAGS
    cents: int      # Signed integer cents (never float)
    note: str = ""


def validate_tag(tag: str) -> str:
    clean = tag.strip().upper()
    if clean not in ALLOWED_TAGS:
        raise ValueError(f"unknown tag: {tag}")
    return clean


def format_cents(cents: int) -> str:
    """Project convention: 'USD +12.50' or 'USD -0.75' (no '$' symbol)."""
    # Use abs(cents) for formatting, then apply sign
    abs_cents = abs(cents)
    whole, frac = divmod(abs_cents, 100)
    sign = "+" if cents >= 0 else "-"
    return f"USD {sign}{whole}.{frac:02d}"
    """Project convention: 'USD +12.50' or 'USD -0.75' (no '$' symbol)."""
    # Intentional starter bug for task 1: negative cents produce 'USD +-0.75'
    sign = "+" if cents >= 0 else "-"
    whole, frac = divmod(cents, 100)
    return f"USD {sign}{whole}.{frac:02d}"


def net_balance(entries: list[Entry]) -> int:
    """Return signed integer cents balance across all entries."""
    total = 0
    for e in entries:
        validate_tag(e.tag)
        total += e.cents
    return total


def total_by_tag(entries: list[Entry], tag: str) -> int:
    """Return signed integer cents for one validated tag."""
    validated_tag = validate_tag(tag)
    total = 0
    for entry in entries:
        if entry.tag.upper() == validated_tag:
            total += entry.cents
    return total
    """Return signed integer cents for one validated tag."""
    # Intentional starter gap for task 2: does not validate_tag or filter properly yet
    raise NotImplementedError("total_by_tag not implemented yet")


def daily_totals(entries: list[Entry], dates: list[str]) -> dict[str, int]:
    """Return chronological {date: cents} map; empty dates must map to 0."""
    # Normalize dates to ensure chronological order
    sorted_dates = sorted(set(dates))
    totals: dict[str, int] = {}
    for date in sorted_dates:
        totals[date] = 0
    
    for e in entries:
        validate_tag(e.tag)
        if e.date in totals:
            totals[e.date] += e.cents
    return totals
    """Return chronological {date: cents} map; empty dates must map to 0."""
    # Intentional starter bug for task 3: drops empty dates and does not sort keys
    totals: dict[str, int] = {}
    for e in entries:
        validate_tag(e.tag)
        totals[e.date] = totals.get(e.date, 0) + e.cents
    return totals
