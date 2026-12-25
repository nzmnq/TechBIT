"""question whether a file is a new article"""

import sqlalchemy as sa
from alembic import op

revision = "b7d04e9a3c16"
down_revision = "f2a90c4b7e13"


def upgrade() -> None:
    op.add_column("drafts", sa.Column("asks_draft_id", sa.Integer(), nullable=True))
    name = op.f("fk_drafts_asks_draft_id_drafts")
    op.create_foreign_key(name, "drafts", "drafts", ["asks_draft_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    # The older bot does not know the question: it draws these cards again, with the usual buttons.
    op.execute(
        "UPDATE drafts SET card_due_at = now() WHERE status = 'collecting' AND asks_draft_id IS NOT NULL"
    )
    op.drop_column("drafts", "asks_draft_id")
