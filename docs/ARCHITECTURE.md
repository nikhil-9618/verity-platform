# Architecture

## Overview

```
Browser (React + TypeScript + Tailwind + Recharts)
   |  HTTPS / WSS (nginx TLS in Docker; Vite proxy in development)
   v
nginx  ---> static SPA
   |
   +--/api/v1/*--------------------------> FastAPI (uvicorn)
   |                                          |-- auth, RBAC, rate limit
   |                                          |-- uploads, signed URLs
   |                                          |-- audio / video analysis jobs
   |                                          |-- verification sessions, reports (PDF)
   |                                          |-- /api/v1/realtime/audio|video (WebSocket)
   |                                          |
   |                                          +--> PostgreSQL (prod) / SQLite (dev)
   |                                          +--> private storage volume (uploads, evidence)
   |                                          +--> Redis (rate limit, Celery broker)
   |                                          +--> Celery worker --> ml.audio / ml.video inference
   |                                          +--> Celery beat   --> media retention cleanup
   v
Celery worker uses the same image and code path as the API.
```

In local development (`TASK_BACKEND=local`) jobs run in a small thread pool in the API process. In Docker (`TASK_BACKEND=celery`) jobs are queued to Celery. `TASK_BACKEND=sync` leaves jobs `QUEUED` for deterministic tests, which then call the public job processor directly.

## Backend modules

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | App factory, lifespan (runtime validation, storage dirs, tables when enabled, role seeding, bootstrap admin, model registry sync), CORS, security headers, exception handlers, routers. |
| `backend/app/core/` | Settings from environment, JWT/Argon2id/signed-file-token helpers, UTC time helpers. |
| `backend/app/database/` | SQLAlchemy engine/session, declarative `Base`, table creation, role seeding, bootstrap admin. |
| `backend/app/models/entities.py` | ORM schema. `audio_results` and `video_results` are separate tables linked to `analysis_jobs`; no column stores a combined fake score. |
| `backend/app/api/routes/` | `auth`, `media`, `analysis`, `evidence`, `reports`, `models`, `verification`, `admin`, `realtime`. |
| `backend/app/api/deps.py` | Bearer authentication for HTTP, role checks, rate-limit hook. |
| `backend/app/services/` | Job dispatch/processing, model registry sync, validation, communication rules, verification logic, report snapshots and PDF, signed URLs, audit hash chain, retention cleanup. |
| `backend/app/workers/celery_app.py` | Celery app, `process_analysis_job`, daily `cleanup_expired_media_task`. |
| `backend/alembic/` | Initial schema migration and audit immutability triggers. |

### Analysis flow

1. `POST /api/v1/audio/upload` or `/video/upload` validates the file (size, extension, declared MIME, magic bytes, decode metadata), stores it privately with a random name, records SHA-256 and metadata, and returns the media record.
2. `POST /api/v1/audio/analyze` or `/video/analyze` creates `analysis_jobs` and dispatches `process_job`.
3. `process_job` runs the configured real detector with an evidence directory for that job (`storage/evidence/JOB-xxxx`), then stores a separate `audio_results` or `video_results` row and `evidence_items`.
4. A completed job gets one `ANALYSIS` report snapshot with the finding, thresholds, limitations and signed evidence references.
5. Frontend polls `GET /api/v1/analysis/jobs/{id}` from the shared `useJobPolling` hook.

### Realtime flow

- `WS /api/v1/realtime/audio|video`.
- First message must be JSON `{ "type": "start", "token": "<access JWT>", "consent": true, "mode": "audio" | "video" }`. Consent absence closes with 4403 `CONSENT_REQUIRED`; bad token 4401; read-only role 4403 `FORBIDDEN_ROLE`; wrong mode 4400 `MODE_MISMATCH`.
- After `ready`, audio clients send 16 kHz mono PCM16 chunks (`pcm16_base64`); video clients send JPEG frames (`image_base64`).
- Inference runs in a worker thread. Buffers are memory-only; frames and audio are never written to disk or the database. Only aggregate counts are kept for audit.
- Video results are provisional until enough face frames are present (default 5). Audio results are provisional window scores. The UI labels all live output as provisional and it never creates a stored report.
- `stop` closes the socket cleanly with code 1000. Queue bounds and message size limits protect the server.

