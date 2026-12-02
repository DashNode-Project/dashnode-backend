"""SQLAlchemy ORM models for EP-18 Marketing Advisor (6 tables)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.shared.infrastructure.database import Base

_JSONB = JSON().with_variant(JSONB(), "postgresql")


class MarketingQueryModel(Base):
    __tablename__ = "marketing_queries"
    __table_args__ = (
        CheckConstraint(
            "confirmed_sensitive_check IS TRUE",
            name="ck_marketing_queries_sensitive",
        ),
        CheckConstraint(
            "mode IN ('IMAGE_ONLY','PROJECT_CONTEXT')",
            name="ck_marketing_queries_mode",
        ),
        CheckConstraint(
            "language IN ('es','en')",
            name="ck_marketing_queries_language",
        ),
        Index("ix_marketing_queries_project_created", "project_id", "created_at"),
        Index("ix_marketing_queries_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="IMAGE_ONLY", server_default="IMAGE_ONLY"
    )
    language: Mapped[str] = mapped_column(
        String(5), nullable=False, default="es", server_default="es"
    )
    brief: Mapped[str] = mapped_column(Text(), nullable=False)
    brief_pii_redacted: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    confirmed_sensitive_check: Mapped[bool] = mapped_column(Boolean(), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="DRAFT", server_default="DRAFT"
    )
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    assets = relationship(
        "MarketingAssetModel",
        back_populates="query",
        cascade="all, delete-orphan",
        order_by="MarketingAssetModel.seq",
    )
    context_snapshot = relationship(
        "MarketingContextSnapshotModel",
        back_populates="query",
        uselist=False,
        cascade="all, delete-orphan",
    )
    asset_analyses = relationship(
        "MarketingAssetAnalysisModel",
        back_populates="query",
        cascade="all, delete-orphan",
        order_by="MarketingAssetAnalysisModel.created_at",
    )
    suggestion = relationship(
        "MarketingSuggestionModel",
        back_populates="query",
        uselist=False,
        cascade="all, delete-orphan",
    )
    acknowledgements = relationship(
        "MarketingComplianceAckModel",
        back_populates="query",
        cascade="all, delete-orphan",
        order_by="MarketingComplianceAckModel.acknowledged_at",
    )


class MarketingAssetModel(Base):
    __tablename__ = "marketing_assets"
    __table_args__ = (
        UniqueConstraint("query_id", "seq", name="uq_marketing_assets_query_seq"),
        CheckConstraint("seq BETWEEN 1 AND 3", name="ck_marketing_assets_seq"),
        CheckConstraint("size_bytes > 0", name="ck_marketing_assets_size"),
        Index("ix_marketing_assets_query", "query_id"),
        Index("ix_marketing_assets_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    query_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketing_queries.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(SmallInteger(), nullable=False)
    asset_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    filename: Mapped[str] = mapped_column(String(160), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    thumb_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(40), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer(), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    height: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float(), nullable=True)
    frame_count: Mapped[int] = mapped_column(
        SmallInteger(), nullable=False, default=1, server_default="1"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    query = relationship("MarketingQueryModel", back_populates="assets")


class MarketingContextSnapshotModel(Base):
    """Immutable context snapshot (protected by PostgreSQL BEFORE UPDATE trigger)."""

    __tablename__ = "marketing_context_snapshots"
    __table_args__ = (
        UniqueConstraint("query_id", name="uq_marketing_context_snapshot_query"),
        CheckConstraint("char_count <= 12000", name="ck_marketing_snapshot_chars"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    query_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketing_queries.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    story_ids: Mapped[list[str]] = mapped_column(_JSONB, nullable=False)
    rendered_text: Mapped[str] = mapped_column(Text(), nullable=False)
    char_count: Mapped[int] = mapped_column(Integer(), nullable=False)
    pii_redacted: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    confirmed_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    query = relationship("MarketingQueryModel", back_populates="context_snapshot")


class MarketingAssetAnalysisModel(Base):
    __tablename__ = "marketing_asset_analyses"
    __table_args__ = (
        Index("ix_marketing_asset_analyses_reuse", "project_id", "asset_sha256", "prompt_version"),
        Index("ix_marketing_asset_analyses_query", "query_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    query_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketing_queries.id", ondelete="CASCADE"), nullable=False
    )
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketing_assets.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    asset_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(_JSONB, nullable=False)
    reused: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    injection_flagged: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    model_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    input_tokens: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    interaction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ai_interactions.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    query = relationship("MarketingQueryModel", back_populates="asset_analyses")


class MarketingSuggestionModel(Base):
    __tablename__ = "marketing_suggestions"
    __table_args__ = (
        UniqueConstraint("query_id", name="uq_marketing_suggestions_query"),
        Index("ix_marketing_suggestions_project", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    query_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketing_queries.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    language: Mapped[str] = mapped_column(String(5), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(30), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(_JSONB, nullable=False)
    references: Mapped[list[dict[str, Any]]] = mapped_column(
        _JSONB, nullable=False, default=list, server_default=text("'[]'")
    )
    references_requested: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    references_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DISABLED", server_default="DISABLED"
    )
    compliance_findings: Mapped[list[dict[str, Any]]] = mapped_column(
        _JSONB, nullable=False, default=list, server_default=text("'[]'")
    )
    compliance_rules_version: Mapped[str] = mapped_column(String(30), nullable=False)
    high_severity_count: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    model_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    input_tokens: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    interaction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ai_interactions.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    query = relationship("MarketingQueryModel", back_populates="suggestion")


class MarketingComplianceAckModel(Base):
    __tablename__ = "marketing_compliance_acknowledgements"
    __table_args__ = (Index("ix_marketing_ack_suggestion_user", "suggestion_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    query_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketing_queries.id", ondelete="CASCADE"), nullable=False
    )
    suggestion_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketing_suggestions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    rules_version: Mapped[str] = mapped_column(String(30), nullable=False)
    had_high_severity: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    query = relationship("MarketingQueryModel", back_populates="acknowledgements")
