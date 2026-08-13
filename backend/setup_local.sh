#!/usr/bin/env bash
set -euo pipefail
BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONDA_DIR="$BACKEND_DIR/conda"
DATABASE_DIR="$BACKEND_DIR/database"
CONDA_STATE_DIR="$BACKEND_DIR/.conda"
export CONDARC="$BACKEND_DIR/.condarc"
export CONDA_PKGS_DIRS="$CONDA_STATE_DIR/pkgs"
export CONDA_ENVS_PATH="$CONDA_STATE_DIR/envs"
export PIP_CACHE_DIR="$CONDA_STATE_DIR/pip-cache"
mkdir -p "$CONDA_STATE_DIR" "$DATABASE_DIR/bin" "$DATABASE_DIR/data" "$DATABASE_DIR/log" "$DATABASE_DIR/run"
if [[ ! -x "$CONDA_DIR/bin/conda" ]]; then
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) installer="Miniforge3-Linux-x86_64.sh" ;;
    Linux-aarch64|Linux-arm64) installer="Miniforge3-Linux-aarch64.sh" ;;
    Darwin-x86_64) installer="Miniforge3-MacOSX-x86_64.sh" ;;
    Darwin-arm64) installer="Miniforge3-MacOSX-arm64.sh" ;;
    *) echo "Unsupported platform: $(uname -s)-$(uname -m)" >&2; exit 1 ;;
  esac
  installer_path="$BACKEND_DIR/$installer"
  curl -fL "https://github.com/conda-forge/miniforge/releases/latest/download/$installer" -o "$installer_path"
  bash "$installer_path" -b -p "$CONDA_DIR"
  rm -f "$installer_path"
fi
if [[ ! -x "$DATABASE_DIR/bin/mongod" ]]; then
  mongodb_version="8.0.12"
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) mongodb_archive="mongodb-linux-x86_64-ubuntu2204-$mongodb_version.tgz" ;;
    Linux-aarch64|Linux-arm64) mongodb_archive="mongodb-linux-aarch64-ubuntu2204-$mongodb_version.tgz" ;;
    Darwin-x86_64) mongodb_archive="mongodb-macos-x86_64-$mongodb_version.tgz" ;;
    Darwin-arm64) mongodb_archive="mongodb-macos-arm64-$mongodb_version.tgz" ;;
    *) echo "Unsupported MongoDB platform: $(uname -s)-$(uname -m)" >&2; exit 1 ;;
  esac
  mongodb_path="$DATABASE_DIR/$mongodb_archive"
  case "$(uname -s)" in Linux) mongodb_os="linux" ;; Darwin) mongodb_os="osx" ;; esac
  curl -fL "https://fastdl.mongodb.org/$mongodb_os/$mongodb_archive" -o "$mongodb_path"
  tar -xzf "$mongodb_path" --strip-components=2 -C "$DATABASE_DIR/bin"
  rm -f "$mongodb_path"
fi
"$CONDA_DIR/bin/conda" env update --prefix "$CONDA_DIR" --file "$BACKEND_DIR/environment.yml" --prune
[[ -f "$BACKEND_DIR/.env" ]] || cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
"$CONDA_DIR/bin/python" "$BACKEND_DIR/manage.py" migrate --noinput
echo "Local environment is ready. Start it with: $BACKEND_DIR/start_local.sh"
