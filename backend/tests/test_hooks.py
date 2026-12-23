import asyncio
import json
import os
import re
import time
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update

from app.articles import service as articles
from app.articles.models import BlockKind, Draft, MediaState, Status
from app.articles.service import DraftError
from app.hooks import router
from app.hooks import service as hooks
from app.hooks.service import HookError, Placed, Upload, split_content
from app.main import create_app

JPG = ("photo.jpg", b"jpeg bytes", "image/jpeg")
MP4 = ("clip.mp4", b"mp4 bytes", "video/mp4")


@pytest.fixture
async def api(sessions, settings):
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://test") as client,
    ):
        yield client


async def make_hook(sessions, name="Бот новин") -> str:
    async with sessions() as session:
        _, url = await hooks.create_webhook(session, name, None)
        await session.commit()
    return urlsplit(url).path


@pytest.fixture
async def path(sessions) -> str:
    return await make_hook(sessions)


async def only_draft(sessions) -> Draft:
    async with sessions() as session:
        return (await session.scalars(select(Draft))).one()


async def assert_nothing_left(sessions, settings) -> None:
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Draft)) == 0
    assert list(settings.media_dir.iterdir()) == []


async def test_health(api):
    response = await api.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


async def test_health_without_database(settings):
    app = create_app(settings.model_copy(update={"postgres_port": 1}))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://test") as client,
    ):
        assert (await client.get("/health")).status_code == 503


# What is accepted


async def test_json(api, sessions, path):
    response = await api.post(
        path + "?wait=true",
        json={
            "username": " Бот  новин ",
            "category": "Поради",
            "content": "# Нова стаття\r\n\r\nПерший абзац.",
            "avatar_url": "https://example.com/a.png",
            "embeds": [],
            "tts": False,
        },
    )
    draft = await only_draft(sessions)
    assert response.status_code == 202
    assert response.json() == {
        "id": draft.id,
        "status": "review",
        "title": "Нова стаття",
        "ignored": ["avatar_url", "embeds", "tts"],
    }
    assert draft.status is Status.REVIEW
    assert (draft.byline, draft.category, draft.author_id) == ("Бот новин", "Поради", None)
    assert draft.webhook.last_used_at and draft.card_due_at
    assert [block.text for block in draft.blocks] == ["# Нова стаття\n\nПерший абзац."]


async def test_title_becomes_first_block(api, sessions, path):
    response = await api.post(path, json={"title": "Заголовок", "content": "Текст"})
    assert response.json()["title"] == "Заголовок"
    draft = await only_draft(sessions)
    assert [block.text for block in draft.blocks] == ["Заголовок", "Текст"]
    assert (draft.byline, draft.category) == (None, "Новини")


async def test_title_is_plain_text(api, path):
    title = "> 120 °C *на* маточині: [що] робити_"
    response = await api.post(path, json={"title": title, "content": "Текст"})
    assert response.json()["title"] == title


async def test_multipart_places_files_inside_the_text(api, sessions, settings, path):
    content = "Заголовок\n\nДо фото.\n\n![Маточина](attachment://photo.jpg)\n\nПісля фото."
    response = await api.post(
        path,
        data={"payload_json": json.dumps({"content": content, "username": "Бот", "flags": 4})},
        files={"files[0]": MP4, "files[1]": JPG},
    )
    assert response.status_code == 202, response.text
    assert response.json()["ignored"] == ["flags"]
    draft = await only_draft(sessions)
    assert [(b.kind, b.text, b.source_path, b.file_name, b.media_state) for b in draft.blocks] == [
        (BlockKind.TEXT, "Заголовок\n\nДо фото.", None, None, None),
        (BlockKind.PHOTO, "Маточина", f"{draft.id}/in-2", "photo.jpg", MediaState.PENDING),
        (BlockKind.TEXT, "Після фото.", None, None, None),
        (BlockKind.VIDEO, "", f"{draft.id}/in-1", "clip.mp4", MediaState.PENDING),
    ]
    assert (settings.media_dir / f"{draft.id}/in-1").read_bytes() == b"mp4 bytes"
    assert (settings.media_dir / f"{draft.id}/in-2").read_bytes() == b"jpeg bytes"


