#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
pkg install -y python python-pip python-bcrypt python-cryptography
if [ ! -x .venv/bin/python ]; then
  python -m venv --system-site-packages .venv
fi
.venv/bin/python -m pip install 'websockets>=12,<16' 'rich>=13,<15'
exec .venv/bin/python server.py --host 127.0.0.1 --port 8765
