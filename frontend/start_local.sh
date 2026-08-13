#!/usr/bin/env bash
set -euo pipefail
FRONTEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONDA_DIR="$FRONTEND_DIR/conda"
[[ -x "$CONDA_DIR/bin/node" ]] || { echo "Run $FRONTEND_DIR/setup_local.sh first." >&2; exit 1; }
[[ -d "$FRONTEND_DIR/node_modules" ]] || { echo "Run $FRONTEND_DIR/setup_local.sh first." >&2; exit 1; }
cd "$FRONTEND_DIR"
PATH="$CONDA_DIR/bin:$PATH" exec npm run dev
