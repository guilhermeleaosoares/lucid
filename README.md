<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/lucid_wordmark_dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/lucid_wordmark_light.svg">
    <img alt="Lucid" src="docs/assets/lucid_wordmark_light.svg" width="320">
  </picture>
</p>

<p align="center">
  <strong>Local self-improving CLI coding agent for consumer GPUs.</strong><br>
  Fast in-context working memory while you work (<strong>Wake</strong>) &middot; verified LoRA weight consolidation while idle (<strong>Sleep</strong>) &middot; progressive Skills &amp; hot-reloading MCP tools.
</p>

<p align="center">
  <a href="https://guilhermeleaosoares.github.io/lucid/"><img alt="Website" src="https://img.shields.io/badge/website-guilhermeleaosoares.github.io%2Flucid-00B4E6.svg?style=flat-square"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-1652F0.svg?style=flat-square"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-0A8FF5.svg?style=flat-square">
  <img alt="Inference: llama.cpp" src="https://img.shields.io/badge/inference-llama.cpp-00C6F0.svg?style=flat-square">
  <img alt="UI: Textual" src="https://img.shields.io/badge/TUI-Textual%20(keyboard--only)-141A24.svg?style=flat-square">
</p>

---

## Why Lucid

Local coding agents usually hit two walls: small models forget your project conventions across sessions, and stuffing giant rule files into context degrades reasoning.

Lucid splits learning into two speeds — inspired by biological memory consolidation:

1. **Wake (Fast Learning):** Every session, tool call, error recovery, and fork is recorded in SQLite (WAL + FTS5). Recovery lessons are injected just-in-time (up to 3 short hints) at the end of context, while 75% auto-compaction keeps long autonomous builds sharp inside a 32K window.
2. **Sleep (`/dream`, Slow Consolidation):** Verified trajectories and failure-to-fix pairs are curated into SFT + DPO datasets with a replay buffer, fine-tuned via an isolated 4-bit NF4 QLoRA worker (freeing 100% of CUDA VRAM on exit), exported automatically to a GGUF LoRA, and tested behind a **No-Memory Recall Gate**. New adapter versions are promoted (and consolidated working memories pruned) **only** if they pass without regressing anchor cases.

```mermaid
flowchart LR
    U[User Task] --> W[Wake Harness<br/>Tools · Skills · MCP · 75% Auto-Compact]
    W <--> L[llama-server<br/>GGUF + Active LoRA]
    W --> DB[(SQLite WAL + FTS5<br/>Sessions · Turns · Memories)]
    DB --> C[Sleep Curator<br/>SFT + DPO + Replay Buffer]
    C --> T[Isolated 4-bit QLoRA Worker<br/>TF32 · SDPA · Auto PEFT→GGUF]
    T --> G{No-Memory<br/>Recall Gate}
    G -- Pass --> P[Promote Adapter vN<br/>Prune Working Memories]
    G -- Regress --> R[Reject & Keep Prior Adapter]
    P --> L
```

---

## Interface

A keyboard-only **Textual** interface with automatic light/dark terminal theme matching (tested on Windows Terminal and macOS).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/01_entry_dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/01_entry_light.png">
    <img alt="Lucid Entry Screen" src="docs/assets/01_entry_light.png" width="49%">
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/03_wake_dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/03_wake_light.png">
    <img alt="Lucid Wake Screen" src="docs/assets/03_wake_light.png" width="49%">
  </picture>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/07_dream_dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/07_dream_light.png">
    <img alt="Lucid Dream Consolidation Chamber" src="docs/assets/07_dream_light.png" width="82%">
  </picture>
</p>

---

## Key Features

- **Autonomous Wake Harness**
  - Unlimited steps with stuck-loop abort and `Esc` cooperative cancellation.
  - True **75% auto-compaction** (`compact_threshold = 0.75`) plus manual `/compact` checkpoint folding.
  - Jailed workspace tools (`read_lines`, `write_file`, `patch_file`, `run_cmd`, `search`) with `.py` syntax validation, binary-write guard, and deterministic HTML/CSS/JS asset, DOM ID, `<canvas>`, and unloaded-module checks.
  - Checklist-first, file-grounded QA review pass for greenfield projects.
  - Isolated `/btw` side-chat (`Ctrl+B`), `/fork` session branching, and strictly read-only `/subagent` delegation.
  - Streaming SSE completion with free-VRAM-aware `llama-server` offloading and automatic reload if the model offloads or resets between prompts.
