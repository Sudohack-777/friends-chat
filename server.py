import argparse
import asyncio
import getpass
import json
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from time import time
from urllib.error import URLError
from urllib.request import Request, urlopen

import bcrypt
import secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import websockets
from rich.console import Console
from rich.panel import Panel

console = Console()
DB_PATH = Path(os.getenv("MESSENGER_DB", Path(__file__).with_name("messenger.db")))
KEY_PATH = Path(os.getenv("MESSENGER_KEY", Path(__file__).with_name("messenger.key")))
TELEGRAM_TOKEN_PATH = Path(os.getenv("TELEGRAM_TOKEN_FILE", Path(__file__).with_name("telegram_token.txt")))
CIPHER = None
SESSIONS = {}
TELEGRAM_BOT_TOKEN = ""
TELEGRAM_BOT_USERNAME = None
TELEGRAM_LINK_CODES = {}


class AppError(Exception):
    pass


@dataclass
class Session:
    websocket: object
    username: str
    nick: str
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_connect():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    global CIPHER
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not KEY_PATH.exists():
        KEY_PATH.write_bytes(secrets.token_bytes(32))
        try:
            os.chmod(KEY_PATH, 0o600)
        except OSError:
            pass
    CIPHER = AESGCM(KEY_PATH.read_bytes())
    with db_connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash BLOB NOT NULL,
                nick TEXT NOT NULL,
                registered_at TEXT NOT NULL,
                last_online TEXT,
                status TEXT NOT NULL DEFAULT 'offline'
            );
            CREATE TABLE IF NOT EXISTS contacts (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                contact_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, contact_id),
                CHECK (user_id != contact_id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                sender_id INTEGER NOT NULL REFERENCES users(id),
                recipient_id INTEGER NOT NULL REFERENCES users(id),
                nonce BLOB NOT NULL,
                body BLOB NOT NULL,
                created_at TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'messenger'
            );
            CREATE INDEX IF NOT EXISTS messages_pair_idx ON messages(sender_id, recipient_id, id);
            CREATE TABLE IF NOT EXISTS telegram_links (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                chat_id INTEGER NOT NULL UNIQUE,
                telegram_username TEXT,
                linked_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS telegram_threads (
                chat_id INTEGER PRIMARY KEY,
                telegram_owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                messenger_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS telegram_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        message_columns = {row["name"] for row in db.execute("PRAGMA table_info(messages)")}
        if "source" not in message_columns:
            db.execute("ALTER TABLE messages ADD COLUMN source TEXT NOT NULL DEFAULT 'messenger'")
        db.execute("UPDATE users SET status='offline',last_online=? WHERE status='online'", (now_iso(),))


def fetch_user(username):
    with db_connect() as db:
        return db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()


def validate_account(username, password, nick):
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,24}", username):
        raise AppError("Логин: 3–24 символа, только латиница, цифры, _ и -.")
    validate_password(password)
    if not 1 <= len(nick.strip()) <= 32:
        raise AppError("Ник должен содержать от 1 до 32 символов.")


def validate_password(password):
    if len(password) < 10 or len(password.encode("utf-8")) > 72:
        raise AppError("Пароль должен быть не короче 10 символов и занимать не больше 72 байт.")


def reset_password(username):
    if not DB_PATH.is_file():
        raise AppError(f"База не найдена: {DB_PATH}. Укажи правильный путь через --db.")
    user = fetch_user(username)
    if user is None:
        raise AppError(f"Пользователь @{username} не найден в базе {DB_PATH}.")
    if user["status"] == "online":
        raise AppError("Сначала останови сервер клавишами Ctrl+C, затем повтори сброс.")

    for _ in range(3):
        password = getpass.getpass("Новый пароль (ввод скрыт): ")
        try:
            validate_password(password)
        except AppError as exc:
            console.print(f"[red]{exc}[/]")
            continue
        confirmation = getpass.getpass("Повтори новый пароль: ")
        if password != confirmation:
            console.print("[red]Пароли не совпали. Попробуй ещё раз.[/]")
            continue
        password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12))
        with db_connect() as db:
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (password_hash, user["id"]))
        console.print(f"[bold green]Пароль для @{user['username']} изменён.[/]")
        console.print("Передай новый пароль пользователю лично.")
        return
    raise AppError("Пароль не изменён: не удалось подтвердить корректный новый пароль.")


def read_telegram_token():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if token:
        return token
    try:
        return TELEGRAM_TOKEN_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


