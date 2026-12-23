"""media attempts"""

import sqlalchemy as sa
from alembic import op

revision = "a7c41e90b2d6"
down_revision = "5d88249e573d"


def upgrade() -> None:
    attempts = sa.Column("media_attempts", sa.Integer(), server_default="0", nullable=False)
    op.add_column("draft_blocks", attempts)


def downgrade() -> None:
    op.drop_column("draft_blocks", "media_attempts")
