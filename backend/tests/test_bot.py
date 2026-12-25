"""The real bot (dispatcher and worker) against an imitation of Telegram and a real database."""

import asyncio
import io
import math
import os
import re
import subprocess
import unicodedata
from collections.abc import Callable

import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles import media, service
from app.articles.assemble import assemble
from app.articles.models import Draft, DraftEvent, MediaState, Status
from app.hooks import service as hooks
from app.telegram import access, handlers, intake, picture, worker
from app.telegram.__main__ import connect, make_bot, serve
from app.telegram.cards import Action, DraftButton, SendButton, version_of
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
OWN_BUTTONS = ["Надіслати на перевірку", "Переглянути", "Ще"]
MENU = ["Змінити заголовок", "Назад", "Прибрати останнє", "Видалити"]
REVIEW_BUTTONS = ["Опублікувати", "Уся стаття", "Заголовок", "Відхилити"]
PUBLISH_QUESTION = ["Ні, назад", "Так, опублікувати на сайті"]
SUBMIT_QUESTION = ["Ні, назад", "Так, надіслати на перевірку"]
DELETE_QUESTION = ["Так, видалити", "Ні, назад"]
REJECT_QUESTION = ["Так, відхилити", "Ні, назад"]
FILE_QUESTION = ["Нова стаття", "Додати до №1"]
PHOTOS_QUESTION = ["Нова стаття з ними", "Нова стаття без них", "Додати до №1"]
PHOTO_QUESTION = ["Нова стаття з ним", "Нова стаття без нього", "Додати до №1"]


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

    async def sees_card_after(self, message_id: int, buttons: list[str] | None = None) -> ShownMessage:
        """The review card moves to the end of the chat after the whole article was shown."""

        def find() -> ShownMessage | None:
            shown = self.telegram.from_bot(self.user_id)
            if message_id in [message.id for message in shown]:
                return None
            wanted = buttons or REVIEW_BUTTONS
            return next((m for m in shown if m.id > message_id and m.labels == wanted), None)

        return await eventually(find)

    async def press(self, label: str, message_id: int | None = None) -> dict:
        callback_id = self.telegram.press(self.user_id, label, message_id)
        return await eventually(lambda: self.telegram.answers.get(callback_id))

    async def choose(self, label: str) -> dict:
        """Press a button from the menu of the newest card."""
        messages = self.telegram.from_bot
        await eventually(lambda: any("Ще" in message.labels for message in messages(self.user_id)))
        await self.press("Ще")
        await eventually(lambda: any(label in message.labels for message in messages(self.user_id)))
        return await self.press(label)

    async def ask(self, label: str) -> ShownMessage:
        """Press a button that sends the article on. Returns the card with the question."""
        answer = await self.press(label)
        assert not answer["show_alert"], answer
        question = SUBMIT_QUESTION if label == "Надіслати на перевірку" else PUBLISH_QUESTION
        return await self.sees(buttons=question)

    async def send(self, label: str) -> dict:
        """The same with the answer "yes"."""
        card = await self.ask(label)
        return await self.press(card.labels[-1], card.id)

    async def delete(self, label: str = "Видалити") -> dict:
        """Press "delete" or "reject" on the shown card and answer "yes"."""
        answer = await self.press(label)
        assert "Ще нічого не видалено" in answer["text"] and not answer["show_alert"], answer
        card = await self.sees(buttons=REJECT_QUESTION if label == "Відхилити" else DELETE_QUESTION)
        return await self.press(card.labels[0], card.id)

    async def press_old(self, message_id: int, data: str) -> dict:
        """Press a button that the card no longer shows."""
        callback_id = self.telegram.press_data(self.user_id, message_id, data)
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


async def draft_when(sessions, check: Callable[[Draft], bool], number: int = 1) -> Draft:
    """The draft with this number, as soon as the check accepts it."""
    async with asyncio.timeout(15):
        while len(found := await drafts(sessions)) < number or not check(found[number - 1]):  # noqa: ASYNC110
            await asyncio.sleep(0.02)
        return found[number - 1]


async def cards_are_drawn(sessions) -> None:
    """Until then a card may be redrawn, and that takes a question away."""
    async with asyncio.timeout(15):
        while any(draft.card_due_at for draft in await drafts(sessions)):  # noqa: ASYNC110
            await asyncio.sleep(0.02)


async def approvals(sessions) -> int:
    async with sessions() as session:
        query = select(func.count()).where(DraftEvent.action == "approved")
        return await session.scalar(query)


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
    assert [command["command"] for command in telegram.commands] == ["drafts", "help"]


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
    buttons = ["Опублікувати", "Переглянути", "Ще"]
    card = await admin.sees(TITLE, "3 фото", "1 відео", "Можна публікувати", buttons=buttons)
    assert "Ще обробляю" not in card.text
    # The card is always the last message and there is only one.
    assert telegram.chat(ADMIN)[-1].id == card.id
    assert sum("Чернетка №1" in message.text for message in telegram.from_bot(ADMIN)) == 1
    draft = (await drafts(sessions))[0]
    assert [block.kind for block in draft.blocks] == ["text", "photo", "photo", "photo", "video", "text"]
    assert draft.blocks[1].text == "Датчик на колесі"
    assert len({block.album for block in draft.blocks[1:4]}) == 1
    assert not list((settings.media_dir / "1").glob("in-*"))

    await admin.send("Опублікувати")
    page = await admin.sees("http://dev.localhost/statti/", buttons=["Зняти з сайту"])
    slug = page.text.rstrip("/").rsplit("/", 1)[-1]
    article = (settings.site_articles_dir / f"{slug}.md").read_text()
    assert TITLE in article and "Датчик на колесі" in article
    assert len(list((settings.site_media_dir / slug).iterdir())) == 5  # three photos, a video, its poster


async def test_author_needs_an_admin(telegram, people, sessions, photo):
    admin, author = people
    author.say(ARTICLE)
    author.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await author.sees(TITLE, "1 фото", buttons=OWN_BUTTONS)
    await author.send("Надіслати на перевірку")
    await author.sees("на перевірці", buttons=[])
    card = await admin.sees("Пропонує: Автор", buttons=REVIEW_BUTTONS)
    assert card.media == "photo"

    await admin.press("Уся стаття")
    moved = await admin.sees_card_after(card.id)  # or its buttons would be far above a long article
    assert card.id not in [m.id for m in telegram.from_bot(ADMIN)]
    shown = [m for m in telegram.from_bot(ADMIN) if card.id < m.id < moved.id]
    assert [message.media for message in shown] == [None, "photo"]
    assert "двісті кілометрів" in shown[0].text

    await admin.send("Опублікувати")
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
    created = await admin.sees("Бот <новин>", "/api/webhooks/", buttons=["Скопіювати адресу"])
    assert "стороннім" in created.text
    address = created.buttons[0][0]["copy_text"]["text"]
    assert f"<tg-spoiler>{address}</tg-spoiler>" in created.raw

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
    await admin.sees("Пропонує: вебхук «Бот <новин>»", "1 фото", buttons=REVIEW_BUTTONS)
    assert not (folder / "in-1").exists()
    assert not any("Чернетка" in message.text for message in telegram.from_bot(AUTHOR))
    await admin.delete("Відхилити")
    await admin.sees("Чернетку №1 видалено.", buttons=[])
    assert not folder.exists()

    admin.say("/webhooks")
    await admin.sees("1 адреса працює", "Дописів ще не було", buttons=["Бот <новин>", "Створити адресу"])
    await admin.press("Бот <новин>")
    await admin.sees("Дописів: 1, з них на сайті 0", buttons=["Відкликати адресу", "Назад"])
    await admin.press("Назад")
    await admin.sees("1 адреса працює")
    await admin.press("Бот <новин>")
    await admin.sees("Створено")
    answer = await admin.press("Відкликати адресу")
    assert "більше не діє" in answer["text"]
    await admin.sees("Адрес для програм ще немає", buttons=["Створити адресу"])


async def test_webhook_is_named_in_the_chat(telegram, people, sessions):
    admin, _ = people
    admin.say("/webhooks")
    await admin.sees("Адрес для програм ще немає")
    await admin.press("Створити адресу")
    await admin.sees("Як назвати адресу?", buttons=["Не створювати"])
    await admin.press("Не створювати")
    await admin.sees("не створено", buttons=[])
    admin.say("Звичайний текст")
    await admin.sees("Чернетка №1")

    await admin.press("Створити адресу")
    await admin.sees("Як назвати адресу?")
    admin.say("Н" * 81)
    await admin.sees("довша за 80", "Надішліть іншу назву")
    admin.say("Новини партнерів")
    await admin.sees("Адреса для «Новини партнерів» готова", buttons=["Скопіювати адресу"])
    admin.say("Далі знову стаття")
    await draft_when(sessions, lambda draft: len(draft.blocks) == 2)
    async with sessions() as session:
        assert [webhook.name for webhook in await hooks.list_active(session)] == ["Новини партнерів"]


