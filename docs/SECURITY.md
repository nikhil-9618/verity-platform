# Security

## Authentication and sessions

- Passwords are hashed with Argon2id (`time_cost=3`, `memory_cost=65536 KiB`, `parallelism=4`, 32-byte hash, 16-byte salt).
- Strong password rule: at least 12 characters with upper case, lower case and a digit (`validate_password_strength`). Registration, password change and the bootstrap admin all enforce it. A rejected password returns 422 with the unmet rules.
- Login returns a short-lived JWT access token (15 minutes by default). The browser keeps it in memory only.
- The refresh token is stored in an `HttpOnly`, `SameSite=Strict` cookie scoped to `/api/v1/auth` (and `Secure` in production). Refresh tokens are tracked in `refresh_tokens` by `jti`.
- Refresh rotates the token. Reusing an already rotated/revoked refresh token is rejected and all active refresh tokens for that user are revoked.
- Logout revokes the refresh token. Password changes and role changes increment `users.token_version`, so existing access and refresh tokens stop working.
- Sign-in uses a secret code, not an email address. A 4-character code (letters and digits) names the account, and the password of that code completes the sign-in. A code is unique and is stored upper case.
- Registration takes a full name, a new 4-character code and a password. A code that is already in use returns 409. The account gets an internal placeholder address (`<code>@code.local`), which is not used for login.
- The code check (`POST /api/v1/auth/code-check`) returns only the account name and role. It never reveals the password, and an unknown, deleted or disabled account returns the same 404.
- Failed login returns a generic 401. No password hashes or refresh token values are returned in API payloads.

## Authorization

- Roles: `ADMIN` (user management, audit verification), `ANALYST` (upload, analysis, verification workflows, realtime), `VIEWER` (read-only access to own records).
- Every media, job, evidence, report, identity and verification route checks ownership (`owner_id`) and returns 404 for records of other users.
- Role checks are enforced on the server from the current database role, not just from the token claim.
- Admin actions and role changes are audited.

## Upload and storage security

- Upload validation: declared media type (`AUDIO`/`VIDEO`), allowed extensions, magic byte checks, size limit (50 MB default), and real metadata decoding (soundfile/ffmpeg or OpenCV). Empty or undecodable files are rejected.
- Stored names are random UUIDs with validated extensions; original names are kept only as metadata.
- SHA-256 of every stored file is recorded.
- All paths are resolved under the private `STORAGE_ROOT`; any path that escapes it raises `StorageError`. Job references used in evidence paths are restricted to alphanumeric characters and hyphens.
- Files are private. The API serves media/images/evidence only through short-lived (300 s default) signed tokens bound to the resource type, resource ID and owner. Media routes also accept a Bearer access token; evidence artifacts require a signed link. Tampered or expired tokens return 401.
- Evidence artifacts are JPEG/PNG renderings (spectrograms, face crops, timelines), not executable content. Responses set `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`.
- Media and evidence can be deleted by the owner (`DELETE /api/v1/media/{id}`) or automatically after the retention period by the cleanup task (default 30 days, `MEDIA_RETENTION_DAYS`). Cleanup records `media.deleted_retention` audit entries and removes both media files and evidence directories.

## Realtime WebSocket security

- A connection starts unauthenticated and receives no inference until it sends a `start` message containing an access token, `consent: true` and the correct mode.
- Missing consent → close 4403 `CONSENT_REQUIRED`; bad/expired token → 4401; read-only role → 4403 `FORBIDDEN_ROLE`; wrong mode → 4400 `MODE_MISMATCH`; anything else before `start` → 4400 `BAD_HANDSHAKE`.
- Live audio chunks and video frames are processed in memory only. They are not written to disk or the database, and error messages never echo frame data.
- Queue length (`WS_MAX_QUEUE`), idle timeout, message count and message byte limits bound resource use. Oversized or invalid base64 payloads are rejected.
- Live results are labelled provisional; they never create stored reports.

## Audit log integrity

- Every security-relevant action appends an entry to `audit_logs` with `prev_hash`, SHA-256 `entry_hash` over canonical JSON details, actor, action, resource, IP and user agent. A global lock and a PostgreSQL advisory transaction lock serialize appends.
- Timestamps are canonicalized to UTC so hashing is stable across SQLite (naive) and PostgreSQL (aware timestamps).
- ORM `before_update` / `before_delete` listeners block mutation through SQLAlchemy.
- Alembic migration `0002_audit_immutability` adds database triggers:
  - PostgreSQL: a trigger rejects UPDATE/DELETE on `audit_logs`; another rejects TRUNCATE.
  - SQLite: triggers reject UPDATE and DELETE.
