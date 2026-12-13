"""Isolated subprocess QLoRA trainer (for full CUDA VRAM reclamation) and simulated trainer."""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any

from lucid.config import SleepConfig
from lucid.contracts import Event, EventSink, TrainArtifact


def _emit(emit: EventSink | None, event: Event) -> None:
    if emit is not None:
        emit(event)


def _emit_stdout(event: Event) -> None:
    print(event.to_json(), flush=True)


def _parse_event_line(line: str) -> Event | None:
    text = line.strip()
    if not text.startswith("{"):
        return None
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    if not all(isinstance(raw.get(k), str) for k in ("stage", "kind", "message")):
        return None
    data = raw.get("data")
    ts = raw.get("timestamp")
    kwargs: dict[str, Any] = {
        "stage": raw["stage"],
        "kind": raw["kind"],
        "message": raw["message"],
        "data": data if isinstance(data, dict) else {},
    }
    if isinstance(ts, str) and ts:
        kwargs["timestamp"] = ts
    return Event(**kwargs)


class SubprocessQLoRATrainer:
    """Runs QLoRA SFT/DPO in a fresh child process so OS process exit frees 100% of VRAM."""

    def __init__(self, config: SleepConfig, *, base_gguf_path: str | Path | None = None) -> None:
        self.config = config
        self.base_gguf_path = Path(base_gguf_path) if base_gguf_path else None

    def run(
        self,
        dataset_dir: Path,
        base_model_id: str,
        init_peft_path: Path | None,
        out_dir: Path,
        emit: EventSink | None = None,
    ) -> TrainArtifact:
        if not dataset_dir.is_dir():
            raise FileNotFoundError(f"Dataset directory not found: {dataset_dir}")
        out_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            sys.executable,
            "-m",
            "lucid.trainer",
            "--dataset-dir",
            str(dataset_dir),
            "--base-model",
            base_model_id,
            "--out-dir",
            str(out_dir),
            "--lora-r",
            str(self.config.lora_r),
            "--lora-alpha",
            str(self.config.lora_alpha),
            "--lr",
            str(self.config.learning_rate),
            "--epochs",
            str(self.config.epochs),
            "--max-seq-length",
            str(self.config.max_seq_length),
        ]
        if init_peft_path is not None and init_peft_path.exists():
            cmd.extend(["--init-peft", str(init_peft_path)])

        _emit(
            emit,
            Event(
                stage="train",
                kind="status",
                message=f"Launching isolated QLoRA worker for {base_model_id}",
                data={"base_model": base_model_id, "out_dir": str(out_dir)},
            ),
        )

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        stderr_chunks: list[str] = []

        def _drain_stderr() -> None:
            assert proc.stderr is not None
            for chunk in proc.stderr:
                stderr_chunks.append(chunk)

        stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
        stderr_thread.start()

        streamed_losses: list[float] = []
        last_error_msg = ""

        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                event = _parse_event_line(line)
                if event is None:
                    continue
                _emit(emit, event)
                if event.kind == "metric" and isinstance(event.data.get("loss"), (int, float)):
                    streamed_losses.append(float(event.data["loss"]))
                elif event.kind == "error":
                    last_error_msg = event.message
            returncode = proc.wait()
        except Exception:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            raise
        finally:
            stderr_thread.join(timeout=2.0)

        if returncode != 0:
            stderr_tail = "".join(stderr_chunks).strip()[-600:]
            detail = last_error_msg or stderr_tail or f"Trainer worker exited with code {returncode}"
            if not last_error_msg:
                _emit(emit, Event(stage="train", kind="error", message=detail, data={"returncode": returncode}))
            raise RuntimeError(detail)

        result_file = out_dir / "train_result.json"
        if result_file.is_file():
            res = json.loads(result_file.read_text(encoding="utf-8"))
            peft_path = Path(res["peft_path"])
            loss_curve = [float(x) for x in res.get("loss_curve", streamed_losses)]
            final_loss = float(res.get("final_loss", loss_curve[-1] if loss_curve else 0.0))
            steps = int(res.get("steps", len(loss_curve)))
        else:
            peft_path = out_dir / "peft"
            loss_curve = streamed_losses
            final_loss = loss_curve[-1] if loss_curve else 0.0
            steps = len(loss_curve)

        gguf_path = self._maybe_convert_gguf(peft_path, out_dir, emit=emit)
        return TrainArtifact(
            peft_path=peft_path,
            gguf_path=gguf_path,
            loss_curve=loss_curve,
            final_loss=final_loss,
            steps=steps,
        )

    def _maybe_convert_gguf(
        self,
        peft_path: Path,
        out_dir: Path,
        *,
        emit: EventSink | None,
    ) -> Path | None:
        gguf_path = out_dir / "adapter.gguf"
        raw_script = (self.config.convert_lora_script or "").strip()
        if raw_script:
            script = Path(raw_script)
            if script.is_file():
                _emit(
                    emit,
                    Event(
                        stage="export",
                        kind="status",
                        message=f"Converting PEFT adapter to {gguf_path.name}",
                        data={"script": str(script), "peft_path": str(peft_path)},
                    ),
                )
                proc = subprocess.run(
                    [sys.executable, str(script), str(peft_path), "--outfile", str(gguf_path), "--outtype", "f16"],
                    capture_output=True,
                    text=True,
                    stdin=subprocess.DEVNULL,
                    check=False,
                )
                if proc.returncode != 0:
                    err = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()[-500:]
                    _emit(emit, Event(stage="export", kind="error", message=f"GGUF export failed: {err}"))
                    raise RuntimeError(f"GGUF LoRA conversion failed: {err}")

                _emit(
                    emit,
                    Event(
                        stage="export",
                        kind="done",
                        message=f"Exported GGUF LoRA ({gguf_path.name})",
                        data={"gguf_path": str(gguf_path)},
                    ),
                )
                return gguf_path

        # Built-in automatic PEFT -> GGUF export so Recall Gate & llama-server serve the trained adapter automatically.
        if not (peft_path / "adapter_model.safetensors").is_file():
            return None

        from lucid.lora_export import export_peft_to_gguf

        _emit(
            emit,
            Event(
                stage="export",
                kind="status",
                message=f"Exporting PEFT LoRA to {gguf_path.name} for llama-server...",
                data={"peft_path": str(peft_path)},
            ),
        )
        try:
            exported = export_peft_to_gguf(peft_path, gguf_path, base_gguf=self.base_gguf_path)
        except Exception as exc:  # noqa: BLE001
            _emit(emit, Event(stage="export", kind="error", message=f"GGUF export failed: {exc}"))
            raise RuntimeError(f"GGUF LoRA export failed: {exc}") from exc

        size_mb = exported.stat().st_size / (1024 * 1024)
        _emit(
            emit,
            Event(
                stage="export",
                kind="done",
                message=f"Exported GGUF LoRA ({exported.name}, {size_mb:.1f} MB)",
                data={"gguf_path": str(exported), "size_mb": round(size_mb, 2)},
            ),
        )
        return exported


