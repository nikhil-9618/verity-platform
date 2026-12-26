# Datasets and corpora

## Benchmark datasets (not installed)

The following datasets are required for meaningful benchmark evaluation. They were not available in this workspace and are not included in Git:

| Dataset | Modality | Availability |
| --- | --- | --- |
| ASVspoof 2019 | Audio | Not installed. Requires access agreement and a large download. |
| ASVspoof 2021 | Audio | Not installed. Requires access agreement and a large download. |
| WaveFake | Audio | Not installed. Public dataset download is not present in this workspace. |
| FaceForensics++ | Video | Not installed. Requires access request and licence acceptance. |
| Celeb-DF | Video | Not installed. Requires licence acceptance. |
| DFDC | Video | Not installed. Large dataset with access terms. |
| WildDeepfake | Video | Not installed. Access and licensing terms apply. |

The API exposes these availability notes from `ml/shared/model_registry/registry.py` (`GET /api/v1/models` → `datasets`), and the model performance tab in Settings lists them. No model card or report in this repository claims accuracy on these datasets. See [TRAINING_REPORT.md](TRAINING_REPORT.md) for the latest development fallback training run and the exact missing-dependency status.

## Reproducible preparation and evaluation path

The repository includes manifest adapters for ASVspoof 2019 LA, ASVspoof 2021 LA/DF, WaveFake, FaceForensics++, Celeb-DF v2 and DFDC, plus a validation-only calibration and evaluation runner. They work on a locally licensed copy of each dataset and never download or redistribute raw data. **No benchmark run or benchmark metric exists yet in this workspace.** See [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md) for the expected folder layouts, split policies, leakage rules and commands:

```bash
.venv/bin/python -m ml.shared.datasets.prepare asvspoof2019-la --raw-root /data/ASVspoof2019 --out datasets/manifests/asvspoof2019_la.jsonl
.venv/bin/python -m ml.shared.datasets.prepare wavefake --raw-root /data/WaveFake --out datasets/manifests/wavefake.jsonl
.venv/bin/python -m ml.shared.datasets.prepare ffpp --raw-root /data/FaceForensics++ --out datasets/manifests/ffpp.jsonl
.venv/bin/python -m ml.shared.datasets.prepare celebdff --raw-root /data/Celeb-DF-v2 --out datasets/manifests/celebdff.jsonl
.venv/bin/python -m ml.shared.datasets.prepare dfdc --raw-root /data/DFDC --metadata /data/DFDC/metadata.json --out datasets/manifests/dfdc.jsonl
```

Each adapter writes `<manifest>.meta.json` with split counts, leakage audit and input protocol hashes. Video adapters extract aligned face crops with the deployment face detector. All manifests are checked for identity/video split leakage before they are written and again before evaluation.

ASVspoof 2021 is evaluation-only. Prepare it with `asvspoof2021 --track la|df --keys-file .../trial_metadata.txt` and evaluate it with the frozen calibration record from the ASVspoof 2019 validation split; never calibrate on its test data.

## Development calibration corpora (not committed)

Raw generated data is gitignored under `datasets/dev_calibration/` and can be rebuilt with the preparation scripts.

### Audio — `scripts/prepare_dev_audio_corpus.py`

- Real speech: LibriSpeech validation split (CC BY 4.0) fetched from the Hugging Face datasets-server. Train, validation and test use different speaker IDs and offsets.
- Synthetic speech: Piper TTS. Each split uses a different voice model (train: lessac, kristin, hfc_female, danny; validation: amy; test: kathleen), so synthetic sources are disjoint.
- Output: 2-second WAV windows plus `segments.jsonl` (`path`, `label`, `source_id`, `split`).
- Downloading the Piper ONNX voices uses `piper` Python package and network access. The checkpoint provenance and split details are in `ml/artifacts/audio/audio_aasist.metadata.json` and `audio_cnn_logmel.metadata.json`.

### Video — `scripts/prepare_dev_video_corpus.py`

- One public-domain NASA portrait (`astronaut.png`) is used as the only identity source. Synthetic edits create manipulated frames; genuine frames are unedited resizes/crops. Splits are disjoint by `video_id`, not by identity.
- The script builds short MP4 clips and a manifest. This is a pipeline and calibration toy corpus, not a deepfake dataset.

## Committed fixtures

Small fixtures under `datasets/fixtures/` are committed for demos and tests (about 2.3 MB total):

| File | Use |
| --- | --- |
| `audio/real_speech.wav` | Short real speech; demo audio upload. |
| `audio/real_speech_long.wav` | Longer real speech; WebSocket audio test. |
| `audio/synthetic_tts.wav` | Synthetic TTS sample; demo audio upload. |
| `video/astronaut.png` | Source portrait; WebSocket video test frame. |
| `video/genuine_dev.mp4` | Genuine development clip; demo/video tests. |
| `video/manipulated_dev.mp4` | Manipulated development clip; demo/video tests. |

These fixtures were also used when capturing the screenshots in `docs/screenshots/`.

## What is not committed

- Raw or prepared benchmark datasets, manifests (`datasets/manifests/` is ignored) and extracted face crops.
- `datasets/dev_calibration/`.
- Large production checkpoints under `ml/artifacts/production/`.
- Secrets, `.env`, certificates (`certs/`), local databases and private uploads (`storage/`, `backend/storage/`).

Only the small development checkpoints and metadata in `ml/artifacts/` (about 7 MB) are tracked. They are needed for the tests and demo to run.
