"""Single source of truth for transcription backend selection.

Resolution policy (local-first):
    OPENVERSE_DEVICE unset   →  local GPU if available, else local CPU
    OPENVERSE_DEVICE=cpu     →  local CPU, always
    OPENVERSE_DEVICE=cuda    →  local GPU; raise if unavailable
    OPENVERSE_DEVICE=remote  →  remote; raise if OPENVERSE_COLAB_URL is unset

Explicit selection never silently falls back. Remote is opt-in only: the
presence of OPENVERSE_COLAB_URL is not sufficient to trigger remote
execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Optional


class BackendUnavailable(RuntimeError):
    """Raised when the explicitly requested backend cannot be satisfied."""


@dataclass(frozen=True)
class BackendDecision:
    device: str                     # "cpu" | "cuda" | "remote"
    compute_type: Optional[str]     # "int8" | "float16" | "float32" | None (remote)
    remote_url: Optional[str]       # non-None iff device == "remote"
    source: str                     # "explicit-env" | "auto-local-gpu" | "auto-local-cpu"
    reason: str                     # human-readable for logging


def resolve_backend(
    env: Mapping[str, str],
    cuda_device_count: Callable[[], int],
) -> BackendDecision:
    """Determine which backend to use. Never executes transcription."""

    explicit = (env.get("OPENVERSE_DEVICE") or "").strip().lower()
    explicit_compute = (env.get("OPENVERSE_COMPUTE_TYPE") or "").strip().lower() or None
    remote_url = (env.get("OPENVERSE_COLAB_URL") or "").strip().rstrip("/") or None

    # --- Explicit CPU ---
    if explicit == "cpu":
        return BackendDecision(
            device="cpu",
            compute_type=explicit_compute or "int8",
            remote_url=None,
            source="explicit-env",
            reason="OPENVERSE_DEVICE=cpu",
        )

    # --- Explicit CUDA ---
    if explicit == "cuda":
        count = cuda_device_count()
        if count <= 0:
            raise BackendUnavailable(
                "OPENVERSE_DEVICE=cuda requested but no CUDA device detected. "
                "Set OPENVERSE_DEVICE=cpu to run on CPU, or install a CUDA "
                "runtime with a compatible GPU."
            )
        return BackendDecision(
            device="cuda",
            compute_type=explicit_compute or "float16",
            remote_url=None,
            source="explicit-env",
            reason=f"OPENVERSE_DEVICE=cuda ({count} device(s) available)",
        )

    # --- Explicit remote ---
    if explicit == "remote":
        if not remote_url:
            raise BackendUnavailable(
                "OPENVERSE_DEVICE=remote requested but OPENVERSE_COLAB_URL "
                "is not set. Configure it in .env or the environment."
            )
        return BackendDecision(
            device="remote",
            compute_type=None,
            remote_url=remote_url,
            source="explicit-env",
            reason=f"OPENVERSE_DEVICE=remote ({remote_url})",
        )

    # --- No explicit selection: local-first auto ---
    count = cuda_device_count()
    if count > 0:
        return BackendDecision(
            device="cuda",
            compute_type=explicit_compute or "float16",
            remote_url=None,
            source="auto-local-gpu",
            reason=f"auto: {count} CUDA device(s) available",
        )
    return BackendDecision(
        device="cpu",
        compute_type=explicit_compute or "int8",
        remote_url=None,
        source="auto-local-cpu",
        reason="auto: no CUDA device detected",
    )