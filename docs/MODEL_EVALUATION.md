# Model evaluation and calibration

All numbers below are read from the versioned metadata files in `ml/artifacts/` and the outputs observed when the fixtures were analyzed. Metrics are for pipeline validation and development calibration. **None of them is a benchmark result on ASVspoof, WaveFake, FaceForensics++, Celeb-DF, DFDC or WildDeepfake.** Those datasets were not available and are not redistributed here.

Thresholds come from validation data only:
- `calibrate_thresholds(y_true, y_score, target_far, target_frr)` selects score boundaries from validation scores. `threshold_high` is the smallest threshold with false acceptance rate at or below `target_far`; `threshold_low` is the largest threshold with false rejection rate at or below `target_frr`. If `threshold_low < threshold_high`, scores between them are `INCONCLUSIVE`. Otherwise both collapse to one validation EER operating point (`validation_eer_fallback`).
- Scores are temperature-scaled logits (`fit_temperature` on validation data), then clipped to `[0, 1]`. They are decision scores, not calibrated probabilities (`score_is_calibrated_probability: false`).
- No threshold was invented or tuned on the test split.

## Audio: AASIST (default)

- Model version `aasist-asvspoof2019la-official-dev-v0.1.0`; architecture `aasist` (297,866 parameters).
- Source: official AASIST checkpoint from `clovaai/aasist` (MIT) via `SpeechAntiSpoofingBenchmarks/AASIST`. Trained upstream on ASVspoof 2019 LA. No retraining or fine-tuning happened in this project.
- Input: raw waveform, 16 kHz, 64,600 samples (4.0375 s) windows, 32,000-sample hop; score = calibrated probability of the "manipulated" class (manipulated logit = negative bona fide logit).
- Local calibration data: LibriSpeech validation speakers + Piper TTS voices, source-disjoint train/val/test (see `scripts/prepare_dev_audio_corpus.py`). Local result: **evaluation on this corpus did not separate the classes well.**
- Local validation (44 windows): accuracy 0.568, FAR 0.038, FRR 1.0, ROC AUC 0.25, EER 0.679, threshold 0.7465.
- Local test (45 windows): accuracy 0.667, FAR 0.0, FRR 1.0, ROC AUC 0.598, EER 0.467, threshold 0.7465.
- Calibrated band: `threshold_low = 0.335036`, `threshold_high = 0.746467` (`validation_roc_far_frr`, targets 0.05/0.05). Most local genuine scores fall inside the INCONCLUSIVE band, which is the honest outcome for this checkpoint on this corpus.
- Upstream model card results (not reproduced locally):

| Dataset | Relation | EER (%) | Trials |
| --- | --- | --- | --- |
| ASVspoof2019_LA | in-domain | 0.83 | 71,237 |
| ASVspoof2021_LA | cross-dataset | 12.35 | 181,566 |
| ASVspoof2021_DF | cross-dataset | 17.04 | 611,829 |
| InTheWild | cross-dataset | 43.01 | 31,779 |
| CD-ADD | cross-dataset | 51.05 | 20,786 |

Observed on the demo fixture: `real_speech.wav` produced score 0.5026 → `INCONCLUSIVE` (with thresholds 0.335 / 0.746). This matches the local evaluation: the model does not give a confident answer on real speech from an unseen speaker.

## Audio: CNN Log-Mel baseline

- Model version `dev-v0.3.0`, status `DEVELOPMENT_CALIBRATION_ONLY`.
- Trained from scratch on the same development corpus (four training TTS voices, SpecAugment, regularization). 391 KB checkpoint.
- Local validation (94 segments): accuracy 0.957, ROC AUC 0.993, EER 0.053.
- Local test (97 segments): accuracy 0.361, ROC AUC 0.314, EER 0.672, FAR 0.921, FRR 0.118.
- Thresholds 0.478632 / 0.558702.
- Interpretation: strong validation scores, then near-complete failure on an unseen TTS voice. It remains available as a baseline and is **not** the default. Its metadata status and warning are shown in the API and in the model performance tab in Settings.

## Video: XceptionNet-style frame classifier (default)

