from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, SecretStr, field_validator, model_validator

from app.services.phone import normalize_indian_mobile


class ProblemAnalysisRequest(BaseModel):
    input_text: str = Field(min_length=1, max_length=20000)

    @field_validator("input_text")
    @classmethod
    def input_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter some text to analyze.")
        return value


class ChatbotTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def trim_chat_content(cls, value: str) -> str:
        return value.strip()


class ChatbotRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[ChatbotTurn] = Field(default_factory=list, max_length=12)

    @field_validator("message")
    @classmethod
    def trim_chat_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Type a message to continue.")
        return value


class ChatbotResponse(BaseModel):
    reply: str
    source: Literal["ai", "help", "complaints"]
    configuration_required: bool = False
    action_path: Optional[Literal["/report"]] = None


class AnalyzedProblem(BaseModel):
    model_config = {"extra": "forbid"}

    problem_id: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=2000)
    priority: Literal["High", "Medium", "Low"]
    status: Literal["Pending", "In Progress", "Completed"]
    suggested_solution: str = Field(min_length=1, max_length=2000)
    dependencies: list[str] = Field(max_length=20)
    missing_information: list[str] = Field(max_length=20)
    assumptions: list[str] = Field(max_length=20)


class AnalysisSection(BaseModel):
    model_config = {"extra": "forbid"}

    section_id: str = Field(min_length=1, max_length=20)
    section_name: str = Field(min_length=1, max_length=100)
    section_summary: str = Field(min_length=1, max_length=1000)
    problems: list[AnalyzedProblem] = Field(min_length=1, max_length=30)


class ProblemAnalysisResult(BaseModel):
    model_config = {"extra": "forbid"}

    overall_summary: str = Field(min_length=1, max_length=2000)
    detected_intent: str = Field(min_length=1, max_length=500)
    sections: list[AnalysisSection] = Field(min_length=1, max_length=12)
    execution_plan: list[str] = Field(min_length=1, max_length=30)
    follow_up_questions: list[str] = Field(max_length=20)


class UserRegister(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=6)
    phone_number: Optional[str] = Field(default=None, max_length=20)
    sms_notifications_enabled: bool = False

    @field_validator("phone_number")
    @classmethod
    def validate_phone_number(cls, value):
        return normalize_indian_mobile(value)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str
    phone_number: Optional[str] = None
    sms_notifications_enabled: bool = False
    profile_image_path: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class UserProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone_number: Optional[str] = Field(default=None, max_length=20)
    sms_notifications_enabled: Optional[bool] = None

    @field_validator("phone_number")
    @classmethod
    def validate_phone_number(cls, value):
        return normalize_indian_mobile(value)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ComplaintCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10)
    latitude: float
    longitude: float
    address: Optional[str] = None


class ComplaintUpdate(BaseModel):
    status: Optional[Literal["pending", "in_progress", "resolved", "rejected", "confirmed_fault", "field_inspection_required", "more_evidence_required"]] = None
    priority: Optional[Literal["high", "medium", "low"]] = None
    admin_notes: Optional[str] = Field(default=None, max_length=2000)
    assigned_team: Optional[str] = Field(default=None, max_length=120)
    verification_action: Optional[Literal["confirm_fault", "request_inspection", "request_evidence", "reject", "metadata_checked", "visual_assessment", "mark_resolved"]] = None
    event_note: Optional[str] = Field(default=None, max_length=2000)
    @model_validator(mode="after")
    def require_rejection_reason(self):
        action_notes = (self.event_note or self.admin_notes or "").strip()
        required_actions = {"confirm_fault", "request_inspection", "request_evidence", "reject", "visual_assessment", "mark_resolved"}
        if self.verification_action in required_actions and not action_notes:
            raise ValueError("A note or reason is required for this verification action.")
        if self.verification_action == "request_inspection" and not (self.assigned_team and self.assigned_team.strip()):
            raise ValueError("Enter the inspection team or inspector to assign.")
        if (self.status == "rejected" or self.verification_action == "reject") and not action_notes:
            raise ValueError("A rejection reason is required.")
        return self