### Verification and communication assessment

- Trusted identities are `TRUSTED_CONTACT` (challenge-response or trusted callback) or `REGISTERED_IDENTITY` (enrollment code shown once, stored as salted PBKDF2 hash).
- Verification sessions can link one completed audio job and one completed video job owned by the same user. Media findings are copied into the session as **separate** audio/video findings, never merged, and they never change identity status by themselves.
- Communication indicators are deterministic rules over the request text (`communication_rules.py`). High-risk indicators add recommended actions such as `DO_NOT_TRANSFER_FUNDS`.
- Recommended actions combine identity status, indicator risk and media findings. Verification never erases indicators or suspicious media findings.
- Every state change creates a `verification_events` row and audit entry. A `VERIFICATION` report snapshot is created and can be rendered to PDF.

## ML pipelines

```
Audio file -> decode (soundfile/ffmpeg, 16 kHz mono)
           -> AASIST: 64,600-sample windows (hop 32,000), logits -> temperature scaling -> score per window -> mean score -> thresholds
           -> CNN Log-Mel baseline: log-mel features -> CNN -> score per window
           -> classification: <= low GENUINE, >= high SUSPICIOUS, else INCONCLUSIVE
           -> waveform, mel-spectrogram, MFCC summary, spectrogram PNG, limitations

Video file -> sample frames every 0.5 s (max 60)
           -> face detection (YuNet ONNX, Haar fallback)
           -> face crop 160x160 -> XceptionNet-style classifier -> calibrated score per frame
           -> median of face-frame scores (minimum 3 face frames) -> thresholds
           -> timeline, suspicious frames, face-crop JPEGs, timeline montage, heuristic temporal flags
           -> limitations
```

No code path combines audio and video outputs. If only one modality is submitted, the other is `NOT_AVAILABLE`/`null`.

## Data model (main tables)

`roles`, `users`, `refresh_tokens`, `media_files`, `analysis_jobs`, `audio_results`, `video_results`, `evidence_items`, `trusted_identities`, `verification_sessions`, `verification_events`, `reports`, `model_versions`, `audit_logs`.

- Audio findings live in `audio_results`; video findings in `video_results`. Their only shared parent is `analysis_jobs`.
- Reports have a readable ID (`RPT-0001`) and store the latest JSON snapshot in `content` (rebuilt and saved when the report is viewed or exported).
- `audit_logs` store `prev_hash`, `entry_hash`, action, actor, resource and canonical JSON details. The chain is verified by `GET /api/v1/admin/audit/verify`.

## Frontend routes

| Route | Purpose |
| --- | --- |
| `/login`, `/register` | Authentication; access token kept in memory, session restored through refresh cookie. |
| `/` | Dashboard: summary counts, recent jobs, separation policy. |
| `/audio` | Audio upload and analysis workspace. |
| `/video` | Video upload and analysis workspace. |
| `/realtime` | Consent-gated microphone/camera live monitor with provisional results. |
| `/verification` | Trusted identities, verification sessions, indicators, recommended actions. |
| `/reports`, `/reports/:reportId` | Report list/detail and PDF download. |
| `/settings` | Profile, password change, media deletion, audit activity, model performance tab, audit chain check. |
| `/admin` | ADMIN only: users, roles, deactivate, delete, deployment status and audit log. |
| `/models` | Redirects to `/settings?tab=models`. |
| `*` | Not found page. |

There are no history or evidence pages. Recent jobs are on the dashboard, and evidence images (spectrograms, face crops, timelines) appear inside the audio and video result panels through short-lived signed links.

## Design choices

- SQLite + local thread pool + in-memory limiter keep local setup simple; PostgreSQL + Redis + Celery + nginx are used in Compose.
- Model artifacts and metadata are versioned files under `ml/artifacts/`; the API reads them and reports `NOT_AVAILABLE` rather than inventing missing models.
- `GET /api/v1/models` exposes thresholds, metrics scope, warnings, limitations and upstream results for transparency.
