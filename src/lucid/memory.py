"""Fast in-context memory: trigger + FTS5 retrieval, post-failure reflection, and pruning."""

from __future__ import annotations

import re
from typing import Any

from lucid.config import ContextConfig
from lucid.db import LucidDB


class MemoryEngine:
    """Manages transient working memories that later consolidate into LoRA weights."""

    def __init__(self, db: LucidDB, config: ContextConfig | None = None) -> None:
        self.db = db
        self.config = config or ContextConfig()

    def retrieve(
        self,
        domain: str,
        query_text: str,
        *,
        active_tool: str = "",
        touched_paths: list[str] | None = None,
        last_error: str = "",
    ) -> list[dict[str, Any]]:
        """Return up to max_active_memories ordered by deterministic trigger match then FTS5."""
        limit = self.config.max_active_memories
        candidates: list[dict[str, Any]] = []
        seen: set[int] = set()
        paths = touched_paths or []

        def _add(rows: list[dict[str, Any]]) -> None:
            for row in rows:
                mid = int(row["id"])
                if mid not in seen:
                    seen.add(mid)
                    candidates.append(row)

        active = self.db.list_memories(domain=domain, status="active")

        # 1. Deterministic triggers (highest precision)
        error_hits: list[dict[str, Any]] = []
        path_hits: list[dict[str, Any]] = []
        tool_hits: list[dict[str, Any]] = []
        for mem in active:
            ttype = mem["trigger_type"]
            tval = (mem["trigger_value"] or "").lower()
            if not tval:
                continue
            if ttype == "error" and last_error and tval in last_error.lower():
                error_hits.append(mem)
            elif ttype == "path" and any(tval in p.lower() for p in paths):
                path_hits.append(mem)
            elif ttype == "tool" and active_tool and tval == active_tool.lower():
                tool_hits.append(mem)

        _add(error_hits)
        _add(path_hits)
        _add(tool_hits)

        # 2. Lexical FTS5 fallback for remaining slots
        if len(candidates) < limit and query_text.strip():
            _add(self.db.search_memories_fts(domain, query_text, limit=limit * 2))

        selected = candidates[:limit]
        self.db.bump_memory_hits([int(m["id"]) for m in selected])
        return selected

    def capture_from_recovery(
        self,
        *,
        domain: str,
        episode_id: int,
        failed_error: str,
        winning_action: str,
    ) -> int | None:
        """Create a compact trigger-attached memory when an episode recovers from an error."""
        err_key = _extract_error_signature(failed_error)
        action_summary = winning_action.strip().splitlines()[0][:140]
        if not action_summary:
            return None
        lesson = (
            f"When seeing '{err_key}', resolve with: {action_summary}"
            if err_key
            else f"Verified pattern: {action_summary}"
        )
        # Deduplicate against identical active lessons
        existing = self.db.list_memories(domain=domain, status="active")
        for m in existing:
            if m["lesson"].lower() == lesson.lower():
                return int(m["id"])
        return self.db.add_memory(
            domain=domain,
            lesson=lesson,
            trigger_type="error" if err_key else "fts",
            trigger_value=err_key,
            source_episode_id=episode_id,
        )

    def prune_consolidated(self, memory_ids: list[int], adapter_id: int) -> list[int]:
        if not memory_ids:
            return []
        self.db.mark_memories_consolidated(memory_ids, adapter_id)
        return list(memory_ids)


def _extract_error_signature(error_text: str) -> str:
    if not error_text:
        return ""
    m = re.search(r"([A-Za-z]+Error|Exception|command not found|No module named [^\s'\"]+)", error_text)
    if m:
        return m.group(1)[:60]
    first = error_text.strip().splitlines()[0]
    return first[:60]