class SmsProgressUpdate(BaseModel):
    message: str = Field(min_length=3, max_length=500)

    @field_validator("message")
    @classmethod
    def trim_progress_message(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Enter a short progress update.")
        return value


class SmsSetupConfigRequest(BaseModel):
    auth_key: SecretStr
    flow_id: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    sender_id: str = Field(min_length=1, max_length=11, pattern=r"^[A-Za-z0-9]+$")
    dlt_template_id: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    dlt_approved: bool
    dlt_content: str = Field(min_length=10, max_length=1000)
    flow_content: str = Field(min_length=10, max_length=1000)
    replace_existing: bool = False


class SmsTestPreviewRequest(BaseModel):
    mobile_number: str = Field(min_length=8, max_length=25)


class SmsTestSendRequest(SmsTestPreviewRequest):
    confirm_send: bool
    confirm_consent: bool


class SmsLiveActivationRequest(BaseModel):
    confirm_live: bool


class WasteVerificationUpdate(BaseModel):
    stage: Literal[
        "suspected_dumping", "evidence_under_review", "field_inspection_required",
        "inspection_completed", "illegal_dumping_confirmed", "not_confirmed",
        "investigation_closed",
    ]
    findings: str = Field(min_length=3, max_length=2000)

    @field_validator("findings")
    @classmethod
    def trim_waste_findings(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Enter investigation findings before saving a stage.")
        return value


class PotholeFieldAssessmentCreate(BaseModel):
    length_cm: Optional[float] = Field(default=None, gt=0, le=100000)
    width_cm: Optional[float] = Field(default=None, gt=0, le=100000)
    depth_cm: Optional[float] = Field(default=None, ge=0, le=10000)
    measurement_method: Literal["tape_measure", "depth_gauge", "measuring_rod", "other"]
    severity: Optional[Literal["low", "medium", "high", "critical"]] = None
    repair_status: Literal["unassessed", "unrepaired", "scheduled", "repaired", "reinspection_required"]
    inspector_name: str = Field(min_length=2, max_length=120)
    findings: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def require_method_dimension(self):
        if not any(value is not None for value in (self.length_cm, self.width_cm, self.depth_cm)):
            raise ValueError("Enter at least one physical measurement collected during field inspection.")
        self.inspector_name = self.inspector_name.strip()
        self.findings = self.findings.strip()
        return self


class UtilityInfrastructureCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    source: str = Field(min_length=3, max_length=300)
    geojson: dict
    crs_confirmed: bool = False

    @field_validator("source", "name")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value


class WasteSiteBoundaryCreate(BaseModel):
    coordinates: list[tuple[float, float]] = Field(min_length=3, max_length=10000, description="WGS84 longitude, latitude pairs; the ring may be open or closed")
    notes: str = Field(min_length=3, max_length=1000)

    @field_validator("coordinates")
    @classmethod
    def validate_boundary_coordinates(cls, value):
        if len(set(value)) < 3 or any(not (-180 <= lon <= 180 and -90 <= lat <= 90) for lon, lat in value):
            raise ValueError("Enter at least three distinct valid WGS84 longitude, latitude points.")
        return value

    @field_validator("notes")
    @classmethod
    def trim_boundary_notes(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Explain how this boundary was delineated.")
        return value


class EvidenceReviewUpdate(BaseModel):
    review_note: Optional[str] = Field(default=None, max_length=1000)


class PhotoEvidenceReview(BaseModel):
    action: Literal["accept_independent", "reject", "request_more", "inconclusive", "note"]
    note: Optional[str] = Field(default=None, max_length=2000)
    independent_source: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_reason_or_source(self):
        if self.action == "reject" and not (self.note or "").strip():
            raise ValueError("A reason is required to reject photo evidence.")
        if self.action == "request_more" and not (self.note or "").strip():
            raise ValueError("Explain what additional evidence is needed.")
        if self.action == "accept_independent" and not (self.independent_source or "").strip():
            raise ValueError("Name the independent source used to verify the evidence.")
        if self.action in {"inconclusive", "note"} and not (self.note or "").strip():
            raise ValueError("Add a note describing the evidence review.")
        return self


class PhotoManualLocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    evidence_id: Optional[int] = Field(default=None, gt=0)


class WaterLeakVerificationCreate(BaseModel):
    status: Literal[
        "suspected_leakage", "infrastructure_records_check_pending",
        "infrastructure_records_verified", "field_inspection_required",
        "field_inspection_completed", "acoustic_test_pending",
        "acoustic_test_completed", "pressure_test_pending",
        "pressure_test_completed", "leakage_confirmed",
        "leakage_not_confirmed", "repair_assigned",
        "repair_in_progress", "repair_completed", "closure_verified", "closed",
    ]
    method: Optional[Literal[
        "field_inspection", "infrastructure_records", "acoustic_test",
        "pressure_test", "acoustic_pressure", "uploaded_evidence", "satellite_observation",
    ]] = None
    result: Optional[str] = Field(default=None, max_length=30)
    findings: str = Field(min_length=3, max_length=4000)

    # Infrastructure verification
    infrastructure_source: Optional[str] = Field(default=None, max_length=300)
    infrastructure_supports_location: Optional[bool] = None
    infrastructure_notes: Optional[str] = Field(default=None, max_length=4000)

    # Field inspection
    inspection_date: Optional[datetime] = None
    inspector_name: Optional[str] = Field(default=None, max_length=120)
    inspection_gps_latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    inspection_gps_longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    visible_water_accumulation: Optional[bool] = None
    nearby_pipe_observations: Optional[str] = Field(default=None, max_length=4000)
    inspection_notes: Optional[str] = Field(default=None, max_length=4000)
    inspector_remarks: Optional[str] = Field(default=None, max_length=4000)

    # Acoustic testing
    acoustic_test_date: Optional[datetime] = None
    acoustic_technician_name: Optional[str] = Field(default=None, max_length=120)
    acoustic_equipment_used: Optional[str] = Field(default=None, max_length=300)
    acoustic_test_location: Optional[str] = Field(default=None, max_length=300)
    acoustic_test_result: Optional[Literal["Pass", "Fail", "Inconclusive", "Not Performed"]] = None
    acoustic_measured_readings: Optional[str] = Field(default=None, max_length=300)
    acoustic_units: Optional[str] = Field(default=None, max_length=80)
    acoustic_evidence_path: Optional[str] = Field(default=None, max_length=500)
    acoustic_remarks: Optional[str] = Field(default=None, max_length=4000)

    # Pressure testing
    pressure_test_date: Optional[datetime] = None
    pressure_technician_name: Optional[str] = Field(default=None, max_length=120)
    pressure_test_duration: Optional[str] = Field(default=None, max_length=80)
    initial_pressure: Optional[float] = Field(default=None, ge=0, le=1000000)
    initial_pressure_unit: Optional[str] = Field(default=None, max_length=30)
    final_pressure: Optional[float] = Field(default=None, ge=0, le=1000000)
    final_pressure_unit: Optional[str] = Field(default=None, max_length=30)
    pressure_drop: Optional[float] = None
    pressure_test_result: Optional[Literal["Pass", "Fail", "Inconclusive", "Not Performed"]] = None
    pressure_report_path: Optional[str] = Field(default=None, max_length=500)
    pressure_remarks: Optional[str] = Field(default=None, max_length=4000)

    # Evidence and final decision
    evidence_ids: list[int] = Field(default_factory=list, max_length=20)
    supporting_verification_ids: list[int] = Field(default_factory=list, max_length=10)
    final_decision: Optional[str] = Field(default=None, max_length=80)
    final_decision_explanation: Optional[str] = Field(default=None, max_length=4000)

    equipment_details: Optional[str] = Field(default=None, max_length=300)

    @field_validator("acoustic_test_result", "pressure_test_result", mode="before")
    @classmethod
    def normalize_test_result(cls, value):
        if value is None:
            return None
        mapping = {
            "positive": "Pass", "negative": "Fail", "pass": "Pass",
            "fail": "Fail", "inconclusive": "Inconclusive",
            "not_performed": "Not Performed", "not performed": "Not Performed",
        }
        text = str(value).strip()
        return mapping.get(text.lower(), text)

    @model_validator(mode="after")
    def validate_method_details(self):
        if self.status == "infrastructure_records_verified" and self.method != "infrastructure_records":
            raise ValueError("Infrastructure verification records require the infrastructure records method.")
        if self.status == "field_inspection_completed" and self.method != "field_inspection":
            raise ValueError("Field inspection completion requires the field inspection method.")
        if self.status == "acoustic_test_completed" and self.method != "acoustic_test":
            raise ValueError("Acoustic test completion requires the acoustic test method.")
        if self.status == "pressure_test_completed" and self.method != "pressure_test":
            raise ValueError("Pressure test completion requires the pressure test method.")

        if self.method == "field_inspection":
            if not self.inspection_date or not (self.inspector_name or "").strip():
                raise ValueError("Field inspection records require an inspection date and inspector name.")
            if not (self.result or "").strip():
                raise ValueError("Field inspection records require an explicit inspection result.")
            if not self.evidence_ids:
                raise ValueError("Attach at least one inspection photograph to the field inspection record.")

        if self.method == "infrastructure_records":
            if not (self.infrastructure_source or "").strip() and not (self.infrastructure_notes or "").strip():
                raise ValueError("Infrastructure checks require a source or record reference.")

        if self.method == "acoustic_test":
            if not self.acoustic_test_result:
                raise ValueError("Acoustic tests require an explicit result.")
            if not (self.acoustic_equipment_used or self.equipment_details or "").strip():
                raise ValueError("Acoustic tests require equipment details.")
            if not self.acoustic_test_date or not (self.acoustic_technician_name or "").strip() or not (self.acoustic_test_location or "").strip():
                raise ValueError("Acoustic tests require the test date/time, technician name, and test location.")
            if self.acoustic_test_result == "Pass" and not (self.acoustic_measured_readings or "").strip():
                raise ValueError("A passing acoustic test requires measured readings.")
            if self.acoustic_test_result == "Pass" and not (self.acoustic_units or "").strip():
                raise ValueError("A passing acoustic test requires units for its readings.")

        if self.method == "pressure_test":
            if not self.pressure_test_result:
                raise ValueError("Pressure tests require an explicit result.")
            if not (self.pressure_technician_name or "").strip():
                raise ValueError("Pressure tests require a technician name.")
            if not self.pressure_test_date or not (self.pressure_test_duration or "").strip():
                raise ValueError("Pressure tests require a test date/time and duration.")
            if self.pressure_test_result == "Pass" and (self.initial_pressure is None or self.final_pressure is None):
                raise ValueError("A passing pressure test requires initial and final pressure readings.")
            if self.pressure_test_result == "Pass" and not (self.initial_pressure_unit or "").strip():
                raise ValueError("A passing pressure test requires a pressure unit.")
            if self.initial_pressure is not None and self.final_pressure is not None and self.initial_pressure_unit != self.final_pressure_unit:
                raise ValueError("Initial and final pressure readings must use the same unit.")
            if self.initial_pressure is not None and self.final_pressure is not None:
                calculated_drop = self.initial_pressure - self.final_pressure
                if self.pressure_drop is not None and abs(self.pressure_drop - calculated_drop) > 0.01:
                    raise ValueError("Pressure drop must equal initial pressure minus final pressure.")
                self.pressure_drop = calculated_drop

        if self.status == "leakage_confirmed":
            if not (self.final_decision_explanation or "").strip():
                raise ValueError("Leakage confirmation requires a final decision explanation.")
            if not self.supporting_verification_ids:
                raise ValueError("Leakage confirmation requires selected supporting verification records.")
        if self.status == "leakage_not_confirmed" and not (self.final_decision_explanation or self.findings or "").strip():
            raise ValueError("Marking a leak not confirmed requires an explanation.")
        return self


class StatusHistoryResponse(BaseModel):
    id: int
    status: str
    changed_at: datetime
    public_message: Optional[str] = None

    model_config = {"from_attributes": True}


class AdminStatusHistoryResponse(StatusHistoryResponse):
    note: Optional[str] = None
    event_type: Optional[str] = None
    actor_user_id: Optional[int] = None
    actor_name: Optional[str] = None

    model_config = {"from_attributes": True}


class ComplaintResponse(BaseModel):
    id: int
    user_id: int
    title: str
    description: str
    category: str
    priority: str
    status: str
    department: str
    image_path: Optional[str]
    pothole_analysis_id: Optional[int] = None
    pothole_detection_path: Optional[str] = None
    pothole_result: Optional[dict] = None
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    video_path: Optional[str] = None
    video_width: Optional[int] = None
    video_height: Optional[int] = None
    video_duration_seconds: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    address: Optional[str]
    ai_confidence: Optional[float]
    created_at: datetime
    updated_at: datetime
    status_history: list[StatusHistoryResponse] = Field(default_factory=list)
    evidence_items: list["EvidenceResponse"] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class EvidenceResponse(BaseModel):
    id: int
    file_path: str
    original_filename: str
    media_type: str
    description: Optional[str] = None
    submitted_at: datetime
    reviewed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class AdminEvidenceResponse(EvidenceResponse):
    review_note: Optional[str] = None
    submitter_user_id: Optional[int] = None
    uploader_name: Optional[str] = None
    uploader_role: Optional[str] = None
    sha256_current: Optional[str] = None
    duplicate_of: Optional[str] = None
    file_size_bytes: Optional[int] = None
    mime_type: Optional[str] = None
    sha256: Optional[str] = None
    processed_sha256: Optional[str] = None
    metadata_json: Optional[dict] = None
    metadata_status: Optional[str] = None
    metadata_error: Optional[str] = None
    metadata_extracted_at: Optional[datetime] = None
    manual_latitude: Optional[float] = None
    manual_longitude: Optional[float] = None


class AdminComplaintResponse(ComplaintResponse):
    admin_notes: Optional[str] = None
    assigned_team: Optional[str] = None
    photo_source: Optional[str] = None
    photo_datetime_original: Optional[str] = None
    photo_create_date: Optional[str] = None
    photo_gps_latitude: Optional[float] = None
    photo_gps_longitude: Optional[float] = None
    photo_make: Optional[str] = None
    photo_model: Optional[str] = None
    photo_sha256: Optional[str] = None
    photo_processed_sha256: Optional[str] = None
    photo_file_size_bytes: Optional[int] = None
    photo_original_filename: Optional[str] = None
    photo_mime_type: Optional[str] = None
    photo_metadata: Optional[dict] = None
    photo_metadata_status: Optional[str] = None
    photo_metadata_error: Optional[str] = None
    photo_metadata_extracted_at: Optional[datetime] = None
    photo_uploaded_at: Optional[datetime] = None
    photo_manual_latitude: Optional[float] = None
    photo_manual_longitude: Optional[float] = None
    photo_evidence_status: Optional[str] = None
    photo_evidence_note: Optional[str] = None
    photo_verified_source: Optional[str] = None
    device_gps_latitude: Optional[float] = None
    device_gps_longitude: Optional[float] = None
    submitter_name: Optional[str] = None
    submitter_email: Optional[str] = None
    submitter_phone_masked: Optional[str] = None
    original_file_sha256_current: Optional[str] = None
    evidence_items: list[AdminEvidenceResponse] = Field(default_factory=list)
    status_history: list[AdminStatusHistoryResponse] = Field(default_factory=list)


class AIAnalysisResult(BaseModel):
    category: str
    priority: str
    department: str
    confidence: float
    nlp_keywords: list[str]


class HotspotPoint(BaseModel):
    latitude: float
    longitude: float
    count: int
    dominant_category: str


class AnalyticsSummary(BaseModel):
    total_complaints: int
    by_status: dict[str, int]
    by_category: dict[str, int]
    by_priority: dict[str, int]
    by_department: dict[str, int]
    hotspots: list[HotspotPoint]
    gee_available: bool













class GeospatialComparisonRequest(BaseModel):
    report_id: Optional[int] = Field(default=None, ge=1)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=2500, ge=250, le=10000)
    before_start: date
    before_end: date
    after_start: date
    after_end: date

    @model_validator(mode="after")
    def validate_periods(self):
        if not (self.before_start < self.before_end < self.after_start < self.after_end):
            raise ValueError("Choose chronological, non-overlapping date ranges.")
        if self.after_end >= date.today():
            raise ValueError("The comparison end dates must be before today.")
        return self
