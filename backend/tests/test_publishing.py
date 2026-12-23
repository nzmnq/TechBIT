import asyncio
import html
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import yaml

from app.articles import assemble, publishing, service
from app.articles.models import BlockKind, MediaState, Status
from app.articles.publishing import LocalSite, make_publisher, page_url, publish_draft, withdraw_draft
from app.articles.service import DraftError
from app.articles.types import Article, Package, SiteFile
from app.users.models import Role, User

TITLE = "Нагрів маточини"
SLUG = "nahriv-matochyny"
TEXT = (
    "Датчик на осі помітив нагрів маточини за двадцять хвилин до того, як водій відчув запах. "
    "Розповідаємо, що сталося на трасі та що показали виміри після зупинки."
)


@pytest.fixture(autouse=True)
def fixed_slug(monkeypatch):
    """The rules of transliteration are tested elsewhere."""
    monkeypatch.setattr(publishing, "slugify", lambda title: SLUG)


@pytest.fixture
async def admin(sessions) -> User:
    async with sessions() as session:
        user = User(name="Адмін", role=Role.ADMIN, telegram_id=1)
        session.add(user)
        await session.commit()
    return user


@pytest.fixture
def new_draft(sessions, settings, admin):
    """Creates an approved draft with converted media, ready for the worker."""

    async def create(photos: int = 0, videos: int = 0) -> int:
        async with sessions() as session:
            draft = await service.create(session, author=await session.merge(admin))
            await service.set_title(session, draft, TITLE, admin)
            service.add_text(draft, TEXT)
            for kind, suffix, amount in ((BlockKind.PHOTO, "webp", photos), (BlockKind.VIDEO, "mp4", videos)):
                for _ in range(amount):
                    block = service.add_media(draft, kind, caption="Маточина після зупинки")
                    await session.flush()
                    block.file_path = f"{draft.id}/{block.id}.{suffix}"
                    block.width, block.height, block.media_state = 1280, 720, MediaState.READY
                    path = settings.media_dir / block.file_path
                    path.parent.mkdir(exist_ok=True)
                    path.write_text(f"{kind} {block.id}")
                    if kind is BlockKind.VIDEO:
                        block.poster_path = f"{draft.id}/{block.id}-poster.webp"
                        (settings.media_dir / block.poster_path).write_text(f"poster {block.id}")
            await service.approve(session, draft, admin)
            await session.commit()
            return draft.id

    return create


async def load(sessions, draft_id: int):
    async with sessions() as session:
        return await service.get(session, draft_id)


def site_files(settings) -> dict[str, str]:
    return {
        str(path.relative_to(root)): path.read_text()
        for root in (settings.site_articles_dir, settings.site_media_dir)
        for path in root.rglob("*")
        if path.is_file()
    }


# The folders of the site


@pytest.fixture
def site(settings) -> LocalSite:
    return make_publisher(settings)


def package(tmp_path, slug: str, *names: str, markdown: str = "text") -> Package:
    for name in names:
        (tmp_path / name).write_text(f"new {name}")
        (tmp_path / name).chmod(0o600)
    return Package(slug, markdown, tuple(SiteFile(name, tmp_path / name) for name in names))


async def test_site_replaces_an_article_with_its_media(site, settings, tmp_path):
    assert not await site.taken("one")
    await site.publish(package(tmp_path, "one", "a.webp", "b.webp"))
    await site.publish(package(tmp_path, "one-2", "a.webp"))
    assert await site.taken("one")
    article, folder = settings.site_articles_dir / "one.md", settings.site_media_dir / "one"
    modes = [path.stat().st_mode & 0o777 for path in (article, folder, folder / "a.webp")]
    assert modes == [0o644, 0o755, 0o644]

    (folder / ".c.webp.tmp").write_text("left by a crash")
    await site.publish(package(tmp_path, "one", "b.webp", "d.webp", markdown="changed"))
    assert site_files(settings) == {
        "one.md": "changed",
        "one/b.webp": "new b.webp",
        "one/d.webp": "new d.webp",
        "one-2.md": "text",
        "one-2/a.webp": "new a.webp",
    }
    await site.publish(package(tmp_path, "one"))
    assert not folder.exists()

    await site.remove("one")
    await site.remove("one")
    assert sorted(site_files(settings)) == ["one-2.md", "one-2/a.webp"]


