"""Two-stage trajectory curator: deterministic SQL triage, LLM distillation, and replay mixing."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

from lucid.config import LucidConfig
from lucid.context import estimate_tokens, trim_to_tokens
from lucid.contracts import Event, EventSink, InferenceBackend
from lucid.db import LucidDB

_HINTS_RE = re.compile(r"<hints>.*?</hints>", re.IGNORECASE | re.DOTALL)

_TOOL_ERROR_PREFIXES = (
    "blocked:",
    "tool error (",
    "file not found:",
    "target text not found",
    "target text matched",
    "cannot patch missing file",
    "target must be non-empty",
    "command timed out",
    "command cannot be empty",
    "search pattern cannot be empty",
    "unknown tool:",
    "error:",
)

CURATOR_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "domain": {"type": "string"},
        "quality": {"type": "integer", "minimum": 1, "maximum": 5},
        "keep_turn_ids": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["domain", "quality", "keep_turn_ids"],
    "additionalProperties": False,
}

CURATOR_SYSTEM_PROMPT = (
    "You are Lucid's trajectory curator. Select only the clean, essential turn IDs needed to solve "
    "the task without dead ends or injected hints. Return strict JSON matching the schema with "
    "domain, quality (1-5), and keep_turn_ids chosen ONLY from the provided turn IDs."
)


@dataclass(frozen=True)
class CuratedBundle:
    domain: str
    dataset_dir: Path
    sft_count: int
    dpo_count: int
    replay_count: int
    scanned_episode_ids: list[int]
    kept_episode_ids: list[int]
    skipped_episode_ids: list[int]


def strip_hints(text: str) -> str:
    """Remove transient <hints>...</hints> blocks for true context distillation."""
    cleaned = _HINTS_RE.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _emit(emit: EventSink | None, event: Event) -> None:
    if emit is not None:
        emit(event)


def _normalize_key(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def _is_sft_qualified(ep: dict[str, Any]) -> bool:
    if ep.get("status") == "aborted":
        return False
    return ep.get("verifier_passed") == 1 or ep.get("user_signal") in ("accepted", "edited")


def _is_failed_episode(ep: dict[str, Any]) -> bool:
    return (
        ep.get("verifier_passed") == 0
        or ep.get("status") == "failed"
        or ep.get("user_signal") == "rejected"
    )


def _is_failed_tool_turn(turn: dict[str, Any]) -> bool:
    if turn.get("role") != "tool":
        return False
    raw = str(turn.get("tool_output_shown") or turn.get("tool_output_raw") or turn.get("content") or "").strip()
    if not raw:
        return False
    first_line = raw.splitlines()[0].strip()
    low_first = first_line.lower()
    if low_first.startswith("exit_code:"):
        return low_first != "exit_code: 0"
    if any(low_first.startswith(prefix) for prefix in _TOOL_ERROR_PREFIXES):
        return True
    if "is not allowed in this mode" in low_first:
        return True
    if turn.get("tool_name") == "run_cmd":
        low_all = raw.lower()
        return any(tok in low_all for tok in ("traceback (most recent call last)", "\nerror:", "failed"))
    return False


def _turn_assistant_text(turn: dict[str, Any]) -> str:
    content = strip_hints(str(turn.get("content") or ""))
    tool_name = str(turn.get("tool_name") or "").strip()
    if tool_name:
        payload = {
            "thought": content,
            "tool_call": {"name": tool_name, "arguments": turn.get("tool_args") or {}},
            "final": None,
        }
        return json.dumps(payload, ensure_ascii=False)
    return content


def _episode_final_response(turns: list[dict[str, Any]]) -> str:
    for turn in reversed(turns):
        if turn.get("role") == "assistant":
            text = _turn_assistant_text(turn)
            if text:
                return text
    return ""


def _has_assistant_content(turns: list[dict[str, Any]]) -> bool:
    return bool(_episode_final_response(turns))


def _deterministic_select_turns(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep clean trajectory turns, pruning failed tool attempts when a later assistant turn recovers."""
    non_system = [t for t in turns if t.get("role") != "system"]
    if not non_system:
        return []

    drop_indices: set[int] = set()
    for idx, turn in enumerate(non_system):
        if _is_failed_tool_turn(turn):
            has_later_assistant = any(
                t.get("role") == "assistant" and _turn_assistant_text(t)
                for t in non_system[idx + 1 :]
            )
            if has_later_assistant:
                drop_indices.add(idx)
                if idx > 0 and non_system[idx - 1].get("role") == "assistant":
                    drop_indices.add(idx - 1)

    kept = [t for i, t in enumerate(non_system) if i not in drop_indices]
    return kept if _has_assistant_content(kept) else non_system