- Model version `dev-v0.1.0`, status `DEVELOPMENT_CALIBRATION_ONLY`; width scale 0.25, input 160×160 RGB face crops; 5.6 MB checkpoint.
- Training corpus: one NASA portrait identity (`datasets/fixtures/video/astronaut.png`) with synthetic edits used to create genuine and manipulated development videos; split by `video_id` only. There is no identity-level split.
- Video-level aggregation: median of calibrated face-frame scores; minimum 3 face frames. Temporal flags are heuristic (score jump threshold 0.45, face-box IoU threshold 0.25) and are not validated probabilities.
- Local validation/test: 10 videos each, video-level accuracy 1.0, ROC AUC 1.0, EER 0.0; frame-level 50 samples each, also 1.0.
- Calibration: `validation_eer_fallback`, single operating point 0.50978 (low = high).
- Interpretation: these perfect scores come from a single identity and synthetic editing artifacts. They show that the pipeline, calibration and threshold code work, **not** that the model detects real deepfakes. It will not transfer to FaceForensics++, Celeb-DF, DFDC or WildDeepfake.
- Observed demo results: `genuine_dev.mp4` → `GENUINE` with score 0.1978; `manipulated_dev.mp4` → `SUSPICIOUS` with score near 1.0 (about 0.9995 in the browser walkthrough), with face crops and a timeline montage as evidence.

## Unavailable models and datasets

`GET /api/v1/models` and the model performance tab in Settings list these as `NOT_AVAILABLE`:

- Audio `rawnet2`: architecture and training code exist; no checkpoint in `ml/artifacts/`.
- Video `efficientnet_b0`, `cnn_lstm`: wrappers exist; no checkpoints in `ml/artifacts/`.
- Datasets: `asvspoof2019`, `asvspoof2021`, `wavefake`, `faceforensics++`, `celeb-df`, `dfdc`, `wilddeepfake`.

## How to evaluate and recalibrate on real data

The tooling for real datasets is implemented and tested, but **no real benchmark dataset is installed and no benchmark metric is recorded yet**. Raw data is never committed. The complete protocol, expected folder layouts and commands are in [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md). In short:

1. Obtain licensed access to the target dataset and build a manifest with `python -m ml.shared.datasets.prepare <asvspoof2019-la|asvspoof2021|wavefake|ffpp|celebdff|dfdc> --raw-root ... --out datasets/manifests/<name>.jsonl`. The adapter enforces speaker/identity/video-disjoint splits and writes a `.meta.json` with the split policy and hashes.
2. Retrain (audio `cnn_logmel`/`rawnet2`, video `xception`/`efficientnet_b0`) with the existing training scripts and `--dataset-kind benchmark --artifact-root ml/artifacts/production`. Training selects on val loss and fits temperature/thresholds on val only.
3. Run `python -m ml.shared.evaluation.benchmark --media-type audio|video --arch <arch> --manifest ... --out ml/artifacts/evaluations/<name>.json`. It fits temperature and thresholds on the `val` split only, scores `test` once with that frozen calibration, records all metrics as observed (plus per-attack and exclusion counts), and stores hashes, versions and the command line. ASVspoof 2021 manifests are test-only and require `--calibration-json` from an ASVspoof 2019 validation run.
4. Commit evaluation records (not raw data or manifests). Optionally pass `--update-metadata` to make a validated calibration active in the API; this changes the model status to `BENCHMARK_CALIBRATED` and appends a limitation note.
5. Never label development calibration metrics as benchmark or production accuracy.

The official AASIST checkpoint is not retrained by this repository; it is recalibrated and evaluated through step 3. Retraining applies to the repository's trainable audio baselines and video frame classifiers.

## Latest development fallback training run

A later run updated the training scripts to use binary cross-entropy with label smoothing, AdamW at learning rate 1e-4, validation-EER selection with early stopping for audio, Mixup alpha 0.2 and validation video-AUC selection for video. It trained CNN Log-Mel (`dev-v0.4.0`), Xception (`dev-v0.2.0`) and EfficientNet-B0 (`dev-v0.1.0`) on the same development fallback corpora under `ml/artifacts/production/`. These are still development-calibration results, not benchmark results. RawNet2 was not trained because CPU training was infeasible, and ASVspoof, WaveFake, In-the-Wild, FaceForensics++ and Celeb-DF remain unavailable. See [TRAINING_REPORT.md](TRAINING_REPORT.md) for measured metrics, exported configs/CSVs and missing dependencies.
