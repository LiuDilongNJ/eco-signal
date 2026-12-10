"""Unit tests for core/db.py init_db branches (lines 21-22, 28-34)."""
from unittest.mock import MagicMock, patch

from app.core.db import SEEDED_ADMIN_PASSWORD, init_db


def test_init_db_creates_admin_role_when_missing():
    """init_db creates the admin role when it does not exist."""
    mock_session = MagicMock()

    # First exec: admin_role not found; second exec: user not found
    mock_session.exec.return_value.first.side_effect = [None, MagicMock()]

    with patch("app.core.db.role_repository") as mock_role_repo:
        mock_admin_role = MagicMock()
        mock_admin_role.role_id = 99
        mock_role_repo.create.return_value = mock_admin_role

        init_db(mock_session)

    mock_role_repo.create.assert_called_once()


def test_init_db_reuses_existing_admin_role():
    """init_db skips role creation when admin role already exists."""
    mock_session = MagicMock()
    existing_role = MagicMock()
    existing_role.role_id = 1

    # First exec: role found; second exec: user found
    mock_session.exec.return_value.first.side_effect = [existing_role, MagicMock()]

    with patch("app.core.db.role_repository") as mock_role_repo:
        init_db(mock_session)

    mock_role_repo.create.assert_not_called()


def test_init_db_updates_existing_user1_when_superuser_missing():
    """When superuser login not found but user id=1 exists, updates that user."""
    mock_session = MagicMock()
    existing_role = MagicMock()
    existing_role.role_id = 1

    # First exec: role exists; second exec: no user with superuser username
    mock_session.exec.return_value.first.side_effect = [existing_role, None]

    # session.get(User, 1) returns a user
    existing_user = MagicMock()
    existing_user.password = SEEDED_ADMIN_PASSWORD
    mock_session.get.return_value = existing_user

    with patch("app.core.db.role_repository"), patch(
        "app.core.db.settings.FIRST_SUPERUSER",
        "admin",
    ), patch("app.core.db.settings.FIRST_SUPERUSER_PASSWORD", "new-secret"), patch(
        "app.core.db.get_password_hash",
        return_value="hashed_pw",
    ):
        init_db(mock_session)

    assert existing_user.username == "admin"
    assert existing_user.password == "hashed_pw"
    assert existing_user.role_id == 1
    mock_session.add.assert_called_with(existing_user)
    mock_session.commit.assert_called_once()


def test_init_db_updates_existing_superuser_to_configured_password():
    """When the seeded admin user already exists, init_db should update it with the configured superuser credentials."""
    mock_session = MagicMock()
    existing_role = MagicMock()
    existing_role.role_id = 1
    existing_user = MagicMock()
    existing_user.password = SEEDED_ADMIN_PASSWORD

    mock_session.exec.return_value.first.side_effect = [existing_role, existing_user]

    with patch("app.core.db.role_repository"), patch(
        "app.core.db.settings.FIRST_SUPERUSER",
        "admin",
    ), patch("app.core.db.settings.FIRST_SUPERUSER_PASSWORD", "new-secret"), patch(
        "app.core.db.get_password_hash",
        return_value="hashed_pw",
    ) as mock_hash:
        init_db(mock_session)

    mock_hash.assert_called_once_with("new-secret")
    assert existing_user.username == "admin"
    assert existing_user.password == "hashed_pw"
    assert existing_user.role_id == 1
    mock_session.add.assert_called_with(existing_user)
    mock_session.commit.assert_called_once()


def test_init_db_updates_existing_superuser_when_password_empty():
    """When the admin user has an empty password, init_db applies the configured password."""
    mock_session = MagicMock()
    existing_role = MagicMock()
    existing_role.role_id = 1
    existing_user = MagicMock()
    existing_user.password = ""

    mock_session.exec.return_value.first.side_effect = [existing_role, existing_user]

    with patch("app.core.db.role_repository"), patch(
        "app.core.db.settings.FIRST_SUPERUSER",
        "admin",
    ), patch("app.core.db.settings.FIRST_SUPERUSER_PASSWORD", "new-secret"), patch(
        "app.core.db.get_password_hash",
        return_value="hashed_pw",
    ) as mock_hash:
        init_db(mock_session)

    mock_hash.assert_called_once_with("new-secret")
    assert existing_user.password == "hashed_pw"
    mock_session.add.assert_called_with(existing_user)
    mock_session.commit.assert_called_once()


