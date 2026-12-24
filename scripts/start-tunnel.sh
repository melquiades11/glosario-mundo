#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -f .env ]; then
  echo "Falta el archivo .env (copia .env.example y agrega CLOUDFLARED_TUNNEL_TOKEN)." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

if [ -z "${CLOUDFLARED_TUNNEL_TOKEN:-}" ]; then
  echo "Falta CLOUDFLARED_TUNNEL_TOKEN en .env." >&2
  exit 1
fi

CF_BIN="${CLOUDFLARED_BIN:-$HOME/.local/bin/cloudflared}"
if ! command -v "$CF_BIN" >/dev/null 2>&1; then
  CF_BIN="cloudflared"
fi

echo "Conectando túnel Cloudflare -> ${PUBLIC_URL:-glosario-mundo.nativodigital-oi.com}..."
exec "$CF_BIN" tunnel --no-autoupdate run --token "$CLOUDFLARED_TUNNEL_TOKEN"
