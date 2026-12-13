"""Wake harness: tool execution loop, /btw side-chat, /fork branching, and read-only subagents."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import re
import threading
from typing import Any, Iterator

from lucid.config import EFFORT_PRESETS, LucidConfig, VALID_EFFORTS
from lucid.context import (
    ContextAssembler,
    build_compaction_messages,
    estimate_tokens,
    fold_turns_to_state,
    trim_to_tokens,
)
from lucid.contracts import DomainRouter, Event, EventSink, InferenceBackend, ToolResult
from lucid.db import LucidDB
from lucid.gpu_lock import GpuLock
from lucid.inference import RuleDomainRouter, TURN_RESPONSE_SCHEMA
from lucid.mcp import McpManager
from lucid.memory import MemoryEngine
from lucid.skills import SkillRegistry
from lucid.tools import WorkspaceTools


_DELEGATE_SCHEMA: dict[str, Any] = {
    "name": "delegate",
    "desc": "Run a read-only research subagent in an isolated context and return a concise summary.",
    "args": {"subtask": "str"},
}
_LOAD_SKILL_SCHEMA: dict[str, Any] = {
    "name": "load_skill",
    "desc": "Load full instructions for a skill by exact name ONLY when the task requires it.",
    "args": {"name": "str"},
}
_CODE_EXTS = (".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css")

_VALID_USER_SIGNALS = frozenset({"none", "accepted", "edited", "rejected"})
_PLACEHOLDER_RE = re.compile(
    r"\b(TODO|FIXME|NotImplementedError|for now|placeholder|coming soon)\b",
    re.IGNORECASE,
)
_HTML_ASSET_RE = re.compile(
    r"""<(?:script|link|img|audio|source)\b[^>]*?\b(?:src|href)\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_HTML_ID_RE = re.compile(r"""\bid\s*=\s*["']([A-Za-z0-9_-]+)["']""")
_CSS_URL_RE = re.compile(r"""url\(\s*["']?([^"')]+?)["']?\s*\)""", re.IGNORECASE)
_JS_ASSET_RE = re.compile(
    r"""(?:\.src\s*=|\bfetch\s*\()\s*["']([^"'$\n]+?\.(?:png|jpe?g|gif|svg|webp|ico|wav|mp3|ogg|json|js|css))["']""",
    re.IGNORECASE,
)
_JS_DOM_QUERY_RE = re.compile(
    r"""\b(?:getElementById\(\s*["']([A-Za-z0-9_-]+)["']\s*\)|querySelector\(\s*["']#([A-Za-z0-9_-]+)["']\s*\))"""
)
_JS_DOM_ASSIGN_ID_RE = re.compile(
    r"""(?:\.id\s*=\s*["']([A-Za-z0-9_-]+)["']|setAttribute\(\s*["']id["']\s*,\s*["']([A-Za-z0-9_-]+)["']\s*\))"""
)
_MEDIA_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".wav", ".mp3", ".ogg")
_HTML_CANVAS_RE = re.compile(r"""<canvas\b([^>]*)>""", re.IGNORECASE)
_JS_CANVAS_SIZE_RE = re.compile(r"""\.\s*(?:width|height)\s*=""")


def _find_placeholder_hit(workspace: Path, rel_paths: list[str]) -> str | None:
    """Scan recently edited files for obvious incomplete placeholder markers."""
    for rel in rel_paths:
        p = (workspace / rel).resolve()
        if not p.is_file():
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for idx, line in enumerate(lines, start=1):
            if _PLACEHOLDER_RE.search(line):
                return f"{rel}:{idx}: {line.strip()[:100]}"
    return None


def _is_external_ref(ref: str) -> bool:
    return not ref or ref.startswith(("http://", "https://", "//", "data:", "blob:", "mailto:", "#")) or "${" in ref


def _check_web_references(workspace: Path, rel_paths: list[str]) -> list[str]:
    """Deterministically verify local HTML/CSS/JS asset paths and JS DOM ID queries."""
    issues: list[str] = []
    html_ids: set[str] = set()
    js_created_ids: set[str] = set()
    has_html = False
    unsized_canvas_html: list[str] = []
    loaded_scripts: set[str] = set()
    js_files: list[tuple[str, str]] = []

    def _check_ref(owner: str, parent: Path, raw_ref: str) -> None:
        clean = raw_ref.strip().split("?", 1)[0].split("#", 1)[0]
        if _is_external_ref(clean):
            return
        if (parent / clean).resolve().is_file() or (workspace / clean).resolve().is_file():
            return
        hint = " (draw graphics/sprites procedurally in Canvas/SVG instead of referencing missing media)" if clean.lower().endswith(_MEDIA_EXTS) else ""
        msg = f"{owner} references missing local file '{raw_ref}'{hint}"
        if msg not in issues:
            issues.append(msg)

    for rel in rel_paths:
        p = (workspace / rel).resolve()
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        low = rel.lower()
        if low.endswith((".html", ".htm")):
            has_html = True
            html_ids.update(_HTML_ID_RE.findall(text))
            for attrs in _HTML_CANVAS_RE.findall(text):
                if not re.search(r"\bwidth\s*=", attrs, re.IGNORECASE) or not re.search(r"\bheight\s*=", attrs, re.IGNORECASE):
                    if rel not in unsized_canvas_html:
                        unsized_canvas_html.append(rel)
            for ref in _HTML_ASSET_RE.findall(text):
                clean = ref.strip().split("?", 1)[0].split("#", 1)[0]
                if clean.lower().endswith((".js", ".mjs")):
                    loaded_scripts.add(clean.lstrip("./").replace("\\", "/").lower())
                _check_ref(rel, p.parent, ref)
        elif low.endswith(".css"):
            for ref in _CSS_URL_RE.findall(text):
                _check_ref(rel, p.parent, ref)
        elif low.endswith((".js", ".mjs")):
            js_files.append((rel, text))
            for ref in _JS_ASSET_RE.findall(text):
                _check_ref(rel, p.parent, ref)
            for m in _JS_DOM_ASSIGN_ID_RE.finditer(text):
                js_created_ids.add(m.group(1) or m.group(2))

    if has_html and js_files:
        known_ids = html_ids | js_created_ids
        avail = ", ".join(sorted(html_ids)) if html_ids else "none"
        js_sets_size = any(_JS_CANVAS_SIZE_RE.search(text) for _, text in js_files)
        if unsized_canvas_html and not js_sets_size:
            issues.append(
                f"{unsized_canvas_html[0]} has a <canvas> without explicit width/height in HTML or JS "
                "(defaults to 300x150 and clips content); set canvas.width and canvas.height explicitly."
            )
        for rel, text in js_files:
            norm_rel = rel.lstrip("./").replace("\\", "/").lower()
            is_test_js = norm_rel.startswith(("test/", "tests/")) or norm_rel.endswith((".test.js", ".spec.js"))
            if not is_test_js and loaded_scripts and norm_rel not in loaded_scripts and Path(norm_rel).name not in loaded_scripts:
                # Also allow ES module imports from another loaded JS file.
                imported_by_js = any(
                    Path(norm_rel).name in other_txt or norm_rel in other_txt
                    for other_rel, other_txt in js_files
                    if other_rel != rel
                )
                if not imported_by_js:
                    issues.append(f"{rel} is not loaded by any <script src> tag in HTML (add <script src=\"{rel}\"></script>)")
            for m in _JS_DOM_QUERY_RE.finditer(text):
                dom_id = m.group(1) or m.group(2)
                if dom_id and dom_id not in known_ids:
                    msg = f"{rel} queries missing HTML id '{dom_id}' (declared HTML ids: {avail})"
                    if msg not in issues:
                        issues.append(msg)
    return issues


