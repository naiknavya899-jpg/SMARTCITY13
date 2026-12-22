import asyncio
import io
import struct
import hashlib
import json
import unittest
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_admin_user
from app.config import UPLOAD_DIR
from app.models import Base, Complaint, ComplaintEvidence, NotificationOutbox, PotholeAnalysis, StatusHistory, User
from app.routes import admin, complaints
from app.schemas import ComplaintUpdate, GeospatialComparisonRequest, WasteVerificationUpdate


def make_test_mp4():
    def atom(kind, payload):
        return struct.pack(">I4s", len(payload) + 8, kind) + payload
    movie_header = bytearray(20)
    struct.pack_into(">I", movie_header, 12, 1000)
    struct.pack_into(">I", movie_header, 16, 5000)
    track_header = bytearray(84)
    struct.pack_into(">I", track_header, 76, 1280 << 16)
    struct.pack_into(">I", track_header, 80, 720 << 16)
    handler = bytearray(12)
    handler[8:12] = b"vide"
    track = atom(b"trak", atom(b"tkhd", bytes(track_header)) + atom(b"mdia", atom(b"hdlr", bytes(handler))))
    movie = atom(b"moov", atom(b"mvhd", bytes(movie_header)) + track)
    return atom(b"ftyp", b"isom\x00\x00\x00\x00isomiso2") + movie + atom(b"mdat", b"test video content")


class ComplaintFlowTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        Base.metadata.create_all(bind=engine)
        self.engine = engine
        self.db = self.session_factory()
        self.saved_media = []
        self.citizen = User(name="Citizen", email="citizen@example.test", password_hash="unused", role="citizen")
        self.other_citizen = User(name="Other", email="other@example.test", password_hash="unused", role="citizen")
        self.admin_user = User(name="Admin", email="admin@example.test", password_hash="unused", role="admin")
        self.db.add_all([self.citizen, self.other_citizen, self.admin_user])
        self.db.commit()
        self.db.refresh(self.citizen)
        self.db.refresh(self.other_citizen)
        self.db.refresh(self.admin_user)

    def tearDown(self):
        for filename in self.saved_media:
            (UPLOAD_DIR / filename).unlink(missing_ok=True)
        self.db.close()
        self.engine.dispose()

    def test_submission_and_real_status_changes_create_deduplicated_events(self):
        with self.assertRaises(HTTPException) as invalid_location:
            asyncio.run(complaints.create_complaint(
                title="Road pothole",
                description="A large pothole is blocking the road near the school",
                latitude=float("nan"),
                longitude=75.3,
                address=None,
                image=None,
                video=None,
                db=self.db,
                current_user=self.citizen,
            ))
        self.assertEqual(invalid_location.exception.status_code, 422)
        with self.assertRaises(HTTPException) as missing_address:
            asyncio.run(complaints.create_complaint(
                title="Road pothole", description="A large pothole is blocking the road near the school",
                latitude=12.9, longitude=75.3, address=None, image=None, video=None,
                db=self.db, current_user=self.citizen,
            ))
        self.assertEqual(missing_address.exception.detail["code"], "address_required")
        with self.assertRaises(HTTPException) as missing_photo:
            asyncio.run(complaints.create_complaint(
                title="Road pothole",
                description="A large pothole is blocking the road near the school",
                latitude=12.9,
                longitude=75.3,
                address="Main Street near school",
                image=None,
                video=None,
                db=self.db,
                current_user=self.citizen,
            ))
        self.assertEqual(missing_photo.exception.status_code, 422)
        self.assertEqual(missing_photo.exception.detail["code"], "photo_required")

        photo_data = io.BytesIO()
        Image.new("RGB", (640, 480), "blue").save(photo_data, format="PNG")
        photo_bytes = photo_data.getvalue()
        with self.assertRaises(HTTPException) as missing_video:
            asyncio.run(complaints.create_complaint(
                title="Road pothole", description="A large pothole is blocking the road near the school",
                latitude=12.9, longitude=75.3, address="Main Street near school",
                image=UploadFile(file=io.BytesIO(photo_bytes), filename="road.png", size=len(photo_bytes)),
                video=None, db=self.db, current_user=self.citizen,
            ))
        self.assertEqual(missing_video.exception.detail["code"], "video_required")
        with patch("app.routes.complaints.analyze_complaint", return_value={
            "category": "pothole",
            "priority": "medium",
            "department": "Roads & Infrastructure",
            "confidence": 0.8,
        }):
            created = asyncio.run(complaints.create_complaint(
                title="Road pothole",
                description="A large pothole is blocking the road near the school",
                latitude=12.9,
                longitude=75.3,
                address="Main Street near school",
                image=UploadFile(file=io.BytesIO(photo_bytes), filename="road.png", size=len(photo_bytes)),
                video=UploadFile(file=io.BytesIO(make_test_mp4()), filename="road.mp4"),
                db=self.db,
                current_user=self.citizen,
            ))
        self.saved_media.append(created.image_path)
        self.saved_media.append(created.video_path)

        self.assertEqual(created.status, "pending")
        self.assertEqual(created.user_id, self.citizen.id)
        self.assertFalse(hasattr(created, "admin_notes"))
        complaint = self.db.get(Complaint, created.id)
        complaint.admin_notes = "Existing private note is preserved"
        self.db.commit()

        admin.update_complaint(
            created.id, ComplaintUpdate(status="in_progress"), self.db, self.admin_user
        )
        admin.update_complaint(
            created.id, ComplaintUpdate(status="in_progress"), self.db, self.admin_user
        )
        admin.update_complaint(
            created.id, ComplaintUpdate(status="pending"), self.db, self.admin_user
        )
        admin.update_complaint(
            created.id, ComplaintUpdate(status="in_progress"), self.db, self.admin_user
        )
        admin.update_complaint(
            created.id, ComplaintUpdate(status="resolved"), self.db, self.admin_user
        )
        admin.update_complaint(
            created.id, ComplaintUpdate(status="resolved"), self.db, self.admin_user
        )

        self.db.expire_all()
        stored = self.db.get(Complaint, created.id)
        self.assertEqual(stored.status, "resolved")
        self.assertEqual(stored.admin_notes, "Existing private note is preserved")
        self.assertEqual(self.db.query(NotificationOutbox).count(), 5)
        public_view = complaints.get_my_complaints(self.db, self.citizen)[0]
        self.assertEqual(public_view.status, "resolved")
        self.assertFalse(hasattr(public_view, "admin_notes"))
        self.assertTrue(all(not hasattr(item, "note") for item in public_view.status_history))

    def test_pothole_analysis_is_attached_only_to_the_same_uploaded_photo(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (640, 480), "gray").save(image_buffer, format="PNG")
        image_bytes = image_buffer.getvalue()
        result = {
            "id": "preview-1", "created_at": "2026-11-02T00:00:00+00:00", "count": 1,
            "detections": [{"id": "P01", "confidence": 0.93, "area_px2": 900, "area_cm2": 125,
                            "length_px": 40, "width_px": 30, "length_cm": 8, "width_cm": 6,
                            "size": "Medium", "severity": "High", "depth": None}],
            "calibration": {"status": "calibrated"},
            "location": {"latitude": 12.9, "longitude": 75.3},
        }
        analysis = PotholeAnalysis(
            user_id=self.citizen.id, original_path="/uploads/pothole-analyses/source.png",
            detection_path="/uploads/pothole-analyses/detection.jpg", result_json=json.dumps(result),
            image_sha256=hashlib.sha256(image_bytes).hexdigest(), latitude=12.9, longitude=75.3,
        )
        self.db.add(analysis)
        self.db.commit()
        self.db.refresh(analysis)
        with patch("app.routes.complaints.analyze_complaint", return_value={
            "category": "other", "priority": "low", "department": "General Municipal Office", "confidence": 0.8,
        }):
            created = asyncio.run(complaints.create_complaint(
                title="Road pothole", description="A damaged pothole on Main Street needs repair",
                latitude=12.9, longitude=75.3, address="Main Street",
                category="pothole", pothole_analysis_id=analysis.id,
                image=UploadFile(file=io.BytesIO(image_bytes), filename="road.png", size=len(image_bytes)),
                video=UploadFile(file=io.BytesIO(make_test_mp4()), filename="road.mp4"),
                db=self.db, current_user=self.citizen,
            ))
        self.saved_media.extend([created.image_path, created.video_path])
        self.assertEqual(created.pothole_analysis_id, analysis.id)
        self.assertEqual(created.pothole_result["detections"][0]["id"], "P01")
        self.assertEqual(created.pothole_detection_path, "pothole-analyses/detection.jpg")
        self.assertEqual(created.priority, "high")
        self.assertEqual(self.db.get(PotholeAnalysis, analysis.id).complaint_id, created.id)

    def test_admin_notes_and_assignments_are_private_to_admin(self):
        record = Complaint(
            user_id=self.citizen.id,
            title="Leaking pipe",
            description="Water is surfacing beside the road",
            category="water_leakage",
            department="Water",
            latitude=12.9,
            longitude=75.3,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)

        response = admin.update_complaint(
            record.id,
            ComplaintUpdate(admin_notes="Inspect the meter chamber", assigned_team="North Zone Crew"),
            self.db,
            self.admin_user,
        )
        self.assertEqual(response.admin_notes, "Inspect the meter chamber")
        self.assertEqual(response.assigned_team, "North Zone Crew")
        sms_rows = self.db.query(NotificationOutbox).filter_by(complaint_id=record.id).all()
        self.assertEqual(len(sms_rows), 1)
        self.assertNotIn("Inspect the meter chamber", sms_rows[0].message_text)
        self.assertIn("North Zone Crew", sms_rows[0].message_text)
        self.assertTrue(any(item.note and "Team assigned by Admin" in item.note for item in response.status_history))
        self.assertTrue(any(item.note and "Inspect the meter chamber" in item.note for item in response.status_history))
        public = complaints.get_complaint(record.id, self.db, self.citizen)
        self.assertFalse(hasattr(public, "admin_notes"))
        self.assertFalse(hasattr(public, "assigned_team"))
        self.assertTrue(all(not hasattr(item, "note") for item in public.status_history))
        public = complaints.get_complaint(record.id, self.citizen, self.db) if False else None

    def test_admin_report_details_load_exact_id_and_mask_submitter_phone(self):
        self.citizen.phone_number = "+91 96060 51732"
        first = Complaint(user_id=self.citizen.id, title="First report", description="First detail", category="other", department="General", latitude=12.9, longitude=75.3)
        second = Complaint(user_id=self.citizen.id, title="Second report", description="Second detail", category="other", department="General", latitude=13.0, longitude=75.4)
        self.db.add_all([first, second]); self.db.commit()
        response = admin.get_admin_complaint(second.id, self.db, self.admin_user)
        self.assertEqual(response.id, second.id)
        self.assertEqual(response.title, "Second report")
        self.assertEqual(response.submitter_phone_masked, "****1732")
        self.assertNotIn("9606051732", response.model_dump_json())
        with self.assertRaises(HTTPException) as missing:
            admin.get_admin_complaint(999999, self.db, self.admin_user)
        self.assertEqual(missing.exception.status_code, 404)

    def test_priority_change_is_audited_and_queues_its_own_sms_event(self):
        report = Complaint(user_id=self.citizen.id, title="Blocked drain", description="Drain is blocked", category="garbage", department="Sanitation", latitude=12.9, longitude=75.3)
        self.db.add(report); self.db.commit(); self.db.refresh(report)
        admin.update_complaint(report.id, ComplaintUpdate(priority="high", admin_notes="Internal review note"), self.db, self.admin_user)
        history = self.db.query(StatusHistory).filter_by(complaint_id=report.id).one()
        notification = self.db.query(NotificationOutbox).filter_by(complaint_id=report.id).one()
        self.assertEqual(history.event_type, "priority_changed")
        self.assertEqual(notification.event_type, "priority_updated")
        self.assertNotIn("Internal review note", notification.message_text)

    def test_available_satellite_comparison_is_audited_for_the_selected_report(self):
        report = Complaint(user_id=self.citizen.id, title="Creek observation", description="Reported change near creek", category="other", department="Environment", latitude=12.9, longitude=75.3)
        self.db.add(report); self.db.commit(); self.db.refresh(report)
        payload = GeospatialComparisonRequest(report_id=report.id, lat=12.9, lon=75.3, radius_m=2500, before_start="2024-01-01", before_end="2024-03-31", after_start="2025-01-01", after_end="2025-03-31")
        with patch("app.routes.admin.get_satellite_change_comparison", return_value={"available": True, "dataset": "Sentinel-2"}) as compare:
            admin.gee_change_detection(payload, self.db, self.admin_user)
            self.assertEqual(compare.call_count, 1)
            history = self.db.query(StatusHistory).filter_by(complaint_id=report.id, event_type="satellite_analysis_performed").one()
            self.assertIn("Sentinel-2", history.note)
            wrong_location = payload.model_copy(update={"lat": 13.1})
            with self.assertRaises(HTTPException) as mismatch:
                admin.gee_change_detection(wrong_location, self.db, self.admin_user)
            self.assertEqual(mismatch.exception.status_code, 422)
            self.assertEqual(compare.call_count, 1)

    def test_waste_verification_requires_inspection_photo_and_deduplicates(self):
        report = Complaint(user_id=self.citizen.id, title="Illegal waste dump", description="A pile of waste near the creek", category="garbage", department="Sanitation", latitude=12.9, longitude=75.3)
        self.db.add(report); self.db.commit(); self.db.refresh(report)
        with self.assertRaises(HTTPException) as no_photo:
            admin.record_waste_verification(report.id, WasteVerificationUpdate(stage="inspection_completed", findings="Waste seen at the reported site."), self.db, self.admin_user)
        self.assertEqual(no_photo.exception.status_code, 422)

        image_buffer = io.BytesIO()
        Image.new("RGB", (640, 480), "gray").save(image_buffer, format="JPEG")
        uploaded = asyncio.run(admin.upload_admin_investigation_evidence(
            report.id,
            UploadFile(file=io.BytesIO(image_buffer.getvalue()), filename="inspection.jpg", size=len(image_buffer.getvalue())),
            "Field inspection photograph",
            self.db,
            self.admin_user,
        ))
        self.saved_media.extend(item.file_path for item in uploaded.evidence_items)
        self.assertEqual(uploaded.evidence_items[0].uploader_role, "admin")
        admin.record_waste_verification(report.id, WasteVerificationUpdate(stage="inspection_completed", findings="Inspected the site and photographed the observed waste."), self.db, self.admin_user)
        admin.record_waste_verification(report.id, WasteVerificationUpdate(stage="illegal_dumping_confirmed", findings="Confirmed after reviewing the field inspection photograph."), self.db, self.admin_user)
        duplicate = admin.record_waste_verification(report.id, WasteVerificationUpdate(stage="illegal_dumping_confirmed", findings="Confirmed after reviewing the field inspection photograph."), self.db, self.admin_user)
        self.assertFalse(duplicate["recorded"])
        self.assertEqual(self.db.query(StatusHistory).filter_by(complaint_id=report.id, event_type="waste_verification").count(), 2)
        self.assertEqual(self.db.query(NotificationOutbox).filter_by(complaint_id=report.id).count(), 3)

    def test_streetlight_verification_actions_persist_status_and_admin_audit(self):
        record = Complaint(
            user_id=self.citizen.id,
            title="Streetlight not working",
            description="The streetlight remains dark after sunset near the crossing.",
            category="streetlight",
            department="Electrical & Lighting",
            latitude=12.9,
            longitude=75.3,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)

        actions = [
            (ComplaintUpdate(verification_action="confirm_fault", status="confirmed_fault", event_note="Reviewed photo; fault needs municipal confirmation."), "confirmed_fault", "fault_confirmed"),
            (ComplaintUpdate(verification_action="request_inspection", status="field_inspection_required", assigned_team="Existing Electrical Team", event_note="Inspect the fixture and wiring."), "field_inspection_required", "inspection_requested"),
            (ComplaintUpdate(verification_action="request_evidence", status="more_evidence_required", event_note="Please provide a wider view of the fixture."), "more_evidence_required", "more_evidence_requested"),
            (ComplaintUpdate(verification_action="metadata_checked", event_note="Capture metadata reviewed."), "more_evidence_required", "metadata_checked"),
            (ComplaintUpdate(verification_action="visual_assessment", event_note="Inconclusive: fixture is not visible clearly."), "more_evidence_required", "visual_assessment"),
            (ComplaintUpdate(verification_action="reject", status="rejected", event_note="Duplicate report confirmed by existing record."), "rejected", "report_rejected"),
            (ComplaintUpdate(verification_action="mark_resolved", status="resolved", event_note="Repair evidence reviewed."), "resolved", "issue_resolved"),
        ]
        for payload, expected_status, expected_event in actions:
            response = admin.update_complaint(record.id, payload, self.db, self.admin_user)
            self.assertEqual(response.status, expected_status)
            event = response.status_history[-1]
            self.assertEqual(event.event_type, expected_event)
            self.assertEqual(event.actor_user_id, self.admin_user.id)
            self.assertEqual(event.actor_name, self.admin_user.name)
            self.assertTrue(event.note)

        self.db.expire_all()
        stored = self.db.get(Complaint, record.id)
        self.assertEqual(stored.status, "resolved")
        self.assertEqual(stored.assigned_team, "Existing Electrical Team")
        self.assertGreaterEqual(len(stored.status_history), len(actions))
    def test_invalid_status_and_cross_user_access_are_rejected(self):
        other_record = Complaint(
            user_id=self.other_citizen.id,
            title="Other issue",
            description="A private complaint belonging to another account",
            category="other",
            department="General Municipal Office",
            latitude=1,
            longitude=1,
        )
        self.db.add(other_record)
        self.db.commit()
        self.db.refresh(other_record)

        self.assertEqual(ComplaintUpdate.model_validate({"status": "rejected", "admin_notes": "Duplicate report"}).status, "rejected")
        with self.assertRaises(ValidationError):
            ComplaintUpdate.model_validate({"status": "rejected"})
        with self.assertRaises(ValidationError):
            ComplaintUpdate.model_validate({"priority": "urgent"})
        with self.assertRaises(HTTPException) as access_error:
            complaints.get_complaint(other_record.id, self.db, self.citizen)
        self.assertEqual(access_error.exception.status_code, 403)
        with self.assertRaises(HTTPException) as role_error:
            get_admin_user(self.citizen)
        self.assertEqual(role_error.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()





