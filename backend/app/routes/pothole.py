import io
import json
import hashlib
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import UPLOAD_DIR
from app.database import get_db
from app.models import Complaint, PotholeAnalysis, User
from app.services.pothole_analysis import ImageGenerationError, MAX_BYTES, ModelUnavailable, analyze_image, generate_scenarios, model_status

router = APIRouter(prefix="/api/potholes", tags=["pothole-analysis"])


@router.get("/model-status")
def get_model_status():
    return model_status()


def result_for(row):
    result = json.loads(row.result_json)
    result["id"] = str(row.id)
    return result


@router.post("/analyze")
async def create_analysis(
    file: UploadFile = File(...), marker_width_cm: float | None = Form(None),
    marker_width_px: float | None = Form(None), latitude: float | None = Form(None), longitude: float | None = Form(None),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    if marker_width_cm is not None and marker_width_cm <= 0 or marker_width_px is not None and marker_width_px <= 0:
        raise HTTPException(422, "Reference marker dimensions must be positive.")
    if (marker_width_cm is None) != (marker_width_px is None):
        raise HTTPException(422, "Enter both the marker's known width and its width in the image to calibrate measurements.")
    if latitude is not None and not -90 <= latitude <= 90 or longitude is not None and not -180 <= longitude <= 180:
        raise HTTPException(422, "GPS coordinates are outside the valid latitude or longitude range.")
    data = await file.read(MAX_BYTES + 1)
    try:
        result = analyze_image(data, file.content_type or "", file.filename or "image", marker_width_cm, marker_width_px, latitude, longitude)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    row = PotholeAnalysis(user_id=user.id, original_path=result["original_url"], detection_path=result["detection_url"],
                          result_json=json.dumps(result), image_sha256=hashlib.sha256(data).hexdigest(),
                          latitude=latitude, longitude=longitude)
    db.add(row)
    db.commit()
    db.refresh(row)
    return result_for(row)


@router.get("")
def list_analyses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(PotholeAnalysis).filter(PotholeAnalysis.user_id == user.id).order_by(PotholeAnalysis.created_at.desc()).limit(100).all()
    return [result_for(row) for row in rows]


@router.get("/{analysis_id}")
def get_analysis(analysis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(PotholeAnalysis).filter(PotholeAnalysis.id == analysis_id, PotholeAnalysis.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Analysis not found.")
    return result_for(row)


@router.post("/{analysis_id}/visualizations")
def create_visualizations(analysis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(PotholeAnalysis).filter(PotholeAnalysis.id == analysis_id, PotholeAnalysis.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Analysis not found.")
    result = json.loads(row.result_json)
    try:
        images = generate_scenarios(result["original_url"])
    except ImageGenerationError as exc:
        status = 503 if "not configured" in str(exc) else 502
        raise HTTPException(status, str(exc)) from exc
    result["future_simulation"] = images["future"]
    result["repair_visualization"] = images["repair"]
    result["visualization_status"] = "AI-generated illustrative scenarios. They are not forecasts and are not used for pothole detection or measurement."
    row.result_json = json.dumps(result)
    db.commit()
    return result_for(row)


@router.get("/{analysis_id}/report.pdf")
def analysis_report(analysis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Image as PdfImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise HTTPException(503, "PDF dependencies are missing. Install backend/requirements.txt and restart the API.") from exc
    row = db.query(PotholeAnalysis).filter(PotholeAnalysis.id == analysis_id).first()
    if not row or (row.user_id != user.id and (user.role != "admin" or not row.complaint_id)):
        raise HTTPException(404, "Analysis not found.")
    result = result_for(row)
    output = io.BytesIO()
    doc = SimpleDocTemplate(output, pagesize=letter, title="Pothole Analysis Report")
    styles = getSampleStyleSheet()
    story = [Paragraph("AI-Powered Pothole Analysis", styles["Title"]),
             Paragraph(f"Analysis {row.id} · {result['created_at']}", styles["Normal"]), Spacer(1, 12)]
    if row.complaint_id:
        story += [Paragraph(f"Linked issue report: Complaint #{row.complaint_id}", styles["Heading2"]), Spacer(1, 6)]
    for label, key in (("Original image", "original_url"), ("Detection visualization", "detection_url"),
                       ("Future damage simulation (illustrative)", "future_simulation"),
                       ("Repaired road visualization (AI-generated)", "repair_visualization")):
        if not result.get(key):
            continue
        path = UPLOAD_DIR / result[key].removeprefix("/uploads/")
        if path.exists():
            story += [Paragraph(label, styles["Heading2"]), PdfImage(str(path), width=460, height=270, kind="proportional"), Spacer(1, 8)]
    total_area = (f"{result.get('total_area_cm2')} cm² (calibrated)" if result.get("total_area_cm2") is not None
                  else f"{result.get('total_area_px2', sum(item.get('area_px2', 0) for item in result['detections']))} px² (image pixels)")
    story += [Paragraph(f"Detected potholes: {result['count']} · Total area: {total_area}", styles["Heading2"]),
              Paragraph(result["calibration"]["status"], styles["Normal"]),
              Paragraph(result.get("depth_note", "Not measurable from a single 2D photograph."), styles["Normal"]), Spacer(1, 10)]
    data = [["ID", "Confidence", "Length", "Width", "Area", "Size", "Severity"]]
    for item in result["detections"]:
        physical = item["area_cm2"] is not None
        data.append([item["id"], f"{item['confidence']:.1%}",
                     f"{item['length_cm']} cm" if physical else f"{item['length_px']} px",
                     f"{item['width_cm']} cm" if physical else f"{item['width_px']} px",
                     f"{item['area_cm2']} cm²" if physical else f"{item['area_px2']} px²", item["size"], item["severity"]])
    table = Table(data, repeatRows=1, colWidths=[45, 65, 70, 65, 75, 80, 75])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#163f65")),
                               ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), .4, colors.lightgrey),
                               ("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [table, Spacer(1, 12), Paragraph("Depth: Not measurable from a single 2D photograph. Pixel dimensions are image measurements, not real-world size. Physical measurements require known scale or suitable camera geometry.", styles["Normal"])]
    if result.get("location"):
        story.append(Paragraph(f"GPS: {result['location']['latitude']}, {result['location']['longitude']}", styles["Normal"]))
    doc.build(story)
    output.seek(0)
    return StreamingResponse(output, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=pothole-analysis-{row.id}.pdf"})
