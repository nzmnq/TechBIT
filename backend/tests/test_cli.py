import asyncio
import io
import sys

import pytest
from sqlalchemy import select

from app import cli
from app.fleet import auth
from app.hooks.service import HookError, authenticate, create_webhook, revoke
from app.users.models import Role, User

PASSWORD, NEW_PASSWORD = "зелений-причіп-7", "синя-кабіна-2026"


async def call(*argv: str) -> None:
    await cli.run(cli.parse(list(argv)))


@pytest.fixture
def typed(monkeypatch):
    """Gives a command the lines that a program sends to it."""
    return lambda text: monkeypatch.setattr(sys, "stdin", io.StringIO(text))


async def test_admin_is_created_promoted_and_kept(sessions, capsys):
    async with sessions() as session:
        session.add(User(telegram_id=20, name="Олена", role=Role.PENDING))
        await session.commit()
    author = cli.SITE_AUTHORS[0]
    await call("admin", "10", "--author", author, "--name", "Назар")
    await call("admin", "10")
    await call("admin", "20")
    await call("admin", "30")
    async with sessions() as session:
        people = await session.scalars(select(User).order_by(User.telegram_id))
        assert [(user.telegram_id, user.name, user.role, user.site_author) for user in people] == [
            (10, "Назар", Role.ADMIN, author),
            (20, "Олена", Role.ADMIN, None),
            (30, "Адміністратор", Role.ADMIN, None),
        ]
    capsys.readouterr()
    await call("users")
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 3
    assert f"Назар  адміністратор  Telegram 10  підпис: {author}" in lines[1]


async def test_webhooks(sessions, capsys):
    await call("webhook", "create", "Бот новин")
    output = capsys.readouterr().out
    url = next(line for line in output.splitlines() if line.startswith("http"))
    webhook_id, token = url.split("/")[-2:]
    assert f"curl '{url}'" in output
    async with sessions() as session:
        assert await authenticate(session, webhook_id, token)

    await call("webhook", "list")
    output = capsys.readouterr().out
    assert webhook_id in output and "Бот новин" in output and token not in output

    await call("webhook", "revoke", webhook_id)
    assert "вимкнено" in capsys.readouterr().out
    async with sessions() as session:
        assert await authenticate(session, webhook_id, token) is None
    with pytest.raises(HookError):
        await call("webhook", "revoke", webhook_id)
    await call("webhook", "list")
    assert "ще немає" in capsys.readouterr().out


async def test_access_is_taken_away_and_given_back(sessions, capsys):
    async with sessions() as session:
        person = User(telegram_id=20, name="Олена", role=Role.ADMIN)
        session.add_all([person, User(telegram_id=30, name="Ігор", role=Role.PENDING)])
        await session.flush()
        own, _ = await create_webhook(session, "Її вебхук", person)
        revoked, _ = await create_webhook(session, "Вимкнений", person)
        other, _ = await create_webhook(session, "Чужий", None)
        await revoke(session, revoked.id)
        await session.commit()

    async def role(telegram_id: int) -> Role:
        async with sessions() as session:
            return await session.scalar(select(User.role).where(User.telegram_id == telegram_id))

    await call("block", "20")
    output = capsys.readouterr().out
    assert await role(20) is Role.BLOCKED
    assert "Олена (Telegram 20) більше не має доступу" in output and "app.cli unblock 20" in output
    assert "Її вебхук" in output
    assert f"docker compose exec api python -m app.cli webhook revoke {own.id}\n" in output
    assert str(revoked.id) not in output and str(other.id) not in output

    await call("unblock", "20")
    assert await role(20) is Role.AUTHOR
    assert "знову автор" in capsys.readouterr().out
    await call("block", "30")
    assert "Вебхуки" not in capsys.readouterr().out

    for argv, words in (
        (("unblock", "20"), "не заблоковано, роль зараз: автор"),
        (("block", "99"), "Такої людини"),
        (("unblock", "99"), "Такої людини"),
    ):
        with pytest.raises(cli.CliError, match=words):
            await call(*argv)


