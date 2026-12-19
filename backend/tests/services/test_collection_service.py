from unittest.mock import Mock

import pytest
from sqlmodel import Session

from app.models import Collection
from app.schemas.collection import CollectionUpdate
from app.services import collection_service


def test_update_collections_rolls_back_on_commit_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    session = Mock(spec=Session)
    session.commit.side_effect = RuntimeError("Commit failed")
    record = Collection(collection_id=5, name="Forest", creator_id=8)
    candidates = Mock(return_value=[{"user_id": 12, "name": "Sam"}])
    monkeypatch.setattr(collection_service.collection_repository, "creator_options", candidates)
    with pytest.raises(RuntimeError, match="Commit failed"):
        collection_service.update_collections(session, {5: record}, {5: {2}}, CollectionUpdate(creator_id=12))
    candidates.assert_called_once_with(session, {5: {2}}, 12)
    session.rollback.assert_called_once()
