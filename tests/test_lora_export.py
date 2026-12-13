"""Tests for built-in PEFT Safetensors -> GGUF LoRA exporter."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

gguf = pytest.importorskip("gguf")
np = pytest.importorskip("numpy")
st_np = pytest.importorskip("safetensors.numpy")

from lucid.lora_export import export_peft_to_gguf


def _write_minimal_base_gguf(path: Path, arch: str = "qwen3", blocks: int = 2, heads: int = 4, kv_heads: int = 2) -> None:
    writer = gguf.GGUFWriter(str(path), arch=arch)
    writer.add_uint32(f"{arch}.block_count", blocks)
    writer.add_uint32(f"{arch}.attention.head_count", heads)
    writer.add_uint32(f"{arch}.attention.head_count_kv", kv_heads)
    writer.add_tensor("blk.0.attn_q.weight", np.zeros((16, 16), dtype=np.float16))
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()


def test_export_peft_to_gguf_qwen3_and_llama_permute(tmp_path: Path) -> None:
    base_qwen = tmp_path / "base_qwen3.gguf"
    _write_minimal_base_gguf(base_qwen, arch="qwen3", blocks=2, heads=4, kv_heads=2)

    peft_dir = tmp_path / "peft"
    peft_dir.mkdir()
    (peft_dir / "adapter_config.json").write_text(
        json.dumps({"peft_type": "LORA", "r": 4, "lora_alpha": 32, "base_model_name_or_path": "Qwen/Qwen3-4B"}),
        encoding="utf-8",
    )
    a_q = np.arange(4 * 16, dtype=np.float32).reshape(4, 16)
    b_q = np.arange(16 * 4, dtype=np.float32).reshape(16, 4)
    st_np.save_file(
        {
            "base_model.model.model.layers.0.self_attn.q_proj.lora_A.weight": a_q,
            "base_model.model.model.layers.0.self_attn.q_proj.lora_B.weight": b_q,
            "base_model.model.model.layers.1.mlp.down_proj.lora_A.weight": np.ones((4, 16), dtype=np.float32),
            "base_model.model.model.layers.1.mlp.down_proj.lora_B.weight": np.ones((16, 4), dtype=np.float32),
        },
        str(peft_dir / "adapter_model.safetensors"),
    )

    out_gguf = tmp_path / "adapter.gguf"
    res = export_peft_to_gguf(peft_dir, out_gguf, base_gguf=base_qwen, out_dtype="f16")
    assert res == out_gguf and out_gguf.is_file()

    reader = gguf.GGUFReader(str(out_gguf))
    assert bytes(reader.fields["general.type"].parts[-1]).decode() == "adapter"
    assert bytes(reader.fields["general.architecture"].parts[-1]).decode() == "qwen3"
    assert bytes(reader.fields["adapter.type"].parts[-1]).decode() == "lora"
    assert float(reader.fields["adapter.lora.alpha"].parts[-1][0]) == 32.0

    names = {t.name: list(t.shape) for t in reader.tensors}
    assert names["blk.0.attn_q.weight.lora_a"] == [16, 4]
    assert names["blk.0.attn_q.weight.lora_b"] == [4, 16]
    assert names["blk.1.ffn_down.weight.lora_a"] == [16, 4]
    assert names["blk.1.ffn_down.weight.lora_b"] == [4, 16]

    # Verify Llama architecture applies RoPE Q-projection permutation on lora_b
    base_llama = tmp_path / "base_llama.gguf"
    _write_minimal_base_gguf(base_llama, arch="llama", blocks=2, heads=2, kv_heads=2)
    out_llama = tmp_path / "adapter_llama.gguf"
    export_peft_to_gguf(peft_dir, out_llama, base_gguf=base_llama, out_dtype="f32")
    r_llama = gguf.GGUFReader(str(out_llama))
    q_b_tensor = next(t for t in r_llama.tensors if t.name == "blk.0.attn_q.weight.lora_b")
    expected_perm = b_q.reshape(2, 2, 4, 4).transpose(0, 2, 1, 3).reshape(16, 4)
    assert np.allclose(q_b_tensor.data, expected_perm)
