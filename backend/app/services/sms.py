"""Consent-aware SMS outbox and MSG91 Flow integration.

The HTTP request that changes a report only writes an outbox row. A background
worker sends it later, so a provider outage never blocks a report update.
"""

import asyncio
import json
import logging
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import (
    MSG91_AUTH_KEY,
    MSG91_FLOW_CONTENT,
    MSG91_TEMPLATE_IN_PROGRESS,
    MSG91_TEMPLATE_NEW,
    MSG91_TEMPLATE_PENDING,
    MSG91_TEMPLATE_RESOLVED,
    MSG91_TEMPLATE_UPDATE,
    SMS_MODE,
)
from app.database import SessionLocal
from app.models import Complaint, NotificationOutbox, User
from app.services.phone import normalize_mobile_number
from app.services.sms_setup import variables_for_flow

logger = logging.getLogger(__name__)
MSG91_FLOW_URL = "https://control.msg91.com/api/v5/flow"
MAX_ATTEMPTS = 5
REQUEST_TIMEOUT_SECONDS = 10
POLL_INTERVAL_SECONDS = 5

EVENT_LABELS = {
    "created": "Report submitted",
    "pending": "Pending review",
    "in_progress": "Work in progress",
    "resolved": "Report resolved",
    "accepted": "Report accepted",
    "rejected": "Report rejected",
    "more_evidence_requested": "Additional evidence requested",
    "evidence_uploaded": "Additional evidence received",
    "investigation_evidence_added": "Investigation evidence added",
    "investigation_assigned": "Investigation assigned",
    "priority_updated": "Report priority updated",
    "field_inspection_scheduled": "Field inspection scheduled",
    "field_inspection_completed": "Field inspection completed",
    "investigation_started": "Investigation started",
    "investigation_completed": "Investigation completed",
    "report_closed": "Report closed",
    "progress_update": "Progress update",
    "status_changed": "Report status updated",
    "water_satellite_anomaly": "Satellite observation recorded",
    "water_field_inspection": "Field inspection completed",
    "water_infrastructure_check": "Infrastructure check completed",
    "water_acoustic_test": "Acoustic/pressure test completed",
    "water_leakage_confirmed": "Water leakage confirmed",
    "water_leakage_not_confirmed": "Water leakage not confirmed",
    "illegal_waste_investigation": "Illegal waste investigation started",
    "illegal_dump_verified": "Illegal dumping verified",
}
EVENT_DEFAULTS = {
    "created": "Your report was registered and is awaiting review",
    "pending": "Your report is waiting for review",
    "in_progress": "Work on your report is now in progress",
    "resolved": "Your report has been marked resolved; thank you for helping your community",
    "accepted": "An administrator accepted your report",
    "rejected": "An administrator rejected your report; view the reason in your dashboard",
    "more_evidence_requested": "Please sign in to see what additional evidence is needed",
    "evidence_uploaded": "Your additional evidence was received and is awaiting review",
    "investigation_evidence_added": "An administrator added evidence to your report investigation",
    "investigation_assigned": "Your report was assigned to the responsible team",
    "priority_updated": "An administrator updated the priority of your report",
    "field_inspection_scheduled": "A field inspection has been requested for your report",
    "field_inspection_completed": "A field inspection update was recorded",
    "investigation_started": "The investigation into your report has started",
    "investigation_completed": "The investigation is complete; view the outcome in your dashboard",
    "report_closed": "Your report investigation has been closed",
    "progress_update": "An administrator added a progress update",
    "status_changed": "The status of your report has changed",
    "water_satellite_anomaly": "A satellite observation was recorded as supporting evidence only",
    "water_field_inspection": "The water-leak field inspection was recorded",
    "water_infrastructure_check": "The utility infrastructure check was recorded",
    "water_acoustic_test": "The acoustic or pressure test was recorded",
    "water_leakage_confirmed": "Leakage was confirmed after field and test verification",
    "water_leakage_not_confirmed": "The investigation did not confirm water leakage",
    "illegal_waste_investigation": "An investigation into the suspected waste dumping has started",
    "illegal_dump_verified": "The illegal dumping report was verified by an administrator",
}

