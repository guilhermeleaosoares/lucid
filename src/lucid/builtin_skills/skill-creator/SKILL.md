---
name: skill-creator
description: Author or refine a reusable SKILL.md skill in .lucid/skills/ whenever you spot a repeatable workflow, convention, or verification recipe worth saving.
---

# Creating Reusable Lucid Skills

Call this skill proactively whenever you discover a non-trivial workflow, project convention, build/test recipe, or tool pattern that will save time on future tasks — or when the user asks you to create one.

## When to create a skill (and when not to)
- **Create a skill** for multi-step procedures, project-specific architecture/testing recipes, or tricky toolchain workarounds you expect to reuse across sessions.
- **Do NOT create a skill** for one-off answers, trivial single commands, or short facts that belong in working memory instead.
- Before creating a new skill, check the skill catalog so you update an existing skill instead of creating duplicates.

## File path and naming
- Save workspace skills to `.lucid/skills/<skill-name>/SKILL.md` using `write_file`.
- Use lowercase hyphenated names matching `^[a-z0-9][a-z0-9_-]{0,63}$` (e.g. `browser-qa`, `canvas-game-loop`, `windows-pytest`).

## Required format
```markdown
---
name: <skill-name>
description: <One crisp sentence (<=140 chars) explaining what this skill does and exactly when to load it.>
---

# <Clear Title>

## When to use
- Bullet list of concrete triggers.

## Steps
1. Exact commands, file paths, or patterns to follow.
2. Common pitfalls to avoid.

## Verification
- Exact check proving the task succeeded.
```

## Quality rules
- Keep the `description` crisp and trigger-specific — it is the ONLY line shown in the always-on skill catalog.
- Keep the body dense, actionable, and under ~400 words so loading it stays cheap on context.
- Never hardcode secrets, API keys, or machine-specific credentials.
- After writing `.lucid/skills/<skill-name>/SKILL.md`, verify it by calling `load_skill(name="<skill-name>")`.
