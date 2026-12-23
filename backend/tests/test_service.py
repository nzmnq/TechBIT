import pytest

from app.articles import service
from app.articles.models import BlockKind, MediaState, Status
from app.articles.service import DraftError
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
