import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app import config
from app.auth import get_admin_user
from app.database import get_db
from app.models import NotificationOutbox, SmsTestLog, User
from app.schemas import SmsLiveActivationRequest, SmsSetupConfigRequest, SmsTestPreviewRequest, SmsTestSendRequest
from app.services.phone import normalize_mobile_number
from app.services.sms import Msg91Provider, mask_phone_number, preview_flow_message, template_variables_for
from app.services.sms_setup import FLOW_ENDPOINT, is_loopback_address, validate_template_mapping, variables_for_flow, write_backend_env

router = APIRouter(prefix="/api/admin/sms-setup", tags=["admin-sms-setup"])
BACKEND_ENV_FILE = Path(config.BASE_DIR) / ".env"


def _consent_metrics(db: Session) -> dict:
    users = db.query(User).filter(User.sms_notifications_enabled.is_(True)).all()
    valid = 0
    mobile_count = 0
    for user in users:
        if not user.phone_number:
            continue
        mobile_count += 1
        try:
            valid += bool(normalize_mobile_number(user.phone_number))
        except ValueError:
            pass
    return {"opted_in_users": len(users), "with_mobile": mobile_count, "with_valid_mobile": valid, "enforced": True}


def _status(db: Session) -> dict:
    mode = config.SMS_MODE
    mapping = validate_template_mapping(config.MSG91_DLT_CONTENT, config.MSG91_FLOW_CONTENT)
    consent = _consent_metrics(db)
    env_text = (BACKEND_ENV_FILE.parent / ".gitignore").read_text(encoding="utf-8", errors="ignore") if (BACKEND_ENV_FILE.parent / ".gitignore").exists() else ""
    ignored = any(line.strip() == ".env" for line in env_text.splitlines())
    checks = {
        "sms_mode_supported": mode in {"simulation", "msg91"},
        "auth_key_present": bool(config.MSG91_AUTH_KEY.strip()),
        "flow_id_present": bool(config.MSG91_TEMPLATE_UPDATE.strip()),
        "sender_id_present": bool(config.MSG91_SENDER_ID.strip()),
        "dlt_template_id_present": bool(config.MSG91_DLT_TEMPLATE_ID.strip()),
        "dlt_approval_recorded": config.MSG91_DLT_APPROVED,
        "template_mapping_valid": mapping["valid"],
        "consent_and_mobile_checks_enforced": True,
        "env_git_ignored": ignored,
    }
    latest = db.query(SmsTestLog).order_by(SmsTestLog.created_at.desc(), SmsTestLog.id.desc()).first()
    return {
        "mode": mode,
        "provider": "MSG91 Flow",
        "flow_endpoint": FLOW_ENDPOINT,
        "auth_key_configured": checks["auth_key_present"],
        "flow_id_configured": checks["flow_id_present"],
        "sender_id_configured": checks["sender_id_present"],
        "dlt_template_id_configured": checks["dlt_template_id_present"],
        "dlt_approval_recorded_by_admin": checks["dlt_approval_recorded"],
        "dlt_approval_note": "This is an administrator attestation, not a live carrier or MSG91 portal verification.",
        "template_mapping": mapping,
        "consent": consent,
        "queued_notification_count": db.query(NotificationOutbox).filter(NotificationOutbox.status == "queued").count(),
        "checks": checks,
        "ready_for_live": all(checks.values()),
        "live_activation_requires_test": True,
        "env_git_ignored": ignored,
        "latest_test": None if latest is None else {
            "id": latest.id, "status": latest.status, "phone_masked": latest.phone_masked,
            "provider_response": latest.provider_response, "last_error": latest.last_error,
            "created_at": latest.created_at,
        },
    }


