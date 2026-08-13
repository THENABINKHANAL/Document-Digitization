#!/usr/bin/env bash
set -euo pipefail
FRONTEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$FRONTEND_DIR/.." && pwd)"
CONDA_DIR="$FRONTEND_DIR/conda"
CONDA_STATE_DIR="$FRONTEND_DIR/.conda"
BACKEND_CONDA="$PROJECT_DIR/backend/conda/bin/conda"
mkdir -p "$CONDA_STATE_DIR"
if [[ ! -x "$BACKEND_CONDA" ]]; then
  "$PROJECT_DIR/backend/setup_local.sh"
fi
CONDA_PKGS_DIRS="$CONDA_STATE_DIR/pkgs" "$BACKEND_CONDA" env update \
  --prefix "$CONDA_DIR" --file "$FRONTEND_DIR/environment.yml" --prune
[[ -f "$FRONTEND_DIR/.env.local" ]] || cp "$FRONTEND_DIR/.env.example" "$FRONTEND_DIR/.env.local"
cd "$FRONTEND_DIR"
PATH="$CONDA_DIR/bin:$PATH" npm ci
PATH="$CONDA_DIR/bin:$PATH" npm run build
echo "Frontend is ready. Start it with: $FRONTEND_DIR/start_local.sh"