async def telegram_api(method, payload=None, timeout=40):
    if not TELEGRAM_BOT_TOKEN:
        raise AppError("Telegram-бот не настроен на сервере.")
    request = Request(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}",
        data=json.dumps(payload or {}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "FriendsChat/1.0"},
    )

    def send_request():
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        response = await asyncio.to_thread(send_request)
    except (OSError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise AppError(f"Не удалось связаться с Telegram ({type(exc).__name__}).") from exc
    if not response.get("ok"):
        raise AppError(f"Telegram API: {response.get('description', 'неизвестная ошибка')}.")
    return response.get("result")


async def send_telegram_text(chat_id, text):
    return await telegram_api("sendMessage", {"chat_id": chat_id, "text": text})


async def handle_telegram_update(update):
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    if chat.get("type") != "private":
        return
    chat_id = chat.get("id")
    text = str(message.get("text") or "").strip()
    if not chat_id or not text:
        return

    first, _, argument = text.partition(" ")
    command = first.split("@", 1)[0].lower()
    if command == "/start":
        link_code = argument.strip()
        link = TELEGRAM_LINK_CODES.pop(link_code, None) if link_code else None
        if not link:
            await send_telegram_text(chat_id, "Открой ссылку привязки из Friends Chat, чтобы подключить аккаунт.")
            return
        user_id, expires_at = link
        if time() > expires_at:
            await send_telegram_text(chat_id, "Ссылка устарела. Создай новую командой /telegram-link в Friends Chat.")
            return
        telegram_username = (message.get("from") or {}).get("username")
        with db_connect() as db:
            other = db.execute("SELECT user_id FROM telegram_links WHERE chat_id=?", (chat_id,)).fetchone()
            if other and other["user_id"] != user_id:
                await send_telegram_text(chat_id, "Этот Telegram уже привязан к другому Friends Chat аккаунту.")
                return
            old_link = db.execute("SELECT chat_id FROM telegram_links WHERE user_id=?", (user_id,)).fetchone()
            if old_link and old_link["chat_id"] != chat_id:
                db.execute("DELETE FROM telegram_threads WHERE chat_id=?", (old_link["chat_id"],))
            db.execute("""
                INSERT INTO telegram_links(user_id,chat_id,telegram_username,linked_at)
                VALUES(?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    chat_id=excluded.chat_id,
                    telegram_username=excluded.telegram_username,
                    linked_at=excluded.linked_at
            """, (user_id, chat_id, telegram_username, now_iso()))
            user = db.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
        if user:
            await send_telegram_text(chat_id, f"Telegram привязан к Friends Chat @{user['username']}.")
        else:
            await send_telegram_text(chat_id, "Аккаунт Friends Chat не найден. Создай новую ссылку привязки.")
        return

    if command == "/unlink":
        with db_connect() as db:
            db.execute("DELETE FROM telegram_links WHERE chat_id=?", (chat_id,))
            db.execute("DELETE FROM telegram_threads WHERE chat_id=?", (chat_id,))
        await send_telegram_text(chat_id, "Связь с Friends Chat удалена.")
        return

    if command in ("/help", "/start"):
        await send_telegram_text(chat_id, "Напиши сюда ответ на последнее сообщение, отправленное из Friends Chat командой /tg. Для отвязки используй /unlink.")
        return
    if command.startswith("/"):
        await send_telegram_text(chat_id, "Поддерживаются обычные текстовые ответы и команда /unlink.")
        return
    if len(text) > 4000:
        await send_telegram_text(chat_id, "Сообщение слишком длинное для Friends Chat (максимум 4000 символов).")
        return

    with db_connect() as db:
        link = db.execute("""
            SELECT tl.user_id, u.username AS owner_username, u.nick AS owner_nick,
                   tt.messenger_user_id, m.username AS messenger_username
            FROM telegram_links tl
            JOIN users u ON u.id=tl.user_id
            LEFT JOIN telegram_threads tt ON tt.chat_id=tl.chat_id
            LEFT JOIN users m ON m.id=tt.messenger_user_id
            WHERE tl.chat_id=?
        """, (chat_id,)).fetchone()
        if link is None:
            await send_telegram_text(chat_id, "Сначала привяжи Telegram из Friends Chat командой /telegram-link.")
            return
        if link["messenger_user_id"] is None:
            await send_telegram_text(chat_id, "Пока нет активного диалога. Друг должен написать тебе из Friends Chat командой /tg USERNAME текст.")
            return
        allowed = db.execute("SELECT 1 FROM contacts WHERE user_id=? AND contact_id=?",
                             (link["user_id"], link["messenger_user_id"])).fetchone()
        if not allowed:
            db.execute("DELETE FROM telegram_threads WHERE chat_id=?", (chat_id,))
            await send_telegram_text(chat_id, "Диалог Friends Chat больше недоступен.")
            return
        body = text
        stamp = now_iso()
        nonce = secrets.token_bytes(12)
        sealed = CIPHER.encrypt(nonce, body.encode("utf-8"), None)
        cur = db.execute("INSERT INTO messages(sender_id,recipient_id,nonce,body,created_at,source) VALUES(?,?,?,?,?,'telegram')",
                         (link["user_id"], link["messenger_user_id"], nonce, sealed, stamp))
        forwarded = {"id": cur.lastrowid, "sender": link["owner_username"],
                     "sender_nick": link["owner_nick"], "recipient": link["messenger_username"],
                     "body": body, "created_at": stamp, "source": "telegram"}
    active = SESSIONS.get(link["messenger_username"].lower())
    if active:
        await send_frame(active, {"event": "new_message", "message": forwarded})
    await send_telegram_text(chat_id, f"Сообщение передано в Friends Chat @{link['messenger_username']}.")


async def telegram_poll_loop():
    with db_connect() as db:
        row = db.execute("SELECT value FROM telegram_state WHERE key='update_offset'").fetchone()
    offset = int(row["value"]) if row else 0
    while True:
        try:
            updates = await telegram_api("getUpdates", {
                "offset": offset,
                "timeout": 25,
                "allowed_updates": ["message"],
            }, timeout=35)
            for update in updates:
                await handle_telegram_update(update)
                offset = update["update_id"] + 1
                with db_connect() as db:
                    db.execute("INSERT OR REPLACE INTO telegram_state(key,value) VALUES('update_offset',?)",
                               (str(offset),))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            console.print(f"[yellow]Telegram: временная ошибка {type(exc).__name__}; повтор через 5 секунд.[/]")
            await asyncio.sleep(5)


async def start_telegram_bot():
    global TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_USERNAME
    TELEGRAM_BOT_TOKEN = read_telegram_token()
    if not TELEGRAM_BOT_TOKEN:
        console.print(f"[dim]Telegram не настроен — обычный мессенджер работает. Для связки добавь токен в {TELEGRAM_TOKEN_PATH.name}.[/]")
        return None
    try:
        bot = await telegram_api("getMe")
        await telegram_api("deleteWebhook", {"drop_pending_updates": False})
    except AppError as exc:
        TELEGRAM_BOT_TOKEN = ""
        console.print(f"[yellow]Telegram выключен: {exc}[/]")
        return None
    TELEGRAM_BOT_USERNAME = bot["username"]
    console.print(f"[green]Telegram включён: @{TELEGRAM_BOT_USERNAME}[/]")
    return asyncio.create_task(telegram_poll_loop(), name="telegram-poll")


async def authenticate(websocket, first):
    kind = first.get("type")
    payload = first.get("payload") or {}
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    nick = str(payload.get("nick", "")).strip()
    if len(password.encode("utf-8")) > 72:
        raise AppError("Пароль слишком длинный для bcrypt (максимум 72 байта).")
    if kind == "register":
        validate_account(username, password, nick)
        hashed = await asyncio.to_thread(bcrypt.hashpw, password.encode(), bcrypt.gensalt(rounds=12))
        try:
            with db_connect() as db:
                db.execute("INSERT INTO users(username,password_hash,nick,registered_at,status) VALUES(?,?,?,?, 'online')",
                           (username, hashed, nick, now_iso()))
        except sqlite3.IntegrityError:
            raise AppError("Этот логин уже занят.")
    elif kind == "login":
        if not username or not password:
            raise AppError("Введи логин и пароль.")
        row = fetch_user(username)
        if row is None or not await asyncio.to_thread(bcrypt.checkpw, password.encode(), row["password_hash"]):
            raise AppError("Неверный логин или пароль.")
        username = row["username"]
        with db_connect() as db:
            db.execute("UPDATE users SET status='online' WHERE id=?", (row["id"],))
    else:
        raise AppError("Первый запрос должен быть входом или регистрацией.")
    user = fetch_user(username)
    return {"id": user["id"], "username": user["username"], "nick": user["nick"]}


async def send_frame(session, frame):
    async with session.send_lock:
        await session.websocket.send(json.dumps(frame, ensure_ascii=False))


async def broadcast_presence(username, nick, online):
    frame = {"event": "presence", "username": username, "nick": nick, "online": online,
             "last_online": None if online else now_iso()}
    for session in list(SESSIONS.values()):
        try:
            await send_frame(session, frame)
        except Exception:
            pass


async def contacts_for(user_id):
    with db_connect() as db:
        rows = db.execute("""
            SELECT u.username,u.nick,u.last_online FROM contacts c
            JOIN users u ON u.id=c.contact_id WHERE c.user_id=? ORDER BY u.nick COLLATE NOCASE
        """, (user_id,)).fetchall()
    return [{"username": r["username"], "nick": r["nick"],
             "online": r["username"].lower() in SESSIONS, "last_online": r["last_online"]} for r in rows]


async def search_users(user_id, query):
    query = query.strip()
    if not query:
        return []
    pattern = f"%{query[:40]}%"
    with db_connect() as db:
        rows = db.execute("""
            SELECT id,username,nick,last_online FROM users
            WHERE id != ? AND (username LIKE ? COLLATE NOCASE OR nick LIKE ? COLLATE NOCASE)
            ORDER BY username COLLATE NOCASE LIMIT 25
        """, (user_id, pattern, pattern)).fetchall()
    return [{"username": r["username"], "nick": r["nick"],
             "online": r["username"].lower() in SESSIONS, "last_online": r["last_online"]} for r in rows]


async def dispatch(session, kind, payload):
    if kind == "contacts":
        return {"contacts": await contacts_for(fetch_user(session.username)["id"])}
    if kind == "telegram_link":
        if not TELEGRAM_BOT_USERNAME:
            raise AppError("Telegram не настроен. Попроси владельца сервера добавить токен бота в telegram_token.txt и перезапустить сервер.")
        user = fetch_user(session.username)
        for code, (_, expires_at) in list(TELEGRAM_LINK_CODES.items()):
            if expires_at < time() or TELEGRAM_LINK_CODES[code][0] == user["id"]:
                TELEGRAM_LINK_CODES.pop(code, None)
        code = secrets.token_urlsafe(24)
        TELEGRAM_LINK_CODES[code] = (user["id"], time() + 600)
        return {"url": f"https://t.me/{TELEGRAM_BOT_USERNAME}?start={code}", "expires_in": 600}
    if kind == "telegram_unlink":
        user = fetch_user(session.username)
        with db_connect() as db:
            link = db.execute("SELECT chat_id FROM telegram_links WHERE user_id=?", (user["id"],)).fetchone()
            if link:
                db.execute("DELETE FROM telegram_threads WHERE chat_id=?", (link["chat_id"],))
                db.execute("DELETE FROM telegram_links WHERE user_id=?", (user["id"],))
        return {"unlinked": bool(link)}
    if kind == "search":
        user = fetch_user(session.username)
        return {"users": await search_users(user["id"], str(payload.get("query", "")))}
    if kind == "add_contact":
        target_name = str(payload.get("username", "")).strip()
        if target_name.lower() == session.username.lower():
            raise AppError("Нельзя добавить самого себя.")
        with db_connect() as db:
            me = db.execute("SELECT id FROM users WHERE username=? COLLATE NOCASE", (session.username,)).fetchone()
            target = db.execute("SELECT id,username,nick FROM users WHERE username=? COLLATE NOCASE", (target_name,)).fetchone()
            if target is None:
                raise AppError("Пользователь не найден.")
            stamp = now_iso()
            db.execute("INSERT OR IGNORE INTO contacts VALUES(?,?,?)", (me["id"], target["id"], stamp))
            db.execute("INSERT OR IGNORE INTO contacts VALUES(?,?,?)", (target["id"], me["id"], stamp))
        for name in (session.username, target["username"]):
            active = SESSIONS.get(name.lower())
            if active:
                await send_frame(active, {"event": "contacts_changed"})
        return {"username": target["username"], "nick": target["nick"]}
    if kind == "set_nick":
        nick = str(payload.get("nick", "")).strip()
        if not 1 <= len(nick) <= 32:
            raise AppError("Ник должен содержать от 1 до 32 символов.")
        with db_connect() as db:
            db.execute("UPDATE users SET nick=? WHERE username=? COLLATE NOCASE", (nick, session.username))
        session.nick = nick
        await broadcast_presence(session.username, nick, True)
        return {"nick": nick}
    if kind == "history":
        target_name = str(payload.get("username", "")).strip()
        with db_connect() as db:
            me = db.execute("SELECT id FROM users WHERE username=? COLLATE NOCASE", (session.username,)).fetchone()
            target = db.execute("SELECT id FROM users WHERE username=? COLLATE NOCASE", (target_name,)).fetchone()
            if target is None:
                raise AppError("Пользователь не найден.")
            allowed = db.execute("SELECT 1 FROM contacts WHERE user_id=? AND contact_id=?", (me["id"], target["id"])).fetchone()
            if not allowed:
                raise AppError("Сначала добавь пользователя в контакты: /add username.")
            rows = db.execute("""
                SELECT m.id,m.nonce,m.body,m.created_at,m.source,s.username AS sender,s.nick AS sender_nick
                FROM messages m JOIN users s ON s.id=m.sender_id
                WHERE m.id IN (SELECT id FROM messages
                    WHERE (sender_id=? AND recipient_id=?) OR (sender_id=? AND recipient_id=?)
                    ORDER BY id DESC LIMIT 100) ORDER BY m.id ASC
            """, (me["id"], target["id"], target["id"], me["id"])).fetchall()
        messages = []
        for row in rows:
            item = dict(row)
            item["body"] = CIPHER.decrypt(item["nonce"], item["body"], None).decode("utf-8")
            del item["nonce"]
            messages.append(item)
        return {"messages": messages}
    if kind == "send":
        target_name = str(payload.get("username", "")).strip()
        body = str(payload.get("body", "")).strip()
        if not body or len(body) > 4000:
            raise AppError("Сообщение должно содержать от 1 до 4000 символов.")
        with db_connect() as db:
            me = db.execute("SELECT id,nick FROM users WHERE username=? COLLATE NOCASE", (session.username,)).fetchone()
            target = db.execute("SELECT id,username,nick FROM users WHERE username=? COLLATE NOCASE", (target_name,)).fetchone()
            if target is None:
                raise AppError("Пользователь не найден.")
            allowed = db.execute("SELECT 1 FROM contacts WHERE user_id=? AND contact_id=?", (me["id"], target["id"])).fetchone()
            if not allowed:
                raise AppError("Сначала добавь пользователя в контакты.")
            stamp = now_iso()
            nonce = secrets.token_bytes(12)
            sealed = CIPHER.encrypt(nonce, body.encode("utf-8"), None)
            cur = db.execute("INSERT INTO messages(sender_id,recipient_id,nonce,body,created_at,source) VALUES(?,?,?,?,?,'messenger')",
                             (me["id"], target["id"], nonce, sealed, stamp))
            message = {"id": cur.lastrowid, "sender": session.username, "sender_nick": me["nick"],
                       "recipient": target["username"], "body": body, "created_at": stamp, "source": "messenger"}
        active = SESSIONS.get(target["username"].lower())
        if active:
            await send_frame(active, {"event": "new_message", "message": message})
        return {"message": message}
    if kind == "telegram_send":
        if not TELEGRAM_BOT_USERNAME:
            raise AppError("Telegram не настроен на сервере.")
        target_name = str(payload.get("username", "")).strip()
        body = str(payload.get("body", "")).strip()
        if not body or len(body) > 3800:
            raise AppError("Текст для Telegram должен содержать от 1 до 3800 символов.")
        with db_connect() as db:
            me = db.execute("SELECT id,username,nick FROM users WHERE username=? COLLATE NOCASE",
                            (session.username,)).fetchone()
            target = db.execute("SELECT id,username,nick FROM users WHERE username=? COLLATE NOCASE",
                                (target_name,)).fetchone()
            if target is None:
                raise AppError("Пользователь Friends Chat не найден.")
            allowed = db.execute("SELECT 1 FROM contacts WHERE user_id=? AND contact_id=?",
                                 (me["id"], target["id"])).fetchone()
            if not allowed:
                raise AppError("Сначала добавь пользователя в контакты: /add username.")
            link = db.execute("SELECT chat_id FROM telegram_links WHERE user_id=?", (target["id"],)).fetchone()
            if link is None:
                raise AppError("Этот контакт ещё не привязал Telegram. Попроси его выполнить /telegram-link.")
        await send_telegram_text(link["chat_id"], f"Friends Chat от @{me['username']}:\n{body}")
        stored_body = body
        stamp = now_iso()
        nonce = secrets.token_bytes(12)
        sealed = CIPHER.encrypt(nonce, stored_body.encode("utf-8"), None)
        with db_connect() as db:
            cur = db.execute("INSERT INTO messages(sender_id,recipient_id,nonce,body,created_at,source) VALUES(?,?,?,?,?,'telegram')",
                             (me["id"], target["id"], nonce, sealed, stamp))
            db.execute("""
                INSERT INTO telegram_threads(chat_id,telegram_owner_id,messenger_user_id,updated_at)
                VALUES(?,?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    telegram_owner_id=excluded.telegram_owner_id,
                    messenger_user_id=excluded.messenger_user_id,
                    updated_at=excluded.updated_at
            """, (link["chat_id"], target["id"], me["id"], stamp))
        message = {"id": cur.lastrowid, "sender": me["username"], "sender_nick": me["nick"],
                   "recipient": target["username"], "body": stored_body, "created_at": stamp, "source": "telegram"}
        active = SESSIONS.get(target["username"].lower())
        if active:
            await send_frame(active, {"event": "new_message", "message": message})
        return {"message": message, "username": target["username"]}
    raise AppError("Неизвестная команда.")


async def handler(websocket):
    session = None
    try:
        first = json.loads(await asyncio.wait_for(websocket.recv(), timeout=30))
        request_id = first.get("id")
        try:
            user = await authenticate(websocket, first)
        except AppError as exc:
            await websocket.send(json.dumps({"id": request_id, "ok": False, "error": str(exc)}, ensure_ascii=False))
            return
        session = Session(websocket, user["username"], user["nick"])
        previous = SESSIONS.get(session.username.lower())
        SESSIONS[session.username.lower()] = session
        if previous:
            try:
                await previous.websocket.close(code=4001, reason="Новый вход в аккаунт")
            except Exception:
                pass
        await websocket.send(json.dumps({"id": request_id, "ok": True, "data": {"profile": user}}, ensure_ascii=False))
        await broadcast_presence(session.username, session.nick, True)
        async for raw in websocket:
            request = {}
            try:
                request = json.loads(raw)
                data = await dispatch(session, request.get("type", ""), request.get("payload") or {})
                await send_frame(session, {"id": request.get("id"), "ok": True, "data": data})
            except AppError as exc:
                await send_frame(session, {"id": request.get("id"), "ok": False, "error": str(exc)})
            except (json.JSONDecodeError, TypeError, ValueError):
                await send_frame(session, {"id": None, "ok": False, "error": "Некорректный запрос."})
    except (asyncio.TimeoutError, websockets.ConnectionClosed, json.JSONDecodeError):
        pass
    except Exception as exc:
        console.print(f"[red]Ошибка клиента:[/] {type(exc).__name__}")
    finally:
        if session and SESSIONS.get(session.username.lower()) is session:
            SESSIONS.pop(session.username.lower(), None)
            with db_connect() as db:
                db.execute("UPDATE users SET status='offline',last_online=? WHERE username=? COLLATE NOCASE",
                           (now_iso(), session.username))
            await broadcast_presence(session.username, session.nick, False)


async def run_server(host, port):
    init_db()
    telegram_task = await start_telegram_bot()
    console.print(Panel(f"[bold cyan]Friends Chat сервер[/]\nСлушаю {host}:{port}\nБаза данных: {DB_PATH}", border_style="cyan", title="SERVER"))
    try:
        async with websockets.serve(handler, host, port, max_size=64 * 1024, ping_interval=20, ping_timeout=20):
            await asyncio.Future()
    finally:
        if telegram_task:
            telegram_task.cancel()
            await asyncio.gather(telegram_task, return_exceptions=True)


def main():
    global DB_PATH
    parser = argparse.ArgumentParser(description="Friends Chat WebSocket server")
    parser.add_argument("--host", default=os.getenv("CHAT_BIND", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("CHAT_PORT", "8765")))
    parser.add_argument("--db", default=os.getenv("MESSENGER_DB", str(DB_PATH)))
    parser.add_argument("--reset-password", metavar="USERNAME", help="сбросить пароль пользователя локально на сервере")
    args = parser.parse_args()
    DB_PATH = Path(args.db).expanduser().resolve()
    if args.reset_password:
        try:
            reset_password(args.reset_password.strip())
        except AppError as exc:
            console.print(f"[bold red]Не удалось сбросить пароль:[/] {exc}")
        return
    try:
        asyncio.run(run_server(args.host, args.port))
    except KeyboardInterrupt:
        console.print("\n[yellow]Сервер остановлен.[/]")


if __name__ == "__main__":
    main()
