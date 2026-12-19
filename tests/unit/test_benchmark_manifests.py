from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from conftest import FIXTURE_VIDEO_GENUINE, ROOT
from ml.shared.datasets.manifest import (
    ManifestError,
    assign_group_splits,
    load_manifest,
    manifest_sha256,
    summarize_rows,
    validate_rows,
    write_manifest,
)
from ml.shared.datasets.prepare import (
    PrepareError,
    build_asvspoof2019,
    build_asvspoof2021,
    build_wavefake,
    collect_celebdff,
    collect_dfdc,
    collect_ffpp,
    main as prepare_main,
)


def _touch(path: Path, data: bytes = b"placeholder") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _audio_rows() -> list[dict]:
    rows = []
    for split in ("train", "val", "test"):
        for label in (0, 1):
            rows.append(
                {
                    "path": f"/tmp/{split}_{label}.wav",
                    "label": label,
                    "source_id": f"{split}-src-{label}",
                    "split": split,
                }
            )
    return rows


def test_manifest_roundtrip_relative_paths_hash_and_validation(tmp_path):
    rows = []
    for index, split in enumerate(("train", "val", "test")):
        for label in (0, 1):
            file_path = _touch(tmp_path / "files" / f"{split}_{label}.wav")
            rows.append(
                {
                    "path": str(file_path),
                    "label": label,
                    "source_id": f"spk-{split}-{label}",
                    "split": split,
                    "attack": "bonafide" if label == 0 else "A01",
                }
            )
    manifest_path, sha = write_manifest(tmp_path / "m.jsonl", rows)
    assert manifest_sha256(manifest_path) == sha
    loaded = load_manifest(manifest_path)
    assert len(loaded) == 6
    assert all(Path(row["path"]).is_absolute() for row in loaded)
    assert all(Path(row["path"]).is_file() for row in loaded)
    # Deterministic order: re-writing the same rows yields the same checksum.
    _, sha_again = write_manifest(tmp_path / "m2.jsonl", list(reversed(rows)))
    assert sha_again == sha
    summary = summarize_rows(loaded)
    assert summary["counts"]["val"] == {"total": 2, "label_0": 1, "label_1": 1, "source_ids": 2}
    assert summary["attack_counts"]["test"] == {"A01": 1, "bonafide": 1}

    with pytest.raises(ManifestError, match="missing 'split'"):
        write_manifest(
            tmp_path / "bad_missing_key.jsonl",
            [{"path": str(tmp_path / "files" / "train_0.wav"), "label": 0, "source_id": "x"}],
        )
    bad_label = tmp_path / "bad_label.jsonl"
    bad_label.write_text(
        json.dumps({"path": "x.wav", "label": 2, "source_id": "s", "split": "train"}) + "\n", encoding="utf-8"
    )
    with pytest.raises(ManifestError, match="Label must be 0 or 1"):
        load_manifest(bad_label, check_files=False)
    missing_file = tmp_path / "missing.jsonl"
    missing_file.write_text(
        json.dumps({"path": "nope.wav", "label": 0, "source_id": "s", "split": "train"}) + "\n", encoding="utf-8"
    )
    with pytest.raises(ManifestError, match="file not found"):
        load_manifest(missing_file)


def test_validate_rows_rejects_source_and_video_leakage():
    good = _audio_rows()
    audit = validate_rows(good, group_field="video_id")
    assert audit["source_leakage_count"] == 0
    assert audit["group_leakage_count"] == 0

    leak = _audio_rows()
    leak[1]["split"] = "test"
    leak[1]["source_id"] = leak[0]["source_id"]
    with pytest.raises(ManifestError, match="Source leakage"):
        validate_rows(leak, group_field=None)

    video_leak = _audio_rows()
    video_leak[2]["video_id"] = "same-video"
    video_leak[4]["video_id"] = "same-video"
    with pytest.raises(ManifestError, match="video_id leakage"):
        validate_rows(video_leak, group_field="video_id")

    missing_val = [row for row in _audio_rows() if row["split"] != "val"]
    with pytest.raises(ManifestError, match="required split 'val'"):
        validate_rows(missing_val, group_field=None)
    single_class = [row for row in _audio_rows() if not (row["split"] == "test" and row["label"] == 1)]
    with pytest.raises(ManifestError, match="must contain both classes"):
        validate_rows(single_class, group_field=None)


