# Production authentication, email and persistence

This document covers the changes made after the audit in `docs/PRODUCTION_AUTH_AUDIT.md`.
It separates what is implemented, tested locally, deployed and verified live.

## Status summary

| Item | Status |
| --- | --- |
| Audit report | Done (`docs/PRODUCTION_AUTH_AUDIT.md`) |
| Email login, email registration, forgot and reset password | **Removed.** Sign-in uses a 4-character secret code and its password |
| Email verification on registration | **Removed** with the email login routes |
| Email provider abstraction with Resend adapter | Kept, used only for challenge delivery. Implemented, tested locally with stubbed HTTP |
| Real email delivery to real inboxes | **Not verified** (no Resend key or verified domain in this environment) |
| Challenge delivery by email | Implemented, tested locally, UI checked locally |
| Challenge stored as hash only | Implemented, tested locally |
| Bootstrap ADMIN hardening | Implemented, tested locally |
| Admin user management and audit filters | Implemented, tested locally, browser-verified locally |
| PostgreSQL support and migration | Implemented and migration tested on SQLite. **Not tested against a live PostgreSQL server** |
| Render deployment | **Not deployed** (the task brief forbids pushing without permission) |
| Live site verification | **Not done** (no deploy) |

## 1. Architecture changes

- **Single-use account tokens.** `one_time_tokens` stores only a keyed SHA-256 hash
  (`HMAC(SECRET_KEY, token)`), a purpose (`EMAIL_VERIFICATION` or `PASSWORD_RESET`),
  an expiry and a used timestamp. Issuing a token invalidates earlier unused tokens
  for the same purpose.
- **Email service behind a provider interface.** `backend/app/services/mailer/`
  has a provider protocol, a Resend adapter (HTTP, timeout, bounded retry with
  backoff), a development adapter that never claims delivery, and a disabled adapter.
  Every attempt writes an `email_deliveries` row with a masked recipient, provider,
  status, error code and attempt count. No tokens, links or bodies are stored.
- **Database-level verification gate.** `users.email_verified` is checked in
  `get_current_user` on every request and at login and refresh. The frontend and
  the JWT are never trusted for this.
- **Challenge hashing.** `verification_sessions` now stores the challenge as
  `challenge_salt` + `challenge_hash` (salted PBKDF2). The plain-text column is
  never written again. Manual delivery returns the code once at creation; email
  delivery never returns it. `GET /verification/{id}` never returns it.
- **PostgreSQL.** `DATABASE_URL` selects the database. PostgreSQL uses a bounded
  pool, `pool_pre_ping`, connect timeout and `application_name`. The health
  endpoint reports database state and dialect.
- **Bootstrap.admin** creates one ADMIN once, marked verified, writes an audit
  event, and never overwrites a password or promotes an existing account.

## 2. Files created

Backend:
- `backend/app/services/mailer/__init__.py`
- `backend/app/services/mailer/base.py`
- `backend/app/services/mailer/templates.py`
- `backend/app/services/mailer/providers.py`
- `backend/app/services/mailer/service.py`
- `backend/app/services/account_tokens.py`
- `backend/app/schemas/account.py`
- `backend/alembic/versions/0003_account_security.py`

Frontend:
- `frontend/src/pages/AdminPage.tsx`

Tests:
- `tests/api/test_bootstrap_and_challenge.py`
- `tests/unit/test_email_service.py`

Deleted later, when email login was removed: `frontend/src/pages/AccountPages.tsx` (verify, pending, forgot, reset) and `tests/api/test_auth_email.py`.

## 3. Files modified

Backend: `core/config.py`, `core/security.py`, `models/entities.py`,
`database/session.py`, `database/init_db.py`, `api/deps.py`,
`api/routes/auth.py`, `api/routes/admin.py`, `api/routes/verification.py`,
`services/verification_service.py`, `main.py`, `.env.example`, `docker-compose.yml`.

Frontend: `services/api.ts` (types only), `context/AuthContext.tsx`,
`pages/LoginPage.tsx`, `pages/SettingsPage.tsx`, `components/Layout.tsx`,
`App.tsx`, `types/index.ts`, `features/communication/VerificationWorkspace.tsx`,
`context/AuthContext.test.tsx`.

Tests: `tests/conftest.py`, `tests/api/test_security_api.py`.

## 4. Database schema changes (revision `0003_account_security`)

- `users.email_verified BOOLEAN NOT NULL DEFAULT false`
- `users.email_verified_at TIMESTAMPTZ NULL`
- New table `one_time_tokens` (user, purpose, token_hash unique, expires_at, used_at, request_ip) with indexes.
- New table `email_deliveries` (user, purpose, recipient_masked, provider, status, provider_message_id, error_code, attempts).
- `verification_sessions`: `challenge_delivery`, `challenge_delivery_status`,
  `challenge_delivered_at`, `challenge_recipient_masked`.
