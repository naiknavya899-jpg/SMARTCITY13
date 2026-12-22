"""Authenticated serving for files stored under the private upload directory."""

from pathlib import Path
import mimetypes

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import UPLOAD_DIR
from app.database import get_db
from app.models import Complaint, ComplaintEvidence, PotholeAnalysis, User

router = APIRouter(prefix="/api/media", tags=["secure media"])


def _relative_path(raw_path: str) -> tuple[str, Path]:
    """Validate a stored upload reference and resolve it inside UPLOAD_DIR."""
    if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path or "\\" in raw_path:
        raise HTTPException(status_code=404, detail="Media not found.")
    relative = raw_path.removeprefix("/uploads/")
    candidate = Path(relative)
    if candidate.is_absolute() or any(part in {"", ".", ".."} for part in candidate.parts):
        raise HTTPException(status_code=404, detail="Media not found.")
    root = UPLOAD_DIR.resolve()
    target = (root / candidate).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=404, detail="Media not found.")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Media not found.")
    return relative, target


def _path_variants(relative: str) -> set[str]:
    return {relative, f"/uploads/{relative}"}


def _is_authorized(relative: str, db: Session, user: User) -> bool:
    variants = _path_variants(relative)
    if db.query(User.id).filter(User.profile_image_path.in_(variants), User.id == user.id).first():
        return True

    complaint = db.query(Complaint).filter(
        (Complaint.image_path.in_(variants))
        | (Complaint.video_path.in_(variants))
        | (Complaint.pothole_detection_path.in_(variants))
    ).first()
    if complaint and (user.role == "admin" or complaint.user_id == user.id):
        return True

    evidence = db.query(ComplaintEvidence).filter(ComplaintEvidence.file_path.in_(variants)).first()
    if evidence:
        owner_id = db.query(Complaint.user_id).filter(Complaint.id == evidence.complaint_id).scalar()
        if user.role == "admin" or owner_id == user.id:
            return True

    analysis = db.query(PotholeAnalysis).filter(
        (PotholeAnalysis.original_path.in_(variants)) | (PotholeAnalysis.detection_path.in_(variants))
    ).first()
    if analysis and (user.role == "admin" or analysis.user_id == user.id):
        return True
    return False


@router.get("/file")
def serve_private_media(
    path: str = Query(..., min_length=1, max_length=500),
    download: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Serve a stored file only to its report owner or an administrator."""
    relative, target = _relative_path(path)
    if not _is_authorized(relative, db, current_user):
        # Do not disclose whether a file exists to an unauthorized caller.
        raise HTTPException(status_code=404, detail="Media not found.")
    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    response = FileResponse(
        target,
        media_type=content_type,
        filename=target.name if download else None,
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"},
    )
    return response
