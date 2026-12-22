import json
import base64
import uuid
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import (
    BASE_DIR, OPENAI_API_KEY, POTHOLE_CONFIDENCE, POTHOLE_IMAGE_MODEL, POTHOLE_LARGE_MAX_CM2,
    POTHOLE_MEDIUM_MAX_CM2, POTHOLE_MEDIUM_MAX_PX2, POTHOLE_MODEL_PATH,
    POTHOLE_SMALL_MAX_CM2, POTHOLE_SMALL_MAX_PX2, UPLOAD_DIR,
)

MAX_BYTES = 12 * 1024 * 1024
ALLOWED = {"image/jpeg", "image/png", "image/webp"}


class ModelUnavailable(Exception):
    pass


class ImageGenerationError(Exception):
    pass


def classify_measurement(area_px2, area_cm2=None):
    """Return size/severity and the measurement basis used for the thresholds."""
    if area_cm2 is not None:
        size = "Small" if area_cm2 < POTHOLE_SMALL_MAX_CM2 else "Medium" if area_cm2 < POTHOLE_MEDIUM_MAX_CM2 else "Large" if area_cm2 <= POTHOLE_LARGE_MAX_CM2 else "Very Large"
        severity = "Low" if area_cm2 < POTHOLE_SMALL_MAX_CM2 else "Medium" if area_cm2 < POTHOLE_MEDIUM_MAX_CM2 else "High"
        return size, severity, "calibrated_area_cm2"
    size = "Small" if area_px2 < POTHOLE_SMALL_MAX_PX2 else "Medium" if area_px2 < POTHOLE_MEDIUM_MAX_PX2 else "Large"
    severity = "Low" if area_px2 < POTHOLE_SMALL_MAX_PX2 else "Medium" if area_px2 < POTHOLE_MEDIUM_MAX_PX2 else "High"
    return size, severity, "pixel_area_px2"


_model_lock = threading.RLock()
_yolo_model = None
_model_status = {
    "configured": False, "exists": False, "loaded": False, "task": None,
    "class_names": [], "error": "POTHOLE_MODEL_PATH is not configured.",
}


def _model_path():
    if not POTHOLE_MODEL_PATH:
        return None
    configured = Path(POTHOLE_MODEL_PATH).expanduser()
    return configured.resolve() if configured.is_absolute() else (BASE_DIR / configured).resolve()


def model_status():
    """Return diagnostics without exposing the configured filesystem path."""
    with _model_lock:
        status = dict(_model_status)
        status["class_names"] = list(status["class_names"])
        return status


def initialize_model():
    """Load and validate the configured trained pothole model once per process."""
    global _yolo_model, _model_status
    with _model_lock:
        _yolo_model = None
        path = _model_path()
        _model_status = {
            "configured": path is not None, "exists": bool(path and path.is_file()),
            "loaded": False, "task": None, "class_names": [], "error": None,
        }
        if path is None:
            _model_status["error"] = "POTHOLE_MODEL_PATH is not configured. Set it in backend/.env and restart the API."
            return
        if path.suffix.lower() != ".pt":
            _model_status["error"] = "POTHOLE_MODEL_PATH must point to a YOLO .pt weights file."
            return
        if not path.is_file():
            _model_status["error"] = "The configured YOLO weights file does not exist. Place trained pothole weights at the configured path."
            return
        try:
            from ultralytics import YOLO
            model = YOLO(str(path))
            task = getattr(model, "task", None)
            names = getattr(model, "names", {})
            names = list(names.values()) if isinstance(names, dict) else list(names or [])
            pothole_ids = [index for index, name in enumerate(names) if "pothole" in str(name).casefold()]
            if task not in {"detect", "segment"}:
                raise ValueError("weights must be a YOLO detection or segmentation model")
            if not pothole_ids:
                raise ValueError("weights do not declare a pothole class")
            _yolo_model = model
            _model_status = {
                "configured": True, "exists": True, "loaded": True, "task": task,
                "class_names": [str(names[index]) for index in pothole_ids], "error": None,
            }
        except ImportError:
            _model_status["error"] = "YOLO dependencies are missing. Install backend/requirements.txt and restart the API."
        except Exception:
            _model_status["error"] = "The configured weights could not be loaded as a pothole detection or segmentation model. Check the .pt file, architecture compatibility, and pothole class labels."


def _get_model():
    with _model_lock:
        if _yolo_model is None:
            raise ModelUnavailable(_model_status.get("error") or "YOLO model is unavailable. Check model status and restart the API after configuring valid weights.")
        names = getattr(_yolo_model, "names", {})
        names = list(names.values()) if isinstance(names, dict) else list(names or [])
        pothole_ids = [index for index, name in enumerate(names) if "pothole" in str(name).casefold()]
        return _yolo_model, pothole_ids


