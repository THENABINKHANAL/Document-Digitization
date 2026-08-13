#!/usr/bin/env bash
set -euo pipefail
BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONDA_DIR="$BACKEND_DIR/conda"
DATABASE_DIR="$BACKEND_DIR/database"
MONGOD="$DATABASE_DIR/bin/mongod"
[[ -x "$CONDA_DIR/bin/python" ]] || { echo "Run $BACKEND_DIR/setup_local.sh first." >&2; exit 1; }
mkdir -p "$DATABASE_DIR/data" "$DATABASE_DIR/log" "$DATABASE_DIR/run"
if [[ -x "$MONGOD" ]]; then
  if ! "$MONGOD" --dbpath "$DATABASE_DIR/data" --logpath "$DATABASE_DIR/log/mongod.log" --pidfilepath "$DATABASE_DIR/run/mongod.pid" --bind_ip 127.0.0.1 --port 27017 --fork; then
    [[ -f "$DATABASE_DIR/run/mongod.pid" ]] && kill -0 "$(<"$DATABASE_DIR/run/mongod.pid")" 2>/dev/null || { echo "MongoDB failed; see database/log/mongod.log" >&2; exit 1; }
  fi
else
  echo "MongoDB binary missing at $MONGOD" >&2; exit 1
fi
cd "$BACKEND_DIR"
set -a
[[ -f .env ]] && source .env
set +a
exec "$CONDA_DIR/bin/python" manage.py runserver "${DJANGO_BIND_ADDRESS:-127.0.0.1:8000}"
