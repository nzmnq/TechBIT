"""A small imitation of the Telegram Bot API for the real bot code.

It keeps chats in memory, answers like Telegram and refuses what Telegram refuses.

In tests:

    telegram = FakeTelegram()
    await telegram.start()                      # telegram.url goes to TELEGRAM_API_URL
    telegram.say(1, "Hello")                    # the person with id 1 writes to the bot
    telegram.press(1, "Опублікувати")           # presses the newest button with this label
    telegram.chat(1)                            # what the chat shows now
    telegram.add_group(-5)                      # a group with the bot: say(1, "Hello", group=-5)

Standalone, for a run with the real containers:

    docker compose run --rm -d --no-deps --name fake-telegram -p 127.0.0.1:8081:8081 test \\
        python -m tests.fake_telegram --port 8081
    TELEGRAM_API_URL=http://fake-telegram:8081 TELEGRAM_BOT_TOKEN=100:TEST docker compose up -d bot

Any token is accepted unless --token is given. Control endpoints take and return JSON:

    POST /control/files?name=a.jpg          body = the file           -> {"file_id"}
    POST /control/messages                  a message from a person   -> {"message_id"}
         {"user_id": 1, "text": "..."} or
         {"user_id": 1, "caption": "...", "attachment": {"type": "photo", "file_id": "..."}}
         type: photo, video, animation, video_note, document, voice, sticker, contact;
         "size" in the attachment overrides the real size; "name" and "username" describe the person
    POST /control/albums                    {"user_id": 1, "caption": "...", "attachments": [...]}
                                                                      -> {"message_ids"}
    POST /control/edits                     {"user_id": 1, "message_id": 5, "text": "..."} or "caption"
    POST /control/presses                   {"user_id": 1, "button": "Опублікувати"}, newest such button,
                                            or with "message_id"      -> {"callback_id"}
    POST /control/deletions                 {"user_id": 1, "message_id": 5}: the person deletes a message
    GET  /control/chats/1                   messages in the chat, oldest first
    GET  /control/answers/<callback_id>     {"text", "show_alert"} or null while there is no answer
"""

import argparse
import asyncio
import html
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from aiohttp import web

BOT = {"id": 100, "is_bot": True, "first_name": "Fake bot", "username": "fake_bot"}
# What getMe adds. aiogram refuses an answer without any of these.
ABILITIES = (
    "can_join_groups", "can_read_all_group_messages", "supports_inline_queries", "supports_guest_queries",
    "needs_inline_query_location", "can_connect_to_business", "has_main_web_app", "has_topics_enabled",
    "allows_users_to_create_topics", "has_topic_sidebar", "can_manage_bots", "supports_join_request_queries",
)  # fmt: skip
MAX_TEXT = 4096
MAX_CAPTION = 1024
MAX_FILE = 20 * 1024 * 1024
TAGS = {
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "span", "tg-spoiler", "tg-emoji",
    "a", "code", "pre", "blockquote",
}  # fmt: skip
TAG = re.compile(r"<(?P<close>/?)(?P<name>[a-zA-Z][a-zA-Z-]*)(?P<attributes>(?:\s[^<>]*)?)>|<")


class ApiError(Exception):
    def __init__(
        self,
        description: str,
        code: int = 400,
        retry_after: int | None = None,
        migrate_to_chat_id: int | None = None,
    ):
        prefix = {400: "Bad Request: ", 403: "Forbidden: "}.get(code, "")
        super().__init__(prefix + description)
        self.code = code
        # Hints for the bot, as Telegram adds them to a refusal.
        hints = {"retry_after": retry_after, "migrate_to_chat_id": migrate_to_chat_id}
        self.parameters = {name: value for name, value in hints.items() if value}


@dataclass
class File:
    data: bytes
    name: str
    size: int


