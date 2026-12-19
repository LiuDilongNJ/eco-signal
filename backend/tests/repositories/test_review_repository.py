from app.models.user import User
from app.repositories.review_repository import review_repository


def test_reviewer_name_filter_matches_display_name_case_insensitively() -> None:
    query = review_repository._build_list_query(
        is_admin=True, filters={"reviewer_name": "Admini"}
    )
    assert query.whereclause.compare(User.name.ilike("%Admini%"))
