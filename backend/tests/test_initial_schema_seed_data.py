from pathlib import Path

from app.core.db import SEEDED_ADMIN_PASSWORD


def test_project_seed_data_uses_empty_string_for_url() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    data_sql = repo_root / "app" / "alembic" / "data.sql"
    content = data_sql.read_text(encoding="utf-8")

    assert "INSERT INTO project (project_id, name, creator_id, url, description, description_short, public, active)" in content
    assert "VALUES (1, 'Demo Project', 1, '', 'This is a demo project." in content


def test_project_table_defaults_url_to_empty_string() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    app_sql = repo_root / "app" / "alembic" / "app.sql"
    content = app_sql.read_text(encoding="utf-8")

    assert "url VARCHAR(255) NOT NULL DEFAULT ''" in content


def test_seeded_admin_password_matches_data_sql() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    data_sql = repo_root / "app" / "alembic" / "data.sql"
    content = data_sql.read_text(encoding="utf-8")

    assert 'INSERT INTO "user" (user_id, role_id, username, password, name, orcid, email, active)' in content
    assert f"VALUES (1, 1, 'admin', '{SEEDED_ADMIN_PASSWORD}'" in content