@dataclass
class ShownMessage:
    """A message as the chat shows it now."""

    id: int
    from_bot: bool
    text: str = ""
    # The text as it was sent, before parsing.
    raw: str = ""
    buttons: list[list[dict]] = field(default_factory=list)
    media: str | None = None  # photo or video sent by the bot
    file: bytes | None = None

    @property
    def labels(self) -> list[str]:
        return [button["text"] for row in self.buttons for button in row]

    def as_json(self) -> dict:
        return {
            "message_id": self.id,
            "from_bot": self.from_bot,
            "text": self.text,
            "buttons": self.labels,
            "media": self.media,
            "file_bytes": len(self.file) if self.file is not None else None,
        }


def parse_html(text: str) -> str:
    """The visible text, or the refusal Telegram gives for markup it does not understand."""
    opened: list[str] = []
    for match in TAG.finditer(text):
        name = (match["name"] or "").lower()
        if name not in TAGS:
            raise ApiError(f"can't parse entities: Unsupported start tag {name!r} at offset {match.start()}")
        if not match["close"]:
            opened.append(name)
        elif not opened or opened.pop() != name:
            raise ApiError(f"can't parse entities: Unexpected end tag at byte offset {match.start()}")
    if opened:
        raise ApiError(f"can't parse entities: Can't find end tag corresponding to start tag {opened[-1]!r}")
    return html.unescape(TAG.sub("", text))


def check_markup(raw: str | None) -> list[list[dict]]:
    if not raw:
        return []
    rows = json.loads(raw).get("inline_keyboard", [])
    for button in (button for row in rows for button in row):
        if not button.get("text"):
            raise ApiError("BUTTON_TEXT_EMPTY")
        if button.get("style", "primary") not in ("primary", "success", "danger"):
            raise ApiError("BUTTON_STYLE_INVALID")
        if copied := button.get("copy_text"):
            if not 1 <= len(copied["text"]) <= 256:
                raise ApiError("BUTTON_COPY_TEXT_INVALID")
        elif url := button.get("url"):
            host = urlsplit(url).hostname or ""
            if not url.startswith("tg://") and "." not in host.strip("."):
                raise ApiError(f"inline keyboard button URL '{url}' is invalid: Wrong HTTP URL")
        elif not 1 <= len(button.get("callback_data", "").encode()) <= 64:
            raise ApiError("BUTTON_DATA_INVALID")
    return rows


