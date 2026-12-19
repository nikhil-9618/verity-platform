"""Manifest schema, leakage checks and deterministic group splitting.

A manifest is JSONL. Every row has at least:
  path       audio/video file or face-crop image (absolute, or relative to the manifest)
  label      0 = bona fide / genuine, 1 = spoof / manipulated
  source_id  identity or generator group used to detect split leakage
  split      train | val | test

Video frame manifests also carry ``video_id`` (frames of one video share it) and
``attack`` (manipulation method or TTS/vocoder name). Splits must be disjoint
by ``source_id`` (speaker / person) and, for video, by ``video_id``.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

SPLITS = ("train", "val", "test")


class ManifestError(ValueError):
    """Raised when a manifest violates the schema or split policy."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_sha256(path: str | Path) -> str:
    return _sha256_bytes(Path(path).read_bytes())


def _normalise_row(row: dict, base_dir: Path | None) -> dict:
    out = dict(row)
    for key in ("path", "label", "source_id", "split"):
        if key not in out or out[key] is None or out[key] == "":
            raise ManifestError(f"Manifest row missing '{key}': {row}")
    try:
        out["label"] = int(out["label"])
    except (TypeError, ValueError) as exc:
        raise ManifestError(f"Label must be 0 or 1, got {out['label']!r}") from exc
    if out["label"] not in (0, 1):
        raise ManifestError(f"Label must be 0 or 1, got {out['label']!r}")
    out["source_id"] = str(out["source_id"])
    out["split"] = str(out["split"])
    if out["split"] not in SPLITS:
        raise ManifestError(f"split must be one of {SPLITS}, got {out['split']!r}")
    path = Path(str(out["path"]))
    if not path.is_absolute() and base_dir is not None:
        path = (base_dir / path).resolve()
    out["path"] = str(path)
    if out.get("video_id") is not None:
        out["video_id"] = str(out["video_id"])
    return out


def load_manifest(path: str | Path, *, check_files: bool = True) -> list[dict]:
    """Read a JSONL manifest, resolve relative paths and validate every row."""
    manifest_path = Path(path).resolve()
    if not manifest_path.is_file():
        raise ManifestError(f"Manifest not found: {manifest_path}")
    rows: list[dict] = []
    with manifest_path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ManifestError(f"{manifest_path.name}:{line_no}: invalid JSON ({exc})") from exc
            if not isinstance(raw, dict):
                raise ManifestError(f"{manifest_path.name}:{line_no}: row must be a JSON object")
            try:
                row = _normalise_row(raw, manifest_path.parent)
            except ManifestError as exc:
                raise ManifestError(f"{manifest_path.name}:{line_no}: {exc}") from exc
            if check_files and not Path(row["path"]).is_file():
                raise ManifestError(f"{manifest_path.name}:{line_no}: file not found: {row['path']}")
            rows.append(row)
    if not rows:
        raise ManifestError(f"Manifest is empty: {manifest_path}")
    return rows


def write_manifest(
    path: str | Path,
    rows: Iterable[dict],
    *,
    relative_to: str | Path | None = None,
) -> tuple[Path, str]:
    """Write rows deterministically and return (path, sha256)."""
    manifest_path = Path(path).resolve()
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    base = Path(relative_to).resolve() if relative_to else manifest_path.parent
    normalised: list[dict] = []
    for raw in rows:
        row = dict(raw)
        for key in ("path", "label", "source_id", "split"):
            if key not in row or row[key] is None or row[key] == "":
                raise ManifestError(f"Manifest row missing '{key}': {raw}")
        file_path = Path(str(row["path"])).resolve()
        try:
            row["path"] = file_path.relative_to(base).as_posix()
        except ValueError:
            row["path"] = str(file_path)
        normalised.append(row)
    normalised.sort(
        key=lambda r: (
            str(r["split"]),
            str(r["source_id"]),
            str(r.get("video_id", "")),
            int(r.get("frame_index", -1)) if str(r.get("frame_index", "")).lstrip("-").isdigit() else -1,
            str(r["path"]),
        )
    )
    payload = "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in normalised)
    manifest_path.write_text(payload, encoding="utf-8")
    return manifest_path, _sha256_bytes(payload.encode("utf-8"))


def summarize_rows(rows: list[dict]) -> dict[str, Any]:
    """Counts by split, label, source, video and attack."""
    counts: dict[str, dict[str, int]] = {}
    attacks: dict[str, dict[str, int]] = {}
    for split in SPLITS:
        split_rows = [r for r in rows if r["split"] == split]
        if not split_rows:
            continue
        counts[split] = {
            "total": len(split_rows),
            "label_0": sum(1 for r in split_rows if int(r["label"]) == 0),
            "label_1": sum(1 for r in split_rows if int(r["label"]) == 1),
            "source_ids": len({str(r["source_id"]) for r in split_rows}),
        }
        if any(r.get("video_id") for r in split_rows):
            counts[split]["video_ids"] = len({str(r.get("video_id")) for r in split_rows if r.get("video_id")})
        if any(r.get("attack") for r in split_rows):
            attacks[split] = dict(
                sorted(Counter(str(r.get("attack", "unknown")) for r in split_rows if r.get("attack")).items())
            )
    result: dict[str, Any] = {"counts": counts, "total_rows": len(rows)}
    if attacks:
        result["attack_counts"] = attacks
    return result


