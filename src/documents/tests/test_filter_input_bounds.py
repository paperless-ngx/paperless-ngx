from unittest import mock

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import Document
from documents.models import Tag
from paperless_testing.factories import CorrespondentFactory
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import TagFactory

HUGE = 2**63  # one above the largest signed 64 bit integer


class TestFilterInputBounds:
    @pytest.mark.parametrize(
        ("path", "query"),
        [
            pytest.param("/api/tags/", f"id__in={HUGE}", id="tags-id-in"),
            pytest.param("/api/tags/", f"id={HUGE}", id="tags-id-exact"),
            pytest.param("/api/tags/", f"id__in=1,{HUGE}", id="tags-id-in-mixed"),
            pytest.param("/api/documents/", f"id__in={HUGE}", id="documents-id-in"),
            pytest.param("/api/documents/", "created__year=0", id="year-zero"),
            pytest.param("/api/documents/", "created__year=10000", id="year-too-big"),
            pytest.param("/api/documents/", "created__month=13", id="month-13"),
            pytest.param("/api/documents/", "created__day=0", id="day-zero"),
            pytest.param(
                "/api/documents/",
                "created__year=-10000000000000000",
                id="year-hugely-negative",
            ),
            pytest.param(
                "/api/documents/",
                "added__gt=2024-01-01T00:00:00%2B16:29",
                id="offset-too-large",
            ),
            pytest.param(
                "/api/documents/",
                "added__gt=0001-01-01T00:00:00%2B05:00",
                id="utc-conversion-overflows",
            ),
            pytest.param("/api/share_links/", "created__year=0", id="share-links-year"),
            pytest.param(
                "/api/share_links/",
                f"expiration__day={HUGE}",
                id="share-links-day",
            ),
            pytest.param(
                "/api/share_link_bundles/",
                "expiration__year=100000000000000000",
                id="bundles-year",
            ),
            pytest.param(
                "/api/tasks/",
                "date_created_after=2024-01-01T00:00:00%2B16:29",
                id="tasks-offset",
            ),
            pytest.param(
                "/api/documents/",
                "ordering=custom_field_abc",
                id="ordering-not-a-number",
            ),
            pytest.param(
                "/api/documents/",
                f"ordering=custom_field_{HUGE}",
                id="ordering-out-of-range",
            ),
        ],
    )
    def test_out_of_range_value_is_a_400(
        self,
        admin_client: APIClient,
        path: str,
        query: str,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A filter or ordering value outside what the database can hold is sent
        THEN:
            - The response is a 400, not a server error
        """
        response = admin_client.get(f"{path}?{query}")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize(
        ("path", "query"),
        [
            pytest.param("/api/documents/", f"tags__id__all={HUGE}", id="tags-all"),
            pytest.param("/api/documents/", f"tags__id__in={HUGE}", id="tags-in"),
            pytest.param(
                "/api/share_link_bundles/",
                f"documents={HUGE}",
                id="bundle-documents",
            ),
        ],
    )
    def test_id_list_with_an_impossible_id_matches_nothing(
        self,
        admin_client: APIClient,
        path: str,
        query: str,
    ) -> None:
        """
        GIVEN:
            - A document that has a tag
        WHEN:
            - An id list filter includes an id that no row can have
        THEN:
            - The request succeeds and nothing matches
        """
        document = DocumentFactory.create()
        document.tags.add(TagFactory.create())

        response = admin_client.get(f"{path}?{query}")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 0

    @pytest.mark.parametrize(
        ("path", "query"),
        [
            pytest.param("/api/tags/", "id__in=1,2", id="id-in"),
            pytest.param("/api/documents/", "created__year=2024", id="year"),
            pytest.param("/api/documents/", "created__year=9999", id="year-max"),
            pytest.param("/api/documents/", "created__month=12", id="month"),
            pytest.param("/api/documents/", "created__day=31", id="day"),
            pytest.param(
                "/api/documents/",
                "added__gt=2024-01-01T00:00:00%2B14:00",
                id="offset-at-the-limit",
            ),
            pytest.param(
                "/api/documents/",
                "added__gt=2024-01-01T00:00:00-12:00",
                id="negative-offset",
            ),
            pytest.param("/api/tasks/", "date_created_after=2024-01-01", id="tasks"),
        ],
    )
    def test_in_range_values_still_work(
        self,
        admin_client: APIClient,
        path: str,
        query: str,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - Filters with ordinary values are sent
        THEN:
            - The request succeeds
        """
        response = admin_client.get(f"{path}?{query}")

        assert response.status_code == status.HTTP_200_OK


class TestDatetimeYearBounds:
    @pytest.mark.parametrize("timezone_name", ["Europe/Berlin", "America/New_York"])
    @pytest.mark.parametrize("year", [1, 9999])
    def test_first_and_last_year_of_a_datetime_is_a_400(
        self,
        admin_client: APIClient,
        settings,
        timezone_name: str,
        year: int,
    ) -> None:
        """
        GIVEN:
            - A deployment in a timezone other than UTC
        WHEN:
            - A datetime field is filtered by the first or last year
        THEN:
            - The response is a 400, as the year boundary overflows when converted
              to UTC
        """
        settings.TIME_ZONE = timezone_name

        response = admin_client.get(f"/api/documents/?added__year={year}")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("timezone_name", ["Europe/Berlin", "America/New_York"])
    @pytest.mark.parametrize(
        ("field", "year"),
        [("added", 2), ("added", 9998), ("created", 1), ("created", 9999)],
    )
    def test_supported_years_succeed(
        self,
        admin_client: APIClient,
        settings,
        timezone_name: str,
        field: str,
        year: int,
    ) -> None:
        """
        GIVEN:
            - A deployment in a timezone other than UTC
        WHEN:
            - A datetime field is filtered by a year inside the supported range, or
              a date only field by any year
        THEN:
            - The request succeeds
        """
        settings.TIME_ZONE = timezone_name

        response = admin_client.get(f"/api/documents/?{field}__year={year}")

        assert response.status_code == status.HTTP_200_OK


class TestFilterValueParsing:
    @pytest.mark.parametrize("value", ["1", "0"])
    def test_isnull_accepts_numeric_booleans(
        self,
        admin_client: APIClient,
        value: str,
    ) -> None:
        """
        GIVEN:
            - A document with a correspondent and one without
        WHEN:
            - A generated isnull filter is given 1 or 0, as the UI sends
        THEN:
            - Only the matching document is returned
        """
        with_correspondent = DocumentFactory.create(
            correspondent=CorrespondentFactory.create(),
        )
        without_correspondent = DocumentFactory.create()

        response = admin_client.get(f"/api/documents/?correspondent__isnull={value}")

        assert response.status_code == status.HTTP_200_OK
        expected = without_correspondent if value == "1" else with_correspondent
        assert [r["id"] for r in response.json()["results"]] == [expected.pk]

    def test_datetime_filter_rejects_locale_formats(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A datetime filter is given a day first or month first date
        THEN:
            - The response is a 400, only ISO 8601 is accepted
        """
        response = admin_client.get("/api/documents/?added__gt=01/02/2024 10:00")

        assert response.status_code == status.HTTP_400_BAD_REQUEST


class TestBulkSelectionRejectsInvalidFilters:
    @pytest.mark.parametrize(
        "filters",
        [{"id__in": str(HUGE)}, {"created__year": "abc"}],
    )
    def test_documents_are_not_selected(
        self,
        admin_client: APIClient,
        filters: dict[str, str],
    ) -> None:
        """
        GIVEN:
            - Documents exist
        WHEN:
            - A bulk delete of all documents is requested with a filter that is invalid
        THEN:
            - The response is a 400 and nothing is queued
        """
        DocumentFactory.create()

        with mock.patch("documents.views.execute_bulk_operation") as execute:
            # A real id, so a request that is wrongly accepted fails the assertions
            # below instead of failing to render a mock as JSON
            execute.apply_async.return_value.id = "task-id"
            response = admin_client.post(
                "/api/documents/delete/",
                {"all": True, "filters": filters},
                format="json",
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        execute.apply_async.assert_not_called()
        assert Document.objects.count() == 1

    @pytest.mark.parametrize(
        "filters",
        [{"id__in": str(HUGE)}, {"id": "abc"}],
    )
    def test_objects_are_not_selected(
        self,
        admin_client: APIClient,
        filters: dict[str, str],
    ) -> None:
        """
        GIVEN:
            - Tags exist
        WHEN:
            - A bulk delete of all tags is requested with a filter that is invalid
        THEN:
            - The response is a 400 and no tag is deleted
        """
        TagFactory.create()

        response = admin_client.post(
            "/api/bulk_edit_objects/",
            {
                "object_type": "tags",
                "operation": "delete",
                "all": True,
                "filters": filters,
            },
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Tag.objects.count() == 1


class TestSetPermissionsIdBounds:
    @pytest.mark.parametrize("grantee", ["users", "groups"])
    @pytest.mark.parametrize("bad_id", [HUGE, -HUGE, "abc", None])
    def test_impossible_grantee_id_is_a_400(
        self,
        admin_client: APIClient,
        grantee: str,
        bad_id: object,
    ) -> None:
        """
        GIVEN:
            - A tag
        WHEN:
            - Permissions are set with a user or group id that cannot exist
        THEN:
            - The response is a 400, not a server error
        """
        tag = TagFactory.create()

        response = admin_client.put(
            f"/api/tags/{tag.pk}/",
            {"name": tag.name, "set_permissions": {"view": {grantee: [bad_id]}}},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
