"""EP-17 Design Intake tables (DIS), pg_trgm duplicate index, and default config keys.

Revision ID: 029_ep17_design_intake
Revises: 028_devops_practices_hub
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision: str = "029_ep17_design_intake"
down_revision: str | None = "028_devops_practices_hub"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _is_postgresql() -> bool:
    if context.is_offline_mode():
        return True
    bind = op.get_bind()
    return bind.dialect.name == "postgresql"


def upgrade() -> None:
    is_pg = _is_postgresql()

    if is_pg:
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_user_stories_title_trgm "
                "ON user_stories USING gin (title gin_trgm_ops)"
            )
        )

    op.create_table(
        "design_uploads",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=100), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="UPLOADED",
        ),
        sa.Column("confirmed_sensitive_check", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("confirmed_sensitive_check IS TRUE", name="ck_design_uploads_sensitive"),
    )
    op.create_index(
        "ix_design_uploads_project_created", "design_uploads", ["project_id", "created_at"]
    )
    op.create_index("ix_design_uploads_expires_at", "design_uploads", ["expires_at"])

    op.create_table(
        "design_images",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "upload_id",
            sa.String(length=36),
            sa.ForeignKey("design_uploads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.SmallInteger(), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("thumb_key", sa.String(length=500), nullable=True),
        sa.Column("mime_type", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.UniqueConstraint("upload_id", "seq", name="uq_design_images_upload_seq"),
        sa.CheckConstraint("seq BETWEEN 1 AND 8", name="ck_design_images_seq"),
        sa.CheckConstraint("size_bytes > 0", name="ck_design_images_size"),
    )
    op.create_index("ix_design_images_upload", "design_images", ["upload_id"])

    op.create_table(
        "design_analyses",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "upload_id",
            sa.String(length=36),
            sa.ForeignKey("design_uploads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("progress_stage", sa.String(length=20), nullable=True),
        sa.Column("reuse_key", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=20), nullable=False),
        sa.Column(
            "schema_version",
            sa.String(length=20),
            nullable=False,
            server_default="dis-analysis-v1",
        ),
        sa.Column("result", _JSONB, nullable=True),
        sa.Column(
            "validation_status",
            sa.String(length=20),
            nullable=False,
            server_default="PENDING_VALIDATION",
        ),
        sa.Column(
            "validated_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column(
            "interaction_id",
            sa.String(length=36),
            sa.ForeignKey("ai_interactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("model_id", sa.String(length=80), nullable=True),
        sa.Column(
            "injection_flagged",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "validation_status <> 'VALIDATED' OR validated_by IS NOT NULL",
            name="ck_design_analyses_validated_by",
        ),
        sa.CheckConstraint(
            "status <> 'DONE' OR result IS NOT NULL",
            name="ck_design_analyses_done_result",
        ),
    )
    op.create_index(
        "ix_design_analyses_reuse",
        "design_analyses",
        ["reuse_key"],
        postgresql_where=sa.text("status = 'DONE'"),
        sqlite_where=sa.text("status = 'DONE'"),
    )
    op.create_index(
        "ix_design_analyses_upload_created", "design_analyses", ["upload_id", "created_at"]
    )
    op.create_index(op.f("ix_design_analyses_project_id"), "design_analyses", ["project_id"])

    op.create_table(
        "story_drafts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "analysis_id",
            sa.String(length=36),
            sa.ForeignKey("design_analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("content", _JSONB, nullable=False),
        sa.Column("original_content", _JSONB, nullable=False),
        sa.Column("trace_status", sa.String(length=20), nullable=False),
        sa.Column(
            "suggested_epic_id",
            sa.String(length=36),
            sa.ForeignKey("epics.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("suggested_epic_name", sa.String(length=100), nullable=True),
        sa.Column(
            "suggested_sprint_id",
            sa.String(length=36),
            sa.ForeignKey("sprints.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("placement_reason", sa.String(length=400), nullable=True),
        sa.Column(
            "duplicate_candidates",
            _JSONB,
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column(
            "duplicate_override",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("analysis_id", "position", name="uq_story_drafts_analysis_position"),
        sa.CheckConstraint(
            "trace_status IN ('OK','INFERRED_ONLY','NO_TRAZABLE')",
            name="ck_story_drafts_trace_status",
        ),
    )
    op.create_index("ix_story_drafts_analysis", "story_drafts", ["analysis_id", "position"])
    op.create_index("ix_story_drafts_project_status", "story_drafts", ["project_id", "status"])

    op.create_table(
        "story_draft_history",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "draft_id",
            sa.String(length=36),
            sa.ForeignKey("story_drafts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("field", sa.String(length=60), nullable=True),
        sa.Column("old_value", _JSONB, nullable=True),
        sa.Column("new_value", _JSONB, nullable=True),
        sa.Column(
            "at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_story_draft_history_draft_at", "story_draft_history", ["draft_id", "at"])

    op.create_table(
        "draft_imports",
        sa.Column(
            "draft_id",
            sa.String(length=36),
            sa.ForeignKey("story_drafts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "story_id",
            sa.String(length=36),
            sa.ForeignKey("user_stories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("story_code", sa.String(length=40), nullable=False),
        sa.Column(
            "actor_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    if context.is_offline_mode():
        return

    configs = sa.table(
        "system_configs",
        sa.column("key", sa.String),
        sa.column("value", sa.String),
    )
    defaults = [
        {"key": "design_daily_limit_user", "value": "10"},
        {"key": "design_daily_limit_project", "value": "50"},
        {"key": "design_generation_daily_limit_user", "value": "20"},
        {"key": "design_max_drafts", "value": "12"},
        {"key": "design_duplicate_threshold", "value": "0.6"},
        {"key": "design_duplicate_block", "value": "0.9"},
    ]
    conn = op.get_bind()
    for item in defaults:
        exists = conn.execute(
            sa.text("SELECT 1 FROM system_configs WHERE key = :k"), {"k": item["key"]}
        ).first()
        if not exists:
            op.bulk_insert(configs, [item])


def downgrade() -> None:
    op.drop_table("draft_imports")
    op.drop_index("ix_story_draft_history_draft_at", table_name="story_draft_history")
    op.drop_table("story_draft_history")
    op.drop_index("ix_story_drafts_project_status", table_name="story_drafts")
    op.drop_index("ix_story_drafts_analysis", table_name="story_drafts")
    op.drop_table("story_drafts")
    op.drop_index(op.f("ix_design_analyses_project_id"), table_name="design_analyses")
    op.drop_index("ix_design_analyses_upload_created", table_name="design_analyses")
    op.drop_index("ix_design_analyses_reuse", table_name="design_analyses")
    op.drop_table("design_analyses")
    op.drop_index("ix_design_images_upload", table_name="design_images")
    op.drop_table("design_images")
    op.drop_index("ix_design_uploads_expires_at", table_name="design_uploads")
    op.drop_index("ix_design_uploads_project_created", table_name="design_uploads")
    op.drop_table("design_uploads")
    op.execute(sa.text("DELETE FROM system_configs WHERE key LIKE 'design_%'"))
    if _is_postgresql():
        op.execute(sa.text("DROP INDEX IF EXISTS ix_user_stories_title_trgm"))
