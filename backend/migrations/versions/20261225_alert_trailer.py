"""trailer of an alarm, as the server knew it then"""

import sqlalchemy as sa
from alembic import op

revision = "f2a90c4b7e13"
down_revision = "e6b2c8d41f37"


def upgrade() -> None:
    op.add_column("cab_alerts", sa.Column("trailer", sa.String(length=16), nullable=True))
    op.execute(
        "UPDATE cab_alerts SET trailer = cab_records.trailer"
        " FROM cab_records WHERE cab_records.id = cab_alerts.record_id"
    )
    op.alter_column("cab_alerts", "trailer", nullable=False)


def downgrade() -> None:
    op.drop_column("cab_alerts", "trailer")
