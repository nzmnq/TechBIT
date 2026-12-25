"""dispatcher panel: cabs, their records and alarms, firmware, logins"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d1b86f02c9aa"
down_revision = "c3f5a1d7e824"


def upgrade() -> None:
    op.create_table(
        "cab_firmware",
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("sig", sa.String(length=128), nullable=False),
        sa.Column("notes", sa.String(length=240), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("downloads", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_cab_firmware")),
    )
    op.create_index(
        "uq_cab_firmware_active", "cab_firmware", ["active"], unique=True, postgresql_where=sa.text("active")
    )
    op.create_table(
        "cabs",
        sa.Column("dev_id", sa.String(length=24), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=True),
        sa.Column("key_hint", sa.String(length=4), nullable=False),
        sa.Column("fleet_name", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("driver_phone", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("places_erased_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fw", sa.String(length=24), nullable=False),
        sa.Column("tractor", sa.String(length=16), nullable=False),
        sa.Column("trailer", sa.String(length=16), nullable=False),
        sa.Column("lat", sa.Double(), nullable=True),
        sa.Column("lon", sa.Double(), nullable=True),
        sa.Column("kmh", sa.Integer(), nullable=True),
        sa.Column("vbus", sa.Double(), nullable=True),
        sa.Column("severity", sa.Integer(), nullable=False),
        sa.Column("moving_with_red", sa.Boolean(), nullable=False),
        sa.Column("max_temp", sa.Double(), nullable=True),
        sa.Column("max_delta", sa.Double(), nullable=False),
        sa.Column("hottest_wheel", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("muted", sa.Boolean(), nullable=False),
        sa.Column("wheels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_records", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("dev_id", name=op.f("pk_cabs")),
    )
    op.create_table(
        "dispatchers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("login", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dispatchers")),
        sa.UniqueConstraint("login", name=op.f("uq_dispatchers_login")),
    )
    op.create_table(
        "cab_hitches",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("dev_id", sa.String(length=24), nullable=False),
        sa.Column("tractor", sa.String(length=16), nullable=False),
        sa.Column("trailer", sa.String(length=16), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["dev_id"], ["cabs.dev_id"], name=op.f("fk_cab_hitches_dev_id_cabs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cab_hitches")),
    )
    op.create_index(op.f("ix_cab_hitches_dev_id"), "cab_hitches", ["dev_id"], unique=False)
    op.create_table(
        "cab_records",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("dev_id", sa.String(length=24), nullable=False),
        sa.Column("rec_id", sa.String(length=32), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("lat", sa.Double(), nullable=True),
        sa.Column("lon", sa.Double(), nullable=True),
        sa.Column("kmh", sa.Integer(), nullable=True),
        sa.Column("vbus", sa.Double(), nullable=True),
        sa.Column("tractor", sa.String(length=16), nullable=False),
        sa.Column("trailer", sa.String(length=16), nullable=False),
        sa.Column("unbound", sa.Boolean(), nullable=False),
        sa.Column("muted", sa.Boolean(), nullable=False),
        sa.Column("alarm_id", sa.Integer(), nullable=False),
        sa.Column("wheel", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("severity", sa.Integer(), nullable=False),
        sa.Column("max_temp", sa.Double(), nullable=True),
        sa.Column("max_delta", sa.Double(), nullable=False),
        sa.Column("hottest_wheel", sa.String(length=8), nullable=False),
        sa.Column("wheels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["dev_id"], ["cabs.dev_id"], name=op.f("fk_cab_records_dev_id_cabs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cab_records")),
    )
    op.create_index(
        "ix_cab_records_dev_id_measured_at", "cab_records", ["dev_id", "measured_at", "id"], unique=False
    )
    op.create_index("uq_cab_records_dev_id_rec_id", "cab_records", ["dev_id", "rec_id"], unique=True)
    op.create_table(
        "dispatcher_sessions",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("dispatcher_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dispatcher_id"],
            ["dispatchers.id"],
            name=op.f("fk_dispatcher_sessions_dispatcher_id_dispatchers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_dispatcher_sessions")),
    )
    op.create_index(
        op.f("ix_dispatcher_sessions_dispatcher_id"), "dispatcher_sessions", ["dispatcher_id"], unique=False
    )
    op.create_table(
        "cab_alerts",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("dev_id", sa.String(length=24), nullable=False),
        sa.Column("record_id", sa.BigInteger(), nullable=False),
        sa.Column("fleet_name", sa.String(length=64), nullable=False),
        sa.Column("tractor", sa.String(length=16), nullable=False),
        sa.Column("severity", sa.Integer(), nullable=False),
        sa.Column("wheel", sa.String(length=8), nullable=False),
        sa.Column("label", sa.String(length=20), nullable=False),
        sa.Column("note", sa.String(length=240), nullable=False),
        sa.Column("labeled_by", sa.String(length=80), nullable=False),
        sa.Column("labeled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("message", sa.String(length=10), nullable=True),
        sa.ForeignKeyConstraint(["dev_id"], ["cabs.dev_id"], name=op.f("fk_cab_alerts_dev_id_cabs")),
        sa.ForeignKeyConstraint(
            ["record_id"], ["cab_records.id"], name=op.f("fk_cab_alerts_record_id_cab_records")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cab_alerts")),
        sa.UniqueConstraint("record_id", name=op.f("uq_cab_alerts_record_id")),
    )
    op.create_index(op.f("ix_cab_alerts_dev_id"), "cab_alerts", ["dev_id"], unique=False)
    op.create_index(
        "ix_cab_alerts_queued",
        "cab_alerts",
        ["id"],
        unique=False,
        postgresql_where=sa.text("message = 'queued'"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_cab_alerts_queued", table_name="cab_alerts", postgresql_where=sa.text("message = 'queued'")
    )
    op.drop_index(op.f("ix_cab_alerts_dev_id"), table_name="cab_alerts")
    op.drop_table("cab_alerts")
    op.drop_index(op.f("ix_dispatcher_sessions_dispatcher_id"), table_name="dispatcher_sessions")
    op.drop_table("dispatcher_sessions")
    op.drop_index("uq_cab_records_dev_id_rec_id", table_name="cab_records")
    op.drop_index("ix_cab_records_dev_id_measured_at", table_name="cab_records")
    op.drop_table("cab_records")
    op.drop_index(op.f("ix_cab_hitches_dev_id"), table_name="cab_hitches")
    op.drop_table("cab_hitches")
    op.drop_table("dispatchers")
    op.drop_table("cabs")
    op.drop_index("uq_cab_firmware_active", table_name="cab_firmware", postgresql_where=sa.text("active"))
    op.drop_table("cab_firmware")
