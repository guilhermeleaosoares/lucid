"""Inference backends (MockBackend, LlamaServerBackend) and rule-based domain router."""

from __future__ import annotations

from dataclasses import replace
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Any, Callable, Sequence
import urllib.error
import urllib.request

from lucid.config import ModelConfig
from lucid.contracts import InferenceResponse, ToolCall


TURN_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "thought": {"type": "string"},
        "tool_call": {
            "type": ["object", "null"],
            "properties": {
                "name": {"type": "string"},
                "arguments": {"type": "object"},
            },
            "required": ["name", "arguments"],
        },
        "final": {"type": ["string", "null"]},
    },
    "required": ["thought", "tool_call", "final"],
    "additionalProperties": False,
}

_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)
_THINK_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL | re.IGNORECASE)
_OPEN_THINK_RE = re.compile(r"<think>(.*)$", re.DOTALL | re.IGNORECASE)
_PARTIAL_THOUGHT_RE = re.compile(r'"thought"\s*:\s*"((?:[^"\\]|\\.)*)', re.DOTALL)
_INLINE_RUN_CMD_RE = re.compile(r'^\s*run_cmd\(\s*(?:command\s*=\s*)?(["\'])(.+)\1\s*\)\s*$', re.DOTALL)


def _split_think_tags(text: str) -> tuple[str, str]:
    """Extract inline <think>...</think> (and unclosed <think>...) reasoning blocks."""
    thoughts = [m.strip() for m in _THINK_RE.findall(text) if m.strip()]
    cleaned = _THINK_RE.sub("", text).strip()
    open_match = _OPEN_THINK_RE.search(cleaned)
    if open_match:
        tail = open_match.group(1).strip()
        if tail:
            thoughts.append(tail)
        cleaned = _OPEN_THINK_RE.sub("", cleaned).strip()
    return cleaned, "\n".join(thoughts)


def parse_structured_response(
    text: str,
    *,
    reasoning: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    raw: dict[str, Any] | None = None,
) -> InferenceResponse:
    """Parse structured `{thought, tool_call, final}` JSON or fall back to plain text."""
    cleaned, inline_think = _split_think_tags(text)
    trace_parts = [p for p in (reasoning.strip(), inline_think) if p]

    stripped = cleaned.strip()
    m = _FENCE_RE.match(stripped)
    candidate = m.group(1).strip() if m else stripped

    data: Any = None
    truncated_json = False
    if candidate.startswith("{"):
        if candidate.endswith("}"):
            try:
                data = json.loads(candidate)
            except json.JSONDecodeError:
                data = None
                truncated_json = True
        else:
            truncated_json = True

    if not isinstance(data, dict):
        meta = dict(raw or {})
        if truncated_json:
            meta["_structured_json"] = True
            meta["_truncated_json"] = True
            meta["_has_final"] = False
            pm = _PARTIAL_THOUGHT_RE.search(candidate)
            if pm:
                try:
                    partial = json.loads(f'"{pm.group(1)}"')
                except json.JSONDecodeError:
                    partial = pm.group(1).replace("\\n", "\n")
                if partial.strip() and partial.strip() not in trace_parts:
                    trace_parts.append(partial.strip())
            return InferenceResponse(
                content="",
                tool_calls=(),
                reasoning="\n".join(trace_parts),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                raw=meta,
            )
        return InferenceResponse(
            content=cleaned,
            tool_calls=(),
            reasoning="\n".join(trace_parts),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            raw=meta,
        )

    calls: list[ToolCall] = []
    tc = data.get("tool_call")
    if isinstance(tc, dict) and tc.get("name"):
        calls.append(_coerce_tool_call(tc))
    elif isinstance(data.get("tool_calls"), list):
        for item in data["tool_calls"]:
            if isinstance(item, dict) and item.get("name"):
                calls.append(_coerce_tool_call(item))

    final_val = data.get("final")
    thought_val = data.get("thought")
    if isinstance(thought_val, str) and thought_val.strip():
        if thought_val.strip() not in trace_parts:
            trace_parts.append(thought_val.strip())

    has_final = isinstance(final_val, str) and bool(final_val.strip())
    # Small models occasionally write `run_cmd("...")` inside `final` instead of `tool_call`.
    if not calls and has_final:
        inline_cmd = _INLINE_RUN_CMD_RE.match(str(final_val))
        if inline_cmd:
            calls.append(ToolCall(name="run_cmd", arguments={"command": inline_cmd.group(2).strip()}))
            has_final = False
            final_val = None

    if has_final:
        content = str(final_val)
    elif isinstance(thought_val, str) and thought_val:
        content = thought_val
    elif isinstance(data.get("content"), str):
        content = data["content"]
    else:
        content = "" if calls else cleaned

    meta = dict(raw or data)
    meta["_structured_json"] = True
    meta["_has_final"] = has_final
    return InferenceResponse(
        content=content,
        tool_calls=tuple(calls),
        reasoning="\n".join(trace_parts),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        raw=meta,
    )


