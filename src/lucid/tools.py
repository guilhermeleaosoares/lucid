"""Minimal 4-tool surface with workspace jail, atomic patching, and deterministic truncation."""

from __future__ import annotations

from fnmatch import fnmatch
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

from lucid.config import ToolsConfig
from lucid.contracts import ToolResult


class WorkspaceBoundaryError(PermissionError):
    """Raised when a tool path escapes the workspace or hits a denied secret pattern."""


def truncate_output(text: str, max_lines: int = 25, log_ref: str = "") -> str:
    """Keep error lines and tail within max_lines so raw logs never blow 6K context."""
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    error_re = re.compile(r"(error|exception|traceback|failed|assert)", re.IGNORECASE)
    head_budget = max(3, max_lines // 3)
    tail_budget = max_lines - head_budget - 1

    picked_head: list[str] = []
    for line in lines[:-tail_budget]:
        if error_re.search(line):
            picked_head.append(line)
            if len(picked_head) >= head_budget:
                break
    if not picked_head:
        picked_head = lines[:head_budget]

    tail = lines[-tail_budget:]
    omitted = len(lines) - len(picked_head) - len(tail)
    marker = f"[... {omitted} lines omitted{f' | {log_ref}' if log_ref else ''} ...]"
    return "\n".join([*picked_head, marker, *tail])


class WorkspaceTools:
    """Jailed 5-tool execution layer: read_lines, write_file, patch_file, run_cmd, search."""

    READ_ONLY_TOOLS = frozenset({"read_lines", "search"})
    ALL_TOOLS = frozenset({"read_lines", "write_file", "patch_file", "run_cmd", "search"})
    _BINARY_EXTS = frozenset(
        {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".wav", ".mp3", ".ogg", ".zip", ".pdf", ".gguf"}
    )

    def __init__(
        self,
        workspace: Path,
        config: ToolsConfig | None = None,
        max_output_lines: int = 25,
    ) -> None:
        self.workspace = workspace.resolve()
        self.config = config or ToolsConfig()
        self.max_output_lines = max_output_lines

    def resolve_safe_path(self, rel_or_abs: str) -> Path:
        raw = Path(rel_or_abs)
        candidate = (raw if raw.is_absolute() else (self.workspace / raw)).resolve()
        if not candidate.is_relative_to(self.workspace):
            raise WorkspaceBoundaryError(f"Path escapes workspace root: {rel_or_abs}")
        rel_posix = candidate.relative_to(self.workspace).as_posix()
        name = candidate.name
        for pat in self.config.denied_paths:
            if fnmatch(rel_posix, pat) or fnmatch(name, pat):
                raise WorkspaceBoundaryError(f"Access denied by policy ({pat}): {rel_posix}")
        return candidate

    def schemas(self, *, read_only: bool = False) -> list[dict[str, Any]]:
        """Compact tool definitions kept under ~350 tokens total."""
        defs = [
            {
                "name": "read_lines",
                "desc": "Read line range from a workspace file (max 120 lines).",
                "args": {"path": "str", "start": "int=1", "end": "int=80"},
            },
            {
                "name": "search",
                "desc": "Regex search across workspace files (max 25 matches).",
                "args": {"pattern": "str", "glob": "str='*'"},
            },
        ]
        if not read_only:
            defs.extend(
                [
                    {
                        "name": "write_file",
                        "desc": "Create or overwrite a workspace file atomically.",
                        "args": {"path": "str", "content": "str"},
                    },
                    {
                        "name": "patch_file",
                        "desc": "Replace exact target lines in an existing file atomically.",
                        "args": {"path": "str", "target": "str", "replacement": "str"},
                    },
                    {
                        "name": "run_cmd",
                        "desc": "Run a shell command inside workspace with timeout.",
                        "args": {"command": "str"},
                    },
                ]
            )
        return defs

    def execute(self, name: str, args: dict[str, Any], *, read_only: bool = False) -> ToolResult:
        allowed = self.READ_ONLY_TOOLS if read_only else self.ALL_TOOLS
        if name not in allowed:
            msg = f"Tool '{name}' is not allowed in this mode."
            return ToolResult(tool_name=name, ok=False, raw_output=msg, shown_output=msg, error=msg)
        try:
            if name == "read_lines":
                return self._read_lines(args)
            if name == "write_file":
                return self._write_file(args)
            if name == "patch_file":
                return self._patch_file(args)
            if name == "run_cmd":
                return self._run_cmd(args)
            if name == "search":
                return self._search(args)
        except WorkspaceBoundaryError as exc:
            msg = f"Blocked: {exc}"
            return ToolResult(tool_name=name, ok=False, raw_output=msg, shown_output=msg, error=str(exc))
        except Exception as exc:
            msg = f"Tool error ({name}): {exc}"
            return ToolResult(tool_name=name, ok=False, raw_output=msg, shown_output=msg, error=str(exc))
        msg = f"Unknown tool: {name}"
        return ToolResult(tool_name=name, ok=False, raw_output=msg, shown_output=msg, error=msg)

    def _read_lines(self, args: dict[str, Any]) -> ToolResult:
        path = self.resolve_safe_path(str(args.get("path", "")))
        if not path.is_file():
            msg = f"File not found: {path.relative_to(self.workspace).as_posix()}"
            return ToolResult(tool_name="read_lines", ok=False, raw_output=msg, shown_output=msg, error=msg)
        start = max(1, int(args.get("start", 1)))
        end = min(start + 119, max(start, int(args.get("end", start + 79))))
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        sliced = lines[start - 1 : end]
        numbered = [f"{i}: {line}" for i, line in enumerate(sliced, start=start)]
        header = f"{path.relative_to(self.workspace).as_posix()} (lines {start}-{min(end, total)} of {total})"
        raw = "\n".join([header, *numbered])
        # read_lines already enforces a <=120 line slice; never drop source lines with error-biased log truncation.
        return ToolResult(tool_name="read_lines", ok=True, raw_output=raw, shown_output=raw)

    def _write_file(self, args: dict[str, Any]) -> ToolResult:
        path = self.resolve_safe_path(str(args.get("path", "")))
        if path.suffix.lower() in self._BINARY_EXTS:
            msg = (
                f"write_file only writes text files, not binary '{path.suffix}' files. "
                "Create graphics procedurally in code (e.g. .svg files, HTML5 Canvas pixel-art sprite arrays/drawing functions, or a generator script)."
            )
            return ToolResult(tool_name="write_file", ok=False, raw_output=msg, shown_output=msg, error=msg)
        content = str(args.get("content", ""))
        if path.suffix.lower() == ".py":
            err = self._check_python_syntax(path.name, content)
            if err is not None:
                return ToolResult(tool_name="write_file", ok=False, raw_output=err, shown_output=err, error=err)
        existed = path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._atomic_write(path, content)
        rel = path.relative_to(self.workspace).as_posix()
        verb = "Wrote" if existed else "Created"
        msg = f"{verb} {rel} ({len(content.splitlines())} lines)"
        return ToolResult(tool_name="write_file", ok=True, raw_output=msg, shown_output=msg)

    def _patch_file(self, args: dict[str, Any]) -> ToolResult:
        path = self.resolve_safe_path(str(args.get("path", "")))
        target = str(args.get("target", ""))
        replacement = str(args.get("replacement", ""))
        if not path.exists():
            if target:
                msg = f"Cannot patch missing file with non-empty target: {path.name}"
                return ToolResult(tool_name="patch_file", ok=False, raw_output=msg, shown_output=msg, error=msg)
            if path.suffix.lower() == ".py":
                err = self._check_python_syntax(path.name, replacement)
                if err is not None:
                    return ToolResult(tool_name="patch_file", ok=False, raw_output=err, shown_output=err, error=err)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._atomic_write(path, replacement)
            rel = path.relative_to(self.workspace).as_posix()
            msg = f"Created {rel} ({len(replacement.splitlines())} lines)"
            return ToolResult(tool_name="patch_file", ok=True, raw_output=msg, shown_output=msg)

        original = path.read_text(encoding="utf-8")
        if not target:
            msg = "Target must be non-empty when patching an existing file."
            return ToolResult(tool_name="patch_file", ok=False, raw_output=msg, shown_output=msg, error=msg)
        norm_orig = original.replace("\r\n", "\n")
        norm_target = target.replace("\r\n", "\n")
        norm_repl = replacement.replace("\r\n", "\n")
        count = norm_orig.count(norm_target)
        if count == 0:
            rel = path.relative_to(self.workspace).as_posix()
            hint = self._mismatch_hint(norm_orig, norm_target)
            rewrite_tip = " Or call write_file to rewrite this file cleanly." if norm_orig.count("\n") <= 250 else ""
            msg = f"Target text not found in {rel}. {hint}{rewrite_tip}"
            return ToolResult(tool_name="patch_file", ok=False, raw_output=msg, shown_output=msg, error=msg)
        if count > 1:
            msg = f"Target text matched {count} times in {path.name}; provide more surrounding lines."
            return ToolResult(tool_name="patch_file", ok=False, raw_output=msg, shown_output=msg, error=msg)
        updated = norm_orig.replace(norm_target, norm_repl, 1)
        if "\r\n" in original:
            updated = updated.replace("\n", "\r\n")
        if path.suffix.lower() == ".py":
            err = self._check_python_syntax(path.name, updated)
            if err is not None:
                return ToolResult(tool_name="patch_file", ok=False, raw_output=err, shown_output=err, error=err)
        self._atomic_write(path, updated)
        rel = path.relative_to(self.workspace).as_posix()
        msg = f"Patched {rel} (-{len(target.splitlines())} / +{len(replacement.splitlines())} lines)"
        return ToolResult(tool_name="patch_file", ok=True, raw_output=msg, shown_output=msg)

    def _run_cmd(self, args: dict[str, Any]) -> ToolResult:
        command = str(args.get("command", "")).strip()
        if not command:
            msg = "Command cannot be empty."
            return ToolResult(tool_name="run_cmd", ok=False, raw_output=msg, shown_output=msg, error=msg)
        try:
            env = os.environ.copy()
            py_bin = str(Path(sys.executable).parent)
            cur_path = env.get("PATH", "")
            if py_bin.lower() not in [p.strip().lower() for p in cur_path.split(os.pathsep) if p.strip()]:
                env["PATH"] = f"{py_bin}{os.pathsep}{cur_path}" if cur_path else py_bin
            else:
                env["PATH"] = f"{py_bin}{os.pathsep}{cur_path}"
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(self.workspace),
                env=env,
                capture_output=True,
                timeout=self.config.command_timeout_sec,
                stdin=subprocess.DEVNULL,
                check=False,
            )
        except subprocess.TimeoutExpired:
            msg = f"Command timed out after {self.config.command_timeout_sec}s: {command}"
            return ToolResult(tool_name="run_cmd", ok=False, raw_output=msg, shown_output=msg, exit_code=-1, error=msg)

        cap = self.config.max_output_bytes
        stdout = proc.stdout[:cap].decode("utf-8", errors="replace")
        stderr = proc.stderr[:cap].decode("utf-8", errors="replace")
        combined = f"exit_code: {proc.returncode}\n" + "\n".join(p for p in (stdout, stderr) if p)
        shown = truncate_output(combined, max_lines=self.max_output_lines)
        return ToolResult(
            tool_name="run_cmd",
            ok=(proc.returncode == 0),
            raw_output=combined,
            shown_output=shown,
            exit_code=proc.returncode,
            error=None if proc.returncode == 0 else f"exit code {proc.returncode}",
        )

    def _search(self, args: dict[str, Any]) -> ToolResult:
        pattern = str(args.get("pattern", "")).strip()
        file_glob = str(args.get("glob", "*") or "*").replace("\\", "/")
        if not pattern:
            msg = "Search pattern cannot be empty."
            return ToolResult(tool_name="search", ok=False, raw_output=msg, shown_output=msg, error=msg)
        regex = re.compile(pattern)
        matches: list[str] = []
        skip_dirs = {".git", ".lucid", "__pycache__", ".venv", "node_modules", ".pytest_cache"}
        for root, dirs, files in os.walk(self.workspace):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fname in files:
                full = Path(root) / fname
                try:
                    safe = self.resolve_safe_path(str(full))
                except WorkspaceBoundaryError:
                    continue
                rel = safe.relative_to(self.workspace).as_posix()
                if not (fnmatch(fname, file_glob) or fnmatch(rel, file_glob)):
                    continue
                try:
                    text = safe.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for idx, line in enumerate(text.splitlines(), start=1):
                    if regex.search(line):
                        matches.append(f"{rel}:{idx}: {line.strip()[:120]}")
                        if len(matches) >= 25:
                            break
                if len(matches) >= 25:
                    break
            if len(matches) >= 25:
                break
        raw = "\n".join(matches) if matches else f"No matches for /{pattern}/"
        return ToolResult(tool_name="search", ok=True, raw_output=raw, shown_output=raw)

    @staticmethod
    def _mismatch_hint(original: str, target: str) -> str:
        first_line = next((ln.strip() for ln in target.splitlines() if ln.strip()), "")
        if first_line:
            lines = original.splitlines()
            for idx, ln in enumerate(lines):
                if first_line in ln:
                    snippet = "\n".join(f"{i}: {lines[i - 1]}" for i in range(idx + 1, min(len(lines), idx + 4) + 1))
                    return f"Closest lines starting at line {idx + 1} (copy exact quotes/indentation):\n{snippet}"
        return "Use read_lines to copy exact lines before patching."

    @staticmethod
    def _check_python_syntax(name: str, source: str) -> str | None:
        try:
            compile(source, name, "exec")
        except SyntaxError as exc:
            line_info = f" line {exc.lineno}" if exc.lineno else ""
            return f"Patch rejected: Python SyntaxError in {name}{line_info}: {exc.msg}."
        return None

    @staticmethod
    def _atomic_write(path: Path, content: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".lucid_tmp_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                fh.write(content)
            os.replace(tmp, path)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
