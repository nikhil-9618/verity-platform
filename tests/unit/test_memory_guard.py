"""Tests for the analysis memory guard in app.core.memory.

The kernel counts file cache in the cgroup usage. Reading model and media
files fills that cache, so a long batch of jobs made the service look nearly
full and the guard refused new work. These tests replace the cgroup files
with fakes in a temporary directory, so the page-cache subtraction is
checked on any machine.
"""
from __future__ import annotations

import pytest

from app.core import memory

MIB = 1024 * 1024


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def _fake_cgroup(tmp_path, monkeypatch, *, limit_mb=512, usage_mb=300, inactive_file_mb=0, mem_available_mb=900):
    """Point the module at fake cgroup v2 files and a fake /proc/meminfo."""
    root = tmp_path / "cgroup"
    root.mkdir()
    _write(root / "memory.max", str(limit_mb * MIB))
    _write(root / "memory.current", str(usage_mb * MIB))
    _write(
        root / "memory.stat",
        f"anon {usage_mb * MIB}\n"
        f"file {inactive_file_mb * MIB}\n"
        f"inactive_file {inactive_file_mb * MIB}\n"
        f"inactive_anon 0\n",
    )
    _write(root / "meminfo", f"MemTotal: 16384000 kB\nMemAvailable: {mem_available_mb * 1024} kB\n")
    missing = root / "missing"

    monkeypatch.setattr(memory, "_CGROUP_V2_MAX", root / "memory.max")
    monkeypatch.setattr(memory, "_CGROUP_V2_CURRENT", root / "memory.current")
    monkeypatch.setattr(memory, "_CGROUP_V2_STAT", root / "memory.stat")
    monkeypatch.setattr(memory, "_CGROUP_V1_MAX", missing)
    monkeypatch.setattr(memory, "_CGROUP_V1_USAGE", missing)
    monkeypatch.setattr(memory, "_CGROUP_V1_STAT", missing)
    monkeypatch.setattr(memory, "_MEMINFO", root / "meminfo")
    return root


def test_page_cache_is_added_back_to_free_memory(tmp_path, monkeypatch):
    # 410 MiB used, and 300 MiB of that is page cache the kernel can drop.
    _fake_cgroup(tmp_path, monkeypatch, usage_mb=512 - 102, inactive_file_mb=300)
    assert memory._cgroup_reclaimable_bytes() == 300 * MIB
    # Used memory is usage minus reclaimable cache: 110 MiB. Headroom is 402 MiB.
    assert memory.available_memory_mb() == pytest.approx(402.0, abs=0.01)
    ok, reason = memory.has_memory_for_analysis(300)
    assert ok, reason


def test_guard_still_refuses_when_the_cache_is_empty(tmp_path, monkeypatch):
    # Same usage, but no reclaimable cache: the guard must refuse the job.
    _fake_cgroup(tmp_path, monkeypatch, usage_mb=512 - 102, inactive_file_mb=0)
    assert memory.available_memory_mb() == pytest.approx(102.0, abs=0.01)
    ok, reason = memory.has_memory_for_analysis(300)
    assert not ok
    assert "Only 102 MiB of memory is currently free" in reason


def test_cache_never_invents_more_free_memory_than_the_limit(tmp_path, monkeypatch):
    # A cache larger than the usage must not produce headroom above the limit.
    _fake_cgroup(tmp_path, monkeypatch, usage_mb=10, inactive_file_mb=50)
    assert memory.available_memory_mb() == pytest.approx(512.0, abs=0.01)


def test_missing_memory_stat_keeps_the_old_behaviour(tmp_path, monkeypatch):
    root = _fake_cgroup(tmp_path, monkeypatch, usage_mb=512 - 102, inactive_file_mb=400)
    (root / "memory.stat").unlink()
    assert memory._cgroup_reclaimable_bytes() == 0
    assert memory.available_memory_mb() == pytest.approx(102.0, abs=0.01)
    assert not memory.has_memory_for_analysis(300)[0]


def test_low_host_memory_still_limits_a_large_cgroup_headroom(tmp_path, monkeypatch):
    _fake_cgroup(tmp_path, monkeypatch, usage_mb=100, inactive_file_mb=0, mem_available_mb=50)
    assert memory.available_memory_mb() == pytest.approx(50.0, abs=0.01)
    ok, reason = memory.has_memory_for_analysis(300)
    assert not ok
    assert "Only 50 MiB" in reason


def test_cgroup_v1_uses_total_inactive_file(tmp_path, monkeypatch):
    root = _fake_cgroup(tmp_path, monkeypatch, limit_mb=512, usage_mb=512 - 102, inactive_file_mb=300)
    # No cgroup v2 limit and usage: fall back to the v1 files.
    _write(root / "memory.max", "max")
    (root / "memory.current").unlink()
    v1_max = _write(root / "v1.max", str(512 * MIB))
    v1_usage = _write(root / "v1.usage", str((512 - 102) * MIB))
    v1_stat = _write(root / "v1.stat", f"total_inactive_file {300 * MIB}\ncache {300 * MIB}\n")
    monkeypatch.setattr(memory, "_CGROUP_V1_MAX", v1_max)
    monkeypatch.setattr(memory, "_CGROUP_V1_USAGE", v1_usage)
    monkeypatch.setattr(memory, "_CGROUP_V1_STAT", v1_stat)
    monkeypatch.setattr(memory, "_CGROUP_V2_STAT", root / "missing")

    assert memory._cgroup_reclaimable_bytes() == 300 * MIB
    assert memory.available_memory_mb() == pytest.approx(402.0, abs=0.01)
    assert memory.has_memory_for_analysis(300)[0]
