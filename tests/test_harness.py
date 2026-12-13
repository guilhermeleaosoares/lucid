"""Tests for WakeHarness, MockBackend, /btw isolation, /fork branching, and read-only subagents."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from lucid.config import ContextConfig, LucidConfig
from lucid.context import estimate_tokens
from lucid.contracts import Event, InferenceResponse, ToolCall
from lucid.db import LucidDB
from lucid.gpu_lock import GpuLock
from lucid.harness import WakeHarness
from lucid.inference import MockBackend, RuleDomainRouter, parse_structured_response


def _make_env(tmp_path: Path, responses, *, context: ContextConfig | None = None):
    cfg = LucidConfig(workspace=tmp_path, context=context or ContextConfig())
    db = LucidDB(cfg.db_path)
    backend = MockBackend(responses)
    gpu_lock = GpuLock(cfg.lock_path)
    harness = WakeHarness(cfg, db, backend, gpu_lock=gpu_lock)
    sid = db.create_session("Main task", tmp_path, "coding")
    return cfg, db, backend, harness, sid


def test_multi_step_tool_loop_and_recovery_memory(tmp_path: Path) -> None:
    target = tmp_path / "calc.py"
    target.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    verify_cmd = f'"{sys.executable}" -c "import calc; assert calc.add(2, 3) == 5"'
    scripted = [
        json.dumps(
            {
                "thought": "Read calc.py first",
                "tool_call": {"name": "read_lines", "arguments": {"path": "calc.py", "start": 1, "end": 10}},
                "final": None,
            }
        ),
        json.dumps(
            {
                "thought": "Run check to confirm failure",
                "tool_call": {"name": "run_cmd", "arguments": {"command": verify_cmd}},
                "final": None,
            }
        ),
        json.dumps(
            {
                "thought": "Fix subtraction bug",
                "tool_call": {
                    "name": "patch_file",
                    "arguments": {"path": "calc.py", "target": "return a - b", "replacement": "return a + b"},
                },
                "final": None,
            }
        ),
        json.dumps(
            {
                "thought": "Fixed and verified",
                "tool_call": None,
                "final": "Fixed add() in calc.py to sum a + b.",
            }
        ),
    ]

    _, db, backend, harness, sid = _make_env(tmp_path, scripted)
    try:
        events: list[Event] = []
        outcome = harness.run_task(sid, "Fix add() in calc.py", verifier_cmd=verify_cmd, emit=events.append)

        assert outcome.session_id == sid
        assert outcome.steps == 4
        assert outcome.verifier_passed is True
        assert "Fixed add()" in outcome.final_text
        assert outcome.captured_memory_id is not None

        # File patched cleanly
        assert "return a + b" in target.read_text(encoding="utf-8")

        # Turns logged with raw/shown tool output
        turns = db.get_turns(outcome.episode_id)
        tool_turns = [t for t in turns if t["role"] == "tool"]
        assert len(tool_turns) == 3
        assert tool_turns[0]["tool_name"] == "read_lines"
        assert "calc.py" in tool_turns[0]["tool_output_raw"]
        assert tool_turns[1]["tool_name"] == "run_cmd"
        assert "AssertionError" in tool_turns[1]["tool_output_raw"]

        # Folded state updated with touched file
        session = db.get_session(sid)
        assert session is not None
        assert "calc.py" in session["folded_state"]

        # Recovery memory persisted and events emitted on wake stage
        mems = db.list_memories(domain="coding", status="active")
        assert len(mems) == 1
        assert mems[0]["id"] == outcome.captured_memory_id
        assert mems[0]["trigger_type"] == "error"
        assert "AssertionError" in mems[0]["trigger_value"]
        assert any(e.stage == "wake" and e.kind == "done" for e in events)

        # User signal updates cleanly and rejects invalid values
        harness.set_user_signal(outcome.episode_id, "accepted")
        ep = db.get_episode(outcome.episode_id)
        assert ep is not None and ep["user_signal"] == "accepted"
        with pytest.raises(ValueError):
            harness.set_user_signal(outcome.episode_id, "bogus")

        # GPU lock released cleanly after run
        assert harness.gpu_lock is not None and harness.gpu_lock.owner is None
        assert len(backend.calls) == 4
    finally:
        db.close()


def test_memory_injection_and_disable_flag(tmp_path: Path) -> None:
    scripted = [
        json.dumps({"thought": "done", "tool_call": None, "final": "Used hint."}),
        json.dumps({"thought": "done", "tool_call": None, "final": "No hints."}),
    ]
    _, db, backend, harness, sid = _make_env(tmp_path, scripted)
    try:
        mid = db.add_memory("coding", "Always run pytest with -q for fast feedback", trigger_type="fts", trigger_value="pytest")

        out_with = harness.run_task(sid, "How should I run pytest here?", use_memory=True)
        assert mid in out_with.injected_memory_ids
        assert "<hints>" in backend.calls[0]["messages"][-1]["content"]

        out_without = harness.run_task(sid, "How should I run pytest here?", use_memory=False)
        assert out_without.injected_memory_ids == []
        assert "<hints>" not in backend.calls[1]["messages"][-1]["content"]
    finally:
        db.close()


def test_btw_isolation_from_main_context(tmp_path: Path) -> None:
    scripted = [
        json.dumps({"thought": "ok", "tool_call": None, "final": "Main task done."}),
        InferenceResponse(content="Side answer about architecture."),
    ]
    _, db, backend, harness, sid = _make_env(tmp_path, scripted)
    try:
        harness.run_task(sid, "Implement feature A")
        before_session = db.get_session(sid)
        assert before_session is not None
        folded_before = before_session["folded_state"]
        main_turns_before = db.get_session_turns(sid, include_btw=False)

        answer = harness.run_btw(sid, "Quick question: why SQLite WAL?")
        assert answer == "Side answer about architecture."

        # Tools disabled in /btw call
        btw_call = backend.calls[1]
        assert btw_call["json_schema"] is None
        assert "No tools available" in btw_call["messages"][0]["content"]
        # Folded state included in /btw prompt
        assert any("Session state:" in m["content"] for m in btw_call["messages"] if m["role"] == "system")

        # Main session folded_state and main task turns untouched
        after_session = db.get_session(sid)
        assert after_session is not None
        assert after_session["folded_state"] == folded_before
        assert db.get_session_turns(sid, include_btw=False) == main_turns_before

        # Logged under kind="btw"
        btw_episodes = db.list_episodes(session_id=sid, kind="btw")
        assert len(btw_episodes) == 1
        assert btw_episodes[0]["status"] == "completed"
    finally:
        db.close()


def test_fork_session_branching(tmp_path: Path) -> None:
    scripted = [
        json.dumps({"thought": "step1", "tool_call": None, "final": "Shared baseline."}),
        json.dumps({"thought": "fork", "tool_call": None, "final": "Fork branch result."}),
        json.dumps({"thought": "parent", "tool_call": None, "final": "Parent branch result."}),
    ]
    _, db, backend, harness, sid = _make_env(tmp_path, scripted)
    try:
        harness.run_task(sid, "Build baseline")
        fork_sid = harness.fork_session(sid, title="Experiment B")

        fork_session = db.get_session(fork_sid)
        parent_session = db.get_session(sid)
        assert fork_session is not None and parent_session is not None
        assert fork_session["kind"] == "fork"
        assert fork_session["parent_session_id"] == sid
        assert fork_session["folded_state"] == parent_session["folded_state"]

        harness.run_task(fork_sid, "Try option B")
        harness.run_task(sid, "Continue main option A")

        parent_contents = [t["content"] for t in db.get_session_turns(sid, include_btw=False)]
        fork_contents = [t["content"] for t in db.get_session_turns(fork_sid, include_btw=False)]

        assert "Shared baseline." in parent_contents
        assert "Parent branch result." in parent_contents
        assert "Fork branch result." not in parent_contents

        assert "Shared baseline." in fork_contents
        assert "Fork branch result." in fork_contents
        assert "Parent branch result." not in fork_contents

        # Ensure fork call actually received shared baseline history
        fork_prompt_text = "\n".join(m["content"] for m in backend.calls[1]["messages"])
        assert "Shared baseline." in fork_prompt_text
    finally:
        db.close()


def test_delegate_subagent_is_isolated_readonly_and_trimmed(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("SECRET_TOKEN_NAME = 'lucid_cfg'\n", encoding="utf-8")
    long_summary = " ".join(f"finding{i}" for i in range(400))

    scripted = [
        # Parent delegates research
        json.dumps(
            {
                "thought": "Delegate codebase lookup",
                "tool_call": {"name": "delegate", "arguments": {"subtask": "Find token constant in app.py"}},
                "final": None,
            }
        ),
        # Subagent step 1: tries a forbidden write tool (must be blocked!)
        json.dumps(
            {
                "thought": "Try writing a file",
                "tool_call": {
                    "name": "patch_file",
                    "arguments": {"path": "hacked.py", "target": "", "replacement": "bad"},
                },
                "final": None,
            }
        ),
        # Subagent step 2: uses allowed read-only search
        json.dumps(
            {
                "thought": "Search read-only instead",
                "tool_call": {"name": "search", "arguments": {"pattern": "SECRET_TOKEN_NAME"}},
                "final": None,
            }
        ),
        # Subagent step 3: returns overly long summary (must be trimmed)
        json.dumps({"thought": "summarize", "tool_call": None, "final": long_summary}),
        # Parent finishes using trimmed summary
        json.dumps({"thought": "done", "tool_call": None, "final": "Parent received subagent findings."}),
    ]

    ctx = ContextConfig(subagent_max_steps=4, subagent_summary_max_tokens=40)
    _, db, backend, harness, sid = _make_env(tmp_path, scripted, context=ctx)
    try:
        outcome = harness.run_task(sid, "Investigate token constant")
        assert outcome.final_text == "Parent received subagent findings."
        assert outcome.steps == 2

        # Write attempt inside subagent was blocked
        assert not (tmp_path / "hacked.py").exists()

        # Subagent child session recorded with kind='subagent' and archived
        sub_sessions = [
            s for s in db.list_sessions(include_subagents=True) if s["kind"] == "subagent"
        ]
        assert len(sub_sessions) == 1
        assert sub_sessions[0]["parent_session_id"] == sid
        assert sub_sessions[0]["status"] == "archived"

        # Subagent prompt had only read-only tools (no patch_file/run_cmd/delegate)
        sub_sys_prompt = backend.calls[1]["messages"][0]["content"]
        assert "read_lines" in sub_sys_prompt
        assert "search" in sub_sys_prompt
        assert "patch_file" not in sub_sys_prompt
        assert "run_cmd" not in sub_sys_prompt

        # Parent received trimmed summary within subagent_summary_max_tokens
        parent_tool_turns = [t for t in db.get_turns(outcome.episode_id) if t["role"] == "tool"]
        assert len(parent_tool_turns) == 1
        assert parent_tool_turns[0]["tool_name"] == "delegate"
        assert estimate_tokens(parent_tool_turns[0]["tool_output_shown"]) <= ctx.subagent_summary_max_tokens + 4
        assert "[... trimmed]" in parent_tool_turns[0]["tool_output_shown"]
    finally:
        db.close()


def test_router_and_structured_parser(tmp_path: Path) -> None:
    router = RuleDomainRouter(default_domain="coding")
    assert router.route("Fix pytest failure", tmp_path) == "coding"
    assert router.route("Update Dockerfile for multi-stage build", tmp_path) == "devops"
    assert router.route("Any prompt", tmp_path, explicit_domain="Custom") == "custom"

    fenced = '```json\n{"thought": "checking", "tool_call": {"name": "search", "arguments": {"pattern": "foo"}}, "final": null}\n```'
    parsed = parse_structured_response(fenced)
    assert parsed.tool_calls == (ToolCall(name="search", arguments={"pattern": "foo"}),)
    assert parsed.content == "checking"

    plain = parse_structured_response("Just a direct answer.")
    assert plain.tool_calls == ()
    assert plain.content == "Just a direct answer."

    think_resp = parse_structured_response(
        '<think>Check edge case first.</think>\n{"thought": "Apply fix", "tool_call": null, "final": "Done."}'
    )
    assert think_resp.content == "Done."
    assert "Check edge case first." in think_resp.reasoning
    assert "Apply fix" in think_resp.reasoning

    inline_cmd = parse_structured_response(
        '{"thought": "Run tests now", "tool_call": null, "final": "run_cmd(\\"pytest -q\\")"}'
    )
    assert inline_cmd.tool_calls == (ToolCall(name="run_cmd", arguments={"command": "pytest -q"}),)


def test_reasoning_trace_emission_and_effort_presets(tmp_path: Path) -> None:
    scripted = [
        json.dumps({"thought": "Inspecting scope carefully", "tool_call": None, "final": "Completed."}),
    ]
    _, db, backend, harness, sid = _make_env(tmp_path, scripted)
    try:
        harness.set_effort("high")
        events: list[Event] = []
        harness.run_task(sid, "Analyze algorithm", emit=events.append)

        thought_events = [e for e in events if e.kind == "thought"]
        assert len(thought_events) == 1
        assert "Inspecting scope carefully" in thought_events[0].message
        assert backend.calls[0]["reasoning_effort"] == "high"
        assert backend.calls[0]["max_tokens"] == 6144

        with pytest.raises(ValueError):
            harness.set_effort("extreme")
    finally:
        db.close()


def test_reasoning_stall_auto_continues_and_btw_multi_turn(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("hello world\n", encoding="utf-8")
    scripted = [
        # Step 1: incomplete thought (both tool_call and final null) — must NOT stop!
        json.dumps({"thought": "Let me inspect note.txt first.", "tool_call": None, "final": None}),
        # Step 2: truncated JSON mid-thought — must NOT stop!
        '{"thought": "Still thinking about reading note',
        # Step 3: actually invokes tool after continuation nudge
        json.dumps(
            {
                "thought": "Reading note.txt now.",
                "tool_call": {"name": "read_lines", "arguments": {"path": "note.txt", "start": 1, "end": 5}},
                "final": None,
            }
        ),
        # Step 4: clean final answer
        json.dumps({"thought": "Done.", "tool_call": None, "final": "note.txt says hello world."}),
        # Side chat turn 1 & follow-up turn 2
        InferenceResponse(content="It read note.txt."),
        InferenceResponse(content="Because you asked earlier about note.txt."),
    ]
    _, db, backend, harness, sid = _make_env(tmp_path, scripted)
    try:
        outcome = harness.run_task(sid, "Read note.txt")
        assert outcome.steps == 4
        assert "hello world" in outcome.final_text

        # Multi-turn /btw gets plain-text system prompt (no JSON mandate) and carries history
        a1 = harness.run_btw(sid, "What did you read?")
        assert a1 == "It read note.txt."
        sys_msg = backend.calls[4]["messages"][0]["content"]
        assert "do not output JSON" in sys_msg

        a2 = harness.run_btw(
            sid,
            "Why?",
            btw_history=[{"role": "user", "content": "What did you read?"}, {"role": "assistant", "content": a1}],
        )
        assert "earlier" in a2
        joined_t2 = "\n".join(m["content"] for m in backend.calls[5]["messages"])
        assert "It read note.txt." in joined_t2
    finally:
        db.close()


def test_unlimited_steps_and_auto_compaction_at_75_percent(tmp_path: Path) -> None:
    import threading

    # Create a verbose file so repeated reads push context past 75% of a 1200-token budget
    big_text = "\n".join(f"line_{i} = '{'x' * 50}'" for i in range(1, 35))
    (tmp_path / "big.py").write_text(big_text + "\n", encoding="utf-8")

    # 18 tool calls (> old 16-step cap!) plus final answer, with a dynamic handler that also handles compaction calls
    tool_step = [0]

    def handler(messages, json_schema=None):
        if json_schema is None:
            if "QA code reviewer" in messages[0]["content"]:
                return InferenceResponse(content="PASS")
            return InferenceResponse(
                content=(
                    "Goal: Build multi-file project\n"
                    "Files touched: big.py, out.py\n"
                    "Implemented details: Inspected big.py\n"
                    "Verified checks: none\n"
                    "Open issues: none\n"
                    "Next steps: finish writing out.py"
                )
            )
        tool_step[0] += 1
        if tool_step[0] <= 19:
            if tool_step[0] == 18:
                return json.dumps(
                    {
                        "thought": "Write final file.",
                        "tool_call": {"name": "write_file", "arguments": {"path": "out.py", "content": "OK = True\n"}},
                        "final": None,
                    }
                )
            if tool_step[0] == 19:
                return json.dumps(
                    {
                        "thought": "Verify out.py syntax.",
                        "tool_call": {"name": "run_cmd", "arguments": {"command": f'"{sys.executable}" -m py_compile out.py'}},
                        "final": None,
                    }
                )
            return json.dumps(
                {
                    "thought": f"Inspect chunk {tool_step[0]}",
                    "tool_call": {"name": "read_lines", "arguments": {"path": "big.py", "start": 1, "end": 30}},
                    "final": None,
                }
            )
        return json.dumps({"thought": "All done.", "tool_call": None, "final": "Completed 20 steps cleanly."})

    ctx = ContextConfig(active_budget_tokens=1200, system_budget_tokens=450, compact_threshold=0.75, raw_turns_kept=1)
    _, db, backend, harness, sid = _make_env(tmp_path, handler, context=ctx)
    try:
        events: list[Event] = []
        outcome = harness.run_task(sid, "Build multi-file project", emit=events.append)
        assert outcome.steps == 20  # 19 tool steps + final (QA critic returned PASS; exceeds old 16-step cap!)
        assert (tmp_path / "out.py").is_file()
        compact_events = [e for e in events if e.data.get("compacted")]
        assert len(compact_events) >= 1
        assert compact_events[0].data["before_pct"] >= 75
        assert compact_events[0].data["after_pct"] < compact_events[0].data["before_pct"]
        assert "Files touched:" in str(db.get_session(sid)["folded_state"])

        # Cancel event stops cleanly on step 0
        cancel = threading.Event()
        cancel.set()
        stopped = harness.run_task(sid, "Should cancel immediately", cancel_event=cancel)
        assert stopped.steps == 0
        assert "Stopped by user" in stopped.final_text
    finally:
        db.close()


def test_v2_placeholder_and_verification_gates(tmp_path: Path) -> None:
    scripted = [
        # Step 1: writes file with a placeholder comment
        json.dumps(
            {
                "thought": "Create starter game",
                "tool_call": {
                    "name": "write_file",
                    "arguments": {"path": "app.py", "content": "# simple stub for now\nX = 1\n"},
                },
                "final": None,
            }
        ),
        # Step 2: tries to finish immediately -> blocked by placeholder gate!
        json.dumps({"thought": "Done", "tool_call": None, "final": "Created app.py."}),
        # Step 3: replaces placeholder with complete code
        json.dumps(
            {
                "thought": "Remove placeholder",
                "tool_call": {
                    "name": "write_file",
                    "arguments": {"path": "app.py", "content": "def score():\n    return 100\n"},
                },
                "final": None,
            }
        ),
        # Step 4: tries to finish without running run_cmd -> blocked by verification gate!
        json.dumps({"thought": "Done now", "tool_call": None, "final": "Finished."}),
        # Step 5: verifies with run_cmd
        json.dumps(
            {
                "thought": "Verify app.py",
                "tool_call": {"name": "run_cmd", "arguments": {"command": f'"{sys.executable}" -c "import app; assert app.score() == 100"'}},
                "final": None,
            }
        ),
        # Step 6: tries to complete -> file-grounded QA Critic inspects app.py on disk!
        json.dumps({"thought": "Verified", "tool_call": None, "final": "app.py implemented and verified."}),
        # Plain-text QA Critic call returns a defect bullet
        InferenceResponse(content="- app.py: score() returns hardcoded 100 instead of accepting points argument."),
        # Step 7: fixes defect from QA Critic
        json.dumps(
            {
                "thought": "Fix score() per QA review",
                "tool_call": {
                    "name": "write_file",
                    "arguments": {"path": "app.py", "content": "def score(points=100):\n    return points\n"},
                },
                "final": None,
            }
        ),
        # Step 8: re-verifies with run_cmd
        json.dumps(
            {
                "thought": "Re-verify app.py",
                "tool_call": {"name": "run_cmd", "arguments": {"command": f'"{sys.executable}" -c "import app; assert app.score(50) == 50"'}},
                "final": None,
            }
        ),
        # Step 9: triggers QA Critic re-check (returns PASS!) and completes cleanly
        json.dumps({"thought": "Fixed and re-verified.", "tool_call": None, "final": "app.py fixed after QA review and verified."}),
        InferenceResponse(content="PASS"),
    ]
    _, db, _, harness, sid = _make_env(tmp_path, scripted)
    try:
        outcome = harness.run_task(sid, "Create app.py with score(points)")
        assert outcome.steps == 9
        assert "QA review" in outcome.final_text
        assert "def score(points=100)" in (tmp_path / "app.py").read_text(encoding="utf-8")
    finally:
        db.close()


def test_stuck_identical_failing_loop_aborts_cleanly(tmp_path: Path) -> None:
    def always_bad(_messages, _schema=None):
        return json.dumps(
            {
                "thought": "Retry missing file",
                "tool_call": {"name": "read_lines", "arguments": {"path": "missing.py", "start": 1, "end": 10}},
                "final": None,
            }
        )

    _, db, _, harness, sid = _make_env(tmp_path, always_bad)
    try:
        outcome = harness.run_task(sid, "Read missing.py")
        assert outcome.steps == 4
        assert "Stopped after repeating the same failing tool call 4 times" in outcome.final_text
    finally:
        db.close()


def test_web_reference_checker_catches_missing_assets_and_dom_id_mismatch(tmp_path: Path) -> None:
    from lucid.harness import _check_web_references

    (tmp_path / "index.html").write_text(
        '<!doctype html><html><head><link rel="stylesheet" href="style.css"></head>'
        '<body><canvas id="game-canvas"></canvas><script src="app.js"></script></body></html>',
        encoding="utf-8",
    )
    (tmp_path / "style.css").write_text(".hero { background-image: url('hero.png'); }\n", encoding="utf-8")
    (tmp_path / "app.js").write_text(
        "const c = document.getElementById('gameCanvas');\n"
        "const img = new Image(); img.src = 'sprite.png';\n",
        encoding="utf-8",
    )

    issues = _check_web_references(tmp_path, ["index.html", "style.css", "app.js"])
    joined = "\n".join(issues)
    assert "hero.png" in joined
    assert "sprite.png" in joined
    assert "gameCanvas" in joined
    assert "game-canvas" in joined
    assert "300x150" in joined

    # Unloaded sibling JS module is also caught deterministically
    (tmp_path / "world.js").write_text("const World = {};\n", encoding="utf-8")
    unloaded = _check_web_references(tmp_path, ["index.html", "style.css", "app.js", "world.js"])
    assert any("world.js" in msg and "<script" in msg for msg in unloaded)

    # Fix all issues -> zero defects
    (tmp_path / "style.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    (tmp_path / "app.js").write_text(
        "const c = document.getElementById('game-canvas');\nc.width = 800; c.height = 450;\n",
        encoding="utf-8",
    )
    assert _check_web_references(tmp_path, ["index.html", "style.css", "app.js"]) == []


def test_split_gguf_discovery_and_qwen4_launch_flags(tmp_path: Path) -> None:
    from lucid.config import ModelConfig
    from lucid.inference import (
        LlamaServerBackend,
        clean_model_name,
        discover_gguf_models,
        gguf_total_size_bytes,
    )

    mdir = tmp_path / "models" / "UD-IQ4_XS"
    mdir.mkdir(parents=True)
    s1 = mdir / "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"
    s2 = mdir / "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf"
    mm = tmp_path / "models" / "mmproj-BF16.gguf"
    q3 = tmp_path / "models" / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
    s1.write_bytes(b"A" * 100)
    s2.write_bytes(b"B" * 250)
    mm.write_bytes(b"C" * 50)
    q3.write_bytes(b"D" * 80)

    found = discover_gguf_models(tmp_path)
    assert found == [q3, s1]
    assert clean_model_name(s1) == "Qwen4-35B-A3B-UD-IQ4_XS"
    assert gguf_total_size_bytes(s1) == 350

    b_q4 = LlamaServerBackend(ModelConfig(gguf_path=str(s1)))
    cmd_q4 = b_q4._build_start_cmd(s1, None)
    assert "-np" in cmd_q4 and "1" in cmd_q4
    assert ("-ncmoe" in cmd_q4) or ("-cmoe" in cmd_q4)
    assert "-ot" in cmd_q4 and "per_layer_token_embd=CPU" in cmd_q4
    assert "--spec-type" in cmd_q4 and "draft-mtp" in cmd_q4
    assert "--no-reasoning-preserve" in cmd_q4

    b_q3 = LlamaServerBackend(ModelConfig(gguf_path=str(q3)))
    cmd_q3 = b_q3._build_start_cmd(q3, None)
    assert "--fit" in cmd_q3 and "on" in cmd_q3
    assert "--spec-type" not in cmd_q3
    assert "-ot" not in cmd_q3


def test_qwen4_vram_aware_offload_sse_parser_and_auto_reload(tmp_path: Path) -> None:
    from lucid.inference import _choose_qwen4_moe_flags, _parse_sse_chat_stream

    # Tight VRAM with desktop apps open -> avoids WDDM spillover
    assert _choose_qwen4_moe_flags(32768, free_vram_mb=5500) == ["-cmoe"]
    assert _choose_qwen4_moe_flags(32768, free_vram_mb=6400) == ["-ncmoe", "39"]
    assert _choose_qwen4_moe_flags(32768, free_vram_mb=7400) == ["-ncmoe", "37"]
    assert _choose_qwen4_moe_flags(32768, free_vram_mb=24000) == []

    # SSE chat stream parser reassembles reasoning + content + usage
    sse_lines = [
        b'data: {"choices":[{"delta":{"reasoning_content":"Check "},"finish_reason":null}]}\n',
        b'data: {"choices":[{"delta":{"reasoning_content":"math."},"finish_reason":null}]}\n',
        b'data: {"choices":[{"delta":{"content":"{\\"thought\\":\\"ok\\","},"finish_reason":null}]}\n',
        b'data: {"choices":[{"delta":{"content":"\\"tool_call\\":null,\\"final\\":\\"4\\"}"},"finish_reason":"stop"}]}\n',
        b'data: {"choices":[],"usage":{"prompt_tokens":12,"completion_tokens":8}}\n',
        b"data: [DONE]\n",
    ]

    class _FakeResp:
        headers = {"Content-Type": "text/event-stream; charset=utf-8"}

        def __iter__(self):
            return iter(sse_lines)

    text, reasoning, finish, ptok, ctok, tcs, _ = _parse_sse_chat_stream(_FakeResp())
    assert reasoning == "Check math."
    assert '"final":"4"' in text
    assert finish == "stop"
    assert ptok == 12 and ctok == 8 and tcs == []

    # Offloaded / unhealthy backend automatically reloads on next prompt
    starts = [0]

    class _FlakyBackend(MockBackend):
        def __init__(self) -> None:
            super().__init__(
                [
                    json.dumps({"thought": "ok", "tool_call": None, "final": "first"}),
                    json.dumps({"thought": "reloaded", "tool_call": None, "final": "second"}),
                ]
            )
            self.healthy = True

        def start(self, adapter_path=None) -> None:
            starts[0] += 1
            self.healthy = True
            super().start(adapter_path)

        def is_healthy(self) -> bool:
            return self.is_running() and self.healthy

    cfg = LucidConfig(workspace=tmp_path)
    db = LucidDB(cfg.db_path)
    be = _FlakyBackend()
    harness = WakeHarness(cfg, db, be)
    try:
        sid = db.create_session("Auto reload", tmp_path, "coding")
        r1 = harness.run_task(sid, "prompt 1")
        assert r1.final_text == "first"
        assert starts[0] == 1

        # Simulate model offloading / becoming unhealthy between prompts
        be.healthy = False
        r2 = harness.run_task(sid, "prompt 2")
        assert r2.final_text == "second"
        assert starts[0] == 2
    finally:
        harness.close()
        db.close()