@dataclass(frozen=True)
class TurnOutcome:
    episode_id: int
    session_id: int
    final_text: str
    verifier_passed: bool | None
    steps: int
    injected_memory_ids: list[int]
    captured_memory_id: int | None


class WakeHarness:
    """Executes interactive Wake turns with strict context budgeting and trajectory logging."""

    def __init__(
        self,
        config: LucidConfig,
        db: LucidDB,
        backend: InferenceBackend,
        tools: WorkspaceTools | None = None,
        memory: MemoryEngine | None = None,
        context: ContextAssembler | None = None,
        router: DomainRouter | None = None,
        gpu_lock: GpuLock | None = None,
        skills: SkillRegistry | None = None,
        mcp: McpManager | None = None,
    ) -> None:
        self.config = config
        self.db = db
        self.backend = backend
        self.tools = tools or WorkspaceTools(
            config.workspace,
            config.tools,
            max_output_lines=config.context.tool_output_max_lines,
        )
        self.memory = memory or MemoryEngine(db, config.context)
        self.context = context or ContextAssembler(config.context)
        self.router = router or RuleDomainRouter(config.paths.default_domain)
        self.gpu_lock = gpu_lock
        self.skills = skills or SkillRegistry(self.tools.workspace)
        self.mcp = mcp or McpManager(
            self.tools.workspace,
            max_output_lines=config.context.tool_output_max_lines,
        )
        self.effort: str = config.model.effort

    def close(self) -> None:
        """Release connected MCP subprocesses cleanly."""
        self.mcp.close()

    def set_effort(self, effort: str) -> None:
        val = effort.strip().lower()
        if val not in VALID_EFFORTS:
            raise ValueError(f"Invalid effort '{effort}'; expected one of {VALID_EFFORTS}")
        self.effort = val

    def _effort_params(self) -> tuple[int, float, str]:
        preset = EFFORT_PRESETS.get(self.effort, EFFORT_PRESETS["medium"])
        return int(preset["max_tokens"]), float(preset["temperature"]), self.effort

    @contextmanager
    def _hold_gpu(self, owner: str = "wake") -> Iterator[None]:
        if self.gpu_lock is not None and self.gpu_lock.owner is None:
            with self.gpu_lock.hold(owner):
                yield
        else:
            yield

    def _ensure_backend_running(self, domain: str) -> None:
        healthy_check = getattr(self.backend, "is_healthy", None)
        if self.backend.is_running() and (healthy_check is None or healthy_check()):
            return
        active = self.db.get_active_adapter(domain)
        gguf = str(active.get("gguf_path") or "").strip() if active else ""
        adapter_path = Path(gguf) if gguf and Path(gguf).is_file() else None
        self.backend.start(adapter_path)

    @staticmethod
    def _emit(
        emit: EventSink | None,
        kind: str,
        message: str,
        data: dict[str, Any] | None = None,
        *,
        stage: str = "wake",
    ) -> None:
        if emit is not None:
            emit(Event(stage=stage, kind=kind, message=message, data=data or {}))

    def run_task(
        self,
        session_id: int,
        prompt: str,
        *,
        verifier_cmd: str = "",
        max_steps: int | None = None,
        use_memory: bool = True,
        cancel_event: threading.Event | None = None,
        emit: EventSink | None = None,
    ) -> TurnOutcome:
        session = self.db.get_session(session_id)
        if session is None:
            raise KeyError(f"Session {session_id} not found")

        domain = session["domain"] or self.router.route(prompt, Path(session["workspace_path"]))
        prior_turns = self.db.get_session_turns(session_id, include_btw=False, limit=200)
        folded_state = str(session["folded_state"] or "")
        compacted_before_id: int | None = None

        active_adapter = self.db.get_active_adapter(domain)
        if session["kind"] == "subagent":
            ep_adapter_id = session["adapter_id"]
        else:
            ep_adapter_id = int(active_adapter["id"]) if active_adapter is not None else None
        episode_id = self.db.create_episode(
            session_id,
            domain,
            prompt,
            adapter_id=ep_adapter_id,
            kind="task",
            verifier_cmd=verifier_cmd,
        )
        self._emit(emit, "status", f"Started task episode #{episode_id}", {"episode_id": episode_id, "domain": domain})

        seq = 1
        self.db.add_turn(episode_id, seq, "user", prompt, token_est=estimate_tokens(prompt))
        seq += 1

        base_tool_schemas = [*self.tools.schemas(read_only=False), _DELEGATE_SCHEMA, _LOAD_SKILL_SCHEMA]
        all_injected_ids: list[int] = []
        touched_paths: list[str] = []
        active_tool = ""
        last_error = ""
        first_error = ""
        last_winning_action = ""
        steps = 0
        final_text = ""
        step_limit = max(1, max_steps) if max_steps is not None else None
        nudge_messages: list[dict[str, str]] = []
        nudges_used = 0
        asset_nudges_used = 0
        verify_nudges_used = 0
        placeholder_nudges_used = 0
        review_nudges_used = 0
        edited_files: list[str] = []
        created_files: list[str] = []
        verified_since_last_edit = False
        last_failed_call_sig = ""
        consecutive_same_fail = 0

        try:
            with self._hold_gpu("wake"):
                self._ensure_backend_running(domain)
                while step_limit is None or steps < step_limit:
                    if cancel_event is not None and cancel_event.is_set():
                        final_text = f"Stopped by user after {steps} step(s)."
                        self.db.add_turn(episode_id, seq, "assistant", final_text, token_est=estimate_tokens(final_text))
                        seq += 1
                        break

                    if steps == 0:
                        history_turns = prior_turns
                        current_input: str | None = prompt
                    else:
                        history_turns = self.db.get_session_turns(session_id, include_btw=False, limit=200)
                        current_input = None

                    active_memories = (
                        self.memory.retrieve(
                            domain,
                            query_text=f"{prompt}\n{last_error}".strip(),
                            active_tool=active_tool,
                            touched_paths=touched_paths,
                            last_error=last_error,
                        )
                        if use_memory
                        else []
                    )

                    mcp_schemas = self.mcp.tool_schemas()
                    tool_schemas = [*base_tool_schemas, *mcp_schemas]
                    skill_catalog = self.skills.catalog_prompt()

                    assembled = self.context.assemble(
                        domain=domain,
                        goal=prompt,
                        tool_schemas=tool_schemas,
                        history_turns=history_turns,
                        prior_folded_state=folded_state,
                        active_memories=active_memories,
                        current_user_input=current_input,
                        read_only=False,
                        extra_messages=nudge_messages,
                        auto_window=True,
                        compacted_before_id=compacted_before_id,
                        skill_catalog=skill_catalog,
                    )

                    if assembled.needs_compaction:
                        uncompacted = (
                            [t for t in history_turns if int(t.get("id") or 0) > compacted_before_id]
                            if compacted_before_id is not None
                            else list(history_turns)
                        )
                        if len(uncompacted) >= 2:
                            before_pct = int(round(assembled.saturation * 100))
                            folded_state, compacted_before_id = self._compact_turns(
                                session_id=session_id,
                                domain=domain,
                                goal=prompt,
                                prior_state=folded_state,
                                uncompacted_turns=uncompacted,
                                emit=emit,
                            )
                            assembled = self.context.assemble(
                                domain=domain,
                                goal=prompt,
                                tool_schemas=tool_schemas,
                                history_turns=history_turns,
                                prior_folded_state=folded_state,
                                active_memories=active_memories,
                                current_user_input=current_input,
                                read_only=False,
                                extra_messages=nudge_messages,
                                auto_window=True,
                                compacted_before_id=compacted_before_id,
                                skill_catalog=skill_catalog,
                            )
                            after_pct = int(round(assembled.saturation * 100))
                            self._emit(
                                emit,
                                "status",
                                f"Auto-compacted context ({before_pct}% → {after_pct}%)",
                                {
                                    "compacted": True,
                                    "before_pct": before_pct,
                                    "after_pct": after_pct,
                                    "total_tokens": assembled.total_tokens,
                                },
                            )

                    for mid in assembled.injected_memory_ids:
                        if mid not in all_injected_ids:
                            all_injected_ids.append(mid)
                    if assembled.injected_memory_ids:
                        self._emit(
                            emit,
                            "memory",
                            f"Injected {len(assembled.injected_memory_ids)} memory hint(s)",
                            {"memory_ids": assembled.injected_memory_ids},
                        )

                    max_tok, temp, eff = self._effort_params()
                    step_lbl = f"step {steps + 1}/{step_limit}" if step_limit is not None else f"step {steps + 1}"
                    self._emit(
                        emit,
                        "metric",
                        f"Thinking ({step_lbl}, {eff})...",
                        {"total_tokens": assembled.total_tokens, "step": steps + 1, "effort": eff},
                    )
                    resp = self.backend.complete(
                        assembled.messages,
                        json_schema=TURN_RESPONSE_SCHEMA,
                        max_tokens=max_tok,
                        temperature=temp,
                        reasoning_effort=eff,
                    )
                    steps += 1
                    if resp.reasoning:
                        self._emit(emit, "thought", resp.reasoning, {"step": steps, "effort": eff})

                    if resp.tool_calls:
                        nudge_messages = []
                        nudges_used = 0
                        abort_loop = False
                        for tc in resp.tool_calls:
                            self.db.add_turn(
                                episode_id,
                                seq,
                                "assistant",
                                resp.content,
                                tool_name=tc.name,
                                tool_args=tc.arguments,
                                injected_memory_ids=assembled.injected_memory_ids,
                                token_est=resp.completion_tokens or estimate_tokens(resp.content),
                            )
                            seq += 1
                            self._emit(emit, "tool", _format_tool_call(tc.name, tc.arguments), {"tool": tc.name, "args": tc.arguments})

                            if tc.name == "delegate":
                                result = self._run_delegate_tool(session_id, tc.arguments, emit=emit)
                            elif tc.name == "load_skill":
                                result = self._run_load_skill_tool(tc.arguments)
                            elif tc.name.startswith("mcp__") or self.mcp.has_tool(tc.name):
                                result = self.mcp.execute_tool(tc.name, tc.arguments)
                            else:
                                result = self.tools.execute(tc.name, tc.arguments, read_only=False)

                            call_sig = f"{tc.name}:{json.dumps(tc.arguments, sort_keys=True, ensure_ascii=False)}"
                            shown_out = result.shown_output
                            if not result.ok:
                                if call_sig == last_failed_call_sig:
                                    consecutive_same_fail += 1
                                    extra_tip = (
                                        " Use write_file to replace the full file cleanly instead of retrying patch_file."
                                        if tc.name == "patch_file"
                                        else " Inspect the file or try a different approach."
                                    )
                                    shown_out = f"{shown_out}\nNotice: you repeated the exact same failing call.{extra_tip}"
                                else:
                                    last_failed_call_sig = call_sig
                                    consecutive_same_fail = 1
                            else:
                                last_failed_call_sig = ""
                                consecutive_same_fail = 0

                            self.db.add_turn(
                                episode_id,
                                seq,
                                "tool",
                                shown_out,
                                tool_name=tc.name,
                                tool_args=tc.arguments,
                                tool_output_raw=result.raw_output,
                                tool_output_shown=shown_out,
                                token_est=estimate_tokens(shown_out),
                            )
                            seq += 1

                            active_tool = tc.name
                            path_arg = tc.arguments.get("path")
                            if isinstance(path_arg, str) and path_arg and path_arg not in touched_paths:
                                touched_paths.append(path_arg)

                            if not result.ok:
                                err_text = result.raw_output or result.error or f"{tc.name} failed"
                                last_error = err_text
                                if not first_error:
                                    first_error = err_text
                                self._emit(
                                    emit,
                                    "error",
                                    f"{tc.name} failed: {result.error or result.shown_output.splitlines()[0][:90]}",
                                    {"tool": tc.name, "error": result.error or ""},
                                )
                                if consecutive_same_fail >= 4:
                                    abort_loop = True
                                    break
                            else:
                                last_winning_action = _summarize_action(tc.name, tc.arguments, result)
                                self._emit(
                                    emit,
                                    "tool_result",
                                    _summarize_action(tc.name, tc.arguments, result),
                                    {"tool": tc.name, "ok": True},
                                )
                                if tc.name in ("write_file", "patch_file"):
                                    verified_since_last_edit = False
                                    if isinstance(path_arg, str) and path_arg:
                                        if path_arg not in edited_files:
                                            edited_files.append(path_arg)
                                        if result.shown_output.startswith("Created ") and path_arg not in created_files:
                                            created_files.append(path_arg)
                                elif tc.name == "run_cmd":
                                    last_error = ""
                                    verified_since_last_edit = True
                        if abort_loop:
                            err_line = last_error.splitlines()[0][:140] if last_error else "repeated tool failure"
                            final_text = f"Stopped after repeating the same failing tool call 4 times: {err_line}"
                            self.db.add_turn(episode_id, seq, "assistant", final_text, token_est=estimate_tokens(final_text))
                            seq += 1
                            break
                    else:
                        is_truncated = bool(resp.raw.get("_truncated_json")) or resp.raw.get("_finish_reason") == "length"
                        incomplete_thought = (
                            (bool(resp.raw.get("_structured_json")) and not bool(resp.raw.get("_has_final")))
                            or is_truncated
                        )
                        can_continue = step_limit is None or steps < step_limit
                        if incomplete_thought and nudges_used < 3 and can_continue:
                            nudges_used += 1
                            self._emit(emit, "status", "Continuing from reasoning...", {"step": steps})
                            if resp.reasoning:
                                nudge_messages.append({"role": "assistant", "content": resp.reasoning})
                            nudge_text = (
                                "Your previous JSON tool call was cut off (too long for one response). "
                                "Split the code into a smaller modular file and emit a shorter, complete write_file or patch_file call."
                                if is_truncated
                                else "Continue now: set a non-null tool_call to act, or set a non-null final answer to conclude."
                            )
                            nudge_messages.append({"role": "user", "content": nudge_text})
                            continue

                        # V2 quality & verification gates (when no external verifier_cmd will run):
                        # 1) Reject obvious placeholders left inside edited files.
                        if not verifier_cmd.strip() and edited_files and can_continue:
                            placeholder_hit = _find_placeholder_hit(self.tools.workspace, edited_files)
                            if placeholder_hit and placeholder_nudges_used < 1:
                                placeholder_nudges_used += 1
                                self._emit(emit, "status", f"Placeholder found in {placeholder_hit.split(':')[0]}; finishing implementation...", {"step": steps})
                                nudge_messages.append(
                                    {
                                        "role": "user",
                                        "content": (
                                            f"Incomplete placeholder detected at {placeholder_hit}. "
                                            "Replace all placeholders/stubs with complete working implementations, "
                                            "then verify with run_cmd before setting final."
                                        ),
                                    }
                                )
                                continue
                            missing_assets = _check_web_references(self.tools.workspace, edited_files)
                            if missing_assets and asset_nudges_used < 3:
                                asset_nudges_used += 1
                                self._emit(emit, "status", "Broken asset or DOM wiring detected; fixing...", {"step": steps})
                                nudge_messages.append(
                                    {
                                        "role": "user",
                                        "content": (
                                            "Static check found broken references or mismatched DOM IDs:\n- "
                                            + "\n- ".join(missing_assets)
                                            + f"\nExisting files: {', '.join(edited_files)}. "
                                            "Fix ALL of these now (do not reference missing image/audio files — draw procedural Canvas/SVG graphics in code; match exact HTML element IDs), "
                                            "then verify with run_cmd."
                                        ),
                                    }
                                )
                                continue
                            if not verified_since_last_edit and verify_nudges_used < 4:
                                verify_nudges_used += 1
                                file_list = ", ".join(edited_files[-6:])
                                js_files = [f for f in edited_files if f.lower().endswith(".js")]
                                py_files = [f for f in edited_files if f.lower().endswith(".py")]
                                check_examples: list[str] = []
                                if js_files:
                                    check_examples.append("node --check " + js_files[0])
                                if py_files:
                                    check_examples.append("python -m py_compile " + " ".join(py_files[:3]))
                                if not check_examples:
                                    check_examples.append("verify files and script syntax via node or python")
                                self._emit(emit, "status", f"Verifying {file_list} before completing...", {"step": steps})
                                nudge_messages.append(
                                    {
                                        "role": "user",
                                        "content": (
                                            f"Before finishing, verify your edited files ({file_list}) using run_cmd "
                                            f"(e.g. {'; '.join(check_examples)}). "
                                            "Fix any syntax, wiring, or dependency errors, then continue."
                                        ),
                                    }
                                )
                                continue
                            if created_files and review_nudges_used < 2 and any(f.lower().endswith(_CODE_EXTS) for f in created_files):
                                review_nudges_used += 1
                                self._emit(emit, "status", "Running file-grounded QA review...", {"step": steps})
                                critique = self._review_created_files(domain, prompt, [f for f in created_files if f.lower().endswith(_CODE_EXTS)])
                                if critique:
                                    self._emit(emit, "status", "QA review found defects; upgrading files...", {"step": steps})
                                    nudge_messages.append(
                                        {
                                            "role": "user",
                                            "content": (
                                                "Strict QA review of your actual files on disk found blocking defects:\n"
                                                f"{critique}\n\n"
                                                "Fix ALL of these defects cleanly (use read_lines first if you need exact element IDs/symbols, "
                                                "and use write_file for full file upgrades; never reference missing external image/audio files), "
                                                "then re-verify with run_cmd before setting final."
                                            ),
                                        }
                                    )
                                    continue

                        final_text = resp.content.strip() or resp.reasoning.strip()
                        self.db.add_turn(
                            episode_id,
                            seq,
                            "assistant",
                            final_text,
                            injected_memory_ids=assembled.injected_memory_ids,
                            token_est=resp.completion_tokens or estimate_tokens(final_text),
                        )
                        seq += 1
                        break

                if not final_text:
                    hint_tail = f" Last error: {last_error.splitlines()[0][:120]}" if last_error else ""
                    limit_txt = f" ({step_limit} steps)" if step_limit is not None else ""
                    final_text = f"Reached step limit{limit_txt} without a final response.{hint_tail} Send 'continue' to keep working."
                    self.db.add_turn(
                        episode_id,
                        seq,
                        "assistant",
                        final_text,
                        token_est=estimate_tokens(final_text),
                    )
                    seq += 1

                verifier_passed: bool | None = None
                if verifier_cmd.strip():
                    ver_res = self.tools.execute("run_cmd", {"command": verifier_cmd}, read_only=False)
                    verifier_passed = ver_res.ok
                    self._emit(
                        emit,
                        "metric",
                        f"Verifier {'passed' if verifier_passed else 'failed'}",
                        {"verifier_passed": verifier_passed, "exit_code": ver_res.exit_code},
                    )
        except Exception as exc:
            self.db.finish_episode(episode_id, status="failed")
            self._emit(emit, "error", f"Episode #{episode_id} failed: {exc}", {"episode_id": episode_id})
            raise

        if verifier_passed is False:
            ep_status = "failed"
        elif verifier_passed is True or final_text:
            ep_status = "completed"
        else:
            ep_status = "failed" if last_error else "completed"

        self.db.finish_episode(episode_id, status=ep_status, verifier_passed=verifier_passed)

        all_session_turns = self.db.get_session_turns(session_id, include_btw=False, limit=200)
        tail_for_fold = (
            [t for t in all_session_turns if int(t.get("id") or 0) > compacted_before_id]
            if compacted_before_id is not None
            else all_session_turns
        )
        updated_folded = fold_turns_to_state(prompt, tail_for_fold, folded_state) if tail_for_fold else folded_state
        self.db.update_session(session_id, folded_state=updated_folded)

        captured_memory_id: int | None = None
        recovered = bool(first_error) and (
            verifier_passed is True
            or (verifier_passed is None and ep_status == "completed" and not last_error and bool(last_winning_action))
        )
        if use_memory and recovered:
            captured_memory_id = self.memory.capture_from_recovery(
                domain=domain,
                episode_id=episode_id,
                failed_error=first_error,
                winning_action=last_winning_action or final_text,
            )
            if captured_memory_id is not None:
                self._emit(
                    emit,
                    "memory",
                    f"Captured recovery memory #{captured_memory_id}",
                    {"memory_id": captured_memory_id},
                )

        self._emit(
            emit,
            "done",
            f"Completed episode #{episode_id} in {steps} step(s)",
            {"episode_id": episode_id, "steps": steps, "verifier_passed": verifier_passed},
        )
        return TurnOutcome(
            episode_id=episode_id,
            session_id=session_id,
            final_text=final_text,
            verifier_passed=verifier_passed,
            steps=steps,
            injected_memory_ids=all_injected_ids,
            captured_memory_id=captured_memory_id,
        )

    def run_btw(
        self,
        session_id: int,
        question: str,
        *,
        btw_history: list[dict[str, str]] | None = None,
        emit: EventSink | None = None,
    ) -> str:
        """Ephemeral side-chat using folded state + recent main turns + side-chat thread; never alters main state."""
        session = self.db.get_session(session_id)
        if session is None:
            raise KeyError(f"Session {session_id} not found")

        recent_turns = self.db.get_session_turns(
            session_id,
            include_btw=False,
            limit=max(6, self.config.context.raw_turns_kept * 2),
        )
        prior_state = str(session["folded_state"] or "")
        recent_eps = self.db.list_episodes(session_id=session_id, kind="task")
        if recent_eps:
            last_ep = recent_eps[-1]
            ver = last_ep.get("verifier_passed")
            ver_txt = ", verifier=PASSED" if ver == 1 else (", verifier=FAILED" if ver == 0 else "")
            status_note = f"Last task episode #{last_ep['id']} (status={last_ep['status']}{ver_txt}): {str(last_ep['task_prompt'])[:100]}"
            prior_state = f"{prior_state}\n{status_note}".strip() if prior_state else status_note

        assembled = self.context.assemble(
            domain=session["domain"],
            goal=question,
            tool_schemas=[],
            history_turns=recent_turns,
            prior_folded_state=prior_state,
            active_memories=[],
            current_user_input=question,
            read_only=False,
            side_chat=True,
            extra_messages=btw_history,
        )

        episode_id = self.db.create_episode(
            session_id,
            session["domain"],
            question,
            adapter_id=session["adapter_id"],
            kind="btw",
        )
        self.db.add_turn(episode_id, 1, "user", question, token_est=estimate_tokens(question))
        self._emit(emit, "status", "Answering in side chat...", {"episode_id": episode_id, "side_chat": True})

        try:
            with self._hold_gpu("wake"):
                self._ensure_backend_running(str(session["domain"]))
                max_tok, temp, eff = self._effort_params()
                resp = self.backend.complete(
                    assembled.messages,
                    json_schema=None,
                    max_tokens=max_tok,
                    temperature=temp,
                    reasoning_effort=eff,
                )
        except Exception as exc:
            self.db.finish_episode(episode_id, status="failed")
            self._emit(emit, "error", f"/btw failed: {exc}", {"episode_id": episode_id, "side_chat": True})
            raise

        answer = resp.content.strip() or resp.reasoning.strip()
        self.db.add_turn(
            episode_id,
            2,
            "assistant",
            answer,
            token_est=resp.completion_tokens or estimate_tokens(answer),
        )
        self.db.finish_episode(episode_id, status="completed")
        self._emit(emit, "done", "Completed /btw side-chat", {"episode_id": episode_id, "side_chat": True})
        return answer

    def _review_created_files(self, domain: str, prompt: str, created_files: list[str]) -> str:
        """Fresh-context QA review reading actual created files from disk; returns defect list or '' on PASS."""
        issues = _check_web_references(self.tools.workspace, created_files)
        blocks: list[str] = []
        used = 0
        max_file_tokens = 2600
        for rel in created_files[:6]:
            p = (self.tools.workspace / rel).resolve()
            if not p.is_file():
                issues.append(f"Expected file '{rel}' does not exist on disk.")
                continue
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            chunk = trim_to_tokens(content, max(300, max_file_tokens - used))
            blocks.append(f"=== {rel} ===\n{chunk}")
            used += estimate_tokens(chunk)
            if used >= max_file_tokens:
                break

        if not blocks:
            return "\n".join(f"- {i}" for i in issues)

        review_msgs = [
            {
                "role": "system",
                "content": (
                    f"You are a strict QA code reviewer ({domain}). Audit ONLY the actual code below against EVERY explicit requirement "
                    "in the user task and runtime essentials (startup/initial state, coordinate math & initial placement inside viewport bounds, "
                    "user controls/input, boundaries & restart/reset, dynamic motion/scrolling sign & generation when needed, and real visual detail — "
                    "never accept single plain rectangles/stubs when custom sprites, graphics, or rich UI were requested).\n"
                    "Format your audit strictly as:\n"
                    "- One line per requirement: `[OK] <requirement>` or `[DEFECT] <file>: <exact bug or missing requirement>`\n"
                    "- Final line ONLY: `VERDICT: PASS` if ZERO `[DEFECT]` lines exist, otherwise `VERDICT: FAIL`."
                ),
            },
            {
                "role": "user",
                "content": f"User task: {prompt.strip()}\n\n" + "\n\n".join(blocks),
            },
        ]
        try:
            if self.backend.is_running():
                resp = self.backend.complete(review_msgs, json_schema=None, max_tokens=450, temperature=0.0)
                verdict = resp.content.strip()
                if verdict and not verdict.lstrip().startswith("{"):
                    lines = [ln.strip() for ln in verdict.splitlines() if ln.strip()]
                    defect_lines = [ln for ln in lines if "[DEFECT]" in ln.upper() or ln.upper().startswith("DEFECT")]
                    tail = lines[-1].upper() if lines else ""
                    explicit_pass = verdict.upper().startswith("PASS") or (
                        "VERDICT: PASS" in tail and not defect_lines
                    )
                    if defect_lines:
                        issues.extend(defect_lines[:6])
                    elif not explicit_pass:
                        issues.append(verdict)
        except Exception:  # noqa: BLE001
            pass

        return "\n".join(issues).strip()

    def _compact_turns(
        self,
        *,
        session_id: int,
        domain: str,
        goal: str,
        prior_state: str,
        uncompacted_turns: list[dict[str, Any]],
        emit: EventSink | None = None,
    ) -> tuple[str, int | None]:
        """Summarize older active turns into a compact checkpoint when context hits >=75%."""
        max_keep = max(2, self.config.context.raw_turns_kept * 2)
        tail_budget = max(80, (self.config.context.active_budget_tokens - self.config.context.system_budget_tokens) // 3)
        keep_tail = 0
        tail_tokens = 0
        for turn in reversed(uncompacted_turns[1:]):
            if keep_tail >= max_keep:
                break
            t_tok = int(turn.get("token_est") or 0) or estimate_tokens(
                str(turn.get("tool_output_shown") or turn.get("content") or "")
            )
            if tail_tokens + t_tok > tail_budget:
                break
            tail_tokens += t_tok
            keep_tail += 1
        to_compact = uncompacted_turns[:-keep_tail] if keep_tail > 0 else list(uncompacted_turns)

        self._emit(emit, "status", f"Compacting {len(to_compact)} older turn(s)...", {"compacting": True})
        summary = ""
        try:
            if self.backend.is_running():
                comp_msgs = build_compaction_messages(
                    domain=domain,
                    goal=goal,
                    prior_state=prior_state,
                    turns_to_compact=to_compact,
                )
                resp = self.backend.complete(comp_msgs, json_schema=None, max_tokens=360, temperature=0.0)
                candidate = resp.content.strip()
                if candidate and not candidate.lstrip().startswith("{"):
                    summary = trim_to_tokens(candidate, 340)
        except Exception:  # noqa: BLE001
            summary = ""

        if not summary:
            summary = fold_turns_to_state(goal, to_compact, prior_state)

        watermark = int(to_compact[-1].get("id") or 0) or None
        self.db.update_session(session_id, folded_state=summary)
        return summary, watermark

    def compact_session(self, session_id: int, *, emit: EventSink | None = None) -> str:
        """Manually compact a session's turns into its rolling folded_state checkpoint."""
        session = self.db.get_session(session_id)
        if session is None:
            raise KeyError(f"Session {session_id} not found")
        turns = self.db.get_session_turns(session_id, include_btw=False, limit=200)
        if not turns:
            return str(session["folded_state"] or "")
        goal = str(session["title"] or "")
        summary, _ = self._compact_turns(
            session_id=session_id,
            domain=str(session["domain"]),
            goal=goal,
            prior_state=str(session["folded_state"] or ""),
            uncompacted_turns=turns,
            emit=emit,
        )
        return summary

    def fork_session(self, session_id: int, title: str | None = None) -> int:
        return self.db.fork_session(session_id, title=title)

    def run_subagent(
        self,
        parent_session_id: int,
        subtask: str,
        *,
        max_steps: int | None = None,
        emit: EventSink | None = None,
    ) -> str:
        """Run a sequential read-only research subagent in an isolated child session."""
        parent = self.db.get_session(parent_session_id)
        if parent is None:
            raise KeyError(f"Session {parent_session_id} not found")

        child_session_id = self.db.create_session(
            title=f"Subagent: {subtask.strip()[:48]}",
            workspace_path=parent["workspace_path"],
            domain=parent["domain"],
            kind="subagent",
            parent_session_id=parent_session_id,
            adapter_id=parent["adapter_id"],
            folded_state="",
        )
        episode_id = self.db.create_episode(
            child_session_id,
            parent["domain"],
            subtask,
            adapter_id=parent["adapter_id"],
            kind="subagent",
        )
        self._emit(
            emit,
            "status",
            f"Started subagent session #{child_session_id}",
            {"child_session_id": child_session_id, "parent_session_id": parent_session_id},
        )

        seq = 1
        self.db.add_turn(episode_id, seq, "user", subtask, token_est=estimate_tokens(subtask))
        seq += 1

        read_only_schemas = self.tools.schemas(read_only=True)
        step_limit = max(1, max_steps if max_steps is not None else self.config.context.subagent_max_steps)
        steps = 0
        summary = ""
        last_observation = ""
        nudge_messages: list[dict[str, str]] = []
        nudges_used = 0

        try:
            with self._hold_gpu("wake"):
                self._ensure_backend_running(str(parent["domain"]))
                while steps < step_limit:
                    if steps == 0:
                        history_turns: list[dict[str, Any]] = []
                        current_input: str | None = subtask
                    else:
                        history_turns = self.db.get_turns(episode_id)
                        current_input = None

                    assembled = self.context.assemble(
                        domain=parent["domain"],
                        goal=subtask,
                        tool_schemas=read_only_schemas,
                        history_turns=history_turns,
                        prior_folded_state="",
                        active_memories=[],
                        current_user_input=current_input,
                        read_only=True,
                        extra_messages=nudge_messages,
                    )

                    max_tok, temp, eff = self._effort_params()
                    resp = self.backend.complete(
                        assembled.messages,
                        json_schema=TURN_RESPONSE_SCHEMA,
                        max_tokens=max_tok,
                        temperature=temp,
                        reasoning_effort=eff,
                    )
                    steps += 1
                    if resp.reasoning:
                        self._emit(emit, "thought", resp.reasoning, {"step": steps, "effort": eff})

                    if resp.tool_calls:
                        nudge_messages = []
                        nudges_used = 0
                        for tc in resp.tool_calls:
                            self.db.add_turn(
                                episode_id,
                                seq,
                                "assistant",
                                resp.content,
                                tool_name=tc.name,
                                tool_args=tc.arguments,
                                token_est=resp.completion_tokens or estimate_tokens(resp.content),
                            )
                            seq += 1
                            self._emit(
                                emit,
                                "tool",
                                f"subagent {_format_tool_call(tc.name, tc.arguments)}",
                                {"tool": tc.name, "args": tc.arguments, "subagent": True},
                            )

                            # Enforce read-only boundary regardless of model request
                            result = self.tools.execute(tc.name, tc.arguments, read_only=True)
                            last_observation = result.shown_output
                            self.db.add_turn(
                                episode_id,
                                seq,
                                "tool",
                                result.shown_output,
                                tool_name=tc.name,
                                tool_args=tc.arguments,
                                tool_output_raw=result.raw_output,
                                tool_output_shown=result.shown_output,
                                token_est=estimate_tokens(result.shown_output),
                            )
                            seq += 1
                    else:
                        incomplete_thought = (
                            (bool(resp.raw.get("_structured_json")) and not bool(resp.raw.get("_has_final")))
                            or bool(resp.raw.get("_truncated_json"))
                            or resp.raw.get("_finish_reason") == "length"
                        )
                        if incomplete_thought and nudges_used < 2 and steps < step_limit:
                            nudges_used += 1
                            if resp.reasoning:
                                nudge_messages.append({"role": "assistant", "content": resp.reasoning})
                            nudge_messages.append(
                                {
                                    "role": "user",
                                    "content": "Continue now: call a read-only tool or set a non-null final summary.",
                                }
                            )
                            continue

                        summary = resp.content.strip() or resp.reasoning.strip()
                        self.db.add_turn(
                            episode_id,
                            seq,
                            "assistant",
                            summary,
                            token_est=resp.completion_tokens or estimate_tokens(summary),
                        )
                        seq += 1
                        break
        except Exception as exc:
            self.db.finish_episode(episode_id, status="failed")
            self.db.update_session(child_session_id, status="archived")
            self._emit(emit, "error", f"Subagent failed: {exc}", {"child_session_id": child_session_id})
            raise

        raw_summary = summary.strip() or last_observation.strip() or "Subagent completed with no output."
        trimmed = trim_to_tokens(raw_summary, self.config.context.subagent_summary_max_tokens)
        self.db.finish_episode(episode_id, status="completed")
        self.db.update_session(child_session_id, status="archived")
        self._emit(
            emit,
            "status",
            f"Subagent #{child_session_id} finished in {steps} step(s)",
            {"child_session_id": child_session_id, "steps": steps},
        )
        return trimmed

    def set_user_signal(self, episode_id: int, signal: str) -> None:
        if signal not in _VALID_USER_SIGNALS:
            raise ValueError(f"Invalid user_signal '{signal}'; expected one of {sorted(_VALID_USER_SIGNALS)}")
        ep = self.db.get_episode(episode_id)
        if ep is None:
            raise KeyError(f"Episode {episode_id} not found")
        self.db.finish_episode(episode_id, status=ep["status"], user_signal=signal)

    def _run_load_skill_tool(self, args: dict[str, Any]) -> ToolResult:
        raw_name = str(args.get("name") or args.get("skill") or "").strip()
        if not raw_name:
            msg = "load_skill requires a non-empty 'name' argument."
            return ToolResult(tool_name="load_skill", ok=False, raw_output=msg, shown_output=msg, error=msg)
        try:
            body = self.skills.load_skill(raw_name)
            return ToolResult(tool_name="load_skill", ok=True, raw_output=body, shown_output=body)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            return ToolResult(tool_name="load_skill", ok=False, raw_output=msg, shown_output=msg, error=msg)

    def _run_delegate_tool(
        self,
        parent_session_id: int,
        args: dict[str, Any],
        *,
        emit: EventSink | None = None,
    ) -> ToolResult:
        subtask = str(args.get("subtask") or args.get("task") or args.get("prompt") or "").strip()
        if not subtask:
            msg = "delegate requires a non-empty 'subtask' argument."
            return ToolResult(tool_name="delegate", ok=False, raw_output=msg, shown_output=msg, error=msg)
        summary = self.run_subagent(parent_session_id, subtask, emit=emit)
        return ToolResult(tool_name="delegate", ok=True, raw_output=summary, shown_output=summary)


def _format_tool_call(tool_name: str, args: dict[str, Any]) -> str:
    if tool_name == "read_lines":
        path = args.get("path", "")
        s = args.get("start", 1)
        e = args.get("end", 80)
        return f"{path} ({s}-{e})"
    if tool_name == "write_file":
        return str(args.get("path", ""))
    if tool_name == "patch_file":
        return str(args.get("path", ""))
    if tool_name == "run_cmd":
        return str(args.get("command", ""))[:80]
    if tool_name == "search":
        pat = args.get("pattern", "")
        glob = args.get("glob", "*")
        return f"/{pat}/ in {glob}"
    if tool_name == "delegate":
        return str(args.get("subtask", ""))[:80]
    if tool_name == "load_skill":
        return str(args.get("name") or args.get("skill") or "")[:64]
    return json.dumps(args, ensure_ascii=False)[:80]


def _summarize_action(tool_name: str, args: dict[str, Any], result: ToolResult) -> str:
    if tool_name == "read_lines":
        return result.shown_output.splitlines()[0] if result.shown_output else str(args.get("path", ""))
    if tool_name in ("write_file", "patch_file"):
        return f"{result.shown_output}".strip()
    if tool_name == "run_cmd":
        lines = [ln.strip() for ln in result.shown_output.splitlines() if ln.strip()]
        summary = lines[-1][:80] if len(lines) > 1 else (lines[0] if lines else "ok")
        return f"{args.get('command', '')[:50]} -> {summary}".strip()
    if tool_name == "search":
        n = len([ln for ln in result.shown_output.splitlines() if ln.strip()])
        return f"/{args.get('pattern', '')}/ ({n} line{'s' if n != 1 else ''})"
    compact_args = json.dumps(args, ensure_ascii=False)[:100]
    return f"{tool_name}({compact_args})"
