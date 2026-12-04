import argparse
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import websockets
from rich import box
from rich.console import Console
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
SERVER_URL_SOURCE = "https://api.github.com/repos/Sudohack-777/friends-chat/contents/server_url.txt?ref=main"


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


class MessengerApp(App):
    TITLE = "Friends Chat"
    CSS = """
    Screen { background: #0c1222; color: #e5e7eb; }
    Header { background: #111a2e; color: #7dd3fc; }
    Footer { background: #111a2e; }
    #layout { height: 1fr; }
    #sidebar { width: 30%; min-width: 22; border: round #334155; padding: 0 1; background: #10182b; }
    #side-title { height: 3; color: #7dd3fc; text-style: bold; content-align: left middle; }
    #contacts { height: 1fr; border: none; background: #10182b; }
    #main { width: 1fr; border: round #334155; background: #0c1222; }
    #chat-title { height: 3; padding: 0 1; color: #a5b4fc; text-style: bold; border-bottom: solid #334155; content-align: left middle; }
    #history { height: 1fr; padding: 1; }
    #composer { dock: bottom; height: 3; border: tall #334155; background: #111a2e; }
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
        self.query_one("#composer", Input).focus()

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
            await history.mount(Static(Panel("История пока пуста. Напиши первое сообщение ✨", border_style="dim", box=box.ROUNDED)))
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
        text.append(f"{item.get('sender_nick') or item['sender']}  ·  {stamp}\n", style="bold cyan" if mine else "bold magenta")
        text.append(item["body"], style="white")
        return Static(Panel(text, border_style="cyan" if mine else "magenta", box=box.ROUNDED, padding=(0, 1)), classes="bubble")

    async def show_info(self, message):
        history = self.query_one("#history", VerticalScroll)
        await history.remove_children()
        await history.mount(Static(Panel(message, border_style="blue", box=box.ROUNDED)))

    async def handle_command(self, raw):
        parts = raw.split(maxsplit=1)
        command = parts[0].lower()
        argument = parts[1].strip() if len(parts) > 1 else ""
        if command == "/help":
            await self.show_info("/search имя — поиск пользователей\n/add username — добавить контакт\n/nick новый ник — сменить ник\n/users — обновить статусы\n/help — помощь")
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
        await self.websocket.close()


async def connect_and_auth(server_url):
    while True:
        mode = Prompt.ask("[cyan]1[/] Войти   [cyan]2[/] Регистрация   [dim]q[/] Выход", default="1").strip().lower()
        if mode == "q":
            return None, None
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
            await websocket.close()
            continue
        return websocket, response["data"]["profile"]


async def main():
    parser = argparse.ArgumentParser(description="Friends Chat terminal client")
    parser.add_argument("--server", help="Адрес сервера, например ws://192.168.1.20:8765")
    args = parser.parse_args()
    config = read_config()
    default = args.server or os.getenv("MESSENGER_SERVER") or fetch_server_url() or config.get("server", "")
    console.print(Panel("[bold cyan]FRIENDS CHAT[/]\n[dim]терминальный мессенджер[/]", border_style="cyan", box=box.DOUBLE))
    if default:
        address = default
        console.print(f"[dim]Сервер: {address}[/]")
    else:
        address = Prompt.ask("Адрес сервера (ws://IP:8765 или wss://домен)", default="ws://127.0.0.1:8765")
    server_url = normalize_server(address)
    config["server"] = server_url
    save_config(config)
    try:
        websocket, profile = await connect_and_auth(server_url)
        if websocket is not None:
            await MessengerApp(websocket, profile, server_url).run_async()
    except (OSError, websockets.WebSocketException) as exc:
        console.print(f"[bold red]Не удалось подключиться к {server_url}[/]\n{exc}")


if __name__ == "__main__":
    asyncio.run(main())
