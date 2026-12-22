from datetime import date, datetime, timedelta, timezone
import csv
from html import escape
from io import BytesIO, StringIO
import hashlib
import json
from math import asin, cos, isfinite, radians, sin, sqrt
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_admin_user
from app.database import get_db
from app.config import UPLOAD_DIR
from app.config import MSG91_AUTH_KEY, MSG91_TEMPLATE_UPDATE, MSG91_SENDER_ID, MSG91_DLT_TEMPLATE_ID, MSG91_DLT_APPROVED, MSG91_DLT_CONTENT, MSG91_FLOW_CONTENT, OPENAI_API_KEY, OPENAI_MODEL, SMS_MODE
from app.models import Complaint, ComplaintEvidence, NotificationOutbox, StatusHistory, User, WaterLeakVerification, PotholeFieldAssessment, UtilityInfrastructure, WasteSiteBoundary
from app.schemas import AdminComplaintResponse, AnalyticsSummary, ComplaintUpdate, EvidenceReviewUpdate, PhotoEvidenceReview, PhotoManualLocationUpdate, SmsProgressUpdate, WaterLeakVerificationCreate, WasteVerificationUpdate, HotspotPoint, GeospatialComparisonRequest, PotholeFieldAssessmentCreate, UtilityInfrastructureCreate, WasteSiteBoundaryCreate
from app.services.gee_service import compute_hotspots, get_satellite_overlay_bounds, get_satellite_change_comparison, get_sentinel1_radar_layer, is_gee_available
from app.services.water_leak_analysis import analyze_water_leak
from app.services.sms import TEMPLATES, enqueue_notification, mask_phone_number, message_for, preview_message, preview_flow_message
from app.services.sms_setup import validate_template_mapping
from app.services.complaint_media import save_photo, save_video
from app.upload_settings import PHOTO_EXTENSIONS

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/utility-infrastructure")
def list_utility_infrastructure(db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    rows = db.query(UtilityInfrastructure).order_by(UtilityInfrastructure.created_at.desc()).all()
    return [{"id": row.id, "name": row.name, "source": row.source, "geojson": row.geojson, "crs": row.crs, "active": row.active, "feature_count": len(row.geojson.get("features", [])), "created_at": row.created_at} for row in rows]


def _validate_utility_geojson(data: dict, crs_confirmed: bool) -> dict:
    if not crs_confirmed:
        raise HTTPException(422, "Confirm that the dataset coordinates are EPSG:4326 (WGS84) before importing.")
    declared = data.get("crs")
    if declared is not None:
        name = ((declared.get("properties") or {}).get("name") or "") if isinstance(declared, dict) else ""
        normalized = str(name).upper().replace(" ", "")
        if normalized not in {"EPSG:4326", "URN:OGC:DEF:CRS:EPSG::4326", "URN:OGC:DEF:CRS:OGC:1.3:CRS84", "CRS84"}:
            raise HTTPException(422, "The GeoJSON declares an unsupported or unknown CRS. Reproject it to EPSG:4326 (WGS84) and retry.")
    try:
        encoded = json.dumps(data, separators=(",", ":"), allow_nan=False)
        payload_size = len(encoded.encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, "GeoJSON properties and coordinates must contain valid finite JSON values.") from exc
    if payload_size > 5 * 1024 * 1024:
        raise HTTPException(413, "Utility GeoJSON must be smaller than 5 MB.")
    features = data.get("features")
    if data.get("type") != "FeatureCollection" or not isinstance(features, list) or not features or len(features) > 10000:
        raise HTTPException(422, "Upload a non-empty GeoJSON FeatureCollection with no more than 10,000 features.")
    allowed = {"Point", "MultiPoint", "LineString", "MultiLineString"}
    seen = set()
    seen_ids = set()
    for index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise HTTPException(422, f"Feature {index + 1} must be a GeoJSON Feature.")
        properties = feature.get("properties", {})
        if properties is None:
            properties = {}
        if not isinstance(properties, dict) or any(not isinstance(key, str) for key in properties):
            raise HTTPException(422, f"Feature {index + 1} properties must be an object with string keys.")
        identifier = feature.get("id")
        if identifier is not None:
            key = str(identifier)
            if key in seen_ids:
                raise HTTPException(422, f"Duplicate feature identifier: {key}.")
            seen_ids.add(key)
        signature = json.dumps(feature, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if signature in seen:
            raise HTTPException(422, f"Duplicate feature found at feature {index + 1}.")
        seen.add(signature)
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") not in allowed:
            raise HTTPException(422, f"Feature {index + 1} must use Point, MultiPoint, LineString, or MultiLineString geometry.")
        kind, coordinates = geometry.get("type"), geometry.get("coordinates")
        if not isinstance(coordinates, list) or not coordinates:
            raise HTTPException(422, f"Feature {index + 1} has an empty geometry.")
        if kind == "Point":
            positions = [coordinates]
        elif kind == "MultiPoint":
            positions = coordinates
            if not all(isinstance(position, list) for position in positions):
                raise HTTPException(422, f"Feature {index + 1} contains invalid point coordinates.")
        elif kind == "LineString":
            if len(coordinates) < 2 or not all(isinstance(position, list) for position in coordinates):
                raise HTTPException(422, f"Feature {index + 1} contains an empty or underspecified line.")
            positions = coordinates
        else:
            if not all(isinstance(line, list) and len(line) >= 2 and all(isinstance(position, list) for position in line) for line in coordinates):
                raise HTTPException(422, f"Feature {index + 1} contains an empty or underspecified line.")
            positions = [position for line in coordinates for position in line]
        if kind == "MultiLineString" and not coordinates:
            raise HTTPException(422, f"Feature {index + 1} contains an empty or underspecified line.")
        if not positions:
            raise HTTPException(422, f"Feature {index + 1} has an empty geometry.")
        for position in positions:
            if not isinstance(position, list) or len(position) < 2 or any(not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) for value in position):
                raise HTTPException(422, f"Feature {index + 1} contains an invalid coordinate position.")
            lon, lat = position[:2]
            if not -180 <= lon <= 180 or not -90 <= lat <= 90:
                raise HTTPException(422, f"Feature {index + 1} coordinates must use longitude, latitude order in EPSG:4326 ranges.")
    return {"feature_count": len(features), "crs": "EPSG:4326"}


@router.post("/utility-infrastructure/validate")
def validate_utility_infrastructure(payload: UtilityInfrastructureCreate, _: User = Depends(get_admin_user)):
    return _validate_utility_geojson(payload.geojson, payload.crs_confirmed)

@router.post("/utility-infrastructure")
def import_utility_infrastructure(payload: UtilityInfrastructureCreate, db: Session = Depends(get_db), admin_user: User = Depends(get_admin_user)):
    data = payload.geojson
    _validate_utility_geojson(data, payload.crs_confirmed)
    row = UtilityInfrastructure(name=payload.name, source=payload.source, geojson=data, crs="EPSG:4326", active=True, actor_user_id=admin_user.id)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "name": row.name, "source": row.source, "geojson": row.geojson, "crs": row.crs, "active": row.active, "feature_count": len(row.geojson["features"]), "created_at": row.created_at}


