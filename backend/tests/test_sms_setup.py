import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import config
from app.models import Base, SmsTestLog, User
from app.routes.sms_setup import check_sms_setup, send_one_sms_test
from app.schemas import SmsTestSendRequest
from app.services.sms_setup import is_loopback_address, validate_template_mapping, write_backend_env
from app.services.sms import template_variables_for


DLT = "UrbanEye report {#var#}: {#var#}. View details in the UrbanEye dashboard."
FLOW = "UrbanEye report ##VAR1##: ##VAR2##. View details in the UrbanEye dashboard."


class SmsSetupTests(unittest.TestCase):
    def test_exact_two_variable_dlt_and_flow_mapping_passes(self):
        result = validate_template_mapping(DLT, FLOW)
        self.assertTrue(result["valid"])
        self.assertEqual(result["flow_variables"], ["VAR1", "VAR2"])

    def test_four_variable_template_is_rejected_for_indian_dlt_profile(self):
        result = validate_template_mapping("A {#var#} B {#var#} C {#var#} D {#var#} end", "A ##VAR1## B ##VAR2## C ##VAR3## D ##VAR4## end")
        self.assertFalse(result["valid"])
        self.assertTrue(any("1–2" in error for error in result["errors"]))

    def test_static_text_mismatch_fails(self):
        result = validate_template_mapping(DLT, "UrbanEye case ##VAR1##: ##VAR2##. View details in the UrbanEye dashboard.")
        self.assertFalse(result["valid"])

    def test_backend_env_write_preserves_other_values_and_requires_replace(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as folder:
            env_file = Path(folder) / ".env"
            env_file.write_text("DATABASE_URL=sqlite:///keep.db\n", encoding="utf-8")
            result = write_backend_env({"MSG91_AUTH_KEY": "secret-test-value"}, replace_existing=False, env_path=env_file, environ={})
            text = env_file.read_text(encoding="utf-8")
            self.assertIn("DATABASE_URL=sqlite:///keep.db", text)
            self.assertIn("MSG91_AUTH_KEY='secret-test-value'", text)
            self.assertEqual(result["configured_names"], ["MSG91_AUTH_KEY"])
            with self.assertRaises(FileExistsError):
                write_backend_env({"MSG91_AUTH_KEY": "different-test-value"}, replace_existing=False, env_path=env_file, environ={})

    def test_host_environment_override_is_not_silently_replaced(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as folder:
            env_file = Path(folder) / ".env"
            with self.assertRaises(ValueError):
                write_backend_env({"MSG91_AUTH_KEY": "new"}, replace_existing=True, env_path=env_file, environ={"MSG91_AUTH_KEY": "host-managed"})

    def test_loopback_transport_policy(self):
        self.assertTrue(is_loopback_address("127.0.0.1"))
        self.assertTrue(is_loopback_address("::1"))
        self.assertFalse(is_loopback_address("192.0.2.10"))

    def test_progress_variables_follow_two_variable_mapping_and_cap(self):
        complaint = type("ComplaintStub", (), {"id": 42, "category": "water_leakage"})()
        values = template_variables_for(complaint, "progress_update", "Pipe inspection started, please check at 4:30. Contact 9606051732")
        self.assertEqual(set(values), {"VAR1", "VAR2"})
        self.assertEqual(values["VAR1"], "42")
        self.assertLessEqual(len(values["VAR2"]), 40)
        self.assertNotIn("9606051732", values["VAR2"])

    def test_check_route_is_local_only_and_reports_no_provider_contact(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine)()
        admin = User(name="Admin", email="smsadmin@example.test", password_hash="x", role="admin")
        db.add(admin); db.commit()
        result = check_sms_setup(db, admin)
        self.assertFalse(result["provider_contacted"])
        self.assertIn("auth_key_present", result["checks"])
        self.assertNotIn("auth_key", result)
        db.close(); engine.dispose()

    def test_confirmed_test_sends_once_to_matching_opted_in_account_using_mock(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine)()
        admin = User(name="Admin", email="sender@example.test", password_hash="x", role="admin")
        user = User(name="Test user", email="testreceiver@example.test", password_hash="x", role="citizen", phone_number="9606051732", sms_notifications_enabled=True)
        db.add_all([admin, user]); db.commit()
        with patch.multiple(config,
            SMS_MODE="simulation", MSG91_AUTH_KEY="configured-test-key", MSG91_TEMPLATE_UPDATE="flow-test",
            MSG91_SENDER_ID="URBANEYE", MSG91_DLT_TEMPLATE_ID="dlt-test", MSG91_DLT_APPROVED=True,
            MSG91_DLT_CONTENT=DLT, MSG91_FLOW_CONTENT=FLOW,
        ), patch("app.routes.sms_setup.Msg91Provider.send", return_value="provider-test-id") as send:
            result = send_one_sms_test(SmsTestSendRequest(mobile_number="+91 96060 51732", confirm_send=True, confirm_consent=True), db, admin)
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["phone_masked"], "****1732")
        self.assertEqual(send.call_count, 1)
        self.assertEqual(db.query(SmsTestLog).count(), 1)
        db.close(); engine.dispose()

    def test_test_send_rejects_without_opt_in_and_never_calls_provider(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=engine)
        db = sessionmaker(bind=engine)()
        admin = User(name="Admin", email="sender2@example.test", password_hash="x", role="admin")
        user = User(name="Test user", email="testreceiver2@example.test", password_hash="x", role="citizen", phone_number="9606051732", sms_notifications_enabled=False)
        db.add_all([admin, user]); db.commit()
        with patch("app.routes.sms_setup.Msg91Provider.send", side_effect=AssertionError("must not call provider")):
            with self.assertRaises(HTTPException) as error:
                send_one_sms_test(SmsTestSendRequest(mobile_number="+91 96060 51732", confirm_send=True, confirm_consent=True), db, admin)
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(db.query(SmsTestLog).count(), 0)
        db.close(); engine.dispose()


if __name__ == "__main__":
    unittest.main()
