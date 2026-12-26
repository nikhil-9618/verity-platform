# Model training report (development fallback)

This report records what was actually run in this workspace. It is not a benchmark report.
The required benchmark datasets were not available here, so no metric below is an ASVspoof,
WaveFake, In-the-Wild, FaceForensics++, or Celeb-DF result.

## 1. Dataset availability and missing dependencies

| Required dataset | Status in this workspace | Effect |
| --- | --- | --- |
| ASVspoof 2019 Logical Access (train/dev/eval) | Not installed. Requires access agreement and a large download. | No ASVspoof training or evaluation was run. |
| WaveFake | Not installed. Public download is not present here. | No WaveFake cross-dataset EER was measured. |
| ASVspoof 2021 LA / DF | Not installed. Requires access agreement and large audio archives plus keys. | No ASVspoof 2021 EER was measured. |
| In-the-Wild | Not accessible here. | No In-the-Wild EER was measured. |
| FaceForensics++ c23 | Not installed. Requires an access request and licence acceptance. | No FF++ training or evaluation was run. |
| Celeb-DF v2 | Not installed. Requires licence acceptance. | No Celeb-DF cross-dataset result was measured. |

The repository already contains manifest adapters and a validation-only evaluation runner for
these datasets (`ml/shared/datasets/prepare.py`, `ml/shared/evaluation/benchmark.py`). They were
not run because the raw data is not present. No raw benchmark data is committed to Git.

### Development fallback corpora actually used

These corpora use real public source material. They are small development baselines, not
substitutes for the required benchmark datasets:

- **Audio (corpus v2, dev-v0.6.0):** LibriSpeech (CC BY 4.0, real speech) from
  `clean/train.100` and `clean/train.360` for training, `clean/validation` for validation and
  `clean/test` for test, plus synthetic speech from three systems: Piper (11 voices, US and
  GB), Microsoft Edge neural voices (7 voices) and Google Translate TTS. Splits are
  source-disjoint by speaker ID and by TTS voice: train = 3133 segments (2255 real, 878
  synthetic, 100 sources), validation = 389 (215 real, 174 synthetic, 14 sources), test = 566
  (370 real, 196 synthetic, 19 sources). The test split uses 14 unseen LibriSpeech speakers,
  3 unseen Piper voices (including GB accents) and 2 unseen Edge voices, so it measures unseen
  voices and partly unseen systems. `datasets/audio_v2/segments.jsonl` is the manifest and
  `scripts/prepare_large_audio_corpus.py` rebuilds it.
- **Audio (corpus v1 legacy):** the earlier dev corpus had 394 train, 94 validation and 97
  test windows from 12 LibriSpeech speakers and 6 Piper voices. Model dev-v0.4.0 was trained
  on it. It is kept only for history.
- **Video:** one public-domain NASA portrait (`astronaut.png`) with synthetic image edits
  (local blur, face warp, swap blend, low-res recompress) to create 30 short development
  videos. Split by `video_id`: train = 20 videos / 200 frames, validation = 5 / 50,
  test = 5 / 50. All frames come from one identity. There is no identity-level split.
  This is a pipeline check, not deepfake detection evidence.

## 2. Training protocol changes in this run

Audio (`ml/audio/training/train_audio.py`, `cnn_logmel`):

- Input: mono 16 kHz, 2-second windows, 64 Log-Mel bins, 25 ms window, 10 ms hop.
  (64 bins is kept from the existing inference pipeline; the recommendation is 80 bins.)
- Loss: binary cross-entropy on the manipulated-class logit with label smoothing 0.05.
- Optimizer: AdamW, learning rate 1e-4, weight decay 1e-4, batch size 32, seed 42.
- Augmentation: pitch shift +/-3 semitones (probability 0.3), time stretch 0.5x-2x
  (probability 0.3), gain, additive noise, circular time shift, and SpecAugment masks.
- Selection: minimum validation EER. Early stopping patience = 3 epochs.
- Calibration: temperature and thresholds fit on validation only; test split scored once.

