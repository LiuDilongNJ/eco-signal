"""Tests for collection-project link options and incremental patch endpoints."""

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.models import (
    ProjectCollection,
    Role,
    Site,
    SiteCollection,
    SiteProject,
    UserPermission,
    UserScopeRole,
)
from tests.api.routes.test_sites import (
    create_test_collection,
    create_test_project,
    create_user_with_headers,
    grant_permission,
    link_collection_to_project,
)
from tests.utils.utils import random_lower_string


class TestCollectionProjectLinkOptions:
    """Tests for GET /collections/project-options."""

    def test_get_project_options_admin_single_and_batch_states(
        self, client: TestClient, superuser_token_headers: dict[str, str], db: Session
    ) -> None:
        """Admin receives manageable projects with current pinned first and full/partial flags."""
        suffix = random_lower_string()[:6]
        proj_current = create_test_project(db, name=f"Zulu Current {suffix}", public=True)
        proj_alpha = create_test_project(db, name=f"Alpha Shared {suffix}", public=True)
        proj_beta = create_test_project(db, name=f"Beta Partial {suffix}", public=False)
        proj_gamma = create_test_project(db, name=f"Gamma Unlinked {suffix}", public=True)

        c1 = create_test_collection(db, name=f"Col 1 {suffix}", auto_link_project=False)
        c2 = create_test_collection(db, name=f"Col 2 {suffix}", auto_link_project=False)

        link_collection_to_project(db, proj_current.project_id, c1.collection_id)
        link_collection_to_project(db, proj_current.project_id, c2.collection_id)
        link_collection_to_project(db, proj_alpha.project_id, c1.collection_id)
        link_collection_to_project(db, proj_alpha.project_id, c2.collection_id)
        link_collection_to_project(db, proj_beta.project_id, c1.collection_id)

        r = client.get(
            f"{settings.API_V1_STR}/collections/project-options",
            headers=superuser_token_headers,
            params={
                "collection_ids": f"{c1.collection_id},{c2.collection_id}",
                "project_id": proj_current.project_id,
                "name": suffix,
            },
        )
        assert r.status_code == 200
        payload = r.json()
        assert payload["code"] == 0
        data = payload["data"]

        assert data["total_count"] == 2
        assert data["selected_project_ids"] == sorted([proj_current.project_id, proj_alpha.project_id])
        assert data["partial_project_ids"] == [proj_beta.project_id]

        assert [p["project_id"] for p in data["projects"]] == [
            proj_current.project_id,
            proj_alpha.project_id,
            proj_beta.project_id,
            proj_gamma.project_id,
        ]
        by_id = {p["project_id"]: p for p in data["projects"]}
        assert by_id[proj_current.project_id]["is_current"] is True
        assert by_id[proj_current.project_id]["selected"] is True
        assert by_id[proj_current.project_id]["partial"] is False
        assert by_id[proj_beta.project_id]["public"] is False
        assert by_id[proj_beta.project_id]["selected"] is False
        assert by_id[proj_beta.project_id]["partial"] is True
        assert by_id[proj_gamma.project_id]["selected"] is False
        assert by_id[proj_gamma.project_id]["partial"] is False

    def test_get_project_options_non_admin_filters_to_writable_projects(
        self, client: TestClient, db: Session
    ) -> None:
        """Non-admin only receives projects where they have project:write."""
        user, headers = create_user_with_headers(db, client)
        proj_source = create_test_project(db, name="Link Opt Source")
        proj_writable = create_test_project(db, name="Link Opt Writable")
        proj_readonly = create_test_project(db, name="Link Opt ReadOnly")
        proj_hidden = create_test_project(db, name="Link Opt Hidden")

        col = create_test_collection(db, name="Link Opt Col", auto_link_project=False)
        link_collection_to_project(db, proj_source.project_id, col.collection_id)

        grant_permission(
            db, user.user_id, "collection", "write",
            collection_id=col.collection_id, project_id=proj_source.project_id,
        )
        grant_permission(db, user.user_id, "project", "write", project_id=proj_writable.project_id)
        grant_permission(db, user.user_id, "project", "read", project_id=proj_readonly.project_id)

        r = client.get(
            f"{settings.API_V1_STR}/collections/project-options",
            headers=headers,
            params={"collection_ids": str(col.collection_id)},
        )
        assert r.status_code == 200
        returned_ids = {p["project_id"] for p in r.json()["data"]["projects"]}
        assert proj_writable.project_id in returned_ids
        assert proj_source.project_id not in returned_ids
        assert proj_readonly.project_id not in returned_ids
        assert proj_hidden.project_id not in returned_ids

    def test_get_project_options_returns_empty_when_user_has_no_writable_projects(
        self, client: TestClient, db: Session
    ) -> None:
        """Non-admin with collection:write but zero project:write gets an empty candidate list."""
        user, headers = create_user_with_headers(db, client)
        proj = create_test_project(db, name="No Writable Target Proj")
        col = create_test_collection(db, name="No Writable Target Col", auto_link_project=False)
        link_collection_to_project(db, proj.project_id, col.collection_id)
        grant_permission(
            db, user.user_id, "collection", "write",
            collection_id=col.collection_id, project_id=proj.project_id,
        )

        r = client.get(
            f"{settings.API_V1_STR}/collections/project-options",
            headers=headers,
            params={"collection_ids": str(col.collection_id)},
        )
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["projects"] == []
        assert data["selected_project_ids"] == []
        assert data["partial_project_ids"] == []

    def test_get_project_options_forbidden_without_collection_write(
        self, client: TestClient, db: Session
    ) -> None:
        """User with only collection:read cannot view collection link options."""
        user, headers = create_user_with_headers(db, client)
        proj = create_test_project(db, name="ReadOnly Col Proj")
        proj_other = create_test_project(db, name="Separate Writable Proj")
        col = create_test_collection(db, name="ReadOnly Col", auto_link_project=False)
        link_collection_to_project(db, proj.project_id, col.collection_id)
        grant_permission(
            db, user.user_id, "collection", "read",
            collection_id=col.collection_id, project_id=proj.project_id,
        )
        grant_permission(db, user.user_id, "project", "write", project_id=proj_other.project_id)

        r = client.get(
            f"{settings.API_V1_STR}/collections/project-options",
            headers=headers,
            params={"collection_ids": str(col.collection_id)},
        )
        assert r.status_code == 403

    def test_get_project_options_missing_or_invalid_collection_ids(
        self, client: TestClient, superuser_token_headers: dict[str, str]
    ) -> None:
        """Nonexistent collection ID returns 404; invalid CSV returns 422."""
        r_missing = client.get(
            f"{settings.API_V1_STR}/collections/project-options",
            headers=superuser_token_headers,
            params={"collection_ids": "999999"},
        )
        assert r_missing.status_code == 404

        r_invalid = client.get(
            f"{settings.API_V1_STR}/collections/project-options",
            headers=superuser_token_headers,
            params={"collection_ids": "abc,0"},
        )
        assert r_invalid.status_code == 422


