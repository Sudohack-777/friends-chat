# Friends Chat — консольный мессенджер

Клиент и сервер разделены: `server.py` обслуживает аккаунты, контакты, присутствие и сообщения по WebSocket; `client.py` показывает цветной двухпанельный TUI на Textual. SQLite база создаётся рядом с сервером как `messenger.db`.

## Возможности

- Регистрация: неизменяемый `username`, пароль и отображаемый `nick`.
- Пароли хранятся как bcrypt-хеши. Длина пароля: 10–72 символа.
- Пароль нельзя посмотреть: сервер хранит только хеш. Если пароль забыт, владелец сервера может сбросить его локально на устройстве с базой.
- Текст сообщений в SQLite шифруется AES-GCM; ключ хранится отдельно в `messenger.key`. Это шифрование базы на сервере, не сквозное шифрование.
- Поиск по username или нику, добавление контактов, смена ника через `/nick`.
- Личные сообщения в реальном времени и история последних 100 сообщений каждого диалога.
- Онлайн-статус, время последнего выхода в базе, список контактов слева.
- Клавиатурная навигация: Tab переключает область, стрелки выбирают контакт, Enter открывает диалог, Ctrl+C закрывает.
- Зелёно-чёрный интерфейс и анимация WELCOME после успешной регистрации.
- Источник каждого сообщения отмечен как Friends Chat или Telegram.
- Необязательная связка с Telegram-ботом: сообщения от `/tg` и ответы из Telegram попадают в историю контакта.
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

## Связка с Telegram

Telegram — необязательная функция. Обычные чаты, контакты и история работают без токена и без привязки Telegram. Каждый пользователь подключает Telegram только сам, командой `/telegram-link`.

