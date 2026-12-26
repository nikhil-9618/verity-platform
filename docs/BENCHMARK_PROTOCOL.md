# Reproducible benchmark protocol

## Current status (read this first)

The real benchmark datasets (ASVspoof 2019/2021, WaveFake, FaceForensics++, Celeb-DF, DFDC) are **not installed** in this workspace and are not redistributed in Git. **No benchmark metrics have been recorded yet.** Every metric currently in `ml/artifacts/` is a development-calibration result (see [MODEL_EVALUATION.md](MODEL_EVALUATION.md)). The tooling below makes the next step reproducible on a host that has licensed copies of the datasets.

The path has four separate steps:

1. Prepare a manifest from your local dataset copy (`ml.shared.datasets.prepare`).
2. Retrain an architecture on the `train` split, with model selection on the `val` split (`ml/audio/training/train_audio.py` or `ml/video/training/train_video.py`).
3. Fit temperature and decision thresholds on the `val` split only, then score `test` once and write an evaluation record (`ml.shared.evaluation.benchmark`).
4. Commit the evaluation record JSON (it contains metrics and hashes, not raw data). Report every test result as observed, including poor results.

Audio and video are always prepared and evaluated by separate commands. No step merges audio and video scores.

## Manifest schema and leakage rules

A manifest is JSONL. Every row has:

| Field | Meaning |
| --- | --- |
| `path` | Audio file, video file or face-crop image. Stored relative to the manifest when possible. |
| `label` | `0` = bona fide / genuine, `1` = spoof / manipulated. |
| `source_id` | Identity group: speaker, original video, or generator group. |
| `split` | `train`, `val` or `test`. |
| `attack` | Spoofing attack (A01–A19), generator/vocoder, manipulation method, or `bonafide`/`original`. Used for per-attack test metrics. |
| `utterance_id` | Audio trial/file id (when available). |
| `video_id`, `frame_index`, `timestamp_seconds` | Video frame manifests only. Frames of one video share `video_id`. |

`ml.shared.datasets.manifest.validate_rows` runs before every write and before every evaluation. It refuses:

- any `source_id` that appears in more than one split (speaker/identity leakage);
- any `video_id` that appears in more than one split (frame leakage);
- a missing `val` or `test` split, or a `val`/`test` split without both classes.

Each prepared manifest gets `<manifest>.meta.json` with the dataset name, licence/source, split policy, counts, leakage audit, SHA-256 of protocol/split/metadata files used, and the manifest SHA-256.

## Dataset preparation

All adapters fail with an error on missing files instead of silently skipping them. Raw data stays outside Git (`datasets/manifests/` is ignored).

### ASVspoof 2019 LA (audio; train/val/test)

Expected layout under `--raw-root` (any nesting):

- `*_cm_protocols/ASVspoof2019.LA.cm.train.trn.txt`, `...dev.trn.txt`, `...eval.trn.txt`
- `ASVspoof2019_LA_train/flac/*.flac`, `..._dev/flac/*.flac`, `..._eval/flac/*.flac`

```bash
.venv/bin/python -m ml.shared.datasets.prepare asvspoof2019-la \
  --raw-root /data/ASVspoof2019 \
  --out datasets/manifests/asvspoof2019_la.jsonl
```

- Split policy: official protocols; `train` → train, `dev` → val, `eval` → test. Speaker-disjoint.
- `test` contains unseen attack algorithms (A07–A19); `train`/`val` use A01–A06. Report test metrics as unseen-attack results.
- Do not use evaluation data for score normalisation or calibration (ASVspoof evaluation plan rule).

### ASVspoof 2021 LA / DF (audio; test only)

Download the audio archive and the official keys archive (`LA-keys-full.tar.gz` / `DF-keys-full.tar.gz` from asvspoof.org). Expected key/metadata line format (`trial_metadata.txt`):

`SPEAKER TRIAL_ID CODEC SOURCE ATTACK LABEL TRIM SUBSET ...`

```bash
.venv/bin/python -m ml.shared.datasets.prepare asvspoof2021 \
  --track la \
  --raw-root /data/ASVspoof2021_LA \
  --keys-file /data/asvspoof2021_keys/LA/CM/trial_metadata.txt \
  --out datasets/manifests/asvspoof2021_la_eval.jsonl

# use --track df --keys-file .../DF/CM/trial_metadata.txt for the DF track
```

- `--subsets` defaults to `eval`; `progress` and `hidden` are ignored unless requested (recorded in the meta file).
- All rows are `split=test`. Calibration is **not** fit on this manifest. Use the frozen calibration record from ASVspoof 2019 LA validation (see below).

### WaveFake (audio; speaker-disjoint split)

Expected layout: a real-audio folder (auto-detected names: `original_audio`, `original`, `real`, `LJSpeech`) and a generated folder (`generated_audio`, `generated`, `fake`) with one subfolder per generator/vocoder. Pass `--real-dir` / `--fake-dir` if the names differ. Speaker IDs are parsed from `LJ###` in file names and are shared by the real file and its generated versions.