def validate_rows(
    rows: list[dict],
    *,
    require_val: bool = True,
    require_test: bool = True,
    require_both_classes: tuple[str, ...] = ("val", "test"),
    group_field: str | None = "video_id",
) -> dict[str, Any]:
    """Reject empty splits, class-free val/test splits and split leakage.

    Leakage is checked on ``source_id`` always. When ``group_field`` is set and
    present in the rows (for example ``video_id``), that field is also checked
    so frames of one video can never appear in two splits.
    """
    if not rows:
        raise ManifestError("Manifest is empty")
    by_split: dict[str, list[dict]] = defaultdict(list)
    for idx, raw in enumerate(rows):
        row = _normalise_row(raw, None)
        rows[idx] = row
        by_split[row["split"]].append(row)

    for split, required in (("train", False), ("val", require_val), ("test", require_test)):
        if required and not by_split.get(split):
            raise ManifestError(f"Manifest has no rows in required split '{split}'")

    for split in SPLITS:
        split_rows = by_split.get(split)
        if not split_rows:
            continue
        labels = {int(r["label"]) for r in split_rows}
        if split in require_both_classes and labels != {0, 1}:
            raise ManifestError(f"Split '{split}' must contain both classes, got labels {sorted(labels)}")

    source_splits: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        source_splits[row["source_id"]].add(row["split"])
    leaked_sources = {key: sorted(v) for key, v in source_splits.items() if len(v) > 1}

    leaked_groups: dict[str, list[str]] = {}
    if group_field:
        group_splits: dict[str, set[str]] = defaultdict(set)
        for row in rows:
            value = row.get(group_field)
            if value not in (None, ""):
                group_splits[str(value)].add(row["split"])
        leaked_groups = {key: sorted(v) for key, v in group_splits.items() if len(v) > 1}

    audit = {
        "source_leakage": {k: leaked_sources[k] for k in sorted(leaked_sources)[:20]},
        "source_leakage_count": len(leaked_sources),
        "group_field": group_field,
        "group_leakage": {k: leaked_groups[k] for k in sorted(leaked_groups)[:20]},
        "group_leakage_count": len(leaked_groups),
    }
    if leaked_sources:
        examples = ", ".join(f"{k}:{v}" for k, v in list(audit["source_leakage"].items())[:5])
        raise ManifestError(f"Source leakage across splits: {examples}")
    if leaked_groups:
        examples = ", ".join(f"{k}:{v}" for k, v in list(audit["group_leakage"].items())[:5])
        raise ManifestError(f"{group_field} leakage across splits: {examples}")
    return audit


def assign_group_splits(
    rows: list[dict],
    *,
    ratios: dict[str, float],
    seed: int = 42,
    group_field: str = "source_id",
    require_both_classes: bool = True,
) -> tuple[list[dict], dict[str, str]]:
    """Assign whole groups to splits deterministically (hash order, fixed seed).

    Groups are never broken across splits. Every group goes to the split with
    the largest remaining row-count deficit. This is used only for datasets
    that have no official train/val/test partition for all rows.
    """
    if not rows:
        raise ManifestError("Cannot split an empty manifest")
    if not ratios or any(v < 0 for v in ratios.values()) or abs(sum(ratios.values()) - 1.0) > 1e-6:
        raise ManifestError("Split ratios must be non-negative and sum to 1.0")
    unknown = set(ratios) - set(SPLITS)
    if unknown:
        raise ManifestError(f"Unknown split names: {sorted(unknown)}")

    groups: dict[str, list[int]] = defaultdict(list)
    for idx, row in enumerate(rows):
        value = row.get(group_field)
        if value in (None, ""):
            raise ManifestError(f"Row {idx} has no '{group_field}' value for grouped splitting")
        groups[str(value)].append(idx)

    ordered_groups = sorted(
        groups,
        key=lambda g: hashlib.sha256(f"{seed}:{g}".encode("utf-8")).hexdigest(),
    )
    total = len(rows)
    active = [split for split in ratios if ratios[split] > 0]
    target = {split: total * ratios[split] for split in active}
    assigned = {split: 0 for split in active}
    split_map: dict[str, str] = {}
    out = [dict(r) for r in rows]
    for group in ordered_groups:
        indices = groups[group]
        split = max(active, key=lambda s: (target[s] - assigned[s], -active.index(s)))
        split_map[group] = split
        assigned[split] += len(indices)
        for idx in indices:
            out[idx]["split"] = split

    for split, equity in ratios.items():
        if equity > 0 and assigned[split] == 0:
            raise ManifestError(f"Grouped split produced no rows for split '{split}'")
    if require_both_classes:
        for split in active:
            labels = {int(r["label"]) for r in out if r["split"] == split}
            if labels != {0, 1}:
                raise ManifestError(
                    f"Split '{split}' lacks both classes after grouped split (labels {sorted(labels)}). "
                    "Use a grouping where each group contains both classes, or provide an official split."
                )
    return out, dict(sorted(split_map.items()))


def apply_split_map(
    rows: list[dict],
    split_map: dict[str, str],
    *,
    group_field: str = "source_id",
) -> list[dict]:
    """Apply an existing group -> split mapping (for example a saved split file)."""
    out: list[dict] = []
    missing: set[str] = set()
    for row in rows:
        group = str(row.get(group_field, ""))
        if group not in split_map:
            missing.add(group)
            continue
        new_row = dict(row)
        new_row["split"] = split_map[group]
        out.append(new_row)
    if missing:
        raise ManifestError(f"Split map is missing {len(missing)} groups, for example {sorted(missing)[:5]}")
    return out