async def test_plain_form_fields(api, sessions, path):
    response = await api.post(
        path, data={"title": "Заголовок", "username": "curl", "unknown": "1"}, files={"file": JPG}
    )
    assert response.status_code == 202, response.text
    assert response.json()["ignored"] == ["unknown"]
    draft = await only_draft(sessions)
    assert [block.kind for block in draft.blocks] == [BlockKind.TEXT, BlockKind.PHOTO]


@pytest.mark.parametrize(
    "name", ["../../evil.jpg", "/etc/cron.d/evil.jpg", r"C:\temp\evil.jpg", "ev\x01il.jpg"]
)
async def test_client_file_name_is_never_a_path(api, sessions, settings, tmp_path, path, name):
    before = {file for file in tmp_path.rglob("*")}
    body = (
        '--x\r\nContent-Disposition: form-data; name="content"\r\n\r\nТекст\r\n'
        f'--x\r\nContent-Disposition: form-data; name="f"; filename="{name}"\r\n\r\ndata\r\n--x--\r\n'
    )
    response = await api.post(
        path, content=body.encode(), headers={"content-type": "multipart/form-data; boundary=x"}
    )
    assert response.status_code == 202, response.text
    draft = await only_draft(sessions)
    assert draft.blocks[1].file_name == "evil.jpg"
    folder = settings.media_dir / str(draft.id)
    assert {file for file in tmp_path.rglob("*")} - before == {folder, folder / "in-1"}


# What is refused


async def test_wrong_addresses_look_the_same(api, sessions, path):
    revoked = await make_hook(sessions, "Старий")
    async with sessions() as session:
        old = next(hook for hook in await hooks.list_active(session) if hook.name == "Старий")
        await hooks.revoke(session, old.id)
        await session.commit()
    webhook_id, token = path.split("/")[-2:]
    addresses = [
        f"/api/webhooks/00000000-0000-4000-8000-000000000000/{token}",
        f"/api/webhooks/{webhook_id}/{token[:-1]}",
        f"/api/webhooks/{webhook_id}/не-той",
        f"/api/webhooks/not-an-id/{token}",
        f"/api/webhooks/{webhook_id}",
        revoked,
    ]
    for address in addresses:
        response = await api.post(address, json={"content": "Текст"})
        assert (response.status_code, response.json()) == (404, {"detail": router.NOT_FOUND}), address
    assert (await api.get(path)).status_code == 405


@pytest.mark.parametrize(
    ("body", "status", "words"),
    [
        ({}, 422, "content"),
        ({"content": "  \n "}, 422, "content"),
        ({"content": None, "embeds": [{"title": "Є"}]}, 422, "content"),
        ({"title": "Лише заголовок"}, 422, "content"),
        ({"content": 5}, 422, "content має бути рядком"),
        ({"content": "а" * 100_001}, 422, "100000"),
        ({"content": "Текст", "username": "а" * 81}, 422, "username"),
        ({"content": "Текст", "title": "а" * 121}, 422, "title"),
        ({"content": "Текст", "category": "а" * 61}, 422, "category"),
        ({"content": "Те\0кст"}, 422, "символи"),
        ({"content": "Текст \ud800"}, 422, "символи"),
        ({"content": "![](attachment://a.jpg)"}, 422, "a.jpg"),
        ([1], 422, "об'єктом"),
        (b"{", 400, "JSON"),
        (b"[" * 100_000, 400, "JSON"),
    ],
)
async def test_bad_json(api, sessions, settings, path, body, status, words):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    response = await api.post(path, content=data, headers={"content-type": "application/json"})
    assert response.status_code == status
    assert words in response.json()["detail"]
    await assert_nothing_left(sessions, settings)


async def test_ignored_names_are_safe_to_return(api, path):
    data = json.dumps({"content": "Текст", "\ud800": 1}).encode()
    response = await api.post(path, content=data, headers={"content-type": "application/json"})
    assert response.json()["ignored"] == ["?"]


async def test_other_content_types(api, path):
    assert (await api.post(path, data={"content": "Текст"})).status_code == 415
    assert (await api.post(path, content=b"text")).status_code == 415
    broken = await api.post(path, content=b"x", headers={"content-type": "multipart/form-data"})
    assert broken.status_code == 400


async def test_files_need_text(api, sessions, settings, path):
    for data in ({}, {"content": "![Підпис](attachment://photo.jpg)"}):
        response = await api.post(path, data=data, files={"file": JPG})
        assert response.status_code == 422
        assert "Додайте текст" in response.json()["detail"]
    await assert_nothing_left(sessions, settings)


