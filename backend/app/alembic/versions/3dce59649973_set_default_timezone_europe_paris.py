"""set_default_timezone_europe_paris

Revision ID: 3dce59649973
Revises: a4e9b2c1d8f0
Create Date: 2026-12-15 09:02:23.357869

"""
from alembic import op
import sqlalchemy as sa
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = '3dce59649973'
down_revision = 'a4e9b2c1d8f0'
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "user_preference",
        "timezone",
        existing_type=sa.String(length=50),
        server_default="Europe/Paris",
        existing_nullable=True,
    )
    op.execute(
        "UPDATE user_preference SET timezone = 'Europe/Paris' "
        "WHERE timezone IS NULL OR timezone IN ('UTC', 'America/New_York')"
    )
    op.execute(
        "UPDATE setting SET value = 'Europe/Paris' "
        "WHERE name = 'timezone' AND value IN ('UTC', 'America/New_York')"
    )


def downgrade():
    op.alter_column(
        "user_preference",
        "timezone",
        existing_type=sa.String(length=50),
        server_default="UTC",
        existing_nullable=True,
    )
    op.execute(
        "UPDATE user_preference SET timezone = 'UTC' WHERE timezone = 'Europe/Paris'"
    )
    op.execute(
        "UPDATE setting SET value = 'UTC' WHERE name = 'timezone' AND value = 'Europe/Paris'"
    )
