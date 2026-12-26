"""PostgreSQL/SQLite ORM schema.

Audio and video findings are stored in separate tables linked to one analysis
job. No table stores a combined audio+video fake score.
"""
from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import relationship

from app.core.timeutil import utcnow
from app.database.base import Base

JOB_STATUSES = ("QUEUED", "RUNNING", "COMPLETED", "FAILED")
CLASSIFICATIONS = ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE", "ERROR")
VERIFICATION_STATUSES = ("PENDING", "VERIFIED", "FAILED", "EXPIRED")
VERIFICATION_METHODS = ("TRUSTED_CALLBACK", "CHALLENGE_RESPONSE", "REGISTERED_IDENTITY")


def _ts(label: str, nullable: bool = False) -> Column:
    return Column(label, DateTime(timezone=True), nullable=nullable, default=None if nullable else utcnow)


class Role(Base):
    __tablename__ = "roles"
    id = Column(Integer, primary_key=True)
    name = Column(String(32), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=False, default="")
    created_at = _ts("created_at")
    users = relationship("User", back_populates="role")


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    login_code = Column(String(4), unique=True, nullable=True, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(120), nullable=False, default="")
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    token_version = Column(Integer, nullable=False, default=1)
    email_verified = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    role = relationship("Role", back_populates="users")
    media_files = relationship("MediaFile", back_populates="owner", passive_deletes=True)
    jobs = relationship("AnalysisJob", back_populates="owner", passive_deletes=True)
    trusted_identities = relationship("TrustedIdentity", back_populates="owner", passive_deletes=True)
    sessions = relationship("VerificationSession", back_populates="owner", passive_deletes=True)
    reports = relationship("Report", back_populates="owner", passive_deletes=True)
    refresh_tokens = relationship("RefreshToken", back_populates="user", passive_deletes=True)
    one_time_tokens = relationship("OneTimeToken", back_populates="user", passive_deletes=True)