def test_assign_group_splits_is_deterministic_group_preserving_and_supports_zero_ratio():
    rows = []
    for group_index in range(12):
        for label in (0, 1):
            for sample in range(2):
                rows.append(
                    {
                        "path": f"/tmp/g{group_index}_{label}_{sample}.wav",
                        "label": label,
                        "source_id": f"group-{group_index}",
                        "split": "",
                    }
                )
    ratios = {"train": 0.7, "val": 0.15, "test": 0.15}
    out1, map1 = assign_group_splits(rows, ratios=ratios, seed=7, group_field="source_id")
    out2, map2 = assign_group_splits(list(reversed(rows)), ratios=ratios, seed=7, group_field="source_id")
    assert map1 == map2
    assigned1 = {r["path"]: r["split"] for r in out1}
    assigned2 = {r["path"]: r["split"] for r in out2}
    assert assigned1 == assigned2
    validate_rows(out1, require_val=True, require_test=True, group_field=None)
    # A group never crosses splits, and every split has both classes.
    for group in map1:
        assert {r["split"] for r in out1 if r["source_id"] == group} == {map1[group]}
    with pytest.raises(ManifestError, match="sum to 1.0"):
        assign_group_splits(rows, ratios={"train": 0.5, "val": 0.2}, group_field="source_id")

    # Zero-ratio split stays empty (used by Celeb-DF train/val when test is official).
    only_train_val, map_tv = assign_group_splits(
        rows, ratios={"train": 0.8, "val": 0.2, "test": 0.0}, seed=7, group_field="source_id"
    )
    assert {r["split"] for r in only_train_val} == {"train", "val"}
    assert set(map_tv.values()) == {"train", "val"}


def _asvspoof2019_fixture(root: Path) -> None:
    protocols = root / "LA" / "ASVspoof2019_LA_cm_protocols"
    lines = {
        "train": [
            "LA_0001 LA_T_0001 - A01 spoof",
            "LA_0002 LA_T_0002 - - bonafide",
        ],
        "dev": [
            "LA_0003 LA_T_0003 - A02 spoof",
            "LA_0004 LA_T_0004 - - bonafide",
        ],
        "eval": [
            "LA_0005 LA_T_0005 - A07 spoof",
            "LA_0006 LA_T_0006 - - bonafide",
        ],
    }
    names = {
        "train": ("ASVspoof2019.LA.cm.train.trn.txt", "ASVspoof2019_LA_train"),
        "dev": ("ASVspoof2019.LA.cm.dev.trn.txt", "ASVspoof2019_LA_dev"),
        "eval": ("ASVspoof2019.LA.cm.eval.trn.txt", "ASVspoof2019_LA_eval"),
    }
    for split, content in lines.items():
        filename, audio_folder = names[split]
        proc = _touch(protocols / filename)
        proc.write_text("\n".join(content) + "\n", encoding="utf-8")
        for line in content:
            trial = line.split()[1]
            _touch(root / "LA" / audio_folder / "flac" / f"{trial}.flac")


