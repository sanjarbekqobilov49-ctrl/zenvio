#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:-zenvio-release.zip}"

cd "$ROOT"

# Release arxiviga faqat source va kerakli deploy fayllari kirsin.
# Maxfiy .env, virtual muhit, git tarixi, lokal DB va generatsiya qilingan
# static/media fayllar hech qachon release tarkibiga kiritilmaydi.
zip -r "$OUT" . \
  -x ".env" \
  -x ".env/*" \
  -x ".git/*" \
  -x "venv/*" \
  -x ".venv/*" \
  -x "*/venv/*" \
  -x "*/.venv/*" \
  -x "*.sqlite3" \
  -x "staticfiles/*" \
  -x "media/*" \
  -x "__pycache__/*" \
  -x "*/__pycache__/*" \
  -x "*.pyc" \
  -x ".pytest_cache/*" \
  -x ".coverage" \
  -x "*.zip"

echo "Created $OUT"