- `GET /api/v1/admin/audit/verify` recomputes the chain and reports the first invalid entry ID. The Settings page exposes this check for admins.
- Limitation: direct filesystem or superuser access to the database can drop triggers; the hash chain still makes silent edits detectable unless the whole chain is rewritten. External append-only storage is recommended for high-assurance deployments.

## Rate limits and headers

- Rate limiting uses Redis (`INCR` + expiry per window) when reachable and falls back to an in-memory limiter. Defaults: 240 API requests/min and 20 auth requests/min per client IP. Exceeding a limit returns 429 with `Retry-After`.
- Authenticated requests also have per-user limits on security-sensitive endpoints (`enforce_rate_limit` in routes).
- `client_ip` uses the socket peer address by default. When `TRUST_PROXY_HEADERS=true`, it trusts the valid `X-Real-IP` header set by the bundled nginx proxy. Compose enables this because the API is not published to the host; keep it `false` when the API is directly reachable.
- Responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cache-Control: no-store` on API responses and HSTS in production. Nginx adds TLS 1.2/1.3, HSTS and a restrictive Content-Security-Policy in front of the SPA and API.
- CORS origins are an explicit allowlist (`CORS_ORIGINS`); development defaults include local Vite/LAN origins.

## Production configuration checks

When `ENVIRONMENT=production`, startup refuses:
- a missing, short or placeholder `SECRET_KEY`,
- a SQLite `DATABASE_URL`.

Compose forces `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `TRUST_PROXY_HEADERS=true`, PostgreSQL, Redis, Celery and sets `AUTO_CREATE_TABLES=false` (migrations run via `alembic upgrade head`). `SECRET_KEY` and `POSTGRES_PASSWORD` are required Compose substitutions and must be set in `.env`.

## Known gaps and hardening recommendations

- Docker Compose was not started in the development environment (Docker unavailable). The compose file validates with `docker compose config`, but a full start on a Docker host is still required.
- TLS certificates in the demo are self-signed. Use a trusted certificate and keep `certs/server.key` secret.
- Redis has no password in the default Compose network. It is not published to the host, but add `requirepass`/ACL and TLS for multi-host deployments.
- The local filesystem is the working copy. `STORAGE_BACKEND` picks the durable copy:
  - `postgres` (default choice for the free live host): media and evidence are stored in the `storage_objects` table of the application database. No extra account and no card. It shares the database size limit, so it suits small files and demos.
  - `s3`: the same files are copied to S3-compatible storage (Cloudflare R2, Filebase or another provider).
  - `local`: disk only.
- In both mirror modes a file that is missing after a deploy is restored from the durable copy when someone opens its link, and deletes remove both copies.
- No stored files: `DELETE_FILES_AFTER_ANALYSIS` (default on) deletes the uploaded audio or video and its evidence images as soon as the result is saved. The scores, the findings and the report stay in the database. A link to a deleted file returns 410 with a clear message.
- Usage view: the Admin page shows durable storage used against `STORAGE_MAX_BYTES`, with a warning bar at 75% and 90%, so an admin can delete old media before uploads start to fail.
- Size guard: `STORAGE_MAX_BYTES` (default 512 MiB) caps the total durable copy. An upload above it is refused with HTTP 507 and a message that names the used size, the limit and `STORAGE_MAX_BYTES`; the file is removed from the local disk too.
- The retention job deletes expired media and its evidence, then removes any stored object that no media record or job refers to. It runs at startup (`RUN_RETENTION_ON_START`, default on) and through `scripts/cleanup_expired.py`, so the free database cannot fill up silently.
- If the remote upload fails, the upload request fails and the local copy is removed, so a file is never accepted without its durable copy. Evidence upload failures are logged; the result stays usable from the local disk.
- Local storage alone is a filesystem volume. Use `STORAGE_BACKEND=s3` for hosts with a temporary disk.
- Rate limit failures fall back to in-memory limiting per process. That is acceptable for local use; in multi-worker production, alert on Redis health.
- No MFA or SSO is implemented. Email delivery is optional and is used only to send a verification challenge code; the live site runs with it disabled.
- Trusted identity confirmation uses one-time codes and callback attestations entered by the operator; it proves control of the enrolled secret/channel only to the extent that the channel and operator are trustworthy.
- PDF reports contain snapshots and disclaimers; verify the generated PDF text against the on-screen report after any template change.