def test_asvspoof2019_adapter_maps_official_protocols_and_detects_speaker_leakage(tmp_path):
    root = tmp_path / "ASVspoof2019"
    _asvspoof2019_fixture(root)
    rows, info = build_asvspoof2019(root)
    assert len(rows) == 6
    by_trial = {row["utterance_id"]: row for row in rows}
    assert by_trial["LA_T_0001"]["split"] == "train" and by_trial["LA_T_0001"]["label"] == 1
    assert by_trial["LA_T_0001"]["attack"] == "A01"
    assert by_trial["LA_T_0002"]["label"] == 0 and by_trial["LA_T_0002"]["attack"] == "bonafide"
    assert by_trial["LA_T_0003"]["split"] == "val"
    assert by_trial["LA_T_0005"]["split"] == "test" and by_trial["LA_T_0005"]["attack"] == "A07"
    assert by_trial["LA_T_0001"]["source_id"] == "vctk:spk:LA_0001"
    assert info["leakage_audit"]["source_leakage_count"] == 0
    assert len(info["source_files"]) == 3

    # A reused train speaker in eval must be rejected before writing anything.
    leak_proc = root / "LA" / "ASVspoof2019_LA_cm_protocols" / "ASVspoof2019.LA.cm.eval.trn.txt"
    leak_proc.write_text(
        "LA_0001 LA_T_0007 - A08 spoof\nLA_0006 LA_T_0006 - - bonafide\n", encoding="utf-8"
    )
    _touch(root / "LA" / "ASVspoof2019_LA_eval" / "flac" / "LA_T_0007.flac")
    with pytest.raises(ManifestError, match="Source leakage"):
        build_asvspoof2019(root)

    # Restore a valid fixture and check the CLI writes manifest + provenance meta.
    _asvspoof2019_fixture(root)
    out = tmp_path / "manifests" / "asvspoof2019_la.jsonl"
    assert prepare_main(["asvspoof2019-la", "--raw-root", str(root), "--out", str(out)]) == 0
    meta = json.loads((tmp_path / "manifests" / "asvspoof2019_la.jsonl.meta.json").read_text(encoding="utf-8"))
    assert meta["dataset"]["id"] == "asvspoof2019_la"
    assert meta["manifest_sha256"] == manifest_sha256(out)
    assert meta["summary"]["counts"]["test"]["label_0"] == 1
    assert meta["leakage_audit"]["source_leakage_count"] == 0
    assert "val split only" in meta["calibration_requirement"]


