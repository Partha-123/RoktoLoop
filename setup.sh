#!/usr/bin/env bash
# RoktoLoop — one-command local setup + full test run (macOS / Linux).
#   bash setup.sh                      install, test, build, import hospitals, seed demo data
#   bash setup.sh --skip-seed          same without OSM import / demo data
# Everything is free. Nothing is deployed. Logs go to ./logs/ (Claude reads them).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
mkdir -p logs
LOG="$ROOT/logs/setup.log"
: > "$LOG"
say() { echo "▶ $*" | tee -a "$LOG"; }
SKIP_SEED=0; [[ "${1:-}" == "--skip-seed" ]] && SKIP_SEED=1

# ------------------------------------------------------------------ python (need 3.10+)
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
cd "$ROOT/backend"
if [[ -z "$PY" ]]; then
  say "Python 3.10+ not found — installing 'uv' (free) to get Python 3.12 for this project only"
  command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | sh >>"$LOG" 2>&1
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  uv venv --python 3.12 .venv >>"$LOG" 2>&1 || { say "FAILED to create Python env (see logs/setup.log)"; exit 1; }
else
  say "Using $($PY --version)"
  [[ -d .venv ]] || "$PY" -m venv .venv >>"$LOG" 2>&1
fi
# shellcheck disable=SC1091
source .venv/bin/activate
say "Installing backend packages…"
python -m pip install -q --upgrade pip >>"$LOG" 2>&1
python -m pip install -q -r requirements-dev.txt >>"$LOG" 2>&1 || { say "FAILED pip install (see logs/setup.log)"; exit 1; }
[[ -f .env ]] || { cp .env.example .env; python - <<'EOF'
import re, secrets, pathlib
p = pathlib.Path(".env"); s = p.read_text()
s = s.replace("SECRET_KEY=change-me-to-a-long-random-string", "SECRET_KEY=" + secrets.token_urlsafe(48))
s = s.replace("PHONE_HASH_SALT=change-me-too", "PHONE_HASH_SALT=" + secrets.token_urlsafe(24))
p.write_text(s)
EOF
say "Created backend/.env with random local secrets (never commit it)"; }

say "Running backend tests…"
python -m pytest -q -p no:cacheprovider > "$ROOT/logs/backend-tests.log" 2>&1
BT=$?; tail -3 "$ROOT/logs/backend-tests.log" | tee -a "$LOG"

# ------------------------------------------------------------------ node (need 18+)
cd "$ROOT/frontend"
if ! command -v node >/dev/null 2>&1 || ! node -e 'process.exit(+process.versions.node.split(".")[0] >= 18 ? 0 : 1)'; then
  say "Node.js 18+ is required. Install the LTS from https://nodejs.org (free), then run: bash setup.sh"
  echo "NODE_MISSING" > "$ROOT/logs/frontend.log"; exit 1
fi
say "Using node $(node -v)"
say "Installing frontend packages…"
npm install --no-audit --no-fund > "$ROOT/logs/npm-install.log" 2>&1 || { say "FAILED npm install (see logs/npm-install.log)"; exit 1; }
say "Type-checking frontend…"
npx tsc -b > "$ROOT/logs/frontend-typecheck.log" 2>&1; TC=$?
say "Running frontend tests…"
npx vitest run > "$ROOT/logs/frontend-tests.log" 2>&1; FT=$?
say "Building frontend…"
npx vite build > "$ROOT/logs/frontend-build.log" 2>&1; FB=$?

# ------------------------------------------------------------------ data
cd "$ROOT/backend"
if [[ $SKIP_SEED -eq 0 ]]; then
  say "Importing hospitals from OpenStreetMap (Dhaka + Savar)…"
  python scripts/import_hospitals_osm.py >> "$LOG" 2>&1 || say "Hospital import failed (network?) — see logs/setup.log"
  ADMIN_EMAIL="${ADMIN_EMAIL:-admin@roktoloop.local}"
  ADMIN_PASSWORD="${ADMIN_PASSWORD:-$(python -c 'import secrets;print(secrets.token_urlsafe(12))')}"
  python scripts/seed_demo.py --admin-email "$ADMIN_EMAIL" --admin-password "$ADMIN_PASSWORD" >> "$LOG" 2>&1 \
    && { echo "Admin login: $ADMIN_EMAIL / $ADMIN_PASSWORD" > "$ROOT/logs/LOCAL-ADMIN-LOGIN.txt"; say "Demo data ready (admin login saved in logs/LOCAL-ADMIN-LOGIN.txt — local only)"; } \
    || say "Seeding failed — see logs/setup.log"
fi

# ------------------------------------------------------------------ summary
{
  echo "==== RoktoLoop setup summary ($(date)) ===="
  echo "backend tests : exit $BT  ($(tail -1 "$ROOT/logs/backend-tests.log"))"
  echo "typecheck     : exit $TC"
  echo "frontend tests: exit $FT  ($(grep -E 'Tests' "$ROOT/logs/frontend-tests.log" | tail -1))"
  echo "build         : exit $FB"
} | tee "$ROOT/logs/SUMMARY.txt" | tee -a "$LOG"
say "Done. Start the app with:  bash run.sh   then open http://localhost:5173"
