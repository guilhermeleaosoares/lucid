"""Typed TOML configuration loader with boundary validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class PathsConfig:
    data_dir: str = ".lucid"
    default_domain: str = "coding"


VALID_EFFORTS = ("low", "medium", "high")

EFFORT_PRESETS: dict[str, dict[str, float | int | str]] = {
    "low": {"max_tokens": 2048, "temperature": 0.1, "hint": "Keep reasoning brief and direct."},
    "medium": {"max_tokens": 4096, "temperature": 0.2, "hint": "Reason step by step before acting."},
    "high": {"max_tokens": 6144, "temperature": 0.3, "hint": "Think carefully through edge cases before acting."},
}


@dataclass(frozen=True)
class ModelConfig:
    base_name: str = "Qwen3-4B-Instruct-2507"
    hf_model_id: str = "Qwen/Qwen3-4B-Instruct-2507"
    gguf_path: str = ""
    server_binary: str = "llama-server"
    host: str = "127.0.0.1"
    port: int = 8089
    context_size: int = 32768
    kv_cache_type: str = "q8_0"
    gpu_layers: int = -1
    auto_fit: bool = True
    fit_target_mib: int = 384
    threads: int = 0
    extra_args: tuple[str, ...] = ()
    request_timeout_sec: int = 300
    effort: str = "medium"


@dataclass(frozen=True)
class ContextConfig:
    active_budget_tokens: int = 24000
    system_budget_tokens: int = 1400
    memory_budget_tokens: int = 150
    max_active_memories: int = 3
    raw_turns_kept: int = 3
    compact_threshold: float = 0.75
    tool_output_max_lines: int = 25
    subagent_max_steps: int = 6
    subagent_summary_max_tokens: int = 300


@dataclass(frozen=True)
class ToolsConfig:
    command_timeout_sec: int = 30
    max_output_bytes: int = 65536
    denied_paths: tuple[str, ...] = (".env", ".env.*", ".git/config", "*.pem", "*.key")


@dataclass(frozen=True)
class SleepConfig:
    auto_dream: bool = False
    idle_minutes: int = 20
    min_episodes: int = 10
    lora_r: int = 16
    lora_alpha: int = 32
    learning_rate: float = 1.5e-4
    epochs: int = 3
    max_seq_length: int = 2048
    replay_ratio: float = 0.2
    convert_lora_script: str = ""


@dataclass(frozen=True)
class LucidConfig:
    workspace: Path
    paths: PathsConfig = field(default_factory=PathsConfig)
    model: ModelConfig = field(default_factory=ModelConfig)
    context: ContextConfig = field(default_factory=ContextConfig)
    tools: ToolsConfig = field(default_factory=ToolsConfig)
    sleep: SleepConfig = field(default_factory=SleepConfig)

    @property
    def data_root(self) -> Path:
        p = Path(self.paths.data_dir)
        return p if p.is_absolute() else (self.workspace / p)

    @property
    def db_path(self) -> Path:
        return self.data_root / "lucid.db"

    @property
    def adapters_dir(self) -> Path:
        return self.data_root / "adapters"

    @property
    def lock_path(self) -> Path:
        return self.data_root / "gpu.lock"


def _validate(cfg: LucidConfig) -> None:
    if not (1 <= cfg.model.port <= 65535):
        raise ValueError(f"model.port out of range: {cfg.model.port}")
    if cfg.model.effort not in VALID_EFFORTS:
        raise ValueError(f"model.effort must be one of {VALID_EFFORTS}, got {cfg.model.effort!r}")
    if cfg.context.active_budget_tokens < 1024:
        raise ValueError("context.active_budget_tokens must be >= 1024")
    if cfg.context.system_budget_tokens + cfg.context.memory_budget_tokens >= cfg.context.active_budget_tokens:
        raise ValueError("system + memory token budgets must leave room for conversation turns")
    if not (0.5 <= cfg.context.compact_threshold <= 0.95):
        raise ValueError("context.compact_threshold must be in [0.5, 0.95]")
    if cfg.tools.command_timeout_sec <= 0 or cfg.tools.max_output_bytes <= 0:
        raise ValueError("tools timeout and max_output_bytes must be positive")
    if not (0.0 <= cfg.sleep.replay_ratio < 0.8):
        raise ValueError("sleep.replay_ratio must be in [0.0, 0.8)")
    if cfg.sleep.lora_r <= 0 or cfg.sleep.max_seq_length < 256:
        raise ValueError("invalid sleep LoRA rank or max_seq_length")


def load_config(workspace: Path | str | None = None, config_path: Path | str | None = None) -> LucidConfig:
    ws = Path(workspace).resolve() if workspace is not None else Path.cwd().resolve()
    toml_file = Path(config_path) if config_path is not None else (ws / "lucid.toml")
    raw: dict = {}
    if toml_file.is_file():
        raw = tomllib.loads(toml_file.read_text(encoding="utf-8"))

    model_raw = dict(raw.get("model", {}))
    if "extra_args" in model_raw:
        model_raw["extra_args"] = tuple(str(x) for x in model_raw["extra_args"])

    tools_raw = dict(raw.get("tools", {}))
    if "denied_paths" in tools_raw:
        tools_raw["denied_paths"] = tuple(tools_raw["denied_paths"])

    cfg = LucidConfig(
        workspace=ws,
        paths=PathsConfig(**raw.get("paths", {})),
        model=ModelConfig(**model_raw),
        context=ContextConfig(**raw.get("context", {})),
        tools=ToolsConfig(**tools_raw),
        sleep=SleepConfig(**raw.get("sleep", {})),
    )
    _validate(cfg)
    return cfg
