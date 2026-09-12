#!/usr/bin/env bash
# Start the Docket web UI on Linux/macOS as a single process at
# http://127.0.0.1:8000 -- FastAPI serving the built React client.
#
#   ./run_ui.sh            # build the client if needed, then serve
#   ./run_ui.sh --rebuild  # force a client rebuild first
#
# Assumes `python -m venv .venv && pip install -e ".[ui]"` has been done and
# Node >= 20 is available (nvm is sourced below if present). The API works
# without GROQ_API_KEY -- live mode is simply reported as unavailable.
set -euo pipefail
cd "$(dirname "$0")"

# shellcheck disable=SC1091
[ -s "$HOME/.nvm/nvm.sh" ] && . "$HOME/.nvm/nvm.sh" && nvm use 20 >/dev/null 2>&1 || true

if ! node -e 'process.exit(parseInt(process.versions.node) >= 20 ? 0 : 1)' 2>/dev/null; then
  echo "error: Node >= 20 required (Tailwind v4 native binary); found $(node --version 2>/dev/null || echo none)." >&2
  echo "       Install with: nvm install 20" >&2
  exit 1
fi

[ -x .venv/bin/uvicorn ] || { echo "error: .venv missing the ui extra; run: .venv/bin/pip install -e '.[ui]'" >&2; exit 1; }

if [ "${1:-}" = "--rebuild" ] || [ ! -f ui/web/dist/index.html ]; then
  ( cd ui/web && [ -d node_modules ] || npm install --no-audit --no-fund; npm run build )
fi

# --workers 1 is mandatory: the approval interrupt() must resume against the
# same in-memory checkpointer that created it (see ui/README.md).
exec .venv/bin/uvicorn ui.api.app:app --port 8000 --workers 1