async def test_dispatcher_gets_in_until_removed(sessions, typed, capsys):
    async def log_in(password: str) -> str | None:
        async with sessions() as session:
            token = await auth.log_in(session, "olena", password)
            await session.commit()
            return token

    async def who(token: str) -> str | None:
        async with sessions() as session:
            return await auth.who(session, token)

    await call("dispatcher", "list")
    assert capsys.readouterr().out == "Диспетчерів ще немає.\n"

    typed(PASSWORD + "\r\n")
    await call("dispatcher", "add", " olena ")
    added = capsys.readouterr()
    assert added.out == "olena може входити в панель: http://panel.localhost/panel/\n"
    token = await log_in(PASSWORD)
    assert await who(token) == "olena"

    typed(NEW_PASSWORD + "\n")
    await call("dispatcher", "add", "olena")
    changed = capsys.readouterr()
    assert "новий пароль, попередні входи завершено" in changed.out
    assert not any(word in "".join(added + changed) for word in (PASSWORD, NEW_PASSWORD))
    assert await who(token) is None
    assert await log_in(PASSWORD) is None
    token = await log_in(NEW_PASSWORD)

    await call("dispatcher", "list")
    [line] = capsys.readouterr().out.splitlines()
    assert line.startswith("olena  створено ")

    await call("dispatcher", "remove", " olena ")
    assert capsys.readouterr().out == "olena більше не може входити в панель.\n"
    assert await who(token) is None
    assert await log_in(NEW_PASSWORD) is None
    with pytest.raises(cli.CliError, match="Такого диспетчера немає"):
        await call("dispatcher", "remove", "olena")


async def test_refused_password_changes_nothing(sessions, typed, capsys):
    for text in ("коротке", ""):
        typed(text)
        with pytest.raises(auth.AuthError, match="закороткий: потрібно щонайменше 10 знаків"):
            await call("dispatcher", "add", "olena")
    await call("dispatcher", "list")
    assert "ще немає" in capsys.readouterr().out


async def test_password_is_asked_twice_and_hidden(sessions, typed, monkeypatch, capsys):
    typed("this text is not read")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    answers = [PASSWORD, "описка-в-паролі", PASSWORD, PASSWORD]
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: answers.pop(0))
    with pytest.raises(cli.CliError, match="не збігаються"):
        await call("dispatcher", "add", "olena")
    await call("dispatcher", "add", "olena")
    assert not answers
    assert "olena може входити" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argv", "words"),
    [
        ([], "не вистачає: команда"),
        (["admin", "-100200"], "потрібен числовий id"),
        (["admin", "abc"], "потрібен числовий id"),
        (["block", "abc"], "потрібен числовий id"),
        (["admin", "1", "--author", "nobody"], "немає варіанта 'nobody'"),
        (["webhook", "revoke", "1"], "потрібен id з команди"),
        (["webhook", "--help"], "створити вебхук"),
        (["dispatcher", "add"], "не вистачає: login"),
        (["dispatcher", "add", "olena", "пароль"], "зайві аргументи: пароль"),
        (["dispatcher", "--help"], "дати їй новий пароль"),
    ],
)
def test_help_and_mistakes_are_in_ukrainian(capsys, argv, words):
    with pytest.raises(SystemExit):
        cli.parse(argv)
    output = "".join(capsys.readouterr())
    assert words in output
    assert "використання: python -m app.cli" in output


async def test_module_runs(sessions):
    async def run(*argv: str, text: str = "") -> tuple[int, str]:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.cli",
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await process.communicate(text.encode())
        return process.returncode, output.decode()

    assert await run("users") == (0, "Користувачів ще немає.\n")
    code, output = await run("webhook", "revoke", "00000000-0000-4000-8000-000000000000")
    assert (code, output) == (1, "Помилка: Такого вебхука немає або його вже вимкнено.\n")
    code, output = await run("block", "99")
    assert (code, output) == (1, "Помилка: Такої людини в списку немає. Усіх показує команда users.\n")
    code, output = await run("dispatcher", "add", "olena", text="коротке\n")
    assert (code, output) == (1, "Помилка: Пароль закороткий: потрібно щонайменше 10 знаків.\n")
