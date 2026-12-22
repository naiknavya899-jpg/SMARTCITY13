import asyncio
import csv
import json
from io import StringIO
import unittest
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import create_access_token
from app.config import UPLOAD_DIR
from app.database import get_db
from app.models import Base, Complaint, User
from app.routes.admin import download_water_photo_metadata, export_water_inspection_csv, export_water_inspection_geojson
from app.routes.media import router


class SecureMediaTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=self.engine)
        self.factory = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.factory()
        self.owner = User(name="Owner", email="media-owner@example.test", password_hash="x", role="citizen")
        self.other = User(name="Other", email="media-other@example.test", password_hash="x", role="citizen")
        self.admin = User(name="Admin", email="media-admin@example.test", password_hash="x", role="admin")
        self.db.add_all([self.owner, self.other, self.admin]); self.db.commit()
        self.db.refresh(self.owner); self.db.refresh(self.other); self.db.refresh(self.admin)
        self.filename = f"secure-test-{uuid4().hex}.jpg"
        self.contents = b"original-photo-bytes\x00\xff"
        (UPLOAD_DIR / self.filename).write_bytes(self.contents)
        self.complaint = Complaint(user_id=self.owner.id, title="Leak report", description="Water on road", category="water_leakage", priority="medium", department="Water", image_path=self.filename, latitude=12.0, longitude=77.0)
        self.db.add(self.complaint); self.db.commit()
        self.app = FastAPI(); self.app.include_router(router)

        def override_db():
            yield self.db

        self.app.dependency_overrides[get_db] = override_db

    def tearDown(self):
        (UPLOAD_DIR / self.filename).unlink(missing_ok=True)
        self.db.close(); self.engine.dispose()

    async def _request(self, path=None, user=None):
        query = urlencode({"path": self.filename if path is None else path})
        headers = []
        if user:
            token = create_access_token({"sub": str(user.id)})
            headers.append((b"authorization", f"Bearer {token}".encode()))
        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1", "method": "GET", "scheme": "http",
            "path": "/api/media/file", "raw_path": b"/api/media/file",
            "query_string": query.encode(), "root_path": "", "headers": headers,
            "client": ("test", 1234), "server": ("test", 80),
        }
        messages = []
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(message):
            messages.append(message)
        await self.app(scope, receive, send)
        start = next(item for item in messages if item["type"] == "http.response.start")
        body = b"".join(item.get("body", b"") for item in messages if item["type"] == "http.response.body")
        return start["status"], dict(start["headers"]), body

    def test_unauthenticated_request_is_rejected(self):
        status, _, _ = asyncio.run(self._request())
        self.assertEqual(status, 401)

    def test_application_does_not_mount_public_uploads(self):
        from app.main import app
        self.assertFalse(any(getattr(route, "path", None) == "/uploads" for route in app.routes))

    def test_report_owner_and_admin_can_read_exact_original_bytes(self):
        for user in (self.owner, self.admin):
            with self.subTest(role=user.role):
                status, headers, body = asyncio.run(self._request(user=user))
                self.assertEqual(status, 200)
                self.assertEqual(body, self.contents)
                self.assertEqual(headers[b"cache-control"], b"private, no-store")
                self.assertEqual(headers[b"x-content-type-options"], b"nosniff")

    def test_other_citizen_cannot_access_report_image(self):
        status, _, _ = asyncio.run(self._request(user=self.other))
        self.assertEqual(status, 404)

    def test_invalid_and_traversal_paths_are_not_served(self):
        for path in ("../outside.jpg", "..\\outside.jpg", "missing.jpg", str(Path(UPLOAD_DIR.parent) / self.filename)):
            with self.subTest(path=path):
                status, _, _ = asyncio.run(self._request(path=path, user=self.admin))
                self.assertEqual(status, 404)

    def test_water_metadata_csv_and_geojson_exports_still_work(self):
        async def collect(response):
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk.encode() if isinstance(chunk, str) else chunk)
            return b"".join(chunks)

        metadata = asyncio.run(collect(download_water_photo_metadata(self.complaint.id, self.db, self.admin)))
        self.assertEqual(json.loads(metadata)["complaint_id"], self.complaint.id)
        csv_bytes = asyncio.run(collect(export_water_inspection_csv(self.complaint.id, self.db, self.admin)))
        rows = list(csv.DictReader(StringIO(csv_bytes.decode("utf-8-sig"))))
        self.assertTrue(any(row["record_type"] == "report_location" for row in rows))
        geojson = asyncio.run(collect(export_water_inspection_geojson(self.complaint.id, self.db, self.admin)))
        parsed = json.loads(geojson)
        self.assertEqual(parsed["type"], "FeatureCollection")
        self.assertTrue(parsed["features"])


if __name__ == "__main__":
    unittest.main()