```bash
.venv/bin/python -m ml.shared.datasets.prepare wavefake \
  --raw-root /data/WaveFake \
  --out datasets/manifests/wavefake.jsonl \
  --seed 42
```

- Split policy: deterministic speaker-disjoint split by `source_id` (default train/val/test = 0.70/0.15/0.15, seed 42). Pass `--split-map file.json` (JSON mapping `source_id` to split) to reuse a fixed split.
- This is a project split, not the WaveFake authors' original file list. Generators in test are also in train; test measures unseen speakers, not unseen vocoders.
- Rows include `generator` and `attack` (generator folder name).

### FaceForensics++ (video; official train/val/test)

Expected layout under `--raw-root`:

```
original_sequences/youtube/c23/videos/<id>.mp4
manipulated_sequences/<method>/c23/videos/<id>.mp4
train.json  val.json  test.json        # official pair lists: [[original_id, manipulated_id], ...]
```

```bash
.venv/bin/python -m ml.shared.datasets.prepare ffpp \
  --raw-root /data/FaceForensics++ \
  --compression c23 \
  --methods Deepfakes,Face2Face,FaceSwap,NeuralTextures \
  --max-frames-per-video 8 --frame-interval 0.5 \
  --out datasets/manifests/ffpp.jsonl
```

- `source_id` is the original video id (`ffpp:orig:<original_id>`), shared by the original and all manipulated versions. `video_id` is unique per video. Official splits are enforced by the leakage check.
- The adapter extracts aligned face crops with the same detector/alignment as inference (YuNet when available, else Haar) and writes JPEGs under `faces/` next to the manifest. Videos with no detected face are listed in the meta file (`skipped_videos`); check `skipped_video_count` before trusting counts.
- Frame sampling parameters are part of the protocol: keep them identical between training and evaluation. Evaluation requires at least 3 scored face frames per video (deployment rule).

### Celeb-DF v2 (video)

Expected layout:

```
Celeb-real/videos/*.mp4
YouTube-real/videos/*.mp4
Celeb-synthesis/videos/*.mp4
List_of_testing_videos.txt        # optional official test list: "<0|1> <relative path>"
```

```bash
.venv/bin/python -m ml.shared.datasets.prepare celebdff \
  --raw-root /data/Celeb-DF-v2 \
  --out datasets/manifests/celebdff.jsonl
```

- With the official test list: listed videos form `test`. Every identity present in the test list is removed from the train/val pool to prevent identity leakage; remaining identities are split into train/val (default 0.80/0.20, seed 42). Dropped rows are reported in the meta notes.
- Without the list: deterministic 70/15/15 identity-disjoint split. Results on that custom split are not comparable to published Celeb-DF numbers.
- `source_id` = first `idXXXXX` in the filename (shared by real and synthesized videos of that identity).

### DFDC (video)

Expected layout: one or more `dfdc_train_part_*/` folders with `.mp4` files and `metadata.json` (`{filename: {label: REAL|FAKE, original: <original filename>}}`). Use `--metadata` (repeatable) to select specific metadata files; otherwise all `metadata.json` files under `--raw-root` are used.

```bash
.venv/bin/python -m ml.shared.datasets.prepare dfdc \
  --raw-root /data/DFDC \
  --metadata /data/DFDC/metadata.json \
  --out datasets/manifests/dfdc.jsonl
```

- `source_id` = original real video id (`original` field); real and derived fake videos stay in one split.
- A deterministic 70/15/15 group-disjoint split is generated (seed 42), or pass `--split-map file.json` (JSON mapping `source_id` to split). This is not an official DFDC test partition.
- DFDC metadata has no manipulation-method field; `attack` is only `original` or `manipulated`.

## Retraining on the real data

All training scripts read the manifests above. They refuse source/video leakage, select the checkpoint by validation loss only, fit temperature and thresholds on `val` only, and record the manifest SHA-256. Use `--artifact-root ml/artifacts/production` so development checkpoints in `ml/artifacts/` are not overwritten.

Audio (`cnn_logmel` or `rawnet2`; `aasist` is a pretrained checkpoint, not trained by these scripts):

```bash
.venv/bin/python -m ml.audio.training.train_audio \
  --manifest datasets/manifests/wavefake.jsonl \
  --arch cnn_logmel --epochs 12 --seed 42 \
  --version wavefake-cnn-v1.0.0 \
  --dataset-name "WaveFake (project speaker-disjoint split)" \
  --dataset-kind benchmark \
  --artifact-root ml/artifacts/production
```

Video (`xception` or `efficientnet_b0`, frame-crop manifest from the video adapters):

```bash
.venv/bin/python -m ml.video.training.train_video \
  --manifest datasets/manifests/ffpp.jsonl \
  --arch xception --image-size 160 --epochs 8 --seed 42 \
  --version ffpp-xception-v1.0.0 \
  --dataset-name "FaceForensics++ c23" \
  --dataset-kind benchmark \
  --artifact-root ml/artifacts/production
```

