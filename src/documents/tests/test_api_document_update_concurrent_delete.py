from unittest import mock

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import Document
from paperless_testing.factories import DocumentFactory


@pytest.mark.django_db
class TestDocumentUpdateConcurrentDelete:
    def test_patch_of_document_trashed_mid_request_returns_404(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - A document that another request moves to the trash after this
              request has saved its changes, but before it re-reads the document
        WHEN:
            - The document is updated through the API
        THEN:
            - The response is a 404, not a server error
            - The committed change is not lost
        """
        doc = DocumentFactory(title="before")

        def trash_concurrently() -> None:
            Document.objects.get(pk=doc.pk).delete()

        with mock.patch(
            "documents.views.flush_pending_file_moves",
            side_effect=trash_concurrently,
        ):
            response = admin_client.patch(
                f"/api/documents/{doc.pk}/",
                {"title": "after"},
                format="json",
            )

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert Document.deleted_objects.filter(pk=doc.pk).exists()
        assert Document.global_objects.get(pk=doc.pk).title == "after"
