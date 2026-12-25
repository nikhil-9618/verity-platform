# Android client implementation plan

This is the plan produced before building the Android client. It maps the seven
workbench screens to the existing FastAPI backend and to the lightweight
on-device audio model.

## 1. Backend contract summary (inspected)

| App action | Backend endpoint | Notes |
|---|---|---|
| Sign in / register | `POST /api/v1/auth/code-login`, `POST /api/v1/auth/code-register` | Returns a 15-minute Bearer token and sets an HttpOnly `refresh_token` cookie. Android keeps the cookie in the HTTP cookie jar and the access token in `EncryptedSharedPreferences`. |
| Refresh / sign out | `POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me` | A 401 triggers one refresh attempt. A failed refresh clears tokens and returns to Login. |
| Upload media | `POST /api/v1/media/upload` (multipart: `media_type`, `file`) | Backend enforces signature, extension, duration and size limits. The app validates first and streams the file. The backend has no chunk session, so retries restart the upload. |
| Queue analysis | `POST /api/v1/audio/analyze`, `POST /api/v1/video/analyze` with `{media_id}` | Returns `analysis_id` (DB id) and `job_id` (`JOB-...`). |
| Poll status and result | `GET /api/v1/analysis/{analysis_id}` | `audio_result` and `video_result` are separate fields. Only one is populated. |
| Dashboard | `GET /api/v1/analysis/summary`, `GET /api/v1/analysis/history`, `GET /api/v1/verification/sessions` | Pending verification count comes from real sessions. |
| Model status / performance | `GET /api/v1/models` | Separate `audio` and `video` arrays with `weights_present`, status, thresholds and metrics. |
| Verification | `POST/GET/DELETE /api/v1/verification/identities`, `POST/GET /api/v1/verification/sessions`, `GET /api/v1/verification/{id}`, `POST /api/v1/verification/{id}/events` | Sessions require an active trusted identity. Linked media fields take the numeric analysis id (`analysis_id`), not `JOB-...`. |
| Reports | `GET /api/v1/reports`, `GET /api/v1/reports/{report_id}`, `GET /api/v1/reports/{report_id}/pdf` | PDF is fetched with Bearer auth and shared from app cache through FileProvider. |
| Real-time audio | `WS /api/v1/realtime/audio` | First message `{type:"start", token, consent:true, mode:"audio"}`. Later messages `{type:"audio", timestamp_ms, sample_rate:16000, pcm16_base64}`. |
| Real-time video | `WS /api/v1/realtime/video` | Same start message; later messages `{type:"video_frame", timestamp_ms, image_base64}`. |
| Private media / evidence | `GET /api/v1/media/{id}/content`, evidence artifact URLs | Fetched through the authenticated client; no storage path or raw URL is displayed. |

Backend real-time responses are always `provisional: true`. They never replace
the final offline job classification.

## 2. Exported on-device audio model

The repository did not contain `audio_cnn.tflite`. The trained checkpoint
`ml/artifacts/production/audio/audio_cnn_logmel.pt` (`cnn_logmel`, version
`dev-v0.4.0`, status `DEVELOPMENT_CALIBRATION_ONLY`) is exported by
`scripts/export_audio_cnn_tflite.py`.

| Property | Value |
|---|---|
| Input | `float32[1, 64, 201]` raw Log-Mel dB values |
| Feature path | 16 kHz mono PCM, 2.0 s window (32,000 samples), 1.0 s hop; remove mean, peak-normalize to 0.95; Hann window 400 samples centered in 512; n_fft 512; hop 160; 64 HTK Mel filters 20-7600 Hz; power spectrum; dB with `top_db=80`, floor `1e-10` |
| In-graph steps | Per-sample `(x - mean) / max(std_unbiased, 1e-5)`, four Conv2d/BatchNorm/ReLU/MaxPool blocks (16, 32, 64, 128), global average pool, linear layer to two logits |
| Output | `float32[1, 2]` logits `[genuine, manipulated]` |
| Score | `sigmoid(logit_manipulated / temperature)`, temperature `0.500076` |
| Thresholds | low `0.408301`, high `0.596076` |
| Label | Always `PROVISIONAL` for live screening. Model version is shown next to the result. |
| Asset metadata | `audio_cnn_meta.json` with version, thresholds, shape, SHA-256 and parity check |

The export script checks TFLite logits against PyTorch logits on synthetic
spectrograms and a real waveform feature path. The exported weights are not
committed to Git.

## 3. Screen order

1. **Login / Register** — plain two-field form, inline field errors, encrypted token storage.
2. **Dashboard** — summary line, recent investigations table, model status panel, pull-to-refresh.
3. **Audio Analyzer** — file validation, streaming upload, JobPollWorker polling, waveform and spectrogram canvases, plain-text result block, segments table with seek, collapsed metadata, visible limitations.
4. **Video Analyzer** — file validation, upload/polling, ExoPlayer with frame stepping, frame strip with evidence images, timeline markers, separate result block, limitations.
5. **Communication Verification** — trusted identity registration (needed for session creation), new session form, session header, separate audio/video lines, three-step checklist with Record outcome for the active method, read-only backend request indicator checkboxes, plain-prose assessment, recommended action list, audit events.
6. **Real-Time Monitor** — built last, after offline results work. Consent gate; audio uses AudioRecord + on-device TFLite Log-Mel CNN and also streams 2 s PCM windows to the audio WebSocket for backend provisional re-evaluation; video streams sampled CameraX frames to the video WebSocket. Every live row carries `PROVISIONAL`. WebSocket drops mark the stream `TERMINATED` and keep partial rows provisional.
7. **Reports and Settings** — document-style report viewer with Audio / Video / Identity / Limitations sections and Share PDF; settings tabs for Account, Privacy (local cache retention preference, separate training and recording consent toggles, both off by default) and Model performance (separate metrics tables).

## 4. Separation and honesty rules enforced in code

- `AudioResult` and `VideoResult` are separate domain models. There is no combined result class, field or score.
- Every audio and video result view prints: "Detection is not identity proof. A result is model output, not proof of manipulation."
- No fallback predictions exist. Missing model, unreachable backend, failed job or missing report renders an inline error.
- Consent is stored per live session and is checked before AudioRecord or CameraX starts.
- No live recording is written to disk. Pickers copy to app-private cache only for validation/upload; cache files are deleted after upload.
- No API keys or credentials are embedded. The base URL is a `BuildConfig` field. Debug may use HTTP for the emulator host only; release requires HTTPS.

## 5. Known gaps and constraints

- The backend has no resumable upload session. Uploads are streamed and cancellable, but a retry starts from zero.
- Backend default upload limit is 50 MB even though the client picker allows up to 100 MB (audio) and 500 MB (video) as requested. A server 413/422 error is shown inline.
- The on-device model is a small development-calibration CNN. Its live score is provisional and can be wrong; the backend model status is shown separately.
- Android instrumented tests need an emulator or device. This environment has no Android device, so only JVM unit tests and build checks can be executed here.