def _turns_to_messages(domain: str, task_prompt: str, turns: list[dict[str, Any]]) -> list[dict[str, str]]:
    clean_prompt = strip_hints(task_prompt)
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": f"You are Lucid ({domain}). Solve the task directly with minimal, verified changes.",
        }
    ]
    body: list[dict[str, str]] = []
    for turn in turns:
        role = turn.get("role", "")
        if role == "system":
            continue
        if role == "user":
            text = strip_hints(str(turn.get("content") or ""))
            if text:
                body.append({"role": "user", "content": text})
        elif role == "assistant":
            text = _turn_assistant_text(turn)
            if text:
                body.append({"role": "assistant", "content": text})
        elif role == "tool":
            tool_out = strip_hints(
                str(turn.get("tool_output_shown") or turn.get("tool_output_raw") or turn.get("content") or "")
            )
            tool_name = str(turn.get("tool_name") or "tool")
            body.append({"role": "user", "content": f"[tool:{tool_name}]\n{tool_out}"})

    if clean_prompt and (not body or body[0]["role"] != "user"):
        body.insert(0, {"role": "user", "content": clean_prompt})
    elif clean_prompt and body[0]["role"] == "user" and body[0]["content"].startswith("[tool:"):
        body.insert(0, {"role": "user", "content": clean_prompt})

    messages.extend(body)
    return messages


