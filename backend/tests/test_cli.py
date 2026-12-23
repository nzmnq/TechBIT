import asyncio
import sys

import pytest
from sqlalchemy import select

from app import cli
from app.hooks.service import HookError, authenticate
from app.users.models import Role, User


async def call(*argv: str) -> None:
    await cli.run(cli.parse(list(argv)))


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


@pytest.mark.parametrize(
    ("argv", "words"),
    [
        ([], "не вистачає: команда"),
        (["admin", "-100200"], "потрібен числовий id"),
        (["admin", "abc"], "потрібен числовий id"),
        (["admin", "1", "--author", "nobody"], "немає варіанта 'nobody'"),
        (["webhook", "revoke", "1"], "потрібен id з команди"),
        (["webhook", "--help"], "створити вебхук"),
    ],
)
def test_help_and_mistakes_are_in_ukrainian(capsys, argv, words):
    with pytest.raises(SystemExit):
        cli.parse(argv)
    output = "".join(capsys.readouterr())
    assert words in output
    assert "використання: python -m app.cli" in output


async def test_module_runs(sessions):
    async def run(*argv: str) -> tuple[int, str]:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.cli",
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await process.communicate()
        return process.returncode, output.decode()

    assert await run("users") == (0, "Користувачів ще немає.\n")
    code, output = await run("webhook", "revoke", "00000000-0000-4000-8000-000000000000")
    assert (code, output) == (1, "Помилка: Такого вебхука немає або його вже вимкнено.\n")
