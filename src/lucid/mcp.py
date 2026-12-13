"""Stdlib Model Context Protocol (MCP) client manager supporting stdio and HTTP transports with hot reload."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import threading
from typing import Any
import urllib.error
import urllib.request

from lucid.contracts import ToolResult
from lucid.tools import truncate_output

_SERVER_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_SAFE_IDENT_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_ENV_REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_MCP_PROTOCOL_VERSION = "2024-11-05"


def _expand_env_value(value: str) -> str:
    """Expand ${VAR} references from os.environ so secrets never need to be stored in mcp.json."""
    return _ENV_REF_RE.sub(lambda m: os.environ.get(m.group(1), ""), value)


def validate_server_name(name: str) -> str:
    norm = name.strip().lower()
    if not _SERVER_NAME_RE.match(norm):
        raise ValueError(
            f"Invalid MCP server name '{name}': use lowercase letters, digits, '-' or '_' (max 48 chars)."
        )
    return norm


@dataclass(frozen=True)
class McpServerConfig:
    name: str
    command: str = ""
    args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    scope: str = "workspace"  # "workspace" | "global"

    @property
    def transport(self) -> str:
        return "http" if self.url.strip() else "stdio"

    def signature(self) -> str:
        return json.dumps(
            {
                "command": self.command,
                "args": list(self.args),
                "env": self.env,
                "url": self.url,
                "headers": self.headers,
                "enabled": self.enabled,
            },
            sort_keys=True,
        )


@dataclass(frozen=True)
class McpToolSpec:
    server: str
    raw_name: str
    exposed_name: str
    description: str
    args_summary: dict[str, str]


def _summarize_input_schema(schema: Any) -> dict[str, str]:
    if not isinstance(schema, dict):
        return {}
    props = schema.get("properties")
    if not isinstance(props, dict):
        return {}
    required = set(schema.get("required") or []) if isinstance(schema.get("required"), list) else set()
    out: dict[str, str] = {}
    for idx, (k, spec) in enumerate(props.items()):
        if idx >= 8:
            break
        t = "any"
        if isinstance(spec, dict):
            raw_t = spec.get("type")
            if isinstance(raw_t, str):
                t = raw_t
            elif isinstance(raw_t, list) and raw_t:
                t = "|".join(str(x) for x in raw_t[:2])
        out[str(k)] = t if k in required else f"{t}?"
    return out


def _flatten_mcp_content(result: Any) -> tuple[str, bool]:
    if not isinstance(result, dict):
        return str(result), False
    is_err = bool(result.get("isError", False))
    content = result.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if not isinstance(item, dict):
                parts.append(str(item))
                continue
            itype = str(item.get("type") or "")
            if itype == "text" and "text" in item:
                parts.append(str(item["text"]))
            elif itype == "image":
                mime = item.get("mimeType", "image")
                size = len(str(item.get("data") or ""))
                parts.append(f"[image {mime}, {size} base64 chars]")
            elif itype == "resource":
                res = item.get("resource") if isinstance(item.get("resource"), dict) else {}
                parts.append(str(res.get("text") or res.get("uri") or json.dumps(item)))
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
        return "\n".join(p for p in parts if p).strip() or "(empty response)", is_err
    return json.dumps(result, ensure_ascii=False), is_err


class _StdioMcpClient:
    """Line-delimited JSON-RPC 2.0 MCP client over subprocess stdio."""

    def __init__(self, cfg: McpServerConfig, cwd: Path) -> None:
        self.cfg = cfg
        self.cwd = cwd
        self._proc: subprocess.Popen[bytes] | None = None
        self._next_id = 0
        self._lock = threading.Lock()
        self._pending: dict[int, queue.Queue[dict[str, Any]]] = {}
        self._stderr_tail: list[str] = []

    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def connect(self, timeout_sec: float = 20.0) -> list[dict[str, Any]]:
        cmd_bin = self.cfg.command.strip()
        if not cmd_bin:
            raise ValueError(f"MCP server '{self.cfg.name}' has no command configured.")
        resolved = shutil.which(cmd_bin) or cmd_bin
        env = os.environ.copy()
        for k, v in self.cfg.env.items():
            expanded = _expand_env_value(str(v))
            if expanded or not _ENV_REF_RE.search(str(v)):
                env[str(k)] = expanded

        self._proc = subprocess.Popen(
            [resolved, *self.cfg.args],
            cwd=str(self.cwd),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

        try:
            self._request(
                "initialize",
                {
                    "protocolVersion": _MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "lucid", "version": "0.1.0"},
                },
                timeout_sec=timeout_sec,
            )
            self._notify("notifications/initialized", {})
            res = self._request("tools/list", {}, timeout_sec=timeout_sec)
            tools = res.get("tools") if isinstance(res, dict) else []
            return list(tools) if isinstance(tools, list) else []
        except Exception:
            self.close()
            raise

    def call_tool(self, name: str, arguments: dict[str, Any], timeout_sec: float = 30.0) -> tuple[str, bool]:
        res = self._request("tools/call", {"name": name, "arguments": arguments}, timeout_sec=timeout_sec)
        return _flatten_mcp_content(res)

    def _send_json(self, obj: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None or self._proc.poll() is not None:
            tail = " | ".join(self._stderr_tail[-3:])
            raise RuntimeError(f"MCP server '{self.cfg.name}' is not running{f': {tail}' if tail else ''}")
        line = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            self._proc.stdin.write(line)
            self._proc.stdin.flush()

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        self._send_json({"jsonrpc": "2.0", "method": method, "params": params})

    def _request(self, method: str, params: dict[str, Any], timeout_sec: float = 20.0) -> Any:
        with self._lock:
            self._next_id += 1
            req_id = self._next_id
            q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
            self._pending[req_id] = q
        try:
            self._send_json({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            try:
                msg = q.get(timeout=timeout_sec)
            except queue.Empty as exc:
                tail = " | ".join(self._stderr_tail[-3:])
                raise TimeoutError(
                    f"MCP '{self.cfg.name}' timed out on {method} ({timeout_sec:.0f}s){f': {tail}' if tail else ''}"
                ) from exc
            if "_eof" in msg:
                tail = " | ".join(self._stderr_tail[-4:])
                raise RuntimeError(f"MCP '{self.cfg.name}' closed connection on {method}{f': {tail}' if tail else ''}")
            if "error" in msg and msg["error"] is not None:
                err = msg["error"]
                detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                raise RuntimeError(f"MCP '{self.cfg.name}' error on {method}: {detail}")
            return msg.get("result")
        finally:
            with self._lock:
                self._pending.pop(req_id, None)

    def _read_stdout(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            for raw in self._proc.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue
                msg_id = msg.get("id")
                if isinstance(msg_id, int):
                    with self._lock:
                        q = self._pending.get(msg_id)
                    if q is not None:
                        q.put(msg)
        finally:
            with self._lock:
                for q in list(self._pending.values()):
                    try:
                        q.put_nowait({"_eof": True})
                    except queue.Full:
                        pass

    def _read_stderr(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        try:
            for raw in self._proc.stderr:
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    self._stderr_tail.append(line)
                    if len(self._stderr_tail) > 15:
                        self._stderr_tail.pop(0)
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)


class _HttpMcpClient:
    """Minimal Streamable HTTP JSON-RPC 2.0 MCP client."""

    def __init__(self, cfg: McpServerConfig) -> None:
        self.cfg = cfg
        self._next_id = 0
        self._session_id = ""
        self._connected = False

    def is_alive(self) -> bool:
        return self._connected

    def connect(self, timeout_sec: float = 20.0) -> list[dict[str, Any]]:
        self._request(
            "initialize",
            {
                "protocolVersion": _MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "lucid", "version": "0.1.0"},
            },
            timeout_sec=timeout_sec,
        )
        self._connected = True
        res = self._request("tools/list", {}, timeout_sec=timeout_sec)
        tools = res.get("tools") if isinstance(res, dict) else []
        return list(tools) if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any], timeout_sec: float = 30.0) -> tuple[str, bool]:
        res = self._request("tools/call", {"name": name, "arguments": arguments}, timeout_sec=timeout_sec)
        return _flatten_mcp_content(res)

    def _request(self, method: str, params: dict[str, Any], timeout_sec: float = 20.0) -> Any:
        self._next_id += 1
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params},
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **{str(k): _expand_env_value(str(v)) for k, v in self.cfg.headers.items()},
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        req = urllib.request.Request(self.cfg.url, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self._session_id = sid.strip()
            body = resp.read().decode("utf-8", errors="replace").strip()
        if not body:
            return {}
        if body.startswith("{"):
            msg = json.loads(body)
        else:
            # Handle SSE framing (`data: {...}`)
            msg = {}
            for line in body.splitlines():
                if line.startswith("data:"):
                    cand = line[5:].strip()
                    if cand.startswith("{"):
                        msg = json.loads(cand)
        if "error" in msg and msg["error"] is not None:
            err = msg["error"]
            detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            raise RuntimeError(f"MCP '{self.cfg.name}' HTTP error on {method}: {detail}")
        return msg.get("result")

    def close(self) -> None:
        self._connected = False


def _default_global_dir() -> Path:
    override = os.environ.get("LUCID_GLOBAL_DIR", "").strip()
    return Path(override).expanduser() if override else (Path.home() / ".lucid")


class McpManager:
    """Loads .lucid/mcp.json + ~/.lucid/mcp.json, hot-reloads changes, and routes mcp__<server>__<tool> calls."""

    def __init__(
        self,
        workspace: Path,
        *,
        global_config_path: Path | None = None,
        max_output_lines: int = 25,
        connect_timeout_sec: float = 20.0,
        call_timeout_sec: float = 30.0,
    ) -> None:
        self.workspace = workspace.resolve()
        self.workspace_config_path = self.workspace / ".lucid" / "mcp.json"
        self.global_config_path = (
            global_config_path.resolve()
            if global_config_path is not None
            else (_default_global_dir() / "mcp.json").resolve()
        )
        self.max_output_lines = max_output_lines
        self.connect_timeout_sec = connect_timeout_sec
        self.call_timeout_sec = call_timeout_sec

        self._lock = threading.RLock()
        self._last_stamp: tuple[tuple[int, int], tuple[int, int]] | None = None
        self._configs: dict[str, McpServerConfig] = {}
        self._clients: dict[str, tuple[str, _StdioMcpClient | _HttpMcpClient]] = {}
        self._tools: dict[str, McpToolSpec] = {}
        self._errors: dict[str, str] = {}

    @staticmethod
    def _file_stamp(path: Path) -> tuple[int, int]:
        try:
            st = path.stat()
            return (int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            return (0, 0)

    def _read_config_file(self, path: Path, scope: str) -> dict[str, McpServerConfig]:
        if not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        servers = raw.get("mcpServers") if isinstance(raw, dict) else None
        if not isinstance(servers, dict):
            return {}
        out: dict[str, McpServerConfig] = {}
        for raw_name, entry in servers.items():
            if not isinstance(entry, dict):
                continue
            try:
                name = validate_server_name(str(raw_name))
            except ValueError:
                continue
            cmd = str(entry.get("command") or "").strip()
            url = str(entry.get("url") or "").strip()
            if not cmd and not url:
                continue
            args = tuple(str(a) for a in entry.get("args", [])) if isinstance(entry.get("args"), list) else ()
            env = {str(k): str(v) for k, v in entry.get("env", {}).items()} if isinstance(entry.get("env"), dict) else {}
            headers = (
                {str(k): str(v) for k, v in entry.get("headers", {}).items()}
                if isinstance(entry.get("headers"), dict)
                else {}
            )
            enabled = bool(entry.get("enabled", True))
            out[name] = McpServerConfig(
                name=name,
                command=cmd,
                args=args,
                env=env,
                url=url,
                headers=headers,
                enabled=enabled,
                scope=scope,
            )
        return out

    def list_servers(self) -> list[McpServerConfig]:
        """Read current merged server configurations (workspace overrides global)."""
        with self._lock:
            merged = self._read_config_file(self.global_config_path, "global")
            merged.update(self._read_config_file(self.workspace_config_path, "workspace"))
            return [merged[k] for k in sorted(merged)]

    def server_errors(self) -> dict[str, str]:
        with self._lock:
            return dict(self._errors)

    def refresh_if_changed(self) -> bool:
        """Hot-reload MCP servers whenever workspace or global mcp.json changes on disk."""
        with self._lock:
            stamp = (self._file_stamp(self.global_config_path), self._file_stamp(self.workspace_config_path))
            if self._last_stamp == stamp:
                # Reconnect any enabled server whose subprocess unexpectedly died.
                dead = [n for n, (_, c) in self._clients.items() if not c.is_alive()]
                if not dead:
                    return False
            self._last_stamp = stamp

            merged = self._read_config_file(self.global_config_path, "global")
            merged.update(self._read_config_file(self.workspace_config_path, "workspace"))
            self._configs = merged

            # Stop removed, disabled, changed, or dead clients.
            for name in list(self._clients.keys()):
                sig, client = self._clients[name]
                cfg = merged.get(name)
                if cfg is None or not cfg.enabled or cfg.signature() != sig or not client.is_alive():
                    client.close()
                    del self._clients[name]

            self._tools = {}
            self._errors = {}
            for name, cfg in sorted(merged.items()):
                if not cfg.enabled:
                    continue
                if name in self._clients:
                    # Keep existing connected tools via a cheap tools/list or cached? Re-query is fast or cache per client.
                    pass
                client: _StdioMcpClient | _HttpMcpClient
                if name not in self._clients:
                    client = _HttpMcpClient(cfg) if cfg.transport == "http" else _StdioMcpClient(cfg, self.workspace)
                    try:
                        raw_tools = client.connect(timeout_sec=self.connect_timeout_sec)
                        self._clients[name] = (cfg.signature(), client)
                        self._register_tools(name, raw_tools)
                    except Exception as exc:  # noqa: BLE001
                        self._errors[name] = str(exc)
                        client.close()
                else:
                    _, client = self._clients[name]
                    try:
                        raw_tools = client._request("tools/list", {}, timeout_sec=10.0).get("tools", [])
                        self._register_tools(name, raw_tools if isinstance(raw_tools, list) else [])
                    except Exception as exc:  # noqa: BLE001
                        self._errors[name] = str(exc)
            return True

    def _register_tools(self, server_name: str, raw_tools: list[dict[str, Any]]) -> None:
        srv_clean = _SAFE_IDENT_RE.sub("_", server_name).strip("_")
        for item in raw_tools:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            raw_name = str(item["name"])
            tool_clean = _SAFE_IDENT_RE.sub("_", raw_name).strip("_")
            exposed = f"mcp__{srv_clean}__{tool_clean}"
            desc = " ".join(str(item.get("description") or "").split())[:96] or f"MCP tool {raw_name} ({server_name})"
            args_summary = _summarize_input_schema(item.get("inputSchema"))
            self._tools[exposed] = McpToolSpec(
                server=server_name,
                raw_name=raw_name,
                exposed_name=exposed,
                description=desc,
                args_summary=args_summary,
            )

    def tool_schemas(self, *, max_tools: int = 32) -> list[dict[str, Any]]:
        """Return compact tool schema entries for connected MCP servers (hot-reloading if mcp.json changed)."""
        with self._lock:
            self.refresh_if_changed()
            out: list[dict[str, Any]] = []
            for spec in list(self._tools.values())[:max_tools]:
                out.append(
                    {
                        "name": spec.exposed_name,
                        "desc": spec.description,
                        "args": spec.args_summary,
                    }
                )
            return out

    def has_tool(self, name: str) -> bool:
        with self._lock:
            if name in self._tools:
                return True
            self.refresh_if_changed()
            return name in self._tools

    def execute_tool(self, exposed_name: str, arguments: dict[str, Any]) -> ToolResult:
        with self._lock:
            spec = self._tools.get(exposed_name)
            if spec is None:
                self.refresh_if_changed()
                spec = self._tools.get(exposed_name)
            if spec is None:
                msg = f"Unknown MCP tool: {exposed_name}"
                return ToolResult(tool_name=exposed_name, ok=False, raw_output=msg, shown_output=msg, error=msg)
            pair = self._clients.get(spec.server)
            if pair is None or not pair[1].is_alive():
                self._last_stamp = None
                self.refresh_if_changed()
                pair = self._clients.get(spec.server)
            if pair is None:
                err = self._errors.get(spec.server) or f"MCP server '{spec.server}' is not connected."
                return ToolResult(tool_name=exposed_name, ok=False, raw_output=err, shown_output=err, error=err)
            client = pair[1]

        try:
            raw_text, is_error = client.call_tool(spec.raw_name, arguments or {}, timeout_sec=self.call_timeout_sec)
            shown = truncate_output(raw_text, max_lines=self.max_output_lines)
            return ToolResult(
                tool_name=exposed_name,
                ok=not is_error,
                raw_output=raw_text,
                shown_output=shown,
                error=shown.splitlines()[0][:140] if is_error else None,
            )
        except Exception as exc:  # noqa: BLE001
            msg = f"MCP tool '{exposed_name}' failed: {exc}"
            return ToolResult(tool_name=exposed_name, ok=False, raw_output=msg, shown_output=msg, error=str(exc))

    def add_server(
        self,
        name: str,
        *,
        command: str = "",
        args: list[str] | tuple[str, ...] = (),
        env: dict[str, str] | None = None,
        url: str = "",
        headers: dict[str, str] | None = None,
        scope: str = "workspace",
        enabled: bool = True,
    ) -> McpServerConfig:
        norm = validate_server_name(name)
        if not command.strip() and not url.strip():
            raise ValueError("Provide either 'command' (stdio) or 'url' (HTTP) for an MCP server.")
        if scope not in ("workspace", "global"):
            raise ValueError(f"Invalid scope '{scope}'; expected 'workspace' or 'global'.")

        cfg_path = self.workspace_config_path if scope == "workspace" else self.global_config_path
        data: dict[str, Any] = {"mcpServers": {}}
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except json.JSONDecodeError:
                pass
        servers = data.setdefault("mcpServers", {})
        if not isinstance(servers, dict):
            servers = {}
            data["mcpServers"] = servers

        entry: dict[str, Any] = {"enabled": enabled}
        if url.strip():
            entry["url"] = url.strip()
            if headers:
                entry["headers"] = dict(headers)
        else:
            entry["command"] = command.strip()
            entry["args"] = [str(a) for a in args]
            if env:
                entry["env"] = dict(env)
        servers[norm] = entry

        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        with self._lock:
            self._last_stamp = None
        return McpServerConfig(
            name=norm,
            command=command.strip(),
            args=tuple(str(a) for a in args),
            env=dict(env or {}),
            url=url.strip(),
            headers=dict(headers or {}),
            enabled=enabled,
            scope=scope,
        )

    def remove_server(self, name: str, *, scope: str = "workspace") -> bool:
        norm = validate_server_name(name)
        cfg_path = self.workspace_config_path if scope == "workspace" else self.global_config_path
        if not cfg_path.is_file():
            return False
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        servers = data.get("mcpServers") if isinstance(data, dict) else None
        if not isinstance(servers, dict) or norm not in servers:
            return False
        del servers[norm]
        cfg_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        with self._lock:
            self._last_stamp = None
        return True

    def test_server(self, name: str, *, timeout_sec: float = 20.0) -> tuple[bool, str, list[McpToolSpec]]:
        """Connect to a configured MCP server in isolation and return discovered tools."""
        norm = validate_server_name(name)
        cfg = next((s for s in self.list_servers() if s.name == norm), None)
        if cfg is None:
            return False, f"MCP server '{norm}' not found in workspace or global mcp.json.", []
        client: _StdioMcpClient | _HttpMcpClient = (
            _HttpMcpClient(cfg) if cfg.transport == "http" else _StdioMcpClient(cfg, self.workspace)
        )
        try:
            raw_tools = client.connect(timeout_sec=timeout_sec)
            srv_clean = _SAFE_IDENT_RE.sub("_", cfg.name).strip("_")
            specs = [
                McpToolSpec(
                    server=cfg.name,
                    raw_name=str(t["name"]),
                    exposed_name=f"mcp__{srv_clean}__{_SAFE_IDENT_RE.sub('_', str(t['name'])).strip('_')}",
                    description=" ".join(str(t.get("description") or "").split())[:96],
                    args_summary=_summarize_input_schema(t.get("inputSchema")),
                )
                for t in raw_tools
                if isinstance(t, dict) and t.get("name")
            ]
            return True, f"Connected to '{cfg.name}' ({cfg.transport}): {len(specs)} tool(s) discovered.", specs
        except Exception as exc:  # noqa: BLE001
            return False, f"Failed to connect to '{cfg.name}': {exc}", []
        finally:
            client.close()

    def close(self) -> None:
        with self._lock:
            for _, client in list(self._clients.values()):
                client.close()
            self._clients.clear()
            self._tools.clear()
            self._last_stamp = None
