import unittest
import asyncio
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, Complaint, ComplaintEvidence, PotholeFieldAssessment, UtilityInfrastructure, User, WasteSiteBoundary, WaterLeakVerification
from app.routes.admin import add_pothole_assessment, add_waste_boundary, add_water_verification, download_admin_report_pdf, import_utility_infrastructure, nearby_utility_infrastructure, set_utility_infrastructure_active, validate_utility_infrastructure
from app.schemas import PotholeFieldAssessmentCreate, UtilityInfrastructureCreate, WasteSiteBoundaryCreate, WaterLeakVerificationCreate
from app.migrations import ensure_utility_infrastructure_columns


class FieldAssessmentAndGisTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.admin = User(name="Road Inspector", email="inspector@example.test", password_hash="x", role="admin")
        self.user = User(name="Citizen", email="citizen@example.test", password_hash="x", role="citizen")
        self.db.add_all([self.admin, self.user]); self.db.commit()
        self.db.refresh(self.admin); self.db.refresh(self.user)
        self.report = Complaint(user_id=self.user.id, title="Pothole on Main Road", description="Road damage reported beside the bus stop", category="pothole", priority="high", status="pending", department="Roads", latitude=12.9, longitude=74.8)
        self.db.add(self.report); self.db.commit(); self.db.refresh(self.report)

    def tearDown(self):
        self.db.close(); self.engine.dispose()

    def test_physical_assessment_is_stored_as_inspector_record_not_ai_value(self):
        payload = PotholeFieldAssessmentCreate(length_cm=80, width_cm=45, depth_cm=7, measurement_method="depth_gauge", severity="high", repair_status="scheduled", inspector_name="  Inspector A  ", findings="  Measured at site; crew scheduled.  ")
        result = add_pothole_assessment(self.report.id, payload, self.db, self.admin)
        stored = self.db.query(PotholeFieldAssessment).one()
        self.assertEqual(result["depth_cm"], 7)
        self.assertEqual(stored.inspector_name, "Inspector A")
        self.assertEqual(stored.findings, "Measured at site; crew scheduled.")

    def test_empty_field_measurement_is_rejected(self):
        with self.assertRaises(ValueError):
            PotholeFieldAssessmentCreate(measurement_method="other", repair_status="unassessed", inspector_name="Inspector A", findings="No physical measurement entered")

    def test_utility_geojson_is_persisted_and_invalid_coordinates_rejected(self):
        payload = UtilityInfrastructureCreate(name="Water mains", source="Municipal GIS export", crs_confirmed=True, geojson={"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"asset": "pipe"}, "geometry": {"type": "LineString", "coordinates": [[74.8, 12.9], [74.81, 12.91]]}}]})
        result = import_utility_infrastructure(payload, self.db, self.admin)
        self.assertEqual(result["geojson"]["features"][0]["geometry"]["type"], "LineString")
        self.assertEqual(self.db.query(UtilityInfrastructure).count(), 1)
        invalid = UtilityInfrastructureCreate(name="Bad GIS", source="Bad coordinate test", crs_confirmed=True, geojson={"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [240, 10]}}]})
        with self.assertRaises(HTTPException) as error:
            import_utility_infrastructure(invalid, self.db, self.admin)
        self.assertEqual(error.exception.status_code, 422)

    def test_nearby_infrastructure_is_returned_as_location_context(self):
        self.report.category = "water_leakage"
        self.db.commit()
        payload = UtilityInfrastructureCreate(name="Water mains", source="Municipal GIS export", crs_confirmed=True, geojson={"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"asset_id": "M-10", "asset_type": "pipeline"}, "geometry": {"type": "LineString", "coordinates": [[74.799, 12.9], [74.801, 12.9]]}}]})
        import_utility_infrastructure(payload, self.db, self.admin)
        result = nearby_utility_infrastructure(self.report.id, 1000, self.db, self.admin)
        self.assertTrue(result["available"])
        self.assertEqual(result["features"][0]["properties"]["asset_id"], "M-10")
        self.assertLess(result["features"][0]["distance_meters"], 1)
        self.assertIn("does not verify a leak", result["interpretation"])
        self.assertEqual(result["features"][0]["asset_category"], "pipeline")

    def test_utility_import_requires_confirmed_wgs84_and_rejects_duplicates(self):
        valid_feature = {"type": "Feature", "properties": {"asset_type": "valve"}, "geometry": {"type": "Point", "coordinates": [74.8, 12.9]}}
        not_confirmed = UtilityInfrastructureCreate(name="Water valves", source="GIS", geojson={"type": "FeatureCollection", "features": [valid_feature]})
        with self.assertRaises(HTTPException) as confirmation_error:
            validate_utility_infrastructure(not_confirmed, self.admin)
        self.assertEqual(confirmation_error.exception.status_code, 422)
        duplicate = UtilityInfrastructureCreate(name="Water valves", source="GIS", crs_confirmed=True, geojson={"type": "FeatureCollection", "features": [valid_feature, valid_feature]})
        with self.assertRaises(HTTPException) as duplicate_error:
            validate_utility_infrastructure(duplicate, self.admin)
        self.assertIn("Duplicate feature", duplicate_error.exception.detail)

    def test_utility_dataset_can_be_deactivated_without_deleting_source_record(self):
        payload = UtilityInfrastructureCreate(name="Water valves", source="GIS export", crs_confirmed=True, geojson={"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [74.8, 12.9]}}]})
        imported = import_utility_infrastructure(payload, self.db, self.admin)
        result = set_utility_infrastructure_active(imported["id"], {"active": False}, self.db, self.admin)
        stored = self.db.query(UtilityInfrastructure).filter(UtilityInfrastructure.id == imported["id"]).one()
        self.assertFalse(result["active"])
        self.assertFalse(stored.active)
        self.assertEqual(stored.geojson["features"], payload.geojson["features"])

    def test_legacy_utility_migration_preserves_data_and_marks_unknown_crs_inactive(self):
        engine = create_engine("sqlite://")
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE utility_infrastructure (id INTEGER PRIMARY KEY, name VARCHAR(120), source VARCHAR(300), geojson JSON, actor_user_id INTEGER, created_at DATETIME)"))
            connection.execute(text("INSERT INTO utility_infrastructure (id, name, source, geojson, actor_user_id) VALUES (1, 'Legacy network', 'Old import', '{\"type\":\"FeatureCollection\",\"features\":[]}', 1)"))
        ensure_utility_infrastructure_columns(engine)
        columns = {column["name"] for column in inspect(engine).get_columns("utility_infrastructure")}
        with engine.connect() as connection:
            row = connection.execute(text("SELECT name, active, crs FROM utility_infrastructure WHERE id = 1")).one()
        self.assertIn("active", columns)
        self.assertIn("crs", columns)
        self.assertEqual(row.name, "Legacy network")
        self.assertFalse(row.active)
        self.assertEqual(row.crs, "UNVERIFIED")
        engine.dispose()

    def test_confirmation_requires_explicit_decision_explanation(self):
        with self.assertRaises(ValueError):
            WaterLeakVerificationCreate(status="leakage_confirmed", method="acoustic_pressure", findings="Supporting records reviewed", supporting_verification_ids=[1])

    def test_leak_confirmation_is_blocked_without_completed_technical_test(self):
        self.report.category = "water_leakage"
        photo = ComplaintEvidence(complaint_id=self.report.id, submitter_user_id=self.admin.id, file_path="inspection.jpg", original_filename="inspection.jpg", media_type="image")
        self.db.add(photo); self.db.flush()
        field = WaterLeakVerification(complaint_id=self.report.id, status="field_inspection_completed", method="field_inspection", result="Leak observed", findings="Water is accumulating beside the service connection.", inspection_date=datetime(2026, 1, 1), inspector_name="Inspector A", evidence_ids=[photo.id], actor_user_id=self.admin.id, actor_name=self.admin.name)
        self.db.add(field); self.db.commit()
        payload = WaterLeakVerificationCreate(status="leakage_confirmed", method="acoustic_pressure", findings="Satellite pixels suggest surface moisture.", final_decision_explanation="Reviewed all currently available records.", supporting_verification_ids=[field.id])
        with self.assertRaises(HTTPException) as error:
            add_water_verification(self.report.id, payload, self.db, self.admin)
        self.assertEqual(error.exception.status_code, 409)
        self.assertIn("Invalid water-leak status transition", error.exception.detail)

    def test_confirmation_succeeds_with_field_photo_and_documented_passing_acoustic_test(self):
        self.report.category = "water_leakage"
        photo = ComplaintEvidence(complaint_id=self.report.id, submitter_user_id=self.admin.id, file_path="inspection.jpg", original_filename="inspection.jpg", media_type="image")
        self.db.add(photo); self.db.flush()
        field = WaterLeakVerification(complaint_id=self.report.id, status="field_inspection_completed", method="field_inspection", result="Leak observed", findings="Water is accumulating beside the service connection.", inspection_date=datetime(2026, 1, 1), inspector_name="Inspector A", evidence_ids=[photo.id], actor_user_id=self.admin.id, actor_name=self.admin.name)
        self.db.add(field); self.db.flush()
        acoustic = WaterLeakVerification(complaint_id=self.report.id, status="acoustic_test_completed", method="acoustic_test", result="Pass", findings="Acoustic anomaly recorded at the reported service line.", acoustic_test_date=datetime(2026, 1, 2), acoustic_technician_name="Technician A", acoustic_equipment_used="Correlator", acoustic_test_location="Service valve", acoustic_test_result="Pass", acoustic_measured_readings="42", acoustic_units="dB", actor_user_id=self.admin.id, actor_name=self.admin.name)
        self.db.add(acoustic); self.db.commit()
        payload = WaterLeakVerificationCreate(status="leakage_confirmed", method="acoustic_pressure", findings="Field evidence and technical test reviewed.", final_decision_explanation="Inspector's photo and recorded acoustic readings support the leak finding.", supporting_verification_ids=[field.id, acoustic.id])
        result = add_water_verification(self.report.id, payload, self.db, self.admin)
        self.assertEqual(result["status"], "leakage_confirmed")
        self.assertTrue(result["evidence"])
        self.assertEqual(self.db.query(Complaint.status).filter(Complaint.id == self.report.id).scalar(), "confirmed_fault")

    def test_pressure_drop_is_calculated_and_units_must_match(self):
        payload = WaterLeakVerificationCreate(status="pressure_test_completed", method="pressure_test", findings="Pressure test recorded", pressure_test_date=datetime(2026, 1, 1), pressure_test_duration="30 minutes", pressure_test_result="Pass", pressure_technician_name="Technician", initial_pressure=400, initial_pressure_unit="kPa", final_pressure=370, final_pressure_unit="kPa")
        self.assertEqual(payload.pressure_drop, 30)
        with self.assertRaises(ValueError):
            WaterLeakVerificationCreate(status="pressure_test_completed", method="pressure_test", findings="Pressure test recorded", pressure_test_date=datetime(2026, 1, 1), pressure_test_duration="30 minutes", pressure_test_result="Pass", pressure_technician_name="Technician", initial_pressure=400, initial_pressure_unit="kPa", final_pressure=370, final_pressure_unit="bar")

    def test_water_verification_is_included_in_downloadable_report(self):
        self.report.category = "water_leakage"
        entry = WaterLeakVerification(complaint_id=self.report.id, status="pressure_test_completed", method="pressure_test", findings="Test readings recorded", pressure_test_result="Pass", pressure_technician_name="Technician A", pressure_test_duration="30 minutes", initial_pressure=400, initial_pressure_unit="kPa", final_pressure=370, final_pressure_unit="kPa", pressure_drop=30, actor_user_id=self.admin.id, actor_name=self.admin.name)
        self.db.add(entry); self.db.commit()
        response = download_admin_report_pdf(self.report.id, self.db, self.admin)
        async def collect():
            return b"".join([chunk async for chunk in response.body_iterator])
        pdf = asyncio.run(collect())
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertGreater(len(pdf), 1000)

    def test_manual_waste_boundary_calculates_approximate_area_and_perimeter(self):
        self.report.category = "garbage"
        self.db.commit()
        payload = WasteSiteBoundaryCreate(coordinates=[(74.8, 12.9), (74.801, 12.9), (74.801, 12.901), (74.8, 12.901)], notes="Digitized from field inspection imagery")
        result = add_waste_boundary(self.report.id, payload, self.db, self.admin)
        saved = self.db.query(WasteSiteBoundary).one()
        self.assertGreater(result["area_m2"], 1000)
        self.assertGreater(result["perimeter_m"], 300)
        self.assertEqual(saved.method, "manual_map_delineation")
        self.assertEqual(result["boundary_geojson"]["geometry"]["type"], "Polygon")


if __name__ == "__main__":
    unittest.main()
