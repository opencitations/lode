"""Tests for the spool configuration read from the environment."""
import importlib

import pytest

import lode.helpers.spool as spool


@pytest.fixture
def reload_spool(monkeypatch, tmp_path):
    """Reload the spool module under a temporary spool directory.

    The module reads its settings at import time, so each test reloads it.
    The teardown reloads it once more with the original environment, so other
    tests do not inherit a temporary SPOOL_DIR.
    """
    monkeypatch.setenv("LODE_SPOOL_DIR", str(tmp_path))
    yield lambda: importlib.reload(spool)
    monkeypatch.undo()
    importlib.reload(spool)


def test_ttl_and_budget_from_env(monkeypatch, reload_spool):
    """TTL and size budget follow LODE_SPOOL_* when valid."""
    monkeypatch.setenv("LODE_SPOOL_TTL", "60")
    monkeypatch.setenv("LODE_SPOOL_MAX_BYTES", "2048")
    mod = reload_spool()
    assert (mod.TTL, mod.MAX_BYTES) == (60, 2048)


def test_invalid_env_falls_back_to_defaults(monkeypatch, reload_spool):
    """Garbage or non-positive values never crash the import."""
    monkeypatch.setenv("LODE_SPOOL_TTL", "abc")
    monkeypatch.setenv("LODE_SPOOL_MAX_BYTES", "-5")
    mod = reload_spool()
    assert (mod.TTL, mod.MAX_BYTES) == (4 * 60 * 60, 1024 ** 3)