class MediaFile(Base):
    __tablename__ = "media_files"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    media_type = Column(String(16), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_name = Column(String(80), nullable=False, unique=True)
    storage_path = Column(String(500), nullable=False)
    content_type = Column(String(120), nullable=False)
    extension = Column(String(12), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    duration_seconds = Column(Float, nullable=True)
    sample_rate = Column(Integer, nullable=True)
    channels = Column(Integer, nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    fps = Column(Float, nullable=True)
    frame_count = Column(Integer, nullable=True)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)

    owner = relationship("User", back_populates="media_files")
    jobs = relationship("AnalysisJob", back_populates="media", passive_deletes=True)
    __table_args__ = (CheckConstraint("media_type IN ('AUDIO','VIDEO')", name="ck_media_type"),)


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id = Column(Integer, ForeignKey("media_files.id", ondelete="CASCADE"), nullable=False, index=True)
    media_type = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False, default="QUEUED", index=True)
    error_message = Column(Text, nullable=True)
    queued_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    processing_ms = Column(Float, nullable=True)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    owner = relationship("User", back_populates="jobs")
    media = relationship("MediaFile", back_populates="jobs")
    audio_result = relationship("AudioResult", back_populates="job", uselist=False, cascade="all, delete-orphan", passive_deletes=True)
    video_result = relationship("VideoResult", back_populates="job", uselist=False, cascade="all, delete-orphan", passive_deletes=True)
    evidence_items = relationship("EvidenceItem", back_populates="job", cascade="all, delete-orphan", passive_deletes=True)
    __table_args__ = (
        CheckConstraint("media_type IN ('AUDIO','VIDEO')", name="ck_job_media_type"),
        CheckConstraint("status IN ('QUEUED','RUNNING','COMPLETED','FAILED')", name="ck_job_status"),
        Index("ix_jobs_owner_created", "owner_id", "created_at"),
    )

    @property
    def job_id(self) -> str:
        return f"JOB-{self.id:04d}"


class AudioResult(Base):
    __tablename__ = "audio_results"
    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    classification = Column(String(16), nullable=False)
    score = Column(Float, nullable=True)
    reason = Column(Text, nullable=False, default="")
    score_interpretation = Column(Text, nullable=False, default="")
    score_is_calibrated_probability = Column(Boolean, nullable=False, default=False)
    threshold_low = Column(Float, nullable=False)
    threshold_high = Column(Float, nullable=False)
    model_version = Column(String(120), nullable=False)
    architecture = Column(String(64), nullable=False)
    model_status = Column(String(80), nullable=False)
    dataset = Column(Text, nullable=True)
    dataset_kind = Column(String(64), nullable=True)
    processing_ms = Column(Float, nullable=True)
    duration_seconds = Column(Float, nullable=False)
    sample_rate = Column(Integer, nullable=False)
    original_sample_rate = Column(Integer, nullable=True)
    original_channels = Column(Integer, nullable=True)
    decoder = Column(String(32), nullable=True)
    window_seconds = Column(Float, nullable=True)
    hop_seconds = Column(Float, nullable=True)
    aggregation = Column(Text, nullable=False, default="")
    segments = Column(JSON, nullable=False, default=list)
    suspicious_timestamps = Column(JSON, nullable=False, default=list)
    waveform = Column(JSON, nullable=False, default=dict)
    spectrogram = Column(JSON, nullable=False, default=dict)
    features = Column(JSON, nullable=False, default=dict)
    flags = Column(JSON, nullable=False, default=list)
    limitations = Column(JSON, nullable=False, default=list)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    job = relationship("AnalysisJob", back_populates="audio_result")
    __table_args__ = (CheckConstraint("classification IN ('GENUINE','SUSPICIOUS','INCONCLUSIVE','ERROR')", name="ck_audio_class"),)


class VideoResult(Base):
    __tablename__ = "video_results"
    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    classification = Column(String(16), nullable=False)
    score = Column(Float, nullable=True)
    reason = Column(Text, nullable=False, default="")
    score_interpretation = Column(Text, nullable=False, default="")
    score_is_calibrated_probability = Column(Boolean, nullable=False, default=False)
    threshold_low = Column(Float, nullable=False)
    threshold_high = Column(Float, nullable=False)
    model_version = Column(String(120), nullable=False)
    architecture = Column(String(64), nullable=False)
    model_status = Column(String(80), nullable=False)
    dataset = Column(Text, nullable=True)
    dataset_kind = Column(String(64), nullable=True)
    processing_ms = Column(Float, nullable=True)
    aggregation = Column(Text, nullable=False, default="")
    video = Column(JSON, nullable=False, default=dict)
    timeline = Column(JSON, nullable=False, default=list)
    suspicious_timestamps = Column(JSON, nullable=False, default=list)
    temporal_consistency = Column(JSON, nullable=False, default=dict)
    flags = Column(JSON, nullable=False, default=list)
    limitations = Column(JSON, nullable=False, default=list)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    job = relationship("AnalysisJob", back_populates="video_result")
    __table_args__ = (CheckConstraint("classification IN ('GENUINE','SUSPICIOUS','INCONCLUSIVE','ERROR')", name="ck_video_class"),)


class EvidenceItem(Base):
    __tablename__ = "evidence_items"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    media_type = Column(String(16), nullable=False)
    type = Column(String(48), nullable=False)
    label = Column(String(32), nullable=False)
    start_seconds = Column(Float, nullable=True)
    end_seconds = Column(Float, nullable=True)
    frame_index = Column(Integer, nullable=True)
    score = Column(Float, nullable=True)
    description = Column(Text, nullable=False, default="")
    metadata_json = Column("metadata", JSON, nullable=False, default=dict)
    artifact_path = Column(String(500), nullable=True)
    created_at = _ts("created_at")

    job = relationship("AnalysisJob", back_populates="evidence_items")
    __table_args__ = (Index("ix_evidence_owner_job", "owner_id", "job_id"),)


class TrustedIdentity(Base):
    __tablename__ = "trusted_identities"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(32), nullable=False)
    label = Column(String(120), nullable=False)
    identifier = Column(String(255), nullable=False)
    enrollment_salt = Column(String(64), nullable=True)
    enrollment_hash = Column(String(128), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    owner = relationship("User", back_populates="trusted_identities")
    __table_args__ = (
        CheckConstraint("kind IN ('TRUSTED_CONTACT','REGISTERED_IDENTITY')", name="ck_trusted_identity_kind"),
        Index("ix_trusted_owner_kind", "owner_id", "kind"),
    )


class VerificationSession(Base):
    __tablename__ = "verification_sessions"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    claimed_identity = Column(String(160), nullable=False)
    channel = Column(String(32), nullable=False)
    request_text = Column(Text, nullable=False, default="")
    verification_method = Column(String(32), nullable=False)
    trusted_identity_id = Column(Integer, ForeignKey("trusted_identities.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(16), nullable=False, default="PENDING", index=True)
    audio_job_id = Column(Integer, ForeignKey("analysis_jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    video_job_id = Column(Integer, ForeignKey("analysis_jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    request_indicators = Column(JSON, nullable=False, default=list)
    indicator_details = Column(JSON, nullable=False, default=list)
    recommended_action = Column(JSON, nullable=False, default=list)
    # Legacy plain-text column. New sessions store only the salted hash below.
    challenge_code = Column(String(32), nullable=True)
    challenge_salt = Column(String(64), nullable=True)
    challenge_hash = Column(String(128), nullable=True)
    challenge_delivery = Column(String(16), nullable=True)  # MANUAL | EMAIL
    challenge_delivery_status = Column(String(24), nullable=True)  # NOT_DELIVERED | SENT | FAILED | SKIPPED
    challenge_delivered_at = Column(DateTime(timezone=True), nullable=True)
    challenge_recipient_masked = Column(String(255), nullable=True)
    callback_reference = Column(String(24), nullable=True)
    failed_attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    verification_note = Column(Text, nullable=True)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    owner = relationship("User", back_populates="sessions")
    trusted_identity = relationship("TrustedIdentity")
    audio_job = relationship("AnalysisJob", foreign_keys=[audio_job_id])
    video_job = relationship("AnalysisJob", foreign_keys=[video_job_id])
    events = relationship("VerificationEvent", back_populates="session", cascade="all, delete-orphan", passive_deletes=True, order_by="VerificationEvent.id")
    reports = relationship("Report", back_populates="verification_session", passive_deletes=True)
    __table_args__ = (
        CheckConstraint("verification_method IN ('TRUSTED_CALLBACK','CHALLENGE_RESPONSE','REGISTERED_IDENTITY')", name="ck_verification_method"),
        CheckConstraint("status IN ('PENDING','VERIFIED','FAILED','EXPIRED')", name="ck_verification_status"),
        Index("ix_verification_owner_created", "owner_id", "created_at"),
    )

    @property
    def session_id(self) -> str:
        return f"VER-{self.id:04d}"


class VerificationEvent(Base):
    __tablename__ = "verification_events"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("verification_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    event_type = Column(String(48), nullable=False)
    outcome = Column(String(32), nullable=True)
    detail = Column(Text, nullable=False, default="")
    ip_address = Column(String(64), nullable=True)
    created_at = _ts("created_at")

    session = relationship("VerificationSession", back_populates="events")


class Report(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(24), nullable=False)
    title = Column(String(255), nullable=False)
    analysis_job_id = Column(Integer, ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=True, unique=True, index=True)
    verification_session_id = Column(Integer, ForeignKey("verification_sessions.id", ondelete="CASCADE"), nullable=True, unique=True, index=True)
    content = Column(JSON, nullable=False, default=dict)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    owner = relationship("User", back_populates="reports")
    analysis_job = relationship("AnalysisJob")
    verification_session = relationship("VerificationSession", back_populates="reports")
    __table_args__ = (
        CheckConstraint("kind IN ('ANALYSIS','VERIFICATION')", name="ck_report_kind"),
        Index("ix_reports_owner_created", "owner_id", "created_at"),
    )

    @property
    def report_id(self) -> str:
        return f"RPT-{self.id:04d}"


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id = Column(Integer, primary_key=True)
    media_type = Column(String(16), nullable=False)
    architecture = Column(String(64), nullable=False)
    version = Column(String(120), nullable=False)
    status = Column(String(80), nullable=False)
    weights_path = Column(String(500), nullable=False)
    metadata_path = Column(String(500), nullable=False)
    checksum_sha256 = Column(String(64), nullable=True)
    is_default = Column(Boolean, nullable=False, default=False)
    metadata_json = Column("metadata", JSON, nullable=False, default=dict)
    created_at = _ts("created_at")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (UniqueConstraint("media_type", "architecture", "version", name="uq_model_version"),)


class OneTimeToken(Base):
    """Single-use token for email verification or password reset.

    Only the keyed hash is stored. The raw value exists in the email link and
    in the memory of the request that created it.
    """

    __tablename__ = "one_time_tokens"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = Column(String(32), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    used_at = Column(DateTime(timezone=True), nullable=True)
    request_ip = Column(String(64), nullable=True)
    created_at = _ts("created_at")

    user = relationship("User", back_populates="one_time_tokens")
    __table_args__ = (
        CheckConstraint("purpose IN ('EMAIL_VERIFICATION','PASSWORD_RESET')", name="ck_token_purpose"),
        Index("ix_token_user_purpose", "user_id", "purpose"),
    )


class EmailDelivery(Base):
    """Delivery attempt record. Never stores tokens, links or message bodies."""

    __tablename__ = "email_deliveries"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    purpose = Column(String(32), nullable=False, index=True)
    recipient_masked = Column(String(255), nullable=False)
    provider = Column(String(32), nullable=False)
    status = Column(String(24), nullable=False)
    provider_message_id = Column(String(128), nullable=True)
    error_code = Column(String(80), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    created_at = _ts("created_at")
    __table_args__ = (Index("ix_email_delivery_created", "created_at"),)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    jti = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    replaced_by_jti = Column(String(128), nullable=True)
    created_at = _ts("created_at")

    user = relationship("User", back_populates="refresh_tokens")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    action = Column(String(80), nullable=False, index=True)
    resource_type = Column(String(48), nullable=False)
    resource_id = Column(String(64), nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    prev_hash = Column(String(64), nullable=False, default="0" * 64)
    entry_hash = Column(String(64), nullable=False, unique=True)
    created_at = _ts("created_at", nullable=False)

    __table_args__ = (Index("ix_audit_actor_created", "actor_user_id", "created_at"),)


@event.listens_for(AuditLog, "before_update")
def _block_audit_update(_mapper, _connection, _target):  # pragma: no cover - guard
    raise ValueError("Audit log entries are append-only and cannot be updated")


@event.listens_for(AuditLog, "before_delete")
def _block_audit_delete(_mapper, _connection, _target):  # pragma: no cover - guard
    raise ValueError("Audit log entries are append-only and cannot be deleted")


class StorageObject(Base):
    """Durable copy of a media file or evidence artifact.

    Used when the host disk is temporary and no object-storage account is set
    up. Small files live in the database and are restored on read.
    """

    __tablename__ = "storage_objects"

    key = Column(String(512), primary_key=True)
    size_bytes = Column(Integer, nullable=False, default=0)
    sha256 = Column(String(64), nullable=True)
    data = Column(LargeBinary, nullable=False)
    created_at = _ts("created_at", nullable=False)
