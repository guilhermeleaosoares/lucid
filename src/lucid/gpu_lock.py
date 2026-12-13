"""Cross-platform single-GPU exclusive lock and optional NVIDIA telemetry."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Iterator

from lucid.contracts import GpuTelemetry


class GpuLockError(RuntimeError):
    """Raised when the single-GPU lock is already held by another phase/process."""


class GpuLock:
    """Advisory OS file lock preventing concurrent Wake and Sleep GPU ownership."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fh = None
        self._owner: str | None = None

    @property
    def owner(self) -> str | None:
        return self._owner

    def acquire(self, owner: str) -> None:
        if self._fh is not None:
            raise GpuLockError(f"GPU lock already acquired in-process by {self._owner}")
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.lock_path, "a+", encoding="utf-8")
        try:
            self._lock_file(fh)
        except OSError as exc:
            fh.close()
            raise GpuLockError(f"GPU is currently busy ({self.lock_path})") from exc
        fh.seek(0)
        fh.truncate()
        fh.write(json.dumps({"owner": owner, "pid": os.getpid()}))
        fh.flush()
        self._fh = fh
        self._owner = owner

    def release(self) -> None:
        if self._fh is None:
            return
        fh = self._fh
        self._fh = None
        self._owner = None
        try:
            self._unlock_file(fh)
        finally:
            fh.close()

    @contextmanager
    def hold(self, owner: str) -> Iterator[None]:
        self.acquire(owner)
        try:
            yield
        finally:
            self.release()

    @staticmethod
    def _lock_file(fh) -> None:
        if sys.platform == "win32":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock_file(fh) -> None:
        if sys.platform == "win32":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def read_gpu_telemetry(timeout_sec: float = 2.0) -> GpuTelemetry:
    """Query local NVIDIA GPU stats; degrades cleanly on macOS or CPU-only hosts."""
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return GpuTelemetry(available=False, name="Local CPU/Metal")

    if proc.returncode != 0 or not proc.stdout.strip():
        return GpuTelemetry(available=False, name="Local CPU/Metal")

    first = proc.stdout.strip().splitlines()[0]
    parts = [p.strip() for p in first.split(",")]
    if len(parts) < 4:
        return GpuTelemetry(available=False, name="Local GPU")
    try:
        used = int(float(parts[1]))
        total = int(float(parts[2]))
        temp = int(float(parts[3])) if parts[3].replace(".", "", 1).isdigit() else None
        return GpuTelemetry(
            available=True,
            name=parts[0],
            vram_used_mb=used,
            vram_total_mb=total,
            temp_c=temp,
        )
    except ValueError:
        return GpuTelemetry(available=False, name=parts[0] or "Local GPU")