class TestCollectionProjectLinksPatch:
    """Tests for PATCH /collections/projects."""

    def test_link_newly_created_collection_to_another_project(
        self, client: TestClient, db: Session
    ) -> None:
        """User who manages Project A and Project B can link a new collection created in A to B."""
        user, headers = create_user_with_headers(db, client)
        proj_a = create_test_project(db, name="Origin Project A", public=True)
        proj_b = create_test_project(db, name="Target Project B", public=True)
        grant_permission(db, user.user_id, "project", "write", project_id=proj_a.project_id)
        grant_permission(db, user.user_id, "project", "write", project_id=proj_b.project_id)

        create_res = client.post(
            f"{settings.API_V1_STR}/collections",
            headers=headers,
            params={"project_id": proj_a.project_id},
            json={"name": "New Collection In A"},
        )
        assert create_res.status_code == 201
        collection_id = create_res.json()["data"]["collection_id"]

        patch_res = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=headers,
            json={
                "collection_ids": [collection_id],
                "add_project_ids": [proj_b.project_id],
                "remove_project_ids": [],
            },
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["data"]["updated_count"] == 1

        linked_pids = sorted(
            db.exec(
                select(ProjectCollection.project_id).where(
                    ProjectCollection.collection_id == collection_id
                )
            ).all()
        )
        assert linked_pids == sorted([proj_a.project_id, proj_b.project_id])

    def test_batch_patch_preserves_unmentioned_links_and_is_idempotent(
        self, client: TestClient, superuser_token_headers: dict[str, str], db: Session
    ) -> None:
        """Batch patch adds and removes requested links while keeping unmentioned links intact."""
        proj_keep = create_test_project(db, name="Keep Project")
        proj_add = create_test_project(db, name="Add Project")
        proj_remove = create_test_project(db, name="Remove Project")

        c1 = create_test_collection(db, name="Batch Col 1", auto_link_project=False)
        c2 = create_test_collection(db, name="Batch Col 2", auto_link_project=False)

        link_collection_to_project(db, proj_keep.project_id, c1.collection_id)
        link_collection_to_project(db, proj_keep.project_id, c2.collection_id)
        link_collection_to_project(db, proj_add.project_id, c1.collection_id)
        link_collection_to_project(db, proj_remove.project_id, c1.collection_id)

        r = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [c1.collection_id, c2.collection_id],
                "add_project_ids": [proj_add.project_id],
                "remove_project_ids": [proj_remove.project_id],
            },
        )
        assert r.status_code == 200
        assert r.json()["data"]["updated_count"] == 2

        for cid in (c1.collection_id, c2.collection_id):
            pids = sorted(
                db.exec(
                    select(ProjectCollection.project_id).where(
                        ProjectCollection.collection_id == cid
                    )
                ).all()
            )
            assert pids == sorted([proj_keep.project_id, proj_add.project_id])

    def test_patch_allows_unlinking_all_projects(
        self, client: TestClient, db: Session
    ) -> None:
        """Collections may be unlinked down to zero projects without blocking."""
        user, headers = create_user_with_headers(db, client)
        proj = create_test_project(db, name="Only Project")
        col = create_test_collection(db, name="Unlinkable Col", auto_link_project=False)
        link_collection_to_project(db, proj.project_id, col.collection_id)
        grant_permission(db, user.user_id, "project", "write", project_id=proj.project_id)

        r = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=headers,
            json={
                "collection_ids": [col.collection_id],
                "add_project_ids": [],
                "remove_project_ids": [proj.project_id],
            },
        )
        assert r.status_code == 200
        remaining = db.exec(
            select(ProjectCollection).where(ProjectCollection.collection_id == col.collection_id)
        ).all()
        assert remaining == []

    def test_patch_noop_when_links_already_in_requested_state(
        self, client: TestClient, superuser_token_headers: dict[str, str], db: Session
    ) -> None:
        """Idempotent patch with no effective diff returns 200 and preserves links."""
        proj_linked = create_test_project(db, name="Already Linked Proj")
        proj_unlinked = create_test_project(db, name="Already Unlinked Proj")
        col = create_test_collection(db, name="Noop Col", auto_link_project=False)
        link_collection_to_project(db, proj_linked.project_id, col.collection_id)

        r = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [col.collection_id],
                "add_project_ids": [proj_linked.project_id],
                "remove_project_ids": [proj_unlinked.project_id],
            },
        )
        assert r.status_code == 200
        assert r.json()["data"]["updated_count"] == 1
        linked_pids = db.exec(
            select(ProjectCollection.project_id).where(
                ProjectCollection.collection_id == col.collection_id
            )
        ).all()
        assert linked_pids == [proj_linked.project_id]

    def test_patch_propagates_project_linked_sites_and_cleans_removed_permissions(
        self, client: TestClient, superuser_token_headers: dict[str, str], db: Session
    ) -> None:
        """Adding links propagates SiteProject sites; removing links deletes scoped permissions."""
        user, _ = create_user_with_headers(db, client)
        proj_old = create_test_project(db, name="Old Cleanup Project")
        proj_new = create_test_project(db, name="New Site Inherit Project")
        col = create_test_collection(db, name="Side Effect Col", auto_link_project=False)
        link_collection_to_project(db, proj_old.project_id, col.collection_id)

        site = Site(name=f"Site {random_lower_string()[:8]}", creator_id=1, gadm0="DefaultLand")
        db.add(site)
        db.commit()
        db.refresh(site)
        db.add(SiteProject(site_id=site.site_id, project_id=proj_new.project_id))

        grant_permission(
            db, user.user_id, "collection", "write",
            collection_id=col.collection_id, project_id=proj_old.project_id,
        )
        role = db.exec(select(Role)).first()
        assert role is not None
        db.add(
            UserScopeRole(
                user_id=user.user_id,
                project_id=proj_old.project_id,
                collection_id=col.collection_id,
                role_id=role.role_id,
            )
        )
        db.commit()

        r = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [col.collection_id],
                "add_project_ids": [proj_new.project_id],
                "remove_project_ids": [proj_old.project_id],
            },
        )
        assert r.status_code == 200

        inherited_sites = db.exec(
            select(SiteCollection).where(
                SiteCollection.site_id == site.site_id,
                SiteCollection.collection_id == col.collection_id,
            )
        ).all()
        assert len(inherited_sites) == 1

        remaining_perms = db.exec(
            select(UserPermission).where(
                UserPermission.user_id == user.user_id,
                UserPermission.project_id == proj_old.project_id,
                UserPermission.collection_id == col.collection_id,
            )
        ).all()
        remaining_roles = db.exec(
            select(UserScopeRole).where(
                UserScopeRole.user_id == user.user_id,
                UserScopeRole.project_id == proj_old.project_id,
                UserScopeRole.collection_id == col.collection_id,
            )
        ).all()
        assert remaining_perms == []
        assert remaining_roles == []

    def test_patch_rejects_public_collection_for_private_project_atomically(
        self, client: TestClient, superuser_token_headers: dict[str, str], db: Session
    ) -> None:
        """Adding a public collection to a private project fails with 400 and makes no partial changes."""
        proj_origin = create_test_project(db, name="Public Origin", public=True)
        proj_public = create_test_project(db, name="Public Target", public=True)
        proj_private = create_test_project(db, name="Private Target", public=False)
        public_col = create_test_collection(
            db, name="Public Col", public_access=True, auto_link_project=False
        )
        link_collection_to_project(db, proj_origin.project_id, public_col.collection_id)

        r_fail = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [public_col.collection_id],
                "add_project_ids": [proj_public.project_id, proj_private.project_id],
                "remove_project_ids": [],
            },
        )
        assert r_fail.status_code == 400
        assert (
            r_fail.json()["message"]
            == f"Cannot add public collection(s) to a private project: [{public_col.collection_id}]"
        )

        # Ensure proj_public was not linked either when batch fails.
        linked_pids = db.exec(
            select(ProjectCollection.project_id).where(
                ProjectCollection.collection_id == public_col.collection_id
            )
        ).all()
        assert linked_pids == [proj_origin.project_id]

        r_ok = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [public_col.collection_id],
                "add_project_ids": [proj_public.project_id],
                "remove_project_ids": [],
            },
        )
        assert r_ok.status_code == 200

    def test_patch_forbidden_without_collection_and_project_write(
        self, client: TestClient, db: Session
    ) -> None:
        """Both source collection:write and target project:write are required."""
        user, headers = create_user_with_headers(db, client)
        proj_source = create_test_project(db, name="Auth Source Proj")
        proj_writable = create_test_project(db, name="Auth Writable Proj")
        proj_readonly = create_test_project(db, name="Auth ReadOnly Proj")
        col_writable = create_test_collection(db, name="Auth Writable Col", auto_link_project=False)
        col_readonly = create_test_collection(db, name="Auth ReadOnly Col", auto_link_project=False)
        link_collection_to_project(db, proj_source.project_id, col_writable.collection_id)
        link_collection_to_project(db, proj_source.project_id, col_readonly.collection_id)

        grant_permission(
            db, user.user_id, "collection", "write",
            collection_id=col_writable.collection_id, project_id=proj_source.project_id,
        )
        grant_permission(
            db, user.user_id, "collection", "read",
            collection_id=col_readonly.collection_id, project_id=proj_source.project_id,
        )
        grant_permission(db, user.user_id, "project", "write", project_id=proj_writable.project_id)
        grant_permission(db, user.user_id, "project", "read", project_id=proj_readonly.project_id)

        r_bad_col = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=headers,
            json={
                "collection_ids": [col_readonly.collection_id],
                "add_project_ids": [proj_writable.project_id],
                "remove_project_ids": [],
            },
        )
        assert r_bad_col.status_code == 403

        r_bad_proj = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=headers,
            json={
                "collection_ids": [col_writable.collection_id],
                "add_project_ids": [proj_readonly.project_id],
                "remove_project_ids": [],
            },
        )
        assert r_bad_proj.status_code == 403

    def test_patch_validation_and_missing_entities(
        self, client: TestClient, superuser_token_headers: dict[str, str], db: Session
    ) -> None:
        """Empty lists or overlap -> 422; missing project -> 400; missing collection -> 404."""
        proj = create_test_project(db, name="Validation Proj")
        col = create_test_collection(db, name="Validation Col", auto_link_project=False)
        link_collection_to_project(db, proj.project_id, col.collection_id)

        r_empty = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={"collection_ids": [col.collection_id], "add_project_ids": [], "remove_project_ids": []},
        )
        assert r_empty.status_code == 422

        r_overlap = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [col.collection_id],
                "add_project_ids": [proj.project_id],
                "remove_project_ids": [proj.project_id],
            },
        )
        assert r_overlap.status_code == 422

        r_missing_proj = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [col.collection_id],
                "add_project_ids": [999999],
                "remove_project_ids": [],
            },
        )
        assert r_missing_proj.status_code == 400

        r_missing_col = client.patch(
            f"{settings.API_V1_STR}/collections/projects",
            headers=superuser_token_headers,
            json={
                "collection_ids": [999999],
                "add_project_ids": [proj.project_id],
                "remove_project_ids": [],
            },
        )
        assert r_missing_col.status_code == 404


