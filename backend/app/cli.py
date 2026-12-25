"""Commands for the server owner: docker compose exec api python -m app.cli --help"""

import argparse
import asyncio
import getpass
import secrets
import sys
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.articles.rules import SITE_AUTHORS
from app.config import get_settings
from app.db import make_sessions
from app.fleet import auth
from app.fleet import service as fleet
from app.fleet.models import Dispatcher
from app.hooks import service as hooks
from app.users.models import Role, User

ROLES = {
    Role.ADMIN: "адміністратор",
    Role.AUTHOR: "автор",
    Role.PENDING: "чекає на доступ",
    Role.BLOCKED: "заблокований",
}

# Built-in phrases of argparse. A phrase that is not here stays in English.
PHRASES = {
    "usage: ": "використання: ",
    "positional arguments": "аргументи",
    "options": "параметри",
    "show this help message and exit": "показати цю довідку",
    "argument %(argument_name)s: %(message)s": "%(argument_name)s: %(message)s",
    "expected one argument": "потрібне одне значення",
    "the following arguments are required: %s": "не вистачає: %s",
    "unrecognized arguments: %s": "зайві аргументи: %s",
    "invalid choice: %(value)r (choose from %(choices)s)": "немає варіанта %(value)r, є такі: %(choices)s",
    "%(prog)s: error: %(message)s\n": "Помилка: %(message)s\n",
}


class CliError(Exception):
    """A refusal with a text that can be shown to the person."""


def _telegram_id(value: str) -> int:
    # Negative numbers are groups and channels.
    if not value.isdecimal() or not 0 < int(value) < 2**52:
        raise argparse.ArgumentTypeError("потрібен числовий id людини в Telegram, наприклад 123456789")
    return int(value)


def _webhook_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise argparse.ArgumentTypeError("потрібен id з команди webhook list") from None


def _time(value: datetime | None) -> str:
    return f"{value.astimezone(get_settings().tz):%d.%m.%Y %H:%M}" if value else "ще ні"


async def admin(session: AsyncSession, args: argparse.Namespace) -> None:
    user = await session.scalar(select(User).where(User.telegram_id == args.telegram_id))
    if user is None:
        user = User(telegram_id=args.telegram_id, name="Адміністратор")
        session.add(user)
    user.role = Role.ADMIN
    user.name = args.name or user.name
    user.site_author = args.author or user.site_author
    signature = f"підпис на сайті: {user.site_author}" if user.site_author else "підпис на сайті: команда"
    print(f"{user.name} (Telegram {user.telegram_id}) тепер адміністратор, {signature}.")


async def _known(session: AsyncSession, telegram_id: int) -> User:
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id).with_for_update())
    if user is None:
        raise CliError("Такої людини в списку немає. Усіх показує команда users.")
    return user


async def block(session: AsyncSession, args: argparse.Namespace) -> None:
    user = await _known(session, args.telegram_id)
    user.role = Role.BLOCKED
    print(f"{user.name} (Telegram {user.telegram_id}) більше не має доступу до бота.")
    print(f"Повернути доступ: docker compose exec bot python -m app.cli unblock {user.telegram_id}")
    webhooks = await hooks.list_created_by(session, user)
    if webhooks:
        print("\nВебхуки, які створила ця людина, ще працюють. Щоб вимкнути їх, виконайте:")
    for webhook in webhooks:
        # The name on its own line: only the command is meant to be copied.
        print(f"\n«{webhook.name}»\ndocker compose exec api python -m app.cli webhook revoke {webhook.id}")


async def unblock(session: AsyncSession, args: argparse.Namespace) -> None:
    user = await _known(session, args.telegram_id)
    if user.role is not Role.BLOCKED:
        raise CliError(f"{user.name} не заблоковано, роль зараз: {ROLES[user.role]}.")
    user.role = Role.AUTHOR
    print(f"{user.name} (Telegram {user.telegram_id}) знову автор і може пропонувати статті.")


async def users(session: AsyncSession, args: argparse.Namespace) -> None:
    people = list(await session.scalars(select(User).order_by(User.id)))
    if not people:
        print("Користувачів ще немає.")
    for user in people:
        telegram, author = f"Telegram {user.telegram_id or '-'}", f"підпис: {user.site_author or 'команда'}"
        print(user.id, user.name, ROLES[user.role], telegram, author, sep="  ")


async def webhook_create(session: AsyncSession, args: argparse.Namespace) -> None:
    webhook, url = await hooks.create_webhook(session, args.name, None)
    print(f"""Вебхук «{webhook.name}» створено. Адреса (її видно лише зараз, збережіть):

{url}

Хто знає цю адресу, той може надсилати дописи. На сайт вони потрапляють лише після перевірки.

Допис з текстом:
curl '{url}' \\
  -H 'Content-Type: application/json' \\
  -d '{{"username": "Бот", "content": "Заголовок\\n\\nТекст статті."}}'

Допис з фото:
curl '{url}' \\
  -F 'title=Заголовок' -F 'content=Текст статті.' -F 'file=@photo.jpg'""")