def _coerce_tool_call(raw_call: dict[str, Any]) -> ToolCall:
    args = raw_call.get("arguments", {})
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
            args = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            args = {}
    elif not isinstance(args, dict):
        args = {}
    return ToolCall(name=str(raw_call["name"]), arguments=args)


class MockBackend:
    """Deterministic scripted InferenceBackend for tests and offline demo mode."""

    def __init__(
        self,
        responses: Sequence[InferenceResponse | str] | Callable[..., InferenceResponse | str] | None = None,
    ) -> None:
        self._handler: Callable[..., InferenceResponse | str] | None = (
            responses if callable(responses) else None
        )
        self._responses: list[InferenceResponse | str] = (
            [] if (responses is None or callable(responses)) else list(responses)
        )
        self._index = 0
        self._running = False
        self.active_adapter_path: Path | None = None
        self.calls: list[dict[str, Any]] = []

    def start(self, adapter_path: Path | None = None) -> None:
        self._running = True
        self.active_adapter_path = Path(adapter_path) if adapter_path is not None else None

    def stop(self) -> None:
        self._running = False
        self.active_adapter_path = None

    def is_running(self) -> bool:
        return self._running

    def active_adapter(self) -> Path | None:
        return self.active_adapter_path

    def complete(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
        reasoning_effort: str | None = None,
    ) -> InferenceResponse:
        self.calls.append(
            {
                "messages": list(messages),
                "json_schema": json_schema,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "reasoning_effort": reasoning_effort,
                "adapter": self.active_adapter_path,
            }
        )
        if self._handler is not None:
            item = self._invoke_handler(messages, json_schema)
        elif self._index < len(self._responses):
            item = self._responses[self._index]
            self._index += 1
        else:
            item = InferenceResponse(content="Done.", tool_calls=())

        if isinstance(item, InferenceResponse):
            return item
        return parse_structured_response(str(item))

    def _invoke_handler(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None,
    ) -> InferenceResponse | str:
        assert self._handler is not None
        params = list(inspect.signature(self._handler).parameters.values())
        positional = [
            p
            for p in params
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
        if has_varargs or len(positional) >= 3:
            return self._handler(messages, json_schema, self.active_adapter_path)
        if len(positional) == 2:
            return self._handler(messages, json_schema)
        if len(positional) == 1:
            return self._handler(messages)
        return self._handler()


_SPLIT_SHARD_RE = re.compile(r"-(\d{5})-of-(\d{5})$", re.IGNORECASE)
_AUX_GGUF_PREFIXES = ("mmproj", "mtp-", "dflash-")


def clean_model_name(path: Path) -> str:
    """Display stem without GGUF split shard suffix (e.g. -00001-of-00002)."""
    return _SPLIT_SHARD_RE.sub("", path.stem)


def gguf_total_size_bytes(path: Path) -> int:
    """Total size in bytes across all split shards for a GGUF model."""
    if not path.is_file():
        return 0
    m = _SPLIT_SHARD_RE.search(path.stem)
    if not m:
        return path.stat().st_size
    prefix = path.stem[: m.start()]
    total_shards = int(m.group(2))
    total = 0
    for idx in range(1, total_shards + 1):
        shard = path.with_name(f"{prefix}-{idx:05d}-of-{total_shards:05d}{path.suffix}")
        if shard.is_file():
            total += shard.stat().st_size
    return total or path.stat().st_size


def _read_gguf_arch(path: Path) -> str:
    try:
        import gguf  # type: ignore[import-not-found]

        reader = gguf.GGUFReader(str(path))
        field = reader.fields.get("general.architecture")
        if field is None:
            return ""
        return bytes(field.parts[-1]).decode("utf-8", errors="ignore").strip().lower()
    except Exception:  # noqa: BLE001
        return ""


def _choose_qwen4_moe_flags(context_size: int, free_vram_mb: int | None = None) -> list[str]:
    """Pick -ncmoe / -cmoe from actual free VRAM so Windows WDDM never spills CUDA weights into RAM."""
    if free_vram_mb is None:
        try:
            from lucid.gpu_lock import read_gpu_telemetry

            tel = read_gpu_telemetry(timeout_sec=1.5)
            if tel.available and tel.vram_total_mb > 0:
                free_vram_mb = max(0, tel.vram_total_mb - tel.vram_used_mb)
        except Exception:  # noqa: BLE001
            free_vram_mb = None

    if free_vram_mb is None:
        return ["-ncmoe", "38" if context_size >= 24576 else "36"]

    # Base non-MoE footprint (attention + shared experts + MTP + KV + compute scratch) + 600 MiB WDDM headroom.
    base_mb = 5250 if context_size >= 24576 else 4800
    moe_budget_mb = free_vram_mb - base_mb - 600
    gpu_moe_layers = max(0, min(40, int(moe_budget_mb // 440)))
    ncmoe = 40 - gpu_moe_layers
    if ncmoe >= 40:
        return ["-cmoe"]
    if ncmoe <= 0:
        return []
    return ["-ncmoe", str(ncmoe)]


def _parse_sse_chat_stream(resp: Any) -> tuple[str, str, str, int, int, list[dict[str, Any]], dict[str, Any]]:
    """Read an OpenAI-compatible SSE chat completion stream (or fallback JSON body) cleanly."""
    ctype = str(resp.headers.get("Content-Type") or "").lower()
    if "text/event-stream" not in ctype:
        data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        msg = choices[0].get("message", {}) if choices else {}
        usage = data.get("usage") or {}
        return (
            str(msg.get("content") or ""),
            str(msg.get("reasoning_content") or msg.get("reasoning") or ""),
            str(choices[0].get("finish_reason") or "") if choices else "",
            int(usage.get("prompt_tokens") or 0),
            int(usage.get("completion_tokens") or 0),
            list(msg.get("tool_calls") or []) if isinstance(msg.get("tool_calls"), list) else [],
            dict(data),
        )

    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    finish_reason = ""
    prompt_tokens = 0
    completion_tokens = 0
    tool_calls_by_idx: dict[int, dict[str, Any]] = {}
    last_meta: dict[str, Any] = {}

    for raw_line in resp:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line or not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            chunk = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(chunk, dict):
            continue
        if "timings" in chunk:
            last_meta["timings"] = chunk["timings"]
        usage = chunk.get("usage")
        if isinstance(usage, dict):
            prompt_tokens = int(usage.get("prompt_tokens") or prompt_tokens)
            completion_tokens = int(usage.get("completion_tokens") or completion_tokens)
        choices = chunk.get("choices") or []
        if not choices:
            continue
        ch0 = choices[0]
        if ch0.get("finish_reason"):
            finish_reason = str(ch0["finish_reason"])
        delta = ch0.get("delta") or {}
        if not isinstance(delta, dict):
            continue
        c = delta.get("content")
        if isinstance(c, str) and c:
            content_parts.append(c)
        r = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(r, str) and r:
            reasoning_parts.append(r)
        tcs = delta.get("tool_calls")
        if isinstance(tcs, list):
            for tc in tcs:
                if not isinstance(tc, dict):
                    continue
                idx = int(tc.get("index", 0))
                slot = tool_calls_by_idx.setdefault(idx, {"function": {"name": "", "arguments": ""}})
                fn = tc.get("function")
                if isinstance(fn, dict):
                    if fn.get("name"):
                        slot["function"]["name"] += str(fn["name"])
                    if fn.get("arguments"):
                        slot["function"]["arguments"] += str(fn["arguments"])

    ordered_tcs = [tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)]
    return (
        "".join(content_parts),
        "".join(reasoning_parts),
        finish_reason,
        prompt_tokens,
        completion_tokens,
        ordered_tcs,
        last_meta,
    )


class LlamaServerBackend:
    """Manages a local llama.cpp llama-server subprocess and calls /v1/chat/completions."""

    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self._proc: subprocess.Popen[bytes] | None = None
        self._adapter_path: Path | None = None
        self._stderr_lines: list[str] = []

    @property
    def base_url(self) -> str:
        return f"http://{self.config.host}:{self.config.port}"

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def is_healthy(self, timeout_sec: float = 2.0) -> bool:
        """Verify both subprocess liveness and /health responsiveness."""
        if not self.is_running():
            return False
        try:
            with urllib.request.urlopen(f"{self.base_url}/health", timeout=timeout_sec) as resp:
                if resp.status != 200:
                    return False
                raw = resp.read().decode("utf-8", errors="replace").strip()
                if not raw:
                    return True
                info = json.loads(raw)
                return info.get("status") in (None, "ok")
        except Exception:  # noqa: BLE001
            return False

    def active_adapter(self) -> Path | None:
        return self._adapter_path if self.is_running() else None

    def set_model_path(self, gguf_path: Path) -> None:
        """Switch the GGUF model path; stops any running server so next turn reloads."""
        new_str = str(gguf_path)
        if self.config.gguf_path == new_str:
            return
        if self.is_running():
            self.stop()
        self.config = replace(self.config, gguf_path=new_str, base_name=clean_model_name(gguf_path))

    def _build_start_cmd(self, model_path: Path, resolved_adapter: Path | None) -> list[str]:
        cmd = [
            self.config.server_binary,
            "-m",
            str(model_path),
            "-c",
            str(self.config.context_size),
            "-np",
            "1",
            "-ctk",
            self.config.kv_cache_type,
            "-ctv",
            self.config.kv_cache_type,
            "-fa",
            "on",
            "--host",
            self.config.host,
            "--port",
            str(self.config.port),
        ]
        extra = list(self.config.extra_args)
        extra_set = set(extra)
        is_qwen4 = "qwen4" in model_path.name.lower()

        logical_cpus = os.cpu_count() or 4
        threads = self.config.threads if self.config.threads > 0 else max(1, logical_cpus // 2)
        if "-t" not in extra_set and "--threads" not in extra_set:
            cmd.extend(["-t", str(threads)])
        if "-tb" not in extra_set and "--threads-batch" not in extra_set:
            cmd.extend(["-tb", str(logical_cpus)])

        if is_qwen4 and self.config.gpu_layers < 0:
            # Keep 100% attention + shared experts + MTP + hot MoE layers on GPU; keep 20B PLE & cold MoE on CPU.
            if "-ngl" not in extra_set and "--gpu-layers" not in extra_set:
                cmd.extend(["-ngl", "99"])
            if "--fit" not in extra_set and "-fit" not in extra_set:
                cmd.extend(["--fit", "off"])
            if "-ncmoe" not in extra_set and "--n-cpu-moe" not in extra_set and "-cmoe" not in extra_set:
                cmd.extend(_choose_qwen4_moe_flags(self.config.context_size))
            if "-ot" not in extra_set and "--override-tensor" not in extra_set:
                cmd.extend(["-ot", "per_layer_token_embd=CPU"])
            if "--spec-type" not in extra_set:
                cmd.extend(["--spec-type", "draft-mtp", "--spec-draft-n-max", "3"])
            if "--no-reasoning-preserve" not in extra_set and "--reasoning-preserve" not in extra_set:
                cmd.append("--no-reasoning-preserve")
        elif self.config.auto_fit and self.config.gpu_layers < 0:
            if "--fit" not in extra_set and "-fit" not in extra_set:
                cmd.extend(["--fit", "on"])
            if self.config.fit_target_mib > 0 and "--fit-target" not in extra_set and "-fitt" not in extra_set:
                cmd.extend(["--fit-target", str(self.config.fit_target_mib)])
        elif self.config.gpu_layers >= 0:
            cmd.extend(["-ngl", str(self.config.gpu_layers)])

        if resolved_adapter is not None:
            cmd.extend(["--lora", str(resolved_adapter)])
        cmd.extend(extra)
        return cmd

    def start(self, adapter_path: Path | None = None) -> None:
        if not self.config.gguf_path:
            raise ValueError("model.gguf_path must be configured to start llama-server")
        model_path = Path(self.config.gguf_path)
        if not model_path.is_file():
            raise FileNotFoundError(f"GGUF model not found: {model_path}")

        resolved_adapter: Path | None = None
        if adapter_path is not None:
            resolved_adapter = Path(adapter_path)
            if not resolved_adapter.is_file():
                raise FileNotFoundError(f"LoRA adapter GGUF not found: {resolved_adapter}")
            base_arch = _read_gguf_arch(model_path)
            ad_arch = _read_gguf_arch(resolved_adapter)
            if base_arch and ad_arch and base_arch != ad_arch:
                raise ValueError(
                    f"LoRA adapter {resolved_adapter.name} ({ad_arch}) is incompatible with base model "
                    f"{clean_model_name(model_path)} ({base_arch}). Select 'Base (unadapted)' in /models."
                )

        if self.is_running() and self._adapter_path == resolved_adapter and self.is_healthy():
            return
        if self.is_running() or self._proc is not None:
            self.stop()

        cmd = self._build_start_cmd(model_path, resolved_adapter)
        self._stderr_lines = []
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

        def _drain_stderr(pipe: Any) -> None:
            try:
                for raw_line in pipe:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if line:
                        self._stderr_lines.append(line)
                        if len(self._stderr_lines) > 25:
                            self._stderr_lines.pop(0)
            except Exception:  # noqa: BLE001
                pass

        if self._proc.stderr is not None:
            threading.Thread(target=_drain_stderr, args=(self._proc.stderr,), daemon=True).start()

        self._adapter_path = resolved_adapter
        try:
            self._wait_healthy(timeout_sec=float(self.config.request_timeout_sec))
        except Exception:
            self.stop()
            raise

    def stop(self) -> None:
        proc = self._proc
        self._proc = None
        self._adapter_path = None
        if proc is None:
            return
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

    def complete(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
        reasoning_effort: str | None = None,
    ) -> InferenceResponse:
        if not self.is_running():
            self.start(self._adapter_path)

        payload: dict[str, Any] = {
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if reasoning_effort in ("low", "medium", "high"):
            if "qwen4" in (self.config.gguf_path or self.config.base_name).lower():
                # Qwen4 chat template accepts none/low/high/xhigh (not medium).
                q4_map = {"low": "none", "medium": "low", "high": "high"}
                payload["reasoning_effort"] = q4_map[reasoning_effort]
            else:
                payload["reasoning_effort"] = reasoning_effort
        if json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "lucid_turn", "strict": True, "schema": json_schema},
            }

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        last_exc: Exception | None = None
        for attempt in range(2):
            req = urllib.request.Request(
                f"{self.base_url}/v1/chat/completions",
                data=body,
                headers={"Content-Type": "application/json", "Accept": "text/event-stream, application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.config.request_timeout_sec) as resp:
                    text, reasoning_text, finish_reason, prompt_tokens, completion_tokens, raw_tcs, raw_meta = (
                        _parse_sse_chat_stream(resp)
                    )
                break
            except urllib.error.HTTPError:
                raise
            except TimeoutError as exc:
                # Reset wedged slot so the next prompt cleanly reloads instead of queuing behind an orphaned request.
                self.stop()
                raise TimeoutError(
                    f"Model timed out after {self.config.request_timeout_sec}s without producing tokens; "
                    "server was reset and will reload automatically on your next prompt."
                ) from exc
            except (urllib.error.URLError, ConnectionError, OSError) as exc:
                last_exc = exc
                if attempt == 0:
                    # Model offloaded or server exited between turns: reload it back into memory and retry once.
                    adapter_to_restore = self._adapter_path
                    self.stop()
                    self.start(adapter_to_restore)
                    continue
                raise
        else:
            assert last_exc is not None
            raise last_exc

        raw_meta = dict(raw_meta)
        raw_meta["_finish_reason"] = finish_reason
        parsed = parse_structured_response(
            text,
            reasoning=reasoning_text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            raw=raw_meta,
        )
        if not parsed.tool_calls and raw_tcs:
            oai_calls: list[ToolCall] = []
            for tc in raw_tcs:
                fn = tc.get("function") if isinstance(tc, dict) else None
                if isinstance(fn, dict) and fn.get("name"):
                    oai_calls.append(_coerce_tool_call(fn))
            if oai_calls:
                return InferenceResponse(
                    content=parsed.content,
                    tool_calls=tuple(oai_calls),
                    reasoning=parsed.reasoning,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    raw=raw_meta,
                )
        return parsed

    def _wait_healthy(self, timeout_sec: float) -> None:
        deadline = time.monotonic() + max(1.0, timeout_sec)
        url = f"{self.base_url}/health"
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                tail = " | ".join(self._stderr_lines[-4:])
                extra = f": {tail}" if tail else ""
                raise RuntimeError(f"llama-server exited early with code {self._proc.returncode}{extra}")
            try:
                with urllib.request.urlopen(url, timeout=2.0) as resp:
                    if resp.status == 200:
                        raw = resp.read().decode("utf-8", errors="replace").strip()
                        if not raw:
                            return
                        try:
                            info = json.loads(raw)
                        except json.JSONDecodeError:
                            return
                        if info.get("status") in (None, "ok"):
                            return
            except (urllib.error.URLError, TimeoutError, OSError):
                pass
            time.sleep(0.25)
        raise TimeoutError(f"llama-server did not become healthy within {timeout_sec:.1f}s at {url}")


class RuleDomainRouter:
    """Deterministic keyword-based DomainRouter with explicit override."""

    _RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("devops", ("dockerfile", "kubernetes", "k8s", "terraform", "github actions", "helm", "nginx", "systemd")),
        ("data", ("dataframe", "pandas", "parquet", "analytics", "sql query", "etl")),
        ("writing", ("blog post", "essay", "changelog", "release notes", "copywriting")),
    )

    def __init__(self, default_domain: str = "coding") -> None:
        self.default_domain = default_domain

    def route(
        self,
        task_prompt: str,
        workspace: Path,
        explicit_domain: str | None = None,
    ) -> str:
        if explicit_domain and explicit_domain.strip():
            return explicit_domain.strip().lower()
        lowered = task_prompt.lower()
        for domain, keywords in self._RULES:
            if any(kw in lowered for kw in keywords):
                return domain
        return self.default_domain


def discover_gguf_models(workspace: Path, configured_gguf: str = "") -> list[Path]:
    """Find local .gguf models in workspace/models/ (recursively, skipping aux/secondary split shards)."""
    found: list[Path] = []
    seen: set[str] = set()

    def _is_primary_model(p: Path) -> bool:
        low = p.name.lower()
        if any(low.startswith(pref) for pref in _AUX_GGUF_PREFIXES):
            return False
        m = _SPLIT_SHARD_RE.search(p.stem)
        if m and int(m.group(1)) > 1:
            return False
        return True

    def _add(p: Path) -> None:
        key = str(p.resolve()).lower()
        if key not in seen:
            seen.add(key)
            found.append(p)

    search_roots: list[Path] = [workspace / "models"]
    if configured_gguf.strip():
        cfg_p = Path(configured_gguf.strip())
        _add(cfg_p)
        if cfg_p.parent.is_dir():
            search_roots.append(cfg_p.parent)
            if cfg_p.parent.parent.name.lower() == "models" and cfg_p.parent.parent.is_dir():
                search_roots.append(cfg_p.parent.parent)

    for root in search_roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*.gguf")):
            if p.is_file() and _is_primary_model(p):
                _add(p)
    return found