@router.get("")
def get_sms_setup_status(db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    """Read-only validation; does not contact MSG91 or expose secret values."""
    return _status(db)


@router.post("/check")
def check_sms_setup(db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    """Run local configuration checks only. Never sends a provider request."""
    return {**_status(db), "checked_at": datetime.utcnow(), "provider_contacted": False}


@router.post("/configure")
def save_sms_setup(payload: SmsSetupConfigRequest, request: Request, db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    client_host = request.client.host if request.client else None
    if request.url.scheme != "https" and not is_loopback_address(client_host):
        raise HTTPException(400, "Submit MSG91 credentials only over HTTPS or from this machine using localhost.")
    auth_key = payload.auth_key.get_secret_value().strip()
    if not 8 <= len(auth_key) <= 256 or any(character in auth_key for character in "\r\n\x00"):
        raise HTTPException(422, "Enter a valid MSG91 Auth Key.")
    if not payload.dlt_approved:
        raise HTTPException(422, "Only configure a DLT content template after your telecom provider has approved it.")
    mapping = validate_template_mapping(payload.dlt_content, payload.flow_content)
    if not mapping["valid"]:
        raise HTTPException(422, {"message": "The entered Flow and DLT template do not match.", "errors": mapping["errors"]})
    updates = {
        "MSG91_AUTH_KEY": auth_key,
        "MSG91_TEMPLATE_UPDATE": payload.flow_id.strip(),
        "MSG91_SENDER_ID": payload.sender_id.strip().upper(),
        "MSG91_DLT_TEMPLATE_ID": payload.dlt_template_id.strip(),
        "MSG91_DLT_APPROVED": "true",
        "MSG91_DLT_CONTENT": payload.dlt_content.strip(),
        "MSG91_FLOW_CONTENT": payload.flow_content.strip(),
    }
    try:
        write_result = write_backend_env(updates, replace_existing=payload.replace_existing, env_path=BACKEND_ENV_FILE)
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.query(SmsTestLog).filter(SmsTestLog.status == "accepted").update(
        {SmsTestLog.status: "stale", SmsTestLog.provider_response: "SMS settings changed after this test; run a new test before activation."},
        synchronize_session=False,
    )
    db.commit()
    return {
        "saved": True, "requires_restart": True, "mode_changed": False,
        "message": "Backend settings saved without changing SMS_MODE. Restart the backend, then run Check Configuration.",
        "configured_fields": ["MSG91 Auth Key", "Flow ID", "Sender ID", "DLT template ID", "approved template text"],
        "auth_key_value_returned": False, "file_security": write_result,
    }


def _eligible_test_recipient(mobile_number: str, db: Session) -> tuple[str, User]:
    try:
        normalized = normalize_mobile_number(mobile_number)
    except ValueError as exc:
        raise HTTPException(422, "Enter a valid mobile number, including the country code.") from exc
    for user in db.query(User).filter(User.sms_notifications_enabled.is_(True), User.phone_number.is_not(None)).all():
        try:
            if normalize_mobile_number(user.phone_number) == normalized:
                return normalized, user
        except ValueError:
            continue
    raise HTTPException(409, "That number does not match an application user with SMS consent enabled.")


@router.post("/test-preview")
def preview_sms_test(payload: SmsTestPreviewRequest, db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    normalized, _recipient = _eligible_test_recipient(payload.mobile_number, db)
    status = _status(db)
    variables = variables_for_flow({"VAR1": "0", "VAR2": "SMS setup test"}, config.MSG91_FLOW_CONTENT)
    from app.services.sms import render_flow_content
    message = render_flow_content(config.MSG91_FLOW_CONTENT, variables)
    return {
        "message": message, "recipient_masked": mask_phone_number(normalized),
        "consent_enabled": True, "configuration_ready": status["ready_for_live"],
        "provider_mode": status["mode"], "will_send_on_confirm": status["ready_for_live"],
        "notice": "Preview only. No provider request was made.",
    }


@router.post("/test-send")
def send_one_sms_test(payload: SmsTestSendRequest, db: Session = Depends(get_db), admin_user: User = Depends(get_admin_user)):
    if not payload.confirm_send or not payload.confirm_consent:
        raise HTTPException(422, "Confirm both the one-message test and the recipient's SMS consent.")
    normalized, recipient = _eligible_test_recipient(payload.mobile_number, db)
    if not _status(db)["ready_for_live"]:
        raise HTTPException(503, "Configuration checks must pass before sending a test SMS.")
    recent = db.query(SmsTestLog).filter(SmsTestLog.actor_user_id == admin_user.id, SmsTestLog.created_at >= datetime.utcnow() - timedelta(seconds=60)).first()
    if recent:
        raise HTTPException(429, "One test message was already attempted in the last 60 seconds.")
    variables = variables_for_flow({"VAR1": "0", "VAR2": "SMS setup test"}, config.MSG91_FLOW_CONTENT)
    log = SmsTestLog(actor_user_id=admin_user.id, opted_in_user_id=recipient.id, phone_masked=mask_phone_number(normalized) or "****", status="processing", provider_response="Test request in progress")
    db.add(log); db.commit(); db.refresh(log)
    try:
        provider_id = Msg91Provider().send(normalized, config.MSG91_TEMPLATE_UPDATE, 0, variables)
        log.status = "accepted"
        log.provider_message_id = provider_id
        log.provider_response = "Accepted by MSG91; handset delivery is not confirmed without a delivery receipt."
    except Exception as exc:
        log.status = "failed"
        log.last_error = type(exc).__name__
        log.provider_response = "MSG91 did not accept the test request. No automatic retry was scheduled."
    db.commit(); db.refresh(log)
    return {"id": log.id, "status": log.status, "phone_masked": log.phone_masked, "provider_response": log.provider_response, "last_error": log.last_error, "created_at": log.created_at}


@router.post("/activate-live")
def activate_live_sms(payload: SmsLiveActivationRequest, db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    if not payload.confirm_live:
        raise HTTPException(422, "Explicitly confirm live SMS activation.")
    status = _status(db)
    if not status["ready_for_live"]:
        raise HTTPException(409, "Resolve all configuration checks before live activation.")
    if not status["latest_test"] or status["latest_test"]["status"] != "accepted":
        raise HTTPException(409, "Send and obtain provider acceptance for one opted-in test message before activation.")
    if status["queued_notification_count"]:
        raise HTTPException(409, "Drain or review queued notifications in simulation before enabling live delivery.")
    try:
        write_backend_env({"SMS_MODE": "msg91"}, replace_existing=True, env_path=BACKEND_ENV_FILE)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"activated": True, "requires_restart": True, "message": "Live mode was explicitly selected. Restart the backend to apply it."}
