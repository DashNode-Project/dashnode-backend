"""SQLAlchemy ORM models for EP-17 Design Intake (Part IV data model)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.shared.infrastructure.database import Base

_JSONB = JSON().with_variant(JSONB(), "postgresql")


class DesignUploadModel(Base):
    __tablename__ = "design_uploads"
    __table_args__ = (
        CheckConstraint("confirmed_sensitive_check IS TRUE", name="ck_design_uploads_sensitive"),
        Index("ix_design_uploads_project_created", "project_id", "created_at"),
        Index("ix_design_uploads_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    uploaded_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="UPLOADED", server_default="UPLOADED"
    )
    confirmed_sensitive_check: Mapped[bool] = mapped_column(Boolean(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    images = relationship(
        "DesignImageModel",
        back_populates="upload",
        cascade="all, delete-orphan",
        order_by="DesignImageModel.seq",
    )


class DesignImageModel(Base):
    __tablename__ = "design_images"
    __table_args__ = (
        UniqueConstraint("upload_id", "seq", name="uq_design_images_upload_seq"),
        CheckConstraint("seq BETWEEN 1 AND 8", name="ck_design_images_seq"),
        CheckConstraint("size_bytes > 0", name="ck_design_images_size"),
        Index("ix_design_images_upload", "upload_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    upload_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("design_uploads.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(SmallInteger(), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    thumb_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(40), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer(), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int] = mapped_column(Integer(), nullable=False)
    height: Mapped[int] = mapped_column(Integer(), nullable=False)

    upload = relationship("DesignUploadModel", back_populates="images")


class DesignAnalysisModel(Base):
    __tablename__ = "design_analyses"
    __table_args__ = (
        CheckConstraint(
            "validation_status <> 'VALIDATED' OR validated_by IS NOT NULL",
            name="ck_design_analyses_validated_by",
        ),
        CheckConstraint(
            "status <> 'DONE' OR result IS NOT NULL",
            name="ck_design_analyses_done_result",
        ),
        Index(
            "ix_design_analyses_reuse",
            "reuse_key",
            sqlite_where=text("status = 'DONE'"),
            postgresql_where=text("status = 'DONE'"),
        ),
        Index("ix_design_analyses_upload_created", "upload_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    upload_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("design_uploads.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False
    )
    requested_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default="PENDING"
    )
    progress_stage: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reuse_key: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    schema_version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="dis-analysis-v1", server_default="dis-analysis-v1"
    )
    result: Mapped[dict[str, Any] | None] = mapped_column(_JSONB, nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING_VALIDATION",
        server_default="PENDING_VALIDATION",
    )
    validated_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    interaction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ai_interactions.id", ondelete="SET NULL"), nullable=True
    )
    input_tokens: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    output_tokens: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0, server_default="0"
    )
    model_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    injection_flagged: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StoryDraftModel(Base):
    __tablename__ = "story_drafts"
    __table_args__ = (
        UniqueConstraint("analysis_id", "position", name="uq_story_drafts_analysis_position"),
        CheckConstraint(
            "trace_status IN ('OK','INFERRED_ONLY','NO_TRAZABLE')",
            name="ck_story_drafts_trace_status",
        ),
        Index("ix_story_drafts_analysis", "analysis_id", "position"),
        Index("ix_story_drafts_project_status", "project_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("design_analyses.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger(), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DRAFT", server_default="DRAFT"
    )
    version: Mapped[int] = mapped_column(Integer(), nullable=False, default=1, server_default="1")
    content: Mapped[dict[str, Any]] = mapped_column(_JSONB, nullable=False)
    original_content: Mapped[dict[str, Any]] = mapped_column(_JSONB, nullable=False)
    trace_status: Mapped[str] = mapped_column(String(20), nullable=False)
    suggested_epic_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("epics.id", ondelete="SET NULL"), nullable=True
    )
    suggested_epic_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    suggested_sprint_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sprints.id", ondelete="SET NULL"), nullable=True
    )
    placement_reason: Mapped[str | None] = mapped_column(String(400), nullable=True)
    duplicate_candidates: Mapped[list[dict[str, Any]]] = mapped_column(
        _JSONB, nullable=False, default=list, server_default=text("'[]'")
    )
    duplicate_override: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StoryDraftHistoryModel(Base):
    __tablename__ = "story_draft_history"
    __table_args__ = (Index("ix_story_draft_history_draft_at", "draft_id", "at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    draft_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("story_drafts.id", ondelete="CASCADE"), nullable=False
    )
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    field: Mapped[str | None] = mapped_column(String(60), nullable=True)
    old_value: Mapped[Any] = mapped_column(_JSONB, nullable=True)
    new_value: Mapped[Any] = mapped_column(_JSONB, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DraftImportModel(Base):
    __tablename__ = "draft_imports"

    draft_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("story_drafts.id", ondelete="CASCADE"), primary_key=True
    )
    story_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_stories.id", ondelete="CASCADE"), nullable=False
    )
    story_code: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