@router.patch("/utility-infrastructure/{dataset_id}")
def set_utility_infrastructure_active(dataset_id: int, payload: dict = Body(...), db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    if not isinstance(payload.get("active"), bool):
        raise HTTPException(422, "The active field must be true or false.")
    dataset = db.query(UtilityInfrastructure).filter(UtilityInfrastructure.id == dataset_id).first()
    if not dataset:
        raise HTTPException(404, "Utility dataset not found.")
    if payload["active"] and dataset.crs != "EPSG:4326":
        raise HTTPException(409, "This legacy dataset has no confirmed CRS. Re-import it after confirming EPSG:4326 before enabling it.")
    dataset.active = payload["active"]
    db.commit()
    return {"id": dataset.id, "name": dataset.name, "active": dataset.active, "crs": dataset.crs}


@router.delete("/utility-infrastructure/{dataset_id}")
def deactivate_utility_infrastructure(dataset_id: int, db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    dataset = db.query(UtilityInfrastructure).filter(UtilityInfrastructure.id == dataset_id).first()
    if not dataset:
        raise HTTPException(404, "Utility dataset not found.")
    dataset.active = False
    db.commit()
    return {"id": dataset.id, "active": False, "message": "Dataset deactivated; its source records are retained."}


def _utility_feature_category(properties: dict, geometry_type: str | None) -> str:
    text_value = " ".join(str(properties.get(key, "")) for key in ("asset_type", "feature_type", "utility_type", "type", "category", "asset", "name")).lower().replace("_", " ")
    if any(term in text_value for term in ("valve", "hydrant")):
        return "valve"
    if any(term in text_value for term in ("junction", "joint", "node", "tee")):
        return "junction"
    if any(term in text_value for term in ("connection", "service", "distribution point", "water point")):
        return "water_connection"
    if any(term in text_value for term in ("pump", "station")):
        return "pumping_station"
    if geometry_type in {"LineString", "MultiLineString"} or any(term in text_value for term in ("pipe", "main", "pipeline", "route")):
        return "pipeline"
    return "utility_asset"


@router.get("/complaints/{complaint_id}/nearby-utility-infrastructure")
def nearby_utility_infrastructure(complaint_id: int, radius_m: float = Query(1000, ge=1, le=10000), db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    """Return proximity context from imported utility records; never treats it as leak proof."""
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(404, "Report not found.")
    if complaint.latitude is None or complaint.longitude is None:
        return {"available": False, "message": "Report coordinates are unavailable; infrastructure distance cannot be calculated.", "datasets": [], "features": []}

    lat0, lon0 = radians(complaint.latitude), radians(complaint.longitude)
    earth_radius = 6371008.8
    def xy(point):
        return ((radians(point[0]) - lon0) * cos(lat0) * earth_radius,
                (radians(point[1]) - lat0) * earth_radius)
    def point_distance(point):
        x, y = xy(point)
        return sqrt(x * x + y * y)
    def segment_distance(point, start, end):
        px, py = xy(point); ax, ay = xy(start); bx, by = xy(end)
        dx, dy = bx - ax, by - ay
        if dx == 0 and dy == 0:
            return sqrt((px - ax) ** 2 + (py - ay) ** 2)
        fraction = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        return sqrt((px - (ax + fraction * dx)) ** 2 + (py - (ay + fraction * dy)) ** 2)
    def geometry_distance(geometry):
        kind, coordinates = geometry.get("type"), geometry.get("coordinates", [])
        if kind == "Point":
            return point_distance(coordinates)
        if kind == "MultiPoint":
            return min(point_distance(p) for p in coordinates)
        lines = [coordinates] if kind == "LineString" else coordinates if kind == "MultiLineString" else []
        distances = [segment_distance([complaint.longitude, complaint.latitude], a, b)
                     for line in lines for a, b in zip(line, line[1:])]
        return min(distances) if distances else None

    datasets = db.query(UtilityInfrastructure).filter(UtilityInfrastructure.active.is_(True), UtilityInfrastructure.crs == "EPSG:4326").order_by(UtilityInfrastructure.created_at.desc()).all()
    found = []
    for dataset in datasets:
        for index, feature in enumerate(dataset.geojson.get("features", [])):
            geometry = feature.get("geometry") or {}
            distance = geometry_distance(geometry)
            if distance is not None and distance <= radius_m:
                found.append({"dataset_id": dataset.id, "dataset_name": dataset.name,
                              "source": dataset.source, "feature_index": index,
                              "geometry_type": geometry.get("type"),
                              "geometry": geometry,
                              "asset_category": _utility_feature_category(feature.get("properties") or {}, geometry.get("type")),
                              "properties": feature.get("properties") or {},
                              "distance_meters": round(distance, 1)})
    found.sort(key=lambda item: item["distance_meters"])
    return {"available": bool(datasets), "message": ("No nearby utility infrastructure found." if datasets else "No utility network is loaded. Import utility GeoJSON (WGS84)."),
            "datasets": [{"id": item.id, "name": item.name, "source": item.source, "crs": item.crs, "feature_count": len(item.geojson.get("features", []))} for item in datasets],
            "radius_meters": radius_m, "features": found[:100],
            "interpretation": "Infrastructure proximity provides location context only; it does not verify a leak."}


@router.get("/complaints/{complaint_id}/pothole-assessments")
def get_pothole_assessments(complaint_id: int, db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(404, "Report not found.")
    if complaint.category != "pothole":
        raise HTTPException(409, "Field assessments are only available for pothole reports.")
    rows = db.query(PotholeFieldAssessment).filter(PotholeFieldAssessment.complaint_id == complaint_id).order_by(PotholeFieldAssessment.created_at.asc()).all()
    return [{"id": row.id, "length_cm": row.length_cm, "width_cm": row.width_cm, "depth_cm": row.depth_cm, "measurement_method": row.measurement_method, "severity": row.severity, "repair_status": row.repair_status, "inspector_name": row.inspector_name, "findings": row.findings, "actor_user_id": row.actor_user_id, "created_at": row.created_at} for row in rows]


@router.post("/complaints/{complaint_id}/pothole-assessments")
def add_pothole_assessment(complaint_id: int, payload: PotholeFieldAssessmentCreate, db: Session = Depends(get_db), admin_user: User = Depends(get_admin_user)):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(404, "Report not found.")
    if complaint.category != "pothole":
        raise HTTPException(409, "Field assessments are only available for pothole reports.")
    row = PotholeFieldAssessment(complaint_id=complaint_id, actor_user_id=admin_user.id, **payload.model_dump())
    db.add(row)
    db.add(StatusHistory(complaint_id=complaint_id, status=complaint.status, event_type="pothole_field_assessment", actor_user_id=admin_user.id, actor_name=admin_user.name, note=f"Field assessment: {payload.repair_status}; method: {payload.measurement_method}. {payload.findings}"))
    db.commit(); db.refresh(row)
    return {"id": row.id, "length_cm": row.length_cm, "width_cm": row.width_cm, "depth_cm": row.depth_cm, "measurement_method": row.measurement_method, "severity": row.severity, "repair_status": row.repair_status, "inspector_name": row.inspector_name, "findings": row.findings, "actor_user_id": row.actor_user_id, "created_at": row.created_at}


@router.get("/complaints/{complaint_id}/report.pdf")
def download_admin_report_pdf(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    """Render an audit-friendly PDF from the persisted report and evidence history."""
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="PDF dependencies are missing. Install backend/requirements.txt and restart the API.") from exc

    def text(value):
        return escape(str(value)) if value not in (None, "") else "Unavailable"

    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=letter, title=f"Report {complaint.id} review record", leftMargin=42, rightMargin=42)
    styles = getSampleStyleSheet()
    story = [Paragraph("Geospatial Report Review Record", styles["Title"]),
             Paragraph(f"Report #{complaint.id} · generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", styles["Normal"]),
             Spacer(1, 14)]
    rows = [
        ["Field", "Persisted report data"],
        ["Title", text(complaint.title)], ["Category / priority", f"{text(complaint.category)} / {text(complaint.priority)}"],
        ["Status", text(complaint.status)], ["Submitter", text(complaint.user.name if complaint.user else None)],
        ["Submitter email", text(complaint.user.email if complaint.user else None)],
        ["Submitted", text(complaint.created_at)], ["Location", text(complaint.address)],
        ["Coordinates", f"{text(complaint.latitude)}, {text(complaint.longitude)}"],
        ["Description", text(complaint.description)], ["Admin comments", text(complaint.admin_notes)],
        ["Assigned team", text(complaint.assigned_team)],
    ]
    table = Table([[Paragraph(f"<font color=\"white\">{escape(str(cell))}</font>", styles["BodyText"]) if row_index == 0 else Paragraph(text(cell), styles["BodyText"]) for cell in row] for row_index, row in enumerate(rows)], colWidths=[125, 398], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#172554")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#E2E8F0")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([table, Spacer(1, 14), Paragraph("Evidence references", styles["Heading2"])])
    evidence_rows = [["File", "Type", "Submitted", "Admin review"]]
    if complaint.image_path:
        evidence_rows.append([text(Path(complaint.image_path).name), "Original photo", text(complaint.created_at), "Uploaded with report"])
    if complaint.video_path:
        evidence_rows.append([text(complaint.video_path), "Original video", text(complaint.created_at), "Uploaded with report"])
    for item in complaint.evidence_items:
        evidence_rows.append([text(item.original_filename), text(item.media_type), text(item.submitted_at), text(item.review_note)])
    evidence_table = Table([[Paragraph(f"<font color=\"white\">{escape(str(cell))}</font>", styles["BodyText"]) if row_index == 0 else Paragraph(text(cell), styles["BodyText"]) for cell in row] for row_index, row in enumerate(evidence_rows)], colWidths=[160, 90, 120, 153], repeatRows=1)
    evidence_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563EB")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTSIZE", (0, 0), (-1, -1), 7),
    ]))
    story.append(evidence_table)
    verification = _photo_verification(complaint)
    story.extend([Spacer(1, 14), Paragraph("Evidence verification context", styles["Heading2"]),
                  Paragraph(f"EXIF capture time: {text(verification['metadata'].get('photo_datetime_original') or verification['metadata'].get('photo_create_date'))}", styles["BodyText"]),
                  Paragraph(f"EXIF GPS: {text(verification['metadata'].get('photo_gps_latitude'))}, {text(verification['metadata'].get('photo_gps_longitude'))}", styles["BodyText"]),
                  Paragraph(f"File integrity: {text(verification['integrity']['status'])}. A matching SHA-256 indicates file identity since upload; it does not establish whether the image was authentic before upload.", styles["BodyText"]),
                  Paragraph(text(verification["limitation"]), styles["BodyText"]),
                  Paragraph("Satellite comparison results are not attached to this record. Any Earth Engine observation must be reviewed separately and is contextual imagery, not proof of an incident.", styles["BodyText"])])
    if complaint.category == "water_leakage":
        leak_entries = db.query(WaterLeakVerification).filter(
            WaterLeakVerification.complaint_id == complaint.id
        ).order_by(WaterLeakVerification.created_at.asc(), WaterLeakVerification.id.asc()).all()
        story.extend([Spacer(1, 8), Paragraph("Underground water leakage verification records", styles["Heading2"])])
        if not leak_entries:
            story.append(Paragraph("No field or technical verification records have been entered.", styles["BodyText"]))
        for entry in leak_entries:
            story.append(Paragraph(f"{text(entry.created_at)} · {text(entry.status.replace('_', ' '))} · {text(entry.method)} · recorded by {text(entry.actor_name)}", styles["Heading3"]))
            for caption, value in [
                ("Findings", entry.findings), ("Inspector", entry.inspector_name),
                ("Inspection GPS", f"{entry.inspection_gps_latitude}, {entry.inspection_gps_longitude}" if entry.inspection_gps_latitude is not None else None),
                ("Visible water", "Observed" if entry.visible_water_accumulation is True else "Not observed" if entry.visible_water_accumulation is False else None),
                ("Nearby infrastructure observations", entry.nearby_pipe_observations),
                ("Inspection notes", entry.inspection_notes), ("Inspector remarks", entry.inspector_remarks),
                ("Infrastructure source (location context only)", entry.infrastructure_source),
                ("Acoustic test", f"{entry.acoustic_test_result}; technician {entry.acoustic_technician_name}; equipment {entry.acoustic_equipment_used}; readings {entry.acoustic_measured_readings} {entry.acoustic_units}; location {entry.acoustic_test_location}" if entry.acoustic_test_result else None),
                ("Pressure test", f"{entry.pressure_test_result}; technician {entry.pressure_technician_name}; duration {entry.pressure_test_duration}; initial {entry.initial_pressure} {entry.initial_pressure_unit}; final {entry.final_pressure} {entry.final_pressure_unit}; drop {entry.pressure_drop}" if entry.pressure_test_result else None),
                ("Administrator decision explanation", entry.final_decision_explanation),
            ]:
                if value:
                    story.append(Paragraph(f"<b>{escape(caption)}:</b> {text(value)}", styles["BodyText"]))
            for evidence_id in entry.evidence_ids or []:
                evidence_item = next((item for item in complaint.evidence_items if item.id == evidence_id), None)
                if evidence_item:
                    story.append(Paragraph(f"Verification evidence: {text(evidence_item.original_filename)} ({text(evidence_item.media_type)})", styles["BodyText"]))
            story.append(Spacer(1, 5))
    story.extend([Spacer(1, 14), Paragraph("Report timeline", styles["Heading2"])])
    history = sorted(complaint.status_history, key=lambda item: item.changed_at or datetime.min, reverse=True)
    if history:
        for event in history:
            label = event.event_type or event.status
            story.append(Paragraph(f"{text(event.changed_at)} · {text(label)} · {text(event.actor_name or 'System')}", styles["BodyText"]))
            if event.note:
                story.append(Paragraph(text(event.note), styles["Normal"]))
            story.append(Spacer(1, 4))
    else:
        story.append(Paragraph("No history events are recorded for this report.", styles["BodyText"]))
    doc.build(story)
    output.seek(0)
    return StreamingResponse(output, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=report-{complaint.id}-review.pdf"})


def _admin_response(complaint: Complaint) -> AdminComplaintResponse:
    result = AdminComplaintResponse.model_validate(complaint)
    result.submitter_name = complaint.user.name if complaint.user else None
    result.submitter_email = complaint.user.email if complaint.user else None
    result.submitter_phone_masked = mask_phone_number(complaint.user.phone_number if complaint.user else None)
    evidence_by_id = {item.id: item for item in complaint.evidence_items}
    for evidence in result.evidence_items:
        source = evidence_by_id.get(evidence.id)
        evidence.submitter_user_id = source.submitter_user_id if source else None
        evidence.uploader_name = source.submitter.name if source and source.submitter else None
        evidence.uploader_role = source.submitter.role if source and source.submitter else None
    return result


def _distance_meters(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    from math import atan2, cos, radians, sin, sqrt
    d_lat, d_lon = radians(lat_b - lat_a), radians(lon_b - lon_a)
    value = sin(d_lat / 2) ** 2 + cos(radians(lat_a)) * cos(radians(lat_b)) * sin(d_lon / 2) ** 2
    return 6_371_000 * 2 * atan2(sqrt(value), sqrt(1 - value))


def _parse_photo_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y:%m:%d %H:%M:%S")
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(value.strip())
            return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
        except (TypeError, ValueError):
            return None


def _photo_verification(complaint: Complaint) -> dict:
    metadata = {
        "gps": {"latitude": complaint.photo_gps_latitude, "longitude": complaint.photo_gps_longitude},
        "datetime_original": complaint.photo_datetime_original,
        "create_date": complaint.photo_create_date,
        "camera_make": complaint.photo_make,
        "camera_model": complaint.photo_model,
    }
    missing = [name for name, value in metadata.items() if value is None or value == "" or (name == "gps" and any(part is None for part in value.values()))]
    available_count = len(metadata) - len(missing)
    metadata_availability = "unavailable" if available_count == 0 else "incomplete" if missing else "available"
    location = {"status": "cannot_verify", "distance_meters": None, "comparison": "No complete EXIF GPS and report coordinates are both available."}
    if (complaint.photo_gps_latitude is not None and complaint.photo_gps_longitude is not None
            and complaint.latitude is not None and complaint.longitude is not None):
        distance = _distance_meters(complaint.latitude, complaint.longitude, complaint.photo_gps_latitude, complaint.photo_gps_longitude)
        location = {
            "status": "close" if distance <= 100 else "differ",
            "distance_meters": round(distance, 1),
            "comparison": "EXIF coordinates are within 100 m of the user-selected report pin." if distance <= 100 else "EXIF coordinates are more than 100 m from the user-selected report pin.",
        }
    original_capture = _parse_photo_datetime(complaint.photo_datetime_original)
    create_capture = _parse_photo_datetime(complaint.photo_create_date)
    captured = original_capture or create_capture
    exif_dates_delta_hours = abs((original_capture - create_capture).total_seconds()) / 3600 if original_capture and create_capture else None
    submitted = complaint.created_at
    timestamp = {"status": "cannot_verify", "difference_hours": None, "capture_time": None,
                 "limitations": "EXIF time may be edited and usually has no timezone; comparison is approximate."}
    if captured:
        if captured > datetime.utcnow() + timedelta(hours=14):
            timestamp_status = "future"
        elif (exif_dates_delta_hours is not None and exif_dates_delta_hours > 24) or (submitted and abs((captured - submitted).total_seconds()) > 24 * 60 * 60):
            timestamp_status = "inconsistent"
        else:
            timestamp_status = "within_range"
        timestamp = {
            "status": timestamp_status,
            "difference_hours": round((captured - submitted).total_seconds() / 3600, 1) if submitted else None,
            "exif_fields_difference_hours": round(exif_dates_delta_hours, 1) if exif_dates_delta_hours is not None else None,
            "capture_time": captured.isoformat(sep=" "),
            "limitations": "EXIF time can be modified. Timezone is normally absent; a future flag uses a conservative 14-hour UTC allowance.",
        }
    path = (UPLOAD_DIR / complaint.image_path).resolve() if complaint.image_path else None
    stored_hash = complaint.photo_sha256
    current_hash = None
    if path and path.parent == UPLOAD_DIR.resolve() and path.is_file():
        try:
            current_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            current_hash = None
    integrity = "unavailable" if not stored_hash or not current_hash else "matches" if stored_hash == current_hash else "changed_since_upload"
    if integrity == "changed_since_upload":
        reliability = "Inconsistent metadata"
    elif complaint.photo_evidence_status == "verified_independent":
        reliability = "Verified by independent source"
    elif complaint.photo_evidence_status == "additional_required":
        reliability = "Additional evidence required"
    elif complaint.photo_evidence_status == "rejected":
        reliability = "Evidence rejected by administrator"
    elif complaint.photo_evidence_status == "inconclusive":
        reliability = "Inconclusive"
    elif location["status"] == "differ" or timestamp["status"] in {"future", "inconsistent"}:
        reliability = "Inconsistent metadata"
    elif metadata_availability == "unavailable":
        reliability = "Metadata unavailable"
    else:
        reliability = "Metadata available – unverified"
    return {
        "metadata": metadata, "metadata_availability": metadata_availability, "missing_metadata": missing,
        "location_comparison": location, "timestamp_comparison": timestamp,
        "integrity": {"status": integrity, "stored_sha256": stored_hash, "current_sha256": current_hash,
                      "explanation": "A matching SHA-256 means the stored file matches the file hashed at upload. It cannot show whether the photo was edited before upload."},
        "reliability_label": reliability, "admin_status": complaint.photo_evidence_status,
        "admin_note": complaint.photo_evidence_note, "independent_source": complaint.photo_verified_source,
        "limitation": "EXIF and a matching hash are supporting evidence only. EXIF can be altered, GPS presence does not authenticate location, and missing metadata is not evidence of fraud. An administrator must assess the full report and supporting sources.",
    }


@router.get("/complaints", response_model=list[AdminComplaintResponse])
def list_all_complaints(
    status: str | None = None,
    category: str | None = None,
    department: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    query = db.query(Complaint)
    if status:
        query = query.filter(Complaint.status == status)
    if category:
        query = query.filter(Complaint.category == category)
    if department:
        query = query.filter(Complaint.department == department)
    complaints = query.order_by(Complaint.created_at.desc()).all()
    return [_admin_response(c) for c in complaints]


@router.get("/complaints/{complaint_id}", response_model=AdminComplaintResponse)
def get_admin_complaint(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    result = _admin_response(complaint)
    upload_root = UPLOAD_DIR.resolve()
    if complaint.image_path:
        original_path = (UPLOAD_DIR / complaint.image_path).resolve()
        if upload_root in original_path.parents and original_path.is_file():
            try:
                result.original_file_sha256_current = hashlib.sha256(original_path.read_bytes()).hexdigest()
            except OSError:
                result.original_file_sha256_current = None
    seen_hashes = {result.original_file_sha256_current: "original photo"} if result.original_file_sha256_current else {}
    for evidence in result.evidence_items:
        source = next((item for item in complaint.evidence_items if item.id == evidence.id), None)
        evidence.submitter_user_id = source.submitter_user_id if source else None
        evidence.uploader_name = source.submitter.name if source and source.submitter else None
        evidence.uploader_role = source.submitter.role if source and source.submitter else None
        path = (UPLOAD_DIR / evidence.file_path).resolve()
        if upload_root in path.parents and path.is_file():
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                digest = None
            evidence.sha256_current = digest
            if digest:
                evidence.duplicate_of = seen_hashes.get(digest)
                seen_hashes.setdefault(digest, f"evidence #{evidence.id}")
    return result


@router.post("/complaints/{complaint_id}/evidence", response_model=AdminComplaintResponse)
async def upload_admin_investigation_evidence(
    complaint_id: int,
    file: UploadFile = File(...),
    description: str = Form("Administrator investigation evidence", max_length=1000),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    extension = Path(file.filename or "").suffix.lower()
    stored_path = None
    media_type = ""
    image_details = {}
    if extension in PHOTO_EXTENSIONS:
        stored_path, image_details = await save_photo(file)
        media_type = "image"
    elif extension == ".mp4":
        stored_path, _ = await save_video(file)
        media_type = "video"
    elif extension == ".pdf":
        data = await file.read(10 * 1024 * 1024 + 1)
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Investigation documents must be 10 MB or smaller.")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="The selected document is not a valid PDF.")
        stored_path = f"admin-evidence-{uuid4().hex}.pdf"
        (UPLOAD_DIR / stored_path).write_bytes(data)
        media_type = "document"
    else:
        raise HTTPException(status_code=415, detail="Upload a JPEG, PNG, WebP, TIFF, HEIC/HEIF, MP4, or PDF evidence file.")

    try:
        db.add(ComplaintEvidence(
            complaint_id=complaint.id,
            submitter_user_id=admin_user.id,
            file_path=stored_path,
            original_filename=Path(file.filename or "investigation-evidence").name[:255],
            media_type=media_type,
            description=description.strip() or "Administrator investigation evidence",
            file_size_bytes=image_details.get("file_size_bytes"),
            mime_type=image_details.get("mime_type"),
            sha256=image_details.get("sha256"),
            processed_sha256=image_details.get("processed_sha256"),
            metadata_json=image_details.get("exif_metadata"),
            metadata_status=image_details.get("metadata_status"),
            metadata_error=image_details.get("metadata_error"),
            metadata_extracted_at=datetime.fromisoformat(image_details["metadata_extracted_at"]) if image_details.get("metadata_extracted_at") else None,
        ))
        evidence_history = StatusHistory(
            complaint_id=complaint.id,
            status=complaint.status,
            event_type="admin_evidence_uploaded",
            actor_user_id=admin_user.id,
            actor_name=admin_user.name,
            note=f"Administrator evidence uploaded: {Path(file.filename or 'evidence').name[:255]}.",
        )
        db.add(evidence_history)
        db.flush()
        enqueue_notification(
            db, complaint, "investigation_evidence_added",
            event_key=f"complaint:{complaint.id}:admin-evidence:{evidence_history.id}",
        )
        db.commit()
        db.expire(complaint, ["evidence_items", "status_history"])
    except Exception:
        db.rollback()
        (UPLOAD_DIR / stored_path).unlink(missing_ok=True)
        raise
    return _admin_response(complaint)


@router.get("/users")
def list_admin_users(
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    users = db.query(User).order_by(User.created_at.desc()).all()
    return [{"id": u.id, "name": u.name, "email": u.email, "role": u.role, "created_at": u.created_at} for u in users]


@router.get("/ai-classification/status")
def ai_classification_status(_: User = Depends(get_admin_user)):
    """Expose truthful classifier readiness without returning credentials."""
    return {
        "classification_active": False,
        "integration_status": "not_implemented",
        "current_suggestion_method": "rule_based_text_and_image_heuristics",
        "openai_key_configured": bool(OPENAI_API_KEY),
        "configured_model": OPENAI_MODEL,
        "message": "Report classification currently uses transparent heuristics. No AI classification provider is connected.",
    }


@router.post("/complaints/{complaint_id}/view")
def record_report_view(
    complaint_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    db.add(StatusHistory(
        complaint_id=complaint.id,
        status=complaint.status,
        event_type="admin_opened_report",
        actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=f"Report opened by {admin_user.name}.",
    ))
    db.commit()
    return {"recorded": True}


def _sms_history_row(notification: NotificationOutbox, include_admin_fields: bool = False) -> dict:
    result = {
        "id": notification.id,
        "complaint_id": notification.complaint_id,
        "event_type": notification.event_type,
        "message": message_for(notification),
        "status": notification.status,
        "created_at": notification.created_at,
        "processed_at": notification.processed_at,
        "sent_at": notification.sent_at,
        "provider_response": notification.provider_response,
    }
    if include_admin_fields:
        result.update({
            "recipient": notification.recipient_phone_masked,
            "provider_message_id": notification.provider_message_id,
            "attempts": notification.attempts,
            "error": notification.last_error,
        })
    return result


@router.get("/complaints/{complaint_id}/sms-notifications")
def get_complaint_sms_notifications(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    if not db.query(Complaint.id).filter(Complaint.id == complaint_id).first():
        raise HTTPException(status_code=404, detail="Report not found.")
    entries = db.query(NotificationOutbox).filter(
        NotificationOutbox.complaint_id == complaint_id
    ).order_by(NotificationOutbox.created_at.desc(), NotificationOutbox.id.desc()).limit(100).all()
    return [_sms_history_row(entry, include_admin_fields=True) for entry in entries]


@router.post("/complaints/{complaint_id}/sms-preview")
def preview_complaint_sms(
    complaint_id: int,
    payload: SmsProgressUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    recipient = db.get(User, complaint.user_id)
    mapping = validate_template_mapping(MSG91_DLT_CONTENT, MSG91_FLOW_CONTENT)
    configured = SMS_MODE == "simulation" or (SMS_MODE == "msg91" and bool(MSG91_AUTH_KEY and MSG91_TEMPLATE_UPDATE and MSG91_SENDER_ID and MSG91_DLT_TEMPLATE_ID and MSG91_DLT_APPROVED and mapping["valid"]))
    consent = bool(recipient and recipient.phone_number and recipient.sms_notifications_enabled)
    return {
        "message": preview_flow_message(complaint, "progress_update", payload.message),
        "recipient": mask_phone_number(recipient.phone_number if recipient else None),
        "consent_enabled": consent,
        "provider_mode": SMS_MODE,
        "provider_configured": configured,
        "will_send": bool(consent and configured),
        "notice": "Simulation only; no SMS will be sent." if SMS_MODE == "simulation" else ("MSG91 acceptance is not a delivery receipt." if SMS_MODE == "msg91" else "SMS provider mode is not supported."),
    }


@router.post("/complaints/{complaint_id}/sms-notifications")
def send_complaint_progress_sms(
    complaint_id: int,
    payload: SmsProgressUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    recipient = db.get(User, complaint.user_id)
    if not recipient or not recipient.phone_number or not recipient.sms_notifications_enabled:
        raise HTTPException(status_code=409, detail="The report owner has not enabled SMS notifications with a valid mobile number.")
    if SMS_MODE not in {"simulation", "msg91"}:
        raise HTTPException(status_code=503, detail="SMS provider mode is not configured.")
    if SMS_MODE == "msg91" and not (MSG91_AUTH_KEY and MSG91_TEMPLATE_UPDATE):
        raise HTTPException(status_code=503, detail="MSG91 credentials and the approved update template must be configured before sending progress updates.")

    history = StatusHistory(
        complaint_id=complaint.id,
        status=complaint.status,
        event_type="admin_progress_update",
        actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=f"Progress update sent by {admin_user.name}: {payload.message}",
        public_message=payload.message,
    )
    db.add(history)
    db.flush()
    notification = enqueue_notification(
        db, complaint, "progress_update",
        event_key=f"complaint:{complaint.id}:progress:{history.id}",
        custom_message=payload.message,
    )
    db.commit()
    db.refresh(notification)
    return _sms_history_row(notification, include_admin_fields=True)


@router.post("/sms-notifications/{notification_id}/retry")
def retry_failed_sms_notification(
    notification_id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    notification = db.get(NotificationOutbox, notification_id)
    if not notification:
        raise HTTPException(status_code=404, detail="SMS notification not found.")
    recipient = db.get(User, notification.user_id)
    if not recipient or not recipient.phone_number or not recipient.sms_notifications_enabled:
        raise HTTPException(status_code=409, detail="The recipient has opted out or no longer has a valid mobile number.")
    if notification.status != "failed":
        raise HTTPException(status_code=409, detail="Only failed SMS notifications can be retried.")
    if SMS_MODE == "msg91" and not (MSG91_AUTH_KEY and (MSG91_TEMPLATE_UPDATE or TEMPLATES.get(notification.event_type))):
        raise HTTPException(status_code=503, detail="Configure MSG91 credentials and an approved template for this event before retrying.")
    if SMS_MODE not in {"msg91", "simulation"}:
        raise HTTPException(status_code=503, detail="SMS provider mode is not configured.")

    claimed = db.query(NotificationOutbox).filter(
        NotificationOutbox.id == notification_id,
        NotificationOutbox.status == "failed",
    ).update({
        NotificationOutbox.status: "queued",
        NotificationOutbox.attempts: 0,
        NotificationOutbox.next_attempt_at: None,
        NotificationOutbox.last_error: None,
        NotificationOutbox.provider_response: f"Manual retry queued by {admin_user.name}",
        NotificationOutbox.processed_at: None,
        NotificationOutbox.updated_at: datetime.utcnow(),
    }, synchronize_session=False)
    if claimed != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="This notification is no longer eligible for retry.")
    db.add(StatusHistory(
        complaint_id=notification.complaint_id,
        status=db.query(Complaint.status).filter(Complaint.id == notification.complaint_id).scalar(),
        event_type="sms_retry_queued",
        actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=f"SMS retry queued by {admin_user.name} for notification #{notification_id}.",
    ))
    db.commit()
    db.refresh(notification)
    return _sms_history_row(notification, include_admin_fields=True)


@router.patch("/complaints/{complaint_id}", response_model=AdminComplaintResponse)
def update_complaint(
    complaint_id: int,
    payload: ComplaintUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")

    if complaint.category == "water_leakage" and (
        payload.verification_action == "confirm_fault" or payload.status == "confirmed_fault"
    ):
        raise HTTPException(status_code=409, detail="Water leakage must be confirmed through the staged verification workflow after field inspection and a positive acoustic/pressure test.")
    if complaint.category == "water_leakage" and (
        payload.verification_action == "reject" or payload.status == "rejected"
    ):
        raise HTTPException(status_code=409, detail="Record Leakage Not Confirmed and close the staged verification workflow instead of rejecting the report outside its audit trail.")

    original_status = complaint.status
    # admin_notes are private staff notes; only event_note is eligible for the
    # public report timeline or an SMS to the report owner.
    public_note = (payload.event_note or "").strip() or None
    note = public_note or (payload.admin_notes or "").strip() or None
    if payload.admin_notes is not None:
        complaint.admin_notes = payload.admin_notes.strip() or None
    action_status = {
        "confirm_fault": "confirmed_fault",
        "request_inspection": "field_inspection_required",
        "request_evidence": "more_evidence_required",
        "reject": "rejected",
        "mark_resolved": "resolved",
    }
    next_status = action_status.get(payload.verification_action, payload.status)
    if next_status:
        complaint.status = next_status
    assignment_changed = False
    if payload.assigned_team is not None:
        next_team = payload.assigned_team.strip() or None
        assignment_changed = next_team != complaint.assigned_team
        complaint.assigned_team = next_team
    priority_changed = False
    if payload.priority:
        priority_changed = payload.priority != complaint.priority
        complaint.priority = payload.priority

    action_event = {
        "confirm_fault": "fault_confirmed",
        "request_inspection": "inspection_requested",
        "request_evidence": "more_evidence_requested",
        "reject": "report_rejected",
        "metadata_checked": "metadata_checked",
        "visual_assessment": "visual_assessment",
        "mark_resolved": "issue_resolved",
    }.get(payload.verification_action)
    status_changed = next_status is not None and next_status != original_status
    history_event = None
    if status_changed or action_event or note or assignment_changed or priority_changed:
        event_type = action_event or ("status_changed" if status_changed else "team_assigned" if assignment_changed else "priority_changed" if priority_changed else "admin_note")
        if note:
            event_note = f"{admin_user.name}: {note}"
        elif status_changed:
            event_note = f"{admin_user.name} changed status to {complaint.status.replace('_', ' ')}."
        elif assignment_changed:
            event_note = f"Team assigned by {admin_user.name}: {complaint.assigned_team or 'Unassigned'}"
        elif priority_changed:
            event_note = f"{admin_user.name} changed priority to {complaint.priority}."
        else:
            event_note = f"{admin_user.name} updated the report."
        if assignment_changed and payload.verification_action is None:
            assignment_note = f"Team assigned by {admin_user.name}: {complaint.assigned_team}"
            event_note = assignment_note + (f". {event_note}" if note else "")
        if payload.verification_action == "request_inspection" and complaint.assigned_team:
            event_note += f" Assigned to: {complaint.assigned_team}."
        if priority_changed:
            event_note += f" Priority set to {complaint.priority}."
        history_event = StatusHistory(
            complaint_id=complaint.id,
            status=complaint.status,
            note=event_note,
            event_type=event_type,
            actor_user_id=admin_user.id,
            actor_name=admin_user.name,
            public_message=public_note if payload.verification_action == "request_evidence" else None,
        )
        db.add(history_event)
    sms_event = None
    waste_report = _is_waste_report(complaint)
    if payload.verification_action == "request_evidence" or complaint.status == "more_evidence_required" and status_changed:
        sms_event = "more_evidence_requested"
    elif payload.verification_action == "request_inspection" or complaint.status == "field_inspection_required" and status_changed:
        sms_event = "field_inspection_scheduled"
    elif payload.verification_action == "confirm_fault" or complaint.status == "confirmed_fault" and status_changed:
        sms_event = "illegal_dump_verified" if waste_report else "accepted"
    elif payload.verification_action == "reject" or complaint.status == "rejected" and status_changed:
        sms_event = "rejected"
    elif payload.verification_action == "mark_resolved" or complaint.status == "resolved" and status_changed:
        sms_event = "resolved"
    elif status_changed and complaint.status == "pending":
        sms_event = "pending"
    elif status_changed and complaint.status == "in_progress":
        sms_event = "in_progress" if not waste_report else "illegal_waste_investigation"
    elif assignment_changed:
        sms_event = "investigation_assigned"
    elif priority_changed:
        sms_event = "priority_updated"
    elif public_note:
        sms_event = "progress_update"
    if sms_event and history_event:
        db.flush()
        sms_note = public_note
        if assignment_changed and not sms_note:
            sms_note = f"Investigation assigned to {complaint.assigned_team or 'the responsible team'}"
        enqueue_notification(
            db, complaint, sms_event,
            event_key=f"complaint:{complaint.id}:admin-event:{history_event.id}",
            custom_message=sms_note,
        )
    db.commit()
    db.refresh(complaint)
    return _admin_response(complaint)


def _is_waste_report(complaint: Complaint) -> bool:
    category_text = f"{complaint.category} {complaint.title} {complaint.description}".lower()
    return complaint.category in {"garbage", "illegal_dumping", "waste_dumping"} or any(
        phrase in category_text for phrase in ("illegal dump", "waste dump", "waste dumping")
    )


@router.post("/complaints/{complaint_id}/waste-verification")
def record_waste_verification(
    complaint_id: int,
    payload: WasteVerificationUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if not _is_waste_report(complaint):
        raise HTTPException(status_code=409, detail="Waste verification is only available for waste or dumping reports.")

    entries = db.query(StatusHistory).filter(
        StatusHistory.complaint_id == complaint_id,
        StatusHistory.event_type == "waste_verification",
    ).order_by(StatusHistory.changed_at.asc(), StatusHistory.id.asc()).all()
    stages = [item.note.split("\n", 1)[0].removeprefix("Stage: ") for item in entries if item.note]
    inspector_photos = [
        item for item in complaint.evidence_items
        if item.media_type == "image" and item.submitter and item.submitter.role == "admin"
        and (UPLOAD_DIR / item.file_path).resolve().is_file()
        and UPLOAD_DIR.resolve() in (UPLOAD_DIR / item.file_path).resolve().parents
    ]
    if payload.stage == "inspection_completed" and not inspector_photos:
        raise HTTPException(status_code=422, detail="Upload an administrator field inspection photograph before completing the field inspection stage.")
    if payload.stage == "illegal_dumping_confirmed":
        has_inspection = "inspection_completed" in stages
        has_evidence = bool(inspector_photos)
        if not has_inspection or not has_evidence:
            raise HTTPException(status_code=422, detail="Record a field inspection with administrator-uploaded photo evidence before confirming illegal dumping.")
    if payload.stage == "not_confirmed" and "inspection_completed" not in stages:
        raise HTTPException(status_code=422, detail="Record a field inspection before marking the dumping allegation not confirmed.")
    if payload.stage == "investigation_closed" and not ({"illegal_dumping_confirmed", "not_confirmed"} & set(stages)):
        raise HTTPException(status_code=422, detail="Record a final investigation decision before closing the investigation.")

    note = f"Stage: {payload.stage}\nFindings: {payload.findings}"
    if entries and entries[-1].note == note:
        return {"recorded": False, "stage": payload.stage, "message": "This verification entry is already recorded."}

    history = StatusHistory(
        complaint_id=complaint_id,
        status=complaint.status,
        event_type="waste_verification",
        actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=note,
    )
    db.add(history)
    db.flush()
    sms_event = {
        "field_inspection_required": "field_inspection_scheduled",
        "inspection_completed": "field_inspection_completed",
        "illegal_dumping_confirmed": "illegal_dump_verified",
        "investigation_closed": "report_closed",
    }.get(payload.stage)
    if sms_event:
        enqueue_notification(
            db, complaint, sms_event,
            event_key=f"complaint:{complaint.id}:waste-verification:{history.id}",
        )
    db.commit()
    return {"recorded": True, "stage": payload.stage}


@router.get("/complaints/{complaint_id}/waste-boundaries")
def get_waste_boundaries(complaint_id: int, db: Session = Depends(get_db), _: User = Depends(get_admin_user)):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(404, "Report not found.")
    if not _is_waste_report(complaint):
        raise HTTPException(409, "Site boundaries are only available for waste or dumping reports.")
    rows = db.query(WasteSiteBoundary).filter(WasteSiteBoundary.complaint_id == complaint_id).order_by(WasteSiteBoundary.created_at.asc()).all()
    return [{"id": row.id, "boundary_geojson": row.boundary_geojson, "area_m2": row.area_m2, "perimeter_m": row.perimeter_m, "method": row.method, "notes": row.notes, "actor_user_id": row.actor_user_id, "created_at": row.created_at} for row in rows]


@router.post("/complaints/{complaint_id}/waste-boundaries")
def add_waste_boundary(complaint_id: int, payload: WasteSiteBoundaryCreate, db: Session = Depends(get_db), admin_user: User = Depends(get_admin_user)):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(404, "Report not found.")
    if not _is_waste_report(complaint):
        raise HTTPException(409, "Site boundaries are only available for waste or dumping reports.")
    ring = list(payload.coordinates)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    radius = 6371008.8
    perimeter = 0.0
    area_term = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(ring, ring[1:]):
        phi1, phi2 = radians(lat1), radians(lat2)
        delta_phi, delta_lambda = phi2 - phi1, radians(lon2 - lon1)
        h = sin(delta_phi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(delta_lambda / 2) ** 2
        perimeter += 2 * radius * asin(min(1.0, sqrt(h)))
        area_term += delta_lambda * (2 + sin(phi1) + sin(phi2))
    area = abs(area_term) * radius * radius / 2
    if area < 0.01 or perimeter < 1:
        raise HTTPException(422, "The boundary points do not enclose a measurable area.")
    geometry = {"type": "Polygon", "coordinates": [[list(point) for point in ring]]}
    row = WasteSiteBoundary(complaint_id=complaint_id, boundary_geojson={"type": "Feature", "properties": {}, "geometry": geometry}, area_m2=area, perimeter_m=perimeter, notes=payload.notes, actor_user_id=admin_user.id)
    db.add(row)
    db.add(StatusHistory(complaint_id=complaint_id, status=complaint.status, event_type="waste_boundary_delineated", actor_user_id=admin_user.id, actor_name=admin_user.name, note=f"Manually delineated site boundary; approximate area {area:.1f} m² and perimeter {perimeter:.1f} m. {payload.notes}"))
    db.commit(); db.refresh(row)
    return {"id": row.id, "boundary_geojson": row.boundary_geojson, "area_m2": row.area_m2, "perimeter_m": row.perimeter_m, "method": row.method, "notes": row.notes, "actor_user_id": row.actor_user_id, "created_at": row.created_at}


def _current_upload_sha(relative_path: str | None) -> str | None:
    if not relative_path:
        return None
    try:
        root = UPLOAD_DIR.resolve()
        path = (root / relative_path).resolve()
        if root not in path.parents or not path.is_file():
            return None
        with path.open("rb") as media:
            return hashlib.file_digest(media, "sha256").hexdigest()
    except OSError:
        return None


def _water_verification_dict(entry: WaterLeakVerification) -> dict:
    return {
        "id": entry.id, "status": entry.status, "method": entry.method,
        "result": entry.result, "findings": entry.findings,
        "inspection_date": entry.inspection_date, "inspector_name": entry.inspector_name,
        "inspection_gps_latitude": entry.inspection_gps_latitude,
        "inspection_gps_longitude": entry.inspection_gps_longitude,
        "visible_water_accumulation": entry.visible_water_accumulation,
        "nearby_pipe_observations": entry.nearby_pipe_observations,
        "inspection_notes": entry.inspection_notes,
        "inspector_remarks": entry.inspector_remarks,
        "infrastructure_source": entry.infrastructure_source,
        "infrastructure_supports_location": entry.infrastructure_supports_location,
        "infrastructure_notes": entry.infrastructure_notes,
        "acoustic_test_date": entry.acoustic_test_date,
        "acoustic_technician_name": entry.acoustic_technician_name,
        "acoustic_equipment_used": entry.acoustic_equipment_used,
        "acoustic_test_location": entry.acoustic_test_location,
        "acoustic_test_result": entry.acoustic_test_result,
        "acoustic_measured_readings": entry.acoustic_measured_readings,
        "acoustic_units": entry.acoustic_units,
        "acoustic_evidence_path": entry.acoustic_evidence_path,
        "acoustic_remarks": entry.acoustic_remarks,
        "pressure_test_date": entry.pressure_test_date,
        "pressure_technician_name": entry.pressure_technician_name,
        "pressure_test_duration": entry.pressure_test_duration,
        "initial_pressure": entry.initial_pressure,
        "initial_pressure_unit": entry.initial_pressure_unit,
        "final_pressure": entry.final_pressure,
        "final_pressure_unit": entry.final_pressure_unit,
        "pressure_drop": entry.pressure_drop,
        "pressure_test_result": entry.pressure_test_result,
        "pressure_report_path": entry.pressure_report_path,
        "pressure_remarks": entry.pressure_remarks,
        "equipment_details": entry.equipment_details,
        "evidence_ids": entry.evidence_ids or [],
        "supporting_verification_ids": entry.supporting_verification_ids or [],
        "final_decision": entry.final_decision,
        "final_decision_explanation": entry.final_decision_explanation,
        "actor_user_id": entry.actor_user_id, "actor_name": entry.actor_name,
        "created_at": entry.created_at,
    }


@router.get("/complaints/{complaint_id}/water-verification")
def get_water_verification(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.category != "water_leakage":
        raise HTTPException(status_code=409, detail="Staged leakage verification is only available for water leakage reports.")
    entries = db.query(WaterLeakVerification).filter(
        WaterLeakVerification.complaint_id == complaint_id
    ).order_by(WaterLeakVerification.created_at.asc(), WaterLeakVerification.id.asc()).all()
    evidence = db.query(ComplaintEvidence, User.role).join(User, User.id == ComplaintEvidence.submitter_user_id).filter(ComplaintEvidence.complaint_id == complaint_id).order_by(ComplaintEvidence.submitted_at.asc()).all()
    current_original_sha = _current_upload_sha(complaint.image_path)
    return {
        "status": entries[-1].status if entries else "suspected_leakage",
        "history": [_water_verification_dict(entry) for entry in entries],
        "original_image_integrity": {
            "sha256_at_upload": complaint.photo_sha256,
            "sha256_current": current_original_sha,
            "status": "matches" if complaint.photo_sha256 and current_original_sha == complaint.photo_sha256 else "changed_since_upload" if complaint.photo_sha256 and current_original_sha else "unavailable",
        },
        "evidence": [{
            "id": item.id, "file_path": item.file_path, "original_filename": item.original_filename,
            "media_type": item.media_type, "description": item.description, "submitted_at": item.submitted_at,
            "uploaded_by": "inspector" if role == "admin" else "report submitter",
            "file_size_bytes": item.file_size_bytes, "mime_type": item.mime_type,
            "sha256": item.sha256, "processed_sha256": item.processed_sha256,
            "metadata_json": item.metadata_json, "metadata_status": item.metadata_status,
            "metadata_error": item.metadata_error, "metadata_extracted_at": item.metadata_extracted_at,
            "manual_latitude": item.manual_latitude, "manual_longitude": item.manual_longitude,
            "sha256_current": _current_upload_sha(item.file_path),
            "integrity_status": "matches" if item.sha256 and _current_upload_sha(item.file_path) == item.sha256 else "changed_since_upload" if item.sha256 and _current_upload_sha(item.file_path) else "unavailable",
        } for item, role in evidence],
    }


@router.post("/complaints/{complaint_id}/water-verification/evidence")
async def upload_water_inspection_photo(
    complaint_id: int,
    file: UploadFile = File(...),
    description: str = Form("Field inspection photograph", max_length=1000),
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.category != "water_leakage":
        raise HTTPException(status_code=409, detail="Inspection photos are only available for water leakage reports.")
    extension = Path(file.filename or "").suffix.lower()
    if extension in {".jpg", ".jpeg", ".png", ".webp"}:
        stored_path, _ = await save_photo(file)
        media_type = "image"
    elif extension == ".pdf":
        data = await file.read(10 * 1024 * 1024 + 1)
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Verification documents must be 10 MB or smaller.")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="The selected document is not a valid PDF.")
        stored_path = f"water-verification-{uuid4().hex}.pdf"
        (UPLOAD_DIR / stored_path).write_bytes(data)
        media_type = "document"
    else:
        raise HTTPException(status_code=415, detail="Upload a JPEG, PNG, WebP, TIFF, HEIC/HEIF, or PDF verification evidence file.")
    try:
        evidence = ComplaintEvidence(
            complaint_id=complaint_id, submitter_user_id=admin_user.id,
            file_path=stored_path, original_filename=Path(file.filename or "inspection.jpg").name[:255],
            media_type=media_type, description=f"Field inspection / test evidence · {description.strip()}"[:1000] or "Field inspection / test evidence",
            file_size_bytes=image_details.get("file_size_bytes"), mime_type=image_details.get("mime_type"),
            sha256=image_details.get("sha256"), processed_sha256=image_details.get("processed_sha256"),
            metadata_json=image_details.get("exif_metadata"), metadata_status=image_details.get("metadata_status"),
            metadata_error=image_details.get("metadata_error"),
            metadata_extracted_at=datetime.fromisoformat(image_details["metadata_extracted_at"]) if image_details.get("metadata_extracted_at") else None,
        )
        db.add(evidence)
        db.commit()
        db.refresh(evidence)
    except Exception:
        db.rollback()
        (UPLOAD_DIR / stored_path).unlink(missing_ok=True)
        raise
    return {"id": evidence.id, "file_path": evidence.file_path, "original_filename": evidence.original_filename, "media_type": evidence.media_type, "description": evidence.description, "submitted_at": evidence.submitted_at, "uploaded_by": "inspector", "file_size_bytes": evidence.file_size_bytes, "mime_type": evidence.mime_type, "sha256": evidence.sha256, "processed_sha256": evidence.processed_sha256, "metadata_json": evidence.metadata_json, "metadata_status": evidence.metadata_status, "metadata_error": evidence.metadata_error, "metadata_extracted_at": evidence.metadata_extracted_at, "manual_latitude": evidence.manual_latitude, "manual_longitude": evidence.manual_longitude}


def _water_photo_metadata_payload(complaint: Complaint, evidence: list[ComplaintEvidence]) -> dict:
    def image_row(name, path, original_filename, metadata, status, error, size, mime, digest, processed_digest, uploaded, extracted, manual_lat, manual_lon):
        current_sha = _current_upload_sha(path)
        return {
            "name": name, "original_filename": original_filename,
            "metadata": metadata, "metadata_status": status, "metadata_error": error,
            "file_size_bytes": size, "mime_type": mime, "sha256": digest,
            "processed_sha256": processed_digest, "uploaded_at": uploaded,
            "sha256_current": current_sha,
            "integrity_status": "matches" if digest and current_sha == digest else "changed_since_upload" if digest and current_sha else "unavailable",
            "exif_extracted_at": extracted,
            "manual_location": {"latitude": manual_lat, "longitude": manual_lon, "source": "manual", "verified": False}
            if manual_lat is not None and manual_lon is not None else None,
        }
    images = []
    if complaint.image_path:
        images.append(image_row(
            "original_report_image", complaint.image_path, complaint.photo_original_filename or Path(complaint.image_path).name,
            complaint.photo_metadata, complaint.photo_metadata_status, complaint.photo_metadata_error,
            complaint.photo_file_size_bytes, complaint.photo_mime_type, complaint.photo_sha256,
            complaint.photo_processed_sha256, complaint.photo_uploaded_at or complaint.created_at,
            complaint.photo_metadata_extracted_at, complaint.photo_manual_latitude, complaint.photo_manual_longitude,
        ))
    for item in evidence:
        if item.media_type == "image":
            images.append(image_row(
                f"evidence_{item.id}", item.file_path, item.original_filename,
                item.metadata_json, item.metadata_status, item.metadata_error,
                item.file_size_bytes, item.mime_type, item.sha256, item.processed_sha256,
                item.submitted_at, item.metadata_extracted_at, item.manual_latitude, item.manual_longitude,
            ))
    return {"complaint_id": complaint.id, "warning": "EXIF is supporting metadata only. It can be missing or modified; a hash identifies the file since upload and does not establish pre-upload authenticity.", "images": images}


def _water_inspection_location_records(complaint: Complaint, verifications: list[WaterLeakVerification], evidence: list[ComplaintEvidence]) -> list[dict]:
    records = []
    def add(kind, lat, lon, properties):
        if lat is None or lon is None or not (-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180):
            return
        records.append({"type": kind, "latitude": float(lat), "longitude": float(lon), **properties})
    add("report_location", complaint.latitude, complaint.longitude, {"location_source": "user_selected_report_location", "verified": False, "complaint_id": complaint.id})
    for entry in verifications:
        add("inspection_location", entry.inspection_gps_latitude, entry.inspection_gps_longitude, {
            "location_source": "inspector_supplied", "verified": False, "verification_id": entry.id,
            "status": entry.status, "method": entry.method, "inspector": entry.inspector_name,
            "inspection_date": entry.inspection_date.isoformat() if entry.inspection_date else None,
        })
    def add_image(name, metadata, manual_lat, manual_lon, evidence_id=None):
        gps = (metadata or {}).get("gps") or {}
        add("photo_exif_location", gps.get("latitude"), gps.get("longitude"), {
            "location_source": "exif_unverified", "verified": False, "image": name,
            "evidence_id": evidence_id, "captured_at": (metadata or {}).get("image", {}).get("datetime_original"),
        })
        add("photo_manual_location", manual_lat, manual_lon, {
            "location_source": "manually_supplied_image_location", "verified": False,
            "image": name, "evidence_id": evidence_id,
        })
    if complaint.image_path:
        add_image(Path(complaint.image_path).name, complaint.photo_metadata, complaint.photo_manual_latitude, complaint.photo_manual_longitude)
    for item in evidence:
        if item.media_type == "image":
            add_image(item.original_filename, item.metadata_json, item.manual_latitude, item.manual_longitude, item.id)
    return records


@router.get("/complaints/{complaint_id}/water-verification/photo-metadata.json")
def download_water_photo_metadata(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.category != "water_leakage":
        raise HTTPException(status_code=409, detail="Photo metadata export is available for water leakage reports only.")
    evidence = db.query(ComplaintEvidence).filter(ComplaintEvidence.complaint_id == complaint_id).order_by(ComplaintEvidence.submitted_at.asc()).all()
    body = json.dumps(_water_photo_metadata_payload(complaint, evidence), ensure_ascii=False, indent=2, default=str).encode("utf-8")
    return StreamingResponse(BytesIO(body), media_type="application/json", headers={"Content-Disposition": f"attachment; filename=water-report-{complaint_id}-photo-metadata.json"})


@router.get("/complaints/{complaint_id}/water-verification/export.geojson")
def export_water_inspection_geojson(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.category != "water_leakage":
        raise HTTPException(status_code=409, detail="Water inspection export is available for water leakage reports only.")
    verifications = db.query(WaterLeakVerification).filter(WaterLeakVerification.complaint_id == complaint_id).order_by(WaterLeakVerification.created_at.asc()).all()
    evidence = db.query(ComplaintEvidence).filter(ComplaintEvidence.complaint_id == complaint_id).all()
    features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [row["longitude"], row["latitude"]]}, "properties": {key: value for key, value in row.items() if key not in {"latitude", "longitude"}}} for row in _water_inspection_location_records(complaint, verifications, evidence)]
    body = json.dumps({"type": "FeatureCollection", "name": f"water-report-{complaint_id}-inspection", "features": features}, ensure_ascii=False, indent=2, default=str).encode("utf-8")
    return StreamingResponse(BytesIO(body), media_type="application/geo+json", headers={"Content-Disposition": f"attachment; filename=water-report-{complaint_id}-inspection.geojson"})


@router.get("/complaints/{complaint_id}/water-verification/export.csv")
def export_water_inspection_csv(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.category != "water_leakage":
        raise HTTPException(status_code=409, detail="Water inspection export is available for water leakage reports only.")
    verifications = db.query(WaterLeakVerification).filter(WaterLeakVerification.complaint_id == complaint_id).order_by(WaterLeakVerification.created_at.asc()).all()
    evidence = db.query(ComplaintEvidence).filter(ComplaintEvidence.complaint_id == complaint_id).all()
    output = StringIO(newline="")
    fields = ["record_type", "latitude", "longitude", "location_source", "verified", "verification_id", "status", "method", "result", "inspector", "inspection_date", "image", "evidence_id", "metadata_status", "mime_type", "file_size_bytes", "sha256", "exif_datetime_original", "findings"]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in _water_inspection_location_records(complaint, verifications, evidence):
        writer.writerow({**row, "record_type": row.get("type")})
    image_map = {item.id: item for item in evidence}
    for entry in verifications:
        if not entry.evidence_ids:
            writer.writerow({"record_type": "verification", "verification_id": entry.id, "status": entry.status, "method": entry.method, "result": entry.result, "inspector": entry.inspector_name, "inspection_date": entry.inspection_date, "findings": entry.findings})
        for evidence_id in entry.evidence_ids or []:
            item = image_map.get(evidence_id)
            if not item:
                continue
            gps = (item.metadata_json or {}).get("gps") or {}
            writer.writerow({"record_type": "inspection_evidence", "verification_id": entry.id, "status": entry.status, "method": entry.method, "inspector": entry.inspector_name, "image": item.original_filename, "evidence_id": item.id, "metadata_status": item.metadata_status, "mime_type": item.mime_type, "file_size_bytes": item.file_size_bytes, "sha256": item.sha256, "latitude": item.manual_latitude if item.manual_latitude is not None else gps.get("latitude"), "longitude": item.manual_longitude if item.manual_longitude is not None else gps.get("longitude"), "location_source": "manual" if item.manual_latitude is not None else "exif_unverified", "verified": False, "exif_datetime_original": (item.metadata_json or {}).get("image", {}).get("datetime_original"), "findings": entry.findings})
    return StreamingResponse(iter([output.getvalue().encode("utf-8-sig")]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename=water-report-{complaint_id}-inspection.csv"})


@router.patch("/complaints/{complaint_id}/water-verification/photo-location")
def set_water_photo_manual_location(
    complaint_id: int,
    payload: PhotoManualLocationUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.category != "water_leakage":
        raise HTTPException(status_code=409, detail="Manual photo locations are only available for water leakage reports.")
    if payload.evidence_id is None:
        if not complaint.image_path:
            raise HTTPException(status_code=404, detail="The report has no original image.")
        complaint.photo_manual_latitude = payload.latitude
        complaint.photo_manual_longitude = payload.longitude
        target = "original report image"
    else:
        evidence = db.query(ComplaintEvidence).filter(
            ComplaintEvidence.id == payload.evidence_id,
            ComplaintEvidence.complaint_id == complaint_id,
            ComplaintEvidence.media_type == "image",
        ).first()
        if not evidence:
            raise HTTPException(status_code=404, detail="Image evidence was not found for this report.")
        evidence.manual_latitude = payload.latitude
        evidence.manual_longitude = payload.longitude
        target = f"evidence image #{evidence.id}"
    db.add(StatusHistory(
        complaint_id=complaint_id, status=complaint.status,
        event_type="photo_manual_location_set", actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=f"Manual image location saved for {target}: {payload.latitude:.7f}, {payload.longitude:.7f}. This location was user-supplied and is not verified image GPS.",
    ))
    db.commit()
    return {"latitude": payload.latitude, "longitude": payload.longitude, "source": "manual", "verified": False}


@router.post("/complaints/{complaint_id}/water-verification")
def add_water_verification(
    complaint_id: int,
    payload: WaterLeakVerificationCreate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    if complaint.category != "water_leakage":
        raise HTTPException(status_code=409, detail="Staged leakage verification is only available for water leakage reports.")

    entries = db.query(WaterLeakVerification).filter(
        WaterLeakVerification.complaint_id == complaint_id
    ).order_by(WaterLeakVerification.created_at.asc(), WaterLeakVerification.id.asc()).all()
    current_status = entries[-1].status if entries else "suspected_leakage"
    transitions = {
        "suspected_leakage": {"infrastructure_records_check_pending", "field_inspection_required", "field_inspection_completed"},
        "infrastructure_records_check_pending": {"infrastructure_records_verified", "field_inspection_required", "field_inspection_completed"},
        "infrastructure_records_verified": {"field_inspection_required", "field_inspection_completed"},
        "field_inspection_required": {"field_inspection_completed"},
        "field_inspection_completed": {"acoustic_test_pending", "acoustic_test_completed", "pressure_test_pending", "pressure_test_completed", "leakage_not_confirmed"},
        "acoustic_test_pending": {"acoustic_test_completed"},
        "pressure_test_pending": {"pressure_test_completed"},
        "acoustic_test_completed": {"pressure_test_pending", "pressure_test_completed", "leakage_confirmed", "leakage_not_confirmed"},
        "pressure_test_completed": {"acoustic_test_pending", "acoustic_test_completed", "leakage_confirmed", "leakage_not_confirmed"},
        "leakage_confirmed": {"repair_assigned"},
        "repair_assigned": {"repair_in_progress"},
        "repair_in_progress": {"repair_completed"},
        "repair_completed": {"closure_verified"},
        "closure_verified": {"closed"},
        "leakage_not_confirmed": {"closed"},
        "closed": set(),
    }
    if payload.status != current_status and payload.status not in transitions.get(current_status, set()):
        raise HTTPException(status_code=409, detail=f"Invalid water-leak status transition from {current_status.replace('_', ' ')} to {payload.status.replace('_', ' ')}.")
    prior_field_inspection = any(item.status == "field_inspection_completed" and item.method == "field_inspection" and item.inspection_date and item.inspector_name and item.result and item.evidence_ids for item in entries)
    prior_acoustic_pass = any(item.status == "acoustic_test_completed" and item.method in {"acoustic_test", "acoustic_pressure"} and (item.acoustic_test_result or item.result) in {"Pass", "positive"} and ((item.acoustic_equipment_used or item.equipment_details) or "").strip() and ((item.acoustic_measured_readings or "").strip()) and ((item.acoustic_units or "").strip()) for item in entries)
    prior_pressure_pass = any(item.status == "pressure_test_completed" and item.method in {"pressure_test", "acoustic_pressure"} and (item.pressure_test_result or item.result) in {"Pass", "positive"} and item.initial_pressure is not None and item.final_pressure is not None and (item.initial_pressure_unit or "").strip() for item in entries)
    prior_technical_pass = prior_acoustic_pass or prior_pressure_pass
    prior_completed_test = any(item.status in {"acoustic_test_completed", "pressure_test_completed"} and item.method in {"acoustic_test", "pressure_test"} for item in entries)
    prior_field_or_test = prior_field_inspection or prior_completed_test

    if payload.status == "infrastructure_records_check_pending":
        pass
    if payload.status == "infrastructure_records_verified" and payload.method != "infrastructure_records":
        raise HTTPException(status_code=422, detail="Infrastructure verification records require the infrastructure records method.")
    if payload.status == "field_inspection_completed" and not prior_field_inspection and payload.method != "field_inspection":
        raise HTTPException(status_code=422, detail="Record a field inspection before completing the field inspection stage.")
    if payload.status == "field_inspection_required" and entries and entries[-1].status not in {"suspected_leakage", "infrastructure_records_check_pending", "infrastructure_records_verified"}:
        pass
    if payload.status == "acoustic_test_pending" and not prior_field_inspection:
        raise HTTPException(status_code=422, detail="Record a field inspection before requesting acoustic testing.")
    if payload.status == "acoustic_test_completed" and not (prior_field_inspection and (payload.method == "acoustic_test" or payload.acoustic_test_result)):
        raise HTTPException(status_code=422, detail="Record a field inspection and acoustic test result before completing acoustic testing.")
    if payload.status == "pressure_test_pending" and not prior_field_inspection:
        raise HTTPException(status_code=422, detail="Record a field inspection before requesting pressure testing.")
    if payload.status == "pressure_test_completed" and not (prior_field_inspection and (payload.method == "pressure_test" or payload.pressure_test_result)):
        raise HTTPException(status_code=422, detail="Record a field inspection and pressure test result before completing pressure testing.")
    if payload.status == "leakage_not_confirmed" and not prior_field_or_test:
        raise HTTPException(status_code=422, detail="Record physical inspection or test evidence before marking leakage not confirmed.")
    if payload.status in {"repair_assigned", "repair_in_progress", "repair_completed", "closure_verified", "closed"} and not any(item.status == "leakage_confirmed" for item in entries):
        raise HTTPException(status_code=422, detail="Confirm leakage before advancing repair or closure stages.")
    if payload.status == "leakage_confirmed":
        if not prior_field_inspection:
            raise HTTPException(status_code=422, detail="Record a field inspection before confirming leakage.")
        if not prior_technical_pass:
            raise HTTPException(status_code=422, detail="Record a passing acoustic or pressure test before confirming leakage.")
    if payload.status == "investigation_closed" and not any(item.status in {"leakage_confirmed", "leakage_not_confirmed"} for item in entries):
        raise HTTPException(status_code=422, detail="Record a final leakage decision before closing the investigation.")

    if payload.status == "leakage_confirmed":
        selected = db.query(WaterLeakVerification).filter(
            WaterLeakVerification.complaint_id == complaint_id,
            WaterLeakVerification.id.in_(payload.supporting_verification_ids),
        ).all()
        has_field = any(item.status == "field_inspection_completed" and item.method == "field_inspection" and item.inspection_date and item.inspector_name and item.result and item.evidence_ids and item.findings.strip() for item in selected)
        has_passing_test = any(
            ((item.status == "acoustic_test_completed" and item.method in {"acoustic_test", "acoustic_pressure"} and (item.acoustic_test_result or item.result) in {"Pass", "positive"} and (item.acoustic_measured_readings or "").strip() and (item.acoustic_units or "").strip()) or
             (item.status == "pressure_test_completed" and item.method in {"pressure_test", "acoustic_pressure"} and (item.pressure_test_result or item.result) in {"Pass", "positive"} and item.initial_pressure is not None and item.final_pressure is not None and (item.initial_pressure_unit or "").strip()))
            and item.findings.strip()
            for item in selected
        )
        if not has_field or not has_passing_test:
            raise HTTPException(status_code=422, detail="Confirmation requires a recorded field inspection and a passing acoustic or pressure test, selected as supporting evidence.")

    entry = WaterLeakVerification(
        complaint_id=complaint_id, status=payload.status, method=payload.method,
        result=payload.result, findings=payload.findings.strip(),
        inspection_date=payload.inspection_date,
        inspector_name=(payload.inspector_name or "").strip() or None,
        inspection_gps_latitude=payload.inspection_gps_latitude,
        inspection_gps_longitude=payload.inspection_gps_longitude,
        visible_water_accumulation=payload.visible_water_accumulation,
        nearby_pipe_observations=(payload.nearby_pipe_observations or "").strip() or None,
        inspection_notes=(payload.inspection_notes or "").strip() or None,
        inspector_remarks=(payload.inspector_remarks or "").strip() or None,
        infrastructure_source=(payload.infrastructure_source or "").strip() or None,
        infrastructure_supports_location=payload.infrastructure_supports_location,
        infrastructure_notes=(payload.infrastructure_notes or "").strip() or None,
        acoustic_test_date=payload.acoustic_test_date,
        acoustic_technician_name=(payload.acoustic_technician_name or "").strip() or None,
        acoustic_equipment_used=(payload.acoustic_equipment_used or "").strip() or None,
        acoustic_test_location=(payload.acoustic_test_location or "").strip() or None,
        acoustic_test_result=payload.acoustic_test_result,
        acoustic_measured_readings=(payload.acoustic_measured_readings or "").strip() or None,
        acoustic_units=(payload.acoustic_units or "").strip() or None,
        acoustic_evidence_path=(payload.acoustic_evidence_path or "").strip() or None,
        acoustic_remarks=(payload.acoustic_remarks or "").strip() or None,
        pressure_test_date=payload.pressure_test_date,
        pressure_technician_name=(payload.pressure_technician_name or "").strip() or None,
        pressure_test_duration=(payload.pressure_test_duration or "").strip() or None,
        initial_pressure=payload.initial_pressure,
        initial_pressure_unit=(payload.initial_pressure_unit or "").strip() or None,
        final_pressure=payload.final_pressure,
        final_pressure_unit=(payload.final_pressure_unit or "").strip() or None,
        pressure_drop=payload.pressure_drop,
        pressure_test_result=payload.pressure_test_result,
        pressure_report_path=(payload.pressure_report_path or "").strip() or None,
        pressure_remarks=(payload.pressure_remarks or "").strip() or None,
        equipment_details=(payload.equipment_details or "").strip() or None,
        evidence_ids=payload.evidence_ids,
        supporting_verification_ids=payload.supporting_verification_ids,
        final_decision=(payload.final_decision or "").strip() or None,
        final_decision_explanation=(payload.final_decision_explanation or "").strip() or None,
        actor_user_id=admin_user.id, actor_name=admin_user.name,
    )
    if payload.evidence_ids:
        evidence_rows = db.query(ComplaintEvidence).filter(ComplaintEvidence.complaint_id == complaint_id, ComplaintEvidence.id.in_(payload.evidence_ids)).all()
        matching_evidence_ids = {row.id for row in evidence_rows}
        if matching_evidence_ids != set(payload.evidence_ids):
            raise HTTPException(status_code=422, detail="One or more selected evidence files do not belong to this report.")
        if payload.method == "field_inspection" and not any(row.submitter_user_id == admin_user.id and row.media_type == "image" for row in evidence_rows):
            raise HTTPException(status_code=422, detail="Attach a field inspection photograph uploaded by an authorized inspector.")
    db.add(entry)
    if payload.status == "leakage_confirmed":
        complaint.status = "confirmed_fault"
    elif payload.status == "leakage_not_confirmed" and complaint.status == "confirmed_fault":
        complaint.status = "in_progress"
    verification_history = StatusHistory(
        complaint_id=complaint_id, status=complaint.status,
        event_type="water_leak_verification", actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=f"Leakage verification stage: {payload.status.replace('_', ' ')}. {payload.findings.strip()}",
    )
    db.add(verification_history)
    sms_event = {
        "infrastructure_records_verified": "water_infrastructure_check",
        "field_inspection_completed": "water_field_inspection",
        "acoustic_test_completed": "water_acoustic_test",
        "pressure_test_completed": "water_pressure_test",
        "leakage_confirmed": "water_leakage_confirmed",
        "leakage_not_confirmed": "water_leakage_not_confirmed",
        "closed": "report_closed",
    }.get(payload.status)
    if payload.method == "field_inspection":
        sms_event = "water_field_inspection"
    if sms_event:
        db.flush()
        enqueue_notification(
            db, complaint, sms_event,
            event_key=f"complaint:{complaint.id}:water-verification:{verification_history.id}",
            custom_message=payload.findings,
        )
    db.commit()
    db.refresh(entry)
    history = db.query(WaterLeakVerification).filter(
        WaterLeakVerification.complaint_id == complaint_id
    ).order_by(WaterLeakVerification.created_at.asc(), WaterLeakVerification.id.asc()).all()
    evidence = db.query(ComplaintEvidence, User.role).join(User, User.id == ComplaintEvidence.submitter_user_id).filter(ComplaintEvidence.complaint_id == complaint_id).order_by(ComplaintEvidence.submitted_at.asc()).all()
    return {"status": history[-1].status, "history": [_water_verification_dict(item) for item in history],
            "evidence": [{"id": item.id, "file_path": item.file_path, "original_filename": item.original_filename, "media_type": item.media_type, "description": item.description, "submitted_at": item.submitted_at, "uploaded_by": "inspector" if role == "admin" else "report submitter"} for item, role in evidence]}


@router.patch("/complaints/{complaint_id}/evidence/{evidence_id}")
def review_evidence(
    complaint_id: int,
    evidence_id: int,
    payload: EvidenceReviewUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    evidence = db.query(ComplaintEvidence).filter(
        ComplaintEvidence.id == evidence_id,
        ComplaintEvidence.complaint_id == complaint_id,
    ).first()
    if not evidence:
        raise HTTPException(status_code=404, detail="Evidence was not found for this report.")
    evidence.reviewed_at = datetime.utcnow()
    evidence.reviewed_by_user_id = admin_user.id
    evidence.review_note = (payload.review_note or "").strip() or None
    db.add(StatusHistory(
        complaint_id=complaint_id,
        status=db.query(Complaint.status).filter(Complaint.id == complaint_id).scalar(),
        event_type="evidence_reviewed",
        actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=(f"Evidence reviewed by {admin_user.name}. {evidence.review_note or ''}").strip(),
    ))
    db.commit()
    db.refresh(evidence)
    return {
        "id": evidence.id, "reviewed_at": evidence.reviewed_at,
        "review_note": evidence.review_note,
    }


@router.get("/complaints/{complaint_id}/photo-verification")
def get_photo_verification(
    complaint_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    return _photo_verification(complaint)


@router.patch("/complaints/{complaint_id}/photo-verification")
def update_photo_verification(
    complaint_id: int,
    payload: PhotoEvidenceReview,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if not complaint:
        raise HTTPException(status_code=404, detail="Report not found.")
    note = (payload.note or "").strip()
    source = (payload.independent_source or "").strip()
    event_status = complaint.status
    public_message = None
    event_types = {
        "accept_independent": ("verified_independent", "photo_evidence_accepted"),
        "reject": ("rejected", "photo_evidence_rejected"),
        "request_more": ("additional_required", "photo_evidence_requested"),
        "inconclusive": ("inconclusive", "photo_evidence_inconclusive"),
        "note": (complaint.photo_evidence_status, "photo_evidence_note"),
    }
    next_photo_status, event_type = event_types[payload.action]
    if payload.action != "note":
        complaint.photo_evidence_status = next_photo_status
        if payload.action != "accept_independent":
            complaint.photo_verified_source = None
    if payload.action == "accept_independent":
        complaint.photo_verified_source = source
        note = f"Independent source: {source}. {note}".strip()
    elif payload.action == "request_more":
        complaint.status = "more_evidence_required"
        event_status = complaint.status
        public_message = note
    if note:
        complaint.photo_evidence_note = note
    db.add(StatusHistory(
        complaint_id=complaint.id,
        status=event_status,
        event_type=event_type,
        actor_user_id=admin_user.id,
        actor_name=admin_user.name,
        note=f"{admin_user.name}: {note or 'Photo evidence reviewed.'}",
        public_message=public_message,
    ))
    db.commit()
    db.refresh(complaint)
    return _photo_verification(complaint)

@router.get("/analytics", response_model=AnalyticsSummary)
def get_analytics(
    db: Session = Depends(get_db),
    _: User = Depends(get_admin_user),
):
    complaints = db.query(Complaint).all()

    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_priority: dict[str, int] = {}
    by_department: dict[str, int] = {}

    complaint_dicts = []
    for c in complaints:
        by_status[c.status] = by_status.get(c.status, 0) + 1
        by_category[c.category] = by_category.get(c.category, 0) + 1
        by_priority[c.priority] = by_priority.get(c.priority, 0) + 1
        by_department[c.department] = by_department.get(c.department, 0) + 1
        if (
            c.latitude is not None
            and c.longitude is not None
            and -90 <= c.latitude <= 90
            and -180 <= c.longitude <= 180
        ):
            complaint_dicts.append(
                {"latitude": c.latitude, "longitude": c.longitude, "category": c.category}
            )

    hotspots_raw = compute_hotspots(complaint_dicts)
    hotspots = [HotspotPoint(**h) for h in hotspots_raw]

    return AnalyticsSummary(
        total_complaints=len(complaints),
        by_status=by_status,
        by_category=by_category,
        by_priority=by_priority,
        by_department=by_department,
        hotspots=hotspots,
        gee_available=is_gee_available(),
    )


@router.get("/gee/overlay")
def gee_overlay(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    radius_m: int = Query(default=25000, ge=1000, le=50000),
    _: User = Depends(get_admin_user),
):
    return get_satellite_overlay_bounds(lat, lon, radius_m)


@router.post("/gee/change-detection")
def gee_change_detection(
    payload: GeospatialComparisonRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(get_admin_user),
):
    if payload.report_id is not None:
        report = db.query(Complaint).filter(Complaint.id == payload.report_id).first()
        if not report:
            raise HTTPException(status_code=404, detail="Report not found.")
        if report.latitude is None or report.longitude is None or abs(report.latitude - payload.lat) > 0.00001 or abs(report.longitude - payload.lon) > 0.00001:
            raise HTTPException(status_code=422, detail="Satellite comparison coordinates must match the selected report location.")
    result = get_satellite_change_comparison(
        payload.lat, payload.lon, payload.radius_m,
        payload.before_start, payload.before_end, payload.after_start, payload.after_end,
    )
    if payload.report_id is not None and result.get("available"):
        db.add(StatusHistory(
            complaint_id=payload.report_id,
            status=db.query(Complaint.status).filter(Complaint.id == payload.report_id).scalar(),
            event_type="satellite_analysis_performed",
            actor_user_id=admin_user.id,
            actor_name=admin_user.name,
            note=(f"Earth Engine comparison completed using {result.get('dataset', 'the configured satellite dataset')}. "
                  f"Before: {payload.before_start} to {payload.before_end}; after: {payload.after_start} to {payload.after_end}."),
        ))
        db.commit()
    return result


@router.get("/gee/sentinel1")
def gee_sentinel1_layer(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    start_date: date = Query(...),
    end_date: date = Query(...),
    radius_m: int = Query(default=2500, ge=250, le=10000),
    _: User = Depends(get_admin_user),
):
    if start_date >= end_date or end_date >= date.today() or (end_date - start_date).days > 365:
        raise HTTPException(status_code=422, detail="Choose a past date range of up to one year.")
    return get_sentinel1_radar_layer(lat, lon, radius_m, start_date, end_date)


@router.post("/gee/leak-analysis")
def gee_leak_analysis(
    payload: dict = Body(...),
    _: User = Depends(get_admin_user),
):
    try:
        lat = float(payload["lat"])
        lon = float(payload["lon"])
        radius_m = int(payload["radius_m"])
        start_date = date.fromisoformat(payload["start_date"])
        end_date = date.fromisoformat(payload["end_date"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Coordinates are outside valid ranges.")
        if radius_m not in {100, 250, 500, 1000}:
            raise ValueError("Choose a supported search radius.")
        if end_date <= start_date or (end_date - start_date).days > 365:
            raise ValueError("Choose an end date after the start date, within a one-year analysis period.")
        if end_date > date.today():
            raise ValueError("The end date cannot be in the future.")
        return analyze_water_leak(lat, lon, radius_m, start_date, end_date)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None

















