---
name: mcp-installer
description: Install, configure, and verify an MCP server in .lucid/mcp.json. Load ONLY when asked to install or set up an MCP.
---

# Installing and Configuring MCP Servers in Lucid

Use this procedure whenever the user asks to install, configure, or connect an MCP (Model Context Protocol) server.

## Config locations (workspace merges over global)
- Workspace config: `.lucid/mcp.json`
- Global config: `~/.lucid/mcp.json`

Schema:
```json
{
  "mcpServers": {
    "playwright": {
      "command": "npx",
      "args": ["-y", "@playwright/mcp@latest"],
      "env": {},
      "enabled": true
    }
  }
}
```
For Streamable HTTP MCP endpoints, use `"url": "http://..."` (and optional `"headers": {}`) instead of `"command"`.

## Setup steps
1. Check prerequisites via `run_cmd` (e.g., `where npx` / `where uvx` / `python --version`). Never assume a package runner exists without checking.
2. Register the server using either:
   - `run_cmd`: `lucid mcp add <name> --command <bin> -- <arg1> <arg2>` (add `--global` for all workspaces; place `--` before flags like `-y` or `-m`), OR
   - `write_file` on `.lucid/mcp.json` (preserving any existing `mcpServers` entries; use `"${ENV_VAR}"` for any token so secrets stay out of JSON).
3. Security: never hardcode API keys or passwords into workspace `.lucid/mcp.json`; tell the user to set sensitive values via environment variables.
4. Verify connectivity & tool discovery via `run_cmd`:
   - `lucid mcp test <name>`
   Confirm it initializes cleanly and prints the discovered `mcp__<name>__*` tools.
5. Lucid hot-reloads `.lucid/mcp.json` automatically on the next turn — once `lucid mcp test <name>` passes, you can call the new `mcp__<name>__<tool>` tools directly in this session.