Notes:

- **AASIST** (registered audio model; the deployed audio model is `cnn_logmel`) is the official model trained upstream on ASVspoof 2019 LA. This repository does not include AASIST training code. Its thresholds are calibrated on validation data with the evaluation command below (no fine-tuning), and the default audio `cnn_logmel`/`rawnet2` paths are the retrainable baselines.
- Training-time test metrics in the model metadata are a training log. The canonical benchmark record is the evaluation record from the next section, produced with the deployed scoring/aggregation code.

## Evaluation: validation-only calibration and honest test metrics

```bash
# Audio: official AASIST checkpoint calibrated/evaluated on ASVspoof 2019 LA
.venv/bin/python -m ml.shared.evaluation.benchmark \
  --media-type audio --arch aasist \
  --manifest datasets/manifests/asvspoof2019_la.jsonl \
  --out ml/artifacts/evaluations/asvspoof2019_la_aasist.json

# Audio cross-dataset: ASVspoof 2021 LA using the frozen calibration from the 2019 validation split
.venv/bin/python -m ml.shared.evaluation.benchmark \
  --media-type audio --arch aasist \
  --manifest datasets/manifests/asvspoof2021_la_eval.jsonl \
  --calibration-json ml/artifacts/evaluations/asvspoof2019_la_aasist.json \
  --out ml/artifacts/evaluations/asvspoof2021_la_aasist.json

# Audio retrained model
.venv/bin/python -m ml.shared.evaluation.benchmark \
  --media-type audio --arch cnn_logmel \
  --artifact-root ml/artifacts/production \
  --manifest datasets/manifests/wavefake.jsonl \
  --out ml/artifacts/evaluations/wavefake_cnn_logmel.json

# Video
.venv/bin/python -m ml.shared.evaluation.benchmark \
  --media-type video --arch xception \
  --manifest datasets/manifests/ffpp.jsonl \
  --out ml/artifacts/evaluations/ffpp_xception.json
```

What the command enforces:

- **Calibration on validation data only.** `fit_temperature` and `calibrate_thresholds` receive only `val` rows. Test rows never affect temperature or thresholds. If a manifest has a `val` split, passing `--calibration-json` is refused. If a manifest has no `val` split (ASVspoof 2021), a frozen record with `fit_split: "val"` and `test_split_used: false` is required; anything else is refused.
- **No score on train rows.** Only `val` and `test` rows are scored.
- **Frozen calibration on test.** Test scores are thresholded with the validation-fit `threshold_high`; classification bands are GENUINE ≤ `threshold_low` < INCONCLUSIVE < `threshold_high` ≤ SUSPICIOUS (when `threshold_low < threshold_high`). Scores are decision scores, not calibrated probabilities.
- **Aggregation matches deployment.** Audio: mean over overlapping windows of `sigmoid(window_logit / T)`. Video: median over face-frame scores per `video_id`, minimum 3 scored face frames; videos with fewer frames are listed in `coverage` and excluded.
- **Honest recording.** Test metrics (samples, accuracy, precision, recall, F1, FAR, FRR, confusion matrix, ROC AUC, average precision, EER, ROC curve) are written as observed. Poor or inverted results are kept and printed with a warning. Per-attack groups report FRR for spoof-only attacks and FAR for the genuine-only group, and full metrics when both classes exist.
- **Reproducibility.** The record stores manifest SHA-256, manifest summary, model weights SHA-256, model metadata, calibration split/provenance, coverage/exclusions, software versions, git commit and the command line.

Do not edit a record by hand. If the code or data changes, rerun and keep both records. Do not tune thresholds after seeing test metrics; change the method on validation data instead, then report the new test result as well.

### Deploying recalibrated thresholds (opt-in)

By default the evaluation record is separate and model metadata is untouched. To make the validated calibration active in the API, add `--update-metadata`. This writes `threshold_low`, `threshold_high`, `temperature`, `calibration`, validation/test metrics and a `benchmark_evaluation` reference into the model metadata file, sets `status` to `BENCHMARK_CALIBRATED`, and appends a limitation note. Make this change only after reviewing the record and the dataset licence terms.

## Reporting checklist

When a real benchmark run exists, report:

1. Dataset name, version, licence/access, and manifest SHA-256.
2. Split policy (official vs project split), row counts per split and source counts.
3. Skipped/excluded items (videos without faces, too few face frames, unscoreable audio).
4. Model architecture, checkpoint version and weights SHA-256, whether retrained or pretrained.
5. Calibration provenance (which validation split, targets FAR/FRR, method) and test metrics as recorded, including poor numbers.
6. Attack breakdown and known limitations (unseen vs seen attacks/generators, cross-dataset degradation).
7. That audio and video results are separate and that detection is not identity proof.
