"""The media queue without Telegram. The rest of the worker is tested together with the bot."""

import asyncio
import os

import pytest

from app.articles import media, service
from app.articles.media import Converted, SlowMedia
from app.articles.models import Block, BlockKind, Draft, MediaState, Status
from app.telegram.worker import GAVE_UP, NOT_TRIED, Worker
from app.users.models import Role, User

PHOTO, VIDEO = BlockKind.PHOTO, BlockKind.VIDEO


class Killed(BaseException):
    """Like the end of the process: no handler of ordinary errors sees it."""


@pytest.fixture
def worker(sessions, settings) -> Worker:
    return Worker(None, sessions, settings, None)


@pytest.fixture
def new_draft(sessions, settings):
    async def create(*kinds: BlockKind) -> int:
        async with sessions() as session:
            draft = await service.create(session)
            (settings.media_dir / str(draft.id)).mkdir()
            for number, kind in enumerate(kinds, 1):
                source = f"{draft.id}/in-{number}"
                (settings.media_dir / source).write_text("data")
                service.add_media(draft, kind, source_path=source)
            await session.commit()
            return draft.id

    return create


@pytest.fixture
def converter(monkeypatch):
    """Replaces the conversion. `behaviour` gives an error for a source file, if there must be one."""

    def install(behaviour) -> list[str]:
        calls = []

        async def convert(kind, source, media_dir, stem) -> Converted:
            calls.append(stem)
            if error := behaviour(stem):
                raise error
            return Converted(f"{stem}.webp", None, 10, 10)

        monkeypatch.setattr(media, "convert", convert)
        return calls

    return install


async def blocks_of(sessions, draft_id: int) -> list[Block]:
    async with sessions() as session:
        return (await service.get(session, draft_id)).blocks


async def test_file_that_kills_the_process_is_given_up(worker, sessions, settings, new_draft, converter):
    bad, good = await new_draft(PHOTO), await new_draft(PHOTO)
    calls = converter(lambda stem: Killed() if stem == f"{bad}/1" else None)
    for _ in range(2):
        with pytest.raises(Killed):
            await worker.convert_next()
        assert (await blocks_of(sessions, bad))[0].media_state is MediaState.PENDING
    while await worker.convert_next():
        pass
    assert calls == [f"{bad}/1", f"{bad}/1", f"{good}/2"]
    block = (await blocks_of(sessions, bad))[0]
    assert (block.media_state, block.media_error, block.source_path) == (MediaState.FAILED, GAVE_UP, None)
    assert (await blocks_of(sessions, good))[0].media_state is MediaState.READY
    assert not list(settings.media_dir.glob("*/in-*"))
    async with sessions() as session:
        assert (await session.get(Draft, bad)).card_due_at


async def test_ordinary_stops_do_not_use_up_attempts(worker, sessions, new_draft, monkeypatch):
    draft_id = await new_draft(VIDEO)
    started = asyncio.Event()

    async def endless(*arguments):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(media, "convert", endless)
    for _ in range(3):
        started.clear()
        task = asyncio.create_task(worker.convert_next())
        await started.wait()
        assert (await blocks_of(sessions, draft_id))[0].media_attempts == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    block = (await blocks_of(sessions, draft_id))[0]
    assert (block.media_state, block.media_attempts) == (MediaState.PENDING, 0)


@pytest.mark.parametrize("removed", [False, True])
@pytest.mark.parametrize(("slow", "other"), [(VIDEO, PHOTO), (PHOTO, VIDEO)])
async def test_after_a_slow_file_similar_ones_are_skipped(
    worker, sessions, settings, new_draft, converter, monkeypatch, slow, other, removed
):
    first, second = await new_draft(slow, other, slow, slow), await new_draft(slow)
    calls = converter(lambda stem: SlowMedia("Задовго") if stem == f"{first}/1" else None)
    if removed:
        # The author takes the slow file out while it is being converted.
        convert = media.convert

        async def convert_removed(kind, source, media_dir, stem):
            if stem == f"{first}/1":
                async with sessions() as session:
                    draft = await service.get(session, first, lock=True)
                    draft.blocks.remove(draft.blocks[0])
                    await session.commit()
            return await convert(kind, source, media_dir, stem)

        monkeypatch.setattr(media, "convert", convert_removed)
    while await worker.convert_next():
        pass
    assert calls == [f"{first}/1", f"{first}/2", f"{second}/5"]
    found = [(block.media_state, block.media_error) for block in await blocks_of(sessions, first)]
    expected = [
        (MediaState.FAILED, "Задовго"),
        (MediaState.READY, None),
        (MediaState.FAILED, NOT_TRIED),
        (MediaState.FAILED, NOT_TRIED),
    ]
    assert found == (expected[1:] if removed else expected)
    assert not list(settings.media_dir.glob("*/in-*"))


async def test_file_is_not_downloaded_when_there_is_no_space(worker, sessions, settings):
    async with sessions() as session:
        author = User(name="Автор", role=Role.AUTHOR, telegram_id=2)
        full, draft = [await service.create(session, author=author) for _ in range(2)]
        full.status = Status.REVIEW
        (settings.media_dir / str(full.id)).mkdir()
        (settings.media_dir / f"{full.id}/1.mp4").touch()
        os.truncate(settings.media_dir / f"{full.id}/1.mp4", service.MAX_STORED + 1)
        service.add_media(draft, VIDEO, telegram_file_id="file")
        await session.commit()
    await worker.convert_next()  # there is no bot, so an attempt to download would be another error
    block = (await blocks_of(sessions, draft.id))[0]
    assert block.media_state is MediaState.FAILED and "до 1 ГБ" in block.media_error
