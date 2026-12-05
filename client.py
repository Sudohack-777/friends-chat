import argparse
import asyncio
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import websockets
from rich import box
from rich.align import Align
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Footer, Header, Input, Label, ListItem, ListView, Static

console = Console()
CONFIG_PATH = Path.home() / ".friends-chat" / "config.json"
TELEGRAM_SESSION_DIR = Path.home() / ".friends-chat" / "telegram_sessions"
SERVER_URL_SOURCE = "https://api.github.com/repos/Sudohack-777/friends-chat/contents/server_url.txt?ref=main"
NEON_GREEN = "#39ff14"
MATRIX_GREEN = "#00ff9c"
INK_BLACK = "#020602"

WELCOME_FONT = {
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "C": ("01111", "10000", "10000", "10000", "10000", "10000", "01111"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
}


def normalize_server(value):
    value = value.strip().rstrip("/")
    if not value.startswith(("ws://", "wss://")):
        value = "ws://" + value
    return value


def read_config():
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_config(config):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


def telegram_session_base(username):
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,24}", username):
        raise ValueError("Логин Friends Chat имеет неверный формат.")
    return TELEGRAM_SESSION_DIR / username.lower()


def telegram_accounts(config):
    return config.setdefault("telegram_accounts", {})


def describe_telegram_error(exc):
    seconds = getattr(exc, "seconds", None)
    if type(exc).__name__ == "FloodWaitError" and isinstance(seconds, int) and seconds > 0:
        minutes, remaining_seconds = divmod(seconds, 60)
        wait = f"{minutes} мин. {remaining_seconds} сек." if minutes else f"{seconds} сек."
        return f"Telegram временно ограничил запросы. Подожди {wait}, не повторяй запрос до окончания паузы."
    return type(exc).__name__


