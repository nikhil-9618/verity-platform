#!/usr/bin/env bash
# Generate a self-signed TLS certificate for local Docker Compose testing.
# Usage: scripts/generate_dev_certs.sh [--force]
# Files are written to ./certs (gitignored). Do not use self-signed certs in production.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CERT_DIR="${CERT_DIR:-$ROOT/certs}"
FORCE=0
if [[ "${1:-}" == "--force" ]]; then
  FORCE=1
fi

mkdir -p "$CERT_DIR"
if [[ -f "$CERT_DIR/server.crt" && -f "$CERT_DIR/server.key" && "$FORCE" -eq 0 ]]; then
  echo "certificates already exist in $CERT_DIR (use --force to regenerate)"
  exit 0
fi

openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
  -keyout "$CERT_DIR/server.key" \
  -out "$CERT_DIR/server.crt" \
  -subj "/CN=localhost/O=Deepfake Verification Platform (development)" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

chmod 600 "$CERT_DIR/server.key"
chmod 644 "$CERT_DIR/server.crt"
echo "generated development certificate in $CERT_DIR"
