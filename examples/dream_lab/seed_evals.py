"""Seed deterministic eval_cases and starter working memories for examples/dream_lab."""

from __future__ import annotations

from pathlib import Path
import sys

from lucid.config import load_config
from lucid.db import LucidDB


def main() -> int:
    lab_dir = Path(__file__).resolve().parent
    cfg = load_config(workspace=lab_dir)
    db = LucidDB(cfg.db_path)
    py = f'"{sys.executable}"'
    try:
        existing_cases = db.list_eval_cases("coding")
        if existing_cases:
            print(f"dream_lab already seeded ({len(existing_cases)} eval cases in {cfg.db_path}).")
            return 0

        m_fmt = db.add_memory(
            "coding",
            "Format amounts in ledger.py as 'USD +12.50' or 'USD -0.75' using abs(cents) with divmod, never '$'.",
            trigger_type="path",
            trigger_value="ledger.py",
        )
        m_tag = db.add_memory(
            "coding",
            "Always normalize and validate ledger tags with validate_tag() (OPS, LAB, DEV only).",
            trigger_type="path",
            trigger_value="ledger.py",
        )

        # Anchor 1: existing passing invariant (must never regress)
        db.add_eval_case(
            "coding",
            prompt="Verify validate_tag and net_balance still pass in ledger.py without breaking existing behavior.",
            verify_cmd=f"{py} -m pytest tests/test_ledger.py -k test_validate_tag_and_net_balance -q -p no:cacheprovider",
            is_anchor=True,
        )
        # Linked case 1: formatting convention (prunes m_fmt once learned without hints)
        db.add_eval_case(
            "coding",
            prompt="Ensure format_cents in ledger.py handles positive, zero, and negative integer cents cleanly.",
            verify_cmd=f"{py} -m pytest tests/test_ledger.py -k test_format_cents -q -p no:cacheprovider",
            linked_memory_id=m_fmt,
            is_anchor=False,
        )
        # Linked case 2: tag validation convention (prunes m_tag once learned without hints)
        db.add_eval_case(
            "coding",
            prompt="Ensure total_by_tag in ledger.py validates the tag and sums matching integer cents.",
            verify_cmd=f"{py} -m pytest tests/test_ledger.py -k test_total_by_tag -q -p no:cacheprovider",
            linked_memory_id=m_tag,
            is_anchor=False,
        )
        # Anchor 2: full suite
        db.add_eval_case(
            "coding",
            prompt="Ensure daily_totals in ledger.py returns sorted dates with 0 for empty days and full pytest passes.",
            verify_cmd=f"{py} -m pytest tests/test_ledger.py -q -p no:cacheprovider",
            is_anchor=False,
        )

        print(f"Seeded 4 eval cases and 2 working memories into {cfg.db_path}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
