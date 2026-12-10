"""Integration tests for admin-only Settings batch PATCH endpoints."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.core.security import create_access_token
from app.models import (
    Annotation,
    Camera,
    CameraLens,
    Label,
    Lens,
    Media,
    Microphone,
    Recorder,
    RecorderMicrophone,
    Role,
    Sensor,
    SoundClassification,
    User,
)
from app.models.media import AudioSetting
from tests.utils.utils import random_lower_string


def _non_admin_headers(db: Session) -> dict[str, str]:
    role = db.exec(select(Role).where(Role.name == "User")).one()
    user = User(
        role_id=role.role_id,
        username=f"sb_{random_lower_string()[:8]}",
        password="hashed",
        name="Settings NonAdmin",
        email=f"{random_lower_string()[:8]}@settings-batch.test",
        active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.user_id, expires_delta=timedelta(minutes=30))
    return {"Authorization": f"Bearer {token}"}


def test_settings_batch_endpoints_require_superuser(
    client: TestClient,
    db: Session,
) -> None:
    headers = _non_admin_headers(db)
    endpoints = [
        ("/cameras", {"camera_ids": [1], "updates": {"brand": "Sony"}}),
        ("/lenses", {"lens_ids": [1], "updates": {"brand": "Canon"}}),
        ("/recorders", {"recorder_ids": [1], "updates": {"brand": "Zoom"}}),
        ("/microphones", {"microphone_ids": [1], "updates": {"sensitivity": -35}}),
        ("/sensors", {"sensor_ids": [1], "updates": {"description": "x"}}),
        ("/label-settings", {"label_ids": [1], "updates": {"type": "public"}}),
        ("/sound-classification-records", {"sound_ids": [1], "updates": {"soundscape_component": "biophony"}}),
    ]
    for path, body in endpoints:
        resp = client.patch(f"{settings.API_V1_STR}{path}", json=body, headers=headers)
        assert resp.status_code == 403, f"Expected 403 for {path}, got {resp.status_code}"


def test_batch_update_simple_devices_cameras_lenses_recorders_microphones(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    cam1 = Camera(name=f"cam1_{random_lower_string()[:6]}", brand="Sony", version="v1")
    cam2 = Camera(name=f"cam2_{random_lower_string()[:6]}", brand="Nikon", version="v1")
    lens1 = Lens(name=f"lens1_{random_lower_string()[:6]}", brand="Sigma", focal_length="35mm", max_aperture="f/1.8")
    lens2 = Lens(name=f"lens2_{random_lower_string()[:6]}", brand="Tamron", focal_length="50mm", max_aperture="f/2.8")
    rec1 = Recorder(name=f"rec1_{random_lower_string()[:6]}", brand="AudioMoth", version="1.2")
    rec2 = Recorder(name=f"rec2_{random_lower_string()[:6]}", brand="Zoom", version="2.0")
    mic1 = Microphone(name=f"mic1_{random_lower_string()[:6]}", microphone_element="MEMS", sensitivity=-38, signal_to_noise_ratio=65)
    mic2 = Microphone(name=f"mic2_{random_lower_string()[:6]}", microphone_element="Electret", sensitivity=-42, signal_to_noise_ratio=70)
    db.add_all([cam1, cam2, lens1, lens2, rec1, rec2, mic1, mic2])
    db.commit()
    for obj in (cam1, cam2, lens1, lens2, rec1, rec2, mic1, mic2):
        db.refresh(obj)

    # Empty updates -> 422
    assert (
        client.patch(
            f"{settings.API_V1_STR}/cameras",
            json={"camera_ids": [cam1.camera_id], "updates": {}},
            headers=superuser_token_headers,
        ).status_code
        == 422
    )

    # Missing ID mixed in -> 404 and rollback
    assert (
        client.patch(
            f"{settings.API_V1_STR}/cameras",
            json={"camera_ids": [cam1.camera_id, 99999999], "updates": {"brand": "RolledBack"}},
            headers=superuser_token_headers,
        ).status_code
        == 404
    )
    db.refresh(cam1)
    assert cam1.brand == "Sony"

    # Cameras: update brand only, preserve version
    r_cam = client.patch(
        f"{settings.API_V1_STR}/cameras",
        json={"camera_ids": [cam1.camera_id, cam2.camera_id], "updates": {"brand": "Fujifilm"}},
        headers=superuser_token_headers,
    )
    assert r_cam.status_code == 200
    assert r_cam.json()["data"] == {"updated_count": 2}
    db.refresh(cam1)
    db.refresh(cam2)
    assert cam1.brand == "Fujifilm" and cam2.brand == "Fujifilm"
    assert cam1.version == "v1" and cam2.version == "v1"

    # Lenses: update focal_length and clear brand cleanly
    r_lens = client.patch(
        f"{settings.API_V1_STR}/lenses",
        json={"lens_ids": [lens1.lens_id, lens2.lens_id], "updates": {"focal_length": "85mm", "brand": None}},
        headers=superuser_token_headers,
    )
    assert r_lens.status_code == 200
    assert r_lens.json()["data"] == {"updated_count": 2}
    db.refresh(lens1)
    db.refresh(lens2)
    assert lens1.focal_length == "85mm" and lens2.focal_length == "85mm"
    assert lens1.brand is None and lens2.brand is None
    assert lens1.max_aperture == "f/1.8" and lens2.max_aperture == "f/2.8"

    # Recorders: update version, keep brand untouched
    r_rec = client.patch(
        f"{settings.API_V1_STR}/recorders",
        json={"recorder_ids": [rec1.recorder_id, rec2.recorder_id], "updates": {"version": "3.0"}},
        headers=superuser_token_headers,
    )
    assert r_rec.status_code == 200
    assert r_rec.json()["data"] == {"updated_count": 2}
    db.refresh(rec1)
    db.refresh(rec2)
    assert rec1.version == "3.0" and rec2.version == "3.0"
    assert rec1.brand == "AudioMoth" and rec2.brand == "Zoom"

    # Microphones: update sensitivity and clear element cleanly
    r_mic = client.patch(
        f"{settings.API_V1_STR}/microphones",
        json={"microphone_ids": [mic1.microphone_id, mic2.microphone_id], "updates": {"sensitivity": -30, "microphone_element": None}},
        headers=superuser_token_headers,
    )
    assert r_mic.status_code == 200
    assert r_mic.json()["data"] == {"updated_count": 2}
    db.refresh(mic1)
    db.refresh(mic2)
    assert mic1.sensitivity == -30 and mic2.sensitivity == -30
    assert mic1.microphone_element is None and mic2.microphone_element is None
    assert mic1.signal_to_noise_ratio == 65 and mic2.signal_to_noise_ratio == 70


def test_batch_update_sensors_type_constraints_and_associations(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    rec_a = Recorder(name=f"sa_rec1_{random_lower_string()[:5]}")
    rec_b = Recorder(name=f"sa_rec2_{random_lower_string()[:5]}")
    mic_a = Microphone(name=f"sa_mic1_{random_lower_string()[:5]}")
    mic_b = Microphone(name=f"sa_mic2_{random_lower_string()[:5]}")
    cam_a = Camera(name=f"sp_cam1_{random_lower_string()[:5]}")
    cam_b = Camera(name=f"sp_cam2_{random_lower_string()[:5]}")
    lens_a = Lens(name=f"sp_lens1_{random_lower_string()[:5]}")
    lens_b = Lens(name=f"sp_lens2_{random_lower_string()[:5]}")
    db.add_all([rec_a, rec_b, mic_a, mic_b, cam_a, cam_b, lens_a, lens_b])
    db.commit()
    for obj in (rec_a, rec_b, mic_a, mic_b, cam_a, cam_b, lens_a, lens_b):
        db.refresh(obj)

    audio_1 = Sensor(
        name=f"aud_s1_{random_lower_string()[:5]}",
        sensor_type="audio",
        recorder_id=rec_a.recorder_id,
        microphone_id=mic_a.microphone_id,
        description="old1",
    )
    audio_2 = Sensor(
        name=f"aud_s2_{random_lower_string()[:5]}",
        sensor_type="audio",
        recorder_id=rec_a.recorder_id,
        microphone_id=mic_a.microphone_id,
        description="old2",
    )
    photo_1 = Sensor(
        name=f"pho_s1_{random_lower_string()[:5]}",
        sensor_type="photo",
        camera_id=cam_a.camera_id,
        lens_id=lens_a.lens_id,
        description="old3",
    )
    db.add_all([audio_1, audio_2, photo_1])
    db.commit()
    for obj in (audio_1, audio_2, photo_1):
        db.refresh(obj)

    url = f"{settings.API_V1_STR}/sensors"

    # Explicit null on required device FK -> 422
    assert (
        client.patch(
            url,
            json={"sensor_ids": [audio_1.sensor_id], "updates": {"recorder_id": None}},
            headers=superuser_token_headers,
        ).status_code
        == 422
    )

    # Mixing photo sensor with audio recorder_id -> 422 and rollback
    assert (
        client.patch(
            url,
            json={"sensor_ids": [audio_1.sensor_id, photo_1.sensor_id], "updates": {"recorder_id": rec_b.recorder_id}},
            headers=superuser_token_headers,
        ).status_code
        == 422
    )
    db.refresh(audio_1)
    assert audio_1.recorder_id == rec_a.recorder_id

    # Audio-only update stages recorder-microphone link and updates both
    r_aud = client.patch(
        url,
        json={
            "sensor_ids": [audio_1.sensor_id, audio_2.sensor_id],
            "updates": {"recorder_id": rec_b.recorder_id, "microphone_id": mic_b.microphone_id},
        },
        headers=superuser_token_headers,
    )
    assert r_aud.status_code == 200
    assert r_aud.json()["data"] == {"updated_count": 2}
    db.refresh(audio_1)
    db.refresh(audio_2)
    assert audio_1.recorder_id == rec_b.recorder_id and audio_2.microphone_id == mic_b.microphone_id
    assert (
        db.exec(
            select(RecorderMicrophone).where(
                RecorderMicrophone.recorder_id == rec_b.recorder_id,
                RecorderMicrophone.microphone_id == mic_b.microphone_id,
            )
        ).first()
        is not None
    )

    # Photo-only update stages camera-lens link
    r_pho = client.patch(
        url,
        json={
            "sensor_ids": [photo_1.sensor_id],
            "updates": {"camera_id": cam_b.camera_id, "lens_id": lens_b.lens_id},
        },
        headers=superuser_token_headers,
    )
    assert r_pho.status_code == 200
    assert (
        db.exec(
            select(CameraLens).where(
                CameraLens.camera_id == cam_b.camera_id,
                CameraLens.lens_id == lens_b.lens_id,
            )
        ).first()
        is not None
    )

    # Mixed description works across audio and photo sensors
    r_mix = client.patch(
        url,
        json={
            "sensor_ids": [audio_1.sensor_id, photo_1.sensor_id],
            "updates": {"description": "shared sensor note"},
        },
        headers=superuser_token_headers,
    )
    assert r_mix.status_code == 200
    assert r_mix.json()["data"] == {"updated_count": 2}
    db.refresh(audio_1)
    db.refresh(photo_1)
    assert audio_1.description == "shared sensor note"
    assert photo_1.description == "shared sensor note"


def test_batch_update_label_settings_and_sound_classifications(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    admin = db.exec(select(User).where(User.username == settings.FIRST_SUPERUSER)).one()

    lbl_1 = Label(name=f"l1_{random_lower_string()[:5]}", type="private", creator_id=admin.user_id)
    lbl_2 = Label(name=f"l2_{random_lower_string()[:5]}", type="private", creator_id=admin.user_id)
    db.add_all([lbl_1, lbl_2])
    db.commit()
    db.refresh(lbl_1)
    db.refresh(lbl_2)

    # Rejects explicit null on type -> 422
    assert (
        client.patch(
            f"{settings.API_V1_STR}/label-settings",
            json={"label_ids": [lbl_1.label_id, lbl_2.label_id], "updates": {"type": None}},
            headers=superuser_token_headers,
        ).status_code
        == 422
    )

    r_lbl = client.patch(
        f"{settings.API_V1_STR}/label-settings",
        json={"label_ids": [lbl_1.label_id, lbl_2.label_id], "updates": {"type": "public"}},
        headers=superuser_token_headers,
    )
    assert r_lbl.status_code == 200
    assert r_lbl.json()["data"] == {"updated_count": 2}
    db.refresh(lbl_1)
    db.refresh(lbl_2)
    assert lbl_1.type == "public" and lbl_2.type == "public"

    # Sound classifications: duplicate & reference guards + atomic commit
    comp_a = f"compa_{random_lower_string()[:5]}"
    comp_b = f"compb_{random_lower_string()[:5]}"
    comp_target = f"compt_{random_lower_string()[:5]}"
    shared_type = f"type_{random_lower_string()[:5]}"

    sc_1 = SoundClassification(soundscape_component=comp_a, sound_type=f"{shared_type}_1")
    sc_2 = SoundClassification(soundscape_component=comp_b, sound_type=f"{shared_type}_2")
    sc_dup_in_batch = SoundClassification(soundscape_component=comp_a, sound_type=shared_type)
    sc_dup_same_type = SoundClassification(soundscape_component=comp_b, sound_type=shared_type)
    sc_existing_target = SoundClassification(soundscape_component=comp_target, sound_type=f"{shared_type}_1")
    sc_ref = SoundClassification(soundscape_component=comp_a, sound_type=f"{shared_type}_ref")
    db.add_all([sc_1, sc_2, sc_dup_in_batch, sc_dup_same_type, sc_existing_target, sc_ref])
    db.commit()
    for sc in (sc_1, sc_2, sc_dup_in_batch, sc_dup_same_type, sc_existing_target, sc_ref):
        db.refresh(sc)

    audio_setting = AudioSetting(sampling_rate_hz=16000, bit_depth=16, channel_num=1, duration_s=4.0)
    db.add(audio_setting)
    db.commit()
    db.refresh(audio_setting)
    media = Media(
        media_type="audio",
        is_metadata=True,
        filename=f"{random_lower_string()[:6]}.wav",
        directory=1,
        audio_setting_id=audio_setting.audio_setting_id,
        uploader_id=admin.user_id,
        creator_id=admin.user_id,
    )
    db.add(media)
    db.commit()
    db.refresh(media)
    ann = Annotation(
        media_id=media.media_id,
        min_x=0.0,
        max_x=1.0,
        min_y=10.0,
        max_y=100.0,
        sound_id=sc_ref.sound_id,
        creator_id=admin.user_id,
        creator_type="user",
    )
    db.add(ann)
    db.commit()

    sc_url = f"{settings.API_V1_STR}/sound-classification-records"

    # Referenced sound -> 409 and sc_1 unchanged
    assert (
        client.patch(
            sc_url,
            json={"sound_ids": [sc_1.sound_id, sc_ref.sound_id], "updates": {"soundscape_component": "newcomp"}},
            headers=superuser_token_headers,
        ).status_code
        == 409
    )
    db.refresh(sc_1)
    assert sc_1.soundscape_component == comp_a

    # Within-batch collision -> 409
    assert (
        client.patch(
            sc_url,
            json={"sound_ids": [sc_dup_in_batch.sound_id, sc_dup_same_type.sound_id], "updates": {"soundscape_component": "collapsed"}},
            headers=superuser_token_headers,
        ).status_code
        == 409
    )

    # Collision with unselected DB row -> 409
    assert (
        client.patch(
            sc_url,
            json={"sound_ids": [sc_1.sound_id], "updates": {"soundscape_component": comp_target}},
            headers=superuser_token_headers,
        ).status_code
        == 409
    )

    # Empty/whitespace required field -> 422
    assert (
        client.patch(
            sc_url,
            json={"sound_ids": [sc_1.sound_id], "updates": {"soundscape_component": "   "}},
            headers=superuser_token_headers,
        ).status_code
        == 422
    )

    # Valid update across sc_1 and sc_2 succeeds cleanly
    r_sc = client.patch(
        sc_url,
        json={"sound_ids": [sc_1.sound_id, sc_2.sound_id], "updates": {"soundscape_component": "geophony_batch"}},
        headers=superuser_token_headers,
    )
    assert r_sc.status_code == 200
    assert r_sc.json()["data"] == {"updated_count": 2}
    db.refresh(sc_1)
    db.refresh(sc_2)
    assert sc_1.soundscape_component == "geophony_batch"
    assert sc_2.soundscape_component == "geophony_batch"