async def test_failed_copy_does_not_touch_the_article(site, settings, tmp_path):
    await site.publish(package(tmp_path, "one", "a.webp"))
    broken = Package("one", "changed", (SiteFile("b.webp", tmp_path / "absent.webp"),))
    with pytest.raises(FileNotFoundError):
        await site.publish(broken)
    assert site_files(settings) == {"one.md": "text", "one/a.webp": "new a.webp"}


async def test_handwritten_article_is_never_touched(site, settings, tmp_path):
    (settings.site_articles_dir / "one.mdx").write_text("by hand")
    (settings.site_media_dir / "one").mkdir()
    (settings.site_media_dir / "one" / "photo.webp").write_text("by hand")
    before = site_files(settings)
    assert await site.taken("one")
    with pytest.raises(publishing.PublishError):
        await site.publish(package(tmp_path, "one", "a.webp"))
    await site.remove("one")
    assert site_files(settings) == before


@pytest.mark.parametrize("slug", ["", "../one", "One", "one/two", "one.md", "-one", "a--b", "one\n", "ось"])
async def test_unsafe_address_is_refused(site, settings, tmp_path, slug):
    for action in (site.taken(slug), site.remove(slug), site.publish(Package(slug, "text"))):
        with pytest.raises(ValueError):
            await action
    assert site_files(settings) == {}


def test_not_configured(settings):
    assert make_publisher(settings.model_copy(update={"site_media_dir": None})) is None
    assert page_url(settings, "one") == "http://localhost:3000/statti/one/"


# Publishing


async def test_first_publish(sessions, settings, site, new_draft):
    draft_id = await new_draft(photos=1, videos=1)
    await publish_draft(sessions, site, settings, draft_id)

    draft = await load(sessions, draft_id)
    today = datetime.now(settings.tz).date()
    assert (draft.status, draft.error) == (Status.PUBLISHED, None)
    assert (draft.slug, draft.published_on) == (SLUG, today)
    _, photo, video = (block.id for block in draft.blocks)
    files = site_files(settings)
    text = files.pop(f"{SLUG}.md")
    assert files == {
        f"{SLUG}/photo-{photo}.webp": f"photo {photo}",
        f"{SLUG}/video-{video}.mp4": f"video {video}",
        f"{SLUG}/video-{video}-poster.webp": f"poster {video}",
    }
    front, body = text.removeprefix("---\n").split("\n---\n", 1)
    front = yaml.safe_load(front)
    assert front["title"] == TITLE
    assert str(front["datePublished"]) == str(front["dateModified"]) == today.isoformat()
    for name in (f"photo-{photo}.webp", f"video-{video}.mp4"):
        assert f"/media/articles/{SLUG}/{name}" in body
        assert f"/media/articles/{SLUG}/{name}" in front["media"]

    # A second call has nothing to do.
    (settings.site_articles_dir / f"{SLUG}.md").unlink()
    await publish_draft(sessions, site, settings, draft_id)
    await publish_draft(sessions, site, settings, 999)
    assert f"{SLUG}.md" not in site_files(settings)


