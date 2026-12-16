import importlib.util
import shutil
import uuid
from pathlib import Path
from uuid import UUID

from sqlalchemy import inspect, text
from sqlmodel import Session, func, select

from app.core.config import settings
from app.models import (
    Camera,
    Collection,
    FileUpload,
    Lens,
    Media,
    MediaCollection,
    Microphone,
    Project,
    ProjectCollection,
    Recorder,
    RecorderMicrophone,
    Sensor,
    User,
)
from app.services import offline_bundle_service


def _load_pin_migration_module():
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "alembic"
        / "versions"
        / "2d4ac1565293_pin_standard_device_uuids.py"
    )
    spec = importlib.util.spec_from_file_location("pin_standard_device_uuids", migration_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_device_catalog_migration_removes_default_columns_and_seeds_catalog(db: Session) -> None:
    inspector = inspect(db.connection())

    assert "is_default" not in {column["name"] for column in inspector.get_columns("recorder_microphone")}
    assert "is_default" not in {column["name"] for column in inspector.get_columns("camera_lens")}
    assert db.exec(select(func.count()).select_from(Recorder)).one() >= 110
    assert db.exec(select(func.count()).select_from(Microphone)).one() >= 92
    assert db.exec(select(func.count()).select_from(RecorderMicrophone)).one() >= 150


def test_device_catalog_registry_uuids_are_valid_unique_and_deterministic() -> None:
    migration = _load_pin_migration_module()

    assert len(migration._PINNED_RECORDERS) == 111
    assert len(migration._PINNED_MICROPHONES) == 93
    assert len(migration._PINNED_CAMERAS) == 1
    assert len(migration._PINNED_LENSES) == 1

    all_uuids: list[UUID] = []
    for table_name, migration_entries in (
        ("recorder", migration._PINNED_RECORDERS),
        ("microphone", migration._PINNED_MICROPHONES),
        ("camera", migration._PINNED_CAMERAS),
        ("lens", migration._PINNED_LENSES),
    ):
        for entry in migration_entries:
            parsed = UUID(entry[0])
            assert parsed.version == 5
            assert migration.generate_catalog_uuid(table_name, str(entry[2])) == parsed
            all_uuids.append(parsed)

    assert len(all_uuids) == 206
    assert len(set(all_uuids)) == 206


def test_seeded_devices_in_test_db_have_pinned_uuids(db: Session) -> None:
    migration = _load_pin_migration_module()

    recorders_by_uuid = {str(r.uuid): r for r in db.exec(select(Recorder)).all()}
    for pinned_uuid, _, name, version, brand in migration._PINNED_RECORDERS:
        row = recorders_by_uuid.get(pinned_uuid)
        assert row is not None, f"Missing pinned recorder {name} ({pinned_uuid})"
        assert (row.name, row.version, row.brand) == (name, version, brand)

    microphones_by_uuid = {str(m.uuid): m for m in db.exec(select(Microphone)).all()}
    for pinned_uuid, _, name, elem, sens, snr in migration._PINNED_MICROPHONES:
        row = microphones_by_uuid.get(pinned_uuid)
        assert row is not None, f"Missing pinned microphone {name} ({pinned_uuid})"
        assert (row.name, row.microphone_element, row.sensitivity, row.signal_to_noise_ratio) == (
            name,
            elem,
            sens,
            snr,
        )

    cameras_by_uuid = {str(c.uuid): c for c in db.exec(select(Camera)).all()}
    for pinned_uuid, _, name, version, brand in migration._PINNED_CAMERAS:
        row = cameras_by_uuid.get(pinned_uuid)
        assert row is not None, f"Missing pinned camera {name} ({pinned_uuid})"
        assert (row.name, row.version, row.brand) == (name, version, brand)

    lenses_by_uuid = {str(l.uuid): l for l in db.exec(select(Lens)).all()}
    for pinned_uuid, _, name, focal_length, max_aperture, brand in migration._PINNED_LENSES:
        row = lenses_by_uuid.get(pinned_uuid)
        assert row is not None, f"Missing pinned lens {name} ({pinned_uuid})"
        assert (row.name, row.focal_length, row.max_aperture, row.brand) == (
            name,
            focal_length,
            max_aperture,
            brand,
        )


def test_pin_table_uuids_handles_tier1_tier2_tier3_and_edge_cases(db: Session) -> None:
    migration = _load_pin_migration_module()
    conn = db.connection()

    conn.execute(
        text(
            """
            CREATE TEMP TABLE tmp_pin_recorder (
                recorder_id INTEGER PRIMARY KEY,
                uuid UUID UNIQUE NOT NULL,
                name VARCHAR(100),
                version VARCHAR(100),
                brand VARCHAR(100)
            ) ON COMMIT DROP
            """
        )
    )

    u_exact = str(migration.generate_catalog_uuid("recorder", "Exact Unit"))
    u_already = str(migration.generate_catalog_uuid("recorder", "Already Pinned"))
    u_ci = str(migration.generate_catalog_uuid("recorder", "Swift"))
    u_ambig = str(migration.generate_catalog_uuid("recorder", "Shared Model"))
    u_fixed = str(migration.generate_catalog_uuid("recorder", "Legacy Name"))
    u_deleted = str(migration.generate_catalog_uuid("recorder", "Deleted Model"))
    u_conflict = str(migration.generate_catalog_uuid("recorder", "Held By Other"))

    u_random_fixed = str(uuid.uuid4())
    u_random_ambig_1 = str(uuid.uuid4())
    u_random_ambig_2 = str(uuid.uuid4())

    conn.execute(
        text(
            """
            INSERT INTO tmp_pin_recorder (recorder_id, uuid, name, version, brand) VALUES
            (1, CAST(:u_rand_1 AS uuid), 'Exact Unit', '1.0', 'Acme'),
            (2, CAST(:u_already AS uuid), 'Already Pinned', NULL, NULL),
            (3, CAST(:u_rand_3 AS uuid), '  swift ', '2.0', 'Custom Brand'),
            (4, CAST(:u_ambig_1 AS uuid), 'Shared Model', NULL, 'A'),
            (5, CAST(:u_ambig_2 AS uuid), 'shared model', NULL, 'B'),
            (6, CAST(:u_rand_fixed AS uuid), 'Renamed In Prod', NULL, 'Edited'),
            (7, CAST(:u_conflict AS uuid), 'Other Custom Row', NULL, NULL),
            (8, CAST(:u_rand_8 AS uuid), 'Held By Other', NULL, NULL)
            """
        ),
        {
            "u_rand_1": str(uuid.uuid4()),
            "u_already": u_already,
            "u_rand_3": str(uuid.uuid4()),
            "u_ambig_1": u_random_ambig_1,
            "u_ambig_2": u_random_ambig_2,
            "u_rand_fixed": u_random_fixed,
            "u_conflict": u_conflict,
            "u_rand_8": str(uuid.uuid4()),
        },
    )

    entries = (
        (u_exact, None, "Exact Unit", "1.0", "Acme"),
        (u_already, None, "Already Pinned", None, None),
        (u_ci, None, "SWIFT", None, "Original Brand"),
        (u_ambig, None, "Shared Model", "1.0", "MissingExact"),
        (u_fixed, 6, "Legacy Name", None, None),
        (u_deleted, None, "Deleted Model", None, None),
        (u_conflict, None, "Held By Other", None, None),
    )

    migration._pin_table_uuids(
        conn,
        table="tmp_pin_recorder",
        id_column="recorder_id",
        match_columns=("name", "version", "brand"),
        entries=entries,
    )

    rows = {
        row[0]: (str(row[1]), row[2], row[3], row[4])
        for row in conn.execute(
            text("SELECT recorder_id, uuid, name, version, brand FROM tmp_pin_recorder")
        ).all()
    }

    assert len(rows) == 8  # Deleted entry was not re-inserted
    assert rows[1][0] == u_exact  # Tier 1 exact match updated
    assert rows[2][0] == u_already  # Already pinned idempotent
    assert rows[3] == (u_ci, "  swift ", "2.0", "Custom Brand")  # Tier 2 CI name preserved edits
    assert rows[4][0] == u_random_ambig_1  # Ambiguous CI match skipped safely
    assert rows[5][0] == u_random_ambig_2
    assert rows[6] == (u_fixed, "Renamed In Prod", None, "Edited")  # Tier 3 fixed PK fallback
    assert rows[7][0] == u_conflict  # Existing holder untouched
    assert rows[8][0] != u_conflict  # Skipped conflict safely


def test_import_bundle_reuses_standard_devices_by_pinned_uuid(db: Session, tmp_path: Path) -> None:
    migration = _load_pin_migration_module()
    expected_sm4_uuid = str(migration.generate_catalog_uuid("recorder", "Song Meter SM4"))
    expected_mic_uuid = str(migration.generate_catalog_uuid("microphone", "SM4 stub microphone (built-in)"))

    recorder = db.exec(select(Recorder).where(Recorder.uuid == UUID(expected_sm4_uuid))).one()
    mic = db.exec(select(Microphone).where(Microphone.uuid == UUID(expected_mic_uuid))).one()
    admin = db.get(User, 1)
    assert admin is not None

    src_sensor = Sensor(
        name=f"Standard SM4 Export {uuid.uuid4().hex[:6]}",
        sensor_type="audio",
        recorder_id=recorder.recorder_id,
        microphone_id=mic.microphone_id,
        serial_number=f"PINNED-{uuid.uuid4().hex[:6]}",
    )
    src_col = Collection(name=f"Pinned Export {uuid.uuid4().hex[:6]}", creator_id=admin.user_id)
    db.add_all([src_sensor, src_col])
    db.flush()

    src_media = Media(
        media_type="audio",
        is_metadata=True,
        name=f"meta_{uuid.uuid4().hex[:6]}.wav",
        uploader_id=admin.user_id,
        creator_id=admin.user_id,
        sensor_id=src_sensor.sensor_id,
        storage_collection_id=src_col.collection_id,
    )
    db.add(src_media)
    db.flush()
    db.add(
        MediaCollection(
            media_id=src_media.media_id,
            collection_id=src_col.collection_id,
            added_by=admin.user_id,
        )
    )
    db.commit()

    bundle_file = tmp_path / "pinned_catalog_bundle.zip"
    offline_bundle_service.export_collection_bundle(db, src_col.collection_id, output_path=bundle_file)

    # Remove exported collection/media/sensor while keeping the seeded pinned devices intact.
    for row in db.exec(select(MediaCollection).where(MediaCollection.collection_id == src_col.collection_id)).all():
        db.delete(row)
    db.flush()
    db.delete(src_media)
    db.delete(src_col)
    db.delete(src_sensor)
    db.commit()

    tgt_project = Project(
        name=f"Pinned Target {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=admin.user_id,
    )
    db.add(tgt_project)
    db.commit()
    db.refresh(tgt_project)

    batch_id = uuid.uuid4()
    rel_bundle_path = Path("tmp") / "pending" / str(admin.user_id) / f"{batch_id}.zip"
    abs_bundle_path = Path(settings.MEDIA_ROOT) / rel_bundle_path
    abs_bundle_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(bundle_file, abs_bundle_path)

    file_upload = FileUpload(
        batch_id=batch_id,
        path=rel_bundle_path.as_posix(),
        filename="pinned_catalog_bundle.zip",
        name="pinned_catalog_bundle.zip",
        directory=1,
        uploader_id=admin.user_id,
        status=1,
    )
    db.add(file_upload)
    db.commit()
    db.refresh(file_upload)

    try:
        result = offline_bundle_service.import_collection_bundle_from_file_upload(
            db,
            project_id=tgt_project.project_id,
            file_upload=file_upload,
            uploader=admin,
            batch_id=str(batch_id),
        )
        assert result.created_counts.devices == 0
        assert result.skipped_counts.devices == 2
        assert result.created_counts.sensors == 1

        imported_media = db.exec(
            select(Media)
            .join(MediaCollection)
            .where(MediaCollection.collection_id == result.collection_id)
        ).one()
        imported_sensor = db.get(Sensor, imported_media.sensor_id)
        assert imported_sensor is not None
        assert imported_sensor.recorder_id == recorder.recorder_id
        assert imported_sensor.microphone_id == mic.microphone_id
    finally:
        # Clean up committed rows from import_collection_bundle_from_file_upload
        imported_cols = db.exec(
            select(Collection)
            .join(ProjectCollection)
            .where(ProjectCollection.project_id == tgt_project.project_id)
        ).all()
        sensor_ids_to_delete: list[int] = []
        for col in imported_cols:
            for link in db.exec(
                select(MediaCollection).where(MediaCollection.collection_id == col.collection_id)
            ).all():
                m = db.get(Media, link.media_id)
                db.delete(link)
                if m is not None:
                    if m.sensor_id is not None:
                        sensor_ids_to_delete.append(m.sensor_id)
                    db.delete(m)
            for pc in db.exec(
                select(ProjectCollection).where(ProjectCollection.collection_id == col.collection_id)
            ).all():
                db.delete(pc)
            db.flush()
            db.delete(col)
        db.delete(tgt_project)
        db.flush()
        for sid in sensor_ids_to_delete:
            s = db.get(Sensor, sid)
            if s is not None:
                db.delete(s)
        fu = db.get(FileUpload, file_upload.file_upload_id)
        if fu is not None:
            db.delete(fu)
        db.commit()
        abs_bundle_path.unlink(missing_ok=True)
