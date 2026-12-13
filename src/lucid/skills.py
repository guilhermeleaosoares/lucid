"""Progressive-disclosure SKILL.md registry with workspace, global, and built-in discovery."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import urllib.request

from lucid.context import trim_to_tokens

_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_GH_TREE_RE = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/tree/([^/]+)/(.+?)/?$")
_GH_BLOB_RE = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+?)/?$")


@dataclass(frozen=True)
class SkillInfo:
    name: str
    description: str
    path: Path
    scope: str  # "workspace" | "global" | "builtin"


def validate_skill_name(name: str) -> str:
    norm = name.strip().lower()
    if not _SKILL_NAME_RE.match(norm):
        raise ValueError(
            f"Invalid skill name '{name}': use lowercase letters, digits, '-' or '_' (max 64 chars)."
        )
    return norm


def parse_skill_markdown(text: str, *, fallback_name: str = "") -> tuple[str, str, str]:
    """Parse YAML frontmatter (name, description) and markdown body from SKILL.md."""
    cleaned = text.lstrip("\ufeff")
    meta: dict[str, str] = {}
    body = cleaned

    if cleaned.startswith("---"):
        lines = cleaned.splitlines()
        end_idx: int | None = None
        for idx in range(1, min(len(lines), 40)):
            if lines[idx].strip() == "---":
                end_idx = idx
                break
        if end_idx is not None:
            for raw in lines[1:end_idx]:
                if ":" not in raw:
                    continue
                k, _, v = raw.partition(":")
                key = k.strip().lower()
                val = v.strip().strip('"').strip("'")
                if key in ("name", "description") and val:
                    meta[key] = val
            body = "\n".join(lines[end_idx + 1 :]).strip()

    name = meta.get("name") or fallback_name
    desc = meta.get("description") or ""
    if not desc:
        for ln in body.splitlines():
            s = ln.strip().lstrip("#").strip()
            if s:
                desc = s[:140]
                break
    return name.strip().lower(), desc.strip(), body


def _resolve_raw_skill_url(url: str) -> str:
    m_tree = _GH_TREE_RE.match(url.strip())
    if m_tree:
        owner, repo, branch, subpath = m_tree.groups()
        tail = subpath if subpath.lower().endswith("skill.md") else f"{subpath.rstrip('/')}/SKILL.md"
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{tail}"
    m_blob = _GH_BLOB_RE.match(url.strip())
    if m_blob:
        owner, repo, branch, subpath = m_blob.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{subpath}"
    return url.strip()


class SkillRegistry:
    """Discovers SKILL.md entries lazily and exposes only compact metadata until load_skill() is called."""

    def __init__(
        self,
        workspace: Path,
        *,
        global_dir: Path | None = None,
        builtin_dir: Path | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.workspace_dir = self.workspace / ".lucid" / "skills"
        override = os.environ.get("LUCID_GLOBAL_DIR", "").strip()
        default_global = (Path(override).expanduser() / "skills") if override else (Path.home() / ".lucid" / "skills")
        self.global_dir = (global_dir if global_dir is not None else default_global).resolve()
        self.builtin_dir = (
            builtin_dir if builtin_dir is not None else (Path(__file__).resolve().parent / "builtin_skills")
        )

    def list_skills(self) -> list[SkillInfo]:
        """Discover all skills; precedence is workspace > global > builtin."""
        by_name: dict[str, SkillInfo] = {}
        roots = (
            ("builtin", self.builtin_dir),
            ("global", self.global_dir),
            ("workspace", self.workspace_dir),
        )
        for scope, root in roots:
            if not root.is_dir():
                continue
            for skill_file in sorted(root.glob("*/SKILL.md")):
                if not skill_file.is_file():
                    continue
                try:
                    raw = skill_file.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                folder = skill_file.parent.name.lower()
                name, desc, _ = parse_skill_markdown(raw, fallback_name=folder)
                if not name or not _SKILL_NAME_RE.match(name):
                    continue
                by_name[name] = SkillInfo(
                    name=name,
                    description=(desc or "No description.")[:160],
                    path=skill_file,
                    scope=scope,
                )
        return sorted(by_name.values(), key=lambda s: (0 if s.scope == "workspace" else (1 if s.scope == "global" else 2), s.name))

    def get(self, name: str) -> SkillInfo | None:
        norm = name.strip().lower()
        for info in self.list_skills():
            if info.name == norm:
                return info
        return None

    def catalog_prompt(self, *, max_items: int = 24) -> str:
        """Compact 1-line-per-skill index for the system prompt (bodies stay unloaded until requested)."""
        skills = self.list_skills()[:max_items]
        if not skills:
            return ""
        lines = [
            "Skills (call load_skill(name) only when relevant: only load skill-installer when asked to install/fetch a skill, "
            "only load mcp-installer when asked to install/set up an MCP; you may call skill-creator whenever you want to codify a reusable workflow into a skill):"
        ]
        for s in skills:
            lines.append(f"- {s.name}: {s.description}")
        return "\n".join(lines)

    def load_skill(self, name: str, *, max_tokens: int = 2000) -> str:
        """Load the full SKILL.md instructions for an exact skill name."""
        norm = validate_skill_name(name)
        info = self.get(norm)
        if info is None:
            avail = ", ".join(s.name for s in self.list_skills()) or "none"
            raise FileNotFoundError(f"Skill '{norm}' not found. Available skills: {avail}")
        raw = info.path.read_text(encoding="utf-8", errors="replace")
        _, desc, body = parse_skill_markdown(raw, fallback_name=info.name)
        header = f"# Skill: {info.name} ({info.scope})\n{desc}\n\n"
        return trim_to_tokens(header + body, max_tokens)

    def install_skill(
        self,
        source: str,
        *,
        name: str | None = None,
        scope: str = "workspace",
        timeout_sec: float = 20.0,
    ) -> SkillInfo:
        """Install a SKILL.md from a local file/directory or HTTP/GitHub URL."""
        if scope not in ("workspace", "global"):
            raise ValueError(f"Invalid scope '{scope}'; expected 'workspace' or 'global'.")
        src_clean = source.strip()
        if not src_clean:
            raise ValueError("Skill source path or URL cannot be empty.")

        extra_files: Path | None = None
        if src_clean.startswith(("http://", "https://")):
            raw_url = _resolve_raw_skill_url(src_clean)
            req = urllib.request.Request(raw_url, headers={"User-Agent": "lucid-skill-installer"})
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw_text = resp.read(512_000).decode("utf-8", errors="replace")
            fallback = Path(raw_url).parent.name.lower()
        else:
            p = Path(src_clean).expanduser()
            if not p.is_absolute():
                p = (self.workspace / p).resolve()
            if p.is_dir():
                skill_md = p / "SKILL.md"
                if not skill_md.is_file():
                    raise FileNotFoundError(f"No SKILL.md found in directory: {p}")
                raw_text = skill_md.read_text(encoding="utf-8", errors="replace")
                fallback = p.name.lower()
                extra_files = p
            elif p.is_file():
                raw_text = p.read_text(encoding="utf-8", errors="replace")
                fallback = p.parent.name.lower() if p.name.upper() == "SKILL.MD" else p.stem.lower()
            else:
                raise FileNotFoundError(f"Skill source not found: {src_clean}")

        parsed_name, desc, body = parse_skill_markdown(raw_text, fallback_name=fallback)
        if not body.strip():
            raise ValueError("SKILL.md content is empty.")
        final_name = validate_skill_name(name or parsed_name)
        if not desc:
            desc = f"Skill {final_name}"

        target_root = self.workspace_dir if scope == "workspace" else self.global_dir
        target_dir = target_root / final_name
        target_dir.mkdir(parents=True, exist_ok=True)
        if extra_files is not None and extra_files.resolve() != target_dir.resolve():
            for child in extra_files.iterdir():
                dst = target_dir / child.name
                if child.is_file():
                    shutil.copy2(child, dst)
                elif child.is_dir():
                    shutil.copytree(child, dst, dirs_exist_ok=True)
        target_file = target_dir / "SKILL.md"
        # Ensure frontmatter has canonical name & description if source omitted them.
        if not raw_text.lstrip("\ufeff").startswith("---"):
            raw_text = f"---\nname: {final_name}\ndescription: {desc}\n---\n\n{body}\n"
        target_file.write_text(raw_text, encoding="utf-8")
        return SkillInfo(name=final_name, description=desc[:160], path=target_file, scope=scope)

    def remove_skill(self, name: str, *, scope: str = "workspace") -> bool:
        """Delete a workspace or global skill directory. Built-in skills cannot be removed."""
        norm = validate_skill_name(name)
        if scope not in ("workspace", "global"):
            raise ValueError("Only 'workspace' or 'global' skills can be removed.")
        target_dir = (self.workspace_dir if scope == "workspace" else self.global_dir) / norm
        if not target_dir.is_dir():
            return False
        shutil.rmtree(target_dir)
        return True
