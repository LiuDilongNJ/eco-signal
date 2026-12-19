"""
Tests for Reviews API endpoints.
"""
import csv
import datetime

import jwt as pyjwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.core.security import create_access_token
from app.models import Permission, Role, Task, UserPermission
from app.models.annotation import Annotation, AnnotationReview, AnnotationReviewStatus
from app.models.collection import Collection
from app.models.media import Media, MediaCollection, PhotoSetting
from app.models.project import Project, ProjectCollection
from app.models.taxon import SoundClassification
from app.models.user import User
from app.repositories import review_repository
from app.services import review_service
from tests.utils.csv import read_csv_dict_rows, read_csv_header
from tests.utils.utils import random_lower_string


def _create_normal_user(db: Session) -> User:
    """Create a minimal non-admin test user."""
    role = db.exec(select(Role).where(Role.name == "User")).first()
    user = User(
        role_id=role.role_id,
        username=f"u_{random_lower_string()[:8]}",
        password="hashed",
        name="Test User",
        email=f"{random_lower_string()[:8]}@test.com",
        active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _grant_collection_perm(db: Session, user_id: int, collection_id: int, perm_name: str) -> None:
    perm = db.exec(select(Permission).where(Permission.name == perm_name)).one()
    project_id = db.exec(select(ProjectCollection.project_id).where(ProjectCollection.collection_id == collection_id)).first()
    assert project_id is not None
    db.add(UserPermission(user_id=user_id, project_id=project_id, collection_id=collection_id, permission_id=perm.permission_id))
    db.commit()


def create_test_review_env(db: Session, reviewer_id: int):
    # 1. Setup Taxon/Sound
    sound = db.get(SoundClassification, 1)
    if not sound:
        sound = SoundClassification(name="biophony")
        db.add(sound)
        db.commit()
        db.refresh(sound)

    # 2. Setup Collection (private by default)
    col = Collection(name=f"review_col_{random_lower_string()[:6]}", public_access=False, creator_id=1)
    db.add(col)
    db.commit()
    db.refresh(col)

    project = Project(name=f"review_proj_{random_lower_string()[:6]}", url="https://example.com/review", creator_id=1, public=True, active=True)
    db.add(project)
    db.commit()
    db.refresh(project)
    db.add(ProjectCollection(project_id=project.project_id, collection_id=col.collection_id))
    db.commit()

    # 3. Setup Media
    media = Media(name="test_review_media.wav", uploader_id=1, media_type="audio", is_metadata=True, date_time=datetime.datetime.now(datetime.UTC))
    db.add(media)
    db.commit()
    db.refresh(media)

    mc = MediaCollection(media_id=media.media_id, collection_id=col.collection_id, added_by=1)
    db.add(mc)

    # 4. Setup Annotation
    ann = Annotation(
        media_id=media.media_id,
        sound_id=1,
        min_x=0.0, max_x=2.0, min_y=0.0, max_y=500.0,
        creator_type="user", creator_id=1
    )
    db.add(ann)
    db.commit()
    db.refresh(ann)

    # 5. Setup Status
    status = AnnotationReviewStatus(name=f"Status_{random_lower_string()[:6]}")
    db.add(status)
    db.commit()
    db.refresh(status)

    # 6. Setup Review
    review = AnnotationReview(
        annotation_id=ann.annotation_id,
        reviewer_id=reviewer_id,
        annotation_review_status_id=status.annotation_review_status_id,
        note="Test Note"
    )
    db.add(review)
    db.commit()
    db.refresh(review)

    return review, status, col, media, project


def test_list_reviews(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review, status, col, media, project = create_test_review_env(db, reviewer_id=superuser_id)

    response = client.get(
        f"{settings.API_V1_STR}/reviews/?project_id={project.project_id}",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    content = response.json()
    assert content["code"] == 0
    assert "data" in content
    assert "page_info" in content
    assert content["page_info"]["total"] >= 1

    # Check fields
    item = next((x for x in content["data"] if x["annotation_id"] == review.annotation_id and x["reviewer_id"] == superuser_id), None)
    assert item is not None
    assert item["note"] == "Test Note"
    assert item["media_type"] == "audio"
    reviewer = db.get(User, superuser_id)
    assert reviewer is not None
    assert item["reviewer_name"] == reviewer.name
    assert item["reviewer_name"] != reviewer.username
    assert item["creation_date"] == review.creation_date.strftime("%Y-%m-%d %H:%M:%S")


@pytest.fixture
def reviewer_project_id(db: Session) -> int:
    # Login names sort in the opposite order from the displayed names.
    first = _create_normal_user(db)
    second = _create_normal_user(db)
    first.name, first.username = "Administrator", f"z_admin_{first.user_id}"
    second.name, second.username = "Biologist", f"a_login_{second.user_id}"
    review, status, _, _, project = create_test_review_env(db, reviewer_id=first.user_id)
    db.add(AnnotationReview(
        annotation_id=review.annotation_id,
        reviewer_id=second.user_id,
        annotation_review_status_id=status.annotation_review_status_id,
    ))
    db.commit()
    return project.project_id


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("Admin", ["Administrator"]),
        ("Admini", ["Administrator"]),
        ("MINis", ["Administrator"]),
        ("login", []),
    ],
)
def test_list_reviews_filters_by_reviewer_name(
    client: TestClient, superuser_token_headers: dict[str, str], reviewer_project_id: int,
    term: str, expected: list[str],
) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/reviews",
        params={"project_id": reviewer_project_id, "reviewer_name": term},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["page_info"]["total"] == len(expected)
    assert [row["reviewer_name"] for row in body["data"]] == expected
    exported = client.get(
        f"{settings.API_V1_STR}/reviews/exports",
        params={"project_id": reviewer_project_id, "reviewer_name": term},
        headers=superuser_token_headers,
    )
    assert exported.status_code == 200
    assert [row["reviewer_name"] for row in read_csv_dict_rows(exported.text)] == expected


@pytest.mark.parametrize(
    "extra_filter",
    [{"status_name": "unrelated"}, {"taxon_name": "unrelated"}],
)
def test_reviewer_name_filter_respects_other_review_filters(
    client: TestClient, superuser_token_headers: dict[str, str], reviewer_project_id: int,
    extra_filter: dict[str, str],
) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/reviews",
        params={"project_id": reviewer_project_id, "reviewer_name": "Admini", **extra_filter},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert response.json()["page_info"]["total"] == 0
    assert response.json()["data"] == []


def test_reviewer_name_sort_does_not_export_inaccessible_reviews(
    client: TestClient, normal_user_token_headers: dict[str, str], reviewer_project_id: int
) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/reviews/exports",
        params={"project_id": reviewer_project_id, "order_by": "reviewer_name"},
        headers=normal_user_token_headers,
    )
    assert response.status_code == 200
    assert read_csv_dict_rows(response.text) == []