@pytest.mark.parametrize(
    ("files", "status", "words"),
    [
        ([("a.pdf", b"1", "application/pdf")], 415, "a.pdf"),
        ([JPG, ("script.svg", b"<svg/>", "image/svg+xml")], 415, "script.svg"),
        ([("empty.jpg", b"", "image/jpeg")], 422, "empty.jpg"),
        ([JPG] * 21, 413, "20"),
        ([("big.jpg", b"1" * 11, "image/jpeg")], 413, "big.jpg"),
    ],
)
async def test_bad_files(api, sessions, settings, path, monkeypatch, files, status, words):
    monkeypatch.setattr(router, "MAX_FILE", 10)
    response = await api.post(path, data={"content": "Текст"}, files=[("file", file) for file in files])
    assert response.status_code == status
    assert words in response.json()["detail"]
    await assert_nothing_left(sessions, settings)


@pytest.mark.parametrize("content_type", ["application/json", "multipart/form-data; boundary=x"])
async def test_large_body_is_refused_early_and_while_reading(api, path, monkeypatch, content_type):
    headers = {"content-type": content_type}
    declared = await api.post(path, content=b"", headers=headers | {"content-length": str(500 * router.MB)})
    assert declared.status_code == 413

    monkeypatch.setattr(router, "MAX_TOTAL", 0)
    monkeypatch.setattr(router, "MAX_TEXT", 1000)
    sent = 0

    async def endless():
        nonlocal sent
        yield b'--x\r\nContent-Disposition: form-data; name="f"; filename="a.jpg"\r\n\r\n'
        while True:
            sent += 100
            yield b"1" * 100

    assert (await api.post(path, content=endless(), headers=headers)).status_code == 413
    assert sent <= 1100


async def test_rate_limit(api, sessions, path):
    calls = [api.post(path, json={"content": f"Стаття {n}"}) for n in range(12)]
    responses = await asyncio.gather(*calls)
    assert sorted(response.status_code for response in responses) == [202] * 10 + [429] * 2
    refused = next(response for response in responses if response.status_code == 429)
    assert 1 <= int(refused.headers["retry-after"]) <= 60
    assert "за хвилину" in refused.json()["detail"]

    assert (await api.post(await make_hook(sessions), json={"content": "Інший"})).status_code == 202
    async with sessions() as session:
        await session.execute(update(Draft).values(created_at=Draft.created_at - timedelta(minutes=1)))
        await session.commit()
    assert (await api.post(path, json={"content": "Знову"})).status_code == 202


async def test_refused_posts_count_towards_the_limit(api, sessions, path, monkeypatch):
    assert (await api.post(path, json={"content": "Стаття"})).status_code == 202
    for _ in range(9):
        assert (await api.post(path, json={"content": ""})).status_code == 422
    for _ in range(2):
        refused = await api.post(path, json={"content": "Стаття"})
        assert refused.status_code == 429
        assert 1 <= int(refused.headers["retry-after"]) <= 60
    assert (await api.post(await make_hook(sessions), json={"content": "Інший"})).status_code == 202
    later = articles.now() + timedelta(minutes=1)
    monkeypatch.setattr(articles, "now", lambda: later)
    assert (await api.post(path, json={"content": "Знову"})).status_code == 202


FORM = {"content-type": "multipart/form-data; boundary=x"}


class SlowBody:
    """A form with a file whose end does not arrive until `finish` is set."""

    def __init__(self):
        self.started, self.finish = asyncio.Event(), asyncio.Event()

    async def __aiter__(self):
        self.started.set()
        yield '--x\r\nContent-Disposition: form-data; name="content"\r\n\r\nСтаття\r\n'.encode()
        yield b'--x\r\nContent-Disposition: form-data; name="f"; filename="a.jpg"\r\n\r\n'
        yield b"1" * 2 * router.MB
        await self.finish.wait()
        yield b"\r\n--x--\r\n"


def open_temporary_files() -> int:
    links = (f"/proc/self/fd/{name}" for name in os.listdir("/proc/self/fd"))
    return sum("(deleted)" in os.readlink(link) for link in links if os.path.lexists(link))