async def test_menu_opens_in_the_same_card(telegram, people):
    admin, author = people
    author.say(ARTICLE)
    card = await author.sees(TITLE, buttons=OWN_BUTTONS)
    await author.press("Ще")
    assert (await author.sees(TITLE, buttons=MENU)).id == card.id
    await author.press("Назад")
    assert (await author.sees(TITLE, buttons=OWN_BUTTONS)).id == card.id
    styles = [[button.get("style") for button in row] for row in card.buttons]
    assert styles == [["success"], [None, None]]
    # An old card on another phone: the draft is already in review and has no menu.
    data = DraftButton(action=Action.MORE, draft_id=1).pack()
    await author.send("Надіслати на перевірку")
    await author.sees("на перевірці", buttons=[])
    callback_id = telegram.press_data(AUTHOR, card.id, data)
    answer = await eventually(lambda: telegram.answers.get(callback_id))
    assert "вже не діє" in answer["text"] and answer["show_alert"]


async def test_nothing_is_sent_before_the_second_press(telegram, people, sessions, settings):
    admin, author = people
    author.say(ARTICLE)
    card = await author.sees(TITLE, buttons=OWN_BUTTONS)
    words = card.text
    answer = await author.press("Надіслати на перевірку")
    assert "отримає адміністратор" in answer["text"] and "змінити її не можна" in answer["text"]
    asked = await author.sees(buttons=SUBMIT_QUESTION)
    assert (asked.id, asked.text) == (card.id, words)
    assert [[button.get("style") for button in row] for row in asked.buttons] == [[None], ["success"]]
    assert (await drafts(sessions))[0].status is Status.COLLECTING
    await author.press("Ні, назад")
    assert (await author.sees(buttons=OWN_BUTTONS)).id == card.id
    assert (await author.send("Надіслати на перевірку"))["text"] == "Надіслано на перевірку."

    card = await admin.sees("Пропонує: Автор", buttons=REVIEW_BUTTONS)
    answer = await admin.press("Опублікувати")
    assert "усі відвідувачі сайту" in answer["text"] and not answer["show_alert"]
    assert (await admin.sees(buttons=PUBLISH_QUESTION)).id == card.id
    assert (await drafts(sessions))[0].status is Status.REVIEW
    await admin.press("Ні, назад")
    await admin.sees(buttons=REVIEW_BUTTONS)
    assert not list(settings.site_articles_dir.iterdir())
    await admin.send("Опублікувати")
    await admin.sees("/statti/", buttons=["Зняти з сайту"])


async def test_buttons_of_older_cards_send_nothing(people, sessions):
    """They do not say which version the card shows, so the card is drawn again first."""
    admin, author = people
    author.say(ARTICLE)
    card = await author.sees(TITLE, buttons=OWN_BUTTONS)
    answer = await author.press_old(card.id, "draft:submit:1")
    assert "Чернетка змінилася" in answer["text"] and answer["show_alert"]
    answer = await author.press_old(card.id, "draft:submit_yes:1")
    assert "вже не діє" in answer["text"] and answer["show_alert"]
    assert (await drafts(sessions))[0].status is Status.COLLECTING
    await cards_are_drawn(sessions)
    await author.send("Надіслати на перевірку")
    card = await admin.sees("Пропонує: Автор")
    assert "Чернетка змінилася" in (await admin.press_old(card.id, "draft:publish:1"))["text"]
    assert (await drafts(sessions))[0].status is Status.REVIEW


def under(message: ShownMessage, row: int, share: float) -> str:
    """The button at this place, whatever is written on it now."""
    labels = [button["text"] for button in message.buttons[row]]
    return labels[int(share * len(labels))]


async def test_double_tap_on_no_does_not_reject(people, sessions):
    admin, author = people
    author.say(ARTICLE)
    await author.sees(TITLE, buttons=OWN_BUTTONS)
    await author.send("Надіслати на перевірку")
    card = await admin.sees("Пропонує: Автор", buttons=REVIEW_BUTTONS)
    await cards_are_drawn(sessions)
    await admin.ask("Опублікувати")
    assert under(card, 0, 0.75) == "Ні, назад"
    await admin.press("Ні, назад", card.id)
    await admin.sees(buttons=REVIEW_BUTTONS)
    await admin.press(under(card, 0, 0.75), card.id)
    assert (await drafts(sessions))[0].status is Status.REVIEW


async def test_double_tap_on_more_removes_nothing(people, sessions):
    _, author = people
    author.say(ARTICLE)
    card = await author.sees(TITLE, buttons=OWN_BUTTONS)
    await cards_are_drawn(sessions)
    await author.press("Ще", card.id)
    await author.sees(buttons=MENU)
    await author.press(under(card, 1, 0.75), card.id)
    assert len((await drafts(sessions))[0].blocks) == 1


async def rename(sessions, title: str) -> None:
    async with sessions() as session:
        draft = await service.get(session, 1, lock=True)
        admin = await session.scalar(select(User).where(User.telegram_id == ADMIN))
        await service.set_title(session, draft, title, admin)
        await session.commit()