async def telegram_login():
    try:
        from telethon import TelegramClient
        from telethon.errors import SessionPasswordNeededError
    except ImportError:
        console.print("[red]Telethon не установлен. Повтори установку клиента из GitHub.[/]")
        return

    messenger_username = Prompt.ask("Логин Friends Chat").strip()
    try:
        session_base = telegram_session_base(messenger_username)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        return

    config = read_config()
    accounts = telegram_accounts(config)
    existing = accounts.get(messenger_username.lower())
    session_file = Path(f"{session_base}.session")
    if existing and session_file.exists():
        client = TelegramClient(str(session_base), int(existing["api_id"]), existing["api_hash"])
        try:
            await client.connect()
            if await client.is_user_authorized():
                me = await client.get_me()
                console.print(f"[green]Личный Telegram уже подключён: @{me.username or me.id}[/]")
                return
        finally:
            await client.disconnect()

    api_id_text = Prompt.ask("API ID из my.telegram.org/apps").strip()
    try:
        api_id = int(api_id_text)
    except ValueError:
        console.print("[red]API ID должен быть числом.[/]")
        return
    api_hash = Prompt.ask("API hash", password=True).strip()
    phone = Prompt.ask("Номер телефона Telegram, например +79990000000").strip()
    if not api_hash or not phone:
        console.print("[red]Нужны API hash и номер телефона.[/]")
        return

    TELEGRAM_SESSION_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(TELEGRAM_SESSION_DIR, 0o700)
    except OSError:
        pass
    client = TelegramClient(str(session_base), api_id, api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            await client.send_code_request(phone)
            code = Prompt.ask("Код входа из Telegram", password=True).strip()
            try:
                await client.sign_in(phone=phone, code=code)
            except SessionPasswordNeededError:
                password = Prompt.ask("Пароль двухэтапной проверки Telegram", password=True)
                await client.sign_in(password=password)
        me = await client.get_me()
        if me is None:
            raise RuntimeError("Telegram не подтвердил вход.")
        accounts[messenger_username.lower()] = {"api_id": api_id, "api_hash": api_hash}
        save_config(config)
        try:
            os.chmod(session_file, 0o600)
        except OSError:
            pass
        console.print(f"[bold green]Подключён личный Telegram: @{me.username or me.id}[/]")
        console.print(f"Сессия хранится только на этом устройстве: {session_file}")
        console.print("Не копируй и не отправляй файл .session: он даёт доступ к аккаунту.")
    except Exception as exc:
        console.print(f"[bold red]Не удалось подключить Telegram:[/] {type(exc).__name__}: {exc}")
    finally:
        await client.disconnect()


async def telegram_logout():
    try:
        from telethon import TelegramClient
    except ImportError:
        console.print("[red]Telethon не установлен. Повтори установку клиента из GitHub.[/]")
        return
    username = Prompt.ask("Логин Friends Chat для отвязки").strip()
    try:
        session_base = telegram_session_base(username)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        return
    config = read_config()
    accounts = telegram_accounts(config)
    credentials = accounts.get(username.lower())
    if not credentials:
        console.print("[yellow]Личный Telegram для этого логина не подключён.[/]")
        return
    client = TelegramClient(str(session_base), int(credentials["api_id"]), credentials["api_hash"])
    try:
        await client.connect()
        if await client.is_user_authorized():
            await client.log_out()
    finally:
        await client.disconnect()
    accounts.pop(username.lower(), None)
    save_config(config)
    console.print("[green]Личный Telegram отключён на этом устройстве.[/]")


def welcome_panel(frame, nick, caption):
    message = "WELCOME"
    width = len(message) * 5 + len(message) - 1
    canvas = [[" " for _ in range(width)] for _ in range(16)]
    for letter_index, letter in enumerate(message):
        if frame is None:
            top = 4
        else:
            fall = frame - letter_index * 2
            if fall < 0:
                continue
            top = min(8, fall // 2)
        left = letter_index * 6
        for row_index, glyph_row in enumerate(WELCOME_FONT[letter]):
            for column_index, pixel in enumerate(glyph_row):
                if pixel == "1":
                    canvas[top + row_index][left + column_index] = "█"

    art = Text("\n".join("".join(row).rstrip() for row in canvas), style=NEON_GREEN)
    status = Text(caption, style=f"bold {MATRIX_GREEN}")
    user = Text(f"USER  {nick}", style="dim green")
    body = Group(Align.center(art), Align.center(status), Align.center(user))
    return Panel(
        body,
        title="FRIENDS CHAT // ACCESS GRANTED",
        border_style=NEON_GREEN,
        box=box.DOUBLE,
        padding=(1, 2),
        style=f"on {INK_BLACK}",
        expand=True,
    )


async def welcome_animation(nick):
    with Live(
        welcome_panel(None, nick, "АККАУНТ СОЗДАН"),
        console=console,
        screen=True,
        transient=True,
        refresh_per_second=24,
    ) as live:
        await asyncio.sleep(0.65)
        for frame in range(29):
            live.update(welcome_panel(frame, nick, "ЗАПУСКАЮ МЕССЕНДЖЕР..."), refresh=True)
            await asyncio.sleep(0.055)
        live.update(welcome_panel(28, nick, "ДОБРО ПОЖАЛОВАТЬ"), refresh=True)
        await asyncio.sleep(0.45)


def fetch_server_url():
    request = Request(
        SERVER_URL_SOURCE,
        headers={
            "Accept": "application/vnd.github.raw+json",
            "Cache-Control": "no-cache",
            "User-Agent": "FriendsChat/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=3) as response:
            lines = response.read(2048).decode("utf-8").splitlines()
    except (OSError, UnicodeDecodeError, URLError):
        return ""
    for line in lines:
        value = line.strip()
        if value.startswith(("ws://", "wss://")):
            return value
    return ""


class NetworkEvent(Message):
    def __init__(self, frame):
        super().__init__()
        self.frame = frame


class TelegramIncomingEvent(Message):
    def __init__(self, peer, chat_id, body):
        super().__init__()
        self.peer = peer
        self.chat_id = chat_id
        self.body = body


class MessengerApp(App):
    TITLE = "Friends Chat"
    CSS = """
    Screen { background: #020602; color: #d7ffd9; }
    Header { background: #07120a; color: #39ff14; }
    Footer { background: #07120a; color: #a4e7ac; }
    #layout { height: 1fr; }
    #sidebar { width: 30%; min-width: 22; border: round #176b2b; padding: 0 1; background: #030a04; }
    #side-title { height: 3; color: #39ff14; text-style: bold; content-align: left middle; }
    #contacts { height: 1fr; border: none; background: #030a04; color: #b7f7bd; }
    ListItem { background: #030a04; color: #b7f7bd; }
    #contacts > ListItem.-highlight { background: #12301a; color: #39ff14; text-style: bold; }
    #main { width: 1fr; border: round #176b2b; background: #020602; }
    #chat-title { height: 3; padding: 0 1; color: #73ff7f; text-style: bold; border-bottom: solid #176b2b; content-align: left middle; }
    #history { height: 1fr; padding: 1; background: #020602; }
    #composer { dock: bottom; height: 3; border: tall #176b2b; background: #07120a; color: #d7ffd9; }
    Input:focus { border: tall #39ff14; }
    .bubble { margin-bottom: 1; height: auto; }
    """
    BINDINGS = [("ctrl+c", "quit", "Выход"), ("ctrl+r", "refresh", "Обновить")]

    def __init__(self, websocket, profile, server_url):
        super().__init__()
        self.websocket = websocket
        self.profile = profile
        self.server_url = server_url
        self.pending = {}
        self.serial = 10
        self.receiver_task = None
        self.contacts = {}
        self.active_username = None
        self.telegram_client = None
        self.telegram_handler = None
        self.active_telegram_peer = None
        self.active_telegram_chat_id = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="layout"):
            with Vertical(id="sidebar"):
                yield Static("✦ КОНТАКТЫ", id="side-title")
                yield ListView(id="contacts")
            with Vertical(id="main"):
                yield Static("Выбери контакт или введи /help", id="chat-title")
                yield VerticalScroll(id="history")
                yield Input(placeholder="Сообщение или /команда…", id="composer")
        yield Footer()

    async def on_mount(self):
        self.title = f"Friends Chat — {self.profile['nick']} (@{self.profile['username']})"
        self.receiver_task = asyncio.create_task(self.receive_loop())
        await self.refresh_contacts()
        await self.show_info("Добро пожаловать!\nНайди друга командой /search имя, затем добавь /add username.\nВыбери контакт слева, чтобы открыть чат.")
        await self.connect_personal_telegram()
        self.query_one("#composer", Input).focus()

    async def connect_personal_telegram(self):
        credentials = telegram_accounts(read_config()).get(self.profile["username"].lower())
        if not credentials:
            return
        session_base = telegram_session_base(self.profile["username"])
        if not Path(f"{session_base}.session").exists():
            return
        client = None
        try:
            from telethon import TelegramClient, events
            client = TelegramClient(str(session_base), int(credentials["api_id"]), credentials["api_hash"])
            await client.connect()
            if not await client.is_user_authorized():
                await client.disconnect()
                self.notify("Сессия Telegram завершилась. Запусти client.py --telegram-login.", severity="warning")
                return
            me = await client.get_me()

            async def handle_incoming(message_event):
                if not message_event.is_private or not message_event.raw_text:
                    return
                sender = await message_event.get_sender()
                sender_id = sender.id
                peer = f"@{sender.username}" if getattr(sender, "username", None) else f"id:{sender_id}"
                self.post_message(TelegramIncomingEvent(peer, sender_id, message_event.raw_text))

            self.telegram_handler = handle_incoming
            client.add_event_handler(handle_incoming, events.NewMessage(incoming=True))
            self.telegram_client = client
            self.notify(f"Личный Telegram подключён на этом устройстве: @{me.username or me.id}")
        except Exception as exc:
            self.notify(f"Не удалось подключить локальную сессию Telegram: {type(exc).__name__}", severity="error")
            if client:
                try:
                    await client.disconnect()
                except Exception:
                    pass

    async def show_personal_telegram_history(self, peer):
        if not self.telegram_client:
            raise RuntimeError("Личный Telegram не подключён. Закрой клиент и запусти client.py --telegram-login.")
        target = int(peer[3:]) if peer.startswith("id:") else peer
        try:
            entity = await self.telegram_client.get_entity(target)
            rows = []
            async for item in self.telegram_client.iter_messages(entity, limit=100):
                if not item.message:
                    continue
                mine = bool(item.out)
                rows.append({
                    "id": item.id,
                    "sender": self.profile["username"] if mine else peer,
                    "sender_nick": "Вы" if mine else peer,
                    "body": item.message,
                    "created_at": item.date.isoformat(),
                    "source": "telegram",
                })
        except Exception as exc:
            raise RuntimeError(f"Не удалось открыть Telegram-чат: {describe_telegram_error(exc)}") from exc
        self.active_username = None
        self.active_telegram_peer = peer
        self.active_telegram_chat_id = entity.id
        history = self.query_one("#history", VerticalScroll)
        await history.remove_children()
        if not rows:
            await history.mount(Static(Panel("История Telegram пока пуста.", border_style="#176b2b", box=box.ROUNDED)))
        else:
            for item in reversed(rows):
                await history.mount(self.message_card(item))
        history.scroll_end(animate=False)
        self.query_one("#chat-title", Static).update(f"✈ TELEGRAM  ·  {peer}")

    async def on_telegram_incoming_event(self, event: TelegramIncomingEvent):
        if self.active_telegram_chat_id == event.chat_id:
            try:
                await self.show_personal_telegram_history(self.active_telegram_peer)
            except RuntimeError as exc:
                self.notify(str(exc), severity="error")
        else:
            excerpt = event.body.replace("\n", " ")[:72]
            self.notify(f"✈ Telegram {event.peer}: {excerpt}")

    async def api(self, kind, payload=None):
        self.serial += 1
        request_id = self.serial
        future = asyncio.get_running_loop().create_future()
        self.pending[request_id] = future
        await self.websocket.send(json.dumps({"id": request_id, "type": kind, "payload": payload or {}}, ensure_ascii=False))
        try:
            response = await asyncio.wait_for(future, timeout=15)
        finally:
            self.pending.pop(request_id, None)
        if not response.get("ok"):
            raise RuntimeError(response.get("error", "Ошибка сервера"))
        return response.get("data", {})

    async def receive_loop(self):
        try:
            async for raw in self.websocket:
                frame = json.loads(raw)
                if "id" in frame and frame["id"] in self.pending:
                    future = self.pending[frame["id"]]
                    if not future.done():
                        future.set_result(frame)
                elif "event" in frame:
                    self.post_message(NetworkEvent(frame))
        except Exception as exc:
            self.post_message(NetworkEvent({"event": "disconnected", "reason": str(exc)}))

    async def refresh_contacts(self):
        result = await self.api("contacts")
        self.contacts = {item["username"].lower(): item for item in result.get("contacts", [])}
        listing = self.query_one("#contacts", ListView)
        await listing.clear()
        ordered = sorted(self.contacts.values(), key=lambda row: (not row["online"], row["nick"].casefold()))
        for item in ordered:
            dot = "●" if item["online"] else "○"
            await listing.append(ListItem(Label(f"{dot}  {item['nick']}  @{item['username']}"), name=item["username"]))

    async def show_history(self, username):
        result = await self.api("history", {"username": username})
        history = self.query_one("#history", VerticalScroll)
        await history.remove_children()
        messages = result.get("messages", [])
        if not messages:
            await history.mount(Static(Panel("История пока пуста. Напиши первое сообщение.", border_style="#176b2b", box=box.ROUNDED, style="green on #020602")))
        for item in messages:
            await history.mount(self.message_card(item))
        history.scroll_end(animate=False)
        contact = self.contacts.get(username.lower(), {"nick": username})
        self.query_one("#chat-title", Static).update(f"{contact['nick']}  ·  @{username}")

    def message_card(self, item):
        mine = item["sender"].lower() == self.profile["username"].lower()
        stamp = item.get("created_at", "")
        try:
            stamp = datetime.fromisoformat(stamp).astimezone().strftime("%H:%M")
        except ValueError:
            pass
        text = Text()
        source = item.get("source", "messenger")
        if source == "telegram":
            text.append("✈ TELEGRAM  ", style="bold #00ff9c")
        else:
            text.append("● FRIENDS CHAT  ", style="bold #39ff14")
        text.append(f"{item.get('sender_nick') or item['sender']}  ·  {stamp}\n", style="bold #39ff14" if mine else "bold #00ff9c")
        text.append(item["body"], style="#d7ffd9")
        return Static(Panel(text, border_style="#39ff14" if mine else "#176b2b", box=box.ROUNDED, padding=(0, 1), style="on #030803"), classes="bubble")

    async def show_info(self, message):
        history = self.query_one("#history", VerticalScroll)
        await history.remove_children()
        await history.mount(Static(Panel(message, border_style="#39ff14", box=box.ROUNDED, style="green on #020602")))

    async def handle_command(self, raw):
        parts = raw.split(maxsplit=1)
        command = parts[0].lower()
        argument = parts[1].strip() if len(parts) > 1 else ""
        if command == "/help":
            await self.show_info("/search имя — поиск пользователей\n/add username — добавить контакт\n/nick новый ник — сменить ник\n/tg @username — открыть личный Telegram-чат\n/tg @username текст — отправить от своего Telegram-аккаунта\n/tg friends_username текст — написать контакту через Telegram-бота\n/telegram-link — необязательная привязка к боту\n/telegram-unlink — отвязать Telegram-бота\n/users — обновить статусы\n/help — помощь\n\nЛичный аккаунт настраивается отдельно: client.py --telegram-login")
        elif command == "/users":
            await self.refresh_contacts()
            self.notify("Список контактов обновлён")
        elif command == "/search":
            if not argument:
                raise RuntimeError("Напиши, кого искать: /search имя")
            users = (await self.api("search", {"query": argument})).get("users", [])
            if not users:
                await self.show_info("Ничего не найдено.")
            else:
                lines = [f"{'●' if user['online'] else '○'}  {user['nick']}  @{user['username']}" for user in users]
                await self.show_info("РЕЗУЛЬТАТЫ ПОИСКА\n" + "\n".join(lines) + "\n\nДобавь контакт: /add username")
        elif command == "/add":
            if not argument:
                raise RuntimeError("Укажи логин: /add username")
            user = await self.api("add_contact", {"username": argument})
            await self.refresh_contacts()
            self.notify(f"{user['nick']} добавлен в контакты")
        elif command == "/nick":
            if not argument:
                raise RuntimeError("Укажи новый ник: /nick НовыйНик")
            result = await self.api("set_nick", {"nick": argument})
            self.profile["nick"] = result["nick"]
            self.title = f"Friends Chat — {result['nick']} (@{self.profile['username']})"
            self.notify("Ник обновлён")
        elif command == "/telegram-link":
            result = await self.api("telegram_link")
            await self.show_info("ПРИВЯЗКА TELEGRAM\n\nОткрой эту ссылку в Telegram и нажми Start:\n\n" + result["url"] + "\n\nСсылка действует 10 минут.")
        elif command == "/telegram-unlink":
            result = await self.api("telegram_unlink")
            self.notify("Telegram отвязан" if result["unlinked"] else "Telegram ещё не привязан")
        elif command == "/tg":
            values = argument.split(maxsplit=1)
            if not values:
                raise RuntimeError("Формат: /tg @username [текст сообщения]")
            if values[0].startswith("@") or values[0].startswith("id:"):
                if not self.telegram_client:
                    raise RuntimeError("Личный Telegram не подключён. Закрой клиент и запусти client.py --telegram-login.")
                if values[0].startswith("id:") and not values[0][3:].isdigit():
                    raise RuntimeError("Для скрытого username укажи числовой ID: /tg id:123456789")
                target = int(values[0][3:]) if values[0].startswith("id:") else values[0]
                if len(values) == 2:
                    if len(values[1]) > 4096:
                        raise RuntimeError("Сообщение Telegram не должно превышать 4096 символов.")
                    try:
                        await self.telegram_client.send_message(target, values[1])
                    except Exception as exc:
                        raise RuntimeError(f"Telegram не отправил сообщение: {describe_telegram_error(exc)}") from exc
                    self.notify(f"✈ Отправлено в Telegram: {values[0]}")
                await self.show_personal_telegram_history(values[0])
            else:
                if len(values) != 2:
                    raise RuntimeError("Для бота используй формат: /tg friends_username текст")
                result = await self.api("telegram_send", {"username": values[0], "body": values[1]})
                self.active_username = result["username"]
                self.active_telegram_peer = None
                self.active_telegram_chat_id = None
                await self.show_history(self.active_username)
                self.notify("Сообщение отправлено через Telegram-бота")
        else:
            raise RuntimeError("Неизвестная команда. Введи /help")

    @on(Input.Submitted, "#composer")
    async def submit_message(self, event: Input.Submitted):
        text = event.value.strip()
        event.input.value = ""
        if not text:
            return
        try:
            if text.startswith("/"):
                await self.handle_command(text)
                return
            if not self.active_username:
                raise RuntimeError("Сначала выбери контакт слева.")
            result = await self.api("send", {"username": self.active_username, "body": text})
            history = self.query_one("#history", VerticalScroll)
            await history.mount(self.message_card(result["message"]))
            history.scroll_end(animate=False)
        except RuntimeError as exc:
            self.notify(str(exc), severity="error")

    @on(ListView.Selected, "#contacts")
    async def select_contact(self, event: ListView.Selected):
        username = event.item.name
        if not username:
            return
        self.active_username = username
        self.active_telegram_peer = None
        self.active_telegram_chat_id = None
        try:
            await self.show_history(username)
            self.query_one("#composer", Input).focus()
        except RuntimeError as exc:
            self.notify(str(exc), severity="error")

    async def on_network_event(self, event: NetworkEvent):
        frame = event.frame
        kind = frame.get("event")
        if kind == "disconnected":
            self.notify("Соединение с сервером потеряно", severity="error")
        elif kind in ("presence", "contacts_changed"):
            await self.refresh_contacts()
        elif kind == "new_message":
            message = frame["message"]
            if self.active_username and message["sender"].lower() == self.active_username.lower():
                await self.show_history(self.active_username)
            else:
                self.notify(f"Новое сообщение от {message['sender_nick']} — открой контакт")
                await self.refresh_contacts()

    async def action_refresh(self):
        try:
            await self.refresh_contacts()
        except RuntimeError as exc:
            self.notify(str(exc), severity="error")

    async def on_unmount(self):
        if self.receiver_task:
            self.receiver_task.cancel()
        if self.telegram_client:
            if self.telegram_handler:
                self.telegram_client.remove_event_handler(self.telegram_handler)
            await self.telegram_client.disconnect()
        await self.websocket.close()


async def connect_and_auth(server_url):
    while True:
        mode = Prompt.ask("[bold #39ff14]1[/] Войти   [bold #39ff14]2[/] Регистрация   [dim green]q[/] Выход", default="1").strip().lower()
        if mode == "q":
            return None, None, False
        if mode not in ("1", "2"):
            continue
        username = Prompt.ask("Логин").strip()
        password = Prompt.ask("Пароль", password=True)
        payload = {"username": username, "password": password}
        if mode == "2":
            payload["nick"] = Prompt.ask("Отображаемый ник").strip()
        websocket = await websockets.connect(server_url, max_size=64 * 1024, ping_interval=20, ping_timeout=20)
        await websocket.send(json.dumps({"id": 1, "type": "register" if mode == "2" else "login", "payload": payload}, ensure_ascii=False))
        response = json.loads(await websocket.recv())
        if not response.get("ok"):
            console.print(f"[bold red]Не удалось войти:[/] {response.get('error')}")
            if mode == "1":
                console.print("[dim]Забыл пароль? Попроси владельца сервера сбросить его командой: python server.py --reset-password USERNAME[/]")
            await websocket.close()
            continue
        return websocket, response["data"]["profile"], mode == "2"


async def main():
    parser = argparse.ArgumentParser(description="Friends Chat terminal client")
    parser.add_argument("--server", help="Адрес сервера, например ws://192.168.1.20:8765")
    telegram_actions = parser.add_mutually_exclusive_group()
    telegram_actions.add_argument("--telegram-login", action="store_true", help="подключить личный Telegram на этом устройстве")
    telegram_actions.add_argument("--telegram-logout", action="store_true", help="отключить личный Telegram на этом устройстве")
    args = parser.parse_args()
    if args.telegram_login:
        await telegram_login()
        return
    if args.telegram_logout:
        await telegram_logout()
        return
    config = read_config()
    default = args.server or os.getenv("MESSENGER_SERVER") or fetch_server_url() or config.get("server", "")
    console.print(Panel("[bold #39ff14]FRIENDS CHAT[/]\n[dim green]терминальный мессенджер[/]", border_style=NEON_GREEN, box=box.DOUBLE, style="green on #020602"))
    if default:
        address = default
        console.print(f"[dim]Сервер: {address}[/]")
    else:
        address = Prompt.ask("Адрес сервера (ws://IP:8765 или wss://домен)", default="ws://127.0.0.1:8765")
    server_url = normalize_server(address)
    config["server"] = server_url
    save_config(config)
    try:
        websocket, profile, registered_now = await connect_and_auth(server_url)
        if websocket is not None:
            if registered_now:
                await welcome_animation(profile["nick"])
            await MessengerApp(websocket, profile, server_url).run_async()
    except (OSError, websockets.WebSocketException) as exc:
        console.print(f"[bold red]Не удалось подключиться к {server_url}[/]\n{exc}")


if __name__ == "__main__":
    asyncio.run(main())
