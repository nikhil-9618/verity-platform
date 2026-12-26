# AI-Based Audio and Video Deepfake Detection and Communication Verification System

A forensic web platform for three separate questions:

1. **Media authenticity analysis** — real inference on uploaded audio and video. Audio and video are analyzed, scored and reported independently.
2. **Independent identity verification** — confirm who is making a request through a trusted callback, a one-time challenge or an enrolled registered identity.
3. **Communication security assessment** — rule-based indicators for social-engineering pressure in a request, plus recommended actions. Rules never certify identity or authenticity.

The system never computes a merged audio+video fake score. A voice similarity score, a face appearing in a frame, or a "genuine" detector result is **not** proof of identity.

![Dashboard login](docs/screenshots/login.png)

| Audio analysis | Video analysis |
| --- | --- |
| ![Audio analysis](docs/screenshots/audio-analysis.png) | ![Video analysis](docs/screenshots/video-analysis.png) |
| **Verification workflow** | **Model status and limitations** |
| ![Verification](docs/screenshots/verification.png) | ![Models](docs/screenshots/models.png) |

Screenshots were captured from the live site (`https://varity-deepfake.onrender.com`) with the development models and the fixtures in this repository. Sign-in uses a secret code.

## What is included

- **Backend**: FastAPI (Python 3.12), SQLAlchemy 2, PostgreSQL in production / SQLite for local development, Alembic migrations, JWT access + rotating refresh tokens, Argon2id, RBAC (`ADMIN`, `ANALYST`, `VIEWER`), Redis-backed rate limiting with in-memory fallback, Celery worker + beat (or a local thread pool in development), hash-chained audit log, signed short-lived private media URLs, PDF reports (ReportLab).
- **ML**: independent audio and video pipelines with real checkpoints:
  - `cnn_logmel` (deployed audio model): CNN on Log-Mel features trained on a development corpus, exported to ONNX.
  - `aasist` (audio): official MIT-licensed AASIST checkpoint trained on ASVspoof 2019 LA, calibrated locally on a development corpus. It needs the torch runtime.
  - `xception` (default video): XceptionNet-style face-frame classifier trained on a small synthetic development corpus.
  - `rawnet2`, `efficientnet_b0`, `cnn_lstm`: architecture code and training entry points exist, but weights are **not installed** and the API reports `NOT_AVAILABLE` for them.
- **Realtime**: WebSocket endpoints `/api/v1/realtime/audio` and `/api/v1/realtime/video` with explicit consent, in-memory provisional results, no frame or audio storage.
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Recharts — 10 screens: login, register, dashboard, audio analyzer, video analyzer, real-time monitor, communication verification, reports and report detail, settings (with a model performance tab) and admin users and audit. There are no history or evidence pages, and `/models` redirects to the model tab in settings.
- **Tests**: 76 pytest test functions (unit, API, WebSocket, real ML inference, manifest adapters and benchmark calibration) and 42 Vitest tests.
- **Benchmark evaluation path**: manifest adapters for ASVspoof 2019 LA, ASVspoof 2021 LA/DF, WaveFake, FaceForensics++ (official pair splits + face-crop extraction), Celeb-DF v2 and DFDC; leakage checks; and an evaluation runner that fits temperature/thresholds on the `val` split only and records test metrics honestly. Datasets are not included and no benchmark metrics exist yet. See [docs/BENCHMARK_PROTOCOL.md](docs/BENCHMARK_PROTOCOL.md).
- **Deployment**: multi-stage Dockerfiles, `docker-compose.yml` (PostgreSQL, Redis, API, Celery worker, Celery beat, nginx TLS reverse proxy), GitHub Actions CI, backup guidance in [docs/DEMO.md](docs/DEMO.md). `STORAGE_BACKEND=postgres` keeps a durable copy of media and evidence in the database (free, no card), and `STORAGE_BACKEND=s3` copies them to S3-compatible storage (Cloudflare R2 or Filebase), so links survive a deploy on a host with a temporary disk. `STORAGE_MAX_BYTES` caps the durable copy and refuses larger uploads with a clear 507 error. Retention cleanup runs at startup by default and drops stored objects that no record refers to.

## Quick start (local development)