LEGACY_MESSAGES = {
    "created": "Your report #{id} has been submitted successfully. Status: Pending Review.",
    "pending": "Your report #{id} is now Pending Review.",
    "in_progress": "Work on your report #{id} is now in progress.",
    "resolved": "Your report #{id} has been marked resolved. Thank you for helping your community.",
}
LEGACY_TEMPLATES = {
    "created": MSG91_TEMPLATE_NEW,
    "pending": MSG91_TEMPLATE_PENDING,
    "in_progress": MSG91_TEMPLATE_IN_PROGRESS,
    "resolved": MSG91_TEMPLATE_RESOLVED,
}
# Kept as a stable test/configuration seam for the original SMS integration.
TEMPLATES = dict(LEGACY_TEMPLATES)
SUPPORTED_EVENTS = set(EVENT_LABELS) | set(LEGACY_MESSAGES)


class SmsProvider(Protocol):
    def send(self, phone_number: str, template_id: str, complaint_id: int, variables: dict[str, str] | None = None) -> str | None: ...


class Msg91Provider:
    def send(self, phone_number: str, template_id: str, complaint_id: int, variables: dict[str, str] | None = None) -> str | None:
        return _send_msg91(phone_number, template_id, complaint_id, variables)


def safe_sms_text(value: str | None, maximum: int = 120) -> str:
    """Remove contact details and unsafe control characters from admin notes."""
    value = (value or "").replace("\r", " ").replace("\n", " ")
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "contact details", value)
    value = re.sub(r"(?<!\w)\+?[\d][\d\s().-]{7,}\d(?!\w)", "contact details", value)
    value = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value.rstrip(" .?!")[:maximum]


