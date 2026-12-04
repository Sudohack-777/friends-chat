#!/usr/bin/env bash
set -euo pipefail

SERVER_URL="${1:-}"
BASE_URL="${2:-${MESSENGER_BASE_URL:-}}"
REPO_BASE="https://raw.githubusercontent.com/Sudohack-777/friends-chat/main"
APP_DIR="${HOME}/.friends-chat"
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$APP_DIR"

if [ -n "$BASE_URL" ]; then
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$BASE_URL/client.py" -o "$APP_DIR/client.py"
  else
    wget -q "$BASE_URL/client.py" -O "$APP_DIR/client.py"
  fi
elif [ -f "$SOURCE_DIR/client.py" ]; then
  cp "$SOURCE_DIR/client.py" "$APP_DIR/client.py"
else
  BASE_URL="$REPO_BASE"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$BASE_URL/client.py" -o "$APP_DIR/client.py"
  else
    wget -q "$BASE_URL/client.py" -O "$APP_DIR/client.py"
  fi
fi

if command -v pkg >/dev/null 2>&1; then
  pkg install -y python python-pip python-bcrypt
  if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    python -m venv --system-site-packages "$APP_DIR/.venv"
  fi
  "$APP_DIR/.venv/bin/python" -m pip install 'websockets>=12,<16' 'textual>=0.60,<2' 'rich>=13,<15'
else
  PYTHON="$(command -v python3 || command -v python || true)"
  if [ -z "$PYTHON" ]; then echo "Install Python 3.10+ and retry." >&2; exit 1; fi
  "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || { echo "Python 3.10+ is required." >&2; exit 1; }
  if [ ! -x "$APP_DIR/.venv/bin/python" ]; then "$PYTHON" -m venv "$APP_DIR/.venv"; fi
  "$APP_DIR/.venv/bin/python" -m pip install 'websockets>=12,<16' 'textual>=0.60,<2' 'rich>=13,<15' 'bcrypt>=4,<6'
fi

if [ -n "$SERVER_URL" ]; then
  exec "$APP_DIR/.venv/bin/python" "$APP_DIR/client.py" --server "$SERVER_URL"
fi
exec "$APP_DIR/.venv/bin/python" "$APP_DIR/client.py"
