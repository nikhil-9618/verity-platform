#!/usr/bin/env python3
"""Delete expired media, its analysis jobs and private evidence files.

This is the same routine run by the Celery beat schedule. It skips media with
jobs still QUEUED or RUNNING and records a hash-chained audit entry for each
deleted item.

Usage:
  .venv/bin/python scripts/cleanup_expired.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT / "backend"), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from app.core.timeutil import iso, utcnow  # noqa: E402
from app.services.retention import expire_old_media  # noqa: E402


def main() -> int:
    try:
        removed = expire_old_media()
    except Exception as exc:  # noqa: BLE001
        print(f"cleanup failed: {exc}", file=sys.stderr)
        return 1
    print(f"[{iso(utcnow())}] removed {removed} expired media item(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
