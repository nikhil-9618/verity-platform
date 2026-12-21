"""Process memory helpers.

Model inference needs much more memory than a small web instance provides. On a
cgroup-limited host (for example a 512 MiB container), importing PyTorch alone
can exceed the limit and the kernel kills the whole process. This module reads
the real limit so the job runner can refuse to start inference with a clear
error instead of crashing the API.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

_CGROUP_V2_MAX = Path("/sys/fs/cgroup/memory.max")
_CGROUP_V2_CURRENT = Path("/sys/fs/cgroup/memory.current")
_CGROUP_V1_MAX = Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")
_CGROUP_V1_USAGE = Path("/sys/fs/cgroup/memory/memory.usage_in_bytes")
_MEMINFO = Path("/proc/meminfo")


def _read_int(path: Path) -> Optional[int]:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if raw == "max" or not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _meminfo_mb(key: str) -> Optional[float]:
    try:
        for line in _MEMINFO.read_text(encoding="utf-8").splitlines():
            if line.startswith(key + ":"):
                return int(line.split()[1]) / 1024.0
    except OSError:
        return None
    return None


def container_memory_limit_mb() -> Optional[float]:
    """Return the cgroup memory limit in MiB, or None when unlimited/unknown."""
    limit = _read_int(_CGROUP_V2_MAX)
    if limit is None:
        limit = _read_int(_CGROUP_V1_MAX)
    if limit is None or limit <= 0:
        return None
    # Very large values mean "no practical limit".
    if limit >= (1 << 60):
        return None
    return limit / (1024.0 * 1024.0)


def available_memory_mb() -> Optional[float]:
    """Best-effort free memory the process may still use, in MiB.

    Uses the tighter of the cgroup headroom and the host's MemAvailable.
    """
    candidates: list[float] = []
    limit = _read_int(_CGROUP_V2_MAX) or _read_int(_CGROUP_V1_MAX)
    current = _read_int(_CGROUP_V2_CURRENT) or _read_int(_CGROUP_V1_USAGE)
    if limit is not None and 0 < limit < (1 << 60) and current is not None:
        candidates.append(max(0, limit - current) / (1024.0 * 1024.0))
    host_available = _meminfo_mb("MemAvailable")
    if host_available is not None:
        candidates.append(host_available)
    return min(candidates) if candidates else None


def has_memory_for_analysis(minimum_mb: int) -> tuple[bool, str]:
    """Return (ok, human-readable reason)."""
    limit = container_memory_limit_mb()
    available = available_memory_mb()
    if limit is not None and limit < minimum_mb:
        return False, (
            f"This server has only {limit:.0f} MiB of memory. Model analysis needs about "
            f"{minimum_mb} MiB. Use a larger instance to run analysis."
        )
    if available is not None and available < minimum_mb:
        return False, (
            f"Only {available:.0f} MiB of memory is currently free. Model analysis needs about "
            f"{minimum_mb} MiB. Try again after other work finishes, or use a larger instance."
        )
    return True, ""
