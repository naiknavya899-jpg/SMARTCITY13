"""Server-side EXIF extraction for preserved, unmodified evidence images."""

from __future__ import annotations

import hashlib
import io
import math
from datetime import datetime, timezone
from typing import Any

from PIL import ExifTags, Image

try:
    from pillow_heif import register_heif_opener

    register_heif_opener(thumbnails=False)
except ImportError:
    # JPEG, PNG, WebP, and TIFF remain supported without the optional HEIF plugin.
    pass


FORMAT_MIME = {
    "JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp",
    "TIFF": "image/tiff", "HEIF": "image/heif", "HEIC": "image/heic",
}


def _json_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")[:500]
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if hasattr(value, "numerator") and hasattr(value, "denominator"):
        try:
            return float(value)
        except (TypeError, ValueError, ZeroDivisionError):
            return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return value
    return str(value)[:500]


def _named_tags(values: dict, names: dict[int, str]) -> dict[str, Any]:
    return {names.get(key, str(key)): _json_value(value) for key, value in values.items()}


def _number(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _coordinate(value: Any, reference: Any, limit: float) -> float | None:
    try:
        degrees, minutes, seconds = (_number(part) for part in value)
        if degrees is None or minutes is None or seconds is None:
            return None
        decimal = degrees + minutes / 60 + seconds / 3600
        ref = str(reference or "").upper()
        if ref in {"S", "W"}:
            decimal = -decimal
        elif ref not in {"N", "E"}:
            return None
        return decimal if -limit <= decimal <= limit else None
    except (TypeError, ValueError):
        return None


def extract_image_metadata(data: bytes) -> dict[str, Any]:
    """Return file facts, hash, status, normalized fields, and named source EXIF values."""
    digest = hashlib.sha256(data).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    result: dict[str, Any] = {
        "file_size_bytes": len(data), "sha256": digest, "processed_sha256": None,
        "mime_type": None, "metadata_extracted_at": now,
        "status": "metadata_unavailable", "exif_available": False,
        "extraction_error": None,
        "gps": {}, "camera": {}, "image": {}, "mobile": {}, "raw": {},
    }
    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = (image.format or "").upper()
            result["mime_type"] = FORMAT_MIME.get(image_format, Image.MIME.get(image_format))
            result["image"] = {
                "format": image_format or None,
                "width": image.width,
                "height": image.height,
                "orientation": None,
                "color_space": image.info.get("colorspace") or image.info.get("color_space"),
            }
            exif = image.getexif()
            if not exif:
                if b"Exif\x00\x00" in data or b"eXIf" in data or image.info.get("exif"):
                    result["status"] = "extraction_error"
                    result["extraction_error"] = "An EXIF block is present but could not be decoded."
                return result

            result["exif_available"] = True
            base = _named_tags(dict(exif.items()), ExifTags.TAGS)
            exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
            exif_values = _named_tags(exif_ifd, ExifTags.TAGS)
            gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
            gps_values = _named_tags(gps_ifd, ExifTags.GPSTAGS)
            interop_tag = int(ExifTags.IFD.Interop)
            interop_ifd = exif.get_ifd(ExifTags.IFD.Interop) if interop_tag in exif_ifd else {}
            interop_values = _named_tags(interop_ifd, ExifTags.TAGS)
            result["raw"] = {"ifd0": base, "exif_ifd": exif_values, "gps_ifd": gps_values, "interop_ifd": interop_values}

            lat_ref, lon_ref = gps_values.get("GPSLatitudeRef"), gps_values.get("GPSLongitudeRef")
            latitude = _coordinate(gps_ifd.get(2), lat_ref, 90)
            longitude = _coordinate(gps_ifd.get(4), lon_ref, 180)
            altitude = _number(gps_ifd.get(6))
            if altitude is not None and gps_values.get("GPSAltitudeRef") == 1:
                altitude = -altitude
            direction = _number(gps_ifd.get(17))
            horizontal_accuracy = _number(gps_ifd.get(31))
            gps_date = gps_values.get("GPSDateStamp")
            gps_time = gps_values.get("GPSTimeStamp")
            gps_timestamp = None
            if gps_date and isinstance(gps_time, list) and len(gps_time) == 3:
                try:
                    hour, minute, second = (_number(part) or 0 for part in gps_time)
                    gps_timestamp = f"{gps_date}T{int(hour):02}:{int(minute):02}:{second:06.3f}Z"
                except (TypeError, ValueError):
                    pass
            result["gps"] = {
                "latitude": latitude, "longitude": longitude, "altitude_m": altitude,
                "direction_degrees": direction, "timestamp_utc": gps_timestamp,
                "latitude_ref": str(lat_ref) if lat_ref is not None else None,
                "longitude_ref": str(lon_ref) if lon_ref is not None else None,
                "coordinate_reference": f"{lat_ref}{lon_ref}" if lat_ref and lon_ref else None,
                "horizontal_accuracy_m": horizontal_accuracy,
                "coordinates_valid": latitude is not None and longitude is not None,
            }
            result["camera"] = {
                "manufacturer": base.get("Make"), "model": base.get("Model"),
                "lens_manufacturer": exif_values.get("LensMake"),
                "lens_model": exif_values.get("LensModel"),
                "focal_length_mm": _number(exif_ifd.get(37386)),
                "aperture_f_number": _number(exif_ifd.get(33437)),
                "iso": _json_value(exif_ifd.get(34855) or exif_ifd.get(34867)),
                "shutter_speed": _json_value(exif_ifd.get(33434)),
                "flash": _json_value(exif_ifd.get(37385)),
            }
            datetime_original = exif_values.get("DateTimeOriginal")
            datetime_digitized = exif_values.get("DateTimeDigitized")
            result["image"].update({
                "datetime": base.get("DateTime"),
                "datetime_original": datetime_original,
                "datetime_digitized": datetime_digitized,
                "datetime_original_timezone": exif_values.get("OffsetTimeOriginal"),
                "datetime_timezone": exif_values.get("OffsetTime"),
                "datetime_digitized_timezone": exif_values.get("OffsetTimeDigitized"),
                "software": base.get("Software"),
                "orientation": _json_value(base.get("Orientation")),
                "color_space": _json_value(exif_ifd.get(40961)) or result["image"].get("color_space"),
                "resolution_x": _json_value(base.get("XResolution")),
                "resolution_y": _json_value(base.get("YResolution")),
                "resolution_unit": _json_value(base.get("ResolutionUnit")),
            })
            result["mobile"] = {
                "device_manufacturer": base.get("Make"), "device_model": base.get("Model"),
                "timezone": result["image"]["datetime_original_timezone"] or result["image"]["datetime_timezone"],
                "embedded_location": result["gps"],
            }
            values = [value for section in (base, exif_values, gps_values) for value in section.values() if value not in (None, "")]
            if latitude is not None and longitude is not None:
                result["status"] = "gps_available"
            elif values:
                result["status"] = "metadata_partially_available"
            else:
                result["status"] = "metadata_unavailable"
    except Exception as exc:
        result["status"] = "extraction_error"
        result["extraction_error"] = f"EXIF metadata could not be fully extracted ({type(exc).__name__})."
    return result