- Data steps: accounts that existed before this release are marked verified
  (they already had access); pending sessions with a plain-text challenge are
  expired and their values removed; all remaining `challenge_code` values are cleared.

## 5. Migration instructions

Local:
```bash
PYTHONPATH=backend .venv/bin/alembic -c backend/alembic.ini upgrade head
```

Render release step (one of these):
- Set the API service start command to
  `alembic -c backend/alembic.ini upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`,
  or
- Set `RUN_MIGRATIONS_ON_START=true` for the first deploy, then turn it off.

Back up the database before the first production migration. The migration does
not drop tables and does not touch media files.

## 6. New and changed API endpoints

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/v1/auth/code-register` | Creates an account from a 4-character secret code and a password. No email is used. |
| POST | `/api/v1/auth/code-check` | Resolves a secret code to its name before the password step. |
| POST | `/api/v1/auth/code-login` | Signs in with a secret code and its password. |
| POST | `/api/v1/verification/{id}/deliver-challenge` | Sends the challenge to the trusted contact email. |
| GET | `/api/v1/admin/users` | Adds `q`, `role`, `is_active`, `email_verified`, paging, counts. |
| PATCH | `/api/v1/admin/users/{id}/active` | Deactivate/reactivate. Deactivation revokes sessions. |
| POST | `/api/v1/admin/users/{id}/revoke-sessions` | Revoke one user's sessions. |
| GET | `/api/v1/admin/audit` | Adds actor, action, prefix, resource and date filters. |
| DELETE | `/api/v1/admin/users/{id}` | Erases a non-admin user's media, jobs, reports and verification data. The account row is anonymized and hidden so the audit chain stays valid. |
| GET | `/api/v1/admin/status` | Safe deployment diagnostics, no secrets. Includes durable storage usage: backend, used bytes, limit, percent and stored object count. |

`/api/v1/health` now reports database state, dialect, email provider and whether
real delivery is configured.

## 7. Frontend routes and components

Email login, email registration and email password reset were removed. The
routes are now:

- `/login` secret code, then password for that code.
- `/register` full name, secret code and password.
- `/`, `/audio`, `/video`, `/reports`, `/settings`, `/admin` inside the app.
- `/realtime` live audio and video capture.
- `/verification` communication and trusted-contact check.
- The history and evidence pages were deleted. `/models` redirects to the
  model tab in settings.

## 8. Email provider configuration

1. Create a Resend account and add a sending domain.
2. Add the DNS records Resend shows (SPF, DKIM). Wait for "Verified".
3. Create an API key with sending permission.
4. Set `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM` (for example
   `no-reply@yourdomain.example`), `EMAIL_FROM_NAME`, `FRONTEND_BASE_URL`.
5. Keep all values in the Render environment, never in Git.

Resend requires a verified domain. To test without a domain, Resend can send from
`onboarding@resend.dev` only to the account owner's own address.

## 9. Render environment variables

Set these on the API service (`verity-platform-api`):

```
ENVIRONMENT=production
SECRET_KEY=<at least 32 random bytes>
DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<database>
BOOTSTRAP_ADMIN_EMAIL=<first admin email>
BOOTSTRAP_ADMIN_PASSWORD=<strong password, then delete this variable>
EMAIL_PROVIDER=resend
RESEND_API_KEY=<key>
EMAIL_FROM=<verified sender>
EMAIL_FROM_NAME=Deepfake Verification Platform
FRONTEND_BASE_URL=https://varity-deepfake.onrender.com
REQUIRE_EMAIL_VERIFICATION=false
COOKIE_SECURE=true
COOKIE_SAMESITE=none
CORS_ORIGINS=https://varity-deepfake.onrender.com
RUN_MIGRATIONS_ON_START=false
TASK_BACKEND=local
INFERENCE_RUNTIME=onnx
STORAGE_BACKEND=postgres
STORAGE_MAX_BYTES=536870912
# Keep no media: the upload and its evidence images go when the result is saved.
DELETE_FILES_AFTER_ANALYSIS=true
RUN_RETENTION_ON_START=true
```

`STORAGE_MAX_BYTES` caps the durable copy (512 MiB by default). An upload above it
returns 507 with a clear message. `RUN_RETENTION_ON_START` runs the retention
cleanup at startup; it removes expired media, their evidence files, and stored
objects that no media record or job refers to anymore.

The API service has no persistent disk, so a durable copy is required in
production. `STORAGE_BACKEND=postgres` keeps media and evidence in the
`storage_objects` table of the existing database: free, no extra account, no
card. A file that is missing after a deploy is restored when someone opens its
link. The trade-off is database size, so it fits small files and demos.

For bigger files, use object storage instead and remove the `postgres` line:

```
STORAGE_BACKEND=s3
S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
S3_BUCKET=<bucket name>
S3_REGION=auto
S3_ACCESS_KEY_ID=<access key id>
S3_SECRET_ACCESS_KEY=<secret access key>
```

Keep the keys only in the Render environment. Filebase and Cloudflare R2 both
speak the S3 protocol; Filebase's free tier needs no card.

The live site currently runs with `EMAIL_PROVIDER` unset (delivery disabled) and
`REQUIRE_EMAIL_VERIFICATION=false`. Set the Resend values only when challenge
codes must reach a real inbox.

`COOKIE_SAMESITE=none` is needed because the frontend and API are different
sites on `onrender.com`. `none` requires `Secure`, which production provides.

On the frontend service keep `VITE_API_BASE=https://verity-platform-api.onrender.com/api/v1`
and redeploy after any variable change.

