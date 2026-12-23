import pytest
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import CustomField
from documents.models import SavedView


class TestSavedViewDisplayFields:
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(["custom_field_abc"], id="no-id"),
            pytest.param(["custom_field_"], id="empty-id"),
            pytest.param(["xcustom_field_{id}"], id="prefixed"),
            pytest.param(["custom_field_{id}x"], id="suffixed"),
            pytest.param([1], id="not-a-string"),
        ],
    )
    def test_malformed_display_fields_are_a_400(
        self,
        admin_client: APIClient,
        admin_user: User,
        value: object,
    ) -> None:
        """
        GIVEN:
            - A saved view and a custom field
        WHEN:
            - Its display fields are patched to something that names no field
        THEN:
            - The response is a 400 and the stored display fields are unchanged
        """
        custom_field = CustomField.objects.create(
            name="cf",
            data_type=CustomField.FieldDataType.STRING,
        )
        view = SavedView.objects.create(
            name="view",
            owner=admin_user,
            sort_field="created",
            display_fields=["title"],
        )
        if isinstance(value, list):
            value = [
                item.format(id=custom_field.pk) if isinstance(item, str) else item
                for item in value
            ]

        response = admin_client.patch(
            f"/api/saved_views/{view.pk}/",
            {"display_fields": value},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        view.refresh_from_db()
        assert view.display_fields == ["title"]

    def test_a_custom_field_display_name_is_accepted(
        self,
        admin_client: APIClient,
        admin_user: User,
    ) -> None:
        custom_field = CustomField.objects.create(
            name="cf",
            data_type=CustomField.FieldDataType.STRING,
        )
        view = SavedView.objects.create(
            name="view",
            owner=admin_user,
            sort_field="created",
        )

        response = admin_client.patch(
            f"/api/saved_views/{view.pk}/",
            {"display_fields": ["title", f"custom_field_{custom_field.pk}"]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
