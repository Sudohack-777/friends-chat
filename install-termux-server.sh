#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
pkg install -y python python-pip python-bcrypt python-cryptography
if [ ! -x .venv/bin/python ]; then
  python -m venv --system-site-packages .venv
fi
.venv/bin/python -m pip install 'websockets>=12,<16' 'rich>=13,<15'
mkdir -p public
cp client.py install.sh install.bat public/
echo "Client files staged in $PWD/public (database and key stay private)."
exec .venv/bin/python server.py --host 0.0.0.0 --port 8765