class SimulatedTrainer:
    """Deterministic zero-GPU trainer for tests and `lucid --demo`."""

    def __init__(self, steps: int = 24, delay_sec: float = 0.0) -> None:
        self.steps = max(1, int(steps))
        self.delay_sec = max(0.0, float(delay_sec))

    def run(
        self,
        dataset_dir: Path,
        base_model_id: str,
        init_peft_path: Path | None,
        out_dir: Path,
        emit: EventSink | None = None,
    ) -> TrainArtifact:
        out_dir.mkdir(parents=True, exist_ok=True)
        peft_dir = out_dir / "peft"
        peft_dir.mkdir(parents=True, exist_ok=True)

        _emit(
            emit,
            Event(
                stage="train",
                kind="status",
                message=f"Simulated QLoRA run ({self.steps} steps) on {base_model_id}",
                data={
                    "base_model": base_model_id,
                    "steps": self.steps,
                    "init_peft": str(init_peft_path) if init_peft_path else "",
                    "dataset_dir": str(dataset_dir),
                },
            ),
        )

        loss_curve: list[float] = []
        for step in range(1, self.steps + 1):
            if self.delay_sec > 0.0:
                time.sleep(self.delay_sec)
            frac = step / self.steps
            # Smooth exponential decay with subtle deterministic oscillation
            loss = round(0.38 + 1.72 * math.exp(-2.8 * frac) + 0.03 * math.sin(step * 1.1), 4)
            grad_norm = round(0.25 + 1.15 * math.exp(-2.1 * frac), 4)
            vram_mb = 5420 + (step % 4) * 35
            tok_s = round(142.0 + (step % 5) * 3.5, 1)
            loss_curve.append(loss)
            _emit(
                emit,
                Event(
                    stage="train",
                    kind="metric",
                    message=f"step {step}/{self.steps} loss={loss:.4f} grad_norm={grad_norm:.3f}",
                    data={
                        "step": step,
                        "total_steps": self.steps,
                        "loss": loss,
                        "grad_norm": grad_norm,
                        "vram_mb": vram_mb,
                        "tok_s": tok_s,
                    },
                ),
            )

        (peft_dir / "adapter_config.json").write_text(
            json.dumps(
                {
                    "peft_type": "LORA",
                    "base_model_name_or_path": base_model_id,
                    "r": 16,
                    "lora_alpha": 32,
                    "simulated": True,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (peft_dir / "adapter_model.safetensors").write_bytes(b"LUCID_SIM_PEFT_V1")

        _emit(
            emit,
            Event(
                stage="export",
                kind="status",
                message="Exporting simulated GGUF LoRA adapter",
                data={"peft_path": str(peft_dir)},
            ),
        )
        gguf_path = out_dir / "adapter.gguf"
        gguf_path.write_bytes(b"GGUF\x03\x00\x00\x00LUCID_SIM_LORA")
        _emit(
            emit,
            Event(
                stage="export",
                kind="done",
                message=f"Exported {gguf_path.name}",
                data={"gguf_path": str(gguf_path)},
            ),
        )

        final_loss = loss_curve[-1]
        (out_dir / "train_result.json").write_text(
            json.dumps(
                {
                    "peft_path": str(peft_dir),
                    "gguf_path": str(gguf_path),
                    "loss_curve": loss_curve,
                    "final_loss": final_loss,
                    "steps": self.steps,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        _emit(
            emit,
            Event(
                stage="train",
                kind="done",
                message=f"Simulated training complete (final_loss={final_loss:.4f})",
                data={"final_loss": final_loss, "steps": self.steps},
            ),
        )
        return TrainArtifact(
            peft_path=peft_dir,
            gguf_path=gguf_path,
            loss_curve=loss_curve,
            final_loss=final_loss,
            steps=self.steps,
        )


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text:
            rows.append(json.loads(text))
    return rows


def _format_chat_messages(messages: list[dict[str, str]], tokenizer: Any) -> str:
    if hasattr(tokenizer, "apply_chat_template") and getattr(tokenizer, "chat_template", None):
        return str(tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False))
    return "\n\n".join(f"<|{m['role']}|>\n{m['content']}" for m in messages)


def _run_qlora_worker(args: argparse.Namespace) -> int:
    # Transformers 5.x defaults to Hub kernels (e.g. liger-kernels) which require Linux-only Triton.
    if importlib.util.find_spec("triton") is None:
        os.environ.setdefault("USE_HUB_KERNELS", "NO")
    try:
        import bitsandbytes  # noqa: F401
        from datasets import Dataset
        from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
        import torch
        from transformers import (
            AutoModelForCausalLM,
            AutoTokenizer,
            BitsAndBytesConfig,
            TrainerCallback,
        )
        from trl import DPOConfig, DPOTrainer, SFTConfig, SFTTrainer
    except ImportError as exc:
        msg = (
            f"Missing optional training dependency '{exc.name}'. "
            "Install training extras with: pip install -e '.[train]'"
        )
        _emit_stdout(Event(stage="train", kind="error", message=msg, data={"missing": exc.name}))
        print(msg, file=sys.stderr, flush=True)
        return 2

    dataset_dir = Path(args.dataset_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    peft_dir = out_dir / "peft"

    sft_rows = _read_jsonl(dataset_dir / "sft.jsonl")
    dpo_rows = _read_jsonl(dataset_dir / "dpo.jsonl")
    if not sft_rows and not dpo_rows:
        msg = f"No SFT or DPO records found in {dataset_dir}"
        _emit_stdout(Event(stage="train", kind="error", message=msg))
        print(msg, file=sys.stderr, flush=True)
        return 1

    if not torch.cuda.is_available():
        msg = (
            "CUDA GPU required for 4-bit QLoRA training, but torch.cuda.is_available() is False. "
            "Install a CUDA PyTorch wheel (e.g. --index-url https://download.pytorch.org/whl/cu128)."
        )
        _emit_stdout(Event(stage="train", kind="error", message=msg))
        print(msg, file=sys.stderr, flush=True)
        return 2

    # Enable Ampere+ TF32 Tensor Cores and fast matmul precision for maximum QLoRA throughput.
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
    if hasattr(torch, "set_float32_matmul_precision"):
        torch.set_float32_matmul_precision("high")

    use_bf16 = torch.cuda.is_bf16_supported()
    compute_dtype = torch.bfloat16 if use_bf16 else torch.float16
    target_modules = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]

    # Fail fast before downloading/loading a massive (>12B) model that cannot fit 4-bit QLoRA in local VRAM.
    try:
        from transformers import AutoConfig

        total_vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
        hf_cfg = AutoConfig.from_pretrained(args.base_model, trust_remote_code=False)
        n_experts = int(getattr(hf_cfg, "num_experts", 0) or getattr(hf_cfg, "num_local_experts", 0) or 0)
        hidden = int(getattr(hf_cfg, "hidden_size", 0) or 0)
        if total_vram_gb < 14.0 and (n_experts >= 32 or hidden >= 5120):
            msg = (
                f"{args.base_model} exceeds local {total_vram_gb:.1f} GB VRAM for 4-bit QLoRA training "
                f"(hidden_size={hidden}, experts={n_experts}). "
                "Keep sleep/base training model on an <=8B dense model (e.g. Qwen/Qwen3-4B-Instruct-2507) or use a >=24 GB GPU."
            )
            _emit_stdout(Event(stage="train", kind="error", message=msg))
            print(msg, file=sys.stderr, flush=True)
            return 2
    except Exception:  # noqa: BLE001
        pass

    _emit_stdout(
        Event(
            stage="train",
            kind="status",
            message=f"Loading 4-bit NF4 base weights for {args.base_model} onto GPU...",
            data={"base_model": args.base_model},
        )
    )

    used_unsloth = False
    try:
        from unsloth import FastLanguageModel

        model, tokenizer = FastLanguageModel.from_pretrained(
            model_name=args.base_model,
            max_seq_length=args.max_seq_length,
            dtype=None,
            load_in_4bit=True,
        )
        if args.init_peft and Path(args.init_peft).exists():
            model = PeftModel.from_pretrained(model, args.init_peft, is_trainable=True)
        else:
            model = FastLanguageModel.get_peft_model(
                model,
                r=args.lora_r,
                lora_alpha=args.lora_alpha,
                lora_dropout=0.0,
                target_modules=target_modules,
                use_gradient_checkpointing="unsloth",
            )
        used_unsloth = True
    except ImportError:
        bnb_cfg = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=compute_dtype,
        )
        tokenizer = AutoTokenizer.from_pretrained(args.base_model, use_fast=True)
        model = AutoModelForCausalLM.from_pretrained(
            args.base_model,
            quantization_config=bnb_cfg,
            device_map={"": 0},
            attn_implementation="sdpa",
        )
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
        model.config.use_cache = False
        if args.init_peft and Path(args.init_peft).exists():
            model = PeftModel.from_pretrained(model, args.init_peft, is_trainable=True)
        else:
            lora_cfg = LoraConfig(
                r=args.lora_r,
                lora_alpha=args.lora_alpha,
                lora_dropout=0.0,
                bias="none",
                task_type="CAUSAL_LM",
                target_modules=target_modules,
            )
            model = get_peft_model(model, lora_cfg)

    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    _emit_stdout(
        Event(
            stage="train",
            kind="status",
            message=f"Loaded 4-bit NF4 model ({'unsloth' if used_unsloth else 'peft+bnb'}), starting training",
            data={"unsloth": used_unsloth, "sft_rows": len(sft_rows), "dpo_rows": len(dpo_rows)},
        )
    )

    loss_curve: list[float] = []
    step_counter = [0]
    sft_grad_accum = 1 if len(sft_rows) <= 8 else 4
    dpo_grad_accum = 1 if len(dpo_rows) <= 8 else 4
    planned_sft_steps = (math.ceil(len(sft_rows) / sft_grad_accum) * args.epochs) if sft_rows else 0
    planned_dpo_steps = math.ceil(len(dpo_rows) / dpo_grad_accum) if dpo_rows else 0
    planned_total_steps = planned_sft_steps + planned_dpo_steps

    class _LucidMetricCallback(TrainerCallback):
        def __init__(self, phase: str) -> None:
            self.phase = phase
            self._last_time = time.monotonic()

        def on_log(self, _args: Any, state: Any, _control: Any, logs: dict[str, Any] | None = None, **_kw: Any) -> None:
            if not logs or "loss" not in logs:
                return
            now = time.monotonic()
            elapsed = max(1e-3, now - self._last_time)
            self._last_time = now
            loss_val = round(float(logs["loss"]), 4)
            grad_norm = round(float(logs.get("grad_norm", 0.0)), 4)
            if torch.cuda.is_available():
                free_b, total_b = torch.cuda.mem_get_info()
                vram_mb = int((total_b - free_b) // (1024 * 1024))
            else:
                vram_mb = 0
            tok_s = round(args.max_seq_length / elapsed, 1)
            step_counter[0] += 1
            loss_curve.append(loss_val)
            total_steps = max(step_counter[0], planned_total_steps or int(getattr(state, "max_steps", 0) or 0))
            _emit_stdout(
                Event(
                    stage="train",
                    kind="metric",
                    message=f"[{self.phase}] step {step_counter[0]}/{total_steps or '?'} loss={loss_val:.4f} grad_norm={grad_norm:.3f}",
                    data={
                        "phase": self.phase,
                        "step": step_counter[0],
                        "total_steps": total_steps,
                        "loss": loss_val,
                        "grad_norm": grad_norm,
                        "vram_mb": vram_mb,
                        "tok_s": tok_s,
                    },
                )
            )

    if sft_rows:
        sft_ds = Dataset.from_list(
            [{"text": _format_chat_messages(row["messages"], tokenizer)} for row in sft_rows]
        )
        sft_cfg = SFTConfig(
            output_dir=str(out_dir / "sft_ckpt"),
            num_train_epochs=args.epochs,
            per_device_train_batch_size=1,
            gradient_accumulation_steps=sft_grad_accum,
            learning_rate=args.lr,
            optim="paged_adamw_8bit",
            logging_steps=1,
            save_strategy="no",
            bf16=use_bf16,
            fp16=not use_bf16 and torch.cuda.is_available(),
            tf32=use_bf16,
            group_by_length=True,
            dataloader_pin_memory=True,
            gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
            max_length=args.max_seq_length,
            dataset_text_field="text",
            report_to="none",
        )
        sft_trainer = SFTTrainer(
            model=model,
            args=sft_cfg,
            train_dataset=sft_ds,
            processing_class=tokenizer,
            callbacks=[_LucidMetricCallback("sft")],
        )
        sft_trainer.train()

    if dpo_rows:
        dpo_ds = Dataset.from_list(
            [{"prompt": r["prompt"], "chosen": r["chosen"], "rejected": r["rejected"]} for r in dpo_rows]
        )
        dpo_cfg = DPOConfig(
            output_dir=str(out_dir / "dpo_ckpt"),
            num_train_epochs=1,
            per_device_train_batch_size=1,
            gradient_accumulation_steps=dpo_grad_accum,
            learning_rate=args.lr * 0.25,
            optim="paged_adamw_8bit",
            beta=0.1,
            logging_steps=1,
            save_strategy="no",
            bf16=use_bf16,
            fp16=not use_bf16 and torch.cuda.is_available(),
            tf32=use_bf16,
            dataloader_pin_memory=True,
            gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
            max_length=args.max_seq_length,
            report_to="none",
        )
        dpo_trainer = DPOTrainer(
            model=model,
            ref_model=None,
            args=dpo_cfg,
            train_dataset=dpo_ds,
            processing_class=tokenizer,
            callbacks=[_LucidMetricCallback("dpo")],
        )
        dpo_trainer.train()

    peft_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(peft_dir))
    tokenizer.save_pretrained(str(peft_dir))

    final_loss = loss_curve[-1] if loss_curve else 0.0
    (out_dir / "train_result.json").write_text(
        json.dumps(
            {
                "peft_path": str(peft_dir),
                "loss_curve": loss_curve,
                "final_loss": final_loss,
                "steps": step_counter[0],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _emit_stdout(
        Event(
            stage="train",
            kind="done",
            message=f"Saved PEFT adapter to {peft_dir} (final_loss={final_loss:.4f})",
            data={"peft_path": str(peft_dir), "final_loss": final_loss, "steps": step_counter[0]},
        )
    )
    return 0


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lucid isolated QLoRA training worker")
    parser.add_argument("--dataset-dir", required=True)
    parser.add_argument("--base-model", required=True)
    parser.add_argument("--init-peft", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lora-alpha", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1.5e-4)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--max-seq-length", type=int, default=2048)
    return parser


if __name__ == "__main__":
    raise SystemExit(_run_qlora_worker(_build_arg_parser().parse_args()))