@pytest.mark.parametrize(
    ("direction", "expected"),
    [("asc", ["Administrator", "Biologist"]), ("desc", ["Biologist", "Administrator"])],
)
def test_reviews_order_by_reviewer_name_in_list_and_export(
    client: TestClient, superuser_token_headers: dict[str, str], reviewer_project_id: int,
    direction: str, expected: list[str],
) -> None:
    url = f"{settings.API_V1_STR}/reviews"
    params = {"project_id": reviewer_project_id, "order_by": "reviewer_name", "order_dir": direction}
    response = client.get(url, params=params, headers=superuser_token_headers)
    assert response.status_code == 200
    assert [row["reviewer_name"] for row in response.json()["data"]] == expected

    exported = client.get(f"{url}/exports", params=params, headers=superuser_token_headers)
    assert exported.status_code == 200
    assert [row["reviewer_name"] for row in read_csv_dict_rows(exported.text)] == expected


def test_list_reviews_filters_and_orders_by_media_type(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    review, status, collection, _media, project = create_test_review_env(db, reviewer_id=1)
    photo_setting = PhotoSetting()
    db.add(photo_setting)
    db.flush()
    photo = Media(
        name="review-photo.png",
        uploader_id=1,
        media_type="photo",
        is_metadata=True,
        photo_setting_id=photo_setting.photo_setting_id,
    )
    db.add(photo)
    db.flush()
    db.add(MediaCollection(media_id=photo.media_id, collection_id=collection.collection_id, added_by=1))
    photo_annotation = Annotation(
        media_id=photo.media_id,
        sound_id=1,
        creator_id=1,
        min_x=0,
        max_x=1,
        min_y=0,
        max_y=1,
    )
    db.add(photo_annotation)
    db.flush()
    db.add(AnnotationReview(
        annotation_id=photo_annotation.annotation_id,
        reviewer_id=review.reviewer_id,
        annotation_review_status_id=status.annotation_review_status_id,
    ))
    db.commit()

    response = client.get(
        f"{settings.API_V1_STR}/reviews",
        params={"project_id": project.project_id, "media_type": "photo", "order_by": "media_type"},
        headers=superuser_token_headers,
    )

    assert response.status_code == 200
    assert response.json()["page_info"]["total"] == 1
    assert [item["media_type"] for item in response.json()["data"]] == ["photo"]

    ordered = client.get(
        f"{settings.API_V1_STR}/reviews",
        params={"project_id": project.project_id, "order_by": "media_type", "order_dir": "desc"},
        headers=superuser_token_headers,
    )
    assert [item["media_type"] for item in ordered.json()["data"]] == ["photo", "audio"]


def test_review_statuses_route_is_not_exposed(
    client: TestClient,
    superuser_token_headers: dict[str, str],
) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/review-statuses",
        headers=superuser_token_headers,
    )

    assert response.status_code == 404


