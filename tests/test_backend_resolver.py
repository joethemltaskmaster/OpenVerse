"""Backend resolver unit tests — pure functions, no hardware."""
import pytest

from transcription.backend_resolver import (
    BackendUnavailable, resolve_backend,
)


def _env(**kwargs):
    return {k: v for k, v in kwargs.items() if v is not None}


def _gpu(n):
    return lambda: n


def test_no_env_no_gpu():
    d = resolve_backend(_env(), _gpu(0))
    assert d.device == "cpu"
    assert d.compute_type == "int8"
    assert d.source == "auto-local-cpu"


def test_no_env_with_gpu():
    d = resolve_backend(_env(), _gpu(1))
    assert d.device == "cuda"
    assert d.compute_type == "float16"
    assert d.source == "auto-local-gpu"


def test_explicit_cpu_overrides_gpu():
    d = resolve_backend(_env(OPENVERSE_DEVICE="cpu"), _gpu(1))
    assert d.device == "cpu"
    assert d.source == "explicit-env"


def test_explicit_cuda_with_gpu():
    d = resolve_backend(_env(OPENVERSE_DEVICE="cuda"), _gpu(2))
    assert d.device == "cuda"
    assert d.source == "explicit-env"


def test_explicit_cuda_without_gpu_raises():
    with pytest.raises(BackendUnavailable):
        resolve_backend(_env(OPENVERSE_DEVICE="cuda"), _gpu(0))


def test_explicit_remote_with_url():
    d = resolve_backend(
        _env(OPENVERSE_DEVICE="remote",
             OPENVERSE_COLAB_URL="http://example/tunnel"),
        _gpu(0),
    )
    assert d.device == "remote"
    assert d.remote_url == "http://example/tunnel"


def test_explicit_remote_without_url_raises():
    with pytest.raises(BackendUnavailable):
        resolve_backend(_env(OPENVERSE_DEVICE="remote"), _gpu(0))


def test_remote_url_set_but_not_explicit_stays_local():
    """Local-first: URL alone must not trigger remote."""
    d = resolve_backend(
        _env(OPENVERSE_COLAB_URL="http://example/tunnel"), _gpu(0),
    )
    assert d.device == "cpu"
    assert d.source == "auto-local-cpu"
    assert d.remote_url is None