def _fit_sft_messages(messages: list[dict[str, str]], max_seq_length: int) -> list[dict[str, str]] | None:
    """Trim or drop intermediate turns so total token count stays within max_seq_length."""
    if not messages or not any(m["role"] == "assistant" and m["content"] for m in messages):
        return None
    if sum(estimate_tokens(m["content"]) for m in messages) <= max_seq_length:
        return messages

    # Preserve system (idx 0), first user prompt, and final assistant response; prune middle first.
    sys_msg = messages[0]
    first_user_idx = next((i for i, m in enumerate(messages) if m["role"] == "user"), None)
    last_asst_idx = next((i for i in range(len(messages) - 1, -1, -1) if messages[i]["role"] == "assistant"), None)
    if first_user_idx is None or last_asst_idx is None or last_asst_idx <= first_user_idx:
        return None

    essential = [sys_msg, messages[first_user_idx], messages[last_asst_idx]]
    middle = [
        m for i, m in enumerate(messages) if i not in (0, first_user_idx, last_asst_idx)
    ]

    # Try keeping newest middle turns that fit.
    essential_tokens = sum(estimate_tokens(m["content"]) for m in essential)
    if essential_tokens <= max_seq_length:
        budget = max_seq_length - essential_tokens
        kept_middle: list[dict[str, str]] = []
        used = 0
        for m in reversed(middle):
            cost = estimate_tokens(m["content"])
            if used + cost <= budget:
                kept_middle.append(m)
                used += cost
        kept_middle.reverse()
        return [sys_msg, messages[first_user_idx], *kept_middle, messages[last_asst_idx]]

    # Even essential messages exceed budget: trim user and assistant proportionally.
    sys_budget = min(estimate_tokens(sys_msg["content"]), max(32, max_seq_length // 8))
    rem = max(64, max_seq_length - sys_budget)
    user_budget = max(32, rem // 2)
    asst_budget = max(32, rem - user_budget)
    trimmed = [
        {"role": "system", "content": trim_to_tokens(sys_msg["content"], sys_budget)},
        {"role": "user", "content": trim_to_tokens(messages[first_user_idx]["content"], user_budget)},
        {"role": "assistant", "content": trim_to_tokens(messages[last_asst_idx]["content"], asst_budget)},
    ]
    if not trimmed[1]["content"].strip() or not trimmed[2]["content"].strip():
        return None
    return trimmed


def _fit_dpo_record(record: dict[str, Any], max_seq_length: int) -> dict[str, Any] | None:
    prompt = strip_hints(str(record["prompt"]))
    chosen = strip_hints(str(record["chosen"]))
    rejected = strip_hints(str(record["rejected"]))
    if not prompt or not chosen or not rejected or chosen == rejected:
        return None

    total = estimate_tokens(prompt) + max(estimate_tokens(chosen), estimate_tokens(rejected))
    if total > max_seq_length:
        prompt_budget = max(32, max_seq_length // 2)
        resp_budget = max(32, max_seq_length - prompt_budget)
        prompt = trim_to_tokens(prompt, prompt_budget)
        chosen = trim_to_tokens(chosen, resp_budget)
        rejected = trim_to_tokens(rejected, resp_budget)
        if not chosen.strip() or not rejected.strip() or chosen == rejected:
            return None

    return {**record, "prompt": prompt, "chosen": chosen, "rejected": rejected}


def _interleave_replay(new_items: list[dict[str, Any]], replay_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Spread replay examples evenly through new examples to stabilize gradient updates."""
    if not replay_items:
        return list(new_items)
    if not new_items:
        return list(replay_items)
    result: list[dict[str, Any]] = []
    stride = max(1, len(new_items) // len(replay_items))
    r_idx = 0
    for i, item in enumerate(new_items):
        result.append(item)
        if (i + 1) % stride == 0 and r_idx < len(replay_items):
            result.append(replay_items[r_idx])
            r_idx += 1
    while r_idx < len(replay_items):
        result.append(replay_items[r_idx])
        r_idx += 1
    return result


class Curator:
    """Converts logged wake episodes into distilled SFT/DPO datasets with replay mixing."""

    def __init__(
        self,
        config: LucidConfig,
        db: LucidDB,
        backend: InferenceBackend | None = None,
    ) -> None:
        self.config = config
        self.db = db
        self.backend = backend

    def curate(
        self,
        domain: str,
        out_dir: Path,
        *,
        emit: EventSink | None = None,
    ) -> CuratedBundle:
        out_dir.mkdir(parents=True, exist_ok=True)
        pending = self.db.list_episodes(domain=domain, curated_status="pending", kind="task")
        _emit(
            emit,
            Event(
                stage="curate",
                kind="status",
                message=f"Stage A: scanning {len(pending)} pending episodes in '{domain}'",
                data={"domain": domain, "pending": len(pending)},
            ),
        )

        # --- Stage A: Deterministic SQL triage ---
        scanned_ids: list[int] = []
        skipped_ids: list[int] = []
        sft_candidates: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        dpo_raw: list[dict[str, Any]] = []
        fork_groups: dict[tuple[int, int | None], list[tuple[dict[str, Any], list[dict[str, Any]]]]] = {}

        for ep in pending:
            ep_id = int(ep["id"])
            if ep["status"] == "running" and ep["verifier_passed"] is None and ep["user_signal"] == "none":
                continue
            scanned_ids.append(ep_id)
            turns = self.db.get_turns(ep_id)

            if ep["status"] == "aborted" or not turns or not _has_assistant_content(turns):
                skipped_ids.append(ep_id)
                continue

            session = self.db.get_session(int(ep["session_id"]))
            if session and session["kind"] == "fork" and session["parent_session_id"] is not None:
                fkey = (int(session["parent_session_id"]), session["fork_turn_id"])
                fork_groups.setdefault(fkey, []).append((ep, turns))

            if _is_sft_qualified(ep):
                sft_candidates.append((ep, turns))
                dpo_raw.extend(self._extract_intra_episode_dpo(domain, ep, turns))
            elif not (session and session["kind"] == "fork" and _is_failed_episode(ep)):
                skipped_ids.append(ep_id)

        # Fork comparison DPO pairs (sibling forked sessions sharing parent_session_id & fork_turn_id)
        dpo_used_ep_ids: set[int] = set()
        for fkey, group in fork_groups.items():
            winners = [(ep, t) for ep, t in group if _is_sft_qualified(ep)]
            losers = [(ep, t) for ep, t in group if _is_failed_episode(ep) and not _is_sft_qualified(ep)]
            matched_losers: set[int] = set()
            for w_ep, w_turns in winners:
                chosen = _episode_final_response(w_turns)
                for l_ep, l_turns in losers:
                    if int(w_ep["session_id"]) == int(l_ep["session_id"]):
                        continue
                    rejected = _episode_final_response(l_turns)
                    prompt = strip_hints(str(w_ep["task_prompt"] or l_ep["task_prompt"]))
                    if prompt and chosen and rejected and chosen != rejected:
                        dpo_raw.append(
                            {
                                "source": "fork",
                                "domain": domain,
                                "fork_parent_session_id": fkey[0],
                                "fork_turn_id": fkey[1],
                                "prompt": prompt,
                                "chosen": chosen,
                                "rejected": rejected,
                                "episode_ids": [int(w_ep["id"]), int(l_ep["id"])],
                            }
                        )
                        dpo_used_ep_ids.add(int(w_ep["id"]))
                        dpo_used_ep_ids.add(int(l_ep["id"]))
                        matched_losers.add(int(l_ep["id"]))
            # Failed fork episodes that never paired with a winner are marked skipped.
            for l_ep, _ in losers:
                lid = int(l_ep["id"])
                if lid not in matched_losers and lid not in skipped_ids:
                    skipped_ids.append(lid)

        _emit(
            emit,
            Event(
                stage="curate",
                kind="metric",
                message=(
                    f"Stage A complete: {len(sft_candidates)} SFT candidates, "
                    f"{len(dpo_raw)} raw DPO pairs, {len(skipped_ids)} skipped"
                ),
                data={
                    "scanned": len(scanned_ids),
                    "sft_candidates": len(sft_candidates),
                    "dpo_candidates": len(dpo_raw),
                    "skipped": len(skipped_ids),
                },
            ),
        )

        # --- Stage B: Specialized Curator LLM distillation on warm backend ---
        use_llm = bool(self.backend is not None and self.backend.is_running())
        if sft_candidates:
            _emit(
                emit,
                Event(
                    stage="distill",
                    kind="status",
                    message=(
                        f"Stage B: distilling {len(sft_candidates)} trajectories "
                        f"({'warm Curator LLM' if use_llm else 'deterministic fallback'})"
                    ),
                    data={"use_llm": use_llm, "count": len(sft_candidates)},
                ),
            )

        new_sft_records: list[dict[str, Any]] = []
        seen_sft_keys: set[tuple[str, str]] = set()
        kept_ids_set: set[int] = set(dpo_used_ep_ids)
        max_seq = self.config.sleep.max_seq_length

        for ep, turns in sft_candidates:
            ep_id = int(ep["id"])
            selected_turns = self._distill_turns(domain, ep, turns, use_llm=use_llm, emit=emit)
            messages = _turns_to_messages(domain, str(ep["task_prompt"]), selected_turns)
            fitted = _fit_sft_messages(messages, max_seq)
            if fitted is None:
                if ep_id not in kept_ids_set and ep_id not in skipped_ids:
                    skipped_ids.append(ep_id)
                continue

            prompt_key = _normalize_key(strip_hints(str(ep["task_prompt"])))
            final_asst = next(
                (m["content"] for m in reversed(fitted) if m["role"] == "assistant"),
                "",
            )
            dedup_key = (prompt_key, _normalize_key(final_asst))
            if dedup_key in seen_sft_keys:
                if ep_id not in kept_ids_set and ep_id not in skipped_ids:
                    skipped_ids.append(ep_id)
                continue
            seen_sft_keys.add(dedup_key)
            kept_ids_set.add(ep_id)
            new_sft_records.append(
                {
                    "episode_id": ep_id,
                    "domain": domain,
                    "is_replay": False,
                    "messages": fitted,
                }
            )

        # --- Stage C: Dedup DPO, Mix Replay Buffer, Sequence-Limit & Write ---
        dpo_records: list[dict[str, Any]] = []
        seen_dpo_keys: set[tuple[str, str, str]] = set()
        for raw_pair in dpo_raw:
            fitted_pair = _fit_dpo_record(raw_pair, max_seq)
            if fitted_pair is None:
                continue
            dkey = (
                _normalize_key(fitted_pair["prompt"]),
                _normalize_key(fitted_pair["chosen"]),
                _normalize_key(fitted_pair["rejected"]),
            )
            if dkey in seen_dpo_keys:
                continue
            seen_dpo_keys.add(dkey)
            dpo_records.append(fitted_pair)

        replay_records = self._build_replay_records(
            domain=domain,
            new_sft_count=len(new_sft_records),
            seen_sft_keys=seen_sft_keys,
            max_seq=max_seq,
        )
        all_sft_records = _interleave_replay(new_sft_records, replay_records)

        sft_path = out_dir / "sft.jsonl"
        dpo_path = out_dir / "dpo.jsonl"
        manifest_path = out_dir / "manifest.json"

        sft_path.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in all_sft_records)
            + ("\n" if all_sft_records else ""),
            encoding="utf-8",
        )
        dpo_path.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in dpo_records)
            + ("\n" if dpo_records else ""),
            encoding="utf-8",
        )

        kept_ids = sorted(kept_ids_set)
        skipped_ids_clean = [eid for eid in scanned_ids if eid in set(skipped_ids) and eid not in kept_ids_set]

        manifest = {
            "domain": domain,
            "sft_count": len(all_sft_records),
            "new_sft_count": len(new_sft_records),
            "dpo_count": len(dpo_records),
            "replay_count": len(replay_records),
            "max_seq_length": max_seq,
            "curator_llm_used": use_llm,
            "scanned_episode_ids": scanned_ids,
            "kept_episode_ids": kept_ids,
            "skipped_episode_ids": skipped_ids_clean,
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        _emit(
            emit,
            Event(
                stage="distill",
                kind="metric",
                message=(
                    f"Dataset ready: {len(all_sft_records)} SFT ({len(replay_records)} replay), "
                    f"{len(dpo_records)} DPO"
                ),
                data={
                    "sft_count": len(all_sft_records),
                    "dpo_count": len(dpo_records),
                    "replay_count": len(replay_records),
                    "dataset_dir": str(out_dir),
                },
            ),
        )

        return CuratedBundle(
            domain=domain,
            dataset_dir=out_dir,
            sft_count=len(all_sft_records),
            dpo_count=len(dpo_records),
            replay_count=len(replay_records),
            scanned_episode_ids=scanned_ids,
            kept_episode_ids=kept_ids,
            skipped_episode_ids=skipped_ids_clean,
        )

    def _extract_intra_episode_dpo(
        self,
        domain: str,
        ep: dict[str, Any],
        turns: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Extract preference pairs where a failed tool turn is followed by a corrected recovery."""
        pairs: list[dict[str, Any]] = []
        prompt = strip_hints(str(ep["task_prompt"]))
        if not prompt:
            return pairs

        for idx, turn in enumerate(turns):
            if not _is_failed_tool_turn(turn):
                continue
            rejected_turn = next(
                (t for t in reversed(turns[:idx]) if t.get("role") == "assistant" and _turn_assistant_text(t)),
                None,
            )
            if rejected_turn is None:
                continue

            # Pick first subsequent assistant turn that does not immediately lead to another failed tool.
            chosen_turn = None
            for j in range(idx + 1, len(turns)):
                cand = turns[j]
                if cand.get("role") != "assistant" or not _turn_assistant_text(cand):
                    continue
                next_tool_failed = (
                    j + 1 < len(turns)
                    and turns[j + 1].get("role") == "tool"
                    and _is_failed_tool_turn(turns[j + 1])
                )
                if not next_tool_failed:
                    chosen_turn = cand
                    break

            if chosen_turn is None:
                continue
            rejected = _turn_assistant_text(rejected_turn)
            chosen = _turn_assistant_text(chosen_turn)
            if chosen and rejected and chosen != rejected:
                pairs.append(
                    {
                        "source": "intra_episode",
                        "domain": domain,
                        "prompt": prompt,
                        "chosen": chosen,
                        "rejected": rejected,
                        "episode_ids": [int(ep["id"])],
                    }
                )
        return pairs

    def _distill_turns(
        self,
        domain: str,
        ep: dict[str, Any],
        turns: list[dict[str, Any]],
        *,
        use_llm: bool,
        emit: EventSink | None,
    ) -> list[dict[str, Any]]:
        if not use_llm or self.backend is None:
            return _deterministic_select_turns(turns)

        valid_ids = {int(t["id"]) for t in turns}
        lines = [f"Task: {strip_hints(str(ep['task_prompt']))[:300]}", "Turns:"]
        for t in turns:
            if t.get("role") == "system":
                continue
            preview = strip_hints(
                str(t.get("content") or t.get("tool_output_shown") or t.get("tool_name") or "")
            ).replace("\n", " ")[:180]
            lines.append(f"- id={t['id']} role={t['role']}: {preview}")

        messages = [
            {"role": "system", "content": CURATOR_SYSTEM_PROMPT},
            {"role": "user", "content": "\n".join(lines)},
        ]
        try:
            resp = self.backend.complete(
                messages,
                json_schema=CURATOR_JSON_SCHEMA,
                max_tokens=256,
                temperature=0.0,
            )
            payload = json.loads(resp.content)
        except Exception:
            return _deterministic_select_turns(turns)

        if not isinstance(payload, dict):
            return _deterministic_select_turns(turns)

        quality = payload.get("quality")
        raw_ids = payload.get("keep_turn_ids")
        if (
            not isinstance(quality, int)
            or isinstance(quality, bool)
            or quality < 2
            or quality > 5
            or not isinstance(raw_ids, list)
        ):
            return _deterministic_select_turns(turns)

        # Hard guardrail: reject any hallucinated/unknown turn IDs against SQLite truth.
        validated_ids: set[int] = set()
        rejected_count = 0
        for item in raw_ids:
            if isinstance(item, int) and not isinstance(item, bool) and item in valid_ids:
                validated_ids.add(item)
            else:
                rejected_count += 1

        if rejected_count > 0:
            _emit(
                emit,
                Event(
                    stage="distill",
                    kind="status",
                    message=f"Rejected {rejected_count} hallucinated turn ID(s) on episode #{ep['id']}",
                    data={"episode_id": int(ep["id"]), "rejected_ids": rejected_count},
                ),
            )

        selected = [t for t in turns if int(t["id"]) in validated_ids and t.get("role") != "system"]
        if not selected or not _has_assistant_content(selected):
            return _deterministic_select_turns(turns)
        return selected

    def _build_replay_records(
        self,
        *,
        domain: str,
        new_sft_count: int,
        seen_sft_keys: set[tuple[str, str]],
        max_seq: int,
    ) -> list[dict[str, Any]]:
        ratio = self.config.sleep.replay_ratio
        if new_sft_count <= 0 or ratio <= 0.0:
            return []

        target = max(1, round(new_sft_count * ratio / (1.0 - ratio)))
        consolidated = self.db.list_episodes(domain=domain, curated_status="consolidated", kind="task")
        replay_records: list[dict[str, Any]] = []

        # Walk newest-first so recently consolidated capabilities stay fresh.
        for ep in reversed(consolidated):
            if len(replay_records) >= target:
                break
            if not _is_sft_qualified(ep):
                continue
            turns = self.db.get_turns(int(ep["id"]))
            if not turns or not _has_assistant_content(turns):
                continue
            selected = _deterministic_select_turns(turns)
            messages = _turns_to_messages(domain, str(ep["task_prompt"]), selected)
            fitted = _fit_sft_messages(messages, max_seq)
            if fitted is None:
                continue
            prompt_key = _normalize_key(strip_hints(str(ep["task_prompt"])))
            final_asst = next((m["content"] for m in reversed(fitted) if m["role"] == "assistant"), "")
            dedup_key = (prompt_key, _normalize_key(final_asst))
            if dedup_key in seen_sft_keys:
                continue
            seen_sft_keys.add(dedup_key)
            replay_records.append(
                {
                    "episode_id": int(ep["id"]),
                    "domain": domain,
                    "is_replay": True,
                    "messages": fitted,
                }
            )
        return replay_records