Video (`ml/video/training/train_video.py`, `xception` and `efficientnet_b0`):

- Input: aligned RGB face crops resized to 160x160, ImageNet mean/std normalization,
  horizontal flip and gain augmentation, Mixup alpha = 0.2.
- Loss: binary cross-entropy with label smoothing 0.05.
- Optimizer: AdamW, learning rate 1e-4, weight decay 1e-4, batch size 16, seed 42.
- Selection: maximum video-level ROC-AUC on validation (median frame score per `video_id`).
  Early stopping patience = 3 epochs.
- Both video models were trained from scratch. ImageNet-pretrained weights were not used in
  this workspace, so the two-stage frozen/fine-tune transfer-learning procedure was not used.
  This is a deviation from the requested protocol and is recorded in each metadata file.

Each run wrote its weights, metadata, preprocessing config, training config, and an
evaluation CSV exported from the run metadata by `scripts/export_eval_artifacts.py`.

## 3. Audio results (development corpus only)

In-domain here means the LibriSpeech/Piper development splits, NOT ASVspoof 2019.

| Model | Version | Split | Samples | Acc | Prec | Rec | F1 | ROC-AUC | EER | FAR | FRR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CNN Log-Mel (trained here) | dev-v0.6.0 | validation | 389 | 0.913 | 0.889 | 0.862 | 0.875 | 0.983 | 6.94% | 4.65% | 13.79% |
| CNN Log-Mel (trained here) | dev-v0.6.0 | test | 566 | 0.892 | 0.843 | 0.847 | 0.845 | 0.960 | 12.20% | 8.38% | 15.31% |
| CNN Log-Mel (trained here) | dev-v0.6.0 | telephone-band test | 180 | 0.817 | 0.966 | 0.467 | 0.629 | 0.953 | 11.67% | 0.83% | 53.33% |
| CNN Log-Mel (trained here) | dev-v0.4.0 (legacy corpus) | validation | 94 | 0.936 | 0.946 | 0.897 | 0.921 | 0.955 | 7.48% | 3.64% | 10.26% |
| CNN Log-Mel (trained here) | dev-v0.4.0 (legacy corpus) | test | 97 | 0.567 | 0.429 | 0.706 | 0.533 | 0.599 | 38.96% | 50.79% | 29.41% |
| AASIST official checkpoint (upstream trained on ASVspoof 2019 LA, no fine-tuning here; locally calibrated) | aasist-asvspoof2019la-official-dev-v0.1.0 | validation | 44 | 0.568 | 0.000 | 0.000 | 0.000 | 0.250 | 67.95% | 3.85% | 100.00% |
| AASIST official checkpoint (locally calibrated) | aasist-asvspoof2019la-official-dev-v0.1.0 | test | 45 | 0.667 | 0.000 | 0.000 | 0.000 | 0.598 | 46.67% | 0.00% | 100.00% |

- dev-v0.6.0 test EER is 12.20% on unseen speakers and unseen TTS voices, against 38.96%
  for the legacy dev-v0.4.0 model on its own unseen test voice. The larger speaker set and the
  three TTS systems are the cause; no benchmark dataset was used.
- The telephone-band row scores 120 real and 60 synthetic test windows after a 300-3400 Hz
  band filter and 25 dB noise were added, which imitates microphone input. Real windows scored
  median 0.27 (p90 0.50, 1 of 120 above threshold). Synthetic windows scored median 0.84 but
  only 47% passed the clean-audio threshold, so live detection of synthetic speech is weaker
  than file detection. Recall falls and FRR rises because only 66 of 180 windows are
  synthetic in that run.
- The AASIST local scores are also poor on the small dev corpus. Its published upstream
  numbers are listed in section 5 and are not results measured here.
- RawNet2 training was not completed here. One CPU training step at batch size 2 took about
  36 seconds, so a full run on the 64,600-sample raw input was not feasible in this
  CPU-only workspace. No RawNet2 weights or metrics are claimed.