async def test_republish_keeps_address_and_date(sessions, settings, site, new_draft, admin):
    draft_id = await new_draft(photos=2)
    await publish_draft(sessions, site, settings, draft_id)
    first_day = date(2026, 1, 15)
    async with sessions() as session:
        draft = await service.get(session, draft_id)
        draft.published_on = first_day
        await service.reopen(session, draft, admin)
        await service.set_title(session, draft, "Зовсім інший заголовок", admin)
        await service.remove_last(session, draft, admin)
        await service.approve(session, draft, admin)
        await session.commit()
        photo = draft.blocks[-1].id
    await publish_draft(sessions, site, settings, draft_id)

    draft = await load(sessions, draft_id)
    assert (draft.status, draft.slug, draft.published_on) == (Status.PUBLISHED, SLUG, first_day)
    files = site_files(settings)
    assert sorted(files) == [f"{SLUG}.md", f"{SLUG}/photo-{photo}.webp"]
    assert first_day.isoformat() in files[f"{SLUG}.md"]
    assert datetime.now(settings.tz).date().isoformat() in files[f"{SLUG}.md"]


async def test_taken_addresses_get_a_number(sessions, settings, site, new_draft):
    (settings.site_articles_dir / f"{SLUG}.mdx").write_text("by hand")
    first, second = await new_draft(), await new_draft()
    async with sessions() as session:
        # Reserved by a draft that is not on the site now.
        (await service.get(session, first)).slug = f"{SLUG}-2"
        await session.commit()
    await publish_draft(sessions, site, settings, second)
    assert (await load(sessions, second)).slug == f"{SLUG}-3"
    assert site_files(settings)[f"{SLUG}.mdx"] == "by hand"


@pytest.mark.parametrize(("slugified", "slug"), [("", "stattia-1"), ("a" * 89 + "-" + "b" * 60, "a" * 89)])
async def test_empty_and_long_addresses(sessions, settings, site, new_draft, monkeypatch, slugified, slug):
    monkeypatch.setattr(publishing, "slugify", lambda title: slugified)
    await publish_draft(sessions, site, settings, await new_draft())
    assert (await load(sessions, 1)).slug == slug


class Crash(BaseException):
    """Like a killed process: no handler of ordinary errors sees it."""


@pytest.mark.parametrize("stage", ["before files", "after files"])
async def test_continues_after_a_crash(sessions, settings, site, new_draft, monkeypatch, stage):
    draft_id = await new_draft(photos=1)
    real_publish = site.publish

    async def crash(package):
        # The address is already in the database when the first file is written.
        assert (await load(sessions, draft_id)).slug == package.slug
        if stage == "after files":
            await real_publish(package)
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(site, "publish", crash)
        with pytest.raises(Crash):
            await publish_draft(sessions, site, settings, draft_id)
    assert (await load(sessions, draft_id)).status is Status.PUBLISHING

    await publish_draft(sessions, site, settings, draft_id)
    draft = await load(sessions, draft_id)
    assert (draft.status, draft.slug) == (Status.PUBLISHED, SLUG)
    assert len(site_files(settings)) == 2