- **Verified Sleep Consolidation (`/dream`)**
  - 3-stage trajectory curator (deterministic triage, turn-ID-grounded curation, replay-buffer mixing).
  - Isolated subprocess 4-bit NF4 QLoRA (`transformers` + `peft` + `trl` + `bitsandbytes`, Ampere TF32 + PyTorch SDPA, automatic `unsloth` acceleration when available).
  - Built-in PEFT → GGUF LoRA exporter (`adapter.gguf`) wired automatically into `llama-server --lora`.
  - Switch freely between Base and any Recall-Gate-validated adapter version (`v1`, `v2`, …) in `/models`.
- **Progressive-Disclosure Skills (`SKILL.md`)**
  - Discovers workspace (`.lucid/skills/`), global (`~/.lucid/skills/`), and built-in skills.
  - System prompt only carries a 1-line index; full instructions load strictly on demand via `load_skill(name)`.
  - Ships with built-in **`skill-creator`** (proactively codify reusable workflows), **`skill-installer`** (only loaded when asked to install a skill), and **`mcp-installer`** (only loaded when asked to set up an MCP).
- **Zero-Dependency MCP Client (`.lucid/mcp.json`)**
  - Stdlib JSON-RPC 2.0 client supporting both **stdio** (`command` + `args` + `env`) and **Streamable HTTP** (`url` + `headers`) servers.
  - `${ENV_VAR}` expansion keeps secrets out of JSON configs.
  - **Mid-session hot reload:** when you or the agent adds an MCP server, its `mcp__<server>__<tool>` tools become callable on the very next turn.

---

## Quickstart

### 1. Install

```bash
git clone https://github.com/guilhermeleaosoares/lucid.git
cd lucid
python -m venv .venv
# Windows (PowerShell): .\.venv\Scripts\Activate.ps1
# macOS / Linux:        source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Try Immediately (No GPU or Model Required)

```bash
lucid --demo
```

1. Type a task on the **Entry** screen and press `Enter`.
2. In **Wake**, try `Ctrl+B` (side-chat), `/fork <title>`, `/subagent <task>`, `/models`, `/skills`, `/mcp`, `/accept`, and `/sessions`.
3. Open `/dream` and press `r` to watch the live Braille loss oscilloscope, LoRA rank grid, and Recall Gate.

### 3. Real Local GPU Setup (e.g. RTX 3070 8 GB VRAM)

1. Install a recent CUDA/Metal [`llama.cpp`](https://github.com/ggml-org/llama.cpp/releases) release (`llama-server` on `PATH` or set `model.server_binary` in `lucid.toml`).
2. Copy the example config:
   ```bash
   cp lucid.example.toml lucid.toml
   ```
3. Download a GGUF model into `models/` and point `model.gguf_path` at it:
   - **High-capability Wake coding (8 GB VRAM + 32 GB RAM):** [`unsloth/Qwen4-35B-A3B-GGUF`](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) (`UD-IQ4_XS` — Lucid automatically enables dynamic free-VRAM `-ncmoe`/`-cmoe`, CPU/SSD PLE offload, and built-in MTP-3 speculative decoding; measured **~20–22 tok/s** at 32K context on an RTX 3070 + Ryzen 5800X).
   - **Full local Wake + `/dream` QLoRA on 8 GB VRAM:** [`Qwen3-4B-Instruct-2507`](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) (`Q4_K_M`) or an ≤8B dense model.
4. *(Optional, for real `/dream` QLoRA training)* Install training extras with a CUDA PyTorch wheel:
   ```bash
   pip install -e ".[train]"
   ```
5. Launch Lucid:
   ```bash
   lucid
   ```

---

## Skills & MCP Usage

### Skills

```bash
lucid skills list
lucid skills install "https://github.com/<owner>/<repo>/tree/main/skills/<name>"
lucid skills install ./path/to/my-skill --global
lucid skills remove my-skill
```

Or simply ask Lucid in chat: *"Install this skill: `<url>`"* — it will load `skill-installer` on demand and verify the installation.

### MCP Servers

Add any stdio or Streamable HTTP MCP server (use `--` before arguments starting with `-`):

```bash
# Example: GitHub MCP (global, reads token from environment at runtime)
lucid mcp add github --global --command npx \
  --env 'GITHUB_PERSONAL_ACCESS_TOKEN=${GITHUB_PERSONAL_ACCESS_TOKEN}' \
  -- -y @modelcontextprotocol/server-github