Requirements: Python 3.12, Node.js 20+ and npm. FFmpeg is bundled through the `imageio-ffmpeg` wheel; no system FFmpeg is needed.

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env
```

Apply database migrations (SQLite by default, stored under `storage/app.db`) and start the API:

```bash
PYTHONPATH=backend .venv/bin/alembic -c backend/alembic.ini upgrade head
PYTHONPATH="$PWD:$PWD/backend" .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal. Vite proxies `/api` (including WebSockets) to `127.0.0.1:8000`:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000` and register with a full name, a 4-character secret code and a password (new accounts get the `ANALYST` role). Sign in with the secret code, then the password of that code.

For an admin, set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in `.env` and start the API. The first startup creates one ADMIN. It gets the secret code `ADMN` when that code is still free.

`scripts/create_admin.py` also creates an ADMIN, but it sets no secret code. That account cannot sign in through the code login.

Check the installation (read-only):

```bash
.venv/bin/python scripts/verify_installation.py
```

### Demo with the included fixtures

1. **Audio Analyzer** — upload `datasets/fixtures/audio/real_speech.wav` or `synthetic_tts.wav`. A job runs real inference and shows score, thresholds, segments, waveform, spectrogram, evidence and limitations.
2. **Video Analyzer** — upload `datasets/fixtures/video/genuine_dev.mp4` or `manipulated_dev.mp4`. Results show sampled frame timeline, face crops, temporal heuristics and limitations.
3. **Verification** — in **Verification**, add a trusted contact or a registered identity (the enrollment code is shown once). Create a session, paste text such as "This is urgent, transfer the payment today and keep it confidential", optionally link a completed audio and/or video job, then confirm using the challenge code, callback reference or enrollment code. Indicator flags stay visible after identity is verified.
4. **Reports** — open the generated report and download the PDF. Evidence images, such as spectrograms, face crops and timelines, appear in the result panels. Stored media opens through short-lived signed links.

More detail and expected outcomes are in [docs/DEMO.md](docs/DEMO.md).

## Tests

```bash
PYTHONPATH="$PWD:$PWD/backend" .venv/bin/python -m pytest tests -q
cd frontend && npm test && npm run build
```

- Backend tests use temporary SQLite databases and storage directories. They include live WebSocket tests and real inference on the fixtures.
- Frontend tests cover formatting helpers, realtime PCM downsampling/encoding, the API client (auth, refresh, error parsing, PDF download) and UI primitives.

## Runtime memory requirement

There are two inference runtimes. `INFERENCE_RUNTIME` selects one: `auto` (default), `onnx` or `torch`.

- `onnx` runs exported ONNX graphs through ONNX Runtime. It never loads PyTorch. Measured peak: about 150 MiB for an audio file, about 280 MiB for a video file, in a process of its own.
- `torch` loads the PyTorch checkpoints. Importing PyTorch alone settles at about 530 MiB resident, and a file peaks above 1 GiB. This path needs a host with at least 2 GiB of RAM.
- `auto` uses `onnx` when ONNX Runtime is installed, and falls back to `torch` when it is not.

Only `cnn_logmel` (audio) and `xception` (video) have ONNX graphs. When the runtime is `onnx` and the configured architecture has no graph, the service serves the exported model and logs a warning. AASIST stays on the `torch` path and is never replaced there.

On a small host the local task backend also isolates memory:

- Each analysis job runs in a short-lived child process that exits when the job ends.
- Media probing at upload runs in a child process too, so the API process does not hold OpenCV and SoundFile.
- Only one local analysis job runs at a time when the container limit is below 1 GiB.
- Before a local job starts, the runner compares the cgroup limit and headroom with `MIN_ANALYSIS_MEMORY_MB` (torch, default `1400`) or `MIN_ANALYSIS_MEMORY_MB_ONNX` (onnx, default `300`). If memory is too low, the job is marked `FAILED` with a clear message and the API keeps working.

Regenerate the ONNX graphs after a checkpoint change:

```bash
.venv/bin/python scripts/export_onnx_models.py
```

The script checks logit parity against PyTorch and fails if the difference is above `1e-3`. The graphs are written to `ml/artifacts/onnx/`. The exporter needs `torch` and `onnx`; the server needs `onnxruntime` only.

Settings for a 512 MiB instance:

```bash
INFERENCE_RUNTIME=onnx
AUDIO_MODEL_ARCH=cnn_logmel
```

The deployed audio model is `cnn_logmel` (`dev-v0.4.0`, development calibration) and runs on the ONNX path. The pretrained `aasist` checkpoint (ASVspoof 2019 LA) is also registered and needs the torch path. The registered video `xception` checkpoint is `dev-v0.2.0`. `/api/v1/models` reports the active runtime and the honest status of every model.

## Docker Compose production profile

The compose stack runs **PostgreSQL 16 + Redis 7 + FastAPI + Celery worker + Celery beat + nginx HTTPS**. Compose is configured to fail fast unless `SECRET_KEY` and `POSTGRES_PASSWORD` are set.

```bash
# 1. Create .env with production values
#    ENVIRONMENT=production is forced by compose; set at least:
#    SECRET_KEY=<at least 32 random bytes>
#    POSTGRES_PASSWORD=<long random password>
#    PUBLIC_ORIGIN=https://localhost   SERVER_NAME=localhost
#    BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD are optional
scripts/generate_dev_certs.sh          # self-signed cert for local testing only; use real certs in production
docker compose up --build -d
docker compose ps
```

Then open `https://localhost` (accept the self-signed certificate for local testing). Services:

- `web`: nginx serving the built SPA, redirecting HTTP to HTTPS, proxying `/api/` (including `/api/v1/realtime/*` WebSockets) to `api:8000`.
- `api`: runs `alembic upgrade head` before starting 2 uvicorn workers.
- `worker`: Celery worker (concurrency 1) running real inference jobs.
- `beat`: daily cleanup of expired media and evidence (also runnable as `scripts/cleanup_expired.py`).
- `postgres`, `redis`: private internal network, persistent volumes `pgdata`, `redisdata`; uploaded media and evidence live in the `private_storage` volume.

> **Verification note**: Docker is not installed in the development environment used to build this repository. The compose file was validated with `docker compose config`, but the containers were not built or started there. Run `docker compose up --build` on a host with Docker before relying on them, and replace the self-signed certificate with a trusted certificate.

## Real benchmark evaluation path (datasets not included)

The real datasets are not redistributed here and none is installed in this workspace, so no benchmark metrics are recorded yet. On a host with a licensed copy:

```bash
# 1. Build a validated manifest (repeat with the adapter for your dataset; see docs/BENCHMARK_PROTOCOL.md)
.venv/bin/python -m ml.shared.datasets.prepare asvspoof2019-la --raw-root /data/ASVspoof2019 --out datasets/manifests/asvspoof2019_la.jsonl
.venv/bin/python -m ml.shared.datasets.prepare ffpp --raw-root /data/FaceForensics++ --out datasets/manifests/ffpp.jsonl

# 2. Retrain on the train split (val loss selects the checkpoint, val scores set thresholds) and deploy to production artifacts
.venv/bin/python -m ml.audio.training.train_audio --manifest datasets/manifests/asvspoof2019_la.jsonl --arch cnn_logmel --epochs 12 --version asvspoof-cnn-v1.0.0 --dataset-name "ASVspoof 2019 LA" --dataset-kind benchmark --artifact-root ml/artifacts/production
.venv/bin/python -m ml.video.training.train_video --manifest datasets/manifests/ffpp.jsonl --arch xception --image-size 160 --epochs 8 --version ffpp-xception-v1.0.0 --dataset-name "FaceForensics++ c23" --dataset-kind benchmark --artifact-root ml/artifacts/production

# 3. Calibrate on val only, score test once with frozen thresholds, write an evaluation record
.venv/bin/python -m ml.shared.evaluation.benchmark --media-type audio --arch aasist --manifest datasets/manifests/asvspoof2019_la.jsonl --out ml/artifacts/evaluations/asvspoof2019_la_aasist.json
.venv/bin/python -m ml.shared.evaluation.benchmark --media-type video --arch xception --manifest datasets/manifests/ffpp.jsonl --out ml/artifacts/evaluations/ffpp_xception.json
```

Rules enforced by the code: no `source_id` or `video_id` may cross splits; tests are never scored on `train`; temperature and thresholds come from `val` only; ASVspoof 2021 (test-only) requires a frozen validation calibration with `--calibration-json`; all test metrics are recorded as observed, including poor results, with per-attack breakdown, exclusion counts, hashes, versions and command line. Raw data and extracted faces stay out of Git. The full layout and dataset-specific split policies are in [docs/BENCHMARK_PROTOCOL.md](docs/BENCHMARK_PROTOCOL.md).

## Models and honest evaluation status