async def test_failures_are_recorded(sessions, settings, site, new_draft, monkeypatch, caplog):
    async def error_of(publisher) -> str:
        draft_id = await new_draft()
        await publish_draft(sessions, publisher, settings, draft_id)
        draft = await load(sessions, draft_id)
        assert draft.status is Status.FAILED
        return draft.error

    assert "не налаштовано" in await error_of(None)

    async def broken(package):
        raise OSError("disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(site, "publish", broken)
        reason = await error_of(site)
    assert reason and "disk" not in reason
    assert "disk is full" in caplog.text

    problems = Article("", "", "", "", 0, 1, 0, 0, problems=["Немає заголовка.", "Немає тексту."])
    monkeypatch.setattr(assemble, "compose", lambda *args, **options: problems)
    assert await error_of(site) == "Немає заголовка.\nНемає тексту."
    assert site_files(settings) == {}


# Checking the page


@pytest.fixture
def web(monkeypatch):
    """A small site. `answers` are (status, text) pairs; the last one repeats."""
    state = SimpleNamespace(answers=[(200, "")], paths=[], url="")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state.paths.append(self.path)
            status, text = state.answers.pop(0) if len(state.answers) > 1 else state.answers[0]
            if status == 0:
                self.close_connection = True
                return
            body = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    monkeypatch.setattr(publishing, "PAGE_DEADLINE", 1.0)
    monkeypatch.setattr(publishing, "PAGE_INTERVAL", 0.02)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    state.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield state
    server.shutdown()
    server.server_close()


async def test_waits_until_the_page_opens(sessions, settings, site, new_draft, web, monkeypatch):
    title = "Маточина & «гаряче» колесо: 5 < 7"
    draft_id = await new_draft()
    async with sessions() as session:
        (await service.get(session, draft_id)).title = title
        await session.commit()
    page = f"<h1>{html.escape(title)}</h1>"
    web.answers = [(0, ""), (404, page), (500, ""), (200, "<h1>Статті</h1>"), (200, page)]
    settings.site_check_url = web.url
    await publish_draft(sessions, site, settings, draft_id)
    draft = await load(sessions, draft_id)
    assert (draft.status, draft.error) == (Status.PUBLISHED, None)
    assert web.paths == [f"/statti/{SLUG}/"] * 5


@pytest.mark.parametrize(
    ("answer", "reason"), [((500, ""), "500"), ((200, "інша"), "заголовка"), (None, "не відповідає")]
)
async def test_page_that_does_not_open_is_a_failure(
    sessions, settings, site, new_draft, web, monkeypatch, answer, reason
):
    monkeypatch.setattr(publishing, "PAGE_DEADLINE", 0.3)
    settings.site_check_url = web.url if answer else "http://127.0.0.1:9"
    web.answers = [answer]
    draft_id = await new_draft()
    await publish_draft(sessions, site, settings, draft_id)
    draft = await load(sessions, draft_id)
    assert draft.status is Status.FAILED
    assert reason in draft.error


async def test_database_is_free_while_the_page_loads(sessions, settings, site, new_draft, web):
    settings.site_check_url = web.url
    web.answers = [(200, "ще ні")]
    draft_id = await new_draft()
    task = asyncio.create_task(publish_draft(sessions, site, settings, draft_id))
    while not web.paths:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    async with asyncio.timeout(0.5), sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        assert draft.slug == SLUG
    web.answers = [(200, TITLE)]
    await task
    assert (await load(sessions, draft_id)).status is Status.PUBLISHED


# Withdrawing


async def test_withdraw(sessions, settings, site, new_draft, admin, monkeypatch):
    draft_id = await new_draft(photos=1)
    with pytest.raises(DraftError):
        await withdraw_draft(sessions, site, draft_id, admin.id)  # not on the site yet
    await publish_draft(sessions, site, settings, draft_id)
    published = site_files(settings)

    async with sessions() as session:
        author = User(name="Автор", role=Role.AUTHOR, telegram_id=2)
        session.add(author)
        await session.commit()

    async def broken(slug):
        raise OSError("read-only")

    with monkeypatch.context() as patch:
        for publisher, actor_id in ((site, author.id), (site, 999), (None, admin.id)):
            with pytest.raises(DraftError):
                await withdraw_draft(sessions, publisher, draft_id, actor_id)
        patch.setattr(site, "remove", broken)
        with pytest.raises(DraftError, match="Не вдалося"):
            await withdraw_draft(sessions, site, draft_id, admin.id)
    assert site_files(settings) == published
    assert (await load(sessions, draft_id)).status is Status.PUBLISHED

    await withdraw_draft(sessions, site, draft_id, admin.id)
    draft = await load(sessions, draft_id)
    assert (draft.status, draft.slug) == (Status.COLLECTING, SLUG)
    assert site_files(settings) == {}


async def test_withdraw_a_failed_draft_that_never_reached_the_site(sessions, settings, new_draft, admin):
    draft_id = await new_draft()
    await publish_draft(sessions, None, settings, draft_id)
    await withdraw_draft(sessions, None, draft_id, admin.id)
    assert (await load(sessions, draft_id)).status is Status.COLLECTING