async def test_two_uploads_at_a_time(api, sessions, path, monkeypatch):
    monkeypatch.setattr(router, "TURN_TIMEOUT", 0.1)
    bodies = [SlowBody() for _ in range(3)]
    running = [asyncio.create_task(api.post(path, content=body, headers=FORM)) for body in bodies[:2]]
    for body in bodies[:2]:
        await body.started.wait()
    third = await api.post(path, content=bodies[2], headers=FORM)
    assert third.status_code == 429 and "2 дописи" in third.json()["detail"]
    assert third.headers["retry-after"] and not bodies[2].started.is_set()
    assert (await api.post(await make_hook(sessions), json={"content": "Інший"})).status_code == 202

    monkeypatch.setattr(router, "TURN_TIMEOUT", 5)
    waiting = asyncio.create_task(api.post(path, json={"content": "Зачекає своєї черги"}))
    for body in bodies:
        body.finish.set()
    responses = [await task for task in (*running, waiting)]
    assert [response.status_code for response in responses] == [202, 202, 202]


async def test_body_that_never_ends(api, sessions, settings, path, monkeypatch):
    monkeypatch.setattr(router, "READ_TIMEOUT", 0.2)
    before = open_temporary_files()
    for _ in range(3):  # more than the number of turns: each one is given back
        response = await api.post(path, content=SlowBody(), headers=FORM)
        assert response.status_code == 408 and "не прийнято" in response.json()["detail"]
    assert open_temporary_files() == before
    await assert_nothing_left(sessions, settings)
    assert (await api.post(path, json={"content": "Стаття"})).status_code == 202


async def test_no_space_for_more_files(api, sessions, settings, path):
    request = {"data": {"content": "Стаття"}, "files": {"file": JPG}}
    assert (await api.post(path, **request)).status_code == 202
    draft = await only_draft(sessions)
    old = settings.media_dir / f"{draft.id}/old.mp4"
    old.touch()
    # One byte is missing, which is known only after the files have arrived.
    os.truncate(old, articles.MAX_STORED - 2 * len(JPG[1]) + 1)
    response = await api.post(path, **request)
    assert response.status_code == 422 and "до 1 ГБ" in response.json()["detail"]
    os.truncate(old, articles.MAX_STORED)
    body = SlowBody()
    response = await api.post(path, content=body, headers=FORM)
    assert response.status_code == 422 and "до 1 ГБ" in response.json()["detail"]
    assert not body.started.is_set()
    assert len(list(settings.media_dir.iterdir())) == 1
    assert (await api.post(path, json={"content": "Без файлів"})).status_code == 202


async def test_failure_leaves_no_files_and_no_draft(api, sessions, settings, path, monkeypatch):
    async def broken_submit(session, draft, actor=None):
        assert (settings.media_dir / str(draft.id) / "in-1").exists()
        raise error

    monkeypatch.setattr(articles, "submit", broken_submit)
    request = {"data": {"content": "Текст"}, "files": {"file": JPG}}
    error = DraftError("Відмова")
    response = await api.post(path, **request)
    assert (response.status_code, response.json()) == (422, {"detail": "Відмова"})
    await assert_nothing_left(sessions, settings)

    error = RuntimeError("диск")
    with pytest.raises(RuntimeError, match="диск"):
        await api.post(path, **request)
    await assert_nothing_left(sessions, settings)


# Parts


async def test_webhook_names_and_revoking(sessions):
    async with sessions() as session:
        for name in ("  ", "а" * 81):
            with pytest.raises(HookError):
                await hooks.create_webhook(session, name, None)
        webhook, url = await hooks.create_webhook(session, "  Мій   бот ", None)
        token = url.rpartition("/")[2]
        assert webhook.name == "Мій бот"
        assert url == f"http://localhost:8000/api/webhooks/{webhook.id}/{token}"
        assert token not in webhook.token_hash and len(webhook.token_hash) == 64
        assert await hooks.list_active(session) == [webhook]
        await hooks.revoke(session, webhook.id)
        assert await hooks.list_active(session) == []
        with pytest.raises(HookError):
            await hooks.revoke(session, webhook.id)


# Runs of every length: each one looks for its pair and does not find it.
BACKTICKS = " ".join("`" * length for length in range(1, 440))


def split(content: str, *names: str) -> list[str | tuple[str, str]]:
    uploads = [Upload(name, BlockKind.PHOTO, None) for name in names]
    parts = split_content(content, uploads)
    return [(part.upload.name, part.caption) if isinstance(part, Placed) else part for part in parts]