Связка работает через отдельного Telegram-бота, а не через личную учётную запись пользователя. Она не просит номер телефона, код входа или пароль Telegram. Создай бота у [@BotFather](https://t.me/BotFather), отправив `/newbot`, и скопируй токен.

На сервере создай файл токена:

```sh
cd ~/friends-chat
nano telegram_token.txt
```

Вставь токен одной строкой, сохрани файл и выполни `chmod 600 telegram_token.txt`. Этот файл исключён из Git. Не отправляй токен друзьям и не добавляй его в публичный репозиторий: с ним можно управлять ботом. Перезапусти сервер командой `bash install-termux-server.sh`; в выводе появится `Telegram включён`.

В клиенте Friends Chat введи `/telegram-link`, открой показанную ссылку в Telegram и нажми **Start**. Чтобы написать контакту, который тоже привязал Telegram, используй:

```text
/tg username Привет! Это сообщение из Friends Chat.
```

Ответы этого контакта в Telegram появятся в переписке Friends Chat. Команда `/telegram-unlink` отвязывает свой Telegram. Если клиент был установлен раньше, обнови его повторным запуском установщика из раздела установки.

Бот не может начать переписку с человеком сам: получатель должен открыть бота и нажать **Start**. Поэтому писать можно тем контактам Friends Chat, которые привязали Telegram. Это переписка через бота, не сообщение от личного Telegram-аккаунта. Текст проходит через Telegram-бота и сервер Friends Chat; не используй эту связку для секретных сообщений.

### Если забыт пароль

Пароль нельзя восстановить или посмотреть, потому что в базе хранится только bcrypt-хеш. Попроси владельца сервера сменить его локально на телефоне или компьютере, где лежат `messenger.db` и код сервера. Это не требует секретного кода и не открывает сброс посторонним через интернет.

На Android сначала останови сервер в его окне клавишами Ctrl+C, затем в Termux выполни:

```sh
cd ~/friends-chat
```

Если папка была скачана без Git и `git pull` пишет `not a git repository`, обнови файл сервера напрямую:

```sh
.venv/bin/python -c "import urllib.request; urllib.request.urlretrieve('https://raw.githubusercontent.com/Sudohack-777/friends-chat/main/server.py', 'server.py')"
```

Затем сбрось пароль:

```sh
.venv/bin/python server.py --reset-password USERNAME
```

Замени `USERNAME` на логин без `@`. Введи новый пароль два раза; ввод скрыт. Затем снова запусти сервер командой `bash install-termux-server.sh` и передай новый пароль пользователю лично.

На Windows PowerShell, находясь в папке проекта, останови сервер клавишами Ctrl+C и выполни:

```powershell
git pull
.\.venv\Scripts\python.exe server.py --reset-password USERNAME
.\.venv\Scripts\python.exe server.py --host 0.0.0.0 --port 8765
```

Ввод нового пароля не отображается в терминале. Сброс сохраняет аккаунт, контакты и историю сообщений.

## Запуск туннеля на телефоне

Оставь окно Termux с сервером открытым. Во второй сессии запусти готовый скрипт:

```sh
bash ~/friends-chat/start-tunnel.sh
```

Скрипт проверит, что сервер доступен на порту `8765`, и направит туннель на правильный порт. В выводе появится адрес `https://....trycloudflare.com`.

Клиенты получают публичную ссылку из отдельного файла [`server_url.txt`](https://github.com/Sudohack-777/friends-chat/blob/main/server_url.txt). Если Cloudflare выдал новое имя, открой [этот файл для редактирования](https://github.com/Sudohack-777/friends-chat/edit/main/server_url.txt) на GitHub, замени только строку `wss://...` на новое имя, начиная с `wss://`, и нажми **Commit changes**. Например, адрес `https://example.trycloudflare.com` записывается как `wss://example.trycloudflare.com`. При следующем запуске клиенты подхватят его автоматически.

Если папка `~/friends-chat` у тебя не является Git-репозиторием, скачай только скрипт туннеля так:

```sh
cd ~/friends-chat
.venv/bin/python -c "import urllib.request; urllib.request.urlretrieve('https://raw.githubusercontent.com/Sudohack-777/friends-chat/main/start-tunnel.sh', 'start-tunnel.sh')"
bash start-tunnel.sh
```

Quick Tunnel временный и может выдать другое имя после перезапуска. Если имя изменилось, обнови одну строку в `server_url.txt`. Клиенты проверяют этот файл при каждом запуске, поэтому друзьям не нужно переустанавливать мессенджер или менять команду. Без собственного домена нельзя закрепить само имя `trycloudflare.com` навсегда.

### Установка клиента с GitHub

Linux/macOS/Termux:

```sh
curl -fsSL -H 'Accept: application/vnd.github.raw+json' -H 'X-GitHub-Api-Version: 2022-11-28' -H 'User-Agent: FriendsChat/1.0' -H 'Cache-Control: no-cache' 'https://api.github.com/repos/Sudohack-777/friends-chat/contents/install.sh?ref=main' | bash
```

Windows PowerShell:

```powershell
$api = "https://api.github.com/repos/Sudohack-777/friends-chat/contents"; curl.exe -fsSL -H "Accept: application/vnd.github.raw+json" -H "X-GitHub-Api-Version: 2022-11-28" -H "User-Agent: FriendsChat/1.0" -H "Cache-Control: no-cache" "$api/install.bat?ref=main" -o "$env:TEMP\friends-install.bat"; & "$env:TEMP\friends-install.bat"
```

GitHub хранит и раздаёт файлы клиента, а также текущий адрес сервера. Сам сервер и Cloudflare Tunnel должны оставаться запущенными на телефоне.

Друзьям не нужно быть в той же Wi-Fi сети, что и телефон. При первом запуске выбери регистрацию и задай username, пароль и ник. В следующий раз выбери вход. Уже установившим клиент достаточно повторно запустить установщик один раз, чтобы получить текущую версию клиента.

### Повторный запуск и обновление сервера

Оставь окно Termux с сервером и отдельное окно с Cloudflare Tunnel открытыми. Если проект был клонирован через Git и нужно обновить сервер, останови его в первом окне клавишами Ctrl+C, затем выполни:

```sh
cd ~/friends-chat
git pull
bash install-termux-server.sh
```

Если `git pull` сообщает `not a git repository`, обнови `server.py` напрямую, затем запусти тот же установочный скрипт:

```sh
cd ~/friends-chat
.venv/bin/python -c "import urllib.request; urllib.request.urlretrieve('https://raw.githubusercontent.com/Sudohack-777/friends-chat/main/server.py', 'server.py')"
bash install-termux-server.sh
```

Не останавливай окно туннеля при этом: оно продолжит использовать тот же адрес. Если перезапустишь Quick Tunnel, запусти его командой `bash ~/friends-chat/start-tunnel.sh` и проверь, нужно ли заменить адрес в `server_url.txt` на GitHub. Клиент проверяет файл при каждом запуске, переустанавливать его друзьям не нужно.

Чтобы снова открыть клиент после установки, на Termux/Linux выполни:

```sh
~/.friends-chat/.venv/bin/python ~/.friends-chat/client.py
```

В Windows PowerShell:

```powershell
& "$env:USERPROFILE\.friends-chat\.venv\Scripts\python.exe" "$env:USERPROFILE\.friends-chat\client.py"
```

### Если клиент показывает ошибку 502

Ошибка 502 означает, что туннель запущен, но не может связаться с сервером на телефоне. Проверь, что окно Termux с `bash install-termux-server.sh` всё ещё работает и показывает `127.0.0.1:8765`. В новой сессии Termux можно выполнить:

```sh
curl -i http://127.0.0.1:8765
```

Ответ `426 Upgrade Required` означает, что WebSocket-сервер слушает порт. Если соединение отклонено, запусти сервер заново.

### Данные и резервная копия

На телефоне база и ключ шифрования лежат рядом с `server.py` в `messenger.db` и `messenger.key`. Сохраняй оба файла вместе в приватной папке Termux и не загружай их в GitHub. Без ключа историю сообщений восстановить нельзя.

## Доступ через интернет и смена IP

В клиенте можно вручную задать адрес через `--server wss://chat.example.org`. Для неизменного публичного hostname нужен собственный домен и настроенный Cloudflare Named Tunnel. Тексты сообщений шифруются AES-GCM в SQLite, но сервер их расшифровывает; это не сквозное шифрование. Используй `wss://` через Cloudflare Tunnel или другой TLS reverse proxy, так как сам `server.py` принимает незашифрованный `ws://`.

## Команды в клиенте

- `/search запрос` — найти пользователей по username или нику.
- `/add username` — добавить контакт (он появится и у второго пользователя).
- `/nick новый ник` — поменять отображаемое имя; логин остаётся прежним.
- `/users` — обновить список онлайн.
- `/help` — показать команды.
