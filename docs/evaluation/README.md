# Evaluation result files

These CSV files are exported from real model metadata files by
`scripts/export_eval_artifacts.py`. They are **development calibration results only**.
No ASVspoof, WaveFake, ASVspoof 2021, In-the-Wild, FaceForensics++, Celeb-DF, DFDC or
WildDeepfake evaluation record exists here because those datasets are not installed.

## Files

- `audio_aasist-aasist-asvspoof2019la-official-dev-v0.1.0-eval.csv`
  Official AASIST checkpoint trained upstream on ASVspoof 2019 LA; locally calibrated on
  the LibriSpeech + Piper TTS development corpus. Local metrics are poor.
- `audio_cnn_logmel-dev-v0.3.0-eval.csv`
  Previous CNN Log-Mel development baseline (existing default demo artifact).
- `audio_cnn_logmel-dev-v0.4.0-eval.csv`
  CNN Log-Mel retrained with binary cross-entropy + label smoothing, AdamW lr 1e-4,
  pitch/time-stretch augmentation, validation-EER selection and early stopping.
- `video_xception-dev-v0.1.0-eval.csv`
  Previous Xception development baseline (existing default demo artifact).
- `video_xception-dev-v0.2.0-eval.csv`
  Xception retrained on the single-portrait synthetic-edit development corpus with Mixup
  and validation video-AUC selection.
- `video_efficientnet_b0-dev-v0.1.0-eval.csv`
  EfficientNet-B0 comparison candidate trained on the same development corpus. It stopped
  early and shows poor results; this is reported as measured.

## Columns

`dataset, split, metric, value, threshold, samples`

Values are copied from the metadata. Empty values mean the metric could not be computed
(for example, precision when a model predicts no positive cases). Thresholds are fitted on
validation data only.

## Missing benchmark records

The following records are intentionally absent:

- ASVspoof 2019 LA (in-domain audio)
- WaveFake (cross-dataset audio)
- ASVspoof 2021 LA / DF (cross-dataset audio, frozen calibration required)
- In-the-Wild (cross-dataset audio, if accessible)
- FaceForensics++ c23 (in-domain video)
- Celeb-DF v2 (cross-dataset video)

See [../TRAINING_REPORT.md](../TRAINING_REPORT.md) and
[../BENCHMARK_PROTOCOL.md](../BENCHMARK_PROTOCOL.md) for the exact missing dependencies,
measured development results, published reference numbers (clearly marked as not measured)
and commands to run on licensed copies.