- Comparison requirement: two audio candidates are compared above: CNN Log-Mel (trained
  here) and the official AASIST checkpoint (trained upstream on ASVspoof 2019 LA, calibrated
  and evaluated locally).

Training change for dev-v0.6.0: `train_audio.py` gained `--channel-augment`. With probability
0.4 each training window gets a 300-3400 Hz band filter, a peak reset and 15-35 dB additive
noise, so the model learns the microphone channel that the live view uses. The same seed and
split policy were kept. Calibration (validation only):

- CNN Log-Mel dev-v0.6.0: `threshold_low = 0.774764`, `threshold_high = 0.852409`,
  method `validation_roc_far_frr` with targets FAR = FRR = 0.05, temperature 0.630625.
- CNN Log-Mel dev-v0.4.0 (legacy): `threshold_low = 0.408301`, `threshold_high = 0.596076`.
- AASIST: `threshold_low = 0.335036`, `threshold_high = 0.746467`,
  method `validation_roc_far_frr` with targets FAR = FRR = 0.05.

Existing dev-v0.3.0 CNN Log-Mel and dev-v0.1.0 Xception artifacts remain unchanged for the
default demo path. The new runs are under `ml/artifacts/production/`.

## 4. Video results (development corpus only)

These are video-level and frame-level metrics on the single-portrait synthetic-edit corpus.
The video-level perfect scores do not show real deepfake detection ability.

| Model | Version | Level | Split | Samples | Acc | Prec | Rec | F1 | ROC-AUC | EER | FAR | FRR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Xception (trained here) | dev-v0.2.0 | video | validation | 10 videos | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.00% | 0.00% | 0.00% |
| Xception (trained here) | dev-v0.2.0 | video | test | 10 videos | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.00% | 0.00% | 0.00% |
| Xception (trained here) | dev-v0.2.0 | frame | validation | 50 frames | 0.920 | 0.889 | 0.960 | 0.923 | 0.986 | 8.00% | 12.00% | 4.00% |
| Xception (trained here) | dev-v0.2.0 | frame | test | 50 frames | 0.860 | 0.800 | 0.960 | 0.873 | 0.962 | 16.00% | 24.00% | 4.00% |
| EfficientNet-B0 (trained here) | dev-v0.1.0 | video | validation | 10 videos | 0.500 | 0.000 | 0.000 | 0.000 | 0.800 | 20.00% | 0.00% | 100.00% |
| EfficientNet-B0 (trained here) | dev-v0.1.0 | video | test | 10 videos | 0.500 | 0.000 | 0.000 | 0.000 | 0.600 | 40.00% | 0.00% | 100.00% |
| EfficientNet-B0 (trained here) | dev-v0.1.0 | frame | validation | 50 frames | 0.500 | 0.000 | 0.000 | 0.000 | 0.620 | 38.00% | 0.00% | 100.00% |
| EfficientNet-B0 (trained here) | dev-v0.1.0 | frame | test | 50 frames | 0.500 | 0.000 | 0.000 | 0.000 | 0.554 | 46.00% | 0.00% | 100.00% |

- Xception stopped early at epoch 7 with best validation video AUC 1.0 at epoch 4.
- EfficientNet-B0 stopped early at epoch 4 with poor validation AUC and always predicted
  the genuine class at the calibrated threshold. It is kept as an honest negative result.
- Xception calibration used a single validation-EER fallback threshold `0.668166`
  (validation data did not support a separate INCONCLUSIVE band).
- EfficientNet-B0 calibration used `threshold_low = 0.528694`, `threshold_high = 0.528695`.
- No FaceForensics++ or Celeb-DF test was possible. The single identity and synthetic edit
  artifacts explain the perfect Xception video-level scores; do not report them as
  deepfake accuracy.

## 5. Published reference numbers (not measured here)

These numbers come from the cited upstream sources and the task reference warnings. They are
context only. This workspace did not reproduce them.

