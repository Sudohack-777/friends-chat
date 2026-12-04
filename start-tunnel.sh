#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "Cloudflared не найден. Установи его командой: pkg install -y cloudflared" >&2
  exit 1
fi

PYTHON=".venv/bin/python"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python"
fi
if ! command -v "$PYTHON" >/dev/null 2>&1 && [ ! -x "$PYTHON" ]; then
  echo "Python не найден. Сначала установи и запусти сервер через install-termux-server.sh." >&2
  exit 1
fi

if ! "$PYTHON" -c 'import socket; socket.create_connection(("127.0.0.1", 8765), timeout=2).close()' >/dev/null 2>&1; then
  echo "Сервер не отвечает на 127.0.0.1:8765." >&2
  echo "Запусти bash install-termux-server.sh в другой сессии Termux и оставь её открытой." >&2
  exit 1
fi

echo "Создаю туннель к Friends Chat на 127.0.0.1:8765."
echo "Скопируй выданный HTTPS-адрес и обнови server_url.txt в GitHub, заменив https:// на wss://."
exec cloudflared tunnel --url http://127.0.0.1:8765
