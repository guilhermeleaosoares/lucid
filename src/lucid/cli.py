"""Standard argparse CLI entry point for Lucid TUI and headless automation commands."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

from lucid.config import LucidConfig, load_config
from lucid.contracts import Event, InferenceBackend, Trainer
from lucid.db import LucidDB
from lucid.eval_gate import RecallGate
from lucid.gpu_lock import GpuLock, read_gpu_telemetry
from lucid.harness import WakeHarness
from lucid.inference import LlamaServerBackend, MockBackend
from lucid.mcp import McpManager
from lucid.skills import SkillRegistry
from lucid.sleep import DreamOrchestrator
from lucid.tools import WorkspaceTools
from lucid.trainer import SimulatedTrainer, SubprocessQLoRATrainer
from lucid.ui.app import LucidApp, _demo_responder


def _make_backend(config: LucidConfig, *, demo: bool) -> InferenceBackend:
    if demo:
        return MockBackend(_demo_responder)
    return LlamaServerBackend(config.model)


def _make_trainer(config: LucidConfig, *, demo: bool) -> Trainer:
    if demo:
        return SimulatedTrainer(steps=20, delay_sec=0.0)
    return SubprocessQLoRATrainer(config.sleep, base_gguf_path=config.model.gguf_path or None)


def _plain_printer(event: Event) -> None:
    print(f"[{event.stage}:{event.kind}] {event.message}", flush=True)


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--workspace", default=argparse.SUPPRESS, help="Workspace root directory")
    common.add_argument("--config", dest="config_path", default=argparse.SUPPRESS, help="Path to lucid.toml")
    common.add_argument("--domain", default=argparse.SUPPRESS, help="Active task domain")
    common.add_argument("--demo", action="store_true", default=argparse.SUPPRESS, help="Use offline mock backend & simulated trainer")

    parser = argparse.ArgumentParser(
        prog="lucid",
        description="Local self-improving CLI agent with working memory and LoRA sleep consolidation.",
        parents=[common],
    )
    parser.add_argument(
        "--control-file",
        default="",
        help="Optional local command file to feed prompts/commands into the live TUI",
    )
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", parents=[common], help="Execute a single wake task")
    p_run.add_argument("prompt", help="Task prompt to execute")
    p_run.add_argument("--plain", action="store_true", help="Plain text output without TUI")
    p_run.add_argument("--verifier", default="", help="Optional shell command to verify task success")
    p_run.add_argument("--max-steps", type=int, default=0, help="Maximum tool/inference steps (0 = unlimited)")
    p_run.add_argument("--session-id", type=int, default=None, help="Reuse an existing session id")
    p_run.add_argument("--accept", action="store_true", help="Mark resulting episode accepted for sleep curation")

    p_dream = sub.add_parser("dream", parents=[common], help="Run a sleep consolidation cycle")
    p_dream.add_argument("--plain", action="store_true", help="Stream plain-text sleep logs without TUI")

    p_eval = sub.add_parser("eval", parents=[common], help="Run the no-memory Recall Gate")
    p_eval.add_argument("--adapter-id", type=int, default=None, help="Adapter id to evaluate (defaults to active)")

    sub.add_parser("status", parents=[common], help="Show workspace, adapter, memory, and GPU status")

    p_mem = sub.add_parser("memory", parents=[common], help="Inspect or add fast working memories")
    mem_sub = p_mem.add_subparsers(dest="memory_cmd", required=True)

    p_mem_list = mem_sub.add_parser("list", parents=[common], help="List working memories")
    p_mem_list.add_argument(
        "--status",
        choices=("active", "consolidated", "deprecated", "all"),
        default="active",
        help="Filter memories by status",
    )

    p_mem_add = mem_sub.add_parser("add", parents=[common], help="Add a working memory lesson")
    p_mem_add.add_argument("lesson", help="Concise lesson text")
    p_mem_add.add_argument(
        "--trigger-type",
        choices=("fts", "tool", "path", "error"),
        default="fts",
        help="Retrieval trigger type",
    )
    p_mem_add.add_argument("--trigger-value", default="", help="Trigger match token (error/path/tool)")

    p_skills = sub.add_parser("skills", parents=[common], help="List, install, or remove progressive SKILL.md skills")
    sk_sub = p_skills.add_subparsers(dest="skills_cmd", required=True)
    sk_sub.add_parser("list", parents=[common], help="List available workspace, global, and built-in skills")
    p_sk_inst = sk_sub.add_parser("install", parents=[common], help="Install a SKILL.md from a local path or URL")
    p_sk_inst.add_argument("source", help="Local path to SKILL.md/folder or GitHub/raw URL")
    p_sk_inst.add_argument("--name", default="", help="Optional override for the installed skill name")
    p_sk_inst.add_argument("--global", dest="is_global", action="store_true", help="Install into ~/.lucid/skills")
    p_sk_rm = sk_sub.add_parser("remove", parents=[common], help="Remove a workspace or global skill")
    p_sk_rm.add_argument("name", help="Skill name to remove")
    p_sk_rm.add_argument("--global", dest="is_global", action="store_true", help="Remove from ~/.lucid/skills")

    p_mcp = sub.add_parser("mcp", parents=[common], help="Manage and test MCP servers in .lucid/mcp.json")
    mcp_sub = p_mcp.add_subparsers(dest="mcp_cmd", required=True)
    mcp_sub.add_parser("list", parents=[common], help="List configured MCP servers")
    p_mcp_add = mcp_sub.add_parser("add", parents=[common], help="Add or update an MCP server entry")
    p_mcp_add.add_argument("name", help="Unique server name (e.g. playwright)")
    p_mcp_add.add_argument("--command", dest="server_command", default="", help="Stdio command binary (e.g. npx, uvx, python)")
    p_mcp_add.add_argument("--args", nargs="*", default=[], help="Command arguments for stdio server (or pass after `--`)")
    p_mcp_add.add_argument("--env", action="append", default=[], help="Environment variable KEY=VALUE (repeatable)")
    p_mcp_add.add_argument("--url", default="", help="Streamable HTTP MCP endpoint URL")
    p_mcp_add.add_argument("--global", dest="is_global", action="store_true", help="Save into ~/.lucid/mcp.json")
    p_mcp_rm = mcp_sub.add_parser("remove", parents=[common], help="Remove a configured MCP server")
    p_mcp_rm.add_argument("name", help="Server name to remove")
    p_mcp_rm.add_argument("--global", dest="is_global", action="store_true", help="Remove from ~/.lucid/mcp.json")
    p_mcp_test = mcp_sub.add_parser("test", parents=[common], help="Connect to an MCP server and list its tools")
    p_mcp_test.add_argument("name", help="Server name to test")

    return parser


def _cmd_run(args: argparse.Namespace, config: LucidConfig, domain: str, demo: bool) -> int:
    db = LucidDB(config.db_path)
    backend = _make_backend(config, demo=demo)
    gpu_lock = GpuLock(config.lock_path)
    tools = WorkspaceTools(config.workspace, config.tools, max_output_lines=config.context.tool_output_max_lines)
    try:
        active_ad = db.get_active_adapter(domain)
        ad_id = int(active_ad["id"]) if active_ad else None
        if args.session_id is not None:
            sid = int(args.session_id)
            if db.get_session(sid) is None:
                print(f"Session #{sid} not found.", file=sys.stderr)
                return 1
        else:
            sid = db.create_session(
                title=args.prompt.strip()[:64] or "CLI task",
                workspace_path=config.workspace,
                domain=domain,
                adapter_id=ad_id,
            )

        if not demo and not backend.is_running():
            gguf = str(active_ad.get("gguf_path") or "").strip() if active_ad else ""
            backend.start(Path(gguf) if gguf else None)

        harness = WakeHarness(config, db, backend, tools=tools, gpu_lock=gpu_lock)
        try:
            outcome = harness.run_task(
                sid,
                args.prompt,
                verifier_cmd=args.verifier,
                max_steps=(args.max_steps if args.max_steps > 0 else None),
                emit=_plain_printer if args.plain else None,
            )
            if args.accept:
                harness.set_user_signal(outcome.episode_id, "accepted")

            print(outcome.final_text)
            if outcome.verifier_passed is False:
                return 1
            return 0
        finally:
            harness.close()
    finally:
        if backend.is_running():
            backend.stop()
        db.close()


def _cmd_dream(args: argparse.Namespace, config: LucidConfig, domain: str, demo: bool) -> int:
    if not args.plain:
        app = LucidApp(config, domain=domain, demo_mode=demo, start_screen="dream")
        app.run()
        return 0

    db = LucidDB(config.db_path)
    backend = _make_backend(config, demo=demo)
    trainer = _make_trainer(config, demo=demo)
    gpu_lock = GpuLock(config.lock_path)
    tools = WorkspaceTools(config.workspace, config.tools, max_output_lines=config.context.tool_output_max_lines)
    try:
        orchestrator = DreamOrchestrator(config, db, backend, trainer, gpu_lock=gpu_lock, tools=tools)
        result = orchestrator.dream(domain, emit=_plain_printer)
        if result.status == "skipped_no_data":
            print(f"Dream skipped for '{domain}': no ready episodes.")
            return 0
        if result.eval_summary is not None:
            es = result.eval_summary
            print(
                f"Dream {result.status}: {domain} v{es.version} "
                f"({es.passed}/{es.total} passed, {es.anchor_regressions} regressions, "
                f"{len(es.pruned_memory_ids)} memories pruned)"
            )
        return 0 if result.status == "promoted" else 1
    finally:
        if backend.is_running():
            backend.stop()
        db.close()


def _cmd_eval(args: argparse.Namespace, config: LucidConfig, domain: str, demo: bool) -> int:
    db = LucidDB(config.db_path)
    backend = _make_backend(config, demo=demo)
    tools = WorkspaceTools(config.workspace, config.tools, max_output_lines=config.context.tool_output_max_lines)
    try:
        if args.adapter_id is not None:
            adapter = db.get_adapter(int(args.adapter_id))
        else:
            adapter = db.get_active_adapter(domain)
        if adapter is None:
            print(f"No active adapter found for domain '{domain}'.", file=sys.stderr)
            return 1

        gate = RecallGate(config, db, backend, tools=tools)
        summary = gate.evaluate_adapter(domain, int(adapter["id"]), emit=_plain_printer)
        verdict = "promoted" if summary.promoted else "rejected"
        print(
            f"Recall gate {verdict}: {domain} v{summary.version} "
            f"{summary.passed}/{summary.total} ({int(summary.pass_rate * 100)}%) "
            f"regressions={summary.anchor_regressions}"
        )
        return 0 if summary.promoted else 1
    finally:
        if backend.is_running():
            backend.stop()
        db.close()


def _cmd_status(config: LucidConfig, domain: str, demo: bool) -> int:
    db = LucidDB(config.db_path)
    try:
        active = db.get_active_adapter(domain)
        adapter_lbl = f"{domain} v{active['version']} (score {active['eval_score']:.2f})" if active else f"{domain} base"
        ready = db.count_ready_episodes(domain)
        sessions = db.list_sessions(status="open", limit=500)
        memories = db.list_memories(domain=domain, status="active")
        cases = db.list_eval_cases(domain)
        tel = read_gpu_telemetry(timeout_sec=1.0) if not demo else None

        print(f"Workspace : {config.workspace}")
        print(f"Database  : {config.db_path} (schema v{db.schema_version()})")
        print(f"Domain    : {domain}")
        print(f"Adapter   : {adapter_lbl}")
        print(f"Sessions  : {len(sessions)} open")
        print(f"Episodes  : {ready} ready for sleep consolidation")
        print(f"Memories  : {len(memories)} active working")
        print(f"Eval cases: {len(cases)}")
        if tel is not None and tel.available:
            temp = f", {tel.temp_c}°C" if tel.temp_c is not None else ""
            print(f"Hardware  : {tel.name} ({tel.vram_used_gb:.1f}/{tel.vram_total_gb:.1f} GB{temp})")
        elif demo:
            print("Hardware  : Demo simulated GPU")
        else:
            print("Hardware  : Local CPU/Metal")
        return 0
    finally:
        db.close()


def _cmd_memory(args: argparse.Namespace, config: LucidConfig, domain: str) -> int:
    db = LucidDB(config.db_path)
    try:
        if args.memory_cmd == "list":
            status = None if args.status == "all" else args.status
            rows = db.list_memories(domain=domain, status=status)
            if not rows:
                print(f"No memories in domain '{domain}' (status={args.status}).")
                return 0
            for m in rows:
                trig = f"{m['trigger_type']}:{m['trigger_value']}" if m["trigger_value"] else m["trigger_type"]
                print(f"#{m['id']}  [{m['status']}] ({trig}, hits={m['hit_count']})  {m['lesson']}")
            return 0

        if args.memory_cmd == "add":
            mid = db.add_memory(
                domain=domain,
                lesson=args.lesson,
                trigger_type=args.trigger_type,
                trigger_value=args.trigger_value,
            )
            print(f"Added memory #{mid} to domain '{domain}'.")
            return 0
        return 1
    finally:
        db.close()


def _cmd_skills(args: argparse.Namespace, config: LucidConfig) -> int:
    reg = SkillRegistry(config.workspace)
    if args.skills_cmd == "list":
        skills = reg.list_skills()
        if not skills:
            print("No skills found.")
            return 0
        for s in skills:
            print(f"{s.name:<22} [{s.scope:<9}] {s.description}")
        return 0
    if args.skills_cmd == "install":
        scope = "global" if args.is_global else "workspace"
        info = reg.install_skill(args.source, name=args.name or None, scope=scope)
        print(f"Installed skill '{info.name}' ({info.scope}) at {info.path}")
        return 0
    if args.skills_cmd == "remove":
        scope = "global" if args.is_global else "workspace"
        ok = reg.remove_skill(args.name, scope=scope)
        if not ok:
            print(f"Skill '{args.name}' not found in {scope} skills.", file=sys.stderr)
            return 1
        print(f"Removed {scope} skill '{args.name}'.")
        return 0
    return 1


def _cmd_mcp(args: argparse.Namespace, config: LucidConfig) -> int:
    mgr = McpManager(config.workspace, max_output_lines=config.context.tool_output_max_lines)
    try:
        if args.mcp_cmd == "list":
            servers = mgr.list_servers()
            if not servers:
                print("No MCP servers configured. Use `lucid mcp add` or edit .lucid/mcp.json.")
                return 0
            for s in servers:
                state = "enabled" if s.enabled else "disabled"
                target = s.url if s.transport == "http" else " ".join([s.command, *s.args])
                print(f"{s.name:<18} [{s.scope:<9}] ({s.transport}, {state})  {target}")
            return 0
        if args.mcp_cmd == "add":
            scope = "global" if args.is_global else "workspace"
            env_map: dict[str, str] = {}
            for pair in args.env:
                if "=" in pair:
                    k, _, v = pair.partition("=")
                    if k.strip():
                        env_map[k.strip()] = v
            trailing = list(getattr(args, "trailing_args", []) or [])
            if trailing and trailing[0] == "--":
                trailing = trailing[1:]
            cfg = mgr.add_server(
                args.name,
                command=args.server_command,
                args=[*args.args, *trailing],
                env=env_map,
                url=args.url,
                scope=scope,
            )
            print(f"Configured MCP server '{cfg.name}' ({cfg.transport}, {cfg.scope}). Run `lucid mcp test {cfg.name}` to verify.")
            return 0
        if args.mcp_cmd == "remove":
            scope = "global" if args.is_global else "workspace"
            ok = mgr.remove_server(args.name, scope=scope)
            if not ok:
                print(f"MCP server '{args.name}' not found in {scope} mcp.json.", file=sys.stderr)
                return 1
            print(f"Removed {scope} MCP server '{args.name}'.")
            return 0
        if args.mcp_cmd == "test":
            ok, msg, tools = mgr.test_server(args.name)
            print(msg)
            for t in tools:
                args_str = ", ".join(f"{k}: {v}" for k, v in t.args_summary.items())
                print(f"  - {t.exposed_name}({args_str}): {t.description}")
            return 0 if ok else 1
        return 1
    finally:
        mgr.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    trailing_args: list[str] = []
    if "--" in raw_argv:
        sep_idx = raw_argv.index("--")
        trailing_args = raw_argv[sep_idx + 1 :]
        raw_argv = raw_argv[:sep_idx]
    args = parser.parse_args(raw_argv)
    args.trailing_args = trailing_args

    workspace = getattr(args, "workspace", None)
    config_path = getattr(args, "config_path", None)
    demo = bool(getattr(args, "demo", False))

    try:
        config = load_config(workspace=workspace, config_path=config_path)
    except Exception as exc:  # noqa: BLE001
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    domain = str(getattr(args, "domain", "") or config.paths.default_domain).strip() or "coding"

    try:
        if args.command is None:
            ctrl_raw = str(getattr(args, "control_file", "") or "").strip()
            app = LucidApp(
                config,
                domain=domain,
                demo_mode=demo,
                control_file=Path(ctrl_raw) if ctrl_raw else None,
            )
            app.run()
            return 0
        if args.command == "run":
            return _cmd_run(args, config, domain, demo)
        if args.command == "dream":
            return _cmd_dream(args, config, domain, demo)
        if args.command == "eval":
            return _cmd_eval(args, config, domain, demo)
        if args.command == "status":
            return _cmd_status(config, domain, demo)
        if args.command == "memory":
            return _cmd_memory(args, config, domain)
        if args.command == "skills":
            return _cmd_skills(args, config)
        if args.command == "mcp":
            return _cmd_mcp(args, config)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
