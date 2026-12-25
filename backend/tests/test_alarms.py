"""Alarms in the Telegram group: the delivery is called by hand, the answers go through the running bot."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, update

from app.articles.models import Draft
from app.fleet.models import CabAlert, CabRecord
from app.telegram import alarms, worker
from app.telegram.__main__ import make_bot
from app.telegram.worker import Worker
from app.users.models import User
from tests.fake_telegram import ApiError, FakeTelegram, ShownMessage
from tests.fleet_tools import alarm, record
from tests.test_bot import RunningBot, eventually

GROUP, SUPERGROUP = -500, -1001234567890
PETRO, OLENA = 41, 42
BUTTONS = ["Гальмо", "Підшипник", "Датчик або кабель", "Хибна тривога"]


class Killed(BaseException):
    """Like the end of the process: no handler of ordinary errors sees it."""


@pytest.fixture
async def telegram(settings, monkeypatch):
    """Telegram with the group for alarms and two mechanics in it."""
    monkeypatch.setattr(alarms, "PAUSE", 0.01)
    monkeypatch.setattr(alarms, "_moved", {})
    monkeypatch.setattr(alarms, "_unsaved", {})
    monkeypatch.setattr(worker, "TICK", 0.02)
    fake = FakeTelegram()
    await fake.start()
    fake.add_group(GROUP)
    fake.people = {
        PETRO: {"id": PETRO, "is_bot": False, "first_name": "Петро", "username": "petro_m"},
        OLENA: {"id": OLENA, "is_bot": False, "first_name": "Олена", "last_name": "Коваль"},
    }
    settings.alarm_chat_id = GROUP
    settings.telegram_api_url = fake.url
    settings.telegram_bot_token = SecretStr("100:TEST-TOKEN")
    yield fake
    await fake.stop()


@pytest.fixture
async def bot(telegram, settings):
    async with make_bot(settings) as bot:
        yield bot


@pytest.fixture
def send(bot, sessions, settings):
    """One step of the worker."""
    return Worker(bot, sessions, settings, None).send_alarm


@pytest.fixture
async def running(telegram, sessions, settings):
    running = RunningBot(sessions, settings)
    await running.start()
    yield running
    await running.stop()


async def states(sessions) -> list[str | None]:
    async with sessions() as session:
        return list(await session.scalars(select(CabAlert.message).order_by(CabAlert.id)))


async def answer_of(sessions) -> tuple[str, str]:
    async with sessions() as session:
        return (await session.execute(select(CabAlert.label, CabAlert.labeled_by))).one()


def texts(telegram: FakeTelegram, chat_id: int = GROUP) -> list[str]:
    return [message.text for message in telegram.from_bot(chat_id)]


async def shown(telegram: FakeTelegram, chat_id: int = GROUP) -> ShownMessage:
    return (await eventually(lambda: telegram.from_bot(chat_id)))[0]


async def answered(telegram: FakeTelegram, callback_id: str) -> dict:
    return await eventually(lambda: telegram.answers.get(callback_id))


def ago(**delta) -> datetime:
    return datetime.now(UTC) - timedelta(**delta)


# Texts


async def test_message_about_a_red_wheel(telegram, fleet, send, settings):
    settings.panel_url = "https://api.example.com/"
    await fleet.send(alarm("1-2", ts=ago(seconds=5)))
    assert await send()
    [message] = telegram.from_bot(GROUP)
    assert message.text.splitlines() == [
        "[ЧЕРВОНА ТРИВОГА: НЕГАЙНО ЗУПИНИТИСЯ]",
        "Машина: DAF XF (TR_001) · TL_042",
        "Колесо: Причіп · вісь 3 · ліве (P3-L)",
        "Причина: Колесо перегріте. Можливо, заклинило гальмо",
        "Показники: 118.0°C · різниця на осі 75.0°C · 78 км/год",
        "Панель: https://api.example.com/panel/#vehicle=CAB_A1B2C3",
    ]
    assert message.labels == BUTTONS
    [parameters] = [parameters for method, parameters in telegram.calls if method == "sendMessage"]
    assert "parse_mode" not in parameters  # so nothing from a cab can be read as markup
    assert not {"49.8412", "23.8124", "maps"} & set(message.text.replace(",", " ").split())
    assert not await send()


@pytest.mark.parametrize(
    ("sent", "expected", "absent", "has_buttons"),
    [
        (
            alarm("1-2", rec_type="moving_with_red"),
            ["[ЗУПИНІТЬ ВОДІЯ: ЇДЕ ДАЛІ З ЧЕРВОНОЮ ТРИВОГОЮ]"],
            ["вимкнено", "запізнилося"],
            True,
        ),
        (
            alarm("1-2", sev=2, hot_temp=58.0, muted=True),
            ["[УВАГА: РАННЄ ПОПЕРЕДЖЕННЯ]", "58.0°C", "Тривоги вимкнено (пробний режим)"],
            [],
            True,
        ),
        (
            record("1-2", rec_type="module_lost", wheel="P0", muted=True),
            ["[ДАТЧИКИ МОВЧАТЬ]", "Датчики причепа мовчать", "Тривоги вимкнено"],
            ["Колесо:", "Показники:"],
            True,
        ),
        (
            record("1-2", rec_type="trailer_changed", trailer="", muted=True),
            ["[ПРИЧІП ВІДЧЕПЛЕНО]", "DAF XF (TR_001) · без причепа"],
            ["Колесо:", "вимкнено"],
            False,
        ),
        (
            alarm("1-2", trailer="?", reason="NORMAL"),
            ["(TR_001) · причіп без номера", "Причина: невідома, огляньте колесо"],
            ["Норма"],
            True,
        ),
        (
            alarm("1-2", unbound=True, trailer="TL_777", muted=True),
            [
                "[ЧЕРВОНА ТРИВОГА ПОРУЧ]",
                "Почув екран DAF XF (TR_001): це інша машина",
                "Колесо: Причіп · вісь 3",
            ],
            ["ЗУПИНИТИСЯ", "TL_777", "Показники:", "км/год", "вимкнено"],
            True,
        ),
    ],
)
async def test_every_kind_of_alarm(telegram, fleet, send, sent, expected, absent, has_buttons):
    await fleet.send(sent | {"t": f"{ago(seconds=5):%Y-%m-%dT%H:%M:%SZ}"})
    await send()
    [message] = telegram.from_bot(GROUP)
    assert all(part in message.text for part in expected), message.text
    assert not any(part in message.text for part in absent), message.text
    # Nobody can say anything about the brake of a silent module.
    asked = BUTTONS[2:] if sent["type"] == "module_lost" else BUTTONS
    assert message.labels == (asked if has_buttons else [])


@pytest.mark.parametrize(
    ("sent", "header", "time"),
    [
        (alarm("1-2"), "[ЧЕРВОНА ТРИВОГА БУЛА 20.12 О 14:00]", ""),
        (alarm("1-2", rec_type="moving_with_red"), "[ВОДІЙ ЇХАВ ІЗ ЧЕРВОНОЮ ТРИВОГОЮ 20.12 О 14:00]", ""),
        (alarm("1-2", sev=2), "[ПОПЕРЕДЖЕННЯ БУЛО 20.12 О 14:00]", ""),
        (alarm("1-2", unbound=True), "[ЧЕРВОНА ТРИВОГА ПОРУЧ]", "Час: 20.12 14:00"),
        (record("1-2", rec_type="module_lost", wheel="P0"), "[ДАТЧИКИ МОВЧАТЬ]", "Час: 20.12 14:00"),
        (record("1-2", rec_type="trailer_changed"), "[ІНШИЙ ПРИЧІП]", "Час: 20.12 14:00"),
    ],
)
async def test_late_alarm_orders_nobody_to_stop(telegram, fleet, send, sent, header, time):
    """The truck may be calm for hours already."""
    await fleet.send(sent)
    await send()
    [text] = texts(telegram)
    lines = text.splitlines()
    assert lines[0] == header and "Повідомлення запізнилося. Що з машиною зараз, видно в панелі" in lines
    assert [line for line in lines if line.startswith("Час")] == ([time] if time else [])
    assert "ЗУПИНІТЬ" not in text and "ЗУПИНИТИСЯ" not in text


async def test_red_alarm_goes_before_the_yellow_ones(telegram, fleet, send):
    await fleet.send(*[alarm(f"1-{n}", sev=2, tractor=f"TR_{n}") for n in range(2, 6)], alarm("1-9"))
    while await send():
        pass
    assert "ЧЕРВОНА" in texts(telegram)[0] and len(texts(telegram)) == 5


# Delivery


async def test_alarms_wait_for_telegram_almost_a_day_in_their_order(telegram, fleet, send, sessions):
    await fleet.send(*[alarm(f"1-{n}", ts=ago(hours=23), tractor=f"TR_{n}") for n in (2, 3)])
    async with sessions() as session:
        await session.execute(update(CabRecord).values(received_at=ago(hours=23)))
        await session.commit()
    while await send():
        pass
    first, second = texts(telegram)
    assert "TR_2" in first and "TR_3" in second
    assert "БУЛА" in first  # or an alarm of yesterday would look like one of this minute


async def test_many_alarms_of_one_cab_do_not_hold_up_another_truck(telegram, fleet, send):
    await fleet.add("CAB_OTHER")
    await fleet.send(*[alarm(f"1-{n}") for n in range(2, 12)])
    await fleet.send(alarm("1-2", tractor="TR_OTHER"), dev_id="CAB_OTHER")
    await send()
    assert "TR_OTHER" in texts(telegram)[0]


async def test_alarm_that_could_not_be_noted_as_sent_is_not_sent_again(telegram, fleet, send, monkeypatch):
    async def refuse(*_):
        raise OSError("the disk is full")

    await fleet.send(alarm("1-2"))
    with monkeypatch.context() as broken:
        broken.setattr(alarms.events, "announce", refuse)
        for _ in range(3):
            with pytest.raises(OSError):
                await send()
    while await send():
        pass
    assert len(texts(telegram)) == 1
    assert (await fleet.get("/api/fleet"))["telegram_recent"][0]["status"] == "sent"


async def test_slow_telegram_holds_up_neither_the_panel_nor_the_cabs(telegram, fleet, bot, send, sessions):
    await fleet.send(alarm("1-2"))
    [item] = await fleet.alerts()

    async def meanwhile(make_request, bot, method):
        async with asyncio.timeout(2):
            url = f"/api/alerts/{item['id']}/label"
            assert (await fleet.client.post(url, json={"label": "bearing"})).status_code == 200
            await fleet.send(alarm("1-3", ts="2026-12-20T12:01:00Z"))
        return await make_request(bot, method)

    bot.session.middleware(meanwhile)
    await send()
    assert await states(sessions) == ["sent", "queued"]
    async with sessions() as session:
        assert (await session.get(CabAlert, item["id"])).label == "bearing"


async def test_crash_after_sending_repeats_the_alarm(telegram, fleet, bot, send, sessions):
    await fleet.send(alarm("1-2"))

    async def crash(make_request, bot, method):
        await make_request(bot, method)
        raise Killed

    bot.session.middleware(crash)
    with pytest.raises(Killed):
        await send()
    assert await states(sessions) == ["queued"]
    bot.session.middleware.unregister(crash)
    await send()
    assert await states(sessions) == ["sent"]
    assert len(texts(telegram)) == 2


@pytest.mark.parametrize(
    "error",
    [
        ApiError("Bad Gateway", 502),
        ApiError("Internal Server Error: restart", 500),
        ApiError("Unauthorized", 401),
        ApiError("Too Many Requests", 429),
    ],
)
async def test_trouble_in_telegram_keeps_the_alarm(telegram, fleet, send, sessions, error):
    await fleet.send(alarm("1-2"), alarm("1-3"))
    telegram.fail_next("sendMessage", error)
    assert await send()
    assert await states(sessions) == ["queued", "queued"]
    while await send():
        pass
    assert await states(sessions) == ["sent", "sent"]


async def test_alarm_waits_while_there_is_no_network(telegram, fleet, send, sessions, monkeypatch):
    await fleet.send(alarm("1-2"))
    await telegram.stop()
    pauses = []

    async def note(seconds):
        pauses.append(seconds)

    monkeypatch.setattr(alarms.asyncio, "sleep", note)
    assert await send()
    assert await states(sessions) == ["queued"]
    assert pauses == [alarms.PAUSE]


async def test_flood_limit_is_respected_and_other_work_goes_on(telegram, fleet, bot, sessions, settings):
    await fleet.send(alarm("1-2"))
    telegram.fail_next("sendMessage", ApiError("Too Many Requests: retry after 1", 429, retry_after=1))
    steps = Worker(bot, sessions, settings, None)
    ticks = 0

    async def other_step():
        nonlocal ticks
        ticks += 1
        return False

    steps.convert_next = steps.publish_waiting = steps.draw_due_cards = other_step
    other_step.__name__ = "other_step"
    started = asyncio.get_running_loop().time()
    task = asyncio.create_task(steps.run())
    try:
        await shown(telegram)
    finally:
        task.cancel()
    assert asyncio.get_running_loop().time() - started >= 1
    assert [method for method, _ in telegram.calls].count("sendMessage") == 2
    assert ticks > 30


@pytest.mark.parametrize("reason", ["chat not found", "bot was kicked from the group chat"])
async def test_wrong_chat_is_named_in_the_log(telegram, fleet, send, sessions, settings, caplog, reason):
    await fleet.send(alarm("1-2"))
    if reason == "chat not found":
        settings.alarm_chat_id = -999
    else:
        telegram.fail_next("sendMessage", ApiError(reason, 403))
    await send()
    assert await states(sessions) == ["failed"]
    [line] = [
        entry.getMessage()
        for entry in caplog.records
        if entry.levelname == "ERROR" and entry.name.startswith("app.")
    ]
    assert "ALARM_CHAT_ID" in line and reason in line
    assert not await send()


async def test_alarms_older_than_a_day_do_not_flood_the_group(telegram, fleet, send, sessions, caplog):
    await fleet.send(*[alarm(f"1-{number}") for number in range(2, 22)])
    async with sessions() as session:
        await session.execute(update(CabRecord).values(received_at=ago(hours=25)))
        await session.commit()
    # Measured long ago too, but the server has only just got it from the queue of the cab.
    await fleet.send(alarm("1-30", tractor="LATE", ts="2026-12-20T12:30:00Z"))
    while await send():
        pass
    [text] = texts(telegram)
    assert "LATE" in text and "20.12 О 14:30" in text
    assert await states(sessions) == ["failed"] * 20 + ["sent"]
    assert "waited for Telegram too long: 20" in caplog.text


async def test_nothing_is_sent_without_a_group(telegram, fleet, send, sessions, settings):
    settings.alarm_chat_id = None
    await fleet.send(alarm("1-2"))
    assert not await send()
    assert await states(sessions) == ["dry_run"]


# Answers


async def test_second_mechanic_corrects_the_answer(telegram, fleet, running, sessions):
    await fleet.send(alarm("1-2"))
    before = (await shown(telegram)).text
    first = telegram.press(PETRO, "Підшипник", group=GROUP)
    assert await answered(telegram, first) == {"text": "Записано: Підшипник", "show_alert": False}
    await eventually(lambda: texts(telegram) == [f"{before}\nВідповідь: Підшипник (@petro_m)"])
    assert await answer_of(sessions) == ("bearing", "tg:petro_m")

    telegram.press(OLENA, "Гальмо", group=GROUP)
    await eventually(lambda: texts(telegram) == [f"{before}\nВідповідь: Гальмо (Олена Коваль)"])
    assert await answer_of(sessions) == ("brake_caliper", "tg:Олена Коваль")
    assert telegram.from_bot(GROUP)[0].labels == BUTTONS
    async with sessions() as session:
        assert not await session.scalar(select(func.count()).select_from(User))


async def test_answer_is_shown_after_telegram_slows_down(telegram, fleet, running, sessions, monkeypatch):
    monkeypatch.setattr(alarms, "RETRIES", (0.05, 0.05, 0.05))
    await fleet.send(alarm("1-2"))
    await shown(telegram)
    slow = ApiError("Too Many Requests: retry after 3", 429, 3)
    telegram.fail_next("answerCallbackQuery", slow)
    for _ in range(2):
        telegram.fail_next("editMessageText", slow)
    telegram.press(PETRO, "Гальмо", group=GROUP)
    await eventually(lambda: "Відповідь: Гальмо (@petro_m)" in texts(telegram)[0])
    assert await answer_of(sessions) == ("brake_caliper", "tg:petro_m")


async def test_answer_is_saved_when_the_message_cannot_be_changed(telegram, fleet, running, sessions, caplog):
    await fleet.send(alarm("1-2"))
    await shown(telegram)
    telegram.fail_next("editMessageText", ApiError("message can't be edited"))
    assert (await answered(telegram, telegram.press(PETRO, "Хибна тривога", group=GROUP)))["text"]
    assert await answer_of(sessions) == ("false_alarm", "tg:petro_m")
    # The next press works, so the bot has not stopped on the refusal.
    telegram.press(PETRO, "Підшипник", group=GROUP)
    await eventually(lambda: "Відповідь: Підшипник" in texts(telegram)[0])
    assert not [
        entry for entry in caplog.records if entry.levelname == "ERROR" and entry.name.startswith("app.")
    ]


@pytest.mark.parametrize(
    "data",
    ["lbl:", "lbl:1", "lbl:one:bearing", "lbl:1:bearing:2", "lbl:1:unreviewed", "lbl:1:x", "lbl:-1:bearing"]
    + ["lbl:99999999999999999999999:bearing", "lbl:777:bearing"],
)
async def test_forged_answers_change_nothing(telegram, fleet, running, sessions, caplog, data):
    await fleet.send(alarm("1-2"))
    message = await shown(telegram)
    before = message.text
    answer = await answered(telegram, telegram.press_data(PETRO, message.id, data, group=GROUP))
    expected = "Цієї тривоги вже немає." if "777" in data else "Такої відповіді немає."
    assert answer == {"text": expected, "show_alert": True}
    assert await answer_of(sessions) == ("unreviewed", "")
    assert texts(telegram) == [before]
    assert not [
        entry for entry in caplog.records if entry.levelname == "ERROR" and entry.name.startswith("app.")
    ]


@pytest.mark.parametrize("chat_id", [-700, None])
async def test_only_the_group_of_alarms_may_answer(telegram, fleet, running, sessions, chat_id):
    await fleet.send(alarm("1-2"))
    message = await shown(telegram)
    telegram.add_group(-700)
    answer = await answered(telegram, telegram.press_data(PETRO, message.id, "lbl:1:bearing", group=chat_id))
    assert "лише в групі" in answer["text"]
    assert await answer_of(sessions) == ("unreviewed", "")


async def test_answer_in_a_topic(telegram, fleet, running, sessions, settings):
    telegram.add_group(SUPERGROUP, topic=7)
    settings.alarm_chat_id = SUPERGROUP
    await fleet.send(alarm("1-2"))
    await shown(telegram, SUPERGROUP)
    telegram.press(PETRO, "Датчик або кабель", group=SUPERGROUP)
    await eventually(lambda: "Відповідь: Датчик або кабель (@petro_m)" in texts(telegram, SUPERGROUP)[0])
    assert await answer_of(sessions) == ("sensor_cable", "tg:petro_m")


async def test_alarms_follow_a_group_that_became_a_supergroup(telegram, fleet, running, sessions, caplog):
    telegram.upgrade_group(GROUP, SUPERGROUP)
    await fleet.send(alarm("1-2"))
    await shown(telegram, SUPERGROUP)
    telegram.press(PETRO, "Підшипник", group=SUPERGROUP)
    await eventually(lambda: "Відповідь: Підшипник" in texts(telegram, SUPERGROUP)[0])
    assert await answer_of(sessions) == ("bearing", "tg:petro_m")
    assert f"ALARM_CHAT_ID={SUPERGROUP}" in caplog.text
    # The new id is remembered: the old one is not tried again.
    await fleet.send(alarm("1-3", ts="2026-12-20T12:01:00Z"))
    await eventually(lambda: len(texts(telegram, SUPERGROUP)) == 2)
    tried = [int(parameters["chat_id"]) for method, parameters in telegram.calls if method == "sendMessage"]
    assert tried == [GROUP, SUPERGROUP, SUPERGROUP]


async def test_talk_in_the_group_does_not_reach_the_articles(telegram, fleet, running, sessions):
    message_id = telegram.say(PETRO, "Колесо поміняли\n\nУсе добре", group=GROUP)
    telegram.edit(PETRO, message_id, "Колесо поміняли, усе гаразд")
    telegram.say(PETRO, "/start", group=GROUP)
    photo = {"type": "photo", "file_id": telegram.add_file(b"photo")}
    telegram.say(OLENA, caption="Ось підшипник", attachment=photo, group=GROUP)
    await fleet.send(alarm("1-2"))
    await shown(telegram)
    # Updates are handled one by one, so after this answer the ones above are done.
    await answered(telegram, telegram.press(PETRO, "Підшипник", group=GROUP))
    assert len(texts(telegram)) == 1
    async with sessions() as session:
        for table in (User, Draft):
            assert not await session.scalar(select(func.count()).select_from(table))