# Verify handshake & list discovered tools
lucid mcp test github
lucid mcp list
```

> **Security:** Never hardcode tokens into `.lucid/mcp.json`. Export `GITHUB_PERSONAL_ACCESS_TOKEN` in your shell and reference `${GITHUB_PERSONAL_ACCESS_TOKEN}` in `mcp.json`.

---

## CLI & Keyboard Reference

### Headless CLI

| Command | Purpose |
| :--- | :--- |
| `lucid` | Launch the interactive Textual TUI (`--demo` for mock mode) |
| `lucid run "<prompt>" --plain [--verifier "<cmd>"] [--accept]` | Run a single autonomous Wake task |
| `lucid dream [--plain]` | Run a Sleep consolidation + Recall Gate cycle |
| `lucid eval [--adapter-id ID]` | Run the no-memory Recall Gate |
| `lucid status` | Show workspace, active adapter, memories, and GPU VRAM |
| `lucid memory list \| add "<lesson>"` | Inspect or seed working memories |
| `lucid skills list \| install \| remove` | Manage progressive `SKILL.md` skills |
| `lucid mcp list \| add \| remove \| test` | Manage and test stdio / HTTP MCP servers |

### TUI Shortcuts & Slash Commands

- **Shortcuts:** `Ctrl+M` models/adapters/effort · `Ctrl+B` side-chat · `Ctrl+S` sessions · `Ctrl+D` dream · `Esc` cancel busy turn / dismiss · `Ctrl+Q` quit
- **Slash commands:** `/models`, `/effort low|medium|high`, `/compact`, `/btw`, `/fork`, `/subagent`, `/skills`, `/mcp`, `/accept`, `/reject`, `/sessions`, `/dream`, `/theme auto|light|dark`, `/delete`, `/clear`

---

## Development & Tests

```bash
pytest -q
```

### Project Layout

```text
src/lucid/
├── config.py          # Typed TOML config loader & boundary validation
├── db.py              # Thread-safe SQLite store (WAL, FKs, FTS5, fork lineage)
├── context.py         # Token-budget assembler, JIT hints, 75% auto-compaction
├── tools.py           # Jailed workspace tools with syntax & binary guards
├── skills.py          # Progressive-disclosure SKILL.md registry & installer
├── mcp.py             # Stdlib stdio/HTTP JSON-RPC 2.0 MCP client with hot reload
├── inference.py       # llama-server lifecycle, VRAM-aware offload, SSE streaming
├── harness.py         # Wake loop, QA review, /btw, /fork, read-only subagents
├── curate.py          # 3-stage trajectory curation (SFT + DPO + replay buffer)
├── trainer.py         # Isolated subprocess 4-bit QLoRA worker (TF32 + SDPA)
├── lora_export.py     # Built-in PEFT safetensors -> GGUF LoRA exporter
├── eval_gate.py       # Isolated no-memory Recall Gate & regression rollback
├── sleep.py           # End-to-end Dream orchestrator
├── builtin_skills/    # skill-creator, skill-installer, mcp-installer
└── ui/                # Keyboard-only Textual TUI (Entry, Wake, Sessions, Models, Dream)
examples/
└── dream_lab/         # Self-contained ledger benchmark for testing Wake -> Dream
tests/                 # Unit, TUI, and live stdio MCP integration test suite
```

---

## License

Released under the [MIT License](LICENSE).