async def webhook_list(session: AsyncSession, args: argparse.Namespace) -> None:
    webhooks = await hooks.list_active(session)
    if not webhooks:
        print("Вебхуків ще немає.")
    for webhook in webhooks:
        created, used = _time(webhook.created_at), _time(webhook.last_used_at)
        print(webhook.id, webhook.name, f"створено {created}", f"останній допис: {used}", sep="  ")


async def webhook_revoke(session: AsyncSession, args: argparse.Namespace) -> None:
    webhook = await hooks.revoke(session, args.id)
    print(f"Вебхук «{webhook.name}» вимкнено. Його адреса більше не працює.")


def _ask_password() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass(f"Пароль, від {auth.MIN_PASSWORD} знаків (на екрані його не видно): ")
    if getpass.getpass("Ще раз: ") != password:
        raise CliError("Паролі не збігаються.")
    return password


async def dispatcher_add(session: AsyncSession, args: argparse.Namespace) -> None:
    created = await auth.set_password(session, args.login, _ask_password())
    done = "може входити в панель" if created else "має новий пароль, попередні входи завершено"
    print(f"{args.login.strip()} {done}: {get_settings().panel_url.rstrip('/')}/panel/")


async def dispatcher_list(session: AsyncSession, args: argparse.Namespace) -> None:
    people = list(await session.scalars(select(Dispatcher).order_by(Dispatcher.login)))
    if not people:
        print("Диспетчерів ще немає.")
    for person in people:
        print(person.login, f"створено {_time(person.created_at)}", sep="  ")


async def dispatcher_remove(session: AsyncSession, args: argparse.Namespace) -> None:
    login = args.login.strip()
    removed = await session.execute(delete(Dispatcher).where(Dispatcher.login == login))
    if not removed.rowcount:
        raise CliError("Такого диспетчера немає. Усіх показує команда dispatcher list.")
    print(f"{login} більше не може входити в панель.")


async def simulator(session: AsyncSession, args: argparse.Namespace) -> None:
    key = secrets.token_hex(16)
    await fleet.add_simulator(session, args.dev_id, key)
    await session.commit()  # before the file: with a key from it the simulator can start at once
    args.key_file.write_text(key)
    print(f"Екран {args.dev_id} симулятора має новий ключ.")


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    argparse._ = lambda phrase: PHRASES.get(phrase, phrase)
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Керування бекендом TechBIT.")
    commands = parser.add_subparsers(metavar="команда", dest="command", required=True)

    command = commands.add_parser("admin", help="додати адміністратора або підвищити користувача")
    command.add_argument("telegram_id", type=_telegram_id, help="id людини в Telegram, його показує бот")
    command.add_argument("--author", choices=SITE_AUTHORS, help="чиїм ім'ям підписувати статті на сайті")
    command.add_argument("--name", metavar="ІМ'Я", help="ім'я людини")
    command.set_defaults(run=admin)

    command = commands.add_parser("block", help="забрати доступ до бота")
    command.add_argument("telegram_id", type=_telegram_id, help="id людини в Telegram, його показує users")
    command.set_defaults(run=block)

    command = commands.add_parser("unblock", help="повернути доступ, людина знову стане автором")
    command.add_argument("telegram_id", type=_telegram_id, help="id людини в Telegram, його показує users")
    command.set_defaults(run=unblock)

    command = commands.add_parser("users", help="показати всіх користувачів")
    command.set_defaults(run=users)

    dispatcher = commands.add_parser("dispatcher", help="люди, які входять у панель диспетчера")
    actions = dispatcher.add_subparsers(metavar="дія", dest="action", required=True)
    command = actions.add_parser("add", help="додати людину або дати їй новий пароль")
    command.add_argument("login", help="логін для входу")
    command.set_defaults(run=dispatcher_add)
    command = actions.add_parser("list", help="показати всіх")
    command.set_defaults(run=dispatcher_list)
    command = actions.add_parser("remove", help="забрати доступ")
    command.add_argument("login", help="логін з команди dispatcher list")
    command.set_defaults(run=dispatcher_remove)

    command = commands.add_parser("simulator", help="дати симулятору екран і новий ключ (запускає Docker)")
    command.add_argument("key_file", type=Path, help="куди записати ключ")
    command.add_argument("--dev-id", default="CAB_C30001", help="id екрана в tools/device_sim")
    command.set_defaults(run=simulator)

    webhook = commands.add_parser("webhook", help="адреси, на які програми надсилають дописи")
    actions = webhook.add_subparsers(metavar="дія", dest="action", required=True)
    command = actions.add_parser("create", help="створити вебхук і показати його адресу")
    command.add_argument("name", help="назва, нею підписуються дописи без власного підпису")
    command.set_defaults(run=webhook_create)
    command = actions.add_parser("list", help="показати вебхуки, які працюють")
    command.set_defaults(run=webhook_list)
    command = actions.add_parser("revoke", help="вимкнути вебхук назавжди")
    command.add_argument("id", type=_webhook_id, help="id з команди webhook list")
    command.set_defaults(run=webhook_revoke)
    return parser.parse_args(argv)


async def run(args: argparse.Namespace) -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with make_sessions(engine)() as session:
            await args.run(session, args)
            await session.commit()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(run(parse()))
    except (CliError, hooks.HookError, auth.AuthError, fleet.FleetError) as error:
        sys.exit(f"Помилка: {error}")
