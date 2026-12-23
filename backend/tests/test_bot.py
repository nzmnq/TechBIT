"""The real bot (dispatcher and worker) against an imitation of Telegram and a real database."""

import asyncio
import io
import os
import subprocess
from collections.abc import Callable

import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select

from app.articles import media, service
from app.articles.models import Draft, MediaState, Status
from app.hooks import service as hooks
from app.telegram import intake, worker
from app.telegram.__main__ import connect, make_bot, serve
from app.telegram.cards import Action, DraftButton
from app.telegram.handlers import create_dispatcher
from app.telegram.models import ChatState
from app.telegram.preview import split_text
from app.users.models import Role, User
from tests.fake_telegram import ApiError, FakeTelegram, ShownMessage

TOKEN = "100:TEST-TOKEN"
ADMIN, SECOND_ADMIN, AUTHOR, STRANGER = 11, 12, 21, 31
TITLE = "Як ми перевірили датчики на трасі"
TEXT = (
    "Минулого тижня ми проїхали двісті кілометрів із датчиками на причепі й записали температуру коліс. "
    "Прилад жодного разу не втратив зв'язку, а дані збіглися з ручним пірометром."
)
ARTICLE = f"{TITLE}\n\n{TEXT}"
OWN_BUTTONS = ["Надіслати на перевірку", "Заголовок", "Прибрати останнє", "Видалити"]


async def eventually[T](check: Callable[[], T]) -> T:
    """Waits until the check gives something true and returns it."""
    async with asyncio.timeout(15):
        while not (result := check()):  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        return result


class Chat:
    """One person's phone."""

    def __init__(self, telegram: FakeTelegram, user_id: int):
        self.telegram = telegram
        self.user_id = user_id

    def say(self, text: str | None = None, **extra) -> int:
        return self.telegram.say(self.user_id, text, **extra)

    async def sees(self, *parts: str, buttons: list[str] | None = None) -> ShownMessage:
        """Waits for a message of the bot with all these parts and, if given, exactly these buttons."""

        def find() -> ShownMessage | None:
            for message in reversed(self.telegram.from_bot(self.user_id)):
                if all(part in message.text for part in parts):
                    if buttons is None or message.labels == buttons:
                        return message
            return None

        try:
            return await eventually(find)
        except TimeoutError:
            shown = [(message.text, message.labels) for message in self.telegram.from_bot(self.user_id)]
            raise AssertionError(f"{parts} {buttons} not in {shown}") from None

    async def press(self, label: str, message_id: int | None = None) -> dict:
        callback_id = self.telegram.press(self.user_id, label, message_id)
        return await eventually(lambda: self.telegram.answers.get(callback_id))


class RunningBot:
    def __init__(self, sessions, settings):
        self.sessions = sessions
        self.settings = settings

    async def start(self) -> None:
        self.bot = make_bot(self.settings)
        self.dispatcher = create_dispatcher()
        async with asyncio.timeout(5):
            await connect(self.bot)
        self.task = asyncio.create_task(
            serve(self.bot, self.dispatcher, self.sessions, self.settings, handle_signals=False)
        )

    async def stop(self) -> None:
        await self.dispatcher.stop_polling()
        await self.task
        await self.bot.session.close()


@pytest.fixture
async def telegram():
    fake = FakeTelegram(TOKEN)
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture
async def running(telegram, sessions, settings, monkeypatch):
    monkeypatch.setattr(worker, "TICK", 0.02)
    monkeypatch.setattr(worker, "DOWNLOAD_PAUSES", (0.01, 0.01))
    monkeypatch.setattr(service, "CARD_DELAY", service.CARD_DELAY / 10)
    settings.telegram_api_url = telegram.url
    settings.telegram_bot_token = SecretStr(TOKEN)
    bot = RunningBot(sessions, settings)
    await bot.start()
    yield bot
    await bot.stop()


@pytest.fixture
async def people(telegram, sessions, running):
    """An administrator and an author who have already talked to the bot."""
    async with sessions() as session:
        session.add_all(
            [
                User(name="Адмін", role=Role.ADMIN, telegram_id=ADMIN),
                User(name="Автор", role=Role.AUTHOR, telegram_id=AUTHOR),
            ]
        )
        await session.commit()
    admin, author = Chat(telegram, ADMIN), Chat(telegram, AUTHOR)
    admin.say("/start", name="Адмін")
    author.say("/start", name="Автор")
    await admin.sees("/webhook")
    await author.sees("Надіслати на перевірку")
    return admin, author


