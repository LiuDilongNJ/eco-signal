"""cascade media task deletion

Revision ID: 2b9f420de761
Revises: 81e7c29a461b
Create Date: 2026-11-29 03:57:20.649948

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '2b9f420de761'
down_revision = '81e7c29a461b'
branch_labels = None
depends_on = None


def _replace_foreign_key(ondelete: str) -> None:
    name = "task_media_id_fkey"
    op.drop_constraint(name, "task", type_="foreignkey")
    op.create_foreign_key(
        name, "task", "media", ["media_id"], ["media_id"],
        ondelete=ondelete, onupdate="CASCADE",
    )


def upgrade() -> None:
    _replace_foreign_key("CASCADE")


def downgrade() -> None:
    _replace_foreign_key("SET NULL")
