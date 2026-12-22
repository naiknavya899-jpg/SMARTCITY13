import math
from pathlib import Path
import hashlib
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import DEPARTMENTS, ISSUE_CATEGORIES, UPLOAD_DIR
from app.database import get_db
from app.models import Complaint, ComplaintConfirmation, ComplaintEvidence, PotholeAnalysis, StatusHistory, User
from app.schemas import ComplaintResponse
from app.services.ai_classifier import analyze_complaint
from app.services.complaint_media import save_photo, save_video
from app.upload_settings import PHOTO_EXTENSIONS, PHOTO_MAX_BYTES, VIDEO_MAX_BYTES
from app.services.sms import enqueue_notification

router = APIRouter(prefix="/api/complaints", tags=["complaints"])

EARTH_RADIUS_M = 6_371_000
CLOSED_REPORT_STATUSES = {"resolved", "rejected", "not_confirmed", "leakage_not_confirmed"}


@router.get("/civic-stats")
def civic_stats(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    total = db.query(func.count(Complaint.id)).scalar() or 0
    water = db.query(func.count(Complaint.id)).filter(Complaint.category.in_(("water_leakage", "drainage"))).scalar() or 0
    waste = db.query(func.count(Complaint.id)).filter(Complaint.category.in_(("garbage", "illegal_dumping", "waste_dumping"))).scalar() or 0
    pending = db.query(func.count(Complaint.id)).filter(Complaint.status.in_(("pending", "more_evidence_required", "field_inspection_required"))).scalar() or 0
    resolved = db.query(func.count(Complaint.id)).filter(Complaint.status == "resolved").scalar() or 0
    high_priority = db.query(func.count(Complaint.id)).filter(Complaint.priority == "high", Complaint.status.notin_(CLOSED_REPORT_STATUSES)).scalar() or 0
    return {"total": total, "water_leakage": water, "waste_dumping": waste, "pending": pending, "resolved": resolved, "high_priority": high_priority}


@router.get("/nearby")
def nearby_complaints(
    latitude: float = Query(..., ge=-90, le=90), longitude: float = Query(..., ge=-180, le=180),
    radius_km: int = Query(1), category: str | None = Query(None, max_length=50),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    if radius_km not in {1, 3, 5}:
        raise HTTPException(status_code=422, detail="Choose a nearby search radius of 1, 3, or 5 km.")
    radius_m = radius_km * 1000
    lat_delta = radius_m / 111_195
    lon_delta = min(180, radius_m / (111_195 * max(0.01, abs(math.cos(math.radians(latitude))))))
    query = db.query(Complaint).filter(
        Complaint.user_id != current_user.id,
        Complaint.status.notin_(CLOSED_REPORT_STATUSES),
        Complaint.latitude.between(max(-90, latitude - lat_delta), min(90, latitude + lat_delta)),
        Complaint.longitude.between(max(-180, longitude - lon_delta), min(180, longitude + lon_delta)),
    )
    if category in {"garbage", "illegal_dumping", "waste_dumping"}:
        query = query.filter(Complaint.category.in_(("garbage", "illegal_dumping", "waste_dumping")))
    elif category == "water_leakage":
        query = query.filter(Complaint.category.in_(("water_leakage", "drainage")))
    elif category:
        query = query.filter(Complaint.category == category)
    results = []
    for complaint in query.order_by(Complaint.created_at.desc()).limit(1000).all():
        phi1, phi2 = math.radians(latitude), math.radians(float(complaint.latitude))
        dphi, dlambda = phi2 - phi1, math.radians(float(complaint.longitude) - longitude)
        h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
        distance = 2 * EARTH_RADIUS_M * math.asin(min(1, math.sqrt(h)))
        if distance <= radius_m:
            results.append((complaint, distance))
    ids = [complaint.id for complaint, _ in results]
    confirmation_counts = dict(db.query(ComplaintConfirmation.complaint_id, func.count(ComplaintConfirmation.id))
        .filter(ComplaintConfirmation.complaint_id.in_(ids)).group_by(ComplaintConfirmation.complaint_id).all()) if ids else {}
    confirmed_by_me = {row[0] for row in db.query(ComplaintConfirmation.complaint_id)
        .filter(ComplaintConfirmation.user_id == current_user.id, ComplaintConfirmation.complaint_id.in_(ids)).all()} if ids else set()
    return [{
        "id": complaint.id, "title": complaint.title, "category": complaint.category,
        "status": complaint.status, "priority": complaint.priority, "latitude": complaint.latitude,
        "longitude": complaint.longitude, "address": complaint.address,
        "created_at": complaint.created_at, "distance_m": round(distance),
        "confirmation_count": confirmation_counts.get(complaint.id, 0), "confirmed_by_me": complaint.id in confirmed_by_me,
    } for complaint, distance in sorted(results, key=lambda item: item[1])]


@router.post("/{complaint_id}/confirm")
def confirm_existing_complaint(complaint_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.user_id == current_user.id:
        raise HTTPException(status_code=409, detail="You cannot add a community confirmation to your own report.")
    if complaint.status in CLOSED_REPORT_STATUSES:
        raise HTTPException(status_code=409, detail="This report is closed and cannot receive new confirmations.")
    record = db.query(ComplaintConfirmation).filter_by(complaint_id=complaint_id, user_id=current_user.id).first()
    created = record is None
    if created:
        db.add(ComplaintConfirmation(complaint_id=complaint_id, user_id=current_user.id))
        db.add(StatusHistory(complaint_id=complaint_id, status=complaint.status,
            event_type="citizen_confirmed_existing_report", actor_user_id=current_user.id,
            actor_name=current_user.name, note="A citizen confirmed they also observe this issue."))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            created = False
    count = db.query(func.count(ComplaintConfirmation.id)).filter(ComplaintConfirmation.complaint_id == complaint_id).scalar() or 0
    return {"complaint_id": complaint_id, "confirmation_count": count, "confirmed_by_me": True, "created": created}

@router.post("", response_model=ComplaintResponse)
async def create_complaint(
    title: str = Form(..., min_length=3, max_length=200),
    description: str = Form(..., min_length=10),
    latitude: float = Form(..., ge=-90, le=90),
    longitude: float = Form(..., ge=-180, le=180),
    address: str = Form(None),
    category: str = Form(None),
    pothole_analysis_id: int = Form(None),
    image: UploadFile = File(None),
    video: UploadFile = File(None),
    photo_source: str = Form(None),
    device_gps_latitude: float = Form(None, ge=-90, le=90),
    device_gps_longitude: float = Form(None, ge=-180, le=180),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    title = title.strip()
    description = description.strip()
    if len(title) < 3 or len(title) > 200 or len(description) < 10:
        raise HTTPException(status_code=422, detail="Enter a valid title and a description of at least 10 characters")
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        raise HTTPException(status_code=422, detail="Enter valid latitude and longitude coordinates")
    address = address.strip() if isinstance(address, str) else ""
    selected_category = category.strip() if isinstance(category, str) and category.strip() else None
    if not isinstance(pothole_analysis_id, int):
        pothole_analysis_id = None
    if selected_category and selected_category not in ISSUE_CATEGORIES:
        raise HTTPException(status_code=422, detail="Choose a supported issue category.")
    if pothole_analysis_id is not None and selected_category != "pothole":
        raise HTTPException(status_code=422, detail="Pothole analysis can only be attached to a pothole issue.")
    if not address:
        raise HTTPException(status_code=422, detail={
            "code": "address_required",
            "message": "Enter the address or place where the problem occurred.",
        })
    if len(address) > 300:
        raise HTTPException(status_code=422, detail={
            "code": "address_too_long",
            "message": "Keep the address or place under 300 characters.",
        })
    if not image or not image.filename:
        raise HTTPException(status_code=422, detail={
            "code": "photo_required",
            "message": "A photo is required to submit a complaint. Please attach a JPG, PNG, or WebP image.",
        })
    if not video or not video.filename:
        raise HTTPException(status_code=422, detail={
            "code": "video_required",
            "message": "A video is required to submit a complaint. Please attach an MP4 video.",
        })

    if not isinstance(photo_source, str):
        photo_source = None
    if not isinstance(device_gps_latitude, (int, float)):
        device_gps_latitude = None
    if not isinstance(device_gps_longitude, (int, float)):
        device_gps_longitude = None
    image_path = video_path = None
    image_dimensions = video_metadata = {}
    try:
        if image and image.filename:
            image_path, image_dimensions = await save_photo(image)
        if video and video.filename:
            video_path, video_metadata = await save_video(video)
    except Exception:
        if image_path:
            (UPLOAD_DIR / image_path).unlink(missing_ok=True)
        raise

    full_image_path = str(UPLOAD_DIR / image_path) if image_path else None
    photo_exif = image_dimensions.get("exif_metadata") if image_path else None
    photo_gps = (photo_exif or {}).get("gps") or {}
    photo_camera = (photo_exif or {}).get("camera") or {}
    photo_dates = (photo_exif or {}).get("image") or {}
    photo_metadata = {
        "photo_datetime_original": photo_dates.get("datetime_original"),
        "photo_create_date": photo_dates.get("datetime_digitized") or photo_dates.get("datetime"),
        "photo_gps_latitude": photo_gps.get("latitude"),
        "photo_gps_longitude": photo_gps.get("longitude"),
        "photo_make": photo_camera.get("manufacturer"),
        "photo_model": photo_camera.get("model"),
    }
    photo_sha256 = image_dimensions.get("sha256")
    pothole_analysis = None
    pothole_result = None
    pothole_detection_path = None
    if pothole_analysis_id is not None:
        pothole_analysis = db.query(PotholeAnalysis).filter(
            PotholeAnalysis.id == pothole_analysis_id,
            PotholeAnalysis.user_id == current_user.id,
            PotholeAnalysis.complaint_id.is_(None),
        ).first()
        if not pothole_analysis or not image_path or not pothole_analysis.image_sha256:
            if image_path: (UPLOAD_DIR / image_path).unlink(missing_ok=True)
            if video_path: (UPLOAD_DIR / video_path).unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="The pothole analysis is unavailable. Analyze the selected photo again before submitting.")
        with (UPLOAD_DIR / image_path).open("rb") as photo_file:
            uploaded_sha256 = hashlib.file_digest(photo_file, "sha256").hexdigest()
        if uploaded_sha256 != pothole_analysis.image_sha256:
            if image_path: (UPLOAD_DIR / image_path).unlink(missing_ok=True)
            if video_path: (UPLOAD_DIR / video_path).unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="The analyzed photo differs from the issue photo. Reanalyze the current photo before submitting.")
        try:
            pothole_result = json.loads(pothole_analysis.result_json)
        except (TypeError, ValueError):
            pothole_result = None
        if not pothole_result:
            if image_path: (UPLOAD_DIR / image_path).unlink(missing_ok=True)
            if video_path: (UPLOAD_DIR / video_path).unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="Pothole analysis results could not be loaded. Please analyze the photo again.")
        pothole_detection_path = (pothole_analysis.detection_path or "").removeprefix("/uploads/") or None
    try:
        ai_result = analyze_complaint(description, full_image_path)
    except Exception:
        if image_path:
            (UPLOAD_DIR / image_path).unlink(missing_ok=True)
        if video_path:
            (UPLOAD_DIR / video_path).unlink(missing_ok=True)
        raise
    if selected_category:
        ai_result["category"] = selected_category
        ai_result["department"] = DEPARTMENTS[selected_category]
    if selected_category == "pothole" and pothole_result:
        severity_priority = {"low": "low", "medium": "medium", "high": "high"}
        priorities = [severity_priority[item.get("severity", "").lower()] for item in pothole_result.get("detections", []) if item.get("severity", "").lower() in severity_priority]
        if priorities:
            ai_result["priority"] = max(priorities, key={"low": 0, "medium": 1, "high": 2}.get)

    complaint = Complaint(
        user_id=current_user.id,
        title=title,
        description=description,
        category=ai_result["category"],
        priority=ai_result["priority"],
        department=ai_result["department"],
        image_path=image_path,
        pothole_analysis_id=pothole_analysis.id if pothole_analysis else None,
        pothole_detection_path=pothole_detection_path,
        pothole_result=pothole_result,
        image_width=image_dimensions.get("image_width"),
        image_height=image_dimensions.get("image_height"),
        video_path=video_path,
        video_width=video_metadata.get("video_width"),
        video_height=video_metadata.get("video_height"),
        video_duration_seconds=video_metadata.get("video_duration_seconds"),
        latitude=latitude,
        longitude=longitude,
        address=address,
        ai_confidence=ai_result["confidence"],
        photo_source=photo_source if photo_source in {"camera_picker", "gallery"} else None,
        device_gps_latitude=device_gps_latitude,
        device_gps_longitude=device_gps_longitude,
        **photo_metadata,
        photo_sha256=photo_sha256,
        photo_processed_sha256=image_dimensions.get("processed_sha256"),
        photo_file_size_bytes=image_dimensions.get("file_size_bytes"),
        photo_original_filename=Path(image.filename or "photo").name[:255] if image_path else None,
        photo_mime_type=image_dimensions.get("mime_type"),
        photo_metadata=photo_exif,
        photo_metadata_status=image_dimensions.get("metadata_status"),
        photo_metadata_error=image_dimensions.get("metadata_error"),
        photo_metadata_extracted_at=datetime.fromisoformat(image_dimensions["metadata_extracted_at"]) if image_path and image_dimensions.get("metadata_extracted_at") else None,
        photo_uploaded_at=datetime.utcnow() if image_path else None,
    )
    try:
        db.add(complaint)
        db.flush()
        history = StatusHistory(
            complaint_id=complaint.id,
            status=complaint.status,
            event_type="report_submitted",
            actor_user_id=current_user.id,
            actor_name=current_user.name,
            note=(f"Pothole AI analysis: {pothole_result.get('count', 0)} detection(s)" if pothole_result else f"AI classified as {ai_result['category']} ({ai_result['confidence']*100:.0f}% confidence)"),
        )
        db.add(history)
        if pothole_analysis:
            pothole_analysis.complaint_id = complaint.id
        enqueue_notification(db, complaint, "created")
        db.commit()
        db.refresh(complaint)
    except Exception:
        db.rollback()
        if image_path:
            (UPLOAD_DIR / image_path).unlink(missing_ok=True)
        if video_path:
            (UPLOAD_DIR / video_path).unlink(missing_ok=True)
        raise

    return ComplaintResponse.model_validate(complaint)


@router.get("/mine", response_model=list[ComplaintResponse])
def get_my_complaints(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaints = (
        db.query(Complaint)
        .filter(Complaint.user_id == current_user.id)
        .order_by(Complaint.created_at.desc())
        .all()
    )
    return [ComplaintResponse.model_validate(c) for c in complaints]


@router.get("/{complaint_id}", response_model=ComplaintResponse)
def get_complaint(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if complaint.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")
    return ComplaintResponse.model_validate(complaint)


@router.post("/{complaint_id}/evidence", response_model=ComplaintResponse)
async def submit_additional_evidence(
    complaint_id: int,
    file: UploadFile = File(...),
    description: str = Form("", max_length=1000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the report submitter can add evidence.")
    awaiting_review = any(item.reviewed_at is None for item in complaint.evidence_items)
    if complaint.status != "more_evidence_required" and not (complaint.status == "pending" and awaiting_review):
        raise HTTPException(status_code=409, detail="Additional evidence can be submitted when an administrator requests it.")

    extension = Path(file.filename or "").suffix.lower()
    stored_path = None
    media_type = ""
    file_details = {}
    if extension in PHOTO_EXTENSIONS:
        stored_path, file_details = await save_photo(file)
        media_type = "image"
    elif extension == ".mp4":
        stored_path, _ = await save_video(file)
        media_type = "video"
    elif extension == ".pdf":
        data = await file.read(10 * 1024 * 1024 + 1)
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="PDF evidence must be 10 MB or smaller.")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="The selected document is not a valid PDF.")
        stored_path = f"evidence-{uuid.uuid4().hex}.pdf"
        (UPLOAD_DIR / stored_path).write_bytes(data)
        media_type = "document"
    else:
        raise HTTPException(status_code=415, detail="Upload a JPG, PNG, WebP, MP4, or PDF evidence file.")

    try:
        evidence = ComplaintEvidence(
            complaint_id=complaint.id,
            submitter_user_id=current_user.id,
            file_path=stored_path,
            original_filename=Path(file.filename or "evidence").name[:255],
            media_type=media_type,
            description=description.strip() or None,
            file_size_bytes=file_details.get("file_size_bytes"),
            mime_type=file_details.get("mime_type"),
            sha256=file_details.get("sha256"),
            processed_sha256=file_details.get("processed_sha256"),
            metadata_json=file_details.get("exif_metadata"),
            metadata_status=file_details.get("metadata_status"),
            metadata_error=file_details.get("metadata_error"),
            metadata_extracted_at=datetime.fromisoformat(file_details["metadata_extracted_at"]) if file_details.get("metadata_extracted_at") else None,
        )
        db.add(evidence)
        complaint.status = "pending"
        evidence_history = StatusHistory(
            complaint_id=complaint.id,
            status="pending",
            event_type="evidence_resubmitted",
            actor_user_id=current_user.id,
            actor_name=current_user.name,
            note="Additional evidence submitted by report owner.",
            public_message="Additional evidence was submitted and is awaiting review.",
        )
        db.add(evidence_history)
        db.flush()
        enqueue_notification(
            db, complaint, "evidence_uploaded",
            event_key=f"complaint:{complaint.id}:evidence-upload:{evidence_history.id}",
            custom_message="Your additional evidence has been received and is awaiting review",
        )
        db.commit()
        db.refresh(complaint)
    except Exception:
        db.rollback()
        (UPLOAD_DIR / stored_path).unlink(missing_ok=True)
        raise
    return ComplaintResponse.model_validate(complaint)