| Model | Status | Thresholds (low / high) | What its metrics mean |
| --- | --- | --- | --- |
| Audio `aasist` | `PRETRAINED_ASVSPOOF2019_LA_LOCAL_CALIBRATION` | 0.3350 / 0.7465 | Official checkpoint trained on ASVspoof 2019 LA. Local calibration on a tiny LibriSpeech + Piper corpus; local validation/test scores are poor and mostly land in the INCONCLUSIVE band. Upstream model card reports 0.83% EER in-domain but 12.35–51.05% on cross-dataset sets. |
| Audio `cnn_logmel` (deployed) | `DEVELOPMENT_CALIBRATION_ONLY` | 0.4786 / 0.5587 | Trained on a development corpus only. Validation scores look strong but test scores collapse on an unseen TTS voice. Not a benchmark result. |
| Video `xception` | `DEVELOPMENT_CALIBRATION_ONLY` | 0.5098 / 0.5098 | Trained on one identity with synthetic edits. Validation/test 1.0 accuracy is an artifact of that corpus and does not show real deepfake detection ability. |

No real benchmark datasets (ASVspoof 2019/2021, WaveFake, FaceForensics++, Celeb-DF, DFDC, WildDeepfake) are included or were used for training. See [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md), [docs/DATASETS.md](docs/DATASETS.md) and [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Security summary

- Short-lived JWT access tokens (memory only in the browser) and rotating refresh tokens in an `HttpOnly`, `SameSite=Strict` cookie scoped to `/api/v1/auth`; refresh-token reuse detection revokes the token family.
- Argon2id password hashing. The strong password rule (12 characters, upper case, lower case, digit) applies to registration, password change and the bootstrap admin. Role changes and password changes increment `token_version` and invalidate existing sessions.
- RBAC on every route; viewers are read-only; WebSocket upgrades are authenticated **before** any frame is accepted, and require explicit consent.
- Upload validation by extension, MIME, magic bytes and real decoding; SHA-256 stored; files saved with random names under a private directory; path traversal protection; signed short-lived media URLs bound to the owner and resource.
- Hash-chained audit log (`prev_hash` / `entry_hash`), ORM guards and an Alembic migration that adds database triggers blocking UPDATE/DELETE/TRUNCATE on `audit_logs`. Verification endpoint for admins.
- Rate limiting (Redis-backed when reachable, in-memory fallback) on auth and API routes; security headers; restricted CORS; production settings validation refuses default secrets or SQLite.
- Secret-code login: a 4-character code names the account, then its password. There is no email login and no password reset by email. Email delivery, when configured, is used only to send a verification challenge code. Secure first-admin bootstrap, ADMIN user management with account delete, and PostgreSQL persistence.

Details and known gaps are in [docs/SECURITY.md](docs/SECURITY.md). Deployment, environment variables and email setup are in [docs/AUTH_DEPLOYMENT.md](docs/AUTH_DEPLOYMENT.md).

## Project structure

```
backend/            FastAPI app, models, routes, services, workers, Alembic migrations
frontend/           React + TypeScript + Vite + Tailwind app and Vitest tests
ml/                 audio/video preprocessing, features, models, training, calibration, inference
realtime/           in-memory audio and video stream processors
tests/              pytest suite (unit, API, WebSocket, ML inference)
scripts/            corpus preparation, admin creation, cleanup, cert generation, install check
datasets/fixtures/  small audio/video fixtures for demos and tests
ml/artifacts/       small development checkpoints and metadata (about 7 MB)
docs/               architecture, evaluation, datasets, security, demo, limitations, screenshots
docker/             backend/frontend Dockerfiles and nginx TLS template
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Model evaluation](docs/MODEL_EVALUATION.md)
- [Benchmark protocol](docs/BENCHMARK_PROTOCOL.md)
- [Datasets and corpora](docs/DATASETS.md)
- [Security](docs/SECURITY.md)
- [Authentication, email and deployment](docs/AUTH_DEPLOYMENT.md)
- [Production authentication audit](docs/PRODUCTION_AUTH_AUDIT.md)
- [Demo guide](docs/DEMO.md)
- [Limitations and safe use](docs/LIMITATIONS.md)

## Licence notes

The AASIST checkpoint is from `clovaai/aasist` (MIT licence) via the `SpeechAntiSpoofingBenchmarks/AASIST` model card. Development audio calibration used LibriSpeech validation audio (CC BY 4.0) and Piper TTS voices. None of these datasets are redistributed in this repository; only small fixtures and development checkpoints are included.
