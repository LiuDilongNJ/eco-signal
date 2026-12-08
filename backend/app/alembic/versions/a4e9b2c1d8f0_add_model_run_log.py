"""add model_run table and annotation.model_run_id

Revision ID: a4e9b2c1d8f0
Revises: 2b9f420de761
Create Date: 2026-12-08 02:32:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "a4e9b2c1d8f0"
down_revision = "2b9f420de761"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_run",
        sa.Column("model_run_id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=True),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("queue_id", sa.Integer(), nullable=True),
        sa.Column(
            "parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("media_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["model_id"], ["model.model_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["user.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.project_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["queue_id"], ["queue.queue_id"], ondelete="SET NULL"),
    )
    op.create_index("ix_model_run_model_id", "model_run", ["model_id"], unique=False)
    op.create_index("ix_model_run_model_name", "model_run", ["model_name"], unique=False)
    op.create_index("ix_model_run_user_id", "model_run", ["user_id"], unique=False)
    op.create_index("ix_model_run_project_id", "model_run", ["project_id"], unique=False)
    op.create_index("ix_model_run_queue_id", "model_run", ["queue_id"], unique=False)
    op.create_index("ix_model_run_status", "model_run", ["status"], unique=False)
    op.create_index("ix_model_run_created_at", "model_run", ["created_at"], unique=False)

    op.add_column("annotation", sa.Column("model_run_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "annotation_model_run_id_fkey",
        "annotation",
        "model_run",
        ["model_run_id"],
        ["model_run_id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_annotation_model_run_id", "annotation", ["model_run_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_annotation_model_run_id", table_name="annotation")
    op.drop_constraint("annotation_model_run_id_fkey", "annotation", type_="foreignkey")
    op.drop_column("annotation", "model_run_id")

    op.drop_index("ix_model_run_created_at", table_name="model_run")
    op.drop_index("ix_model_run_status", table_name="model_run")
    op.drop_index("ix_model_run_queue_id", table_name="model_run")
    op.drop_index("ix_model_run_project_id", table_name="model_run")
    op.drop_index("ix_model_run_user_id", table_name="model_run")
    op.drop_index("ix_model_run_model_name", table_name="model_run")
    op.drop_index("ix_model_run_model_id", table_name="model_run")
    op.drop_table("model_run")
