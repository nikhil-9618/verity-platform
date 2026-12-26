# Limitations and safe use

## Scope of the conclusions

- A detector result is evidence for a reviewer, not proof. `GENUINE` means the model did not find manipulation signals above the validation-calibrated threshold; it does **not** prove that media is authentic or unaltered.
- `SUSPICIOUS` means the calibrated score passed the threshold. It does not identify the attacker, the tool used or intent.
- `INCONCLUSIVE` is a normal outcome when a score lies between thresholds, audio/video is too short, no face is detected, or too few face frames are available. It must not be shown as "safe".
- Live labels use a wider neutral band than files. A live window or frame whose score is within the margin of the model threshold stays `INCONCLUSIVE`, because microphone and camera capture adds codec, lighting and room-noise differences that the file calibration corpus does not contain. `REALTIME_AUDIO_MARGIN` is 0.05. It comes from scoring 120 real and 60 synthetic telephone-band windows with the dev-v0.6.0 audio model, which was trained with microphone simulation: real speech had a median of 0.27 and a 90th percentile of 0.50, and only 1 of 120 windows reached the 0.85 threshold. `REALTIME_VIDEO_MARGIN` stays 0.25: real face photos scored 0.62 to 0.70 against a 0.668 threshold, and manipulated development frames scored 0.64 to 0.73, so the live video model cannot separate live real faces from edited ones. Live video results are therefore mostly `INCONCLUSIVE`; use file analysis for a verdict. File analysis keeps the calibrated thresholds unchanged.
- Audio and video findings are separate. There is no combined or weighted fake score in the database, API, reports or UI.
- Voice similarity, speaker recognition, face recognition and face presence are **not** identity verification. Identity status is established only by the chosen verification method (enrollment secret, one-time challenge confirmed out of band, or trusted callback attestation).
- Communication indicators are deterministic text rules. They can miss subtle fraud and can flag legitimate urgent or confidential requests. They are not a lie detector or a probability of fraud.
- A verified identity does not cancel risky communication indicators or suspicious media findings. The UI keeps them visible side by side.

## Model limitations

### Audio (AASIST default)

- The official checkpoint was trained on ASVspoof 2019 LA. Upstream cross-dataset EER is 12.35% (ASVspoof2021 LA), 17.04% (2021 DF), 43.01% (InTheWild) and 51.05% (CD-ADD). Upstream in-domain EER is 0.83%, which does not transfer here.
- On the small local calibration corpus, validation/test ROC AUC is 0.25/0.598 and the FRR at the chosen threshold is 1.0; the model mostly returns the INCONCLUSIVE band. This is reported as-is.
- Modern synthetic speech can be acoustically convincing. Compression, noise, microphones and unseen TTS/voice-conversion systems change scores.
- Realtime windows shorter than 64,600 samples are repeated to fill the model input, unlike the upstream evaluation protocol. Live results are provisional.
- The CNN Log-Mel model is the default audio model. Version dev-v0.6.0 was trained on 90 LibriSpeech speakers plus Piper, Edge and Google voices, and the test split uses unseen speakers and unseen voices. Test window EER is 12.2% (ROC-AUC 0.96) on clean audio and 11.7% (ROC-AUC 0.95) on telephone-band audio. Two TTS voices still score low (median 0.66 and 0.26), and some real speakers score high, so a low score is not proof of genuine speech. This is a development corpus, not ASVspoof or WaveFake.

### Video (XceptionNet-style default)

- Trained on one identity with synthetic edits; all video-level and frame-level validation/test metrics are 1.0 because the corpus is trivial and shares one identity. This is not evidence of deepfake detection capability.
- Not trained on FaceForensics++, Celeb-DF, DFDC or WildDeepfake; no pretrained weights for those datasets are included.
- Face detection failure, small faces, occlusion, heavy compression and low resolution produce INCONCLUSIVE or unreliable scores.
- A single suspicious frame is not proof. The verdict uses the median of face-frame scores with a minimum of 3 face frames.
- Temporal inconsistency flags (score jump and face-box IoU) are heuristics without validated probability.

### Missing models and accuracy limits

`rawnet2`, `efficientnet_b0` and `cnn_lstm` have no checkpoint installed. The system reports `NOT_AVAILABLE`; it never substitutes fake outputs.

Licensed benchmark data is not in this workspace: ASVspoof 2019/2021 and WaveFake for audio, FaceForensics++ or Celeb-DF for video. The installed audio model was trained on 90 public LibriSpeech speakers and 10 public TTS voices from three systems. Its test split has unseen speakers and unseen voices, but it is still a development corpus with far less speaker and generator variety than ASVspoof or WaveFake. The installed video model was trained on one identity with synthetic edits, and its live real and edited frames still overlap (0.62 to 0.70 against 0.64 to 0.73). Do not present file or live results as reliable deepfake detection until a model is trained and validated on those benchmark datasets.

## Data and evaluation limits

- ASVspoof 2019/2021, WaveFake, FaceForensics++, Celeb-DF, DFDC and WildDeepfake were unavailable. All metrics in the repository are development calibration results on tiny source-disjoint or video-disjoint corpora, except the cited upstream AASIST model-card numbers. Manifest adapters and a validation-only evaluation runner for the real datasets are now included (see [BENCHMARK_PROTOCOL.md](BENCHMARK_PROTOCOL.md)), but no real dataset has been processed yet and no benchmark metric is recorded.
- No metric on this system is a production accuracy estimate. Thresholds must be recalibrated on representative deployment data with a documented validation split.
- The local audio corpus uses LibriSpeech audio (train.100, train.360, validation, test splits) and Piper, Microsoft Edge and Google TTS voices. Different languages, codecs and voice-conversion systems are still not represented.
- Dataset adapters depend on each dataset's documented folder layout and metadata format. If a local copy differs (renamed folders, partial download), the adapter fails with an explicit error; fix the layout or extend the adapter and add a test.

## Operational and security limitations

- Docker Compose, PostgreSQL triggers at runtime, and Celery execution were prepared but could not be executed in the development sandbox (Docker was not installed). SQLite migration and trigger behavior were tested locally.
- Realtime microphone/camera capture requires a real device and browser permission; the UI handshake and WebSocket server behavior were tested with synthetic frames and audio, but real hardware capture was not exercised in the headless preview.
- Rate limiting falls back to per-process memory if Redis is unavailable. `client_ip` uses the direct peer address; configure trusted proxy headers before exposing the API directly.
- Storage is local private filesystem storage. Multi-host deployments need shared/object storage and a shared secret key.
- Audit chain triggers stop normal UPDATE/DELETE, but a database superuser can drop triggers. The hash chain makes undetected edits difficult unless the chain is rewritten end to end.
- Live WebSocket streams are not recorded; only aggregate counters are stored for audit. This is intentional to limit data retention and privacy exposure.
- Identity enrollment codes are shown once and stored only as salted PBKDF2 hashes. Losing the code requires creating a new identity entry.
- PDF reports are snapshots; after changing model thresholds or rules, old reports keep their original snapshot and disclaimers.

## Safe-use guidance

- Use the platform as a triage and documentation aid alongside human review and established financial/security procedures.
- Never tell a user that media is "authentic" solely because a model returned `GENUINE`.
- For payment or credential requests, verify through an independent trusted channel and follow organisation approval processes even when media looks genuine or identity is verified.
- Treat `NOT_AVAILABLE`, `INCONCLUSIVE`, missing evidence and failed jobs as open questions, not as clean results.
- Report model status (`PRETRAINED..._LOCAL_CALIBRATION` or `DEVELOPMENT_CALIBRATION_ONLY`) and limitations whenever results are shared.