class FakeTelegram:
    def __init__(self, token: str | None = None):
        self.token = token
        self.url = ""
        self.people: dict[int, dict] = {}
        self.groups: dict[int, dict] = {}  # by the id of the chat, which is negative
        self.chats: dict[int, dict[int, ShownMessage]] = {}
        self.files: dict[str, File] = {}
        self.answers: dict[str, dict] = {}
        self.commands: list[dict] = []
        self.chat_commands: dict[int, list[dict]] = {}
        # Names, descriptions and the picture the bot has given itself.
        self.profile: dict[str, str | bytes] = {}
        # Every accepted or refused call: (method, parameters).
        self.calls: list[tuple[str, dict]] = []
        self.blocked: set[int] = set()  # people who blocked the bot
        self._topics: dict[int, dict] = {}
        self._upgraded: dict[int, int] = {}
        self._originals: dict[int, dict] = {}  # messages of people, for edits
        self._failures: dict[tuple[str, int | None], list[ApiError]] = {}
        self._updates: list[dict] = []
        self._arrived = asyncio.Event()
        self._last_message = 0
        self._last_update = 0
        self._last_callback = 0
        self._last_file = 0
        self._runner: web.AppRunner | None = None

    # Server

    async def start(self, host: str = "127.0.0.1", port: int = 0) -> None:
        app = web.Application(client_max_size=100 * 1024 * 1024)
        app.router.add_post("/bot{token}/{method}", self._handle_method)
        app.router.add_get("/file/bot{token}/{file_id}", self._handle_download)
        for path, handler in {
            "files": self._control_files,
            "messages": self._control(self._control_message),
            "albums": self._control(self._control_album),
            "edits": self._control(self._control_edit),
            "presses": self._control(self._control_press),
            "deletions": self._control(self._control_deletion),
        }.items():
            app.router.add_post(f"/control/{path}", handler)
        app.router.add_get("/control/chats/{user_id}", self._control_chat)
        app.router.add_get("/control/answers/{callback_id}", self._control_answer)
        self._runner = web.AppRunner(app, shutdown_timeout=0.1, access_log=None)
        await self._runner.setup()
        site = web.TCPSite(self._runner, host, port)
        await site.start()
        self.url = f"http://{host}:{site._server.sockets[0].getsockname()[1]}"

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()

    # What people do

    def add_file(self, data: bytes, name: str = "file", size: int | None = None) -> str:
        self._last_file += 1
        file_id = f"file-{self._last_file}"
        self.files[file_id] = File(data, name, len(data) if size is None else size)
        return file_id

    def add_group(self, chat_id: int, *, topic: int | None = None) -> None:
        """A group with the bot. With `topic` it is a supergroup where all messages are in this topic."""
        kind = {"type": "supergroup", "is_forum": True} if topic else {"type": "group"}
        self.groups[chat_id] = {"id": chat_id, "title": "Механіки"} | kind
        self._topics[chat_id] = {"message_thread_id": topic, "is_topic_message": True} if topic else {}

    def upgrade_group(self, chat_id: int, new_id: int) -> None:
        """The group becomes a supergroup: it gets a new id, and the old one takes no messages."""
        self.groups[new_id] = self.groups.pop(chat_id) | {"id": new_id, "type": "supergroup"}
        self._topics[new_id] = {}
        self._upgraded[chat_id] = new_id

    def say(
        self,
        user_id: int,
        text: str | None = None,
        *,
        group: int | None = None,
        caption: str | None = None,
        attachment: dict | None = None,
        album: str | None = None,
        name: str | None = None,
        username: str | None = None,
        entities: list[dict] | None = None,
    ) -> int:
        """A new message from a person. `attachment` is {"type", "file_id", "size"?, ...}."""
        if name or user_id not in self.people:
            self.people[user_id] = {"id": user_id, "is_bot": False, "first_name": name or f"Person {user_id}"}
        if username:
            self.people[user_id]["username"] = username
        chat_id = group or user_id
        message = self._new_message(chat_id) | {"from": self.people[user_id]}
        self._fill(message, text, caption, attachment, entities)
        if album:
            message["media_group_id"] = album
        self._originals[message["message_id"]] = message
        shown = ShownMessage(message["message_id"], False, text or caption or "")
        self.chats.setdefault(chat_id, {})[shown.id] = shown
        self._push(message=message)
        return shown.id

    def send_album(self, user_id: int, attachments: list[dict], caption: str | None = None) -> list[int]:
        """The caption belongs to the first item, as in Telegram."""
        album = f"album-{self._last_message + 1}"
        return [
            self.say(user_id, caption=None if number else caption, attachment=attachment, album=album)
            for number, attachment in enumerate(attachments)
        ]

    def edit(
        self,
        user_id: int,
        message_id: int,
        text: str | None = None,
        *,
        caption: str | None = None,
        attachment: dict | None = None,
        entities: list[dict] | None = None,
    ) -> None:
        message = dict(self._originals[message_id])
        chat_id = message["chat"]["id"]
        assert message["from"]["id"] == user_id
        message.pop("caption", None)
        message.pop("entities", None)
        self._fill(message, text, caption, attachment, entities)
        message["edit_date"] = int(time.time())
        self._originals[message_id] = message
        self.chats[chat_id][message_id].text = text or caption or ""
        self._push(edited_message=message)

    def press(
        self, user_id: int, label: str, message_id: int | None = None, *, group: int | None = None
    ) -> str:
        """Press the newest button with this label. Returns the id for `answers`."""
        shown = self.chats.get(group or user_id, {})
        candidates = [shown[message_id]] if message_id else reversed(shown.values())
        for message in candidates:
            for button in (button for row in message.buttons for button in row):
                if button["text"] == label:
                    return self._press(user_id, message, button["callback_data"], group)
        chat_id = group or user_id
        raise LookupError(f"no button {label!r} in chat {chat_id}: {self.chat(chat_id)}")

    def press_data(self, user_id: int, message_id: int, data: str, *, group: int | None = None) -> str:
        """Press a button that the chat no longer shows, as on a phone without a connection."""
        return self._press(user_id, ShownMessage(message_id, True), data, group)

    def delete(self, user_id: int, message_id: int) -> None:
        del self.chats[user_id][message_id]

    def fail_next(self, method: str, error: ApiError, chat_id: int | None = None) -> None:
        """The next call of the method (for this chat) is refused with this error.

        The method "download" is the file itself, after getFile.
        """
        self._failures.setdefault((method, chat_id), []).append(error)

    # What people see

    def chat(self, user_id: int) -> list[ShownMessage]:
        return list(self.chats.get(user_id, {}).values())

    def from_bot(self, user_id: int) -> list[ShownMessage]:
        return [message for message in self.chat(user_id) if message.from_bot]

    # Inside

    def _where(self, chat_id: int) -> dict:
        """The chat of a message, and its topic if there is one."""
        if chat_id in self.groups:
            return {"chat": self.groups[chat_id]} | self._topics[chat_id]
        first_name = self.people[chat_id]["first_name"]
        return {"chat": {"id": chat_id, "type": "private", "first_name": first_name}}

    def _new_message(self, chat_id: int) -> dict:
        self._last_message += 1
        return {"message_id": self._last_message, "date": int(time.time())} | self._where(chat_id)

    def _fill(
        self,
        message: dict,
        text: str | None,
        caption: str | None,
        attachment: dict | None,
        entities: list[dict] | None,
    ) -> None:
        if text is not None:
            message["text"] = text
            command = re.match(r"/\w+", text)
            if command and entities is None:
                entities = [{"type": "bot_command", "offset": 0, "length": command.end()}]
        if caption:
            message["caption"] = caption
        if entities:
            message["entities" if text is not None else "caption_entities"] = entities
        if attachment:
            message.update(self._attachment(**attachment))

    def _attachment(self, type: str, file_id: str = "", size: int | None = None, **extra: object) -> dict:
        if type == "contact":
            return {"contact": {"phone_number": "+380000000000", "first_name": "Contact"}}
        file = self.files.get(file_id) or File(b"", "file", 0)
        if size is not None:
            file.size = size
        info = {"file_id": file_id, "file_unique_id": f"unique-{file_id}", "file_size": file.size}
        if type == "photo":
            small = info | {"file_id": f"{file_id}-small", "file_size": 100, "width": 90, "height": 60}
            return {"photo": [small, info | {"width": 1200, "height": 800}]}
        if type == "document":
            info |= {"file_name": file.name}
        elif type == "voice":
            info |= {"duration": 1}
        elif type == "sticker":
            info |= {"type": "regular", "width": 512, "height": 512, "is_animated": False, "is_video": False}
        elif type == "video_note":
            info |= {"length": 240, "duration": 1}
        else:
            info |= {"width": 640, "height": 360, "duration": 1, "file_name": file.name}
        info |= extra
        # Telegram repeats an animation as a document for old clients.
        return {type: info, "document": info} if type == "animation" else {type: info}

    def _press(self, user_id: int, message: ShownMessage, data: str, group: int | None = None) -> str:
        self._last_callback += 1
        callback_id = str(self._last_callback)
        base = self._where(group or user_id) | {"from": BOT, "date": int(time.time())}
        if message.buttons:
            base["reply_markup"] = {"inline_keyboard": message.buttons}
        self._push(
            callback_query={
                "id": callback_id,
                "from": self.people[user_id],
                "chat_instance": str(user_id),
                "data": data,
                "message": base | {"message_id": message.id, "text": message.text},
            }
        )
        return callback_id

    def _push(self, **update: dict) -> None:
        self._last_update += 1
        self._updates.append({"update_id": self._last_update, **update})
        self._arrived.set()

    # Bot API

    async def _handle_method(self, request: web.Request) -> web.Response:
        if self.token and request.match_info["token"] != self.token:
            refusal = {"ok": False, "error_code": 401, "description": "Unauthorized"}
            return web.json_response(refusal, status=401)
        name = request.match_info["method"]
        parameters = {}
        for key, value in (await request.post()).items():
            parameters[key] = value.file.read() if isinstance(value, web.FileField) else value
        method: Callable | None = getattr(self, f"_api_{name}", None)
        try:
            if method is None:
                raise ApiError("Not Found", 404)
            if name != "getUpdates":
                self.calls.append((name, parameters))
            chat_id = int(parameters["chat_id"]) if "chat_id" in parameters else None
            self._fail_if_asked(name, chat_id)
            if chat_id is not None:
                if chat_id in self.blocked:
                    raise ApiError("bot was blocked by the user", 403)
                if new_id := self._upgraded.get(chat_id):
                    raise ApiError("group chat was upgraded to a supergroup chat", migrate_to_chat_id=new_id)
                if chat_id not in self.people and chat_id not in self.groups:
                    raise ApiError("chat not found")
            result = await method(parameters)
        except ApiError as error:
            answer = {"ok": False, "error_code": error.code, "description": str(error)}
            if error.parameters:
                answer["parameters"] = error.parameters
            return web.json_response(answer, status=error.code)
        return web.json_response({"ok": True, "result": result})

    def _fail_if_asked(self, method: str, chat_id: int | None = None) -> None:
        for key in ((method, chat_id), (method, None)):
            if self._failures.get(key):
                raise self._failures[key].pop(0)

    async def _handle_download(self, request: web.Request) -> web.Response:
        try:
            self._fail_if_asked("download")
        except ApiError as error:
            return web.Response(status=error.code)
        file = self.files.get(request.match_info["file_id"])
        if file is None or (self.token and request.match_info["token"] != self.token):
            return web.json_response({"ok": False, "error_code": 404, "description": "Not Found"}, status=404)
        return web.Response(body=file.data)

    async def _api_getMe(self, parameters: dict) -> dict:
        return BOT | dict.fromkeys(ABILITIES, False)

    async def _api_getUpdates(self, parameters: dict) -> list[dict]:
        offset = int(parameters.get("offset", 0))
        self._updates = [update for update in self._updates if update["update_id"] >= offset]
        deadline = time.monotonic() + int(parameters.get("timeout", 0))
        while not self._updates and (left := deadline - time.monotonic()) > 0:
            self._arrived.clear()
            try:
                await asyncio.wait_for(self._arrived.wait(), left)
            except TimeoutError:
                break
        return self._updates[:100]

    async def _api_deleteWebhook(self, parameters: dict) -> bool:
        return True

    async def _api_setMyCommands(self, parameters: dict) -> bool:
        commands = json.loads(parameters["commands"])
        scope = json.loads(parameters.get("scope") or "{}")
        if "chat_id" in scope:
            self.chat_commands[scope["chat_id"]] = commands
        else:
            self.commands = commands
        return True

    async def _api_getMyName(self, parameters: dict) -> dict:
        return {"name": self.profile.get("name", "Fake bot")}

    async def _api_setMyName(self, parameters: dict) -> bool:
        return self._set_profile("name", parameters["name"], 64)

    async def _api_getMyShortDescription(self, parameters: dict) -> dict:
        return {"short_description": self.profile.get("short_description", "")}

    async def _api_setMyShortDescription(self, parameters: dict) -> bool:
        return self._set_profile("short_description", parameters["short_description"], 120)

    async def _api_getMyDescription(self, parameters: dict) -> dict:
        return {"description": self.profile.get("description", "")}

    async def _api_setMyDescription(self, parameters: dict) -> bool:
        return self._set_profile("description", parameters["description"], 512)

    def _set_profile(self, key: str, value: str, limit: int) -> bool:
        if len(value) > limit:
            raise ApiError(f"{key} is too long")
        self.profile[key] = value
        return True

    async def _api_getUserProfilePhotos(self, parameters: dict) -> dict:
        return {"total_count": int("photo" in self.profile), "photos": []}

    async def _api_setMyProfilePhoto(self, parameters: dict) -> bool:
        photo = json.loads(parameters["photo"])["photo"]
        self.profile["photo"] = parameters[photo.removeprefix("attach://")]
        return True

    def _show(self, parameters: dict, text: str, **extra: object) -> dict:
        """Add a message of the bot to a chat."""
        chat_id = int(parameters["chat_id"])
        message = self._new_message(chat_id) | {"from": BOT}
        self.chats.setdefault(chat_id, {})[message["message_id"]] = ShownMessage(
            message["message_id"], True, text, buttons=check_markup(parameters.get("reply_markup")), **extra
        )
        return message

    @staticmethod
    def _visible(parameters: dict, key: str, limit: int) -> str:
        text = parameters.get(key, "")
        if parameters.get("parse_mode") == "HTML":
            text = parse_html(text)
        if len(text) > limit:
            raise ApiError("message is too long" if key == "text" else "message caption is too long")
        return text.strip()

    async def _api_sendMessage(self, parameters: dict) -> dict:
        text = self._visible(parameters, "text", MAX_TEXT)
        if not text:
            raise ApiError("message text is empty")
        return self._show(parameters, text, raw=parameters["text"]) | {"text": text}

    async def _send_file(self, kind: str, parameters: dict) -> dict:
        caption = self._visible(parameters, "caption", MAX_CAPTION)
        value = parameters.get(kind, "")
        # An upload is a separate field, "attach://<its name>".
        data = parameters.get(value.removeprefix("attach://")) if value.startswith("attach://") else None
        if not data:
            raise ApiError("file must be non-empty")
        file_id = self.add_file(data, kind)
        message = self._show(parameters, caption, media=kind, file=data, raw=parameters.get("caption", ""))
        return message | self._attachment(kind, file_id)

    async def _api_sendPhoto(self, parameters: dict) -> dict:
        return await self._send_file("photo", parameters)

    async def _api_sendVideo(self, parameters: dict) -> dict:
        return await self._send_file("video", parameters)

    def _editable(self, parameters: dict) -> ShownMessage:
        shown = self.chats.get(int(parameters["chat_id"]), {}).get(int(parameters["message_id"]))
        if shown is None:
            raise ApiError("message to edit not found")
        if not shown.from_bot:
            raise ApiError("message can't be edited")
        return shown

    async def _api_editMessageText(self, parameters: dict) -> dict:
        shown = self._editable(parameters)
        if shown.media:
            raise ApiError("there is no text in the message to edit")
        text = self._visible(parameters, "text", MAX_TEXT)
        if not text:
            raise ApiError("message text is empty")
        return self._change(parameters, shown, text, parameters["text"]) | {"text": text}

    async def _api_editMessageCaption(self, parameters: dict) -> dict:
        shown = self._editable(parameters)
        if not shown.media:
            raise ApiError("there is no caption in the message to edit")
        caption = self._visible(parameters, "caption", MAX_CAPTION)
        return self._change(parameters, shown, caption, parameters.get("caption", ""))

    async def _api_editMessageMedia(self, parameters: dict) -> dict:
        shown, media = self._editable(parameters), json.loads(parameters["media"])
        caption = self._visible(media, "caption", MAX_CAPTION)
        data = parameters.get(media["media"].removeprefix("attach://"))
        if not data:
            raise ApiError("file must be non-empty")
        shown.media, shown.file, shown.raw = media["type"], data, ""
        return self._change(parameters, shown, caption, media.get("caption", ""))

    async def _api_editMessageReplyMarkup(self, parameters: dict) -> dict:
        shown = self._editable(parameters)
        return self._change(parameters, shown, shown.text, shown.raw)

    def _change(self, parameters: dict, shown: ShownMessage, text: str, raw: str) -> dict:
        buttons = check_markup(parameters.get("reply_markup"))
        if (shown.raw, shown.buttons) == (raw, buttons):
            raise ApiError(
                "message is not modified: specified new message content and reply markup are exactly "
                "the same as a current content and reply markup of the message"
            )
        shown.text, shown.raw, shown.buttons = text, raw, buttons
        where = self._where(int(parameters["chat_id"]))
        return {"message_id": shown.id, "date": int(time.time()), "from": BOT} | where

    async def _api_deleteMessage(self, parameters: dict) -> bool:
        if self.chats.get(int(parameters["chat_id"]), {}).pop(int(parameters["message_id"]), None) is None:
            raise ApiError("message to delete not found")
        return True

    async def _api_answerCallbackQuery(self, parameters: dict) -> bool:
        callback_id = parameters["callback_query_id"]
        if callback_id in self.answers or not callback_id.isdigit() or int(callback_id) > self._last_callback:
            raise ApiError("query is too old and response timeout expired or query ID is invalid")
        text = parameters.get("text", "")
        if len(text) > 200:
            raise ApiError("MESSAGE_TOO_LONG")
        self.answers[callback_id] = {"text": text, "show_alert": parameters.get("show_alert") == "true"}
        return True

    async def _api_getFile(self, parameters: dict) -> dict:
        file_id = parameters["file_id"]
        file = self.files.get(file_id)
        if file is None:
            raise ApiError("wrong file_id or the file is temporarily unavailable")
        if file.size > MAX_FILE:
            raise ApiError("file is too big")
        info = {"file_id": file_id, "file_unique_id": f"unique-{file_id}", "file_size": file.size}
        return info | {"file_path": file_id}

    # Control endpoints of the standalone server

    @staticmethod
    def _control(action: Callable[[dict], dict]) -> Callable:
        async def handler(request: web.Request) -> web.Response:
            try:
                return web.json_response(action(await request.json()))
            except (LookupError, TypeError, ValueError, AssertionError) as error:
                return web.json_response({"error": f"{type(error).__name__}: {error}"}, status=400)

        return handler

    async def _control_files(self, request: web.Request) -> web.Response:
        file_id = self.add_file(await request.read(), request.query.get("name", "file"))
        return web.json_response({"file_id": file_id})

    def _control_message(self, body: dict) -> dict:
        return {"message_id": self.say(body.pop("user_id"), body.pop("text", None), **body)}

    def _control_album(self, body: dict) -> dict:
        return {"message_ids": self.send_album(body["user_id"], body["attachments"], body.get("caption"))}

    def _control_edit(self, body: dict) -> dict:
        self.edit(body.pop("user_id"), body.pop("message_id"), body.pop("text", None), **body)
        return {}

    def _control_press(self, body: dict) -> dict:
        return {"callback_id": self.press(body["user_id"], body["button"], body.get("message_id"))}

    def _control_deletion(self, body: dict) -> dict:
        self.delete(body["user_id"], body["message_id"])
        return {}

    async def _control_chat(self, request: web.Request) -> web.Response:
        messages = self.chat(int(request.match_info["user_id"]))
        return web.json_response([message.as_json() for message in messages])

    async def _control_answer(self, request: web.Request) -> web.Response:
        return web.json_response(self.answers.get(request.match_info["callback_id"]))


async def main() -> None:
    parser = argparse.ArgumentParser(description="Imitation of the Telegram Bot API")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--token", help="refuse every other token")
    arguments = parser.parse_args()
    telegram = FakeTelegram(arguments.token)
    await telegram.start(arguments.host, arguments.port)
    print(f"Fake Telegram listens on {telegram.url}", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
