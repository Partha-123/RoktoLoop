#!/usr/bin/env bash
# Deploy the COMMITTED code only. Uploading the working folder would also upload
# untracked files (.env, logs/, databases), so it is never done.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"; out="$(mktemp -d)"; trap 'rm -rf "$out"' EXIT
git -C "$root" archive HEAD | tar -x -C "$out"
if find "$out" \( -name '.env' -o -name '*.db*' -o -name '*.log' -o -path '*/logs/*' \) ! -path '*/simulation/*' | grep -q .; then
  echo "Refusing to deploy: private files are committed." >&2; exit 1
fi
mkdir "$out/.vercel"; cp "$root/.vercel/project.json" "$out/.vercel/"
cd "$out" && npx --yes vercel@68.0.0 deploy --prod --yes "$@"