### Static site direct links (SPA rewrite)

The frontend is a single-page app. Render must serve `index.html` for every route,
or a direct link such as `/login` or `/admin` returns 404. Add this rule to the
static site:

| Source | Destination | Action |
| --- | --- | --- |
| `/*` | `/index.html` | Rewrite |

`render.yaml` in the repository root holds this rule (`routes` on the static
site), so a site created from the Blueprint keeps direct links working. If you
recreate the site in the dashboard instead, add the same rule under
**Settings > Redirects/Rewrites**.

## 10. Bootstrap admin procedure

1. Set `BOOTSTRAP_ADMIN_EMAIL` and a strong `BOOTSTRAP_ADMIN_PASSWORD` in Render.
2. Deploy or restart the API once. The startup log says the account was created.
3. Sign in with the secret code `ADMN` and that password. The bootstrap admin gets `ADMN` when that code is free; the startup log shows the code.
4. Delete `BOOTSTRAP_ADMIN_PASSWORD` from Render and restart. The account stays.
5. Later restarts never change the password or role. If the email already belongs
   to a non-admin account, the code does **not** promote it; it logs a warning.

## 11. Audit events added

`auth.registered`, `auth.login`, `auth.login_failed`, `auth.logout`,
`auth.refreshed`, `auth.refresh_reuse_detected`, `auth.email_verification_failed`,
`admin.bootstrap_created`, `admin.account_activated`, `admin.account_deactivated`,
`admin.role_changed`, `admin.account_deleted`, `security.session_revoked`,
`communication.challenge_delivered`, `communication.challenge_delivery_failed`.

Email verification and password reset events are no longer written, because those
routes were removed with email login.

Existing chain verification remains valid because the hash algorithm did not change.

## 12. Test results (local)

- Backend: `tests/api` 31 passed, 3 failed. The 3 failures are
  `tests/api/test_analysis_api.py` and come from this workspace, not this change:
  PyTorch is not installed, `scipy` is missing, and the local ONNX fallback serves
  `cnn_logmel` where the test expects the `aasist` graph.
- `tests/unit` new email tests: passed. `test_benchmark_evaluation.py` and
  `test_calibration_and_metrics.py` need `scipy`, which is not installed here.
- Frontend: `npx tsc --noEmit` passed. `npx vitest run` 42/42 passed.
- Alembic `0003` applied to a fresh SQLite database: 17 tables, new columns present,
  revision recorded.
- Browser (local dev server with a local API): registration with a secret code and
  password creates a session; sign-in uses the code, then the password; reload
  restores the session; ANALYST sees the admin page denied; ADMIN sees users, status
  and audit, and the chain verifies; an email-mode challenge shows "email delivery /
  not delivered" with no code on screen.
- Live site: checked after each deploy. The code check, two-step sign-in, admin user
  list, role change, deactivate, delete and the audit log all work. The live site runs
  PostgreSQL, `INFERENCE_RUNTIME=onnx` with the `cnn_logmel` audio model, email
  delivery disabled and email verification not required.

## 13. Remaining limitations

- No real Resend delivery tested: no key or verified domain was available. Email delivery is disabled on the live site.
- PostgreSQL was not tested against a server. Only SQLite migrations were run here.
- Media files are not stored in PostgreSQL. Keep object storage or a persistent disk.
- Delivery is recorded, but webhook-based bounce and complaint tracking is not implemented.
- SMTP is reserved as a provider name but has no working adapter yet.
- The rate limiter falls back to per-process memory when Redis is absent.
  Set `REDIS_URL` for shared limits across workers.
