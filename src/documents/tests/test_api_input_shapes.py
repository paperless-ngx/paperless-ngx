import pytest
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import UiSettings
from documents.models import WorkflowAction
from documents.models import WorkflowActionEmail
from paperless_testing.http import send_json

EMAIL = {
    "subject": "Subject",
    "body": "Body",
    "to": "someone@example.com",
    "include_document": False,
}


class TestObjectJsonBody:
    @pytest.mark.parametrize("body", [[], [1, 2], True, 1, 1.5, None, "text"])
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            pytest.param("PATCH", "/api/workflow_triggers/1/", id="trigger-patch"),
            pytest.param("PATCH", "/api/workflow_actions/1/", id="action-patch"),
            pytest.param("POST", "/api/documents/bulk_edit/", id="bulk-edit"),
            pytest.param(
                "POST",
                "/api/processed_mail/bulk_delete/",
                id="processed-mail-bulk-delete",
            ),
            pytest.param("POST", "/api/tags/", id="tags-create"),
        ],
    )
    def test_body_that_is_not_an_object_is_a_400(
        self,
        admin_client: APIClient,
        method: str,
        path: str,
        body: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A JSON body that is a list or a scalar is sent
        THEN:
            - The response is a 400, never a server error
        """
        response = send_json(admin_client, method, path, body)

        assert response.status_code == status.HTTP_400_BAD_REQUEST


class TestNullAndWrongTypeFields:
    @pytest.mark.parametrize("password", [["x"], 5, {"a": 1}, True])
    def test_password_that_is_not_a_string_is_a_400(
        self,
        admin_client: APIClient,
        admin_user: User,
        password: object,
    ) -> None:
        """
        GIVEN:
            - A user
        WHEN:
            - The password is sent as something other than a string
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "PATCH",
            f"/api/users/{admin_user.pk}/",
            {"password": password},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "password" in response.data

    @pytest.mark.parametrize("ui_settings", [None, {}])
    def test_ui_settings_that_are_null_or_empty_are_accepted_and_readable(
        self,
        admin_client: APIClient,
        ui_settings: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - UI settings are saved as null or with an unexpected update_checking
        THEN:
            - The request does not fail with a server error
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/ui_settings/",
            {"settings": ui_settings},
        )

        assert response.status_code == status.HTTP_200_OK
        # What was saved must also be readable, null used to break the GET afterwards
        assert admin_client.get("/api/ui_settings/").status_code == status.HTTP_200_OK

    @pytest.mark.parametrize(
        "ui_settings",
        [[1], "text", 5, {"update_checking": [1]}, {"update_checking": "x"}],
    )
    def test_ui_settings_of_the_wrong_shape_are_a_400(
        self,
        admin_client: APIClient,
        ui_settings: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - UI settings are saved that are not an object, or have a mistyped
              update_checking
        THEN:
            - The response is a 400, not stored to break the next read
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/ui_settings/",
            {"settings": ui_settings},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize(
        "stored",
        [None, [1], "text", {"update_checking": "x"}, {"update_checking": [1]}],
    )
    def test_reading_ui_settings_saved_in_an_unexpected_shape_still_works(
        self,
        admin_client: APIClient,
        admin_user: User,
        stored: object,
    ) -> None:
        """
        GIVEN:
            - UI settings stored in a shape the API no longer accepts, as older
              versions allowed it
        WHEN:
            - The settings are read
        THEN:
            - The request succeeds
        """
        UiSettings.objects.update_or_create(
            user=admin_user,
            defaults={"settings": stored},
        )

        response = admin_client.get("/api/ui_settings/")

        assert response.status_code == status.HTTP_200_OK

    @pytest.mark.parametrize(
        "field",
        ["llm_api_key", "llm_embedding_api_key", "remote_ocr_api_key"],
    )
    @pytest.mark.parametrize("value", [5, ["a"], {"a": 1}, True])
    def test_config_api_key_that_is_not_a_string_is_a_400(
        self,
        admin_client: APIClient,
        config_id: int,
        field: str,
        value: object,
    ) -> None:
        """
        GIVEN:
            - The application configuration
        WHEN:
            - An obfuscated key field is sent as something other than a string
        THEN:
            - The response is a 400, not a server error
        """
        response = send_json(
            admin_client,
            "PATCH",
            f"/api/config/{config_id}/",
            {field: value},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert field in response.data

    @pytest.mark.parametrize(
        "display_fields",
        [
            ["custom_field_abc"],
            ["custom_field_"],
            ["xcustom_field_1"],
            ["custom_field_%d"],
        ],
    )
    def test_saved_view_custom_field_name_must_be_well_formed(
        self,
        admin_client: APIClient,
        display_fields: list,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A saved view lists a custom field display name without a numeric id
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/saved_views/",
            {
                "name": "view",
                "show_on_dashboard": False,
                "show_in_sidebar": False,
                "sort_field": "created",
                "filter_rules": [],
                "display_fields": display_fields,
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("display_fields", [5, True, {"a": 1}, "text"])
    def test_saved_view_display_fields_must_be_a_list(
        self,
        admin_client: APIClient,
        display_fields: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A saved view is created with display fields that are not a list
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/saved_views/",
            {
                "name": "view",
                "show_on_dashboard": False,
                "show_in_sidebar": False,
                "sort_field": "created",
                "filter_rules": [],
                "display_fields": display_fields,
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("display_fields", [[None], [5], [["x"]]])
    def test_saved_view_display_field_that_is_not_a_string_is_a_400(
        self,
        admin_client: APIClient,
        display_fields: list,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A saved view is created with display fields that are not strings
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/saved_views/",
            {
                "name": "view",
                "show_on_dashboard": False,
                "show_in_sidebar": False,
                "sort_field": "created",
                "filter_rules": [],
                "display_fields": display_fields,
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize(
        "extra_data",
        [None, {}, {"select_options": None}, {"select_options": [1, 2]}, [1]],
    )
    def test_select_custom_field_without_valid_options_is_a_400(
        self,
        admin_client: APIClient,
        extra_data: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A select custom field is created without usable options
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/custom_fields/",
            {"name": "select", "data_type": "select", "extra_data": extra_data},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_monetary_custom_field_with_null_extra_data_is_accepted(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A monetary custom field is created with null extra data
        THEN:
            - It is created
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/custom_fields/",
            {"name": "money", "data_type": "monetary", "extra_data": None},
        )

        assert response.status_code == status.HTTP_201_CREATED

    @pytest.mark.parametrize("values", [[1], "text", 5])
    def test_workflow_custom_field_values_must_be_an_object(
        self,
        admin_client: APIClient,
        values: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A workflow action carries custom field values that are not an object
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/workflows/",
            {
                "name": "workflow",
                "order": 0,
                "enabled": True,
                "triggers": [{"type": 2, "sources": [1], "matching_algorithm": 0}],
                "actions": [{"type": 1, "assign_custom_fields_values": values}],
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST


class TestRequiredFields:
    def test_share_link_requires_a_document(self, admin_client: APIClient) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A share link is created without a document
        THEN:
            - The response is a 400
        """
        response = send_json(admin_client, "POST", "/api/share_links/", {})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "document" in response.data

    def test_restoring_from_the_trash_requires_documents(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - The trash is asked to restore without saying which documents
        THEN:
            - The response is a 400
        """
        response = send_json(admin_client, "POST", "/api/trash/", {"action": "restore"})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "documents" in response.data

    @pytest.mark.parametrize("action", ["restore", "empty"])
    def test_trash_document_id_beyond_the_database_range_is_a_400(
        self,
        admin_client: APIClient,
        action: str,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - The trash is given a document id no row can have
        THEN:
            - The response is a 400, as for any document that is not in the trash
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/trash/",
            {"action": action, "documents": [2**70]},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("method", ["split", "delete_pages", "edit_pdf"])
    def test_single_document_bulk_methods_reject_an_empty_selection(
        self,
        admin_client: APIClient,
        method: str,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A method that works on exactly one document gets none
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/documents/bulk_edit/",
            {
                "documents": [],
                "method": method,
                "parameters": {
                    "pages": "1",
                    "operations": [{"page": 1}],
                    "split_pages": [[1]],
                },
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_edit_pdf_endpoint_rejects_an_empty_selection(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - The edit_pdf endpoint gets no documents
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/documents/edit_pdf/",
            {"documents": [], "operations": [{"page": 1}]},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST


class TestSharedByFilter:
    @pytest.mark.parametrize("value", ["false", "abc", "1.5", str(2**63)])
    def test_non_integer_user_id_is_a_400(
        self,
        admin_client: APIClient,
        value: str,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - shared_by__id is not an integer user id
        THEN:
            - The response is a 400
        """
        response = admin_client.get("/api/documents/", {"shared_by__id": value})

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("value", ["", "1"])
    def test_empty_or_valid_user_id_works(
        self,
        admin_client: APIClient,
        value: str,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - shared_by__id is empty or a user id
        THEN:
            - The request succeeds
        """
        response = admin_client.get("/api/documents/", {"shared_by__id": value})

        assert response.status_code == status.HTTP_200_OK


class TestStandaloneWorkflowActions:
    def test_create_with_nested_email(self, admin_client: APIClient) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - An email action is created through the standalone endpoint
        THEN:
            - The action and its email are both stored
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/workflow_actions/",
            {"type": WorkflowAction.WorkflowActionType.EMAIL, "email": EMAIL},
        )

        assert response.status_code == status.HTTP_201_CREATED
        action = WorkflowAction.objects.get(pk=response.data["id"])
        assert action.email is not None
        assert action.email.subject == "Subject"

    def test_update_changes_the_existing_email_row(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An email action
        WHEN:
            - Its email is changed through the standalone endpoint
        THEN:
            - The existing email row is updated, no new row is made
        """
        created = send_json(
            admin_client,
            "POST",
            "/api/workflow_actions/",
            {"type": WorkflowAction.WorkflowActionType.EMAIL, "email": EMAIL},
        )
        action = WorkflowAction.objects.get(pk=created.data["id"])
        email_id = action.email_id

        response = send_json(
            admin_client,
            "PATCH",
            f"/api/workflow_actions/{action.pk}/",
            {"email": {**EMAIL, "subject": "Changed"}},
        )

        assert response.status_code == status.HTTP_200_OK
        # The response must show the saved value, not the row loaded before the update
        assert response.data["email"]["subject"] == "Changed"
        action.refresh_from_db()
        assert action.email_id == email_id
        assert WorkflowActionEmail.objects.get(pk=email_id).subject == "Changed"
        assert WorkflowActionEmail.objects.count() == 1

    def test_null_email_leaves_the_existing_email_alone(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An email action
        WHEN:
            - It is patched with a null email
        THEN:
            - The email is kept, null is a no-op as in the nested workflow serializer
        """
        created = send_json(
            admin_client,
            "POST",
            "/api/workflow_actions/",
            {"type": WorkflowAction.WorkflowActionType.EMAIL, "email": EMAIL},
        )
        action = WorkflowAction.objects.get(pk=created.data["id"])

        response = send_json(
            admin_client,
            "PATCH",
            f"/api/workflow_actions/{action.pk}/",
            {"email": None},
        )

        assert response.status_code == status.HTTP_200_OK
        action.refresh_from_db()
        assert action.email is not None
        assert action.email.subject == "Subject"

    @pytest.mark.parametrize(
        ("action_type", "nested", "payload"),
        [
            pytest.param(
                WorkflowAction.WorkflowActionType.EMAIL,
                "email",
                {"email": {}},
                id="email-empty",
            ),
            pytest.param(
                WorkflowAction.WorkflowActionType.EMAIL,
                "email",
                {"email": None},
                id="email-null",
            ),
            pytest.param(
                WorkflowAction.WorkflowActionType.EMAIL,
                "email",
                {"email": {"subject": "Only a subject"}},
                id="email-incomplete",
            ),
            pytest.param(
                WorkflowAction.WorkflowActionType.WEBHOOK,
                "webhook",
                {"webhook": {}},
                id="webhook-empty",
            ),
            pytest.param(
                WorkflowAction.WorkflowActionType.WEBHOOK,
                "webhook",
                {"webhook": None},
                id="webhook-null",
            ),
        ],
    )
    def test_patch_cannot_make_an_incomplete_nested_row(
        self,
        admin_client: APIClient,
        action_type: int,
        nested: str,
        payload: dict,
    ) -> None:
        """
        GIVEN:
            - An action that has no email or webhook
        WHEN:
            - It is patched to an email or webhook action with no, or incomplete,
              email or webhook data
        THEN:
            - The response is a 400 and nothing is stored, a partial update only
              applies to a row that already exists
        """
        action = WorkflowAction.objects.create(
            type=WorkflowAction.WorkflowActionType.ASSIGNMENT,
        )

        response = send_json(
            admin_client,
            "PATCH",
            f"/api/workflow_actions/{action.pk}/",
            {"type": action_type, **payload},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        action.refresh_from_db()
        assert getattr(action, nested) is None
        assert action.type == WorkflowAction.WorkflowActionType.ASSIGNMENT

    @pytest.mark.parametrize("value", [[], "", 0, False, "text", 5])
    def test_custom_field_values_must_be_an_object(
        self,
        admin_client: APIClient,
        value: object,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - An action is created with custom field values that are not an object,
              including values that are falsy
        THEN:
            - The response is a 400 and nothing is stored
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/workflow_actions/",
            {
                "type": WorkflowAction.WorkflowActionType.ASSIGNMENT,
                "assign_custom_fields_values": value,
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert WorkflowAction.objects.count() == 0

    def test_an_id_in_the_payload_cannot_reach_another_actions_email(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An email action
        WHEN:
            - A second action is created with the first action's email id in its payload
        THEN:
            - The first email is untouched and the second action gets its own row
        """
        first = send_json(
            admin_client,
            "POST",
            "/api/workflow_actions/",
            {"type": WorkflowAction.WorkflowActionType.EMAIL, "email": EMAIL},
        )
        first_email = WorkflowAction.objects.get(pk=first.data["id"]).email

        second = send_json(
            admin_client,
            "POST",
            "/api/workflow_actions/",
            {
                "type": WorkflowAction.WorkflowActionType.EMAIL,
                "email": {**EMAIL, "id": first_email.pk, "subject": "Hijacked"},
            },
        )

        assert second.status_code == status.HTTP_201_CREATED
        first_email.refresh_from_db()
        assert first_email.subject == "Subject"
        assert WorkflowAction.objects.get(pk=second.data["id"]).email_id != (
            first_email.pk
        )


BEYOND_THE_DATABASE = 2**70


class TestIdListsBeyondTheDatabaseRange:
    @pytest.mark.parametrize(
        ("path", "body"),
        [
            pytest.param(
                "/api/documents/bulk_edit/",
                {"documents": [BEYOND_THE_DATABASE], "method": "delete"},
                id="bulk-edit-documents",
            ),
            pytest.param(
                "/api/documents/bulk_edit/",
                {
                    "documents": [],
                    "method": "modify_tags",
                    "parameters": {"add_tags": [BEYOND_THE_DATABASE]},
                },
                id="bulk-edit-tags",
            ),
            pytest.param(
                "/api/documents/bulk_edit/",
                {
                    "documents": [],
                    "method": "modify_custom_fields",
                    "parameters": {
                        "add_custom_fields": [BEYOND_THE_DATABASE],
                        "remove_custom_fields": [],
                    },
                },
                id="bulk-edit-custom-fields",
            ),
            pytest.param(
                "/api/documents/delete/",
                {"documents": [BEYOND_THE_DATABASE]},
                id="delete",
            ),
            pytest.param(
                "/api/documents/reprocess/",
                {"documents": [BEYOND_THE_DATABASE]},
                id="reprocess",
            ),
            pytest.param(
                "/api/documents/rotate/",
                {"documents": [BEYOND_THE_DATABASE], "degrees": 90},
                id="rotate",
            ),
            pytest.param(
                "/api/documents/merge/",
                {"documents": [BEYOND_THE_DATABASE, BEYOND_THE_DATABASE + 1]},
                id="merge",
            ),
            pytest.param(
                "/api/documents/bulk_download/",
                {"documents": [BEYOND_THE_DATABASE], "content": "both"},
                id="bulk-download",
            ),
            pytest.param(
                "/api/documents/selection_data/",
                {"documents": [BEYOND_THE_DATABASE]},
                id="selection-data",
            ),
            pytest.param(
                "/api/share_link_bundles/",
                {"document_ids": [BEYOND_THE_DATABASE], "file_version": "archive"},
                id="share-link-bundle",
            ),
            pytest.param(
                "/api/bulk_edit_objects/",
                {
                    "objects": [BEYOND_THE_DATABASE],
                    "object_type": "tags",
                    "operation": "delete",
                },
                id="bulk-edit-objects",
            ),
            pytest.param(
                "/api/tasks/acknowledge/",
                {"tasks": [BEYOND_THE_DATABASE]},
                id="acknowledge-tasks",
            ),
            pytest.param(
                "/api/trash/",
                {"action": "restore", "documents": [BEYOND_THE_DATABASE]},
                id="trash",
            ),
        ],
    )
    def test_id_no_row_can_have_is_a_400(
        self,
        admin_client: APIClient,
        path: str,
        body: dict,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A list of ids includes one larger than a database column can hold
        THEN:
            - The response is a 400 like any id that does not exist, not a server
              error
        """
        response = send_json(admin_client, "POST", path, body)

        assert response.status_code == status.HTTP_400_BAD_REQUEST