def mask_phone_number(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    return f"****{digits[-4:]}" if len(digits) >= 4 else "****"


def compose_message(complaint: Complaint, event_type: str, custom_message: str | None = None) -> str:
    report_id = complaint.id
    label = EVENT_LABELS.get(event_type, "Report update")
    category = (complaint.category or "civic issue").replace("_", " ")
    note = safe_sms_text(custom_message)
    if not note:
        note = EVENT_DEFAULTS.get(event_type, "Please log in to view the latest details")
    return f"Smart City Reporting: Report #{report_id} ({category}) update: {label}. {note}. Log in to your dashboard for details."[:320]


def template_variables_for(complaint: Complaint, event_type: str, custom_message: str | None = None) -> dict[str, str]:
    note = safe_sms_text(custom_message)
    if not note:
        note = EVENT_DEFAULTS.get(event_type, "Please log in to view the latest details")
    category = safe_sms_text((complaint.category or "civic issue").replace("_", " "), maximum=45)
    label = safe_sms_text(EVENT_LABELS.get(event_type, "Report update"), maximum=45)
    summary = " ".join(part for part in (category, label, note) if part)
    # MSG91's India DLT guidance allows 1-2 variables. Keep one numeric report
    # reference and one short alphanumeric summary (<=40 chars per variable).
    summary = "".join(character for character in summary if character.isalnum() or character.isspace())
    return {
        "VAR1": str(complaint.id),
        "VAR2": " ".join(summary.split())[:40],
    }


def render_flow_content(content: str, variables: dict[str, str]) -> str:
    """Render MSG91's ##VARn## Flow variables for an exact local preview."""
    rendered = content
    for key, value in variables.items():
        rendered = rendered.replace(f"##{key}##", value)
    return rendered


def preview_flow_message(complaint: Complaint, event_type: str, custom_message: str | None = None) -> str:
    variables = template_variables_for(complaint, event_type, custom_message)
    return render_flow_content(MSG91_FLOW_CONTENT, variables) if MSG91_FLOW_CONTENT else compose_message(complaint, event_type, custom_message)


def message_for(notification: NotificationOutbox) -> str:
    if notification.message_text:
        return notification.message_text
    template = LEGACY_MESSAGES.get(notification.event_type, "Your report #{id} has an update.")
    return f"Smart City Reporting: {template.format(id=notification.complaint_id)}"


def enqueue_notification(
    db: Session,
    complaint: Complaint,
    event_type: str,
    event_key: str | None = None,
    custom_message: str | None = None,
) -> NotificationOutbox:
    if event_type not in SUPPORTED_EVENTS:
        raise ValueError("Unsupported SMS notification event")
    event_key = event_key or f"complaint:{complaint.id}:{event_type}"
    existing = db.query(NotificationOutbox).filter_by(event_key=event_key).first()
    if existing:
        return existing

    user = db.get(User, complaint.user_id)
    template_key = "msg91_update" if MSG91_TEMPLATE_UPDATE else (event_type if event_type in LEGACY_TEMPLATES else "msg91_update")
    notification = NotificationOutbox(
        event_key=event_key,
        event_type=event_type,
        complaint_id=complaint.id,
        user_id=complaint.user_id,
        message_text=compose_message(complaint, event_type, custom_message),
        template_key=template_key,
        template_variables=template_variables_for(complaint, event_type, custom_message),
        recipient_phone_masked=mask_phone_number(user.phone_number if user else None),
        status="queued",
    )
    db.add(notification)
    return notification


def preview_message(complaint: Complaint, message: str) -> str:
    return compose_message(complaint, "progress_update", message)


def _send_msg91(
    phone_number: str,
    template_id: str,
    complaint_id: int,
    variables: dict[str, str] | None = None,
) -> str | None:
    if not MSG91_AUTH_KEY or not template_id:
        raise ValueError("SMS provider configuration is incomplete")
    recipient: dict[str, str] = {"mobiles": phone_number, "VAR1": str(complaint_id)}
    if variables:
        recipient.update({key: value[:40] for key, value in variables.items() if key in {"VAR1", "VAR2"}})
    body = json.dumps({"template_id": template_id, "recipients": [recipient]}).encode("utf-8")
    request = urllib.request.Request(
        MSG91_FLOW_URL,
        data=body,
        headers={"accept": "application/json", "authkey": MSG91_AUTH_KEY, "content-type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            result = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raise RuntimeError("SMS provider returned an HTTP error") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("SMS provider could not be reached") from exc
    if isinstance(result, dict) and str(result.get("type", "")).lower() == "error":
        raise RuntimeError("SMS provider rejected the request")
    message_id = result.get("message") if isinstance(result, dict) else None
    return str(message_id)[:120] if message_id else None


def dispatch_notification(notification_id: int, session_factory=SessionLocal) -> None:
    db = session_factory()
    try:
        claimed = db.query(NotificationOutbox).filter(
            NotificationOutbox.id == notification_id,
            NotificationOutbox.status == "queued",
        ).update(
            {
                NotificationOutbox.status: "processing",
                NotificationOutbox.attempts: NotificationOutbox.attempts + 1,
                NotificationOutbox.updated_at: datetime.utcnow(),
            },
            synchronize_session=False,
        )
        if claimed != 1:
            db.rollback()
            return
        db.commit()
        notification = db.get(NotificationOutbox, notification_id)
        user = db.get(User, notification.user_id)
        now = datetime.utcnow()
        if user is None or not user.phone_number:
            notification.status = "skipped"
            notification.last_error = "No registered mobile number"
            notification.provider_response = "Not sent: no registered mobile number"
            notification.processed_at = now
            db.commit()
            return
        if not user.sms_notifications_enabled:
            notification.status = "skipped"
            notification.last_error = "SMS consent is not enabled"
            notification.provider_response = "Not sent: SMS consent is disabled"
            notification.processed_at = now
            db.commit()
            return

        try:
            phone_number = normalize_mobile_number(user.phone_number)
        except ValueError:
            phone_number = None
        if not phone_number:
            notification.status = "skipped"
            notification.last_error = "Registered mobile number is invalid"
            notification.provider_response = "Not sent: registered mobile number is invalid"
            notification.processed_at = now
            db.commit()
            return

        if SMS_MODE == "simulation":
            notification.status = "simulated"
            notification.last_error = None
            notification.provider_response = "Simulation only; no SMS was sent"
            notification.processed_at = now
            db.commit()
            logger.info("SMS simulation recorded: event_id=%s report_id=%s", notification.id, notification.complaint_id)
            return

        if SMS_MODE != "msg91":
            notification.status = "failed"
            notification.last_error = "Unsupported SMS_MODE"
            notification.provider_response = "Not sent: unsupported SMS provider mode"
            notification.next_attempt_at = None
            notification.processed_at = now
            db.commit()
            return

        generic_template = bool(MSG91_TEMPLATE_UPDATE)
        template_id = MSG91_TEMPLATE_UPDATE or TEMPLATES.get(notification.event_type)
        if not MSG91_AUTH_KEY or not template_id:
            notification.status = "failed"
            notification.last_error = "SMS provider configuration is incomplete"
            notification.provider_response = "Not sent: required MSG91 Flow template is not configured"
            notification.next_attempt_at = None
            notification.processed_at = now
            db.commit()
            return

        variables = None
        if generic_template:
            # Older queued rows may have the prior four-variable payload. Rebuild
            # those into the current two-variable DLT-compatible mapping.
            stored_variables = notification.template_variables or {}
            if "VAR3" in stored_variables or "VAR4" in stored_variables:
                variables = template_variables_for(complaint, notification.event_type, stored_variables.get("VAR4"))
            else:
                variables = stored_variables or template_variables_for(complaint, notification.event_type)
            variables = variables_for_flow(variables, MSG91_FLOW_CONTENT)

        provider: SmsProvider = Msg91Provider()
        provider_id = provider.send(phone_number, template_id, notification.complaint_id, variables)
        notification.status = "accepted"
        notification.provider_message_id = provider_id
        notification.provider_response = "Accepted by MSG91; delivery receipt is not configured"
        notification.last_error = None
        notification.processed_at = datetime.utcnow()
        notification.sent_at = notification.processed_at
        db.commit()
    except Exception as exc:
        db.rollback()
        notification = db.get(NotificationOutbox, notification_id)
        if notification is not None:
            notification.last_error = type(exc).__name__
            notification.provider_response = "Provider request failed; retry scheduled"
            if notification.attempts >= MAX_ATTEMPTS:
                notification.status = "failed"
                notification.next_attempt_at = None
            else:
                notification.status = "queued"
                notification.next_attempt_at = datetime.utcnow() + timedelta(
                    seconds=min(60 * (2 ** max(notification.attempts - 1, 0)), 3600)
                )
            notification.processed_at = datetime.utcnow()
            db.commit()
        logger.warning("SMS notification processing failed: event_id=%s error_type=%s", notification_id, type(exc).__name__)
    finally:
        db.close()


def process_due_notifications(session_factory=SessionLocal) -> None:
    db = session_factory()
    now = datetime.utcnow()
    try:
        stale_before = now - timedelta(minutes=10)
        db.query(NotificationOutbox).filter(
            NotificationOutbox.status == "processing",
            NotificationOutbox.updated_at < stale_before,
        ).update({NotificationOutbox.status: "queued"}, synchronize_session=False)
        db.commit()
        ids = [row.id for row in db.query(NotificationOutbox.id).filter(
            NotificationOutbox.status == "queued",
            or_(NotificationOutbox.next_attempt_at.is_(None), NotificationOutbox.next_attempt_at <= now),
        ).order_by(NotificationOutbox.created_at).limit(20).all()]
    finally:
        db.close()
    for notification_id in ids:
        dispatch_notification(notification_id, session_factory)


async def notification_worker(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(process_due_notifications)
        except Exception as exc:
            logger.warning("SMS outbox polling failed: error_type=%s", type(exc).__name__)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=POLL_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            pass
