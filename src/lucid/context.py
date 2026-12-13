"""Strict token-budget context assembler with JIT hint eviction and 75% auto-compaction."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

from lucid.config import ContextConfig


def estimate_tokens(text: str) -> int:
    """Fast ~4 chars/token estimate (stdlib, zero tokenizer dependency in Wake)."""
    # shortcut: char/4 heuristic can drift ~15% on dense code, upgrade to exact tokenizer if budget gets tight
    return max(1, (len(text) + 3) // 4) if text else 0


def trim_to_tokens(text: str, max_tokens: int) -> str:
    if max_tokens <= 0:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text
    max_chars = max(16, max_tokens * 4 - 16)
    return text[:max_chars].rstrip() + "\n[... trimmed]"


def _extract_prior_files(prior_state: str) -> list[str]:
    files: list[str] = []
    for line in prior_state.splitlines():
        low = line.strip().lower()
        if low.startswith("files touched:") or low.startswith("files written"):
            _, _, rest = line.partition(":")
            for part in rest.split(","):
                item = part.strip()
                if item and item.lower() != "none" and item not in files:
                    files.append(item)
    return files


def fold_turns_to_state(goal: str, older_turns: list[dict[str, Any]], prior_state: str = "") -> str:
    """Deterministic compact checkpoint preserving files, checks, and open errors across compactions."""
    if prior_state and not older_turns:
        return prior_state

    files = _extract_prior_files(prior_state)
    written: list[str] = []
    last_check = "none"
    open_error = "none"

    for t in older_turns:
        args = t.get("tool_args") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        tname = str(t.get("tool_name") or "")
        p = args.get("path")
        if p:
            p_str = str(p)
            if p_str not in files:
                files.append(p_str)
            if tname in ("write_file", "patch_file") and p_str not in written:
                written.append(p_str)
        if tname == "run_cmd" and t.get("role") == "tool":
            shown = str(t.get("tool_output_shown") or t.get("content") or "")
            first_line = shown.splitlines()[0] if shown else ""
            last_check = first_line[:100] or "ran command"
            if "exit_code: 0" in first_line:
                open_error = "none"
            elif first_line:
                open_error = first_line[:100]
        elif t.get("role") == "tool":
            shown = str(t.get("tool_output_shown") or t.get("content") or "")
            first_line = shown.splitlines()[0] if shown else ""
            if any(first_line.lower().startswith(p) for p in ("patch rejected", "target text", "blocked:", "tool error", "file not found")):
                open_error = first_line[:100]

    lines = [
        f"Goal: {goal.strip()[:160]}",
        f"Files touched: {', '.join(files[-10:]) if files else 'none'}",
    ]
    if written:
        lines.append(f"Files modified: {', '.join(written[-8:])}")
    lines.append(f"Last check: {last_check}")
    lines.append(f"Open error: {open_error}")
    return "\n".join(lines)


def _format_turn_for_prompt(turn: dict[str, Any]) -> tuple[str, str]:
    role = str(turn.get("role") or "user")
    if role == "tool":
        body = str(turn.get("tool_output_shown") or turn.get("content") or "")
        return "user", f"[tool:{turn.get('tool_name', 'tool')}]\n{body}"

    content = str(turn.get("content") or "")
    tname = str(turn.get("tool_name") or "").strip()
    if role == "assistant" and tname:
        targs = turn.get("tool_args") or turn.get("tool_args_json") or {}
        if isinstance(targs, dict):
            # Avoid blowing context by replaying huge write_file/patch_file bodies in assistant call summaries.
            compact_args: dict[str, Any] = {}
            for k, v in targs.items():
                sv = str(v)
                if k in ("content", "replacement", "target") and len(sv) > 120:
                    compact_args[k] = f"<{len(sv)} chars>"
                else:
                    compact_args[k] = v
            arg_str = json.dumps(compact_args, ensure_ascii=False)
        else:
            arg_str = str(targs)
        call_sig = f"[called {tname}({arg_str[:220]})]"
        content = f"{content}\n{call_sig}".strip() if content else call_sig
    return role, content


def build_compaction_messages(
    *,
    domain: str,
    goal: str,
    prior_state: str,
    turns_to_compact: list[dict[str, Any]],
    max_input_tokens: int = 2400,
) -> list[dict[str, str]]:
    """Build a compact plain-text summarization request to fold older turns at 75% saturation."""
    transcript_lines: list[str] = []
    for t in turns_to_compact:
        role, content = _format_turn_for_prompt(t)
        snippet = trim_to_tokens(content, 160).replace("\n", " ")
        transcript_lines.append(f"- {role}: {snippet}")

    body = "\n".join(transcript_lines)
    body = trim_to_tokens(body, max_input_tokens)
    user_parts = [f"Task goal: {goal.strip()}"]
    if prior_state.strip():
        user_parts.append(f"Previous checkpoint:\n{prior_state.strip()}")
    user_parts.append(f"Completed steps to compact:\n{body}")
    user_parts.append(
        "Write a dense technical checkpoint under 180 words with these exact headers:\n"
        "Goal:\nFiles touched:\nImplemented details:\nVerified checks:\nOpen issues:\nNext steps:"
    )
    return [
        {
            "role": "system",
            "content": (
                f"You are Lucid ({domain}) compacting working context so the session can continue cleanly. "
                "Preserve exact file paths, key functions/APIs, verified results, errors, and remaining work. "
                "Plain text only; no JSON."
            ),
        },
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]


@dataclass(frozen=True)
class AssembledPrompt:
    messages: list[dict[str, str]]
    injected_memory_ids: list[int]
    total_tokens: int
    budget_tokens: int
    folded_state: str
    saturation: float = 0.0
    needs_compaction: bool = False


class ContextAssembler:
    """Enforces hard token ceilings across system, memory hints, and rolling auto-compacted turns."""

    def __init__(self, config: ContextConfig | None = None) -> None:
        self.config = config or ContextConfig()

    def build_system_prompt(
        self,
        domain: str,
        tool_schemas: list[dict[str, Any]],
        *,
        read_only: bool = False,
        side_chat: bool = False,
        skill_catalog: str = "",
    ) -> str:
        tool_lines = [
            f"- {t['name']}({', '.join(f'{k}: {v}' for k, v in t['args'].items())}): {t['desc']}"
            for t in tool_schemas
        ]
        if side_chat or (not tool_schemas and not read_only):
            raw = (
                f"You are Lucid ({domain}) in ephemeral side-chat mode.\n"
                "Answer the user's side question directly and concisely in plain text using the session context.\n"
                "No tools available; do not output JSON or attempt tool calls."
            )
            return trim_to_tokens(raw, self.config.system_budget_tokens)

        has_run_cmd = any(t.get("name") == "run_cmd" for t in tool_schemas)
        has_write = any(t.get("name") == "write_file" for t in tool_schemas)
        verify_rule = " Verify created/edited files with run_cmd before setting final." if has_run_cmd else ""
        project_rule = (
            " For greenfield or multi-file builds, prefer zero-dependency runtimes already available "
            "(for interactive visuals/games: index.html + style.css + modular .js files verifiable with node --check; "
            "for CLIs/scripts: Python stdlib), write one focused file per step with write_file, "
            "implement every requested feature completely (no placeholders), and never reference missing external image/audio files "
            "(render custom sprites/graphics procedurally via Canvas pixel-art arrays/paths or inline SVG)."
            if has_write
            else ""
        )
        json_contract = (
            'Respond strictly with JSON: {"thought": "...", "tool_call": {"name": "...", "arguments": {...}} | null, "final": "..." | null}. '
            f"Keep thought to 1-2 short sentences. Each turn set EITHER tool_call OR final (never both null).{project_rule}{verify_rule} "
            "In final, briefly summarize the real files created/verified and how to run them (never invent URLs)."
        )
        mode_note = (
            f"Read-only research subagent. Return a concise summary under 300 tokens.\n{json_contract}"
            if read_only
            else json_contract
        )
        raw = (
            f"You are Lucid ({domain}), an autonomous local coding agent. Complete tasks end-to-end with verified code.\n"
            f"{mode_note}\n"
            + ("Tools:\n" + "\n".join(tool_lines) if tool_lines else "No tools available; answer directly.")
        )
        if skill_catalog.strip():
            raw = f"{raw}\n\n{skill_catalog.strip()}"
        return trim_to_tokens(raw, self.config.system_budget_tokens)

    def format_hints(self, memories: list[dict[str, Any]]) -> tuple[str, list[int]]:
        """Pack up to max_active_memories within memory_budget_tokens."""
        chosen_lines: list[str] = []
        chosen_ids: list[int] = []
        used = 0
        for mem in memories[: self.config.max_active_memories]:
            line = f"- #{mem['id']}: {mem['lesson']}"
            cost = estimate_tokens(line)
            if used + cost > self.config.memory_budget_tokens:
                continue
            chosen_lines.append(line)
            chosen_ids.append(int(mem["id"]))
            used += cost
        if not chosen_lines:
            return "", []
        return "<hints>\n" + "\n".join(chosen_lines) + "\n</hints>", chosen_ids

    def assemble(
        self,
        *,
        domain: str,
        goal: str,
        tool_schemas: list[dict[str, Any]],
        history_turns: list[dict[str, Any]],
        prior_folded_state: str = "",
        active_memories: list[dict[str, Any]] | None = None,
        current_user_input: str | None = None,
        read_only: bool = False,
        side_chat: bool = False,
        extra_messages: list[dict[str, str]] | None = None,
        auto_window: bool = False,
        compacted_before_id: int | None = None,
        skill_catalog: str = "",
    ) -> AssembledPrompt:
        sys_text = self.build_system_prompt(
            domain,
            tool_schemas,
            read_only=read_only,
            side_chat=side_chat,
            skill_catalog=skill_catalog,
        )
        messages: list[dict[str, str]] = [{"role": "system", "content": sys_text}]
        used = estimate_tokens(sys_text)

        if auto_window:
            if compacted_before_id is not None:
                active_turns = [t for t in history_turns if int(t.get("id") or 0) > compacted_before_id]
            else:
                active_turns = list(history_turns)
            older: list[dict[str, Any]] = []
            recent = active_turns
            folded = prior_folded_state
        else:
            keep = max(1, self.config.raw_turns_kept * 2)
            older = history_turns[:-keep] if len(history_turns) > keep else []
            recent = history_turns[-keep:] if history_turns else []
            folded = fold_turns_to_state(goal, older, prior_folded_state)

        if older or folded:
            state_msg = f"Session state:\n{folded}"
            state_msg = trim_to_tokens(state_msg, 360 if auto_window else 180)
            messages.append({"role": "system", "content": state_msg})
            used += estimate_tokens(state_msg)

        hint_block, hint_ids = self.format_hints(active_memories or [])
        hint_tokens = estimate_tokens(hint_block)
        extras = list(extra_messages or [])
        extra_tokens = sum(estimate_tokens(str(m.get("content") or "")) for m in extras)
        current_tokens = estimate_tokens(current_user_input or "")
        reserve = hint_tokens + extra_tokens + current_tokens + 64
        turn_budget = max(256, self.config.active_budget_tokens - used - reserve)

        # Add recent turns from newest backward so newest observations always survive.
        kept_recent: list[dict[str, str]] = []
        recent_used = 0
        raw_recent_total = 0
        overflowed = False
        for turn in reversed(recent):
            role, content = _format_turn_for_prompt(turn)
            cost = estimate_tokens(content)
            raw_recent_total += cost
            if overflowed or recent_used + cost > turn_budget:
                if not kept_recent and not overflowed:
                    content = trim_to_tokens(content, turn_budget)
                    cost = estimate_tokens(content)
                    kept_recent.append({"role": role, "content": content})
                    recent_used += cost
                    overflowed = True
                else:
                    overflowed = True
                    continue
            else:
                kept_recent.append({"role": role, "content": content})
                recent_used += cost
        kept_recent.reverse()
        messages.extend(kept_recent)
        used += recent_used

        for m in extras:
            c = str(m.get("content") or "")
            if c:
                messages.append({"role": str(m.get("role") or "user"), "content": c})
                used += estimate_tokens(c)

        # Inject JIT hints at the very end (strongest small-model attention; never stored in history).
        if current_user_input is not None:
            tail = f"{current_user_input}\n\n{hint_block}" if hint_block else current_user_input
            messages.append({"role": "user", "content": tail})
            used += estimate_tokens(tail)
        elif hint_block:
            messages.append({"role": "user", "content": hint_block})
            used += hint_tokens

        budget = self.config.active_budget_tokens
        effective_used = used - recent_used + raw_recent_total if auto_window else used
        saturation = (effective_used / budget) if budget > 0 else 0.0
        needs_compaction = (saturation >= self.config.compact_threshold) or (auto_window and overflowed)

        return AssembledPrompt(
            messages=messages,
            injected_memory_ids=hint_ids,
            total_tokens=used,
            budget_tokens=budget,
            folded_state=folded,
            saturation=saturation,
            needs_compaction=needs_compaction,
        )