def test_init_db_preserves_custom_password_on_restart():
    """When the admin password has been changed from the seeded default, init_db must not overwrite it."""
    mock_session = MagicMock()
    existing_role = MagicMock()
    existing_role.role_id = 1
    existing_user = MagicMock()
    existing_user.username = "custom_admin"
    existing_user.password = "custom-hashed-password"
    existing_user.role_id = 1

    mock_session.exec.return_value.first.side_effect = [existing_role, existing_user]

    with patch("app.core.db.role_repository"), patch(
        "app.core.db.settings.FIRST_SUPERUSER",
        "admin",
    ), patch("app.core.db.settings.FIRST_SUPERUSER_PASSWORD", "new-secret"), patch(
        "app.core.db.get_password_hash",
    ) as mock_hash:
        init_db(mock_session)

    mock_hash.assert_not_called()
    assert existing_user.username == "custom_admin"
    assert existing_user.password == "custom-hashed-password"
    mock_session.add.assert_not_called()
    mock_session.commit.assert_not_called()


def test_init_db_preserves_user1_custom_password_when_superuser_username_differs():
    """When falling back to user id=1, init_db must preserve a customized password and username."""
    mock_session = MagicMock()
    existing_role = MagicMock()
    existing_role.role_id = 1
    existing_user = MagicMock()
    existing_user.username = "renamed_admin"
    existing_user.password = "custom-hashed-password"
    existing_user.role_id = 1

    mock_session.exec.return_value.first.side_effect = [existing_role, None]
    mock_session.get.return_value = existing_user

    with patch("app.core.db.role_repository"), patch(
        "app.core.db.settings.FIRST_SUPERUSER",
        "admin",
    ), patch("app.core.db.settings.FIRST_SUPERUSER_PASSWORD", "new-secret"), patch(
        "app.core.db.get_password_hash",
    ) as mock_hash:
        init_db(mock_session)

    mock_hash.assert_not_called()
    assert existing_user.username == "renamed_admin"
    assert existing_user.password == "custom-hashed-password"
    mock_session.add.assert_not_called()
    mock_session.commit.assert_not_called()


def test_init_db_does_nothing_when_both_missing():
    """When superuser not found and no user id=1, no updates are made."""
    mock_session = MagicMock()
    existing_role = MagicMock()
    existing_role.role_id = 1

    mock_session.exec.return_value.first.side_effect = [existing_role, None]
    mock_session.get.return_value = None  # no user with id=1

    with patch("app.core.db.role_repository"):
        init_db(mock_session)

    mock_session.add.assert_not_called()


def test_sync_db_sequences_skips_non_postgresql():
    """sync_db_sequences skips execution if dialect is not postgresql."""
    mock_session = MagicMock()
    mock_bind = MagicMock()
    mock_bind.dialect.name = "sqlite"
    mock_session.get_bind.return_value = mock_bind

    from app.core.db import sync_db_sequences
    sync_db_sequences(mock_session)

    mock_session.exec.assert_not_called()
    mock_session.commit.assert_not_called()


def test_sync_db_sequences_skips_when_bind_is_none():
    """sync_db_sequences skips execution if session has no bind."""
    mock_session = MagicMock()
    mock_session.get_bind.return_value = None

    from app.core.db import sync_db_sequences
    sync_db_sequences(mock_session)

    mock_session.exec.assert_not_called()
    mock_session.commit.assert_not_called()


def test_sync_db_sequences_executes_on_postgresql():
    """sync_db_sequences executes the reset SQL and commits on PostgreSQL."""
    mock_session = MagicMock()
    mock_bind = MagicMock()
    mock_bind.dialect.name = "postgresql"
    mock_session.get_bind.return_value = mock_bind

    from app.core.db import sync_db_sequences
    sync_db_sequences(mock_session)

    mock_session.exec.assert_called_once()
    mock_session.commit.assert_called_once()

