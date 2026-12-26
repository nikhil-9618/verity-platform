# Production authentication audit

Date: 2026-12-22
Scope: authentication, authorization, email delivery, database persistence, admin management.

This report is step 1 of the work. Code changes start after this report.

> **History note (read first).** This report describes the state of the app before
> email login was removed. Email login, email registration, email verification on
> registration, and forgot/reset password no longer exist. Sign-in now uses a
> 4-character secret code and its password. See `docs/AUTH_DEPLOYMENT.md` for the
> current routes and behaviour. The findings below stay as a record of that audit.

## 1. Existing implementation

| Area | What exists now |
| --- | --- |
| Passwords | Argon2id (`argon2-cffi`, time 3, memory 64 MiB, parallelism 4). Strength check: 12+ chars, upper, lower, digit. Rehash on login when parameters change. |
| Access tokens | JWT HS256, 15 minutes, claims `sub`, `role`, `tv` (token version), `jti`. Held in frontend memory only. |
| Refresh tokens | JWT, 7 days, `jti` stored in `refresh_tokens`, rotated on every refresh. Reuse of a rotated token revokes all user sessions and writes an audit event. |
| Cookies | `refresh_token`: HttpOnly, SameSite=strict, Path=/api/v1/auth, `Secure` from `COOKIE_SECURE`. Bearer header is also accepted. |
| RBAC | `roles` table with ADMIN, ANALYST, VIEWER. `get_current_user` re-checks role and token version against the database. `require_admin` on `/admin/*`. |
| Registration | Creates an ANALYST account and an authenticated session immediately. No ownership proof of the email address. Duplicate email returns 409. |
| Login | 401 for bad credentials, 403 for disabled account, audit rows for success and failure. Rate limited (20/min/IP by default). |
| Logout | Revokes the refresh token and clears the cookie. |
| Password change | Requires the current password, revokes all refresh tokens, increments `token_version`. |
| Database | SQLAlchemy 2.0 models. SQLite by default, PostgreSQL supported (`psycopg`). Alembic with two revisions. `AUTO_CREATE_TABLES` switch. |
| Admin API | List users, change role (revokes sessions), read audit log, verify hash chain. |
| Admin UI | `SettingsPage` shows an Administration section for ADMIN only: user role table and chain verification. |
| Communication verification | `VerificationSession` with challenge code, salt and hash columns. The challenge code is also stored in plain text and returned by `GET /verification/{id}`. Manual copy-and-deliver only. |
| Audit | Append-only table guarded by ORM events and PostgreSQL triggers. SHA-256 hash chain, advisory lock on PostgreSQL. |
| Email | None. No SMTP client, no provider SDK, no templates, no delivery records. |
| Bootstrap admin | `bootstrap_admin()` reads `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD`, creates the account once, never overwrites. No audit row, no verified-email flag, no warning when unset. |
| Tests | `tests/api/test_security_api.py` (auth, RBAC, media isolation, CORS), `test_verification_api.py`, `test_media_delivery.py`, `test_realtime_ws.py`, unit tests for audit chain and rules. |

## 2. Missing functionality

1. Email ownership proof. Registration creates a usable session for any address.
2. Email verification tokens (creation, expiry, single use, resend, rate limit).
3. Password recovery: no endpoint, no page, no link on the login page.
4. Transactional email provider and templates. No delivery log, no retry, no failure state.
5. Communication challenge delivery by email. Only manual delivery exists.
6. Verified-email status on the user model and in admin/UI views.
7. Admin user management: search, filter, verification status, deactivate, revoke sessions, audit filters.
8. Bootstrap audit event and safe warning when no admin is configured.
9. Production PostgreSQL on the live deployment. Live API has no `DATABASE_URL`, so it uses SQLite on ephemeral disk.
10. Tests for verification, reset, provider failure, bootstrap and delivery.

## 3. Security weaknesses found

1. **Challenge code stored and returned in plain text.** `verification_sessions.challenge_code` holds the expected value. `session_detail` returns it on every read, so the operator can confirm a challenge that was never delivered to the recipient. This defeats the purpose of the check.
2. **No email ownership.** Any address can be registered, including addresses owned by other people.
3. **Unverified users get full access** to analysis and communication features.
4. **No account recovery.** Users with a lost password are locked out permanently.
5. **Live deployment is not persistent.** SQLite files live on the instance disk. Accounts and audit rows were lost twice after restarts.
6. **No first ADMIN on the live service.** The bootstrap variables are unset and no audit is written when bootstrap runs.
7. **Admin cannot deactivate an account or revoke one user's sessions** without changing the role.
8. **Password reset would need session revocation.** `token_version` exists and supports it, but no reset path uses it.
9. **Bootstrap password could be reset** if a future change rewrote existing users. Current code returns early, so the behaviour is correct but untested.
10. **`email_verified` is not part of the token.** Verification must be checked in the database on every request, not from the frontend or the token.

