import os

import pytest

from app.articles import service
from app.articles.models import BlockKind, MediaState, Status
from app.articles.service import DraftError
from app.hooks.models import Webhook
from app.users.models import Role, User


@pytest.fixture
async def people(sessions):
    async with sessions() as session:
        admin = User(name="Адмін", role=Role.ADMIN, telegram_id=1)
        author = User(name="Автор", role=Role.AUTHOR, telegram_id=2)
        session.add_all([admin, author])
        await session.commit()
    return admin, author


async def test_only_admin_publishes(sessions, people):
    admin, author = people
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(author))
        service.add_text(draft, "Заголовок")
        with pytest.raises(DraftError):
            await service.approve(session, draft, author)
        await service.submit(session, draft, author)
        await service.approve(session, draft, admin)
        assert draft.status is Status.PUBLISHING
        with pytest.raises(DraftError):
            await service.approve(session, draft, admin)
        await session.commit()


async def test_author_cannot_touch_foreign_draft(sessions, people):
    admin, author = people
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(admin))
        service.add_text(draft, "Текст")
        for action in (service.delete, service.remove_last, service.submit):
            with pytest.raises(DraftError):
                await action(session, draft, author)


async def test_blocks_keep_order_and_album_stays_above_its_text(sessions, people):
    admin, _ = people
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(admin))
        service.add_text(draft, "Перший")
        service.add_media(draft, BlockKind.PHOTO, album="a", telegram_file_id="1")
        service.add_text(draft, "Підпис альбому", album="a")
        service.add_media(draft, BlockKind.PHOTO, album="a", telegram_file_id="2")
        service.add_text(draft, "Останній")
        await session.commit()
        draft_id = draft.id
    async with sessions() as session:
        draft = await service.get(session, draft_id)
        assert [b.text or b.telegram_file_id for b in draft.blocks] == [
            "Перший", "1", "2", "Підпис альбому", "Останній",
        ]  # fmt: skip
        assert draft.card_due_at and draft.card_resend


async def test_photos_with_one_position_change_places(sessions, people):
    """Photos of an album that come after its text have the same position."""
    admin, _ = people
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(admin))
        service.add_media(draft, BlockKind.PHOTO, album="a", telegram=(1, 1), telegram_file_id="1")
        service.add_text(draft, "Текст альбому", album="a", telegram=(1, 1))
        for number in (2, 3):
            source = {"telegram": (1, number), "telegram_file_id": str(number)}
            service.add_media(draft, BlockKind.PHOTO, album="a", **source)
        service.add_media(draft, BlockKind.PHOTO, telegram=(1, 4), telegram_file_id="4")
        await session.commit()
        ids = {block.telegram_file_id: block.id for block in draft.blocks}
        draft_id = draft.id
    async with sessions() as session:
        draft = await service.get(session, draft_id)
        assert [b.telegram_file_id for b in draft.blocks] == ["1", "2", "3", None, "4"]
        assert draft.blocks[1].position == draft.blocks[2].position
        await service.swap_photos(session, draft, admin, ids["2"], ids["4"])
        await session.commit()
        seen = [(b.telegram_file_id, b.album) for b in draft.blocks]
    async with sessions() as session:
        draft = await service.get(session, draft_id)
        # An album is a part of the place.
        assert [(b.telegram_file_id, b.album) for b in draft.blocks] == seen
        assert seen == [("1", "a"), ("4", "a"), ("3", "a"), (None, "a"), ("2", None)]


async def test_drafts_that_do_not_fit_together_stay_apart(sessions, people, monkeypatch):
    admin, _ = people
    monkeypatch.setattr(service, "MAX_BLOCKS", 3)
    async with sessions() as session:
        older = await service.create(session, author=await session.merge(admin))
        newer, _ = await service.set_apart(session, older, [])
        for draft in (older, newer):
            service.add_text(draft, "Перший")
            service.add_text(draft, "Другий")
        await session.commit()
        ids = older.id, newer.id
    async with sessions() as session:
        with pytest.raises(DraftError, match="до 3 частин"):
            await service.join(session, await service.get(session, ids[1]), admin)
    async with sessions() as session:
        older, newer = [await service.get(session, draft_id) for draft_id in ids]
        assert [len(draft.blocks) for draft in (older, newer)] == [2, 2]
        assert (newer.status, newer.asks_draft_id) == (Status.COLLECTING, older.id)
        with pytest.raises(DraftError, match="Спершу треба вибрати"):
            await service.approve(session, newer, admin)
        await service.keep_apart(session, newer, admin)
        await service.submit(session, newer, admin)