| Model / dataset | Relation | Published value | Source / note |
| --- | --- | --- | --- |
| AASIST / ASVspoof2019_LA | in-domain | EER 0.83% (71,237 trials) | Upstream model card recorded in `ml/artifacts/audio/audio_aasist.metadata.json` |
| AASIST / ASVspoof2021_LA | cross-dataset | EER 12.35% (181,566 trials) | Same upstream card; not measured here |
| AASIST / ASVspoof2021_DF | cross-dataset | EER 17.04% (611,829 trials) | Same upstream card; not measured here |
| AASIST / InTheWild | cross-dataset | EER 43.01% (31,779 trials) | Same upstream card; not measured here |
| AASIST / CD-ADD | cross-dataset | EER 51.05% (20,786 trials) | Same upstream card; not measured here |
| RawNet2 / ASVspoof2019 LA | in-domain | EER 3.154% | Task reference warning; not trained or measured here |
| RawNet2 / In-the-Wild | cross-dataset | EER 33.943% | Task reference warning; not trained or measured here |
| XceptionNet / FaceForensics++ c23 | in-domain | accuracy 92.40% | Task reference warning; not trained or measured here |
| XceptionNet / Celeb-DF | cross-dataset | accuracy can fall to about 65% | Task reference warning; not measured here |

Cross-dataset degradation is large in the published references. No cross-dataset EER or AUC
was measured in this workspace because the required datasets are absent.

## 6. Exported artifacts

Production runs (ignored by Git because weights are large; kept in the workspace):

| Model | Weights | Preprocess config | Training config | Evaluation CSV |
| --- | --- | --- | --- | --- |
| CNN Log-Mel dev-v0.4.0 | `ml/artifacts/production/audio/audio_cnn_logmel.pt` | `ml/artifacts/production/audio/audio_cnn_logmel-dev-v0.4.0-preprocess.json` | `ml/artifacts/production/audio/audio_cnn_logmel-dev-v0.4.0-train.json` | `docs/evaluation/audio_cnn_logmel-dev-v0.4.0-eval.csv` |
| Xception dev-v0.2.0 | `ml/artifacts/production/video/video_xception.pt` | `ml/artifacts/production/video/video_xception-dev-v0.2.0-preprocess.json` | `ml/artifacts/production/video/video_xception-dev-v0.2.0-train.json` | `docs/evaluation/video_xception-dev-v0.2.0-eval.csv` |
| EfficientNet-B0 dev-v0.1.0 | `ml/artifacts/production/video/video_efficientnet_b0.pt` | `ml/artifacts/production/video/video_efficientnet_b0-dev-v0.1.0-preprocess.json` | `ml/artifacts/production/video/video_efficientnet_b0-dev-v0.1.0-train.json` | `docs/evaluation/video_efficientnet_b0-dev-v0.1.0-eval.csv` |

Weight SHA-256 values:

- CNN Log-Mel dev-v0.6.0: see `ml/artifacts/onnx/export_report.json`. The ONNX graph
  `ml/artifacts/onnx/audio_cnn_logmel.onnx` has SHA-256
  `41902a4542c30e8ef7db14a56b3c8162741e2c4aa788ca28cc19b1db83dec797` and matches the PyTorch
  checkpoint to 1e-5 logit difference.
- CNN Log-Mel dev-v0.4.0 (legacy): `e9080a9ce1626b1084bc065d73220e82a5389ab9eeff5ec9e65fcf722e0972b1`
- Xception dev-v0.2.0: `b9d9466143808c2221ba935197c4c75214372668e01f0e37dc4fdb3be2137780`
- EfficientNet-B0 dev-v0.1.0: `f3ad7bba33e07ee95f92f5afc6f60f2598ef8862ae69bf252220adb1fd8d09a6`

Existing development artifacts also have exported evaluation CSVs in `docs/evaluation/`.
Weights follow the existing registry filenames (`audio_<arch>.pt`, `video_<arch>.pt`) so the
API can load them. Version strings and the companion config/CSV filenames carry the version.

