# Friends Chat — консольный мессенджер

Клиент и сервер разделены: `server.py` обслуживает аккаунты, контакты, присутствие и сообщения по WebSocket; `client.py` показывает цветной двухпанельный TUI на Textual. SQLite база создаётся рядом с сервером как `messenger.db`.

## Возможности

- Регистрация: неизменяемый `username`, пароль и отображаемый `nick`.
- Пароли хранятся как bcrypt-хеши. Длина пароля: 10–72 символа.
- Текст сообщений в SQLite шифруется AES-GCM; ключ хранится отдельно в `messenger.key`. Это шифрование базы на сервере, не сквозное шифрование.
- Поиск по username или нику, добавление контактов, смена ника через `/nick`.
- Личные сообщения в реальном времени и история последних 100 сообщений каждого диалога.
- Онлайн-статус, время последнего выхода в базе, список контактов слева.
- Клавиатурная навигация: Tab переключает область, стрелки выбирают контакт, Enter открывает диалог, Ctrl+C закрывает.
- Клиент берёт актуальный адрес сервера из `server_url.txt` в GitHub при запуске и сохраняет его локально. Его также можно заменить параметром `--server`.

## Запуск сервера на Windows / Linux / macOS

Нужен Python 3.10+. В папке проекта установи зависимости и запусти сервер.

Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --host 0.0.0.0 --port 8765
```

Linux/macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py --host 0.0.0.0 --port 8765
```

SQLite файл будет создан как messenger.db; ключ шифрования хранится отдельно в messenger.key. Сохраняй оба файла вместе: без ключа историю не восстановить. Используй --port/--db или переменные CHAT_PORT/MESSENGER_DB, чтобы изменить параметры.

## Сервер на Android через Termux

1. Установи Termux из одного официального источника и не смешивай сборки: [Termux installation](https://github.com/termux/termux-app#installation).
2. В Termux установи Git и Cloudflare Tunnel, скачай проект и запусти сервер:

```sh
pkg install -y git cloudflared
git clone https://github.com/Sudohack-777/friends-chat.git ~/friends-chat
cd ~/friends-chat
bash install-termux-server.sh
```

Скрипт установит Python и библиотеки, затем запустит WebSocket только на телефоне (`127.0.0.1:8765`), доступном через туннель. Не закрывай Termux, пока сервер нужен: Android может остановить приложение в фоне.

## Подключить друзей

Для первой проверки телефон и компьютеры должны быть в одной частной Wi-Fi сети. На компьютере друга распакуй проект и запусти установщик:

```powershell
.\install.bat ws://192.168.1.34:8765
```

Linux/macOS/Termux:

```sh
bash install.sh ws://192.168.1.34:8765
```

Замени пример на IP телефона. При первом запуске клиент попросит войти или зарегистрироваться. В Windows разрешай доступ через брандмауэр только для частной сети.

### Запуск туннеля на телефоне

Пока сервер работает, открой вторую сессию Termux и запусти:

```sh
cloudflared tunnel --url http://127.0.0.1:8765
```

В выводе появится адрес `https://....trycloudflare.com`. При первом запуске открой в GitHub файл `server_url.txt` и замени его содержимое на адрес с `wss://` в начале. Например, `https://example.trycloudflare.com` становится `wss://example.trycloudflare.com`.

Quick Tunnel временный и может выдать другое имя после перезапуска. Если имя изменилось, обнови одну строку в `server_url.txt`. Клиенты проверяют этот файл при каждом запуске, поэтому друзьям не нужно переустанавливать мессенджер или менять команду. Без собственного домена нельзя закрепить само имя `trycloudflare.com` навсегда.

### Установка клиента с GitHub

Linux/macOS/Termux:

```sh
curl -fsSL -H 'Accept: application/vnd.github.raw+json' -H 'X-GitHub-Api-Version: 2022-11-28' -H 'User-Agent: FriendsChat/1.0' -H 'Cache-Control: no-cache' 'https://api.github.com/repos/Sudohack-777/friends-chat/contents/install.sh?ref=main' | bash
```

Windows PowerShell:

```powershell
$api = "https://api.github.com/repos/Sudohack-777/friends-chat/contents"; $headers = @{ Accept = "application/vnd.github.raw+json"; "X-GitHub-Api-Version" = "2022-11-28"; "User-Agent" = "FriendsChat/1.0"; "Cache-Control" = "no-cache" }; Invoke-WebRequest -Uri "$api/install.bat?ref=main" -Headers $headers -OutFile "$env:TEMP\friends-install.bat"; & "$env:TEMP\friends-install.bat"
```

GitHub хранит и раздаёт файлы клиента, а также текущий адрес сервера. Сам сервер и Cloudflare Tunnel должны оставаться запущенными на телефоне.

## Доступ через интернет и смена IP

В клиенте можно вручную задать адрес через `--server wss://chat.example.org`. Для неизменного публичного hostname нужен собственный домен и настроенный Cloudflare Named Tunnel. Тексты сообщений шифруются AES-GCM в SQLite, но сервер их расшифровывает; это не сквозное шифрование. Используй `wss://` через Cloudflare Tunnel или другой TLS reverse proxy, так как сам `server.py` принимает незашифрованный `ws://`.

## Команды в клиенте

- `/search запрос` — найти пользователей по username или нику.
- `/add username` — добавить контакт (он появится и у второго пользователя).
- `/nick новый ник` — поменять отображаемое имя; логин остаётся прежним.
- `/users` — обновить список онлайн.
- `/help` — показать команды.
