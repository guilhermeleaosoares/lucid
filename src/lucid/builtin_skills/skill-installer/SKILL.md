---
name: skill-installer
description: Install, fetch, or author a SKILL.md skill into Lucid. Load ONLY when asked to install, load, or create a skill.
---

# Installing or Creating Lucid Skills

Use this procedure whenever the user asks to install, import, load, or author a skill.

## Skill locations (workspace overrides global overrides built-in)
- Workspace skill (project-local): `.lucid/skills/<skill-name>/SKILL.md`
- Global skill (all workspaces): `~/.lucid/skills/<skill-name>/SKILL.md`
- Skill names must be lowercase letters, digits, hyphens, or underscores (`^[a-z0-9][a-z0-9_-]{0,63}$`).

## Option A: Install from a URL or local path
Run via `run_cmd`:
- Workspace install: `lucid skills install "<github-or-raw-url-or-local-path>"`
- Global install: `lucid skills install "<url-or-path>" --global`
- Optional rename: add `--name <skill-name>`

GitHub `tree/` and `blob/` URLs pointing at a skill folder or `SKILL.md` are automatically converted to `raw.githubusercontent.com`.

## Option B: Author a new skill directly
Create `.lucid/skills/<skill-name>/SKILL.md` using `write_file` with valid YAML frontmatter:

```markdown
---
name: my-skill
description: One-sentence summary of what this skill does and when to load it.
---

# Instructions
Concise, concrete rules and commands the agent should follow when this skill is loaded.
```

## Verify
1. Run `lucid skills list` via `run_cmd` (or call `load_skill(name="<skill-name>")`) to confirm the skill is discovered and readable.
2. Keep descriptions under 140 characters so the always-on skill catalog stays tiny.
