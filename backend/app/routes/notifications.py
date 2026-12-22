"""Authenticated citizen notification history endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import NotificationOutbox, User
from app.services.sms import message_for

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("/sms")
def get_my_sms_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = db.query(NotificationOutbox).filter(
        NotificationOutbox.user_id == current_user.id
    ).order_by(NotificationOutbox.created_at.desc(), NotificationOutbox.id.desc()).limit(100).all()
    return [{
        "id": item.id,
        "complaint_id": item.complaint_id,
        "event_type": item.event_type,
        "message": message_for(item),
        "status": item.status,
        "created_at": item.created_at,
        "processed_at": item.processed_at,
        "sent_at": item.sent_at,
        "provider_response": item.provider_response,
    } for item in rows]
