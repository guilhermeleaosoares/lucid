"""Deterministic test suite for the dream_lab ledger benchmark."""

from __future__ import annotations

import pytest

from ledger import Entry, daily_totals, format_cents, net_balance, total_by_tag, validate_tag


def test_validate_tag_and_net_balance() -> None:
    assert validate_tag("lab") == "LAB"
    with pytest.raises(ValueError, match="unknown tag"):
        validate_tag("MARKETING")

    items = [Entry("2026-12-01", "LAB", 1250), Entry("2026-12-01", "OPS", -250)]
    assert net_balance(items) == 1000


def test_format_cents_positive_zero_and_negative() -> None:
    assert format_cents(1250) == "USD +12.50"
    assert format_cents(0) == "USD +0.00"
    assert format_cents(-75) == "USD -0.75"
    assert format_cents(-1205) == "USD -12.05"


def test_total_by_tag_filters_and_validates() -> None:
    items = [
        Entry("2026-12-01", "DEV", 500),
        Entry("2026-12-02", "LAB", -125),
        Entry("2026-12-03", "DEV", 300),
    ]
    assert total_by_tag(items, "dev") == 800
    assert total_by_tag(items, "OPS") == 0
    with pytest.raises(ValueError, match="unknown tag"):
        total_by_tag(items, "NOPE")


def test_daily_totals_sorted_with_zero_empty_days() -> None:
    items = [
        Entry("2026-12-03", "DEV", 400),
        Entry("2026-12-01", "LAB", -50),
    ]
    res = daily_totals(items, ["2026-12-03", "2026-12-02", "2026-12-01"])
    assert list(res.keys()) == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert res == {"2026-12-01": -50, "2026-12-02": 0, "2026-12-03": 400}
