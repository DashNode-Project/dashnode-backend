"""EP-18 Marketing Advisor tables (MKT), immutability trigger, and default config keys.

Revision ID: 030_ep18_marketing_advisor
Revises: 029_ep17_design_intake
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision: str = "030_ep18_marketing_advisor"
down_revision: str | None = "029_ep17_design_intake"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _is_postgresql() -> bool:
    if context.is_offline_mode():
        return True
    bind = op.get_bind()
    return bind.dialect.name == "postgresql"


def _alter_pg_enum_if_present(type_name: str, new_value: str) -> None:
    """Safely run ALTER TYPE ... ADD VALUE outside a transaction if PG enum exists."""
    if context.is_offline_mode() or not _is_postgresql():
        return
    conn = op.get_bind()
    exists = conn.execute(
        sa.text("SELECT 1 FROM pg_type WHERE typname = :t"), {"t": type_name}
    ).first()
    if exists:
        with op.get_context().autocommit_block():
            op.execute(sa.text(f"ALTER TYPE {type_name} ADD VALUE IF NOT EXISTS '{new_value}'"))


def upgrade() -> None:
    # Support PG enum deployments outside transaction (no-op when columns are VARCHAR)
    _alter_pg_enum_if_present("ai_source", "MARKETING_QUERY")
    _alter_pg_enum_if_present("notification_type", "FEATURE_COMPLETED")

    op.create_table(
        "marketing_queries",
        sa.Column("id", sa.String(length=36), primary_key=True),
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
        sa.Column(
            "mode",
            sa.String(length=20),
            nullable=False,
            server_default="IMAGE_ONLY",
        ),
        sa.Column("language", sa.String(length=5), nullable=False, server_default="es"),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column(
            "brief_pii_redacted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("confirmed_sensitive_check", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="DRAFT"),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "confirmed_sensitive_check IS TRUE",
            name="ck_marketing_queries_sensitive",
        ),
        sa.CheckConstraint(
            "mode IN ('IMAGE_ONLY','PROJECT_CONTEXT')",
            name="ck_marketing_queries_mode",
        ),
        sa.CheckConstraint(
            "language IN ('es','en')",
            name="ck_marketing_queries_language",
        ),
    )
    op.create_index(
        "ix_marketing_queries_project_created", "marketing_queries", ["project_id", "created_at"]
    )
    op.create_index("ix_marketing_queries_expires_at", "marketing_queries", ["expires_at"])

    op.create_table(
        "marketing_assets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "query_id",
            sa.String(length=36),
            sa.ForeignKey("marketing_queries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.SmallInteger(), nullable=False),
        sa.Column("asset_kind", sa.String(length=10), nullable=False),
        sa.Column("filename", sa.String(length=160), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("thumb_key", sa.String(length=500), nullable=True),
        sa.Column("mime_type", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("frame_count", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("query_id", "seq", name="uq_marketing_assets_query_seq"),
        sa.CheckConstraint("seq BETWEEN 1 AND 3", name="ck_marketing_assets_seq"),
        sa.CheckConstraint("size_bytes > 0", name="ck_marketing_assets_size"),
    )
    op.create_index("ix_marketing_assets_query", "marketing_assets", ["query_id"])
    op.create_index("ix_marketing_assets_expires_at", "marketing_assets", ["expires_at"])

    op.create_table(
        "marketing_context_snapshots",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "query_id",
            sa.String(length=36),
            sa.ForeignKey("marketing_queries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("story_ids", _JSONB, nullable=False),
        sa.Column("rendered_text", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column(
            "pii_redacted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "confirmed_by",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("query_id", name="uq_marketing_context_snapshot_query"),
        sa.CheckConstraint("char_count <= 12000", name="ck_marketing_snapshot_chars"),
    )

    op.create_table(
        "marketing_asset_analyses",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "query_id",
            sa.String(length=36),
            sa.ForeignKey("marketing_queries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            sa.String(length=36),
            sa.ForeignKey("marketing_assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("asset_sha256", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=20), nullable=False),
        sa.Column("result", _JSONB, nullable=False),
        sa.Column("reused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "injection_flagged", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("model_id", sa.String(length=80), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "interaction_id",
            sa.String(length=36),
            sa.ForeignKey("ai_interactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_marketing_asset_analyses_reuse",
        "marketing_asset_analyses",
        ["project_id", "asset_sha256", "prompt_version"],
    )
    op.create_index("ix_marketing_asset_analyses_query", "marketing_asset_analyses", ["query_id"])

    op.create_table(
        "marketing_suggestions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "query_id",
            sa.String(length=36),
            sa.ForeignKey("marketing_queries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("language", sa.String(length=5), nullable=False),
        sa.Column("prompt_version", sa.String(length=30), nullable=False),
        sa.Column("content", _JSONB, nullable=False),
        sa.Column("references", _JSONB, nullable=False, server_default=sa.text("'[]'")),
        sa.Column(
            "references_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "references_status", sa.String(length=20), nullable=False, server_default="DISABLED"
        ),
        sa.Column("compliance_findings", _JSONB, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("compliance_rules_version", sa.String(length=30), nullable=False),
        sa.Column("high_severity_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("model_id", sa.String(length=80), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "interaction_id",
            sa.String(length=36),
            sa.ForeignKey("ai_interactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("query_id", name="uq_marketing_suggestions_query"),
    )
    op.create_index("ix_marketing_suggestions_project", "marketing_suggestions", ["project_id"])

    op.create_table(
        "marketing_compliance_acknowledgements",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "query_id",
            sa.String(length=36),
            sa.ForeignKey("marketing_queries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "suggestion_id",
            sa.String(length=36),
            sa.ForeignKey("marketing_suggestions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("rules_version", sa.String(length=30), nullable=False),
        sa.Column(
            "had_high_severity", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_marketing_ack_suggestion_user",
        "marketing_compliance_acknowledgements",
        ["suggestion_id", "user_id"],
    )

    if _is_postgresql():
        # Immutability trigger on marketing_context_snapshots (HU_DN_11_141)
        op.execute(
            sa.text(
                """
                CREATE OR REPLACE FUNCTION prevent_marketing_snapshot_update()
                RETURNS trigger AS $$
                BEGIN
                    RAISE EXCEPTION 'marketing_context_snapshots rows are immutable';
                END;
                $$ LANGUAGE plpgsql;
                """
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TRIGGER trg_marketing_context_snapshots_immutable
                BEFORE UPDATE ON marketing_context_snapshots
                FOR EACH ROW EXECUTE FUNCTION prevent_marketing_snapshot_update();
                """
            )
        )

    if context.is_offline_mode():
        return

    configs = sa.table(
        "system_configs",
        sa.column("key", sa.String),
        sa.column("value", sa.String),
    )
    defaults = [
        {"key": "marketing_analysis_daily_limit_user", "value": "15"},
        {"key": "marketing_suggestion_daily_limit_user", "value": "10"},
        {"key": "marketing_channel_headline_max", "value": "90"},
        {"key": "marketing_channel_body_max", "value": "500"},
        {"key": "marketing_channel_cta_max", "value": "40"},
        {"key": "marketing_video_retention_days", "value": "90"},
        {"key": "marketing_query_retention_days", "value": "365"},
    ]
    conn = op.get_bind()
    for item in defaults:
        exists = conn.execute(
            sa.text("SELECT 1 FROM system_configs WHERE key = :k"), {"k": item["key"]}
        ).first()
        if not exists:
            op.bulk_insert(configs, [item])


