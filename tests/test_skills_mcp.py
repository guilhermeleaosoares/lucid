"""Tests for progressive-disclosure SKILL.md registry, built-in installer skills, and live stdio MCP client."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from lucid.cli import main as cli_main
from lucid.config import ContextConfig, LucidConfig
from lucid.db import LucidDB
from lucid.harness import WakeHarness
from lucid.inference import MockBackend
from lucid.mcp import McpManager
from lucid.skills import SkillRegistry, validate_skill_name
from lucid.tools import WorkspaceTools


_TINY_STDIO_MCP_SERVER = """
import json, sys

TOOLS = [
    {
        "name": "add",
        "description": "Add two integers a and b",
        "inputSchema": {
            "type": "object",
            "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
            "required": ["a", "b"],
        },
    }
]

for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    msg = json.loads(line)
    mid = msg.get("id")
    method = msg.get("method")
    if method == "initialize":
        resp = {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "tiny-calc", "version": "1.0"},
            },
        }
        sys.stdout.write(json.dumps(resp) + "\\n")
        sys.stdout.flush()
    elif method == "tools/list":
        resp = {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
        sys.stdout.write(json.dumps(resp) + "\\n")
        sys.stdout.flush()
    elif method == "tools/call":
        params = msg.get("params", {})
        args = params.get("arguments", {})
        if params.get("name") == "add":
            total = int(args.get("a", 0)) + int(args.get("b", 0))
            resp = {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": str(total)}], "isError": False},
            }
        else:
            resp = {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": "unknown tool"}], "isError": True},
            }
        sys.stdout.write(json.dumps(resp) + "\\n")
        sys.stdout.flush()
""".lstrip()


def test_progressive_skills_catalog_install_and_validation(tmp_path: Path) -> None:
    global_dir = tmp_path / "global_skills"
    reg = SkillRegistry(tmp_path, global_dir=global_dir)

    skills = reg.list_skills()
    names = [s.name for s in skills]
    assert "skill-creator" in names
    assert "skill-installer" in names
    assert "mcp-installer" in names

    # Catalog exposes ONLY short index lines, NOT full SKILL.md bodies
    catalog = reg.catalog_prompt()
    assert "skill-creator:" in catalog
    assert "skill-installer:" in catalog
    assert "mcp-installer:" in catalog
    assert "Option A: Install from a URL" not in catalog
    assert "lucid mcp test <name>" not in catalog
    assert "Creating Reusable Lucid Skills" not in catalog

    # Full bodies load only on explicit load_skill()
    cr_body = reg.load_skill("skill-creator")
    assert "Creating Reusable Lucid Skills" in cr_body
    sk_body = reg.load_skill("skill-installer")
    assert "Option A: Install from a URL" in sk_body
    mcp_body = reg.load_skill("mcp-installer")
    assert "lucid mcp test <name>" in mcp_body

    # Path traversal names are rejected
    with pytest.raises(ValueError):
        validate_skill_name("../escape")

    # Install a custom local SKILL.md and confirm workspace overrides global
    src_skill = tmp_path / "ext_skill"
    src_skill.mkdir()
    (src_skill / "SKILL.md").write_text(
        "---\nname: qa-browser\ndescription: Verify web UIs in headless Chrome.\n---\n\nRun Playwright smoke checks.\n",
        encoding="utf-8",
    )
    installed = reg.install_skill(str(src_skill), scope="workspace")
    assert installed.name == "qa-browser"
    assert installed.scope == "workspace"
    assert "Playwright smoke checks" in reg.load_skill("qa-browser")
    assert "qa-browser: Verify web UIs in headless Chrome." in reg.catalog_prompt()

    assert reg.remove_skill("qa-browser", scope="workspace") is True
    assert reg.get("qa-browser") is None


def test_live_stdio_mcp_hot_reload_and_harness_invocation(tmp_path: Path) -> None:
    server_script = tmp_path / "tiny_mcp.py"
    server_script.write_text(_TINY_STDIO_MCP_SERVER, encoding="utf-8")

    mcp_json_payload = json.dumps(
        {
            "mcpServers": {
                "calc": {
                    "command": sys.executable,
                    "args": [str(server_script)],
                    "enabled": True,
                }
            }
        },
        indent=2,
    )

    seen_prompts: list[str] = []

    def handler(messages, json_schema=None):
        sys_prompt = messages[0]["content"]
        seen_prompts.append(sys_prompt)
        turn = len(seen_prompts)
        if turn == 1:
            # First turn: model loads mcp-installer ONLY when asked to install an MCP
            assert "mcp-installer:" in sys_prompt
            assert "lucid mcp test <name>" not in sys_prompt
            assert "mcp__calc__add" not in sys_prompt
            return json.dumps(
                {
                    "thought": "Loading mcp-installer skill before setting up MCP.",
                    "tool_call": {"name": "load_skill", "arguments": {"name": "mcp-installer"}},
                    "final": None,
                }
            )
        if turn == 2:
            # Second turn: model writes .lucid/mcp.json following mcp-installer instructions
            return json.dumps(
                {
                    "thought": "Configuring calc MCP server in .lucid/mcp.json.",
                    "tool_call": {
                        "name": "write_file",
                        "arguments": {"path": ".lucid/mcp.json", "content": mcp_json_payload},
                    },
                    "final": None,
                }
            )
        if turn == 3:
            # Third turn: Lucid hot-reloaded .lucid/mcp.json -> mcp__calc__add is immediately available!
            assert "mcp__calc__add" in sys_prompt
            return json.dumps(
                {
                    "thought": "Testing mcp__calc__add tool now.",
                    "tool_call": {"name": "mcp__calc__add", "arguments": {"a": 17, "b": 25}},
                    "final": None,
                }
            )
        if turn == 4:
            # Verify tool output '42' arrived cleanly in conversation turns
            assert any("42" in m["content"] for m in messages if m["role"] == "user")
            return json.dumps(
                {
                    "thought": "MCP tool returned 42.",
                    "tool_call": {"name": "run_cmd", "arguments": {"command": f'"{sys.executable}" -c "print(42)"'}},
                    "final": None,
                }
            )
        return json.dumps(
            {"thought": "All verified.", "tool_call": None, "final": "Installed calc MCP and verified 17 + 25 = 42."}
        )

    cfg = LucidConfig(workspace=tmp_path, context=ContextConfig(active_budget_tokens=24000, system_budget_tokens=1400))
    db = LucidDB(cfg.db_path)
    backend = MockBackend(handler)
    tools = WorkspaceTools(tmp_path, cfg.tools)
    skills = SkillRegistry(tmp_path, global_dir=tmp_path / "_no_global_skills")
    mcp = McpManager(tmp_path, global_config_path=tmp_path / "_no_global_mcp.json")
    harness = WakeHarness(cfg, db, backend, tools=tools, skills=skills, mcp=mcp)
    try:
        sid = db.create_session("Install calc MCP", tmp_path, "coding")
        outcome = harness.run_task(sid, "Install the calc MCP server and compute 17 + 25 with it.")
        assert "42" in outcome.final_text
        assert len(seen_prompts) == 5
    finally:
        harness.close()
        db.close()


def test_cli_skills_and_mcp_subcommands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    server_script = tmp_path / "tiny_mcp.py"
    server_script.write_text(_TINY_STDIO_MCP_SERVER, encoding="utf-8")

    # Skills CLI
    assert cli_main(["skills", "list", "--workspace", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "skill-installer" in out and "mcp-installer" in out

    # MCP CLI: add -> list -> test -> remove
    assert (
        cli_main(
            [
                "mcp",
                "add",
                "calc",
                "--workspace",
                str(tmp_path),
                "--command",
                sys.executable,
                "--args",
                str(server_script),
            ]
        )
        == 0
    )
    capsys.readouterr()

    assert cli_main(["mcp", "list", "--workspace", str(tmp_path)]) == 0
    assert "calc" in capsys.readouterr().out

    assert cli_main(["mcp", "test", "calc", "--workspace", str(tmp_path)]) == 0
    test_out = capsys.readouterr().out
    assert "mcp__calc__add" in test_out

    assert cli_main(["mcp", "remove", "calc", "--workspace", str(tmp_path)]) == 0
    capsys.readouterr()

    # `--` separator preserves hyphenated stdio args (e.g. `-y`) and ${VAR} expands from env
    from lucid.mcp import _expand_env_value
    import os

    os.environ["LUCID_TEST_TOKEN"] = "tok_123"
    try:
        assert _expand_env_value("Bearer ${LUCID_TEST_TOKEN}") == "Bearer tok_123"
    finally:
        os.environ.pop("LUCID_TEST_TOKEN", None)

    assert (
        cli_main(
            [
                "mcp",
                "add",
                "demo-npx",
                "--workspace",
                str(tmp_path),
                "--command",
                "npx",
                "--",
                "-y",
                "@example/server",
            ]
        )
        == 0
    )
    capsys.readouterr()
    mgr = McpManager(tmp_path)
    srv = next(s for s in mgr.list_servers() if s.name == "demo-npx")
    assert srv.args == ("-y", "@example/server")
