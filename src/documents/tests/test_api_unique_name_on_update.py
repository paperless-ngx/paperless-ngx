import pytest
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient

from paperless_testing.factories import CorrespondentFactory
from paperless_testing.factories import SavedViewFactory


class TestUniqueNameOnUpdate:
    @pytest.mark.parametrize(
        "owner_kind",
        [
            pytest.param("owned", id="owned"),
            pytest.param("unowned", id="unowned"),
        ],
    )
    def test_patching_to_an_existing_name_is_a_400(
        self,
        admin_client: APIClient,
        admin_user: User,
        owner_kind: str,
    ) -> None:
        """
        GIVEN:
            - Two correspondents with the same owner, or none
        WHEN:
            - One is patched to the other's name without mentioning the owner
        THEN:
            - The response is a 400, as it is when creating a duplicate
        """
        owner = admin_user if owner_kind == "owned" else None
        CorrespondentFactory.create(name="taken", owner=owner)
        other = CorrespondentFactory.create(name="free", owner=owner)

        response = admin_client.patch(
            f"/api/correspondents/{other.pk}/",
            {"name": "taken"},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        other.refresh_from_db()
        assert other.name == "free"

    def test_the_same_name_under_a_different_owner_is_allowed(
        self,
        admin_client: APIClient,
        admin_user: User,
        regular_user: User,
    ) -> None:
        """
        GIVEN:
            - Correspondents with the same name but different owners are allowed
        WHEN:
            - One correspondent is renamed to a name another owner already uses
        THEN:
            - The request succeeds
        """
        CorrespondentFactory.create(name="shared name", owner=regular_user)
        mine = CorrespondentFactory.create(name="mine", owner=admin_user)

        response = admin_client.patch(
            f"/api/correspondents/{mine.pk}/",
            {"name": "shared name"},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK

    def test_saving_another_field_of_a_legacy_duplicate_still_works(
        self,
        admin_client: APIClient,
        admin_user: User,
    ) -> None:
        """
        GIVEN:
            - Two saved views with the same name and owner, which the database
              allows and an older version could create
        WHEN:
            - One is patched without changing its name, or with the name it already has
        THEN:
            - Both requests succeed, and renaming it to a free name works too
        """
        view = SavedViewFactory.create(name="dup", owner=admin_user)
        SavedViewFactory.create(name="dup", owner=admin_user)

        other_field = admin_client.patch(
            f"/api/saved_views/{view.pk}/",
            {"sort_reverse": True},
            format="json",
        )
        same_name = admin_client.patch(
            f"/api/saved_views/{view.pk}/",
            {"name": "dup", "sort_reverse": False},
            format="json",
        )
        renamed = admin_client.patch(
            f"/api/saved_views/{view.pk}/",
            {"name": "unique now"},
            format="json",
        )

        assert other_field.status_code == status.HTTP_200_OK
        assert same_name.status_code == status.HTTP_200_OK
        assert renamed.status_code == status.HTTP_200_OK

    def test_a_new_duplicate_saved_view_name_is_a_400(
        self,
        admin_client: APIClient,
        admin_user: User,
    ) -> None:
        """
        GIVEN:
            - Two saved views with different names
        WHEN:
            - One is renamed to the other's name
        THEN:
            - The response is a 400
        """
        SavedViewFactory.create(name="taken", owner=admin_user)
        other = SavedViewFactory.create(name="free", owner=admin_user)

        response = admin_client.patch(
            f"/api/saved_views/{other.pk}/",
            {"name": "taken"},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
