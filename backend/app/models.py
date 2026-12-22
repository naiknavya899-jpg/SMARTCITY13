from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class UserRole(str, Enum):
    CITIZEN = "citizen"
    ADMIN = "admin"


class ComplaintStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    # Retained for historical records from the existing application.
    REJECTED = "rejected"


class Priority(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=UserRole.CITIZEN.value)
    phone_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    sms_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    profile_image_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    complaints: Mapped[list["Complaint"]] = relationship(back_populates="user")


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(50))
    priority: Mapped[str] = mapped_column(String(20), default=Priority.MEDIUM.value)
    status: Mapped[str] = mapped_column(String(30), default=ComplaintStatus.PENDING.value)
    department: Mapped[str] = mapped_column(String(100))
    image_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pothole_analysis_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pothole_detection_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pothole_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    image_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    image_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    video_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    admin_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_team: Mapped[str | None] = mapped_column(String(120), nullable=True)
    photo_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    photo_datetime_original: Mapped[str | None] = mapped_column(String(80), nullable=True)
    photo_create_date: Mapped[str | None] = mapped_column(String(80), nullable=True)
    photo_gps_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_gps_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_make: Mapped[str | None] = mapped_column(String(120), nullable=True)
    photo_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    photo_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    photo_processed_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    photo_file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    photo_original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    photo_mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    photo_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    photo_metadata_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    photo_metadata_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_metadata_extracted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    photo_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    photo_manual_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_manual_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_evidence_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    photo_evidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_verified_source: Mapped[str | None] = mapped_column(String(500), nullable=True)
    device_gps_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    device_gps_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    user: Mapped["User"] = relationship(back_populates="complaints")
    status_history: Mapped[list["StatusHistory"]] = relationship(
        back_populates="complaint", cascade="all, delete-orphan"
    )
    evidence_items: Mapped[list["ComplaintEvidence"]] = relationship(
        back_populates="complaint", cascade="all, delete-orphan", order_by="ComplaintEvidence.submitted_at"
    )


class StatusHistory(Base):
    __tablename__ = "status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"))
    status: Mapped[str] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    public_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    complaint: Mapped["Complaint"] = relationship(back_populates="status_history")


class ComplaintEvidence(Base):
    __tablename__ = "complaint_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    submitter_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    file_path: Mapped[str] = mapped_column(String(500))
    original_filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(30))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    processed_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    metadata_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    metadata_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_extracted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    manual_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    manual_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    complaint: Mapped["Complaint"] = relationship(back_populates="evidence_items")
    submitter: Mapped["User"] = relationship(foreign_keys=[submitter_user_id])


class ComplaintConfirmation(Base):
    """A citizen's confirmation that they also observe an existing issue."""
    __tablename__ = "complaint_confirmations"
    __table_args__ = (UniqueConstraint("complaint_id", "user_id", name="uq_complaint_confirmation_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class WaterLeakVerification(Base):
    """Append-only admin record for physical water-leak verification stages."""
    __tablename__ = "water_leak_verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    method: Mapped[str | None] = mapped_column(String(40), nullable=True)
    result: Mapped[str | None] = mapped_column(String(30), nullable=True)
    findings: Mapped[str] = mapped_column(Text, nullable=False)

    infrastructure_source: Mapped[str | None] = mapped_column(String(300), nullable=True)
    infrastructure_supports_location: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    infrastructure_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    inspection_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    inspector_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    inspection_gps_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    inspection_gps_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    visible_water_accumulation: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    nearby_pipe_observations: Mapped[str | None] = mapped_column(Text, nullable=True)
    inspection_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    inspector_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    acoustic_test_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    acoustic_technician_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    acoustic_equipment_used: Mapped[str | None] = mapped_column(String(300), nullable=True)
    acoustic_test_location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    acoustic_test_result: Mapped[str | None] = mapped_column(String(30), nullable=True)
    acoustic_measured_readings: Mapped[str | None] = mapped_column(String(300), nullable=True)
    acoustic_units: Mapped[str | None] = mapped_column(String(80), nullable=True)
    acoustic_evidence_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    acoustic_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    pressure_test_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    pressure_technician_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pressure_test_duration: Mapped[str | None] = mapped_column(String(80), nullable=True)
    initial_pressure: Mapped[float | None] = mapped_column(Float, nullable=True)
    initial_pressure_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    final_pressure: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_pressure_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    pressure_drop: Mapped[float | None] = mapped_column(Float, nullable=True)
    pressure_test_result: Mapped[str | None] = mapped_column(String(30), nullable=True)
    pressure_report_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pressure_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    evidence_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    supporting_verification_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    final_decision: Mapped[str | None] = mapped_column(String(80), nullable=True)
    final_decision_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)

    equipment_details: Mapped[str | None] = mapped_column(String(300), nullable=True)

    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)




class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"
    __table_args__ = (UniqueConstraint("event_key", name="uq_notification_event_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    message_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    template_key: Mapped[str | None] = mapped_column(String(50), nullable=True)
    template_variables: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    recipient_phone_masked: Mapped[str | None] = mapped_column(String(24), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_response: Mapped[str | None] = mapped_column(String(200), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class SmsTestLog(Base):
    __tablename__ = "sms_test_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    opted_in_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    phone_masked: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_response: Mapped[str] = mapped_column(String(200), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PotholeAnalysis(Base):
    __tablename__ = "pothole_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    original_path: Mapped[str] = mapped_column(String(500))
    detection_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result_json: Mapped[str] = mapped_column(Text)
    image_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    complaint_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PotholeFieldAssessment(Base):
    """Inspector-recorded physical measurements and repair observations."""
    __tablename__ = "pothole_field_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    length_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    width_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    depth_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    measurement_method: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str | None] = mapped_column(String(30), nullable=True)
    repair_status: Mapped[str] = mapped_column(String(40), nullable=False)
    inspector_name: Mapped[str] = mapped_column(String(120), nullable=False)
    findings: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class UtilityInfrastructure(Base):
    """Admin-imported real utility GIS data; never populated with inferred pipes."""
    __tablename__ = "utility_infrastructure"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    geojson: Mapped[dict] = mapped_column(JSON, nullable=False)
    crs: Mapped[str] = mapped_column(String(40), default="UNVERIFIED", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class WasteSiteBoundary(Base):
    """Manually delineated waste-site geometry and explicitly approximate metrics."""
    __tablename__ = "waste_site_boundaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    boundary_geojson: Mapped[dict] = mapped_column(JSON, nullable=False)
    area_m2: Mapped[float] = mapped_column(Float, nullable=False)
    perimeter_m: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(40), default="manual_map_delineation", nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)




