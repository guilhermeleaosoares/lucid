"""Shared data structures, event bus contract, and subsystem protocols."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Callable, Protocol


@dataclass(frozen=True)
class Event:
    stage: str   # wake | curate | distill | train | export | eval | system
    kind: str    # status | token | tool | metric | memory | done | error
    message: str
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_json(self) -> str:
        return json.dumps(
            {
                "stage": self.stage,
                "kind": self.kind,
                "message": self.message,
                "data": self.data,
                "timestamp": self.timestamp,
            },
            ensure_ascii=False,
        )


EventSink = Callable[[Event], None]


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    tool_name: str
    ok: bool
    raw_output: str
    shown_output: str
    exit_code: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class InferenceResponse:
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    reasoning: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GpuTelemetry:
    available: bool
    name: str
    vram_used_mb: int = 0
    vram_total_mb: int = 0
    temp_c: int | None = None

    @property
    def vram_used_gb(self) -> float:
        return self.vram_used_mb / 1024.0

    @property
    def vram_total_gb(self) -> float:
        return self.vram_total_mb / 1024.0


@dataclass(frozen=True)
class TrainArtifact:
    peft_path: Path
    gguf_path: Path | None
    loss_curve: list[float]
    final_loss: float
    steps: int


@dataclass(frozen=True)
class EvalSummary:
    adapter_id: int
    domain: str
    version: int
    total: int
    passed: int
    previous_passed: int
    anchor_regressions: int
    promoted: bool
    pruned_memory_ids: list[int] = field(default_factory=list)

    @property
    def pass_rate(self) -> float:
        return (self.passed / self.total) if self.total else 0.0


class InferenceBackend(Protocol):
    def start(self, adapter_path: Path | None = None) -> None: ...
    def stop(self) -> None: ...
    def is_running(self) -> bool: ...
    def active_adapter(self) -> Path | None: ...
    def complete(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
        reasoning_effort: str | None = None,
    ) -> InferenceResponse: ...


class DomainRouter(Protocol):
    def route(
        self,
        task_prompt: str,
        workspace: Path,
        explicit_domain: str | None = None,
    ) -> str: ...


class Trainer(Protocol):
    def run(
        self,
        dataset_dir: Path,
        base_model_id: str,
        init_peft_path: Path | None,
        out_dir: Path,
        emit: EventSink | None = None,
    ) -> TrainArtifact: ...