@pytest.fixture(scope="session")
def photo() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (900, 600), "orange").save(buffer, "JPEG")
    return buffer.getvalue()


@pytest.fixture(scope="session")
def video(tmp_path_factory) -> bytes:
    path = tmp_path_factory.mktemp("video") / "clip.mp4"
    source = ["-f", "lavfi", "-i", "testsrc=duration=1:size=320x180:rate=10"]
    subprocess.run(["ffmpeg", "-v", "error", *source, "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


async def drafts(sessions) -> list[Draft]:
    async with sessions() as session:
        return list(await session.scalars(select(Draft).order_by(Draft.id)))


async def draft_when(sessions, check: Callable[[Draft], bool]) -> Draft:
    """The first draft, as soon as the check accepts it."""
    async with asyncio.timeout(15):
        while not (found := await drafts(sessions)) or not check(found[0]):  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        return found[0]


async def test_first_contact_without_admins(telegram, running, sessions):
    stranger = Chat(telegram, STRANGER)
    stranger.say("Добрий день", name="Ірина <b>")
    message = await stranger.sees(str(STRANGER))
    assert f"docker compose exec bot python -m app.cli admin {STRANGER}" in message.text
    assert "--author nazarii" in message.text
    async with sessions() as session:
        user = await session.scalar(select(User))
    assert (user.role, user.name) == (Role.PENDING, "Ірина <b>")
    assert not await drafts(sessions)
    assert [command["command"] for command in telegram.commands] == ["help", "webhook", "webhooks"]


async def test_access_request(telegram, people, sessions, photo):
    admin, _ = people
    stranger = Chat(telegram, STRANGER)
    file = {"type": "photo", "file_id": telegram.add_file(photo)}
    telegram.say(STRANGER, attachment=file, album="a", name="Олег & Ко", username="oleh")
    telegram.say(STRANGER, attachment=file, album="a")
    await stranger.sees("надіслано")
    request = await admin.sees("Олег & Ко", "@oleh", str(STRANGER), buttons=["Дозволити", "Відмовити"])
    stranger.say("Агов")
    await stranger.sees("чекає")
    assert len(telegram.from_bot(STRANGER)) == 2  # one answer for the whole album

    await admin.press("Дозволити")
    await stranger.sees("Доступ є")
    await admin.sees("доступ дозволено", buttons=[])
    # The second press, for example from another phone, changes nothing.
    data = next(p["reply_markup"] for m, p in telegram.calls if m == "sendMessage" and "@oleh" in p["text"])
    refuse = data.split('"callback_data":')[2].split('"')[1]
    callback_id = telegram.press_data(ADMIN, request.id, refuse)
    answer = await eventually(lambda: telegram.answers.get(callback_id))
    assert "доступ дозволено" in answer["text"] and not answer["show_alert"]

    stranger.say(ARTICLE)
    await stranger.sees(TITLE, buttons=OWN_BUTTONS)


async def test_refused_person_gets_silence(telegram, people):
    admin, _ = people
    stranger = Chat(telegram, STRANGER)
    stranger.say("Пустіть", name="Спам")
    await admin.sees("Спам")
    await admin.press("Відмовити")
    await stranger.sees("відмовив")
    before = len(telegram.from_bot(STRANGER))
    stranger.say("Ну пустіть")
    admin.say("Текст після нього")
    await admin.sees("Текст після нього")
    assert len(telegram.from_bot(STRANGER)) == before


async def test_admin_sees_requests_made_before_there_was_an_admin(telegram, running, sessions):
    first, second = Chat(telegram, STRANGER), Chat(telegram, ADMIN)
    first.say("Привіт", name="Перший")
    second.say("Привіт", name="Другий")
    await first.sees("app.cli")
    await second.sees("app.cli")
    async with sessions() as session:
        (await session.scalar(select(User).where(User.telegram_id == ADMIN))).role = Role.ADMIN
        await session.commit()
    second.say("/start")
    await second.sees("Запит на доступ", "Перший")


async def test_article_with_album_and_video(telegram, people, sessions, settings, photo, video):
    admin, _ = people
    admin.say(ARTICLE)
    telegram.send_album(
        ADMIN, [{"type": "photo", "file_id": telegram.add_file(photo)} for _ in range(3)], "Датчик на колесі"
    )
    admin.say(attachment={"type": "video", "file_id": telegram.add_file(video, "clip.mp4")})
    admin.say("Далі перевіримо взимку.")
    buttons = ["Опублікувати", "Заголовок", "Прибрати останнє", "Видалити"]
    card = await admin.sees(TITLE, "3 фото", "1 відео", "Команда TechBIT", buttons=buttons)
    assert "Ще обробляю" not in card.text
    # The card is always the last message and there is only one.
    assert telegram.chat(ADMIN)[-1].id == card.id
    assert sum("Чернетка №1" in message.text for message in telegram.from_bot(ADMIN)) == 1
    draft = (await drafts(sessions))[0]
    assert [block.kind for block in draft.blocks] == ["text", "photo", "photo", "photo", "video", "text"]
    assert draft.blocks[1].text == "Датчик на колесі"
    assert len({block.album for block in draft.blocks[1:4]}) == 1
    assert not list((settings.media_dir / "1").glob("in-*"))

    await admin.press("Опублікувати")
    page = await admin.sees("http://localhost:3000/statti/", buttons=["Зняти з сайту"])
    slug = page.text.rstrip("/").rsplit("/", 1)[-1]
    article = (settings.site_articles_dir / f"{slug}.md").read_text()
    assert TITLE in article and "Датчик на колесі" in article
    assert len(list((settings.site_media_dir / slug).iterdir())) == 5  # three photos, a video, its poster


async def test_author_needs_an_admin(telegram, people, sessions, photo):
    admin, author = people
    author.say(ARTICLE)
    author.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await author.sees(TITLE, "1 фото", buttons=OWN_BUTTONS)
    await author.press("Надіслати на перевірку")
    await author.sees("на перевірці", buttons=[])
    await admin.sees("Пропонує: Автор", buttons=["Опублікувати", "Переглянути", "Заголовок", "Відхилити"])

    await admin.press("Переглянути")
    await eventually(lambda: any(message.media == "photo" for message in telegram.from_bot(ADMIN)))
    shown = [m for m in telegram.from_bot(ADMIN) if m.media or m.text.startswith(TITLE)]
    assert [message.media for message in shown] == [None, "photo"]
    assert "двісті кілометрів" in shown[0].text

    await admin.press("Опублікувати")
    await author.sees("/statti/", buttons=[])
    await admin.sees("/statti/", buttons=["Зняти з сайту"])
    # The next message starts a new article.
    author.say("Інша стаття")
    await author.sees("Чернетка №2", "Інша стаття")


async def test_webhook_draft_reaches_admins(telegram, people, sessions, settings, photo):
    admin, author = people
    author.say("/webhook Чуже")
    await author.sees("лише адміністратор")
    admin.say("/webhook")
    await admin.sees("Додайте назву")
    admin.say("/webhook Бот <новин>")
    created = await admin.sees("Бот <новин>", "/api/webhooks/")
    assert "стороннім" in created.text

    folder = settings.media_dir / "1"
    async with sessions() as session:
        webhook = (await hooks.list_active(session))[0]
        draft = await service.create(session, webhook=webhook)
        service.add_text(draft, ARTICLE)
        service.add_media(draft, "photo", source_path=f"{draft.id}/in-1", file_name="a.jpg")
        folder.mkdir()
        (folder / "in-1").write_bytes(photo)
        await service.submit(session, draft)
        await session.commit()
    buttons = ["Опублікувати", "Переглянути", "Заголовок", "Відхилити"]
    await admin.sees("Пропонує: вебхук «Бот <новин>»", "1 фото", buttons=buttons)
    assert not (folder / "in-1").exists()
    assert not any("Чернетка" in message.text for message in telegram.from_bot(AUTHOR))
    await admin.press("Відхилити")
    await admin.sees("Чернетку №1 видалено.", buttons=[])
    assert not folder.exists()

    admin.say("/webhooks")
    await admin.sees("Активні", buttons=["Відкликати «Бот <новин>»"])
    await admin.press("Відкликати «Бот <новин>»")
    await admin.sees("Активних вебхуків немає", buttons=[])


async def test_title_change(telegram, people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.press("Заголовок")
    prompt = await admin.sees("новий заголовок", buttons=["Не змінювати"])
    await admin.press("Не змінювати", prompt.id)
    await admin.sees("лишається", buttons=[])
    await admin.press("Заголовок")
    admin.say("Д" * 130)
    await admin.sees("довший за 120", "Надішліть інший")
    admin.say("Двісті кілометрів\nз датчиками")
    await admin.sees("Двісті кілометрів з датчиками")
    draft = (await drafts(sessions))[0]
    assert draft.title == "Двісті кілометрів з датчиками"
    assert len(draft.blocks) == 1


async def test_edited_message_updates_its_block(telegram, people, sessions, photo):
    admin, _ = people
    first = admin.say(ARTICLE)
    picture = {"type": "photo", "file_id": telegram.add_file(photo)}
    second = admin.say(caption="Старий підпис", attachment=picture)
    await admin.sees(TITLE, "1 фото")
    telegram.edit(ADMIN, first, ARTICLE.replace("на трасі", "в горах"))
    await admin.sees("Як ми перевірили датчики в горах")
    telegram.edit(ADMIN, second, caption="Новий *підпис*", attachment=picture)
    draft = await draft_when(sessions, lambda draft: draft.blocks[1].text == "Новий *підпис*")
    assert [block.kind for block in draft.blocks] == ["text", "photo"]
    assert draft.blocks[1].media_state is MediaState.READY


async def test_edit_after_publishing_explains_what_to_do(telegram, people):
    admin, _ = people
    first = admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.press("Опублікувати")
    await admin.sees("/statti/")
    telegram.edit(ADMIN, first, "Щось інше")
    await admin.sees("вже на сайті", "Зняти з сайту")
    telegram.edit(ADMIN, 1, "/help")
    await admin.sees("не входить до чернетки")


async def test_replaced_photo_is_converted_again(telegram, people, sessions, settings, photo):
    admin, _ = people
    message = admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await admin.sees("1 фото")
    path = settings.media_dir / "1/1.webp"
    before = path.read_bytes()
    async with sessions() as session:
        # The new file has its own attempts, whatever happened to the old one.
        (await service.get(session, 1, lock=True)).blocks[0].media_attempts = worker.MAX_ATTEMPTS
        await session.commit()
    buffer = io.BytesIO()
    Image.new("RGB", (500, 500), "navy").save(buffer, "PNG")
    another = telegram.add_file(buffer.getvalue())
    telegram.edit(ADMIN, message, attachment={"type": "photo", "file_id": another})
    await eventually(lambda: path.read_bytes() != before)


async def test_remove_last_and_delete(telegram, people, sessions, settings, photo):
    admin, _ = people
    admin.say(ARTICLE)
    admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await admin.sees(TITLE, "1 фото")
    assert (settings.media_dir / "1/2.webp").exists()
    await admin.press("Прибрати останнє")
    await eventually(lambda: "1 фото" not in telegram.from_bot(ADMIN)[-1].text)
    assert not (settings.media_dir / "1/2.webp").exists()
    await admin.press("Прибрати останнє")
    await admin.sees("порожньо", buttons=["Заголовок", "Видалити"])
    await admin.press("Видалити")
    await admin.sees("Чернетку №1 видалено.", buttons=[])
    assert not (settings.media_dir / "1").exists()
    admin.say("Нова стаття")
    await admin.sees("Чернетка №2")


async def test_withdraw_and_publish_again(telegram, people, sessions, settings):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.press("Опублікувати")
    address = (await admin.sees("/statti/")).text.rsplit(" ", 1)[-1]
    await admin.press("Зняти з сайту")
    await admin.sees("Чернетка №1", TITLE)
    assert not list(settings.site_articles_dir.iterdir())
    admin.say("Додали ще один абзац після перевірки.")
    await draft_when(sessions, lambda draft: len(draft.blocks) == 2)
    await admin.press("Опублікувати")
    assert (await admin.sees("/statti/")).text.endswith(address)
    assert "ще один абзац" in next(settings.site_articles_dir.iterdir()).read_text()
    assert len(await drafts(sessions)) == 1


async def test_withdrawn_article_does_not_push_out_a_started_one(telegram, people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.press("Опублікувати")
    await admin.sees("/statti/")
    admin.say("Друга стаття")
    await admin.sees("Чернетка №2")
    answer = await admin.press("Зняти з сайту")
    assert "чернетку №2" in answer["text"]
    async with sessions() as session:
        assert (await session.scalar(select(ChatState))).open_draft_id == 2


async def test_too_big_and_unsupported_files(telegram, people, sessions):
    admin, _ = people
    big = telegram.add_file(b"x", "big.mov")
    admin.say(attachment={"type": "video", "file_id": big, "size": 34 * 1024 * 1024 + 1})
    await admin.sees("35 МБ", "обріжте")
    picture = {"type": "document", "file_id": big, "mime_type": "image/png"}
    admin.say(attachment=picture | {"size": 21 * 1024 * 1024})
    await admin.sees("21 МБ", "як звичайне фото")
    admin.say(attachment={"type": "voice", "file_id": big, "size": 10})
    await admin.sees("Підходять текст, фото, відео")
    admin.say("/webhok Назва")
    await admin.sees("Такої команди немає")
    assert not await drafts(sessions)


async def test_text_files(telegram, people, sessions):
    admin, _ = people
    markdown = f"# {TITLE}\n\n{TEXT}\n\n- один\n- два\n"
    admin.say(attachment={"type": "document", "file_id": telegram.add_file(markdown.encode(), "article.md")})
    await admin.sees(TITLE)
    broken = telegram.add_file("Привіт".encode("cp1251"), "old.txt")
    admin.say(attachment={"type": "document", "file_id": broken})
    await admin.sees("UTF-8")
    huge = telegram.add_file(b"x", "huge.txt", size=2 * 1024 * 1024)
    admin.say(attachment={"type": "document", "file_id": huge})
    await admin.sees("до 1 МБ")
    draft = (await drafts(sessions))[0]
    assert [block.text for block in draft.blocks] == [markdown.strip()]


async def test_broken_photo_is_left_out(telegram, people, photo):
    admin, _ = people
    admin.say(ARTICLE)
    broken = telegram.add_file(b"not a picture", "scan.png")
    admin.say(attachment={"type": "document", "file_id": broken, "mime_type": "image/png"})
    missing = telegram.add_file(photo, "lost.jpg")
    admin.say(attachment={"type": "document", "file_id": missing, "mime_type": "image/jpeg"})
    del telegram.files[missing]
    card = await admin.sees("Не вдалося обробити", "scan.png", "lost.jpg: не вдалося отримати")
    assert "Опублікувати" in card.labels


async def test_file_is_asked_for_again_and_the_token_stays_out_of_logs(telegram, people, photo, caplog):
    admin, _ = people
    admin.say(ARTICLE)
    telegram.fail_next("download", ApiError("", 502))
    admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await admin.sees(TITLE, "1 фото")
    for _ in range(3):
        telegram.fail_next("download", ApiError("", 502))
    admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await admin.sees("фото: не вдалося отримати файл")
    assert "File was not downloaded" in caplog.text
    assert TOKEN.partition(":")[2] not in caplog.text


async def test_changes_while_a_file_is_converted(telegram, people, sessions, settings, photo, monkeypatch):
    admin, _ = people
    started, go_on = asyncio.Event(), asyncio.Event()
    convert = media.convert

    async def slow(*args):
        started.set()
        await go_on.wait()
        go_on.clear()
        return await convert(*args)

    monkeypatch.setattr(media, "convert", slow)
    admin.say(ARTICLE)
    for _ in range(3):
        admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    waiting = await admin.sees(TITLE, "Ще обробляю 3 файли", buttons=OWN_BUTTONS[1:])
    await started.wait()
    # A button of an older card: the phone has not received the new one yet.
    data = DraftButton(action=Action.PUBLISH, draft_id=1).pack()
    callback_id = telegram.press_data(ADMIN, waiting.id, data)
    answer = await eventually(lambda: telegram.answers.get(callback_id))
    assert "ще обробляються" in answer["text"] and answer["show_alert"]

    async with sessions() as session:
        draft = await service.get(session, 1, lock=True)
        draft.blocks.remove(draft.blocks[1])
        await session.commit()
    go_on.set()  # the removed photo is ready and nobody needs it
    await eventually(lambda: not go_on.is_set())
    go_on.set()
    await admin.sees("1 фото", "Ще обробляю 1 файл,")
    assert [path.name for path in sorted((settings.media_dir / "1").glob("*.webp"))] == ["3.webp"]

    await admin.press("Видалити")
    await admin.sees("видалено")
    go_on.set()
    await eventually(lambda: not (settings.media_dir / "1").exists())


async def test_late_press_still_works(telegram, people):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    telegram.fail_next("answerCallbackQuery", ApiError("query is too old"))
    telegram.press(ADMIN, "Заголовок")
    await admin.sees("новий заголовок")


async def test_failed_publishing_can_be_returned(telegram, people, sessions, settings):
    admin, author = people
    author.say(ARTICLE)
    await author.sees(TITLE)
    await author.press("Надіслати на перевірку")
    await admin.sees("Пропонує")
    settings.site_articles_dir.chmod(0o500)
    await admin.press("Опублікувати")
    await admin.sees("Не вдалося опублікувати", buttons=["Повторити", "Повернути в чернетку"])
    await author.sees("Не вдалося опублікувати", buttons=[])
    settings.site_articles_dir.chmod(0o700)
    await admin.press("Повернути в чернетку")
    await author.sees(TITLE, buttons=OWN_BUTTONS)
    buttons = ["Надіслати на перевірку", "Переглянути", "Заголовок", "Видалити"]
    await admin.sees("Автор: Автор", buttons=buttons)
    assert not list(settings.site_media_dir.iterdir())
    author.say("Ще один абзац.")
    draft = await draft_when(sessions, lambda draft: len(draft.blocks) == 2)
    assert draft.status is Status.COLLECTING


async def test_author_cannot_change_what_the_admin_has_approved(telegram, people, sessions, settings):
    admin, author = people
    author.say(ARTICLE)
    last = author.say("Останній абзац.")
    await author.sees(TITLE, buttons=OWN_BUTTONS)
    await draft_when(sessions, lambda draft: len(draft.blocks) == 2)
    await author.press("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор")
    await admin.press("Опублікувати")
    await admin.sees("/statti/")
    await admin.press("Зняти з сайту")
    # The author can write again, so there is nothing to approve yet.
    buttons = ["Надіслати на перевірку", "Переглянути", "Заголовок", "Видалити"]
    card = await admin.sees("Автор: Автор", buttons=buttons)
    data = DraftButton(action=Action.PUBLISH, draft_id=1).pack()
    callback_id = telegram.press_data(ADMIN, card.id, data)  # a card that the phone has not updated
    answer = await eventually(lambda: telegram.answers.get(callback_id))
    assert "Автор ще може змінити" in answer["text"] and answer["show_alert"]
    telegram.edit(AUTHOR, last, "Змінений абзац.")
    await draft_when(sessions, lambda draft: draft.blocks[1].text == "Змінений абзац.")

    answer = await admin.press("Надіслати на перевірку")
    assert "Перегляньте" in answer["text"]
    await admin.sees("на перевірці", buttons=["Опублікувати", "Переглянути", "Заголовок", "Відхилити"])
    telegram.edit(AUTHOR, last, "Пізня зміна.")
    await author.sees("вже на перевірці, тому ця зміна до неї не потрапила")
    await admin.press("Переглянути")
    await admin.sees("Змінений абзац.")
    await admin.press("Опублікувати")
    await admin.sees("/statti/", buttons=["Зняти з сайту"])
    page = next(settings.site_articles_dir.iterdir()).read_text()
    assert "Змінений абзац." in page and "Пізня зміна" not in page


async def test_preview_shows_everything_that_will_be_published(telegram, people, sessions, settings, photo):
    admin, _ = people
    caption = "Довгий підпис. " * 100 + "Кінець підпису."
    content = (
        f"{ARTICLE}\n\n~~~\nпочаток коду\n\n![рядок коду](x)\n\n![ще рядок](x/photo-3.webp)\n\n~~~\n\n"
        "![чужа адреса](/media/articles/draft/photo-3.webp)\n\n"
        f"![{caption}](attachment://a.jpg)\n\nКінець статті."
    )
    async with sessions() as session:
        webhook, _ = await hooks.create_webhook(session, "Партнер", None)
        await hooks.submit_post(
            session,
            webhook,
            hooks.Post(content=content, category="Особлива рубрика"),
            [hooks.Upload("a.jpg", "photo", io.BytesIO(photo), len(photo))],
            settings.media_dir,
        )
    buttons = ["Опублікувати", "Переглянути", "Заголовок", "Відхилити"]
    await admin.sees("Рубрика: Особлива рубрика", "1 фото", buttons=buttons)
    await admin.press("Переглянути")
    await admin.sees("Кінець статті.")
    seen = "\n".join(message.text for message in telegram.from_bot(ADMIN))
    for part in ("![рядок коду](x)", "![ще рядок](x/photo-3.webp)", "чужа адреса", "Кінець підпису."):
        assert part in seen
    assert sum(message.media == "photo" for message in telegram.from_bot(ADMIN)) == 1


async def test_category_with_a_forbidden_word_cannot_be_published(people, sessions, settings):
    admin, _ = people
    async with sessions() as session:
        webhook, _ = await hooks.create_webhook(session, "Партнер", None)
        post = hooks.Post(content=ARTICLE, category="Плата ESP32")
        await hooks.submit_post(session, webhook, post, [], settings.media_dir)
    card = await admin.sees("Заважає публікації", buttons=["Переглянути", "Заголовок", "Відхилити"])
    assert "Приберіть або замініть «ESP32»" in card.text


async def test_preview_says_when_a_part_is_missing(telegram, people, sessions, photo, monkeypatch):
    admin, author = people
    go_on = asyncio.Event()
    convert = media.convert

    async def slow(*args):
        await go_on.wait()
        return await convert(*args)

    monkeypatch.setattr(media, "convert", slow)
    author.say(ARTICLE)
    await author.sees(TITLE, buttons=OWN_BUTTONS)
    async with sessions() as session:
        draft = await service.get(session, 1, lock=True)
        service.add_media(draft, "photo", telegram_file_id=telegram.add_file(photo))
        await service.submit(session, draft)
        await session.commit()
    await admin.sees("на перевірці", "Ще обробляю 1 файл")
    await admin.press("Переглянути")
    await admin.sees("ще обробляється, тому тут їх немає")

    go_on.set()
    await admin.sees("на перевірці", "1 фото")
    # Telegram does not take the photo: its caption must be seen anyway.
    async with sessions() as session:
        (await service.get(session, 1)).blocks[1].text = "Підпис під фото"
        await session.commit()
    telegram.fail_next("sendPhoto", ApiError("PHOTO_INVALID_DIMENSIONS"))
    await admin.press("Переглянути")
    await admin.sees("не вдалося показати тут", "Підпис під фото")


async def test_limits_are_explained_in_the_chat(telegram, people, sessions, settings, photo, monkeypatch):
    _, author = people
    monkeypatch.setattr(service, "MAX_DRAFT_TEXT", 1000)
    first = author.say(ARTICLE)
    await author.sees(TITLE)
    author.say("Абзац. " * 150)
    await author.sees("до 1000 символів")
    telegram.edit(AUTHOR, first, ARTICLE + " Ще речення." * 100)
    await author.sees("до 1000 символів", "Розділіть")
    long_file = telegram.add_file(("Рядок. " * 200).encode(), "long.txt")
    author.say(attachment={"type": "document", "file_id": long_file})
    await eventually(lambda: sum("до 1000" in m.text for m in telegram.from_bot(AUTHOR)) == 3)

    (settings.media_dir / "1").mkdir(exist_ok=True)
    (settings.media_dir / "1/old.mp4").touch()
    os.truncate(settings.media_dir / "1/old.mp4", service.MAX_STORED)
    author.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await author.sees("до 1 ГБ", "Видаліть зайве")
    draft = (await drafts(sessions))[0]
    assert [block.text for block in draft.blocks] == [ARTICLE]


async def test_two_admins_press_the_same_button(telegram, people, sessions):
    admin, author = people
    async with sessions() as session:
        session.add(User(name="Друга", role=Role.ADMIN, telegram_id=SECOND_ADMIN))
        await session.commit()
    second = Chat(telegram, SECOND_ADMIN)
    second.say("/start", name="Друга")
    await second.sees("/webhook")
    author.say(ARTICLE)
    await author.sees(TITLE)
    await author.press("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор")
    await second.sees("Пропонує: Автор")
    presses = [telegram.press(user, "Опублікувати") for user in (ADMIN, SECOND_ADMIN)]
    answers = [await eventually(lambda press=press: telegram.answers.get(press)) for press in presses]
    assert [answer["show_alert"] for answer in answers] == [False, True]
    await admin.sees("/statti/", buttons=["Зняти з сайту"])
    await second.sees("/statti/", buttons=["Зняти з сайту"])


async def test_restart_in_the_middle(telegram, people, running, sessions, photo):
    admin, _ = people
    first = admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.press("Заголовок")
    await running.stop()
    admin.say("Заголовок після перезапуску")
    # Telegram repeats what the bot has not confirmed.
    telegram._push(message=telegram._originals[first])
    admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await running.start()
    card = await admin.sees("Заголовок після перезапуску", "1 фото")
    assert "Опублікувати" in card.labels
    draft = (await drafts(sessions))[0]
    assert [block.kind for block in draft.blocks] == ["text", "photo"]


async def test_card_survives_telegram_troubles(telegram, people, sessions, monkeypatch):
    admin, author = people
    monkeypatch.setattr(worker, "NETWORK_PAUSE", 0.1)
    admin.say(ARTICLE)
    card = await admin.sees(TITLE)
    # The person deleted the card: the next change sends a new one.
    telegram.delete(ADMIN, card.id)
    await admin_edit(sessions, 1)
    assert (await admin.sees("Зміна 1")).id != card.id
    telegram.fail_next("editMessageText", ApiError("Internal Server Error", 500), ADMIN)
    telegram.fail_next("editMessageText", ApiError("Too Many Requests: retry after 1", 429, 1), ADMIN)
    await admin_edit(sessions, 2)
    await admin.sees("Зміна 2")

    # An administrator who blocked the bot does not stop the author's card.
    telegram.blocked.add(ADMIN)
    author.say(ARTICLE)
    await author.sees(TITLE)
    await author.press("Надіслати на перевірку")
    await author.sees("на перевірці")
    async with sessions() as session:
        assert (await session.get(Draft, 2)).status is Status.REVIEW


async def admin_edit(sessions, number: int) -> None:
    async with sessions() as session:
        draft = await service.get(session, 1, lock=True)
        draft.title = f"Зміна {number}"
        service.touch(draft)
        await session.commit()


async def test_long_message_is_glued_back(telegram, people, sessions):
    admin, _ = people
    half = ("слово " * 680).strip()
    assert intake.FULL_MESSAGE <= len(half) <= 4096
    admin.say(half)
    admin.say("друга половина того самого абзацу")
    admin.say("окремий абзац")
    draft = await draft_when(sessions, lambda draft: len(draft.blocks) == 3)
    assert [block.continues for block in draft.blocks] == [False, True, False]


async def test_rejected_and_malformed_tokens(telegram, settings, monkeypatch, caplog):
    settings.telegram_api_url = telegram.url
    for token, reason in (("", "немає токена"), ("abc", "неправильний вигляд")):
        settings.telegram_bot_token = SecretStr(token)
        assert make_bot(settings) is None
        assert reason in caplog.text and "backend/.env" in caplog.text
    settings.telegram_bot_token = SecretStr("100:WRONG")
    bot = make_bot(settings)
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.5):
            await connect(bot)
    await bot.session.close()
    assert "не приймає токен" in caplog.text
    assert "WRONG" not in caplog.text


def test_long_preview_is_cut_at_paragraphs():
    text = "\n\n".join(["а" * 1500] * 5) + "\n\n" + "б" * 9000
    parts = list(split_text(text))
    assert all(len(part) <= 4000 for part in parts)
    assert "".join(parts).replace("\n", "") == text.replace("\n", "")