def test_list_reviews_with_filters(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review, status, col, media, project = create_test_review_env(db, reviewer_id=superuser_id)
    
    response = client.get(
        f"{settings.API_V1_STR}/reviews/?project_id={project.project_id}&note=Test Note&status_id={status.annotation_review_status_id}",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    content = response.json()
    assert content["page_info"]["total"] >= 1


def test_list_reviews_filters_by_project_id(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review_in_project, _, _, _, project = create_test_review_env(db, reviewer_id=superuser_id)
    review_other_project, _, _, _, other_project = create_test_review_env(db, reviewer_id=superuser_id)
    assert project.project_id != other_project.project_id

    response = client.get(
        f"{settings.API_V1_STR}/reviews/?project_id={project.project_id}",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    items = response.json()["data"]

    assert any(
        r["annotation_id"] == review_in_project.annotation_id
        and r["reviewer_id"] == superuser_id
        for r in items
    )
    assert not any(
        r["annotation_id"] == review_other_project.annotation_id
        and r["reviewer_id"] == superuser_id
        for r in items
    )


def test_list_reviews_filters_by_collection_id(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review_in_collection, _, collection, _, project = create_test_review_env(db, reviewer_id=superuser_id)
    review_other_collection, _, other_collection, _, _ = create_test_review_env(db, reviewer_id=superuser_id)
    assert collection.collection_id != other_collection.collection_id

    response = client.get(
        f"{settings.API_V1_STR}/reviews/?project_id={project.project_id}&collection_id={collection.collection_id}",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    items = response.json()["data"]

    assert any(
        r["annotation_id"] == review_in_collection.annotation_id
        and r["reviewer_id"] == superuser_id
        for r in items
    )
    assert not any(
        r["annotation_id"] == review_other_collection.annotation_id
        and r["reviewer_id"] == superuser_id
        for r in items
    )


@pytest.mark.parametrize("resource", ["annotations", "reviews"])
def test_media_name_uses_display_name_in_list_and_export(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session, resource: str
) -> None:
    _, status, collection, media, project = create_test_review_env(db, reviewer_id=1)
    media.name = "Blind sample B"
    media.filename = "a-recording.flac"
    db.add(media)
    photo_setting = PhotoSetting()
    db.add(photo_setting)
    db.flush()

    for name, filename, media_type in [
        ("Blind sample A", "z-recording.png", "photo"),
        (None, "unnamed-recording.flac", "audio"),
    ]:
        item = Media(
            name=name, filename=filename, uploader_id=1, media_type=media_type, is_metadata=True,
            photo_setting_id=photo_setting.photo_setting_id if media_type == "photo" else None,
        )
        db.add(item)
        db.flush()
        db.add(MediaCollection(media_id=item.media_id, collection_id=collection.collection_id, added_by=1))
        annotation = Annotation(
            media_id=item.media_id, sound_id=1 if media_type == "audio" else None,
            object_type="other" if media_type == "photo" else None,
            min_x=0, max_x=2, min_y=0, max_y=500, creator_type="user", creator_id=1,
        )
        db.add(annotation)
        db.flush()
        db.add(AnnotationReview(
            annotation_id=annotation.annotation_id, reviewer_id=1,
            annotation_review_status_id=status.annotation_review_status_id,
        ))
    db.commit()

    url = f"{settings.API_V1_STR}/{resource}"
    params = {"project_id": project.project_id, "order_by": "media_name", "order_dir": "asc"}
    response = client.get(url, headers=superuser_token_headers, params=params)
    assert response.status_code == 200
    assert [row["media_name"] for row in response.json()["data"]] == ["Blind sample A", "Blind sample B", None]

    for search, expected in [("Blind sample B", ["Blind sample B"]), ("recording", [])]:
        response = client.get(url, headers=superuser_token_headers, params={**params, "media_name": search})
        assert response.status_code == 200
        assert [row["media_name"] for row in response.json()["data"]] == expected

    response = client.get(f"{url}/exports", headers=superuser_token_headers, params=params)
    assert response.status_code == 200
    assert [row["media_name"] for row in read_csv_dict_rows(response.text)] == ["Blind sample A", "Blind sample B", ""]


def test_export_reviews(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review, status, col, media, project = create_test_review_env(db, reviewer_id=superuser_id)

    response = client.get(
        f"{settings.API_V1_STR}/reviews/exports?project_id={project.project_id}&sort_by=annotation_id",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert response.headers["content-disposition"] == (
        'attachment; filename="reviews.csv"; '
        "filename*=UTF-8''reviews.csv"
    )

    content = response.content.decode('utf-8')
    header = read_csv_header(content)
    assert header == [
        "annotation_id", "media_name", "media_type", "reviewer_name", "reviewer_id",
        "status_name", "taxon_name", "note", "creation_date",
    ]
    assert "Test Note" in content
    assert status.name in content


def test_update_review_success(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review, status, col, media, project = create_test_review_env(db, reviewer_id=superuser_id)
    
    new_status = AnnotationReviewStatus(name="Updated Status")
    db.add(new_status)
    db.commit()
    db.refresh(new_status)
    
    update_data = {
        "annotation_review_status_id": new_status.annotation_review_status_id,
        "note": "Updated Note"
    }
    
    response = client.put(
        f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/{superuser_id}?project_id={project.project_id}",
        headers=superuser_token_headers,
        json=update_data
    )
    
    assert response.status_code == 200
    content = response.json()
    assert content["code"] == 0
    assert content["data"] is None
    db.refresh(review)
    assert review.note == "Updated Note"
    assert review.annotation_review_status_id == new_status.annotation_review_status_id
    st = db.get(AnnotationReviewStatus, review.annotation_review_status_id)
    assert st is not None
    assert st.name == "Updated Status"

def test_update_review_forbidden(
    client: TestClient, superuser_token_headers: dict[str, str], normal_user_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review, status, col, media, project = create_test_review_env(db, reviewer_id=superuser_id)

    update_data = {
        "annotation_review_status_id": status.annotation_review_status_id,
        "note": "Hacked Note"
    }

    # Normal user should get 403 Forbidden because they don't have review:write on the collection
    response = client.put(
        f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/{superuser_id}?project_id={project.project_id}",
        headers=normal_user_token_headers,
        json=update_data
    )
    assert response.status_code == 403


def test_update_review_with_mismatched_project_admin_still_can_update(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review, status, _, _, project = create_test_review_env(db, reviewer_id=superuser_id)
    _, _, _, _, other_project = create_test_review_env(db, reviewer_id=superuser_id)
    assert project.project_id != other_project.project_id

    response = client.put(
        f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/{superuser_id}"
        f"?project_id={other_project.project_id}",
        headers=superuser_token_headers,
        json={
            "annotation_review_status_id": status.annotation_review_status_id,
            "note": "Admin cross-project update",
        },
    )
    assert response.status_code == 200
    db.refresh(review)
    assert review.note == "Admin cross-project update"


def test_delete_review_with_mismatched_project_admin_still_can_delete(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    superuser_id = 1
    review, _, _, _, project = create_test_review_env(db, reviewer_id=superuser_id)
    _, _, _, _, other_project = create_test_review_env(db, reviewer_id=superuser_id)
    assert project.project_id != other_project.project_id

    response = client.delete(
        f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/{superuser_id}"
        f"?project_id={other_project.project_id}",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert db.get(AnnotationReview, (review.annotation_id, superuser_id)) is None


class TestReviewPermissionLogic:
    """Test the new dual-mode permission logic for reviews.

    - collection:write → see ALL reviews in the collection
    - No write access → only see own reviews (reviewer_id = current_user_id)
    """

    def test_normal_user_sees_own_review(
        self, client: TestClient, normal_user_token_headers: dict[str, str], db: Session
    ) -> None:
        """Normal user without collection:write can only see their own reviews."""
        token = normal_user_token_headers["Authorization"].split(" ")[1]
        payload = pyjwt.decode(token, options={"verify_signature": False})
        normal_user_id = int(payload["sub"])

        review, status, col, media, project = create_test_review_env(db, reviewer_id=normal_user_id)

        response = client.get(
        f"{settings.API_V1_STR}/reviews/?project_id={project.project_id}",
            headers=normal_user_token_headers,
        )
        assert response.status_code == 200
        data = response.json()
        items = data["data"]
        assert not any(
            r["annotation_id"] == review.annotation_id and r["reviewer_id"] == normal_user_id
            for r in items
        )

    def test_normal_user_cannot_see_other_users_review_without_write(
        self, client: TestClient, normal_user_token_headers: dict[str, str], db: Session
    ) -> None:
        """Normal user without collection:write cannot see reviews owned by others."""
        # Create another user and review
        other_user = _create_normal_user(db)
        review, status, col, media, project = create_test_review_env(db, reviewer_id=other_user.user_id)

        response = client.get(
        f"{settings.API_V1_STR}/reviews/?project_id={project.project_id}",
            headers=normal_user_token_headers,
        )
        assert response.status_code == 200
        data = response.json()
        items = data["data"]
        # Should not contain the other user's review in a collection normal user has no access to
        other_reviews = [r for r in items if r["annotation_id"] == review.annotation_id and r["reviewer_id"] == other_user.user_id]
        assert len(other_reviews) == 0

    def test_collection_write_user_sees_all_reviews_in_collection(
        self, client: TestClient, normal_user_token_headers: dict[str, str], db: Session
    ) -> None:
        """User with collection:write can see ALL reviews in that collection."""
        token = normal_user_token_headers["Authorization"].split(" ")[1]
        payload = pyjwt.decode(token, options={"verify_signature": False})
        normal_user_id = int(payload["sub"])

        # Create review by another user
        other_user = _create_normal_user(db)
        review, status, col, media, project = create_test_review_env(db, reviewer_id=other_user.user_id)

        # Grant normal_user collection:write on that collection
        _grant_collection_perm(db, normal_user_id, col.collection_id, "collection:write")

        response = client.get(
        f"{settings.API_V1_STR}/reviews/?project_id={project.project_id}",
            headers=normal_user_token_headers,
        )
        assert response.status_code == 200
        data = response.json()
        items = data["data"]
        # Should now see the other user's review
        other_reviews = [r for r in items if r["annotation_id"] == review.annotation_id and r["reviewer_id"] == other_user.user_id]
        assert len(other_reviews) >= 1


def _review_headers(user: User) -> dict[str, str]:
    token = create_access_token(user.user_id, expires_delta=datetime.timedelta(minutes=30))
    return {"Authorization": f"Bearer {token}"}


def test_change_reviewer_preserves_review_and_updates_both_tasks(client: TestClient, db: Session):
    editor, target = _create_normal_user(db), _create_normal_user(db)
    review, status, col, media, project = create_test_review_env(db, 1)
    aid = review.annotation_id
    _grant_collection_perm(db, editor.user_id, col.collection_id, "review:write")
    _grant_collection_perm(db, target.user_id, col.collection_id, "review:write_own")
    tasks = [
        Task(
            type="annotation", status=state, assigner_id=editor.user_id,
            assignee_id=owner, annotation_id=aid, media_id=media.media_id,
        )
        for owner, state in [(1, "reviewed"), (target.user_id, "assigned")]
    ]
    db.add_all(tasks)
    db.commit()
    headers = _review_headers(editor)
    params = {"project_id": project.project_id}
    row = client.get(f"{settings.API_V1_STR}/reviews", params=params, headers=headers).json()["data"][0]
    assert row["capabilities"]["reassign"]
    response = client.put(
        f"{settings.API_V1_STR}/annotations/{aid}/reviews/1",
        params=params, headers=headers, json={"reviewer_id": target.user_id},
    )
    assert response.status_code == 200, response.text
    db.expire_all()
    assert db.get(AnnotationReview, (aid, 1)) is None
    moved = db.get(AnnotationReview, (aid, target.user_id))
    assert moved.note == "Test Note"
    assert moved.annotation_review_status_id == status.annotation_review_status_id
    assert [task.status for task in tasks] == ["assigned", "reviewed"]


def test_own_review_editor_cannot_change_reviewer(client: TestClient, db: Session):
    user = _create_normal_user(db)
    review, _, col, _, project = create_test_review_env(db, user.user_id)
    _grant_collection_perm(db, user.user_id, col.collection_id, "review:write_own")
    headers = _review_headers(user)
    params = {"project_id": project.project_id}
    url = f"{settings.API_V1_STR}/reviews"
    row = client.get(url, params=params, headers=headers).json()["data"][0]
    assert row["capabilities"]["edit"] and not row["capabilities"]["reassign"]
    assert client.get(
        f"{url}/reviewer-options", params={**params, "annotation_ids": review.annotation_id},
        headers=headers,
    ).status_code == 403
    original = {"annotation_id": review.annotation_id, "reviewer_id": user.user_id}
    assert client.patch(
        url, params=params, headers=headers, json={"items": [original], "updates": {"reviewer_id": 1}},
    ).status_code == 403
    single = f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/{user.user_id}"
    assert client.put(single, params=params, headers=headers, json={"reviewer_id": 1}).status_code == 403
    assert client.put(single, params=params, headers=headers, json={"note": "Edited"}).status_code == 200


@pytest.mark.parametrize("invalid", ["inactive", "no_grant", "null", "missing"])
def test_reviewer_must_be_eligible(client: TestClient, db: Session, superuser_token_headers, invalid):
    user = _create_normal_user(db)
    review, _, col, _, project = create_test_review_env(db, 1)
    if invalid == "inactive":
        _grant_collection_perm(db, user.user_id, col.collection_id, "review:write")
        user.active = False
        db.add(user)
        db.commit()
    target = {"null": None, "missing": 99999999}.get(invalid, user.user_id)
    response = client.put(
        f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/1",
        params={"project_id": project.project_id}, headers=superuser_token_headers,
        json={"reviewer_id": target},
    )
    assert response.status_code == 422, response.text


def test_batch_reviewer_must_cover_all_collections(client: TestClient, db: Session, superuser_token_headers):
    target = _create_normal_user(db)
    a, _, first, _, project = create_test_review_env(db, 1)
    b, _, second, _, _ = create_test_review_env(db, 1)
    db.add(ProjectCollection(project_id=project.project_id, collection_id=second.collection_id))
    db.commit()
    _grant_collection_perm(db, target.user_id, first.collection_id, "review:write_own")
    url = f"{settings.API_V1_STR}/reviews"
    params = {"project_id": project.project_id}
    ids = [a.annotation_id, b.annotation_id]
    headers = superuser_token_headers

    def candidates():
        response = client.get(
            f"{url}/reviewer-options", params={**params, "annotation_ids": ",".join(map(str, ids))},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        return {row["user_id"] for row in response.json()["data"]}

    body = {
        "items": [{"annotation_id": aid, "reviewer_id": 1} for aid in ids],
        "updates": {"reviewer_id": target.user_id, "note": "Updated"},
    }
    assert target.user_id not in candidates()
    assert client.patch(url, params=params, headers=headers, json=body).status_code == 422
    perm = db.exec(select(Permission).where(Permission.name == "review:write")).one()
    db.add(UserPermission(
        user_id=target.user_id, project_id=project.project_id,
        collection_id=second.collection_id, permission_id=perm.permission_id,
    ))
    db.commit()
    assert {1, target.user_id} <= candidates()
    response = client.patch(url, params=params, headers=headers, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["updated_count"] == 2
    db.expire_all()
    for aid in ids:
        assert db.get(AnnotationReview, (aid, 1)) is None
        assert db.get(AnnotationReview, (aid, target.user_id)).note == "Updated"


@pytest.mark.parametrize("same_annotation", [False, True])
def test_batch_reviewer_conflict_is_atomic(client: TestClient, db: Session, superuser_token_headers, same_annotation):
    old = _create_normal_user(db)
    other = _create_normal_user(db)
    review, status, _, media, project = create_test_review_env(db, old.user_id)
    aid = review.annotation_id
    second_id = aid
    if not same_annotation:
        ann = Annotation(
            media_id=media.media_id, sound_id=1, min_x=3, max_x=4, min_y=0, max_y=500, creator_id=1,
        )
        db.add(ann)
        db.flush()
        second_id = ann.annotation_id
        db.add(AnnotationReview(
            annotation_id=second_id, reviewer_id=1, annotation_review_status_id=status.annotation_review_status_id,
        ))
    db.add(AnnotationReview(
        annotation_id=second_id, reviewer_id=other.user_id,
        annotation_review_status_id=status.annotation_review_status_id, note="Second",
    ))
    db.commit()
    response = client.patch(
        f"{settings.API_V1_STR}/reviews", params={"project_id": project.project_id},
        headers=superuser_token_headers,
        json={
            "items": [
                {"annotation_id": aid, "reviewer_id": old.user_id},
                {"annotation_id": second_id, "reviewer_id": other.user_id},
            ],
            "updates": {"reviewer_id": 1, "note": "Should roll back"},
        },
    )
    assert response.status_code == 409, response.text
    db.expire_all()
    assert db.get(AnnotationReview, (aid, old.user_id)).note == "Test Note"
    assert db.get(AnnotationReview, (second_id, other.user_id)).note == "Second"
    assert db.get(AnnotationReview, (aid, 1)) is None


@pytest.mark.parametrize("field", ["annotation_review_status_id", "taxon_id"])
def test_change_reviewer_rejects_invalid_related_id(client: TestClient, db: Session, superuser_token_headers, field):
    old = _create_normal_user(db)
    review, _, _, _, project = create_test_review_env(db, old.user_id)
    response = client.put(
        f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/{old.user_id}",
        params={"project_id": project.project_id}, headers=superuser_token_headers,
        json={"reviewer_id": 1, field: 99999999},
    )
    assert response.status_code == 422
    db.refresh(review)
    assert review.reviewer_id == old.user_id


def test_reviewer_options_reject_other_project(client: TestClient, db: Session, superuser_token_headers):
    review, _, _, _, project = create_test_review_env(db, 1)
    response = client.get(
        f"{settings.API_V1_STR}/reviews/reviewer-options",
        params={"project_id": project.project_id + 1, "annotation_ids": review.annotation_id},
        headers=superuser_token_headers,
    )
    assert response.status_code == 404


def test_change_reviewer_rejects_missing_source(client: TestClient, db: Session, superuser_token_headers):
    review, _, _, _, project = create_test_review_env(db, 1)
    response = client.put(
        f"{settings.API_V1_STR}/annotations/{review.annotation_id}/reviews/99999999",
        params={"project_id": project.project_id}, headers=superuser_token_headers,
        json={"reviewer_id": 1},
    )
    assert response.status_code == 404


def test_reviewer_can_edit_and_delete_transferred_review(client: TestClient, db: Session, superuser_token_headers):
    target = _create_normal_user(db)
    review, _, col, _, project = create_test_review_env(db, 1)
    aid = review.annotation_id
    _grant_collection_perm(db, target.user_id, col.collection_id, "review:write_own")
    params = {"project_id": project.project_id}
    url = f"{settings.API_V1_STR}/annotations/{aid}/reviews"
    assert client.put(
        f"{url}/1", params=params, headers=superuser_token_headers, json={"reviewer_id": target.user_id},
    ).status_code == 200
    headers = _review_headers(target)
    assert client.put(
        f"{url}/{target.user_id}", params=params, headers=headers, json={"note": "Reviewed"},
    ).status_code == 200
    assert client.delete(f"{url}/{target.user_id}", params=params, headers=headers).status_code == 200


def test_late_reviewer_conflict_rolls_back_task_and_review(db: Session, monkeypatch):
    target = _create_normal_user(db)
    review, status, _, media, _ = create_test_review_env(db, 1)
    aid, uid = review.annotation_id, target.user_id
    status_id = status.annotation_review_status_id
    task = Task(
        type="annotation", status="reviewed", assigner_id=1, assignee_id=1,
        annotation_id=aid, media_id=media.media_id,
    )
    db.add(task)
    db.commit()
    lock_reviews = review_repository.lock_reviews

    def claim_destination_after_check(session, keys):
        rows = lock_reviews(session, keys)
        session.add(AnnotationReview(
            annotation_id=aid, reviewer_id=uid, annotation_review_status_id=status_id,
        ))
        session.flush()
        return rows

    monkeypatch.setattr(review_repository, "lock_reviews", claim_destination_after_check)
    with Session(bind=db.connection(), join_transaction_mode="create_savepoint") as session:
        with pytest.raises(HTTPException) as error:
            review_service.update_reviews(session, {(aid, 1)}, {"reviewer_id": uid, "note": "Changed"})
        assert error.value.status_code == 409
    db.refresh(review)
    db.refresh(task)
    assert review.reviewer_id == 1 and review.note == "Test Note"
    assert task.status == "reviewed"
