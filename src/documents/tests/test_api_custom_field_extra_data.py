import pytest
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import CustomField
from paperless_testing.http import send_json


class TestCustomFieldExtraData:
    @pytest.mark.parametrize("extra_data", [[1], "text", 5, True])
    def test_extra_data_that_is_not_an_object_is_a_400(
        self,
        admin_client: APIClient,
        extra_data: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A custom field is created with extra data that is not an object
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/custom_fields/",
            {"name": "field", "data_type": "string", "extra_data": extra_data},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "extra_data" in response.data

    @pytest.mark.parametrize("extra_data", [None, {}])
    def test_null_or_empty_extra_data_is_accepted(
        self,
        admin_client: APIClient,
        extra_data: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A string custom field has null or empty extra data
        THEN:
            - It is created
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/custom_fields/",
            {"name": "field", "data_type": "string", "extra_data": extra_data},
        )

        assert response.status_code == status.HTTP_201_CREATED

    @pytest.mark.parametrize(
        ("extra_data", "term"),
        [
            pytest.param([1], "1", id="list"),
            pytest.param(
                {"select_options": [1, "x"]},
                "select",
                id="options-not-objects",
            ),
            pytest.param(
                {"select_options": None, "note": "zzz"},
                "zzz",
                id="options-null",
            ),
            pytest.param(
                {"select_options": 5, "note": "zzz"},
                "zzz",
                id="options-a-number",
            ),
            pytest.param(
                {"select_options": [{"label": None, "id": "zzz"}]},
                "zzz",
                id="label-missing",
            ),
            pytest.param(
                {"select_options": [{"label": 5, "id": "zzz"}]},
                "zzz",
                id="label-not-a-string",
            ),
        ],
    )
    def test_the_deprecated_custom_fields_filter_survives_odd_stored_data(
        self,
        admin_client: APIClient,
        db: None,
        extra_data: object,
        term: str,
    ) -> None:
        """
        GIVEN:
            - A custom field whose stored extra data an older version allowed
        WHEN:
            - Documents are filtered with the deprecated custom_fields__icontains
        THEN:
            - The request succeeds
        """
        CustomField.objects.create(
            name="legacy",
            data_type=CustomField.FieldDataType.SELECT,
            extra_data=extra_data,
        )

        response = admin_client.get(
            "/api/documents/",
            {"custom_fields__icontains": term},
        )

        assert response.status_code == status.HTTP_200_OK
