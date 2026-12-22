"""Small additive SQLite-compatible schema upgrades for existing installations."""

from sqlalchemy import inspect, text


COMPLAINT_MEDIA_COLUMNS = {
    "image_width": "INTEGER",
    "image_height": "INTEGER",
    "video_path": "VARCHAR(500)",
    "video_width": "INTEGER",
    "video_height": "INTEGER",
    "video_duration_seconds": "FLOAT",
}


def ensure_complaint_media_columns(engine) -> None:
    existing = {column["name"] for column in inspect(engine).get_columns("complaints")}
    with engine.begin() as connection:
        for name, sql_type in COMPLAINT_MEDIA_COLUMNS.items():
            if name not in existing:
                connection.execute(text(f"ALTER TABLE complaints ADD COLUMN {name} {sql_type}"))


def ensure_photo_metadata_columns(engine) -> None:
    additions = {
        "complaints": {
            "photo_processed_sha256": "VARCHAR(64)", "photo_file_size_bytes": "INTEGER",
            "photo_original_filename": "VARCHAR(255)",
            "photo_mime_type": "VARCHAR(100)", "photo_metadata": "JSON",
            "photo_metadata_status": "VARCHAR(40)", "photo_metadata_error": "TEXT",
            "photo_metadata_extracted_at": "DATETIME", "photo_uploaded_at": "DATETIME",
            "photo_manual_latitude": "FLOAT", "photo_manual_longitude": "FLOAT",
        },
        "complaint_evidence": {
            "file_size_bytes": "INTEGER", "mime_type": "VARCHAR(100)",
            "sha256": "VARCHAR(64)", "processed_sha256": "VARCHAR(64)",
            "metadata_json": "JSON", "metadata_status": "VARCHAR(40)",
            "metadata_error": "TEXT", "metadata_extracted_at": "DATETIME",
            "manual_latitude": "FLOAT", "manual_longitude": "FLOAT",
        },
    }
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table, columns in additions.items():
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, sql_type in columns.items():
                if name not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"))


def ensure_water_leak_verification_columns(engine) -> None:
    existing = {column["name"] for column in inspect(engine).get_columns("water_leak_verifications")}
    columns = {
        "infrastructure_supports_location": "BOOLEAN",
        "infrastructure_notes": "TEXT",
        "inspection_gps_latitude": "FLOAT",
        "inspection_gps_longitude": "FLOAT",
        "visible_water_accumulation": "BOOLEAN",
        "nearby_pipe_observations": "TEXT",
        "inspection_notes": "TEXT",
        "inspector_remarks": "TEXT",
        "acoustic_test_date": "DATETIME",
        "acoustic_technician_name": "VARCHAR(120)",
        "acoustic_equipment_used": "VARCHAR(300)",
        "acoustic_test_location": "VARCHAR(300)",
        "acoustic_test_result": "VARCHAR(30)",
        "acoustic_measured_readings": "VARCHAR(300)",
        "acoustic_units": "VARCHAR(80)",
        "acoustic_evidence_path": "VARCHAR(500)",
        "acoustic_remarks": "TEXT",
        "pressure_test_date": "DATETIME",
        "pressure_technician_name": "VARCHAR(120)",
        "pressure_test_duration": "VARCHAR(80)",
        "initial_pressure": "FLOAT",
        "initial_pressure_unit": "VARCHAR(30)",
        "final_pressure": "FLOAT",
        "final_pressure_unit": "VARCHAR(30)",
        "pressure_drop": "FLOAT",
        "pressure_test_result": "VARCHAR(30)",
        "pressure_report_path": "VARCHAR(500)",
        "pressure_remarks": "TEXT",
        "final_decision": "VARCHAR(80)",
        "final_decision_explanation": "TEXT",
    }
    with engine.begin() as connection:
        for name, sql_type in columns.items():
            if name not in existing:
                connection.execute(text(f"ALTER TABLE water_leak_verifications ADD COLUMN {name} {sql_type}"))


def ensure_utility_infrastructure_columns(engine) -> None:
    existing = {column["name"] for column in inspect(engine).get_columns("utility_infrastructure")}
    with engine.begin() as connection:
        if "active" not in existing:
            connection.execute(text("ALTER TABLE utility_infrastructure ADD COLUMN active BOOLEAN NOT NULL DEFAULT 1"))
        if "crs" not in existing:
            connection.execute(text("ALTER TABLE utility_infrastructure ADD COLUMN crs VARCHAR(40) NOT NULL DEFAULT 'UNVERIFIED'"))
        connection.execute(text("UPDATE utility_infrastructure SET active = 0 WHERE crs = 'UNVERIFIED'"))


def ensure_notification_columns(engine) -> None:
    existing = {column["name"] for column in inspect(engine).get_columns("notification_outbox")}
    columns = {
        "message_text": "TEXT",
        "template_key": "VARCHAR(50)",
        "template_variables": "JSON",
        "recipient_phone_masked": "VARCHAR(24)",
        "provider_response": "VARCHAR(200)",
        "processed_at": "DATETIME",
        "sent_at": "DATETIME",
    }
    with engine.begin() as connection:
        for name, sql_type in columns.items():
            if name not in existing:
                connection.execute(text(f"ALTER TABLE notification_outbox ADD COLUMN {name} {sql_type}"))

