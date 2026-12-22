import asyncio
import hashlib
import io
import struct
import unittest

from fastapi import HTTPException, UploadFile
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import UPLOAD_DIR
from app.models import Base, Complaint, User
from app.routes.admin import set_water_photo_manual_location
from app.schemas import PhotoManualLocationUpdate
from app.services.complaint_media import save_photo
from app.services.image_metadata import extract_image_metadata


def jpeg_with_gps(include_gps=True):
    image = Image.new("RGB", (64, 48), "navy")
    exif = Image.Exif()
    exif[271] = "Metadata Camera"
    exif[272] = "Model A"
    exif[274] = 1
    if include_gps:
        exif[34853] = {
            1: "S", 2: (12.0, 30.0, 0.0),
            3: "E", 4: (74.0, 48.0, 0.0),
            5: 0, 6: 5.0, 17: 90.0,
            29: "2026:10:28", 31: 4.0,
        }
    output = io.BytesIO()
    image.save(output, "JPEG", exif=exif)
    return output.getvalue()


def upload(data, filename):
    return UploadFile(file=io.BytesIO(data), filename=filename, size=len(data))


class ImageMetadataTests(unittest.TestCase):
    def test_jpeg_with_gps_extracts_validated_coordinates_camera_and_gps_fields(self):
        metadata = extract_image_metadata(jpeg_with_gps())
        self.assertEqual(metadata["status"], "gps_available")
        self.assertAlmostEqual(metadata["gps"]["latitude"], -(12 + 30 / 60))
        self.assertAlmostEqual(metadata["gps"]["longitude"], 74.8)
        self.assertEqual(metadata["gps"]["coordinate_reference"], "SE")
        self.assertEqual(metadata["gps"]["horizontal_accuracy_m"], 4)
        self.assertEqual(metadata["camera"]["manufacturer"], "Metadata Camera")
        self.assertEqual(metadata["camera"]["model"], "Model A")
        self.assertEqual((metadata["image"]["width"], metadata["image"]["height"]), (64, 48))

    def test_jpeg_with_exif_but_without_gps_does_not_invent_coordinates(self):
        metadata = extract_image_metadata(jpeg_with_gps(include_gps=False))
        self.assertEqual(metadata["status"], "metadata_partially_available")
        self.assertTrue(metadata["exif_available"])
        self.assertIsNone(metadata["gps"].get("latitude"))
        self.assertIsNone(metadata["gps"].get("longitude"))

    def test_png_without_exif_reports_unavailable_metadata_and_no_gps(self):
        image = Image.new("RGB", (24, 16), "white")
        output = io.BytesIO(); image.save(output, "PNG")
        metadata = extract_image_metadata(output.getvalue())
        self.assertEqual(metadata["status"], "metadata_unavailable")
        self.assertFalse(metadata["exif_available"])
        self.assertIsNone(metadata["gps"].get("latitude"))
        self.assertIsNone(metadata["gps"].get("longitude"))
        self.assertEqual(metadata["mime_type"], "image/png")

    def test_corrupt_exif_is_distinguished_from_missing_exif(self):
        image = Image.new("RGB", (24, 16), "white")
        output = io.BytesIO(); image.save(output, "JPEG")
        data = output.getvalue()
        payload = b"Exif\x00\x00not-a-valid-tiff-ifd"
        corrupt = data[:2] + b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload + data[2:]
        metadata = extract_image_metadata(corrupt)
        self.assertEqual(metadata["status"], "extraction_error")
        self.assertIn("EXIF block is present", metadata["extraction_error"])
        self.assertIsNone(metadata["gps"].get("latitude"))

    def test_tiff_is_supported_and_original_bytes_are_hashed_without_rewriting(self):
        image = Image.new("RGB", (40, 30), "green")
        output = io.BytesIO(); image.save(output, "TIFF")
        original = output.getvalue()
        saved_name, details = asyncio.run(save_photo(upload(original, "source.tif")))
        try:
            self.assertEqual(details["mime_type"], "image/tiff")
            self.assertEqual(details["sha256"], hashlib.sha256(original).hexdigest())
            self.assertEqual((UPLOAD_DIR / saved_name).read_bytes(), original)
            self.assertIn(details["metadata_status"], {"metadata_unavailable", "metadata_partially_available"})
            self.assertIsNone(details["exif_metadata"]["gps"].get("latitude"))
        finally:
            (UPLOAD_DIR / saved_name).unlink(missing_ok=True)

    def test_manual_photo_location_is_stored_separately_from_report_location(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine)()
        try:
            admin = User(name="Inspector", email="photo-meta-admin@example.test", password_hash="x", role="admin")
            citizen = User(name="Citizen", email="photo-meta-citizen@example.test", password_hash="x", role="citizen")
            db.add_all([admin, citizen]); db.commit(); db.refresh(admin); db.refresh(citizen)
            complaint = Complaint(user_id=citizen.id, title="Water leak", description="Water is pooling near a valve.", category="water_leakage", priority="medium", department="Water", image_path="original.jpg", latitude=12.9, longitude=74.8, address="Reported point")
            db.add(complaint); db.commit(); db.refresh(complaint)
            result = set_water_photo_manual_location(complaint.id, PhotoManualLocationUpdate(latitude=12.91, longitude=74.81), db, admin)
            db.refresh(complaint)
            self.assertEqual(result["source"], "manual")
            self.assertFalse(result["verified"])
            self.assertEqual((complaint.latitude, complaint.longitude), (12.9, 74.8))
            self.assertEqual((complaint.photo_manual_latitude, complaint.photo_manual_longitude), (12.91, 74.81))
        finally:
            db.close(); engine.dispose()


if __name__ == "__main__":
    unittest.main()
