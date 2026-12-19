"""Build evaluation/training manifests from locally licensed real datasets.

No dataset is downloaded here and no raw data is redistributed. Point the CLI
at an existing, licensed copy of a dataset. Each adapter documents its expected
layout, writes a JSONL manifest and a ``<manifest>.meta.json`` provenance file,
and refuses to write a manifest with split leakage.

Commands (see docs/BENCHMARK_PROTOCOL.md):
  python -m ml.shared.datasets.prepare asvspoof2019-la --raw-root /data/ASVspoof2019 --out datasets/manifests/asvspoof2019_la.jsonl
  python -m ml.shared.datasets.prepare asvspoof2021 --raw-root /data/ASVspoof2021_LA --keys-file /data/keys/LA/CM/trial_metadata.txt --track la --out datasets/manifests/asvspoof2021_la_eval.jsonl
  python -m ml.shared.datasets.prepare wavefake --raw-root /data/WaveFake --out datasets/manifests/wavefake.jsonl
  python -m ml.shared.datasets.prepare ffpp --raw-root /data/FaceForensics++ --out datasets/manifests/ffpp.jsonl
  python -m ml.shared.datasets.prepare celebdff --raw-root /data/Celeb-DF-v2 --out datasets/manifests/celebdff.jsonl
  python -m ml.shared.datasets.prepare dfdc --raw-root /data/DFDC --metadata /data/DFDC/metadata.json --out datasets/manifests/dfdc.jsonl

Video adapters extract aligned face crops with the same detector and alignment
used at inference time. The frame manifests are consumed by
ml.video.training.train_video and ml.shared.evaluation.benchmark.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.shared.datasets.manifest import (  # noqa: E402
    ManifestError,
    apply_split_map,
    assign_group_splits,
    summarize_rows,
    validate_rows,
    write_manifest,
)

DATASET_INFO: dict[str, dict[str, str]] = {
    "asvspoof2019_la": {
        "name": "ASVspoof 2019 Logical Access (LA)",
        "modality": "audio",
        "license": "ASVspoof 2019 database terms (access agreement); not redistributed here.",
        "source": "https://www.asvspoof.org/asvspoof2019",
    },
    "asvspoof2021_la": {
        "name": "ASVspoof 2021 Logical Access (LA) evaluation set",
        "modality": "audio",
        "license": "Open Data Commons Attribution Licence (ODC-By) per asvspoof.org; keys from asvspoof.org.",
        "source": "https://www.asvspoof.org/asvspoof2021",
    },
    "asvspoof2021_df": {
        "name": "ASVspoof 2021 Speech Deepfake (DF) evaluation set",
        "modality": "audio",
        "license": "Open Data Commons Attribution Licence (ODC-By) per asvspoof.org; keys from asvspoof.org.",
        "source": "https://www.asvspoof.org/asvspoof2021",
    },
    "wavefake": {
        "name": "WaveFake",
        "modality": "audio",
        "license": "See the WaveFake Zenodo record / repository terms; real audio is derived from LJSpeech (public domain).",
        "source": "https://zenodo.org/records/5642702",
    },
    "ffpp": {
        "name": "FaceForensics++",
        "modality": "video",
        "license": "FaceForensics++ research licence; requires a request/agreement with TUM.",
        "source": "https://github.com/ondyari/FaceForensics",
    },
    "celebdff": {
        "name": "Celeb-DF (v2)",
        "modality": "video",
        "license": "Celeb-DF research licence; request access from the authors.",
        "source": "https://github.com/yuezunli/celeb-deepfakeforensics",
    },
    "dfdc": {
        "name": "Deepfake Detection Challenge (DFDC)",
        "modality": "video",
        "license": "DFDC dataset terms (Meta / Kaggle); not redistributed here.",
        "source": "https://ai.meta.com/datasets/dfdc/",
    },
}

AUDIO_EXTS = {".wav", ".flac", ".mp3", ".m4a", ".ogg"}
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}


class PrepareError(ValueError):
    """Raised when the local dataset layout does not match an adapter."""


def _file_fingerprint(path: Path) -> dict[str, str]:
    return {"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def _sorted_files(root: Path, exts: set[str]) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in exts)


def _audio_index(raw_root: Path) -> tuple[dict[str, Path], int]:
    index: dict[str, Path] = {}
    duplicates = 0
    for path in _sorted_files(raw_root, AUDIO_EXTS):
        if path.stem in index:
            duplicates += 1
            continue
        index[path.stem] = path
    return index, duplicates


def _sequences_from_ratio(value: str) -> dict[str, float]:
    parts = [float(v) for v in value.split(",")]
    if len(parts) != 3 or any(v < 0 for v in parts) or abs(sum(parts) - 1.0) > 1e-6:
        raise PrepareError("--ratios must be three comma-separated numbers that sum to 1.0 (train,val,test)")
    return {"train": parts[0], "val": parts[1], "test": parts[2]}


# ---------------------------------------------------------------------------
# Audio adapters
# ---------------------------------------------------------------------------


def build_asvspoof2019(raw_root: str | Path) -> tuple[list[dict], dict[str, Any]]:
    """ASVspoof 2019 LA: official train/dev/eval protocols mapped to train/val/test."""
    root = Path(raw_root).resolve()
    if not root.is_dir():
        raise PrepareError(f"ASVspoof 2019 root not found: {root}")
    protocols = {
        "train": "ASVspoof2019.LA.cm.train.trn.txt",
        "val": "ASVspoof2019.LA.cm.dev.trn.txt",
        "test": "ASVspoof2019.LA.cm.eval.trn.txt",
    }
    protocol_files: dict[str, Path] = {}
    for split, name in protocols.items():
        matches = sorted(root.rglob(name))
        if not matches:
            raise PrepareError(
                f"ASVspoof 2019 LA protocol '{name}' not found under {root}. "
                "Expected the official ASVspoof2019_LA_cm_protocols directory."
            )
        protocol_files[split] = matches[0]

    index, duplicates = _audio_index(root)
    if not index:
        raise PrepareError(f"No audio files (.flac/.wav) found under {root}")

    rows: list[dict] = []
    missing: list[str] = []
    for split, protocol_path in protocol_files.items():
        with protocol_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                tokens = line.split()
                if not tokens:
                    continue
                if len(tokens) < 5:
                    raise PrepareError(f"Unexpected protocol line in {protocol_path.name}: {line.strip()}")
                speaker, trial_id, attack_id, label_token = tokens[0], tokens[1], tokens[3], tokens[4].lower()
                if label_token not in ("bonafide", "spoof"):
                    raise PrepareError(f"Unknown label '{label_token}' in {protocol_path.name}")
                audio_path = index.get(trial_id)
                if audio_path is None:
                    missing.append(trial_id)
                    continue
                label = 0 if label_token == "bonafide" else 1
                rows.append(
                    {
                        "path": str(audio_path),
                        "label": label,
                        "source_id": f"vctk:spk:{speaker}",
                        "split": split,
                        "attack": "bonafide" if label == 0 else attack_id,
                        "utterance_id": trial_id,
                        "speaker_id": speaker,
                    }
                )
    if missing:
        raise PrepareError(
            f"ASVspoof 2019: {len(missing)} protocol trials have no audio file (for example {missing[:5]}). "
            "Check that all train/dev/eval flac folders are present."
        )

    audit = validate_rows(rows, require_val=True, require_test=True, require_both_classes=("val", "test"), group_field=None)
    info = {
        "dataset_id": "asvspoof2019_la",
        "split_policy": "official ASVspoof 2019 LA train/dev/eval protocols mapped to train/val/test; speaker-disjoint",
        "source_files": [_file_fingerprint(p) for p in protocol_files.values()],
        "duplicate_stems_ignored": duplicates,
        "leakage_audit": audit,
        "notes": [
            "Uses the official protocol files (speaker ID, trial ID, system ID, label) and the original FLAC files.",
            "The official evaluation split uses attack algorithms (A07-A19) that are not in train/dev (A01-A06). "
            "Report test metrics as unseen-attack results.",
            "The evaluation plan forbids using evaluation data for score normalisation or calibration. Fit temperature and "
            "thresholds on the val (dev) split only.",
        ],
    }
    return rows, info


def _find_2021_keys(raw_root: Path, track: str, keys_file: str | Path | None) -> Path:
    if keys_file:
        candidate = Path(keys_file).resolve()
        if candidate.is_dir():
            candidates = [candidate / "trial_metadata.txt"] + sorted(candidate.rglob("trial_metadata.txt"))
            for item in candidates:
                if item.is_file():
                    return item
            raise PrepareError(f"trial_metadata.txt not found under {candidate}")
        if not candidate.is_file():
            raise PrepareError(f"ASVspoof 2021 key file not found: {candidate}")
        return candidate
    matches = sorted(p for p in raw_root.rglob("trial_metadata.txt") if p.is_file())
    if not matches:
        raise PrepareError(
            "ASVspoof 2021 trial_metadata.txt not found under --raw-root. "
            "Download the official keys archive and pass --keys-file /path/to/keys/<TRACK>/CM/trial_metadata.txt."
        )
    tagged = [p for p in matches if f"/{track.upper()}/" in p.as_posix().upper()]
    if len(tagged) == 1:
        return tagged[0]
    if len(matches) == 1:
        return matches[0]
    raise PrepareError(
        f"Several trial_metadata.txt files found; pass --keys-file explicitly. Matches: {[str(p) for p in matches[:5]]}"
    )


def build_asvspoof2021(
    raw_root: str | Path,
    *,
    track: str = "la",
    keys_file: str | Path | None = None,
    subsets: tuple[str, ...] = ("eval",),
) -> tuple[list[dict], dict[str, Any]]:
    """ASVspoof 2021 LA or DF: evaluation-only manifest (split=test)."""
    track = track.lower()
    if track not in ("la", "df"):
        raise PrepareError("ASVspoof 2021 track must be 'la' or 'df'")
    root = Path(raw_root).resolve()
    if not root.is_dir():
        raise PrepareError(f"ASVspoof 2021 root not found: {root}")
    key_path = _find_2021_keys(root, track, keys_file)
    index, duplicates = _audio_index(root)
    if not index:
        raise PrepareError(f"No audio files found under {root}")

    allowed_subsets = set(subsets)
    rows: list[dict] = []
    missing: list[str] = []
    ignored_subsets: set[str] = set()
    with key_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            tokens = line.split()
            if not tokens:
                continue
            if len(tokens) < 8:
                raise PrepareError(f"Unexpected ASVspoof 2021 metadata line: {line.strip()}")
            speaker, trial_id, codec, attack_id = tokens[0], tokens[1], tokens[2], tokens[4]
            label_token = tokens[5].lower()
            subset = tokens[7].lower()
            if label_token not in ("bonafide", "spoof"):
                raise PrepareError(f"Unknown label '{label_token}' in {key_path.name}")
            if subset not in allowed_subsets:
                ignored_subsets.add(subset)
                continue
            audio_path = index.get(trial_id)
            if audio_path is None:
                missing.append(trial_id)
                continue
            rows.append(
                {
                    "path": str(audio_path),
                    "label": 0 if label_token == "bonafide" else 1,
                    "source_id": f"spk:{speaker}",
                    "split": "test",
                    "attack": "bonafide" if label_token == "bonafide" else attack_id,
                    "utterance_id": trial_id,
                    "speaker_id": speaker,
                    "codec": codec,
                    "subset": subset,
                }
            )
    if missing:
        raise PrepareError(
            f"ASVspoof 2021 {track.upper()}: {len(missing)} key trials have no audio file (for example {missing[:5]})."
        )
    if not rows:
        raise PrepareError(f"No ASVspoof 2021 rows matched subsets {sorted(allowed_subsets)} in {key_path}")

    audit = validate_rows(rows, require_val=False, require_test=True, require_both_classes=("test",), group_field=None)
    info = {
        "dataset_id": f"asvspoof2021_{track}",
        "split_policy": "official ASVspoof 2021 evaluation keys; evaluation-only (split=test), no train or val partition",
        "subsets": sorted(allowed_subsets),
        "ignored_subsets": sorted(ignored_subsets),
        "source_files": [_file_fingerprint(key_path)],
        "duplicate_stems_ignored": duplicates,
        "leakage_audit": audit,
        "notes": [
            "ASVspoof 2021 provides evaluation data only. Do not fit temperature or thresholds on this manifest.",
            "Calibrate on ASVspoof 2019 validation data first, then pass that evaluation record with --calibration-json.",
            "This follows the ASVspoof 2021 rule that evaluation data must not be used for score normalisation or calibration.",
        ],
    }
    return rows, info


def _speaker_key(stem: str) -> str:
    match = re.search(r"(LJ\d{3})", stem, flags=re.IGNORECASE)
    if match:
        return match.group(1).upper()
    return stem.split("-")[0].split("_")[0]


def build_wavefake(
    raw_root: str | Path,
    *,
    real_dir: str | Path | None = None,
    fake_dir: str | Path | None = None,
    seed: int = 42,
    ratios: str = "0.7,0.15,0.15",
    split_map_file: str | Path | None = None,
) -> tuple[list[dict], dict[str, Any], dict[str, str]]:
    """WaveFake: real LJSpeech audio and generated audio per vocoder/generator.

    Rows are grouped by LJSpeech speaker ID (shared by the real file and its
    generated versions) and split deterministically by speaker, so no speaker
    appears in more than one split.
    """
    root = Path(raw_root).resolve()
    if not root.is_dir():
        raise PrepareError(f"WaveFake root not found: {root}")
    real_root = Path(real_dir).resolve() if real_dir else None
    if real_root is None:
        for name in ("original_audio", "original", "real", "LJSpeech"):
            candidate = root / name
            if candidate.is_dir():
                real_root = candidate
                break
    fake_root = Path(fake_dir).resolve() if fake_dir else None
    if fake_root is None:
        for name in ("generated_audio", "generated", "fake"):
            candidate = root / name
            if candidate.is_dir():
                fake_root = candidate
                break
    if real_root is None or not real_root.is_dir():
        raise PrepareError(
            "WaveFake real-audio directory not found. Pass --real-dir (for example /data/WaveFake/original_audio)."
        )
    if fake_root is None or not fake_root.is_dir():
        raise PrepareError(
            "WaveFake generated-audio directory not found. Pass --fake-dir (for example /data/WaveFake/generated_audio)."
        )

    real_files = _sorted_files(real_root, AUDIO_EXTS)
    fake_files = _sorted_files(fake_root, AUDIO_EXTS)
    if not real_files or not fake_files:
        raise PrepareError("WaveFake needs both real audio files and generated audio files")

    rows: list[dict] = []
    for path in real_files:
        speaker = _speaker_key(path.stem)
        rows.append(
            {
                "path": str(path),
                "label": 0,
                "source_id": f"ljsp:spk:{speaker}",
                "attack": "bonafide",
                "speaker_id": speaker,
                "split": "",
            }
        )
    generators: set[str] = set()
    for path in fake_files:
        rel = path.relative_to(fake_root)
        generator = rel.parts[0] if len(rel.parts) >= 2 else fake_root.name
        generators.add(generator)
        speaker = _speaker_key(path.stem)
        rows.append(
            {
                "path": str(path),
                "label": 1,
                "source_id": f"ljsp:spk:{speaker}",
                "attack": generator,
                "speaker_id": speaker,
                "generator": generator,
                "split": "",
            }
        )

    if split_map_file:
        mapping = json.loads(Path(split_map_file).read_text(encoding="utf-8"))
        rows = apply_split_map(rows, {str(k): str(v) for k, v in mapping.items()}, group_field="source_id")
        policy = f"custom speaker-disjoint split map from {Path(split_map_file).name}"
        split_map: dict[str, str] = {str(k): str(v) for k, v in mapping.items()}
    else:
        rows, split_map = assign_group_splits(
            rows,
            ratios=_sequences_from_ratio(ratios),
            seed=seed,
            group_field="source_id",
        )
        policy = (
            f"deterministic speaker-disjoint split: groups=source_id (LJSpeech speaker, shared by real and fake), "
            f"ratios train/val/test={ratios}, seed={seed}; this is a project split, not an official WaveFake split"
        )
    audit = validate_rows(rows, require_val=True, require_test=True, require_both_classes=("val", "test"), group_field=None)
    info = {
        "dataset_id": "wavefake",
        "split_policy": policy,
        "split_map": split_map,
        "generators": sorted(generators),
        "source_files": [],
        "leakage_audit": audit,
        "notes": [
            "Real audio and generated audio for the same speaker stay in the same split. Generators in the test split are "
            "seen in training; test metrics therefore measure unseen speakers, not unseen vocoders.",
            "The split is our deterministic speaker-disjoint split. It is not the WaveFake authors' original file list.",
        ],
    }
    return rows, info, split_map


# ---------------------------------------------------------------------------
# Video adapters (video-level items first, then face-crop extraction)
# ---------------------------------------------------------------------------


def _require_video_file(path: Path, missing: list[str]) -> None:
    if not path.is_file():
        missing.append(str(path))


def collect_ffpp(
    raw_root: str | Path,
    *,
    compression: str = "c23",
    methods: tuple[str, ...] = ("Deepfakes", "Face2Face", "FaceSwap", "NeuralTextures"),
) -> tuple[list[dict], dict[str, Any]]:
    """FaceForensics++ video items from the official train/val/test JSON pairs.

    Pair format: [original_id, manipulated_id]. Original videos come from
    original_sequences/youtube/<compression>/videos and manipulated videos from
    manipulated_sequences/<method>/<compression>/videos.
    """
    root = Path(raw_root).resolve()
    if not root.is_dir():
        raise PrepareError(f"FaceForensics++ root not found: {root}")
    split_files: dict[str, Path] = {}
    for split in ("train", "val", "test"):
        found = None
        for candidate in (root / f"{split}.json", root / "splits" / f"{split}.json", root / "dataset" / "splits" / f"{split}.json"):
            if candidate.is_file():
                found = candidate
                break
        if found is None:
            matches = sorted(root.rglob(f"{split}.json"))
            if matches:
                found = matches[0]
        if found is None:
            raise PrepareError(f"FaceForensics++ split file '{split}.json' not found under {root}")
        split_files[split] = found

    original_dirs = []
    for candidate in (
        root / "original_sequences" / "youtube" / compression / "videos",
        root / "original_sequences" / "youtube" / "raw" / "videos" if compression == "raw" else root / "original_sequences" / "youtube" / compression / "videos",
        root / "original_sequences" / compression / "videos",
    ):
        if candidate.is_dir() and candidate not in original_dirs:
            original_dirs.append(candidate)
    if not original_dirs:
        raise PrepareError(
            f"FaceForensics++ original videos not found. Expected original_sequences/youtube/{compression}/videos under {root}."
        )

    method_dirs: dict[str, Path] = {}
    manip_base = root / "manipulated_sequences"
    if not manip_base.is_dir():
        raise PrepareError(f"FaceForensics++ manipulated_sequences directory not found under {root}")
    available = {p.name.lower(): p for p in manip_base.iterdir() if p.is_dir()}
    for method in methods:
        directory = available.get(method.lower())
        if directory is None:
            raise PrepareError(
                f"FaceForensics++ manipulation method '{method}' not found under {manip_base}. Available: {sorted(available)}"
            )
        video_dir = directory / compression / "videos"
        if not video_dir.is_dir():
            raise PrepareError(f"FaceForensics++ video folder not found: {video_dir}")
        method_dirs[method] = video_dir

    def parse_pairs(data: Any) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        if isinstance(data, list):
            if len(data) == 2 and all(isinstance(v, str) for v in data):
                pairs.append((data[0], data[1]))
            else:
                for item in data:
                    pairs.extend(parse_pairs(item))
        elif isinstance(data, dict):
            for value in data.values():
                pairs.extend(parse_pairs(value))
        return pairs

    rows: list[dict] = []
    missing: list[str] = []
    seen_real: set[tuple[str, str]] = set()
    split_pairs: dict[str, list[tuple[str, str]]] = {}
    for split, split_file in split_files.items():
        pairs = sorted(set(parse_pairs(json.loads(split_file.read_text(encoding="utf-8")))))
        if not pairs:
            raise PrepareError(f"No video pairs found in {split_file}")
        split_pairs[split] = pairs
        for original_id, manipulated_id in pairs:
            if (split, original_id) not in seen_real:
                seen_real.add((split, original_id))
                real_path = next((d / f"{original_id}.mp4" for d in original_dirs if (d / f"{original_id}.mp4").is_file()), original_dirs[0] / f"{original_id}.mp4")
                _require_video_file(real_path, missing)
                rows.append(
                    {
                        "path": str(real_path),
                        "label": 0,
                        "source_id": f"ffpp:orig:{original_id}",
                        "split": split,
                        "video_id": f"original:{original_id}",
                        "attack": "original",
                    }
                )
            for method in methods:
                fake_path = method_dirs[method] / f"{manipulated_id}.mp4"
                _require_video_file(fake_path, missing)
                rows.append(
                    {
                        "path": str(fake_path),
                        "label": 1,
                        "source_id": f"ffpp:orig:{original_id}",
                        "split": split,
                        "video_id": f"{method}:{manipulated_id}",
                        "attack": method,
                    }
                )
    if missing:
        raise PrepareError(
            f"FaceForensics++: {len(missing)} listed videos are missing (for example {missing[:4]}). "
            "Check --compression, --methods and the extracted videos folder."
        )
    audit = validate_rows(rows, require_val=True, require_test=True, require_both_classes=("val", "test"), group_field="video_id")
    info = {
        "dataset_id": "ffpp",
        "split_policy": "official FaceForensics++ train/val/test JSON pair lists (pair = [original_id, manipulated_id]); source_id is the original video id",
        "compression": compression,
        "methods": list(methods),
        "source_files": [_file_fingerprint(p) for p in split_files.values()],
        "leakage_audit": audit,
        "notes": [
            "Original and manipulated videos from the same source share source_id; all frames of a video share video_id.",
            "Frames are face crops extracted with the deployment face detector and alignment (YuNet + 5-point alignment).",
        ],
    }
    return rows, info


def _first_video_dir(base: Path) -> Path | None:
    for candidate in (base / "videos", base):
        if candidate.is_dir() and any(p.is_file() and p.suffix.lower() in VIDEO_EXTS for p in candidate.rglob("*")):
            return candidate
    return None


def _celebdff_identity(stem: str) -> str:
    match = re.search(r"(id\d+)", stem, flags=re.IGNORECASE)
    if match:
        return match.group(1).lower()
    return "yt:" + stem.split("_")[0].split("-")[0]


def collect_celebdff(
    raw_root: str | Path,
    *,
    seed: int = 42,
    ratios: str = "0.8,0.2,0.0",
) -> tuple[list[dict], dict[str, Any], dict[str, str]]:
    """Celeb-DF v2 video items.

    If List_of_testing_videos.txt exists, those videos form the official test
    split. Every identity that appears in that test list is excluded from the
    remaining data; leftover identities are split into train/val by identity.
    Without the list, all identities are split 70/15/15.
    """
    root = Path(raw_root).resolve()
    if not root.is_dir():
        raise PrepareError(f"Celeb-DF root not found: {root}")
    containers = [
        ("Celeb-real", 0, "original"),
        ("YouTube-real", 0, "youtube-real"),
        ("Celeb-synthesis", 1, "synthesis"),
    ]
    rows: list[dict] = []
    for folder, label, attack in containers:
        base = root / folder
        video_dir = _first_video_dir(base) if base.is_dir() else None
        if video_dir is None:
            raise PrepareError(f"Celeb-DF folder '{folder}' with videos not found under {root}")
        video_files = _sorted_files(video_dir, VIDEO_EXTS)
        if not video_files:
            raise PrepareError(f"No videos found in {video_dir}")
        for path in video_files:
            stem = path.stem
            rows.append(
                {
                    "path": str(path),
                    "label": label,
                    "source_id": f"celebdff:{_celebdff_identity(stem)}",
                    "split": "",
                    "video_id": stem,
                    "attack": attack,
                    "collection": folder,
                }
            )
    if not rows:
        raise PrepareError(f"No Celeb-DF videos found under {root}")

    test_list_path = root / "List_of_testing_videos.txt"
    source_files: list[dict[str, str]] = []
    dropped_test_identity_rows = 0
    if test_list_path.is_file():
        source_files.append(_file_fingerprint(test_list_path))
        test_entries: dict[str, int] = {}
        for line in test_list_path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if len(parts) < 2:
                continue
            label_token, rel = parts[0], parts[-1].replace("\\", "/")
            stem = Path(rel).stem
            if label_token not in ("0", "1"):
                raise PrepareError(f"Unexpected label in {test_list_path.name}: {line.strip()}")
            test_entries[stem] = int(label_token)
        if not test_entries:
            raise PrepareError(f"{test_list_path} has no usable lines")
        by_stem = {row["video_id"]: row for row in rows}
        unknown = sorted(set(test_entries) - set(by_stem))
        if unknown:
            raise PrepareError(f"Celeb-DF test list references videos not found in folders (for example {unknown[:5]})")
        for stem, expected_label in test_entries.items():
            row = by_stem[stem]
            if int(row["label"]) != expected_label:
                raise PrepareError(
                    f"Celeb-DF test list label for {stem} is {expected_label}, but folder '{row['collection']}' implies {row['label']}"
                )
            row["split"] = "test"
        test_groups = {row["source_id"] for row in rows if row["split"] == "test"}
        remaining = []
        for row in rows:
            if row["split"] == "test":
                continue
            if row["source_id"] in test_groups:
                dropped_test_identity_rows += 1
                continue
            remaining.append(row)
        assigned, split_map = assign_group_splits(
            remaining,
            ratios=_sequences_from_ratio(ratios),
            seed=seed,
            group_field="source_id",
        )
        rows = [r for r in rows if r["split"] == "test"] + assigned
        policy = (
            "official Celeb-DF test list (List_of_testing_videos.txt) for test; identities present in the test list are "
            f"removed from train/val; remaining identities split train/val={ratios.rsplit(',', 1)[0]}, seed={seed}"
        )
        note = (
            f"{dropped_test_identity_rows} train/val candidate rows were dropped because their identity appears in the official test list."
        )
    else:
        rows, split_map = assign_group_splits(
            rows,
            ratios={"train": 0.7, "val": 0.15, "test": 0.15},
            seed=seed,
            group_field="source_id",
        )
        policy = f"no List_of_testing_videos.txt found; deterministic 70/15/15 identity-disjoint split, seed={seed}"
        note = "The official test list was not found. Results on this custom split are not comparable to Celeb-DF papers."

    audit = validate_rows(rows, require_val=True, require_test=True, require_both_classes=("val", "test"), group_field="video_id")
    info = {
        "dataset_id": "celebdff",
        "split_policy": policy,
        "split_map": split_map,
        "source_files": source_files,
        "leakage_audit": audit,
        "notes": [
            "source_id is the first 'idXXXXX' identity in the filename, shared by real and synthesized videos of that identity.",
            note,
        ],
    }
    return rows, info, split_map


def collect_dfdc(
    raw_root: str | Path,
    *,
    metadata_paths: list[str] | None = None,
    seed: int = 42,
    ratios: str = "0.7,0.15,0.15",
    split_map_file: str | Path | None = None,
) -> tuple[list[dict], dict[str, Any], dict[str, str]]:
    """DFDC video items from metadata.json files (label REAL/FAKE, original)."""
    root = Path(raw_root).resolve()
    if not root.is_dir():
        raise PrepareError(f"DFDC root not found: {root}")
    if metadata_paths:
        metas = [Path(p).resolve() for p in metadata_paths]
    else:
        metas = sorted(p for p in root.rglob("metadata.json") if p.is_file())
    if not metas:
        raise PrepareError(
            "No DFDC metadata.json files found. Pass --metadata for each dfdc_train_part_*/metadata.json or the main metadata.json."
        )
    index: dict[str, Path] | None = None
    rows: list[dict] = []
    seen_videos: set[str] = set()
    untraceable_fakes = 0
    source_files: list[dict[str, str]] = []
    for meta_path in metas:
        if not meta_path.is_file():
            raise PrepareError(f"DFDC metadata file not found: {meta_path}")
        source_files.append(_file_fingerprint(meta_path))
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise PrepareError(f"Unexpected DFDC metadata format in {meta_path}")
        for filename, entry in sorted(data.items()):
            if not isinstance(entry, dict):
                continue
            label_token = str(entry.get("label", "")).upper()
            if label_token not in ("REAL", "FAKE"):
                continue
            candidate = meta_path.parent / filename
            if not candidate.is_file():
                if index is None:
                    index = {p.name: p for p in _sorted_files(root, VIDEO_EXTS)}
                candidate = index.get(filename, candidate)
            if not candidate.is_file():
                raise PrepareError(f"DFDC video listed in {meta_path.name} is missing: {filename}")
            stem = Path(filename).stem
            if stem in seen_videos:
                raise PrepareError(f"DFDC video listed more than once: {filename}")
            seen_videos.add(stem)
            label = 0 if label_token == "REAL" else 1
            original = entry.get("original")
            if isinstance(original, str) and original.strip():
                group = Path(original).stem
            else:
                group = stem
                if label == 1:
                    untraceable_fakes += 1
            rows.append(
                {
                    "path": str(candidate.resolve()),
                    "label": label,
                    "source_id": f"dfdc:orig:{group}",
                    "split": "",
                    "video_id": stem,
                    "attack": "original" if label == 0 else "manipulated",
                    "original_id": group,
                }
            )
    if not rows:
        raise PrepareError("No labelled REAL/FAKE DFDC entries found in the metadata files")

    if split_map_file:
        mapping = json.loads(Path(split_map_file).read_text(encoding="utf-8"))
        rows = apply_split_map(rows, {str(k): str(v) for k, v in mapping.items()}, group_field="source_id")
        policy = f"custom identity-disjoint split map from {Path(split_map_file).name}"
        split_map = {str(k): str(v) for k, v in mapping.items()}
    else:
        rows, split_map = assign_group_splits(
            rows,
            ratios=_sequences_from_ratio(ratios),
            seed=seed,
            group_field="source_id",
        )
        policy = (
            "deterministic group-disjoint split by source_id (original real video id), "
            f"ratios train/val/test={ratios}, seed={seed}"
        )
    audit = validate_rows(rows, require_val=True, require_test=True, require_both_classes=("val", "test"), group_field="video_id")
    info = {
        "dataset_id": "dfdc",
        "split_policy": policy,
        "split_map": split_map,
        "source_files": source_files,
        "untraceable_fakes": untraceable_fakes,
        "leakage_audit": audit,
        "notes": [
            "DFDC metadata has no manipulation-method field; attack is recorded only as 'original' or 'manipulated'.",
            "Real videos and fake videos derived from the same original share source_id and stay in one split.",
            "The split is our deterministic split, not an official DFDC test partition.",
        ],
    }
    return rows, info, split_map


def extract_face_frames(
    items: list[dict],
    out_dir: str | Path,
    *,
    image_size: int = 160,
    frame_interval: float = 0.5,
    max_frames: int = 8,
    max_duration_seconds: float = 300.0,
) -> tuple[list[dict], list[dict]]:
    """Extract aligned face crops for every video item using the inference stack."""
    import cv2

    from ml.video.face_detection.detector import FaceDetector, align_face
    from ml.video.preprocessing.video_io import probe_video, sample_frames

    output_root = Path(out_dir).resolve()
    detector = FaceDetector()
    rows: list[dict] = []
    skipped: list[dict] = []
    for item in items:
        path = Path(item["path"])
        try:
            meta = probe_video(path, max_duration_seconds=max_duration_seconds)
            samples, _ = sample_frames(path, meta, frame_interval, max_frames)
        except Exception as exc:  # noqa: BLE001 - bad videos are recorded, not hidden
            skipped.append({"video_id": item["video_id"], "path": str(path), "reason": f"decode_error: {exc}"})
            continue
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(item["video_id"]))[:56]
        digest = hashlib.sha1(str(item["video_id"]).encode("utf-8")).hexdigest()[:8]
        written = 0
        for sample in samples:
            frame = sample["frame"]
            faces = detector.detect(frame, max_faces=1)
            if not faces:
                continue
            crop = align_face(frame, faces[0], output_size=image_size)
            if crop is None:
                continue
            target = output_root / "faces" / str(item["split"]) / f"{safe}_{digest}_{written:03d}.jpg"
            target.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(target), crop, [int(cv2.IMWRITE_JPEG_QUALITY), 95]):
                skipped.append({"video_id": item["video_id"], "path": str(path), "reason": "image_write_failed"})
                break
            row = {k: v for k, v in item.items() if k != "path"}
            row.update(
                {
                    "path": str(target),
                    "frame_index": int(sample["frame_index"]),
                    "timestamp_seconds": sample["timestamp_seconds"],
                    "face_detector": detector.backend,
                }
            )
            rows.append(row)
            written += 1
        if written == 0:
            skipped.append({"video_id": item["video_id"], "path": str(path), "reason": "no_face_detected"})
    return rows, skipped


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _add_video_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--image-size", type=int, default=160)
    parser.add_argument("--frame-interval", type=float, default=0.5)
    parser.add_argument("--max-frames-per-video", type=int, default=8)
    parser.add_argument("--max-duration-seconds", type=float, default=300.0)


def _write_outputs(
    out_path: Path,
    rows: list[dict],
    info: dict[str, Any],
    *,
    require_val: bool = True,
    require_test: bool = True,
    group_field: str | None = "video_id",
    skipped: list[dict] | None = None,
) -> dict[str, Any]:
    audit = validate_rows(
        rows,
        require_val=require_val,
        require_test=require_test,
        require_both_classes=tuple(s for s in ("val", "test") if (require_val if s == "val" else require_test)),
        group_field=group_field,
    )
    manifest_path, sha = write_manifest(out_path, rows)
    dataset_id = info["dataset_id"]
    meta = {
        "schema_version": 1,
        "kind": "dataset_manifest",
        "dataset": {"id": dataset_id, **DATASET_INFO[dataset_id]},
        "prepared_at": datetime.now(timezone.utc).isoformat(),
        "prepared_with": "ml.shared.datasets.prepare",
        "manifest_file": manifest_path.name,
        "manifest_sha256": sha,
        "row_count": len(rows),
        "split_policy": info["split_policy"],
        "summary": summarize_rows(rows),
        "leakage_audit": audit,
        "source_files": info.get("source_files", []),
        "notes": info.get("notes", []),
        "calibration_requirement": (
            "Evaluation-only manifest: fit temperature and thresholds on a separate validation split "
            "(for example ASVspoof 2019 dev) and pass that record with --calibration-json."
            if not require_val
            else "Fit temperature and thresholds on the val split only. Use the test split only for final reported metrics."
        ),
    }
    for key in ("subsets", "ignored_subsets", "compression", "methods", "generators", "untraceable_fakes", "duplicate_stems_ignored"):
        if key in info:
            meta[key] = info[key]
    if skipped is not None:
        meta["skipped_videos"] = skipped
        meta["skipped_video_count"] = len(skipped)
    if info.get("split_map"):
        meta["split_map"] = info["split_map"]
    meta_path = manifest_path.with_name(manifest_path.name + ".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "manifest": str(manifest_path),
        "meta": str(meta_path),
        "rows": len(rows),
        "sha256": sha,
        "summary": meta["summary"],
        "skipped": skipped,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare manifests for real benchmark datasets")
    sub = parser.add_subparsers(dest="dataset", required=True)

    p = sub.add_parser("asvspoof2019-la", help="ASVspoof 2019 LA (audio, official train/dev/eval)")
    p.add_argument("--raw-root", required=True)
    p.add_argument("--out", required=True)

    p = sub.add_parser("asvspoof2021", help="ASVspoof 2021 LA or DF evaluation keys (audio, test only)")
    p.add_argument("--raw-root", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--track", choices=["la", "df"], default="la")
    p.add_argument("--keys-file", default=None)
    p.add_argument("--subsets", default="eval", help="Comma-separated key subsets, default eval")

    p = sub.add_parser("wavefake", help="WaveFake (audio, speaker-disjoint split)")
    p.add_argument("--raw-root", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--real-dir", default=None)
    p.add_argument("--fake-dir", default=None)
    p.add_argument("--split-map", default=None, help="JSON file mapping source_id to split")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--ratios", default="0.7,0.15,0.15")

    p = sub.add_parser("ffpp", help="FaceForensics++ (video, official train/val/test JSON)")
    p.add_argument("--raw-root", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--compression", default="c23")
    p.add_argument("--methods", default="Deepfakes,Face2Face,FaceSwap,NeuralTextures")
    _add_video_args(p)

    p = sub.add_parser("celebdff", help="Celeb-DF v2 (video, official test list + identity-disjoint train/val)")
    p.add_argument("--raw-root", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--ratios", default="0.8,0.2,0.0", help="train,val,test ratios used only when no official test list exists")
    _add_video_args(p)

    p = sub.add_parser("dfdc", help="DFDC (video, metadata.json + identity-disjoint split)")
    p.add_argument("--raw-root", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--metadata", action="append", default=None, help="metadata.json path (repeatable); default: find under raw-root")
    p.add_argument("--split-map", default=None, help="JSON file mapping source_id to split")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--ratios", default="0.7,0.15,0.15")
    _add_video_args(p)

    args = parser.parse_args(argv)
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if args.dataset == "asvspoof2019-la":
            rows, info = build_asvspoof2019(args.raw_root)
            result = _write_outputs(out_path, rows, info, require_val=True, require_test=True, group_field=None)
        elif args.dataset == "asvspoof2021":
            subsets = tuple(s.strip().lower() for s in args.subsets.split(",") if s.strip())
            rows, info = build_asvspoof2021(args.raw_root, track=args.track, keys_file=args.keys_file, subsets=subsets)
            result = _write_outputs(out_path, rows, info, require_val=False, require_test=True, group_field=None)
        elif args.dataset == "wavefake":
            rows, info, _ = build_wavefake(
                args.raw_root,
                real_dir=args.real_dir,
                fake_dir=args.fake_dir,
                seed=args.seed,
                ratios=args.ratios,
                split_map_file=args.split_map,
            )
            result = _write_outputs(out_path, rows, info, require_val=True, require_test=True, group_field=None)
        else:
            if args.dataset == "ffpp":
                methods = tuple(m.strip() for m in args.methods.split(",") if m.strip())
                items, info = collect_ffpp(args.raw_root, compression=args.compression, methods=methods)
            elif args.dataset == "celebdff":
                items, info, _ = collect_celebdff(args.raw_root, seed=args.seed, ratios=args.ratios)
            else:
                items, info, _ = collect_dfdc(
                    args.raw_root,
                    metadata_paths=args.metadata,
                    seed=args.seed,
                    ratios=args.ratios,
                    split_map_file=args.split_map,
                )
            print(f"Videos: {len(items)}; extracting face crops to {out_path.parent / 'faces'} ...")
            frame_rows, skipped = extract_face_frames(
                items,
                out_path.parent,
                image_size=args.image_size,
                frame_interval=args.frame_interval,
                max_frames=args.max_frames_per_video,
                max_duration_seconds=args.max_duration_seconds,
            )
            if not frame_rows:
                raise PrepareError("Face extraction produced no usable frames; check the videos and face detector")
            result = _write_outputs(
                out_path,
                frame_rows,
                info,
                require_val=True,
                require_test=True,
                group_field="video_id",
                skipped=skipped,
            )
    except (PrepareError, ManifestError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({k: v for k, v in result.items() if k != "summary"}, indent=2))
    print(json.dumps(result["summary"], indent=2))
    if result.get("skipped"):
        print(f"Skipped videos: {len(result['skipped'])} (details in the meta file)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