def generate_scenarios(original_url: str):
    if not OPENAI_API_KEY:
        raise ImageGenerationError("Image generation is not configured. Add OPENAI_API_KEY to backend/.env and restart the API.")
    source = UPLOAD_DIR / original_url.removeprefix("/uploads/")
    if not source.is_file():
        raise ImageGenerationError("The original image is no longer available for scenario generation.")
    mime = "image/png" if source.suffix.lower() == ".png" else "image/jpeg"
    data_url = f"data:{mime};base64,{base64.b64encode(source.read_bytes()).decode('ascii')}"
    prompts = {
        "future": "Edit this road photograph as a clearly illustrative hypothetical future road damage scenario. Keep the same camera angle, road, buildings, vehicles, markings, lighting, and surroundings. Show the visible potholes expanded and nearby asphalt more deteriorated, but do not add text or labels. This is a visual scenario, not a scientific forecast.",
        "repair": "Edit this road photograph to show a realistic municipal asphalt repair over the pothole locations. Preserve the same camera angle, road layout, buildings, vehicles, road markings, lighting, and every surrounding object. Replace only damaged pothole surfaces with smooth repaired asphalt. Do not add text or labels.",
    }
    folder = source.parent
    outputs = {}
    for name, prompt in prompts.items():
        payload = {"model": "gpt-6-astra", "input": [{"role": "user", "content": [
            {"type": "input_text", "text": prompt},
            {"type": "input_image", "image_url": data_url, "detail": "high"},
        ]}], "tools": [{"type": "image_generation", "model": POTHOLE_IMAGE_MODEL, "action": "edit", "size": "auto", "quality": "medium"}]}
        request = Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode("utf-8"),
                          headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=180) as response:
                body = json.loads(response.read())
            encoded = next((part.get("result") for part in body.get("output", []) if part.get("type") == "image_generation_call" and part.get("result")), None)
            if not encoded:
                raise ImageGenerationError("The image provider returned no generated image.")
            path = folder / f"{source.stem.rsplit('-original', 1)[0]}-{name}.png"
            path.write_bytes(base64.b64decode(encoded))
            outputs[name] = f"/uploads/pothole-analyses/{path.name}"
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise ImageGenerationError(f"Image generation provider returned HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, ValueError, KeyError) as exc:
            raise ImageGenerationError(f"Image generation failed: {exc}") from exc
    return outputs


def analyze_image(data: bytes, content_type: str, filename: str, marker_width_cm: float | None,
                  marker_width_px: float | None, latitude: float | None, longitude: float | None):
    if content_type not in ALLOWED:
        raise ValueError("Upload a JPG, JPEG, or PNG image.")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("The image must be smaller than 12 MB.")
    try:
        image = ImageOps.exif_transpose(Image.open(__import__("io").BytesIO(data))).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise ValueError("The uploaded file is not a valid image.")
    try:
        model, pothole_ids = _get_model()
        import cv2
        # Ultralytics models are shared for the process lifetime; serialize calls
        # because several web workers may receive uploads simultaneously.
        with _model_lock:
            prediction = model.predict(np.asarray(image), conf=POTHOLE_CONFIDENCE,
                                       classes=pothole_ids, verbose=False)[0]
    except Exception as exc:
        if isinstance(exc, ModelUnavailable):
            raise
        raise ModelUnavailable("YOLO inference failed for this image. Check the configured weights and server logs, then retry.") from exc

    root = UPLOAD_DIR / "pothole-analyses"
    root.mkdir(parents=True, exist_ok=True)
    analysis_id = uuid.uuid4().hex
    original_extension = {"image/png": "png", "image/webp": "webp"}.get(content_type, "jpg")
    original_path = root / f"{analysis_id}-original.{original_extension}"
    detection_path = root / f"{analysis_id}-detection.jpg"
    # Keep the original upload byte-for-byte. The EXIF-corrected RGB image above
    # is used only for inference and annotation.
    original_path.write_bytes(data)
    source_pixels = np.asarray(image)
    annotated = source_pixels.copy()
    detections = []
    scale = marker_width_px / marker_width_cm if marker_width_px and marker_width_cm else None
    boxes = prediction.boxes
    for index, box in enumerate(boxes or [], start=1):
        x1, y1, x2, y2 = [float(x) for x in box.xyxy[0].tolist()]
        confidence = float(box.conf[0])
        mask_points = None
        pixel_area = None
        if prediction.masks is not None and index - 1 < len(prediction.masks.xy):
            polygon = np.asarray(prediction.masks.xy[index - 1], dtype=np.int32)
            if len(polygon) >= 3:
                polygon_mask = np.zeros((image.height, image.width), dtype=np.uint8)
                cv2.fillPoly(polygon_mask, [polygon], 1)
                overlay = np.zeros_like(annotated)
                cv2.fillPoly(overlay, [polygon], (255, 70, 46))
                annotated = cv2.addWeighted(annotated, 1.0, overlay, 0.35, 0)
                pixel_area = float(cv2.countNonZero(polygon_mask))
                mask_points = polygon.tolist()
        elif int(x2 - x1) > 24 and int(y2 - y1) > 24:
            # Detection-only models still get an OpenCV GrabCut boundary estimate
            # inside each detected region; fall back to the box if it fails.
            left, top = max(0, int(x1)), max(0, int(y1))
            right, bottom = min(image.width, int(x2)), min(image.height, int(y2))
            crop = source_pixels[top:bottom, left:right].copy()
            crop_h, crop_w = crop.shape[:2]
            margin_x, margin_y = max(1, int(crop_w * .08)), max(1, int(crop_h * .08))
            if crop_w > margin_x * 2 + 1 and crop_h > margin_y * 2 + 1:
                try:
                    grabcut_mask = np.zeros((crop_h, crop_w), np.uint8)
                    rect = (margin_x, margin_y, crop_w - margin_x * 2, crop_h - margin_y * 2)
                    bg_model, fg_model = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
                    cv2.grabCut(crop, grabcut_mask, rect, bg_model, fg_model, 3, cv2.GC_INIT_WITH_RECT)
                    foreground = np.where((grabcut_mask == cv2.GC_FGD) | (grabcut_mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
                    contours, _ = cv2.findContours(foreground, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    if contours:
                        contour = max(contours, key=cv2.contourArea)
                        component_mask = np.zeros((crop_h, crop_w), dtype=np.uint8)
                        cv2.drawContours(component_mask, [contour], -1, 1, thickness=cv2.FILLED)
                        candidate_area = float(cv2.countNonZero(component_mask))
                        if candidate_area > 0:
                            contour[:, 0, 0] += left
                            contour[:, 0, 1] += top
                            cv2.fillPoly(annotated, [contour], (255, 70, 46))
                            pixel_area = candidate_area
                            mask_points = contour[:, 0, :].tolist()
                except cv2.error:
                    pass
        cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), (255, 70, 46), 3)
        label = f"P{index:02d}  {confidence:.0%}"
        cv2.putText(annotated, label, (int(x1), max(24, int(y1) - 8)), cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 70, 46), 2)
        if mask_points:
            boundary_array = np.asarray(mask_points, dtype=float)
            width_px = float(boundary_array[:, 0].max() - boundary_array[:, 0].min())
            height_px = float(boundary_array[:, 1].max() - boundary_array[:, 1].min())
        else:
            width_px, height_px = abs(x2 - x1), abs(y2 - y1)
        pixel_area = pixel_area if pixel_area is not None else width_px * height_px
        area_cm2 = pixel_area / scale**2 if scale else None
        length_cm, width_cm = (max(width_px, height_px) / scale, min(width_px, height_px) / scale) if scale else (None, None)
        size, severity, severity_basis = classify_measurement(pixel_area, area_cm2)
        bbox_width_px, bbox_height_px = abs(x2 - x1), abs(y2 - y1)
        detections.append({
            "id": f"P{index:02d}", "confidence": confidence,
            "bbox": [round(x1), round(y1), round(x2), round(y2)], "boundary": mask_points,
            "bbox_width_px": round(bbox_width_px, 1), "bbox_height_px": round(bbox_height_px, 1),
            "boundary_method": "YOLO segmentation mask" if prediction.masks is not None and mask_points else "OpenCV GrabCut boundary estimate" if mask_points else "Bounding box approximation",
            "length_px": round(max(width_px, height_px), 1), "width_px": round(min(width_px, height_px), 1),
            "area_px2": round(pixel_area, 1), "length_cm": round(length_cm, 1) if length_cm is not None else None,
            "width_cm": round(width_cm, 1) if width_cm is not None else None,
            "area_cm2": round(area_cm2, 1) if area_cm2 is not None else None,
            "size": size, "severity": severity, "severity_basis": severity_basis, "depth": None,
        })
    Image.fromarray(annotated).save(detection_path, quality=90)
    created = datetime.now(timezone.utc).isoformat()
    return {
        "id": analysis_id, "created_at": created, "image_width": image.width, "image_height": image.height,
        "count": len(detections), "detections": detections,
        "total_area_px2": round(sum(item["area_px2"] for item in detections), 1),
        "total_area_cm2": round(sum(item["area_cm2"] for item in detections), 1) if scale else None,
        "measurement_mode": "calibrated" if scale else "pixels",
        "original_url": f"/uploads/pothole-analyses/{original_path.name}",
        "detection_url": f"/uploads/pothole-analyses/{detection_path.name}",
        "calibration": {"marker_width_cm": marker_width_cm, "marker_width_px": marker_width_px,
                        "px_per_cm": scale, "status": "calibrated from supplied reference" if scale else "pixel measurements; physical dimensions unavailable without a known scale or camera geometry"},
        "location": {"latitude": latitude, "longitude": longitude} if latitude is not None and longitude is not None else None,
        "future_simulation": None, "repair_visualization": None,
        "visualization_status": "Configure an image generation provider to create optional future and repair visualizations. These are not used for detection or measurement.",
        "depth_note": "Not measurable from a single 2D photograph.",
    }