async def test_no_button_of_a_card_with_the_old_title_leads_to_publishing(people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    card = await admin.sees(TITLE)
    await cards_are_drawn(sessions)
    ordinary = [button["callback_data"] for row in card.buttons for button in row][:1]
    await admin.ask("Опублікувати")
    old = ordinary + [button["callback_data"] for row in card.buttons for button in row]
    await rename(sessions, "Зовсім інший заголовок")
    for data in old:  # Telegram can be late with the new card, and the person still sees the old one
        answer = await admin.press_old(card.id, data)
        assert "Чернетка змінилася" in answer["text"] and answer["show_alert"], data
    assert await approvals(sessions) == 0


async def test_refused_picture_does_not_hide_a_new_title(telegram, people, sessions):
    admin, author = people
    author.say(ARTICLE)
    await author.sees(TITLE, buttons=OWN_BUTTONS)
    await author.send("Надіслати на перевірку")
    card = await admin.sees("Пропонує: Автор", buttons=REVIEW_BUTTONS)
    await cards_are_drawn(sessions)
    picture = card.file
    telegram.fail_next("editMessageMedia", ApiError("PHOTO_INVALID_DIMENSIONS"), ADMIN)
    await rename(sessions, "Зовсім інший заголовок")
    await cards_are_drawn(sessions)
    card = [message for message in telegram.from_bot(ADMIN) if "Пропонує" in message.text][-1]
    assert "Зовсім інший заголовок" in card.text or card.file != picture


async def test_signature_changed_after_the_question_is_not_published(people, sessions):
    admin, author = people
    author.say(ARTICLE)
    await author.sees(TITLE, buttons=OWN_BUTTONS)
    await author.send("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор", buttons=REVIEW_BUTTONS)
    await cards_are_drawn(sessions)
    await admin.ask("Опублікувати")
    async with sessions() as session:
        (await session.scalar(select(User).where(User.telegram_id == AUTHOR))).site_author = "nazarii"
        await session.commit()
    assert "Чернетка змінилася" in (await admin.press("Так, опублікувати на сайті"))["text"]
    assert await approvals(sessions) == 0


@pytest.mark.parametrize(
    "change",
    [
        lambda draft: setattr(draft.blocks[0], "text", ARTICLE + " Ще речення."),
        lambda draft: setattr(draft, "category", "Інша рубрика"),
    ],
    ids=["text", "category"],
)
async def test_yes_is_void_after_any_change_of_the_article(people, sessions, change):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await cards_are_drawn(sessions)
    await admin.ask("Опублікувати")
    async with sessions() as session:  # the card is not drawn again yet
        change(await service.get(session, 1, lock=True))
        await session.commit()
    assert "Чернетка змінилася" in (await admin.press("Так, опублікувати на сайті"))["text"]
    assert await approvals(sessions) == 0


async def test_article_that_the_person_has_not_seen_is_not_sent(people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    card = await admin.sees(TITLE, buttons=["Опублікувати", "Переглянути", "Ще"])
    ask = card.buttons[0][0]["callback_data"]
    await admin.ask("Опублікувати")

    async def rename(title: str) -> None:
        async with sessions() as session:  # the card is not redrawn yet
            (await service.get(session, 1, lock=True)).title = title
            await session.commit()

    await rename("Інший заголовок")
    answer = await admin.press("Так, опублікувати на сайті")
    assert "Чернетка змінилася" in answer["text"] and answer["show_alert"]
    await admin.sees("Інший заголовок", buttons=["Опублікувати", "Переглянути", "Ще"])
    # The same when the card was out of date already before the question.
    answer = await admin.press_old(card.id, ask)
    assert "Чернетка змінилася" in answer["text"] and answer["show_alert"]
    assert (await drafts(sessions))[0].status is Status.COLLECTING
    assert await approvals(sessions) == 0


async def test_rights_are_checked_again_at_the_second_press(people, sessions):
    admin, author = people
    author.say(ARTICLE)
    await author.sees(TITLE)
    await author.send("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор")
    await admin.ask("Опублікувати")
    async with sessions() as session:
        (await session.scalar(select(User).where(User.telegram_id == ADMIN))).role = Role.AUTHOR
        await session.commit()
    answer = await admin.press("Так, опублікувати на сайті")
    assert "лише адміністратор" in answer["text"] and answer["show_alert"]
    assert (await drafts(sessions))[0].status is Status.REVIEW


async def test_one_question_sends_once(telegram, people, sessions, settings):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    settings.site_articles_dir.chmod(0o500)
    card = await admin.ask("Опублікувати")
    yes = card.buttons[-1][0]["callback_data"]
    presses = [telegram.press_data(ADMIN, card.id, yes) for _ in range(2)]
    answers = [await eventually(lambda press=press: telegram.answers.get(press)) for press in presses]
    assert sorted(answer["text"] for answer in answers) == ["Ви це вже підтвердили.", "Публікую…"]
    assert not any(answer["show_alert"] for answer in answers)

    # A tap that comes after the failure is not a wish to try again. That has its own question.
    await admin.sees("Не вдалося опублікувати", buttons=["Повторити", "Повернути в чернетку"])
    settings.site_articles_dir.chmod(0o700)
    assert (await admin.press_old(card.id, yes))["text"] == "Ви це вже підтвердили."
    await admin.ask("Повторити")
    assert (await drafts(sessions))[0].status is Status.FAILED
    assert await approvals(sessions) == 1
    await admin.press("Так, опублікувати на сайті")
    await admin.sees("/statti/", buttons=["Зняти з сайту"])
    assert await approvals(sessions) == 2


async def test_drafts_are_listed_and_opened(telegram, people, sessions):
    admin, author = people
    author.say("/drafts")
    await author.sees("Незавершених чернеток немає")
    author.say(ARTICLE)
    await author.sees(TITLE)
    await author.send("Надіслати на перевірку")
    page = await admin.sees("Пропонує: Автор")
    author.say("Друга <стаття>")
    await author.sees("Чернетка №2")

    author.say("/drafts")
    listed = await author.sees("№1, на перевірці", "№2, пишеться: Друга <стаття>")
    assert listed.labels[0] == "№2 Друга <стаття>" and len(listed.labels) == 2
    answer = await author.press("№2 Друга <стаття>")
    assert "у цю чернетку" in answer["text"]
    await eventually(lambda: "Чернетка №2" in telegram.chat(AUTHOR)[-1].text)
    assert sum("Чернетка №2" in message.text for message in telegram.from_bot(AUTHOR)) == 1

    # An administrator sees what waits for a decision, but not what others are still writing.
    admin.say("/drafts")
    listed = await admin.sees("Незавершені чернетки")
    assert len(listed.labels) == 1
    await admin.press(listed.labels[0])
    moved = await eventually(lambda: (last := telegram.chat(ADMIN)[-1]).media and last)
    assert "Пропонує: Автор" in moved.text and moved.id > page.id
    assert page.id not in telegram.chats[ADMIN]
    data = DraftButton(action=Action.OPEN, draft_id=1).pack()
    async with sessions() as session:
        session.add(User(name="Інший", role=Role.AUTHOR, telegram_id=STRANGER))
        await session.commit()
    telegram.say(STRANGER, "/drafts", name="Інший")
    callback_id = telegram.press_data(STRANGER, 1, data)
    answer = await eventually(lambda: telegram.answers.get(callback_id))
    assert "іншої людини" in answer["text"]


async def test_published_article_is_found_and_deleted(telegram, people):
    admin, author = people
    author.say("/published")
    await author.sees("лише адміністратор")
    admin.say("/published")
    await admin.sees("ще нічого не опублікував")
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.send("Опублікувати")
    card = await admin.sees("/statti/", buttons=["Зняти з сайту"])

    admin.say("/published")
    listed = await admin.sees("Опубліковані статті", f"№1: {TITLE}")
    await admin.press(listed.labels[0])
    moved = await eventually(lambda: (last := telegram.chat(ADMIN)[-1]).labels == ["Зняти з сайту"] and last)
    assert moved.id > card.id and card.id not in telegram.chats[ADMIN]
    await admin.press("Зняти з сайту")
    await admin.choose("Видалити")
    await admin.press("Так, видалити")
    await admin.sees("видалено")
    admin.say("/published")
    await admin.sees("ще нічого не опублікував")


async def test_picture_of_the_page(telegram, people, sessions, settings, photo):
    admin, _ = people
    async with sessions() as session:
        webhook, _ = await hooks.create_webhook(session, "Партнер", None)
        uploads = [hooks.Upload("a.jpg", "photo", io.BytesIO(photo), len(photo))]
        await hooks.submit_post(session, webhook, hooks.Post(content=ARTICLE), uploads, settings.media_dir)
    card = await admin.sees("Чернетка №1 на перевірці", "1 фото", buttons=REVIEW_BUTTONS)
    assert TITLE not in card.text  # it is on the picture
    first = card.file
    with Image.open(io.BytesIO(first)) as page:
        assert page.width == 1080 and page.height > 720
        # The photo of the draft is at the bottom, white paper is at the top.
        assert page.getpixel((540, 5)) == (255, 255, 255)
        red, _, blue = page.getpixel((540, page.height - 50))
        assert red > 200 and blue < 60

    await admin.press("Заголовок")
    await admin.sees("новий заголовок")
    admin.say("Інший заголовок 🚛")
    await eventually(lambda: card.file != first)
    uploads_before = sum(method in ("sendPhoto", "editMessageMedia") for method, _ in telegram.calls)
    await admin.send("Опублікувати")
    await admin.sees("Інший заголовок", "/statti/", buttons=["Зняти з сайту"])
    # The same message, and the picture is not sent again when only the words change.
    assert telegram.chats[ADMIN][card.id].media == "photo"
    assert uploads_before == sum(method in ("sendPhoto", "editMessageMedia") for method, _ in telegram.calls)


async def test_card_without_a_picture_is_still_a_card(telegram, people, sessions, settings, monkeypatch):
    admin, _ = people

    async def suggest(name: str) -> None:
        async with sessions() as session:
            webhook, _ = await hooks.create_webhook(session, name, None)
            await hooks.submit_post(session, webhook, hooks.Post(content=ARTICLE), [], settings.media_dir)

    telegram.fail_next("sendPhoto", ApiError("PHOTO_INVALID_DIMENSIONS"))
    await suggest("Перший")
    card = await admin.sees("вебхук «Перший»", TITLE, "двісті кілометрів", buttons=REVIEW_BUTTONS)
    assert card.media is None

    def broken(_):
        raise OSError("no font")

    monkeypatch.setattr(picture, "draw", broken)
    await suggest("Другий")
    card = await admin.sees("вебхук «Другий»", TITLE, buttons=REVIEW_BUTTONS)
    assert card.media is None


async def test_profile_is_set_once(telegram, running, people, sessions):
    assert telegram.profile["name"] == "WheelGuard: статті"
    assert telegram.profile["photo"].startswith(b"\xff\xd8")
    assert [command["command"] for command in telegram.chat_commands[ADMIN]] == [
        "drafts",
        "published",
        "webhooks",
        "help",
    ]
    assert AUTHOR not in telegram.chat_commands
    await running.stop()
    telegram.fail_next("getMyName", ApiError("Too Many Requests: retry after 9000", 429, 9000))
    await running.start()
    admin, _ = people
    admin.say("/help")
    await admin.sees("до 20 МБ")
    changes = [method for method, _ in telegram.calls if method.startswith("setMy")]
    assert changes.count("setMyName") == changes.count("setMyProfilePhoto") == 1


async def test_title_change(telegram, people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.choose("Змінити заголовок")
    prompt = await admin.sees("новий заголовок", buttons=["Не змінювати"])
    await admin.press("Не змінювати", prompt.id)
    await admin.sees("лишається", buttons=[])
    await admin.choose("Змінити заголовок")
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
    await admin.send("Опублікувати")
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
    assert (await admin.choose("Прибрати останнє"))["text"] == "Прибрано фото."
    await eventually(lambda: "1 фото" not in telegram.from_bot(ADMIN)[-1].text)
    assert not (settings.media_dir / "1/2.webp").exists()
    assert "Прибрано текст «Як ми перевірили" in (await admin.choose("Прибрати останнє"))["text"]
    await admin.sees("порожньо", buttons=["Змінити заголовок", "Видалити"])
    assert (await admin.delete())["text"] == "Чернетку видалено. Наступне повідомлення почне нову."
    await admin.sees("Чернетку №1 видалено.", buttons=[])
    assert not (settings.media_dir / "1").exists()
    admin.say("Нова стаття")
    await admin.sees("Чернетка №2")


async def test_folder_in_use_does_not_spoil_the_answer(telegram, people, settings, photo, monkeypatch):
    """The converter writes one more file while the folder is being removed."""
    admin, _ = people
    admin.say(ARTICLE)
    admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await admin.sees(TITLE, "1 фото")
    remove = os.rmdir

    def late(path, **options):
        (settings.media_dir / "1/3.webp").touch()
        remove(path, **options)

    monkeypatch.setattr(os, "rmdir", late)
    await admin.press("Ще")
    await admin.sees(buttons=MENU)
    answer = await admin.delete()
    assert "Чернетку видалено." in answer["text"] and not answer["show_alert"]


async def test_double_tap_removes_one_part(telegram, people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    admin.say("Другий допис")
    await admin.sees(TITLE)
    await admin.press("Ще")
    card = await admin.sees(buttons=MENU)
    presses = [telegram.press(ADMIN, "Прибрати останнє", card.id) for _ in range(2)]
    first, second = [await eventually(lambda p=press: telegram.answers.get(p)) for press in presses]
    assert "Прибрано текст «Другий допис»" in first["text"]
    assert "більше нічого не прибрано" in second["text"]
    async with sessions() as session:
        assert len((await service.get(session, 1)).blocks) == 1


async def test_nothing_is_deleted_without_a_second_press(telegram, people, sessions, monkeypatch):
    admin, author = people
    author.say(ARTICLE)
    await author.sees(TITLE)
    await author.send("Надіслати на перевірку")
    await admin.sees(buttons=REVIEW_BUTTONS)
    await admin.press("Відхилити")
    await admin.press("Ні, назад")
    await admin.sees(buttons=REVIEW_BUTTONS)
    async with sessions() as session:
        assert (await service.get(session, 1)).status is Status.REVIEW

    await admin.press("Відхилити")
    card = await admin.sees(buttons=REJECT_QUESTION)
    # Telegram is unwell for a moment: the text is gone already, so the author must be told anyway.
    monkeypatch.setattr(handlers, "AUTHOR_PAUSES", (0.05, 0.05))
    telegram.fail_next("sendMessage", ApiError("Bad Gateway", 502))
    presses = [telegram.press(ADMIN, "Так, відхилити", card.id) for _ in range(2)]
    answers = [await eventually(lambda p=press: telegram.answers.get(p)) for press in presses]
    assert [answer["text"] for answer in answers] == ["Чернетку відхилено.", "Ви це вже підтвердили."]
    await author.sees("адміністратор відхилив", TITLE)
    told = [message for message in telegram.from_bot(AUTHOR) if "відхилив" in message.text]
    assert len(told) == 1


async def test_withdraw_and_publish_again(telegram, people, sessions, settings):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.send("Опублікувати")
    address = (await admin.sees("/statti/")).text.rsplit(" ", 1)[-1]
    await admin.press("Зняти з сайту")
    await admin.sees("Чернетка №1", TITLE)
    assert not list(settings.site_articles_dir.iterdir())
    admin.say("Додали ще один абзац після перевірки.")
    await draft_when(sessions, lambda draft: len(draft.blocks) == 2)
    await cards_are_drawn(sessions)
    await admin.send("Опублікувати")
    assert (await admin.sees("/statti/")).text.endswith(address)
    assert "ще один абзац" in next(settings.site_articles_dir.iterdir()).read_text()
    assert len(await drafts(sessions)) == 1


async def test_withdrawn_article_does_not_push_out_a_started_one(telegram, people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.send("Опублікувати")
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


MARKDOWN = f"""# {TITLE}

{TEXT}

![Перше](foto/one.jpg)

Середина.

![Друге](foto/two%20b.jpg)
![Третє](<foto/Три й.JPG>)

Кінець.
"""


def document(telegram, data: bytes, name: str) -> dict:
    return {"type": "document", "file_id": telegram.add_file(data, name)}


async def body_of(sessions, settings, number: int = 1) -> tuple[str, list[str]]:
    async with sessions() as session:
        article = assemble(await service.get(session, number), settings.media_dir).article
    return re.sub(r"/media/articles/[^/\s]+/(\w+-\d+)\.\w+", r"\1", article.body), article.warnings


async def test_photos_find_their_places_in_a_markdown_file(telegram, people, sessions, settings, photo):
    admin, _ = people
    # One album, the text in the middle, the photos in another order. macOS splits "й" in two.
    files = [
        document(telegram, photo, unicodedata.normalize("NFD", "три й.jpg")),
        document(telegram, MARKDOWN.encode(), "article.md"),
        document(telegram, photo, "one.jpg"),
        document(telegram, photo, "two b.jpg"),
        document(telegram, photo, "other.jpg"),
    ]
    telegram.send_album(ADMIN, files)
    card = await admin.sees(TITLE, "4 фото", "Можна публікувати")
    assert "Варто перевірити" not in card.text
    body, _ = await body_of(sessions, settings)
    assert body == (
        '![Перше](photo-3 "Перше")\n\nСередина.\n\n![Друге](photo-4 "Друге")\n![Третє](photo-1 "Третє")\n\n'
        f"Кінець.\n\n![{TITLE}: фото 4](photo-5)"
    )
    await admin.send("Опублікувати")
    await admin.sees("/statti/", buttons=["Зняти з сайту"])
    assert len(list(next(settings.site_media_dir.iterdir()).iterdir())) == 4


async def test_photos_without_names_fill_a_markdown_file_in_order(
    telegram, people, sessions, settings, photo
):
    admin, _ = people
    ordinary = {"type": "photo", "file_id": telegram.add_file(photo)}
    admin.say(attachment=ordinary)  # a cover
    admin.say(attachment=document(telegram, MARKDOWN.encode(), "article.md"))
    await admin.sees(TITLE, "надійшло 1 фото, зараз воно в чернетці №1.", buttons=PHOTO_QUESTION[:2])
    await admin.press("Нова стаття з ним")
    await admin.sees("Чернетка №2", "Бракує файлів, згаданих у тексті: two b.jpg, Три й.JPG")
    admin.say(attachment=ordinary)
    admin.say(attachment=document(telegram, photo, "two b.jpg"))
    admin.say(attachment=ordinary)
    await draft_when(sessions, lambda draft: is_ready(draft, 5), number=2)
    body, warnings = await body_of(sessions, settings, 2)
    assert re.findall(r"photo-\d", body) == ["photo-1", "photo-3", "photo-4", "photo-5"]
    assert len(warnings) == 1 and "за порядком" in warnings[0]


def article_file(telegram, title: str = TITLE) -> dict:
    return document(telegram, f"# {title}\n\n{TEXT}".encode(), "stattia.md")


COLORS = {"navy": (0, 0, 128), "orange": (255, 165, 0), "green": (0, 128, 0), "crimson": (220, 20, 60)}
PLACES = {"Кабіна": "navy", "Маточина": "orange", "Датчик": "green", "Екран": "crimson"}


def illustrated_file(telegram) -> dict:
    """An article with a place for the photo of every colour."""
    places = [f"![{name}](foto/{color}.jpg)\n\nПро це: {name}." for name, color in PLACES.items()]
    return document(telegram, "\n\n".join([f"# {TITLE}", TEXT, *places]).encode(), "stattia.md")


def colored(telegram, color: str, kind: str = "photo") -> dict:
    """Telegram takes the name away from an ordinary photo, a "document" keeps it."""
    buffer = io.BytesIO()
    Image.new("RGB", (900, 600), color).save(buffer, "JPEG")
    return {"type": kind, "file_id": telegram.add_file(buffer.getvalue(), f"{color}.jpg")}


def is_ready(draft: Draft, blocks: int) -> bool:
    return len(draft.blocks) == blocks and not service.media_pending(draft)


async def test_new_article_does_not_swallow_an_old_draft(telegram, people, sessions):
    admin, _ = people
    admin.say("k")
    await admin.sees("Чернетка №1")
    telegram.chats[ADMIN].clear()
    admin.say(attachment=article_file(telegram))
    card = await admin.sees(TITLE, "Чернетка №2", "до чернетки №1 «k»?", buttons=FILE_QUESTION)
    assert "Можна публікувати" not in card.text
    answer = await admin.press("Нова стаття")
    assert "окрема чернетка №2" in answer["text"] and not answer["show_alert"]
    await admin.sees(TITLE, "Можна публікувати", buttons=["Опублікувати", "Переглянути", "Ще"])
    admin.say("Ще один абзац.")
    new = await draft_when(sessions, lambda draft: len(draft.blocks) == 2, number=2)
    assert [block.text for block in new.blocks] == [f"# {TITLE}\n\n{TEXT}", "Ще один абзац."]
    assert [block.text for block in (await drafts(sessions))[0].blocks] == ["k"]
    admin.say("/drafts")
    await admin.sees("№1, пишеться: k", f"№2, пишеться: {TITLE}")


async def test_file_is_added_to_the_open_draft(telegram, people, sessions, settings, photo):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees("Чернетка №1")
    admin.say(attachment=article_file(telegram, "Друга частина"))
    await admin.sees("Друга частина", buttons=FILE_QUESTION)
    admin.say("Абзац після файлу.")
    admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await draft_when(sessions, lambda draft: is_ready(draft, 3), number=2)
    await cards_are_drawn(sessions)
    card = await admin.sees("Друга частина", "1 фото", buttons=FILE_QUESTION)
    assert len((await drafts(sessions))[0].blocks) == 1

    answer = await admin.press("Додати до №1", card.id)
    assert "Додано до чернетки №1" in answer["text"] and not answer["show_alert"]
    await admin.sees("Усе з чернетки №2 тепер у чернетці №1.", buttons=[])
    draft = await draft_when(sessions, lambda draft: is_ready(draft, 4))
    texts = [ARTICLE, f"# Друга частина\n\n{TEXT}", "Абзац після файлу.", ""]
    assert [block.text for block in draft.blocks] == texts
    # Its file does not depend on the folder of the draft that is gone.
    assert draft.blocks[3].file_path == "1/4.webp" and (settings.media_dir / "1/4.webp").exists()
    await eventually(lambda: not (settings.media_dir / "2").exists())

    answer = await admin.press_old(card.id, "draft:apart:2")
    assert answer["text"] == "Ви вже відповіли: усе додано до чернетки №1." and not answer["show_alert"]
    admin.say("Останній абзац.")
    await draft_when(sessions, lambda draft: len(draft.blocks) == 5)


async def test_album_with_an_article_leaves_the_old_draft(telegram, people, sessions, settings, photo):
    """Telegram delivers an album as separate messages in any order."""
    admin, _ = people
    admin.say("k")
    admin.say(attachment=document(telegram, photo, "one.jpg"), album="a")
    await draft_when(sessions, lambda draft: is_ready(draft, 2))
    admin.say(attachment=document(telegram, MARKDOWN.encode(), "stattia.md"), album="a")
    admin.say(attachment=document(telegram, photo, "two b.jpg"), album="a")
    await admin.sees(TITLE, "2 фото", "до чернетки №1 «k»?", buttons=FILE_QUESTION)
    await cards_are_drawn(sessions)
    old, new = await drafts(sessions)
    assert [block.text for block in old.blocks] == ["k"]
    assert [block.file_path for block in new.blocks] == ["2/2.webp", None, "2/4.webp"]
    assert not list((settings.media_dir / "1").iterdir())
    await admin.press("Нова стаття")

    admin.say("/drafts")
    await admin.sees("Незавершені чернетки")
    await admin.press("№1 k")
    await eventually(lambda: "Чернетка №1" in telegram.chat(ADMIN)[-1].text)
    await cards_are_drawn(sessions)
    await admin.press("Ще")
    await admin.sees(buttons=MENU)
    await admin.delete()
    await admin.sees("Чернетку №1 видалено.", buttons=[])
    assert not (settings.media_dir / "1").exists()
    assert all((settings.media_dir / path).exists() for path in ("2/2.webp", "2/4.webp"))


async def test_photo_in_work_follows_its_article(telegram, people, sessions, settings, photo, monkeypatch):
    """The worker is busy with a photo each time when it goes to another draft."""
    admin, _ = people
    started, go_on = asyncio.Event(), asyncio.Event()
    convert, targets = media.convert, []

    async def slow(kind, source, media_dir, stem):
        targets.append(stem)
        started.set()
        await go_on.wait()
        go_on.clear()
        return await convert(kind, source, media_dir, stem)

    async def next_photo() -> None:
        started.clear()
        go_on.set()
        await started.wait()

    monkeypatch.setattr(media, "convert", slow)
    admin.say("k")
    admin.say(attachment=document(telegram, photo, "one.jpg"), album="a")
    await started.wait()
    admin.say(attachment=article_file(telegram), album="a")
    await admin.sees(TITLE, buttons=FILE_QUESTION)
    await next_photo()  # what was made for №1 is not needed there any more
    assert not list((settings.media_dir / "1").glob("*"))

    await admin.press("Додати до №1")
    await next_photo()
    go_on.set()
    draft = await draft_when(sessions, lambda draft: is_ready(draft, 3))
    assert targets == ["1/2", "2/2", "1/2"]
    assert draft.blocks[1].file_path == "1/2.webp" and (settings.media_dir / "1/2.webp").exists()
    assert not (settings.media_dir / "2").exists()


async def test_photos_sent_before_the_file_go_along(telegram, people, sessions, settings):
    admin, _ = people
    admin.say("k")
    for color in PLACES.values():
        admin.say(attachment=colored(telegram, color))
    admin.say(attachment=illustrated_file(telegram))
    asked = "Перед файлом надійшли 4 фото, зараз вони в чернетці №1 «k»."
    card = await admin.sees(TITLE, asked, "Вони для цієї статті?", buttons=PHOTOS_QUESTION)
    presses = [telegram.press(ADMIN, "Нова стаття з ними", card.id) for _ in range(2)]
    first, second = [await eventually(lambda p=press: telegram.answers.get(p)) for press in presses]
    assert first["text"] == "Гаразд, 4 фото тепер у чернетці №2. Нові повідомлення йдуть у неї."
    assert second["text"] == "Ви вже відповіли: це окрема чернетка №2."
    assert not first["show_alert"] and not second["show_alert"]

    admin.say("Останній абзац.")
    new = await draft_when(sessions, lambda draft: is_ready(draft, 6), number=2)
    assert [block.text for block in (await drafts(sessions))[0].blocks] == ["k"]
    # Everything stands in the order in which it came.
    assert [block.kind for block in new.blocks] == ["photo"] * 4 + ["text"] * 2
    body, _ = await body_of(sessions, settings, 2)
    photos = re.findall(r"!\[(\w+)\]\((photo-\d)", body)
    assert photos == list(zip(PLACES, ("photo-2", "photo-3", "photo-4", "photo-5"), strict=True))
    await eventually(lambda: not list((settings.media_dir / "1").iterdir()))


async def test_draft_of_photos_only_goes_away(telegram, people, sessions, settings, photo):
    """Telegram makes two albums of more than ten files, and the text may be in the second one."""
    admin, _ = people
    telegram.send_album(ADMIN, [document(telegram, photo, name) for name in ("one.jpg", "Три й.JPG")])
    telegram.send_album(
        ADMIN, [document(telegram, photo, "two b.jpg"), document(telegram, MARKDOWN.encode(), "stattia.md")]
    )
    asked = "Перед файлом надійшли 2 фото, зараз вони в чернетці №1."
    card = await admin.sees(TITLE, asked, buttons=PHOTOS_QUESTION[:2])
    await draft_when(sessions, lambda draft: is_ready(draft, 2))
    admin.say("/drafts")
    listed = await admin.sees("№1, пишеться: Без заголовка", f"№2, пишеться: {TITLE}")

    await admin.press("Нова стаття з ними", card.id)
    await admin.sees("Усе з чернетки №1 тепер у чернетці №2.", buttons=[])
    whole = await admin.sees(TITLE, "3 фото", "Можна публікувати")
    assert "Варто перевірити" not in whole.text
    assert not (settings.media_dir / "1").exists()
    answer = await admin.press("№1 Без заголовка", listed.id)
    assert "тепер у чернетці №2" in answer["text"] and answer["show_alert"]
    admin.say("/drafts")
    await eventually(lambda: telegram.chat(ADMIN)[-1].labels == [f"№2 {TITLE}"])
    admin.say("/start")
    await admin.sees(f"Відкрита чернетка №2 «{TITLE}»")


async def test_photo_in_work_goes_along(telegram, people, sessions, settings, photo, monkeypatch):
    """The worker still writes into the folder of the draft that is gone."""
    admin, _ = people
    started, go_on = asyncio.Event(), asyncio.Event()
    convert, targets = media.convert, []

    async def slow(kind, source, media_dir, stem):
        targets.append(stem)
        started.set()
        await go_on.wait()
        go_on.clear()
        return await convert(kind, source, media_dir, stem)

    monkeypatch.setattr(media, "convert", slow)
    admin.say(attachment={"type": "photo", "file_id": telegram.add_file(photo)})
    await started.wait()
    admin.say(attachment=article_file(telegram))
    await admin.sees(TITLE, buttons=PHOTO_QUESTION[:2])
    await admin.press("Нова стаття з ним")
    started.clear()
    go_on.set()
    await started.wait()
    assert not (settings.media_dir / "1").exists()
    go_on.set()
    draft = await draft_when(sessions, lambda draft: is_ready(draft, 2), number=2)
    assert targets == ["1/1", "2/1"]
    assert draft.blocks[0].file_path == "2/1.webp" and (settings.media_dir / "2/1.webp").exists()


async def test_only_the_photos_named_on_the_card_go_along(telegram, people, sessions):
    admin, _ = people
    admin.say(attachment=colored(telegram, "green"))
    admin.say("k")
    admin.say(attachment=colored(telegram, "navy"))
    admin.say(attachment=article_file(telegram))
    asked = "Перед файлом надійшло 1 фото, зараз воно в чернетці №1 «k»."
    card = await admin.sees(TITLE, asked, "Воно для цієї статті?", buttons=PHOTO_QUESTION)
    await admin.press_old(1, "draft:open:1")
    admin.say(attachment=colored(telegram, "orange"))
    await draft_when(sessions, lambda draft: is_ready(draft, 4))
    answer = await admin.press("Нова стаття з ним", card.id)
    assert "Чернетка змінилася" in answer["text"] and answer["show_alert"]
    await admin.sees(TITLE, "надійшли 2 фото", buttons=PHOTOS_QUESTION)
    assert [len(draft.blocks) for draft in await drafts(sessions)] == [4, 1]
    await admin.press("Нова стаття з ними")
    admin.say("Далі.")
    await draft_when(sessions, lambda draft: is_ready(draft, 4), number=2)
    assert [block.kind for block in (await drafts(sessions))[0].blocks] == ["photo", "text"]


async def test_older_draft_with_a_title_stays(telegram, people):
    """It has no text yet, but its author has already named it."""
    admin, _ = people
    admin.say(attachment=colored(telegram, "navy"))
    await admin.choose("Змінити заголовок")
    await admin.sees("Надішліть новий заголовок")
    admin.say("Інша стаття")
    await admin.sees("Інша стаття", "1 фото")
    admin.say(attachment=article_file(telegram))
    await admin.sees(TITLE, "зараз воно в чернетці №1 «Інша стаття».", buttons=PHOTO_QUESTION)
    await admin.press("Нова стаття з ним")
    await admin.sees("Чернетка №1", "Заголовок: Інша стаття", buttons=["Змінити заголовок", "Видалити"])


async def test_two_articles_of_one_album_stay_apart(telegram, people, sessions, photo):
    admin, _ = people
    files = [article_file(telegram, "Перша стаття"), document(telegram, photo, "one.jpg")]
    files += [article_file(telegram, "Друга стаття"), document(telegram, photo, "two.jpg")]
    telegram.send_album(ADMIN, files)
    await admin.sees(
        "Друга стаття", "1 фото", "зараз воно в чернетці №1 «Перша стаття».", buttons=PHOTO_QUESTION
    )
    await admin.press("Нова стаття без нього")
    await admin.sees("Друга стаття", "1 фото", buttons=["Опублікувати", "Переглянути", "Ще"])
    first, second = await drafts(sessions)
    for draft, name in ((first, "one.jpg"), (second, "two.jpg")):
        assert [block.file_name for block in draft.blocks] == [None, name]


async def test_second_file_before_the_answer(telegram, people, sessions):
    admin, _ = people
    admin.say("k")
    await admin.sees("Чернетка №1")
    admin.say(attachment=article_file(telegram, "Перший файл"))
    first = await admin.sees("Перший файл", "до чернетки №1 «k»?", buttons=FILE_QUESTION)
    admin.say(attachment=article_file(telegram, "Другий файл"))
    await admin.sees("до чернетки №2 «Перший файл»?", buttons=["Нова стаття", "Додати до №2"])
    await admin.press("Додати до №1", first.id)
    # №2 is gone, so the second question is about №1 now.
    second = await admin.sees("Другий файл", "до чернетки №1", buttons=FILE_QUESTION)
    answer = await admin.press("Додати до №1", second.id)
    assert "Додано до чернетки №1" in answer["text"]
    draft = await draft_when(sessions, lambda draft: len(draft.blocks) == 3)
    titles = [block.text.partition("\n")[0] for block in draft.blocks]
    assert titles == ["k", "# Перший файл", "# Другий файл"]
    for number in (2, 3):
        await admin.sees(f"Усе з чернетки №{number} тепер у чернетці №1.", buttons=[])


async def test_question_about_a_file_waits_for_the_answer(telegram, people, running, sessions):
    admin, _ = people
    admin.say("k")
    await admin.sees("Чернетка №1")
    admin.say(attachment=article_file(telegram))
    card = await admin.sees(TITLE, buttons=FILE_QUESTION)
    await cards_are_drawn(sessions)
    await running.stop()
    telegram.delete(ADMIN, card.id)
    last = admin.say("Абзац.")
    await running.start()
    await draft_when(sessions, lambda draft: len(draft.blocks) == 2, number=2)
    await cards_are_drawn(sessions)
    card = await admin.sees(TITLE, "до чернетки №1 «k»?", buttons=FILE_QUESTION)
    telegram.edit(ADMIN, last, "Виправлений абзац.")
    await draft_when(sessions, lambda draft: draft.blocks[1].text == "Виправлений абзац.", number=2)

    presses = [telegram.press(ADMIN, "Нова стаття", card.id) for _ in range(2)]
    first, second = [await eventually(lambda p=press: telegram.answers.get(p)) for press in presses]
    assert "Гаразд, це окрема чернетка №2" in first["text"] and not first["show_alert"]
    assert second["text"] == "Ви вже відповіли: це окрема чернетка №2." and not second["show_alert"]
    assert (await admin.press_old(card.id, "draft:join:2"))["text"] == second["text"]
    assert [len(draft.blocks) for draft in await drafts(sessions)] == [1, 2]


async def test_nothing_is_sent_before_the_answer(telegram, people, sessions):
    admin, author = people
    author.say("k")
    await author.sees("Чернетка №1")
    author.say(attachment=article_file(telegram))
    asked = await author.sees(TITLE, buttons=FILE_QUESTION)
    # An administrator may look into any draft, but the answer belongs to the author.
    await admin.press_old(1, "draft:open:2")
    card = await admin.sees(TITLE, "ще не вибрав, чи додати це до чернетки №1", buttons=["Переглянути", "Ще"])
    draft = (await drafts(sessions))[1]
    submit = SendButton(action=Action.SUBMIT, draft_id=2, seen=version_of(draft), event=0).pack()
    for person, message in ((author, asked), (admin, card)):
        answer = await person.press_old(message.id, submit)
        assert "Спершу треба вибрати" in answer["text"] and answer["show_alert"]
    answer = await admin.press_old(card.id, "draft:apart:2")
    assert "не ваша чернетка" in answer["text"] and answer["show_alert"]
    draft = (await drafts(sessions))[1]
    assert (draft.status, draft.asks_draft_id) == (Status.COLLECTING, 1)

    await admin.press("Ще", card.id)
    await admin.sees(buttons=["Змінити заголовок", "Назад", "Видалити"])
    assert (await admin.delete())["text"] == "Чернетку видалено."
    await author.sees("Чернетку №2 видалено.", buttons=[])


async def test_nothing_is_added_to_an_article_in_review(telegram, people, sessions):
    admin, author = people
    author.say(ARTICLE)
    author.say(attachment=colored(telegram, "navy"))
    await author.sees("1 фото", buttons=OWN_BUTTONS)
    author.say(attachment=article_file(telegram, "Друга стаття"))
    card = await author.sees("Друга стаття", buttons=PHOTO_QUESTION)
    await cards_are_drawn(sessions)
    await author.send("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор")
    answer = await author.press("Додати до №1", card.id)
    assert "вже не пишеться" in answer["text"] and answer["show_alert"]
    answer = await author.press("Нова стаття з ним", card.id)
    assert "Чернетка змінилася" in answer["text"] and answer["show_alert"]
    await author.sees("Друга стаття", buttons=FILE_QUESTION)
    assert [len(draft.blocks) for draft in await drafts(sessions)] == [2, 1]
    await author.press("Нова стаття")
    await author.sees("Друга стаття", buttons=OWN_BUTTONS)


async def test_start_reminds_of_the_open_draft(telegram, people, sessions):
    admin, _ = people
    admin.say("k")
    await admin.sees("Чернетка №1")
    await cards_are_drawn(sessions)
    assert not any("Відкрита чернетка" in message.text for message in telegram.from_bot(ADMIN))
    telegram.chats[ADMIN].clear()
    admin.say("/start")
    await admin.sees("Надішліть статтю звичайними повідомленнями", buttons=[])
    buttons = ["Продовжити", "Нова стаття"]
    reminder = await admin.sees("Відкрита чернетка №1 «k», почата сьогодні", "йдуть у неї", buttons=buttons)
    answer = await admin.press("Продовжити")
    assert "у цю чернетку" in answer["text"] and not answer["show_alert"]
    await eventually(lambda: "Чернетка №1" in telegram.chat(ADMIN)[-1].text)

    presses = [telegram.press(ADMIN, "Нова стаття", reminder.id) for _ in range(2)]
    answers = [await eventually(lambda p=press: telegram.answers.get(p)) for press in presses]
    assert [answer["text"] for answer in answers] == ["Наступне повідомлення почне нову статтю."] * 2
    await admin.sees("почне нову статтю", "Чернетка №1 «k» лишилася в /drafts.", buttons=[])
    admin.say("Друга стаття")
    await admin.sees("Друга стаття", "Чернетка №2")
    # The same button of an old message must not close the new article.
    answer = await admin.press_old(reminder.id, "draft:new:1")
    assert "зараз відкрита чернетка №2" in answer["text"] and answer["show_alert"]
    admin.say("Другий абзац")
    await draft_when(sessions, lambda draft: len(draft.blocks) == 2, number=2)
    assert len((await drafts(sessions))[0].blocks) == 1


async def test_start_says_nothing_about_an_empty_draft(telegram, people, sessions):
    admin, _ = people
    admin.say("k")
    await admin.sees("Чернетка №1")
    await cards_are_drawn(sessions)
    await admin.choose("Прибрати останнє")
    await admin.sees("Тут ще порожньо")
    admin.say("/start")
    admin.say("/drafts")
    await admin.sees("Незавершених чернеток немає")
    assert not any("Відкрита чернетка" in message.text for message in telegram.from_bot(ADMIN))


async def test_start_before_the_answer(telegram, people, sessions):
    admin, _ = people
    admin.say("k")
    await admin.sees("Чернетка №1")
    admin.say(attachment=article_file(telegram))
    card = await admin.sees(TITLE, buttons=FILE_QUESTION)
    admin.say("/start")
    reminder = await admin.sees(f"Відкрита чернетка №2 «{TITLE}»", buttons=["Продовжити", "Нова стаття"])
    await admin.press("Нова стаття", reminder.id)
    admin.say("Третя стаття")
    await admin.sees("Третя стаття", "Чернетка №3")
    # The question is still there, and the answer opens the draft where the text has gone.
    await admin.press("Додати до №1", card.id)
    admin.say("Кінець першої")
    draft = await draft_when(sessions, lambda draft: len(draft.blocks) == 3)
    assert [block.text for block in draft.blocks] == ["k", f"# {TITLE}\n\n{TEXT}", "Кінець першої"]
    assert len((await drafts(sessions))[2].blocks) == 1


async def test_title_that_was_asked_for_earlier_is_not_taken_from_an_article(telegram, people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    await cards_are_drawn(sessions)
    await admin.choose("Змінити заголовок")
    await admin.sees("новий заголовок")
    admin.say(attachment=article_file(telegram, "Друга стаття"))
    await admin.sees("Друга стаття", buttons=FILE_QUESTION)
    admin.say("Абзац після файлу.")
    await draft_when(sessions, lambda draft: len(draft.blocks) == 2, number=2)
    assert (await drafts(sessions))[0].title is None


async def test_title_typed_by_hand_is_not_given_to_another_article(telegram, people, sessions):
    admin, _ = people
    admin.say("Чорновий текст")
    await admin.sees("Чернетка №1")
    await rename(sessions, "k")
    await cards_are_drawn(sessions)
    await admin.choose("Прибрати останнє")
    await admin.sees("Тут ще порожньо", "Заголовок: k")
    admin.say(attachment=article_file(telegram))
    await admin.sees(TITLE, "до чернетки №1 «k»?", buttons=FILE_QUESTION)
    admin.say("/drafts")
    await admin.sees("№1, пишеться: k", f"№2, пишеться: {TITLE}")


def seen_on(sheet: ShownMessage) -> list[str]:
    """The colour of the photo under each number."""
    step = picture.CELL + picture.GAP
    with Image.open(io.BytesIO(sheet.file)) as image:

        def color(index: int) -> str:
            row, column = divmod(index, image.width // step)
            pixel = image.getpixel((column * step + step // 2, row * step + step // 2))
            return min(COLORS, key=lambda name: math.dist(COLORS[name], pixel))

        return [color(index) for index, label in enumerate(sheet.labels) if label.isdigit()]


async def open_photos(chat: Chat, sessions, count: int) -> ShownMessage:
    """The message with the numbered photos."""
    await cards_are_drawn(sessions)
    await chat.choose("Поміняти фото місцями")
    numbers = [str(number) for number in range(1, count + 1)]
    return await chat.sees("Так фото стоять у статті", buttons=[*numbers, "Готово"])


async def swap(chat: Chat, sheet: ShownMessage, first: str, second: str) -> None:
    await chat.press(first, sheet.id)
    await eventually(lambda: f"Вибрано фото {first}." in sheet.text)
    assert sheet.labels[-1] == "Назад"
    answer = await chat.press(second, sheet.id)
    assert not answer["show_alert"], answer
    lower, upper = sorted((first, second))
    await eventually(lambda: f"Фото {lower} і {upper} поміняно місцями." in sheet.text)


async def test_photos_sent_in_another_order_are_put_right(telegram, people, sessions, settings):
    admin, _ = people
    admin.say(attachment=illustrated_file(telegram))
    for color in ("orange", "navy", "crimson", "green"):
        admin.say(attachment=colored(telegram, color))
    await admin.sees("4 фото", "Telegram прибирає назви", "«Поміняти фото місцями»", "зберігають назви")

    sheet = await open_photos(admin, sessions, 4)
    assert "1. Кабіна\n2. Маточина\n3. Датчик\n4. Екран" in sheet.text
    assert seen_on(sheet) == ["orange", "navy", "crimson", "green"]
    await swap(admin, sheet, "1", "2")
    await swap(admin, sheet, "4", "3")
    assert "1. Кабіна\n2. Маточина\n3. Датчик\n4. Екран" in sheet.text  # these belong to the places
    assert seen_on(sheet) == list(PLACES.values())
    body, _ = await body_of(sessions, settings)
    photos = re.findall(r"!\[(\w+)\]\((photo-\d)", body)
    assert photos == list(zip(PLACES, ("photo-3", "photo-2", "photo-5", "photo-4"), strict=True))

    await admin.press("Готово", sheet.id)
    await eventually(lambda: sheet.id not in telegram.chats[ADMIN])
    await admin.sees(TITLE, "4 фото", buttons=["Опублікувати", "Переглянути", "Ще"])


@pytest.mark.parametrize("again", [("navy", "orange", "green", "crimson"), ("navy", "orange")])
async def test_photos_sent_again_as_files_leave_no_doubles(telegram, people, sessions, settings, again):
    """The other way to put the photos right. Those that stand right need not be sent again."""
    admin, _ = people
    admin.say(attachment=illustrated_file(telegram))
    sent = ["orange", "navy", "green", "crimson", *again]
    for color in sent[:4]:
        admin.say(attachment=colored(telegram, color))
    await admin.sees("4 фото", "Фото, надіслані файлами, зберігають назви")
    for color in again:
        admin.say(attachment=colored(telegram, color, "document"))
    extra = f"{len(again)} фото без назв стоять у кінці статті: у тексті для них немає місця. "
    advice = "Якщо вони зайві, натисніть «Ще», а тоді «Прибрати фото без назв»."
    await admin.sees(f"{len(sent)} фото", extra + advice)
    await draft_when(sessions, lambda draft: is_ready(draft, len(sent) + 1))
    await cards_are_drawn(sessions)
    await admin.press("Ще")
    more = ["Поміняти фото місцями", "Прибрати фото без назв"]
    card = await admin.sees(buttons=[*MENU[:2], *more, *MENU[2:]])
    presses = [telegram.press(ADMIN, "Прибрати фото без назв", card.id) for _ in range(2)]
    first, second = [await eventually(lambda p=press: telegram.answers.get(p)) for press in presses]
    assert first["text"] == f"Прибрано {len(again)} фото без назв." and not first["show_alert"]
    assert "більше нічого не прибрано" in second["text"] and second["show_alert"]

    card = await admin.sees(TITLE, "4 фото", buttons=["Опублікувати", "Переглянути", "Ще"])
    assert "без назв" not in card.text
    body, _ = await body_of(sessions, settings)
    photos = re.findall(r"!\[(\w+)\]\(photo-(\d)", body)
    assert [(name, sent[int(number) - 2]) for name, number in photos] == list(PLACES.items())
    left = {f"{number}.webp" for _, number in photos}
    assert {path.name for path in (settings.media_dir / "1").iterdir()} == left


@pytest.mark.parametrize("kind", ["photo", "document"])
async def test_failed_photo_that_is_sent_again_gets_its_place(telegram, people, sessions, settings, kind):
    admin, _ = people
    admin.say(attachment=illustrated_file(telegram))
    for number, color in enumerate(PLACES.values(), 2):
        for _ in range(3 if color == "orange" else 0):
            telegram.fail_next("download", ApiError("", 502))
        admin.say(attachment=colored(telegram, color, kind))
        await draft_when(sessions, lambda d, n=number: len(d.blocks) == n and not service.media_pending(d))
    await admin.sees("3 фото", "надішліть його ще раз")
    admin.say(attachment=colored(telegram, "orange", kind))
    card = await admin.sees("4 фото", "Можна публікувати")
    assert "Не вдалося" not in card.text
    body, _ = await body_of(sessions, settings)
    assert re.findall(r"!\[(\w+)\]\(photo-(\d)", body) == list(zip(PLACES, "2645", strict=True))


async def test_advice_about_photos_is_only_for_a_draft(telegram, people, sessions):
    """In review nobody can follow it, and under a picture there is no room for it."""
    admin, author = people
    author.say(attachment=illustrated_file(telegram))
    for color in PLACES.values():
        author.say(attachment=colored(telegram, color))
    await author.sees("4 фото", "Фото, надіслані файлами", buttons=OWN_BUTTONS)
    await cards_are_drawn(sessions)
    await author.send("Надіслати на перевірку")
    remark = "стали на місця за порядком. Перевірте, чи кожне на своєму."
    for person, words in ((admin, "Пропонує: Автор"), (author, "Рішення за адміністратором")):
        card = await person.sees(words)
        assert card.text.endswith(remark)


async def test_photos_of_an_ordinary_draft_change_places(telegram, people, sessions, settings):
    admin, _ = people
    admin.say(ARTICLE)
    telegram.send_album(ADMIN, [colored(telegram, "navy"), colored(telegram, "orange")], "Кабіна")
    admin.say(caption="Екран", attachment=colored(telegram, "green"))
    await admin.sees("3 фото")
    sheet = await open_photos(admin, sessions, 3)
    assert "1. Кабіна\n3. Екран" in sheet.text and seen_on(sheet) == ["navy", "orange", "green"]
    await swap(admin, sheet, "1", "3")
    assert "1. Екран\n3. Кабіна" in sheet.text and seen_on(sheet) == ["green", "orange", "navy"]
    body, _ = await body_of(sessions, settings)
    # The first two places are still one album.
    assert body.endswith(
        f'![Екран](photo-4 "Екран")\n![{TITLE}: фото 2](photo-3)\n\n![Кабіна](photo-2 "Кабіна")'
    )


async def test_photo_found_by_its_name_is_not_offered(telegram, people, sessions, photo):
    """It stays in its place whatever the order is."""
    admin, _ = people
    text = f"# {TITLE}\n\n{TEXT}\n\n![Перше](one.jpg)\n\n![Друге](two.jpg)"
    named = [document(telegram, photo, name) for name in ("one.jpg", "two.jpg")]
    telegram.send_album(ADMIN, [document(telegram, text.encode(), "stattia.md"), *named])
    admin.say(attachment=colored(telegram, "navy"))
    await admin.sees("3 фото")
    await cards_are_drawn(sessions)
    await admin.press("Ще")
    card = await admin.sees(buttons=[*MENU[:2], "Прибрати фото без назв", *MENU[2:]])
    answer = await admin.press_old(card.id, "draft:swap:1")
    assert "немає двох фото" in answer["text"] and answer["show_alert"]
    admin.say(attachment=colored(telegram, "green"))
    await admin.sees("4 фото")
    assert seen_on(await open_photos(admin, sessions, 2)) == ["navy", "green"]


async def test_old_number_does_not_move_other_photos(telegram, people, sessions):
    admin, _ = people
    admin.say(ARTICLE)
    for color in ("navy", "orange", "green"):
        admin.say(attachment=colored(telegram, color))
    await admin.sees("3 фото")
    sheet = await open_photos(admin, sessions, 3)
    first = sheet.buttons[0][0]["callback_data"]
    presses = [telegram.press(ADMIN, "1", sheet.id) for _ in range(2)]  # a double tap only marks the photo
    for press in presses:
        await eventually(lambda p=press: telegram.answers.get(p))
    await eventually(lambda: "Вибрано фото 1." in sheet.text)
    second = sheet.buttons[0][1]["callback_data"]
    await admin.press("2", sheet.id)
    await eventually(lambda: "Фото 1 і 2 поміняно місцями." in sheet.text)
    assert seen_on(sheet) == ["orange", "navy", "green"]

    for data in (second, first):  # the phone still shows the numbers from before
        answer = await admin.press_old(sheet.id, data)
        assert "Чернетка змінилася" in answer["text"] and answer["show_alert"]
    await eventually(lambda: "Так фото стоять у статті." in sheet.text)
    admin.say(attachment=colored(telegram, "crimson"))
    await admin.sees("4 фото")
    assert "Чернетка змінилася" in (await admin.press("1", sheet.id))["text"]
    await eventually(lambda: sheet.labels == ["1", "2", "3", "4", "Готово"])
    assert seen_on(sheet) == ["orange", "navy", "green", "crimson"]


async def test_photos_in_review_do_not_move(telegram, people, sessions):
    admin, author = people
    author.say(ARTICLE)
    for color in ("navy", "orange"):
        author.say(attachment=colored(telegram, color))
    await author.sees("2 фото", buttons=OWN_BUTTONS)
    sheet = await open_photos(author, sessions, 2)
    async with sessions() as session:
        session.add(User(name="Інший", role=Role.AUTHOR, telegram_id=STRANGER))
        await session.commit()
    stranger = Chat(telegram, STRANGER)
    stranger.say("/start", name="Інший")
    answer = await stranger.press_old(1, "draft:swap:1")
    assert "не ваша чернетка" in answer["text"] and answer["show_alert"]

    await cards_are_drawn(sessions)
    await author.send("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор")
    answer = await author.press("1", sheet.id)
    assert "вже на перевірці" in answer["text"] and answer["show_alert"]
    # Telegram does not let a bot delete an old message.
    telegram.fail_next("deleteMessage", ApiError("message can't be deleted"), AUTHOR)
    await author.press("Готово", sheet.id)
    await eventually(lambda: not sheet.buttons)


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

    await admin.press("Ще")
    await admin.sees(buttons=MENU)
    await admin.delete()
    await admin.sees("видалено")
    go_on.set()
    await eventually(lambda: not (settings.media_dir / "1").exists())


async def test_messages_wait_while_the_database_is_away(telegram, people, sessions, monkeypatch):
    admin, _ = people
    monkeypatch.setattr(access.WaitForDatabase, "PAUSE", 0.05)
    execute, away = AsyncSession.execute, True

    async def refuse(self, query, *args, **kwargs):
        if away and str(query) == "select 1":
            raise OperationalError("select 1", None, OSError("connection refused"))
        return await execute(self, query, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", refuse)
    admin.say(ARTICLE)
    admin.say("Другий допис")
    await asyncio.sleep(0.5)
    assert not any("помилка" in message.text for message in telegram.from_bot(ADMIN))
    away = False
    await admin.sees(TITLE)
    draft = await draft_when(sessions, lambda draft: len(draft.blocks) == 2)
    assert [block.text for block in draft.blocks][1] == "Другий допис"


async def test_late_press_still_works(telegram, people):
    admin, _ = people
    admin.say(ARTICLE)
    await admin.sees(TITLE)
    telegram.fail_next("answerCallbackQuery", ApiError("query is too old"))
    telegram.press(ADMIN, "Ще")
    await admin.sees(TITLE, buttons=MENU)
    telegram.fail_next("answerCallbackQuery", ApiError("query is too old"))
    telegram.press(ADMIN, "Змінити заголовок")
    await admin.sees("новий заголовок")
    await admin.sees(TITLE, buttons=["Опублікувати", "Переглянути", "Ще"])


async def test_failed_publishing_can_be_returned(telegram, people, sessions, settings):
    admin, author = people
    author.say(ARTICLE)
    await author.sees(TITLE)
    await author.send("Надіслати на перевірку")
    await admin.sees("Пропонує")
    settings.site_articles_dir.chmod(0o500)
    await admin.send("Опублікувати")
    await admin.sees("Не вдалося опублікувати", buttons=["Повторити", "Повернути в чернетку"])
    await author.sees("Не вдалося опублікувати", buttons=[])
    settings.site_articles_dir.chmod(0o700)
    await admin.press("Повернути в чернетку")
    await author.sees(TITLE, buttons=OWN_BUTTONS)
    await admin.sees("Автор: Автор", buttons=OWN_BUTTONS)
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
    await cards_are_drawn(sessions)
    await author.send("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор")
    await admin.send("Опублікувати")
    await admin.sees("/statti/")
    await admin.press("Зняти з сайту")
    # The author can write again, so there is nothing to approve yet.
    card = await admin.sees("Автор: Автор", buttons=OWN_BUTTONS)
    data = DraftButton(action=Action.PUBLISH, draft_id=1).pack()
    callback_id = telegram.press_data(ADMIN, card.id, data)  # a card that the phone has not updated
    answer = await eventually(lambda: telegram.answers.get(callback_id))
    assert "Автор ще може змінити" in answer["text"] and answer["show_alert"]
    telegram.edit(AUTHOR, last, "Змінений абзац.")
    await draft_when(sessions, lambda draft: draft.blocks[1].text == "Змінений абзац.")
    await cards_are_drawn(sessions)

    answer = await admin.send("Надіслати на перевірку")
    assert "Перегляньте" in answer["text"]
    card = await admin.sees("на перевірці", buttons=REVIEW_BUTTONS)
    telegram.edit(AUTHOR, last, "Пізня зміна.")
    await author.sees("вже на перевірці, тому ця зміна до неї не потрапила")
    await admin.press("Уся стаття")
    await admin.sees("Змінений абзац.")
    await admin.sees_card_after(card.id)
    await admin.send("Опублікувати")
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
    card = await admin.sees("Рубрика: Особлива рубрика", "1 фото", buttons=REVIEW_BUTTONS)
    await admin.press("Уся стаття")
    await admin.sees("Кінець статті.")
    seen = "\n".join(message.text for message in telegram.from_bot(ADMIN))
    for part in ("![рядок коду](x)", "![ще рядок](x/photo-3.webp)", "чужа адреса", "Кінець підпису."):
        assert part in seen
    moved = await admin.sees_card_after(card.id)
    assert [m.media for m in telegram.from_bot(ADMIN) if m.id != moved.id].count("photo") == 1


async def test_category_with_a_forbidden_word_cannot_be_published(people, sessions, settings):
    admin, _ = people
    async with sessions() as session:
        webhook, _ = await hooks.create_webhook(session, "Партнер", None)
        post = hooks.Post(content=ARTICLE, category="Плата ESP32")
        await hooks.submit_post(session, webhook, post, [], settings.media_dir)
    card = await admin.sees("Заважає публікації", buttons=REVIEW_BUTTONS[1:])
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
    card = await admin.sees("на перевірці", "Ще обробляю 1 файл")
    await admin.press("Уся стаття")
    await admin.sees("ще обробляється, тому тут їх немає")
    await admin.sees_card_after(card.id, REVIEW_BUTTONS[1:])

    go_on.set()
    await admin.sees("на перевірці", "1 фото")
    # Telegram does not take the photo: its caption must be seen anyway.
    async with sessions() as session:
        (await service.get(session, 1)).blocks[1].text = "Підпис під фото"
        await session.commit()
    telegram.fail_next("sendPhoto", ApiError("PHOTO_INVALID_DIMENSIONS"))
    await admin.press("Уся стаття")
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
    await author.send("Надіслати на перевірку")
    await admin.sees("Пропонує: Автор")
    await second.sees("Пропонує: Автор")
    await admin.ask("Опублікувати")
    await second.ask("Опублікувати")
    presses = [telegram.press(user, "Так, опублікувати на сайті") for user in (ADMIN, SECOND_ADMIN)]
    answers = [await eventually(lambda press=press: telegram.answers.get(press)) for press in presses]
    assert [answer["show_alert"] for answer in answers] == [False, True]
    await admin.sees("/statti/", buttons=["Зняти з сайту"])
    await second.sees("/statti/", buttons=["Зняти з сайту"])


async def test_restart_in_the_middle(telegram, people, running, sessions, photo):
    admin, _ = people
    first = admin.say(ARTICLE)
    await admin.sees(TITLE)
    await admin.choose("Змінити заголовок")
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
    await author.send("Надіслати на перевірку")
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
