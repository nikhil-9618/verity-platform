# Demo guide

This walkthrough uses the running app, the included fixtures and local SQLite. It matches the flows that were exercised in the browser during development (see screenshots in `docs/screenshots/`).

## 1. Start the app

Follow the README quick start:

- API on `http://127.0.0.1:8000`
- Frontend on `http://localhost:3000`

Optional: check the installation first:

```bash
.venv/bin/python scripts/verify_installation.py
```

## 2. Create an account

Open `http://localhost:3000/register` and register with an email and a password of at least 12 characters containing upper case, lower case and a digit (for example `PreviewPass#2026`). New accounts are `ANALYST`. They land on the Dashboard.

To try admin features (role management and audit chain verification in Settings), create an admin separately:

```bash
.venv/bin/python scripts/create_admin.py --email admin@example.com
```

## 3. Audio authenticity analysis

1. Open **Audio Analyzer**, drag or select `datasets/fixtures/audio/real_speech.wav` (or `synthetic_tts.wav`) and click **Analyze audio**.
2. The job moves from `QUEUED` to `COMPLETED`. The result shows:
   - classification (`GENUINE`, `SUSPICIOUS` or `INCONCLUSIVE`) with the decision score on the threshold bar,
   - calibrated thresholds (low 0.3350 / high 0.7465 for the default AASIST model),
   - segments, waveform, Log-Mel spectrogram, evidence and the limitations list.
3. Expected observation with the default model: `real_speech.wav` scores about 0.5026 and is `INCONCLUSIVE`. This is the honest result for an AASIST model trained on ASVspoof 2019 LA on unseen real speech; do not expect a confident genuine label.

## 4. Video authenticity analysis

1. Open **Video Analyzer** and upload `datasets/fixtures/video/manipulated_dev.mp4` (or `genuine_dev.mp4`).
2. The result shows the separate video finding, face-frame timeline, suspicious frames, face-crop evidence images and timeline montage, and limitations.
3. Expected observation: `genuine_dev.mp4` → `GENUINE` (about 0.1978); `manipulated_dev.mp4` → `SUSPICIOUS` (about 0.9995). These clips come from the single-identity development corpus, so the frames look clear; this is not evidence of real deepfake performance.

Audio and video results are separate. Linking both to a verification session keeps two findings and never produces a combined score.

## 5. Identity verification and communication assessment

1. Open **Verification**. Under trusted identities, add a `REGISTERED_IDENTITY` (for example label `Preview Finance Director`, identifier `director@preview.example`). The enrollment code (starts with `ENR-`) is shown once. Copy it. A `TRUSTED_CONTACT` receives a challenge code in the session instead.
2. In **New verification session**, enter the claimed identity, channel and request text. A high-risk example:

   > This is urgent. Please transfer the payment today to the new bank details and keep this confidential.

3. Link the completed audio job and/or video job if desired. Choose the method:
   - **Challenge response**: the session displays a one-time code. Enter it in the confirmation panel (wrong codes count toward a 5-attempt limit).
   - **Registered identity**: enter the enrollment code shown at creation.
   - **Trusted callback**: call the registered identifier yourself, then confirm with the displayed reference and outcome. The API requires an explicit attestation flag.
4. Before confirmation, the session shows rule indicators (for example urgent payment, urgency pressure, secrecy request, new payment details) and recommended actions led by `DO_NOT_TRANSFER_FUNDS`, `VERIFY_USING_TRUSTED_CHANNEL` and `DO_NOT_ACT_ON_REQUEST_YET`.
5. With `videos` linked and the manipulated clip marked `SUSPICIOUS`, after confirming identity the status becomes `VERIFIED` while the video finding stays `SUSPICIOUS` and the recommended actions still include `DO_NOT_ACCEPT_MEDIA_AS_PROOF` and `ESCALATE_SECURITY_REVIEW`.
6. Open **Reports**, find the generated verification report (`RPT-...`), view the snapshot and download the PDF.

The verification page also lists session events with timestamps and outcomes. Nothing in the UI labels a voice or face match as identity proof.

## 6. Realtime monitor (consent required)

1. Open **Realtime**. Read the consent notice and tick the consent checkbox.
2. Choose **Audio** (microphone) or **Video** (camera) and start. Allow the browser permission. The WebSocket handshake sends the in-memory access token and consent flag; without consent the server closes with `CONSENT_REQUIRED`.
3. Audio is downsampled to 16 kHz mono PCM in 2-second windows; video sends JPEG frames at a low rate. Results are provisional running scores with explicit "provisional" labels and are not stored.
4. Stop closes the connection cleanly. Live capture requires a real microphone/camera; it could not be exercised in the headless preview browser during development, so test it in a normal browser on your machine.

## 7. Other pages

- **Dashboard**: recent jobs with status, classification and links, plus model status. There is no separate history page.
- **Model performance**: a tab inside **Settings**. It shows status, thresholds, calibration, local metrics, upstream AASIST results, limitations, unavailable datasets and the separation policy.
- **Settings**: profile, password change (revokes sessions), delete media, recent audit activity, the model performance tab; for admins: the audit chain check.
- **Users & audit**: ADMIN only. Lists accounts, changes roles, deactivates accounts, deletes an account (the role must change first), revokes sessions and verifies the audit chain.

There is no evidence page. Evidence images, such as spectrograms, face crops and timelines, are shown inside the audio and video result panels, and stored media opens through short-lived signed links.
- Deleting media removes the stored file, database record and evidence directory as designed. Retention cleanup can also be run manually: `.venv/bin/python scripts/cleanup_expired.py`.

## 8. Docker profile (not started in development)

If you have Docker on your machine:

```bash
scripts/generate_dev_certs.sh
# create .env with SECRET_KEY and POSTGRES_PASSWORD (see README)
docker compose config
docker compose up --build -d
docker compose ps
docker compose logs api --tail 50
```

Then open `https://localhost`. Run a fixture analysis to confirm that the Celery worker processes the job and that media persists in the `private_storage` volume. The compose file was validated with `docker compose config` but not started in the development sandbox because Docker was unavailable there.

## Backup and restore (production)

- Database: `docker compose exec postgres pg_dump -U app deepfake > backup.sql` (use the configured user/database names).
- Private storage: back up the `private_storage` Docker volume together with the database so media records and files stay consistent.
- Secrets and `certs/server.key` must be backed up separately and never committed.
