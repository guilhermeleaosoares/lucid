"""Self-contained PEFT Safetensors LoRA -> GGUF adapter exporter for llama-server --lora."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any


def _read_base_gguf_info(base_gguf: Path) -> tuple[str, int, int, int]:
    """Read (arch_name, block_count, head_count, head_count_kv) from the base GGUF file."""
    import gguf

    reader = gguf.GGUFReader(str(base_gguf))

    def _str_field(key: str) -> str:
        field = reader.fields.get(key)
        if field is None:
            return ""
        return bytes(field.parts[-1]).decode("utf-8", errors="ignore").strip()

    def _int_field(key: str, default: int = 0) -> int:
        field = reader.fields.get(key)
        if field is None:
            return default
        try:
            return int(field.parts[-1][0])
        except Exception:  # noqa: BLE001
            return default

    arch_name = _str_field("general.architecture")
    if not arch_name:
        raise ValueError(f"Base GGUF missing general.architecture: {base_gguf}")
    n_blocks = _int_field(f"{arch_name}.block_count", 0)
    n_heads = _int_field(f"{arch_name}.attention.head_count", 0)
    n_kv_heads = _int_field(f"{arch_name}.attention.head_count_kv", n_heads)
    return arch_name, n_blocks, n_heads, n_kv_heads


def _infer_arch_from_peft(peft_dir: Path, adapter_cfg: dict[str, Any]) -> tuple[str, int, int, int]:
    """Fallback architecture lookup from local config.json when base_gguf is unavailable."""
    cfg_path = peft_dir / "config.json"
    hf_cfg: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    model_type = str(hf_cfg.get("model_type") or "").strip().lower()
    if not model_type:
        base_id = str(adapter_cfg.get("base_model_name_or_path") or "").lower()
        for cand in ("qwen3", "qwen2", "llama", "gemma3", "gemma2", "gemma", "mistral", "phi3"):
            if cand in base_id:
                model_type = cand
                break
    arch_map = {
        "qwen3": "qwen3",
        "qwen2": "qwen2",
        "llama": "llama",
        "mistral": "llama",
        "gemma": "gemma",
        "gemma2": "gemma2",
        "gemma3": "gemma3",
        "phi3": "phi3",
    }
    arch_name = arch_map.get(model_type, model_type or "llama")
    n_blocks = int(hf_cfg.get("num_hidden_layers") or 64)
    n_heads = int(hf_cfg.get("num_attention_heads") or 0)
    n_kv_heads = int(hf_cfg.get("num_key_value_heads") or n_heads)
    return arch_name, n_blocks, n_heads, n_kv_heads


def _permute_llama_lora_b(arr: Any, n_heads: int) -> Any:
    """Apply llama.cpp's interleaved RoPE permutation to Llama Q/K lora_B (out_dim, r)."""
    if n_heads <= 0 or arr.ndim != 2:
        return arr
    out_dim, rank = arr.shape
    if out_dim % (2 * n_heads) != 0:
        return arr
    return arr.reshape(n_heads, 2, out_dim // n_heads // 2, rank).transpose(0, 2, 1, 3).reshape(out_dim, rank)


def _map_tensor_name(stem: str, tmap: Any) -> str | None:
    """Resolve a PEFT module stem (e.g. base_model.model.model.layers.0.self_attn.q_proj) to GGUF name."""
    candidates = [stem]
    for prefix in ("base_model.model.", "base_model.", "model."):
        if stem.startswith(prefix):
            sub = stem[len(prefix) :]
            candidates.append(sub)
            if sub.startswith("model."):
                candidates.append(sub[len("model.") :])
    for cand in candidates:
        mapped = tmap.get_name(cand)
        if mapped:
            return str(mapped)
    return None


def export_peft_to_gguf(
    peft_dir: Path,
    out_gguf: Path,
    *,
    base_gguf: Path | None = None,
    out_dtype: str = "f16",
) -> Path:
    """Convert a HuggingFace PEFT Safetensors LoRA adapter into a llama.cpp-compatible GGUF LoRA."""
    import gguf
    import numpy as np
    from safetensors import safe_open

    cfg_file = peft_dir / "adapter_config.json"
    weights_file = peft_dir / "adapter_model.safetensors"
    if not cfg_file.is_file() or not weights_file.is_file():
        raise FileNotFoundError(f"PEFT adapter files missing in {peft_dir}")

    adapter_cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
    alpha = float(adapter_cfg.get("lora_alpha", adapter_cfg.get("r", 16)))

    if base_gguf is not None and base_gguf.is_file():
        arch_name, n_blocks, n_heads, n_kv_heads = _read_base_gguf_info(base_gguf)
    else:
        arch_name, n_blocks, n_heads, n_kv_heads = _infer_arch_from_peft(peft_dir, adapter_cfg)

    rev_arch = {v: k for k, v in gguf.MODEL_ARCH_NAMES.items()}
    if arch_name not in rev_arch:
        raise ValueError(f"Unsupported GGUF architecture for LoRA export: {arch_name}")
    arch_enum = rev_arch[arch_name]
    tmap = gguf.get_tensor_name_map(arch_enum, max(1, n_blocks))

    target_np_dtype = np.float32 if out_dtype == "f32" else np.float16
    out_gguf.parent.mkdir(parents=True, exist_ok=True)

    # Prefer torch reader because QLoRA PEFT adapters often store bfloat16 tensors (unsupported by raw numpy).
    try:
        import torch

        framework = "pt"
    except ImportError:
        torch = None  # type: ignore[assignment]
        framework = "numpy"

    fd, tmp_name = tempfile.mkstemp(dir=str(out_gguf.parent), prefix=".lucid_lora_", suffix=".gguf")
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        writer = gguf.GGUFWriter(str(tmp_path), arch=arch_name)
        writer.add_type(gguf.GGUFType.ADAPTER)
        writer.add_string(gguf.Keys.Adapter.TYPE, "lora")
        writer.add_float32(gguf.Keys.Adapter.LORA_ALPHA, alpha)

        written = 0
        with safe_open(str(weights_file), framework=framework) as sf:
            for key in sorted(sf.keys()):
                if key.endswith(".lora_A.weight"):
                    suffix = ".lora_a"
                    stem = key[: -len(".lora_A.weight")]
                elif key.endswith(".lora_B.weight"):
                    suffix = ".lora_b"
                    stem = key[: -len(".lora_B.weight")]
                else:
                    continue

                mapped = _map_tensor_name(stem, tmap)
                if not mapped:
                    continue

                tensor = sf.get_tensor(key)
                if framework == "pt" and torch is not None:
                    arr = tensor.detach().to(dtype=torch.float32, device="cpu").numpy().astype(target_np_dtype, copy=False)
                else:
                    arr = np.asarray(tensor, dtype=target_np_dtype)

                if arch_enum == gguf.MODEL_ARCH.LLAMA and suffix == ".lora_b":
                    if mapped.endswith(".attn_q"):
                        arr = _permute_llama_lora_b(arr, n_heads)
                    elif mapped.endswith(".attn_k"):
                        arr = _permute_llama_lora_b(arr, n_kv_heads)

                writer.add_tensor(f"{mapped}.weight{suffix}", np.ascontiguousarray(arr))
                written += 1

        if written == 0:
            raise ValueError(f"No LoRA tensors mapped for architecture '{arch_name}' from {weights_file}")

        writer.write_header_to_file()
        writer.write_kv_data_to_file()
        writer.write_tensors_to_file()
        writer.close()
        os.replace(tmp_path, out_gguf)
        return out_gguf
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