To regenerate the configs and CSVs:

```bash
.venv/bin/python scripts/export_eval_artifacts.py --artifact-root ml/artifacts
.venv/bin/python scripts/export_eval_artifacts.py --artifact-root ml/artifacts/production
```

## 7. Commands for licensed benchmark datasets

After obtaining licensed local copies, prepare manifests with `ml.shared.datasets.prepare`
(see `docs/BENCHMARK_PROTOCOL.md`), then run the same training scripts with
`--artifact-root ml/artifacts/production --dataset-kind benchmark`:

```bash
# Audio CNN Log-Mel on ASVspoof 2019 LA (official protocol splits)
.venv/bin/python -m ml.audio.training.train_audio \
  --manifest datasets/manifests/asvspoof2019_la.jsonl \
  --arch cnn_logmel --epochs 30 --batch-size 32 --lr 1e-4 \
  --version asvspoof2019la-cnn-v1.0.0 \
  --dataset-name "ASVspoof 2019 LA" --dataset-kind benchmark \
  --artifact-root ml/artifacts/production

# Audio RawNet2 on a GPU host (slow on CPU)
.venv/bin/python -m ml.audio.training.train_audio \
  --manifest datasets/manifests/asvspoof2019_la.jsonl \
  --arch rawnet2 --epochs 30 --batch-size 32 --lr 1e-4 \
  --version asvspoof2019la-rawnet2-v1.0.0 \
  --dataset-name "ASVspoof 2019 LA" --dataset-kind benchmark \
  --artifact-root ml/artifacts/production

# Video Xception on FaceForensics++ c23 face crops
.venv/bin/python -m ml.video.training.train_video \
  --manifest datasets/manifests/ffpp.jsonl \
  --arch xception --image-size 299 --epochs 20 --batch-size 16 --lr 1e-4 \
  --version ffpp-xception-v1.0.0 \
  --dataset-name "FaceForensics++ c23" --dataset-kind benchmark \
  --artifact-root ml/artifacts/production

# Video EfficientNet-B0 on FaceForensics++ c23 face crops
.venv/bin/python -m ml.video.training.train_video \
  --manifest datasets/manifests/ffpp.jsonl \
  --arch efficientnet_b0 --image-size 224 --epochs 20 --batch-size 16 --lr 1e-4 \
  --version ffpp-efficientnet-b0-v1.0.0 \
  --dataset-name "FaceForensics++ c23" --dataset-kind benchmark \
  --artifact-root ml/artifacts/production
```

Then run `ml.shared.evaluation.benchmark` separately for each media type and each
cross-dataset manifest (for example WaveFake and ASVspoof 2021 for audio, Celeb-DF for
video) with validation-only or frozen calibration. Do not merge audio and video scores.
No combined score exists in this repository.

## 8. Completion criteria status

| Criterion | Status |
| --- | --- |
| Audio processes genuine/synthetic audio and outputs classification, score, segment evidence | Implemented and covered by tests on the existing dev checkpoint. |
| Video processes genuine/manipulated video and outputs classification, score, frame evidence | Implemented and covered by tests on the existing dev checkpoint. |
| Real ASVspoof 2019 LA training and in-domain/cross-dataset metrics | NOT DONE: dataset not installed; development fallback reported separately. |
| Real FaceForensics++ c23 training and Celeb-DF cross-dataset metrics | NOT DONE: datasets not installed; development fallback reported separately. |
| Cross-dataset metrics reported separately and honestly | Tooling ready; no cross-dataset metrics recorded yet. |
| Weights, preprocessing configs, training configs and evaluation CSVs exported and versioned | Done for the dev fallback runs under `ml/artifacts/production/` and `docs/evaluation/`. |
| Audio and video independent, no combined score | Preserved. Separate models, metadata and evaluation commands. |
| Weights and datasets not committed to Git | Production weights and raw corpora are ignored; only small dev checkpoints and exported configs/CSVs are in the working tree. |
