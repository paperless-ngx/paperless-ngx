import pytest
from pytest_mock import MockerFixture
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import Document
from documents.models import Tag
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import TagFactory


class TestBulkSelectionRejectsInvalidFilters:
    @pytest.mark.parametrize(
        "filters",
        [{"created__year": "abc"}, {"correspondent__id": "abc"}],
    )
    def test_documents_are_not_selected(
        self,
        admin_client: APIClient,
        mocker: MockerFixture,
        filters: dict[str, str],
    ) -> None:
        """
        GIVEN:
            - Documents exist
        WHEN:
            - A bulk delete of all documents is requested with a filter that is invalid
        THEN:
            - The response is a 400 and nothing is queued, a filter that is dropped
              would select every document
        """
        DocumentFactory.create()

        execute = mocker.patch("documents.views.execute_bulk_operation")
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

    def test_objects_are_not_selected(self, admin_client: APIClient) -> None:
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
                "filters": {"id": "abc"},
            },
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Tag.objects.count() == 1

    def test_a_valid_filter_still_selects_its_documents(
        self,
        admin_client: APIClient,
        mocker: MockerFixture,
    ) -> None:
        """
        GIVEN:
            - Two documents
        WHEN:
            - A bulk delete of all documents is requested with a valid filter
        THEN:
            - Only the matching document is queued
        """
        keep = DocumentFactory.create(title="keep")
        DocumentFactory.create(title="other")

        execute = mocker.patch("documents.views.execute_bulk_operation")
        execute.apply_async.return_value.id = "task-id"
        response = admin_client.post(
            "/api/documents/delete/",
            {"all": True, "filters": {"title__iexact": "keep"}},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        queued = execute.apply_async.call_args.kwargs["kwargs"]["document_ids"]
        assert queued == [keep.pk]