async def test_pending_media_blocks_publishing(sessions, people):
    admin, _ = people
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(admin))
        block = service.add_media(draft, BlockKind.VIDEO, telegram_file_id="1")
        with pytest.raises(DraftError):
            await service.approve(session, draft, admin)
        block.media_state = MediaState.READY
        await service.approve(session, draft, admin)


async def test_reopen_and_edit(sessions, people):
    admin, _ = people
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(admin))
        service.add_text(draft, "Було", telegram=(1, 5))
        await service.approve(session, draft, admin)
        await service.mark_published(session, draft)
        await session.commit()
        with pytest.raises(DraftError):
            await service.edit_text(session, 1, 5, "Стало")
        await service.reopen(session, draft, admin)
        assert await service.edit_text(session, 1, 5, "Стало") is draft
        assert draft.blocks[0].text == "Стало"
        assert await service.edit_text(session, 1, 6, "Чуже") is None


async def test_admin_publishes_only_what_the_author_can_no_longer_change(sessions, people):
    admin, author = people
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(author))
        service.add_text(draft, "Заголовок")
        with pytest.raises(DraftError, match="на перевірку"):
            await service.approve(session, draft, admin)
        assert draft.status is Status.COLLECTING
        await service.submit(session, draft, admin)
        await service.approve(session, draft, admin)
        await service.mark_failed(session, draft, "Сайт не відповідає")
        await service.approve(session, draft, admin)  # the text is still the same
        await service.mark_published(session, draft)
        await service.reopen(session, draft, admin)
        with pytest.raises(DraftError, match="на перевірку"):
            await service.approve(session, draft, admin)


async def test_text_of_a_draft_is_limited(sessions, people, monkeypatch):
    admin, _ = people
    monkeypatch.setattr(service, "MAX_DRAFT_TEXT", 100)
    async with sessions() as session:
        draft = await service.create(session, author=await session.merge(admin))
        service.add_text(draft, "а" * 60, telegram=(1, 1))
        service.add_text(draft, "б" * 30, telegram=(1, 2))
        for refused in (
            lambda: service.add_text(draft, "в" * 11),
            lambda: service.add_media(draft, BlockKind.PHOTO, caption="в" * 11),
        ):
            with pytest.raises(DraftError, match="до 100 символів, а вийшло б 101"):
                refused()
        service.add_text(draft, "в" * 10)
        with pytest.raises(DraftError, match="вийшло б 101"):
            await service.edit_text(session, 1, 2, "б" * 31)
        assert [len(block.text) for block in draft.blocks] == [60, 30, 10]
        # A draft from the time before the limit can be made shorter step by step.
        monkeypatch.setattr(service, "MAX_DRAFT_TEXT", 50)
        await service.edit_text(session, 1, 1, "а" * 55)
        assert len(draft.blocks[0].text) == 55


async def test_files_of_unpublished_drafts_are_limited(sessions, people, settings):
    admin, author = people
    gigabyte = 1024**3
    async with sessions() as session:
        admin, author = await session.merge(admin), await session.merge(author)
        webhooks = [Webhook(name=name, token_hash="") for name in ("Перший", "Другий")]
        session.add_all(webhooks)
        owners = [{"author": author}, {"author": author}, {"webhook": webhooks[0]}, {"webhook": webhooks[0]}]
        drafts = [await service.create(session, **owner) for owner in owners]
        for draft in drafts:
            folder = settings.media_dir / str(draft.id)
            folder.mkdir()
            (folder / "1.mp4").touch()
            os.truncate(folder / "1.mp4", gigabyte // 2)  # takes no real space

        async def fits(incoming: int, **owner) -> bool:
            try:
                await service.require_space(session, settings.media_dir, incoming=incoming, **owner)
            except DraftError as error:
                assert "до 1 ГБ" in str(error)
                return False
            return True

        for owner in ({"author": author}, {"webhook": webhooks[0]}):
            assert await fits(0, **owner)
            assert not await fits(1, **owner)
        assert await fits(gigabyte, author=admin)
        assert await fits(gigabyte, webhook=webhooks[1])
        drafts[0].status, drafts[2].status = Status.PUBLISHED, Status.DELETED
        assert await fits(gigabyte // 2, author=author)
        assert await fits(gigabyte // 2, webhook=webhooks[0])
        assert not await fits(gigabyte // 2 + 1, author=author)