@pytest.mark.parametrize(
    ("content", "names", "expected"),
    [
        ("А ![x](attachment://1.jpg) Б", ["1.jpg"], ["А", ("1.jpg", "x"), " Б"]),
        ("![](attachment://1.jpg)\n \nТекст", ["1.jpg"], [("1.jpg", ""), "Текст"]),
        ("Текст", ["1.jpg", "2.jpg"], ["Текст", ("1.jpg", ""), ("2.jpg", "")]),
        ("![](attachment://a_b.jpg)![](attachment://a%20b.jpg)", ["a b.jpg"] * 2, [("a b.jpg", "")] * 2),
        ("![](<attachment://a b.jpg>)", ["a b.jpg"], [("a b.jpg", "")]),
        ('![Вид [1]\\*](attachment://1_(2).jpg "t")', ["1 (2).jpg"], [("1 (2).jpg", "Вид [1]*")]),
        ("![](attachment://йод.jpg)", ["и\u0306од.jpg"], [("и\u0306од.jpg", "")]),
        ("```\n![](attachment://1.jpg)\n```", [], ["```\n![](attachment://1.jpg)\n```"]),
        ("~~~md\n![](attachment://1.jpg)", [], ["~~~md\n![](attachment://1.jpg)"]),
        ("`![](attachment://1.jpg)`", [], ["`![](attachment://1.jpg)`"]),
        ("\\![](attachment://1.jpg)", [], ["\\![](attachment://1.jpg)"]),
        ("```\nкод\n```\n![](attachment://1.jpg)", ["1.jpg"], ["```\nкод\n```", ("1.jpg", "")]),
        ("5` і\n\n![](attachment://1.jpg) `", ["1.jpg"], ["5` і", ("1.jpg", ""), " `"]),
    ],
)
def test_split_content(content, names, expected):
    assert split(content, *names) == expected


def test_split_content_refuses_unknown_and_repeated_files():
    with pytest.raises(HookError, match="фото 1.jpg.*не надіслано"):
        split("![](attachment://%D1%84%D0%BE%D1%82%D0%BE%201.jpg)", "2.jpg")
    with pytest.raises(HookError, match="більше разів"):
        split("![](attachment://1.jpg) ![](attachment://1.jpg)", "1.jpg")


@pytest.mark.parametrize(
    "piece", ["![", "![[", "![](attachment://", "`", "` ``", "```\n", "\n>", "![a](", "\\", BACKTICKS]
)
def test_split_content_is_fast_on_hostile_text(piece):
    text = piece * (100_000 // len(piece))
    start = time.perf_counter()
    split(text)
    assert time.perf_counter() - start < 0.5


async def test_token_is_not_in_the_server_log(path, tmp_path):
    """Runs the command of the container and calls the address in every way that reaches the log."""
    server = await asyncio.create_subprocess_exec(
        "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "0",
        env=os.environ | {"MEDIA_DIR": str(tmp_path)},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )  # fmt: skip
    log = ""
    try:
        async with asyncio.timeout(20):
            while not (port := re.search(r"running on http://127\.0\.0\.1:(\d+)", log)):
                log += (await server.stdout.readline()).decode()

        webhook_id, token = path.split("/")[-2:]
        encoded = "".join(f"%{ord(char):02X}" for char in token)
        body = '{"content": "Заголовок"}'.encode()
        post = f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
        upgrade = (
            "Connection: Upgrade\r\nUpgrade: websocket\r\n"
            "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==\r\n"
        )
        for method, address, headers, data, status in (
            ("POST", path, post, body, 202),
            ("POST", f"{path}?wait=true", post, body, 202),
            ("POST", f"/%61pi/webhooks%2F{webhook_id}/{encoded}", post, body, 202),
            ("POST", f"/api/webhooks/{token}", post, body, 404),
            ("GET", path, "", b"", 405),
            ("GET", path, upgrade, b"", 403),
        ):
            reader, writer = await asyncio.open_connection("127.0.0.1", int(port[1]))
            writer.write(f"{method} {address} HTTP/1.1\r\nHost: test\r\n{headers}\r\n".encode() + data)
            assert f" {status} " in (await reader.readline()).decode(), address
            writer.close()
    finally:
        server.terminate()
        log += (await server.communicate())[0].decode()
    print(log)
    assert token not in log and encoded not in log
    assert log.count(f"/api/webhooks/{webhook_id}/***") == 5
    assert log.count("202 Accepted") == 3