def test_asvspoof2021_adapter_is_evaluation_only_with_subset_filter(tmp_path):
    root = tmp_path / "ASVspoof2021_LA"
    key_dir = tmp_path / "keys" / "LA" / "CM"
    keys = _touch(key_dir / "trial_metadata.txt")
    keys.write_text(
        "\n".join(
            [
                "LA_0009 LA_E_9332881 alaw ita_tx A07 spoof notrim eval",
                "LA_0010 LA_E_9332882 none loc_tx - bonafide notrim eval",
                "LA_0011 LA_E_9332883 none loc_tx - bonafide notrim progress",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    for trial in ("LA_E_9332881", "LA_E_9332882", "LA_E_9332883"):
        _touch(root / "flac" / f"{trial}.flac")
    rows, info = build_asvspoof2021(root, track="la", keys_file=key_dir, subsets=("eval",))
    assert len(rows) == 2
    assert {row["split"] for row in rows} == {"test"}
    assert {row["utterance_id"] for row in rows} == {"LA_E_9332881", "LA_E_9332882"}
    assert info["ignored_subsets"] == ["progress"]
    assert info["leakage_audit"]["source_leakage_count"] == 0
    assert any("Calibrate on ASVspoof 2019 validation" in note for note in info["notes"])

    out = tmp_path / "asvspoof2021_la_eval.jsonl"
    assert prepare_main(
        [
            "asvspoof2021",
            "--raw-root",
            str(root),
            "--keys-file",
            str(key_dir),
            "--track",
            "la",
            "--out",
            str(out),
        ]
    ) == 0
    meta = json.loads(Path(str(out) + ".meta.json").read_text(encoding="utf-8"))
    assert meta["calibration_requirement"].startswith("Evaluation-only manifest")
    assert load_manifest(out) and len(load_manifest(out)) == 2


def test_wavefake_adapter_groups_real_and_fake_by_speaker_and_is_reproducible(tmp_path):
    real_root = tmp_path / "original_audio"
    fake_root = tmp_path / "generated_audio"
    for speaker_index in range(1, 11):
        speaker = f"LJ{speaker_index:03d}"
        _touch(real_root / f"{speaker}-0001.wav")
        for generator in ("melgan", "hifigan"):
            _touch(fake_root / generator / f"{speaker}-0001_gen.wav")
    rows, info, split_map = build_wavefake(tmp_path)
    assert len(rows) == 30
    assert info["generators"] == ["hifigan", "melgan"]
    groups = {}
    for row in rows:
        groups.setdefault(row["source_id"], set()).add(row["split"])
    assert len(groups) == 10
    assert all(len(splits) == 1 for splits in groups.values())
    assert {row["label"] for row in rows if row["attack"] == "bonafide"} == {0}
    assert {row["label"] for row in rows if row["attack"] != "bonafide"} == {1}
    validate_rows([dict(r) for r in rows], require_val=True, require_test=True, group_field=None)
    assert set(split_map.values()) == {"train", "val", "test"}
    rows_again, _, split_map_again = build_wavefake(tmp_path)
    assert split_map_again == split_map
    assert [(r["path"], r["split"]) for r in rows_again] == [(r["path"], r["split"]) for r in rows]

    out = tmp_path / "wavefake.jsonl"
    assert prepare_main(["wavefake", "--raw-root", str(tmp_path), "--out", str(out)]) == 0
    meta = json.loads(Path(str(out) + ".meta.json").read_text(encoding="utf-8"))
    assert "deterministic speaker-disjoint split" in meta["split_policy"]
    assert meta["summary"]["counts"]["train"]["label_1"] > 0


def test_ffpp_adapter_uses_official_pairs_and_extracts_face_crops(tmp_path):
    root = tmp_path / "FaceForensics++"
    for split_index, split in enumerate(("train", "val", "test")):
        video_id = f"{split_index:03d}"
        original = _touch(root / "original_sequences" / "youtube" / "c23" / "videos" / f"{video_id}.mp4")
        shutil.copyfile(FIXTURE_VIDEO_GENUINE, original)
        fake = _touch(root / "manipulated_sequences" / "Deepfakes" / "c23" / "videos" / f"{video_id}.mp4")
        shutil.copyfile(FIXTURE_VIDEO_GENUINE, fake)
        (root / f"{split}.json").write_text(json.dumps([[video_id, video_id]]), encoding="utf-8")

    items, info = collect_ffpp(root, compression="c23", methods=("Deepfakes",))
    assert len(items) == 6
    assert info["leakage_audit"]["source_leakage_count"] == 0
    assert info["leakage_audit"]["group_leakage_count"] == 0
    assert {item["source_id"] for item in items} == {"ffpp:orig:000", "ffpp:orig:001", "ffpp:orig:002"}
    assert all(item["attack"] in ("original", "Deepfakes") for item in items)

    out = tmp_path / "manifests" / "ffpp.jsonl"
    assert prepare_main(
        [
            "ffpp",
            "--raw-root",
            str(root),
            "--out",
            str(out),
            "--methods",
            "Deepfakes",
            "--max-frames-per-video",
            "2",
            "--frame-interval",
            "1.0",
        ]
    ) == 0
    rows = load_manifest(out)
    assert rows, "face crop manifest is empty"
    assert {row["split"] for row in rows} == {"train", "val", "test"}
    assert all(Path(row["path"]).is_file() and row["path"].endswith(".jpg") for row in rows)
    assert all(row["face_detector"] in ("yunet", "haar") for row in rows)
    assert {row["video_id"] for row in rows if row["split"] == "test"} == {"original:002", "Deepfakes:002"}
    meta = json.loads(Path(str(out) + ".meta.json").read_text(encoding="utf-8"))
    assert meta["dataset"]["id"] == "ffpp"
    assert meta["compression"] == "c23"
    assert len(meta["source_files"]) == 3
    assert meta["leakage_audit"]["group_leakage_count"] == 0

    # A split pair that reuses an identity in another split must be rejected.
    (root / "test.json").write_text(json.dumps([["000", "000"]]), encoding="utf-8")
    with pytest.raises(ManifestError, match="Source leakage"):
        collect_ffpp(root, compression="c23", methods=("Deepfakes",))


def test_celebdff_adapter_uses_official_test_list_and_holds_out_test_identities(tmp_path):
    root = tmp_path / "Celeb-DF-v2"
    for identity in range(1, 9):
        ident = f"id{identity:05d}"
        _touch(root / "Celeb-real" / "videos" / f"{ident}_0001.mp4")
        _touch(root / "Celeb-synthesis" / "videos" / f"{ident}_0002.mp4")
        if identity in (1, 2):
            _touch(root / "Celeb-synthesis" / "videos" / f"{ident}_0003.mp4")
    _touch(root / "YouTube-real" / "videos" / "yt0001_0001.mp4")
    (root / "List_of_testing_videos.txt").write_text(
        "\n".join(
            [
                "0 Celeb-real/id00001_0001.mp4",
                "1 Celeb-synthesis/id00001_0002.mp4",
                "0 YouTube-real/yt0001_0001.mp4",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rows, info, split_map = collect_celebdff(root, seed=42)
    test_rows = [r for r in rows if r["split"] == "test"]
    assert len(test_rows) == 3
    assert {r["video_id"] for r in test_rows} == {"id00001_0001", "id00001_0002", "yt0001_0001"}
    test_groups = {r["source_id"] for r in test_rows}
    assert test_groups == {"celebdff:id00001", "celebdff:yt:yt0001"}
    # No identity from the test list leaks into train/val; remaining videos of test identities are dropped.
    assert not any(r["source_id"] in test_groups for r in rows if r["split"] != "test")
    assert not any(r["video_id"] == "id00001_0003" for r in rows)
    assert any("dropped because their identity appears in the official test list" in note for note in info["notes"])
    validate_rows([dict(r) for r in rows], require_val=True, require_test=True, group_field="video_id")
    assert set(split_map.values()) == {"train", "val"}

    # Without the official list, all three splits are generated deterministically.
    (root / "List_of_testing_videos.txt").unlink()
    rows_no_list, info_no_list, _ = collect_celebdff(root, seed=42)
    assert {r["split"] for r in rows_no_list} == {"train", "val", "test"}
    assert "no List_of_testing_videos.txt found" in info_no_list["split_policy"]


def test_dfdc_adapter_parses_metadata_and_groups_by_original(tmp_path):
    root = tmp_path / "DFDC"
    part = root / "dfdc_train_part_0"
    metadata = {}
    for index in range(8):
        real = f"real{index:02d}.mp4"
        fake = f"fake{index:02d}.mp4"
        _touch(part / real)
        _touch(part / fake)
        metadata[real] = {"label": "REAL", "original": real}
        metadata[fake] = {"label": "FAKE", "original": real}
    (part / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")

    rows, info, split_map = collect_dfdc(root)
    assert len(rows) == 16
    assert info["untraceable_fakes"] == 0
    for row in rows:
        assert row["source_id"].startswith("dfdc:orig:real")
        assert row["attack"] in ("original", "manipulated")
    by_source = {}
    for row in rows:
        by_source.setdefault(row["source_id"], set()).add(row["split"])
    assert len(by_source) == 8
    assert all(len(v) == 1 for v in by_source.values())
    validate_rows([dict(r) for r in rows], require_val=True, require_test=True, group_field="video_id")
    assert set(split_map.values()) == {"train", "val", "test"}

    # A second part with a duplicate filename must be rejected, not silently merged.
    part2 = root / "dfdc_train_part_1"
    _touch(part2 / "real00.mp4")
    (part2 / "metadata.json").write_text(json.dumps({"real00.mp4": {"label": "REAL"}}), encoding="utf-8")
    with pytest.raises(PrepareError, match="listed more than once"):
        collect_dfdc(root)
    # Passing only the first metadata file works.
    rows_one, _, _ = collect_dfdc(root, metadata_paths=[str(part / "metadata.json")])
    assert len(rows_one) == 16