def downgrade() -> None:
    if _is_postgresql():
        op.execute(
            sa.text(
                "DROP TRIGGER IF EXISTS trg_marketing_context_snapshots_immutable "
                "ON marketing_context_snapshots"
            )
        )
        op.execute(sa.text("DROP FUNCTION IF EXISTS prevent_marketing_snapshot_update()"))

    op.drop_index(
        "ix_marketing_ack_suggestion_user", table_name="marketing_compliance_acknowledgements"
    )
    op.drop_table("marketing_compliance_acknowledgements")
    op.drop_index("ix_marketing_suggestions_project", table_name="marketing_suggestions")
    op.drop_table("marketing_suggestions")
    op.drop_index("ix_marketing_asset_analyses_query", table_name="marketing_asset_analyses")
    op.drop_index("ix_marketing_asset_analyses_reuse", table_name="marketing_asset_analyses")
    op.drop_table("marketing_asset_analyses")
    op.drop_table("marketing_context_snapshots")
    op.drop_index("ix_marketing_assets_expires_at", table_name="marketing_assets")
    op.drop_index("ix_marketing_assets_query", table_name="marketing_assets")
    op.drop_table("marketing_assets")
    op.drop_index("ix_marketing_queries_expires_at", table_name="marketing_queries")
    op.drop_index("ix_marketing_queries_project_created", table_name="marketing_queries")
    op.drop_table("marketing_queries")
    op.execute(sa.text("DELETE FROM system_configs WHERE key LIKE 'marketing_%'"))
