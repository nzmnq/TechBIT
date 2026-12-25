"""bot cards"""

import sqlalchemy as sa
from alembic import op

revision = "c3f5a1d7e824"
down_revision = "a7c41e90b2d6"


def upgrade() -> None:
    op.add_column("draft_cards", sa.Column("picture", sa.String(length=64), nullable=True))
    naming = sa.Column("naming_webhook", sa.Boolean(), server_default=sa.false(), nullable=False)
    op.add_column("telegram_chat_states", naming)


def downgrade() -> None:
    # The older bot cannot edit a card with a picture and does not know the new buttons: it draws them again.
    op.execute("UPDATE draft_cards SET message_id = 0 WHERE picture IS NOT NULL")
    op.execute(
        "UPDATE drafts SET card_due_at = now() WHERE status IN ('collecting', 'review', 'failed')"
        " AND id IN (SELECT draft_id FROM draft_cards)"
    )
    op.drop_column("telegram_chat_states", "naming_webhook")
    op.drop_column("draft_cards", "picture")