Not a weakness, but important: ADMIN users can read all audit events and user records, and cannot read other users' media. Media access stays owner-scoped through signed links. This is preserved.

## 4. Files that must change

Backend, create:
- `backend/app/services/email/__init__.py`, `base.py`, `resend.py`, `development.py`, `templates.py`, `service.py`
- `backend/app/services/account_tokens.py` (verification and reset tokens)
- `backend/app/services/email_delivery.py` (delivery records, retry)
- `backend/app/schemas/account.py`
- `backend/alembic/versions/0003_account_security.py`
- `tests/api/test_auth_email.py`, `tests/api/test_admin_bootstrap.py`, `tests/unit/test_email_service.py`

Backend, modify:
- `backend/app/core/config.py`: email settings, verification switch, reset TTL, PostgreSQL pool settings.
- `backend/app/models/entities.py`: `User.email_verified`, `User.email_verified_at`, `OneTimeToken`, `EmailDelivery`, challenge delivery columns.
- `backend/app/api/routes/auth.py`: register, verify, resend, forgot, reset, login gate, `email_verified` in the user payload.
- `backend/app/api/deps.py`: block unverified accounts.
- `backend/app/api/routes/admin.py`: search, filters, active switch, revoke sessions, richer audit.
- `backend/app/api/routes/verification.py`: challenge delivery route.
- `backend/app/services/verification_service.py`: hash-only challenge, delivery fields, manual vs email.
- `backend/app/database/init_db.py`: bootstrap audit event, verified flag, safe warnings.
- `backend/app/database/session.py`: pool sizing, connect timeout, health check.
- `backend/app/main.py`: optional migrations on start, startup diagnostics.
- `.env.example`, `README.md`, `docs/SECURITY.md`

Frontend, create:
- `frontend/src/pages/VerifyEmailPage.tsx`
- `frontend/src/pages/ForgotPasswordPage.tsx`
- `frontend/src/pages/ResetPasswordPage.tsx`
- `frontend/src/pages/AdminPage.tsx`

Frontend, modify:
- `frontend/src/App.tsx`, `components/Layout.tsx`, `pages/LoginPage.tsx`, `pages/SettingsPage.tsx`, `context/AuthContext.tsx`, `services/api.ts`, `types/index.ts`, `features/communication/VerificationWorkspace.tsx`

## 5. Database migration risks

1. New non-null `users.email_verified` needs a server default so existing rows migrate. Decision: accounts that existed before this release are marked verified by the migration, because they already had access. New registrations start unverified, and the bootstrap admin is created verified.
2. `verification_sessions.challenge_code` stays for compatibility but new code stops writing a plain-text code. Existing pending sessions have a plain-text code; the migration clears those values and expires those sessions with an audit-safe note. This is the safe option because the values were exposed by the old API.
3. PostgreSQL triggers from revision 0002 must not block updates to `users` or `verification_sessions`. They only guard `audit_logs`.
4. Alembic must run before the API starts. `AUTO_CREATE_TABLES` stays for local tests; production uses `alembic upgrade head`.
5. On PostgreSQL the audit chain takes an advisory transaction lock. New audit actions change nothing about the hash algorithm, so the chain stays valid.
6. Adding indexes is safe; adding a unique index on `one_time_tokens.token_hash` can fail only if duplicate hashes exist, which is impossible with 256-bit random tokens.

## 6. Deployment changes required

1. Create a PostgreSQL instance and set `DATABASE_URL` (`postgresql+psycopg://...`) on the Render API service.
2. Run `alembic upgrade head` as a release step, or set `RUN_MIGRATIONS_ON_START=true` for the first deploy.
3. Set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` once, then remove the password variable.
4. Set `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM` (verified domain), `FRONTEND_BASE_URL`.
5. Set `ENVIRONMENT=production`, a strong `SECRET_KEY`, `COOKIE_SECURE=true`, `COOKIE_SAMESITE=none` when the frontend and API are on different sites, and the real `CORS_ORIGINS`.
6. Keep media on persistent storage. Media stays out of PostgreSQL.
7. Do not commit secrets. `.env` stays ignored.

## 7. Blockers to report before risky work

- No Resend API key and no verified sending domain in this environment. Real email delivery cannot be proven here until the key and domain are set.
- No PostgreSQL server is reachable from this workspace. The PostgreSQL code path and migration can be tested only against a local PostgreSQL if one is available, or after the user creates the database.
- The prompt forbids pushing to the remote repository without explicit permission, so live deployment cannot be verified in this run unless the user authorises a push.