class TestCollectionLinkCapability:
    """Tests for capabilities.link on GET /collections."""

    def test_collection_link_capability_by_permissions(
        self, client: TestClient, superuser_token_headers: dict[str, str], db: Session
    ) -> None:
        """Link capability requires collection:write plus at least one writable project (or admin)."""
        proj = create_test_project(db, name="Cap Proj")
        col = create_test_collection(db, name="Cap Col", auto_link_project=False)
        link_collection_to_project(db, proj.project_id, col.collection_id)

        # Admin always gets link=True
        r_admin = client.get(
            f"{settings.API_V1_STR}/collections",
            headers=superuser_token_headers,
            params={"collection_id": col.collection_id},
        )
        assert r_admin.status_code == 200
        assert r_admin.json()["data"][0]["capabilities"]["link"] is True

        # User with only collection:write (no project:write anywhere) gets link=False
        col_only_user, col_only_headers = create_user_with_headers(db, client)
        grant_permission(
            db, col_only_user.user_id, "collection", "write",
            collection_id=col.collection_id, project_id=proj.project_id,
        )
        r_col_only = client.get(
            f"{settings.API_V1_STR}/collections",
            headers=col_only_headers,
            params={"collection_id": col.collection_id},
        )
        assert r_col_only.status_code == 200
        assert r_col_only.json()["data"][0]["capabilities"]["link"] is False

        # Adding project:write on another project enables link=True
        other_proj = create_test_project(db, name="Cap Other Proj")
        grant_permission(
            db, col_only_user.user_id, "project", "write",
            project_id=other_proj.project_id,
        )
        r_both = client.get(
            f"{settings.API_V1_STR}/collections",
            headers=col_only_headers,
            params={"collection_id": col.collection_id},
        )
        assert r_both.status_code == 200
        assert r_both.json()["data"][0]["capabilities"]["link"] is True
