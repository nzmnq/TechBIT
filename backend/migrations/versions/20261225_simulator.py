"""mark of the simulator, without the made-up trucks"""

import sqlalchemy as sa
from alembic import op

revision = "e6b2c8d41f37"
down_revision = "d1b86f02c9aa"

# SHA-256 of the public keys that the made-up trucks had. A real cab with the same id has another key.
MADE_UP = {
    "CAB_A1B2C3": "demo-dev-key-cab-01",
    "CAB_D4E5F6": "demo-dev-key-cab-02",
    "CAB_789ABC": "demo-dev-key-cab-03",
    "CAB_DEF012": "demo-dev-key-cab-04",
}


def upgrade() -> None:
    op.add_column("cabs", sa.Column("simulated", sa.Boolean(), server_default=sa.false(), nullable=False))
    connection = op.get_bind()
    for dev_id, key in MADE_UP.items():
        known = "SELECT dev_id FROM cabs WHERE dev_id = :dev_id AND key_hash = encode(sha256(:key), 'hex')"
        own = {"dev_id": dev_id, "key": key.encode()}
        for table in ("cab_alerts", "cab_hitches", "cab_records", "cabs"):
            connection.execute(sa.text(f"DELETE FROM {table} WHERE dev_id IN ({known})"), own)


def downgrade() -> None:
    op.drop_column("cabs", "simulated")
