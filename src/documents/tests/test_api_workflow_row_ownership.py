import json

from django.http import HttpResponse
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import WorkflowAction
from documents.models import WorkflowActionEmail
from documents.models import WorkflowTrigger

EMAIL = {
    "subject": "original",
    "body": "body",
    "to": "someone@example.com",
    "include_document": False,
}


def workflow_body(name: str, *, trigger: dict, action: dict) -> dict:
    return {
        "name": name,
        "order": 0,
        "enabled": True,
        "triggers": [
            {"type": 2, "sources": [1], "matching_algorithm": 0, **trigger},
        ],
        "actions": [{"type": 3, "email": EMAIL, **action}],
    }


def send_json(client: APIClient, method: str, path: str, body: object) -> HttpResponse:
    return client.generic(
        method,
        path,
        data=json.dumps(body),
        content_type="application/json",
    )


def make_workflow(client: APIClient, name: str) -> dict:
    response = send_json(
        client,
        "POST",
        "/api/workflows/",
        workflow_body(name, trigger={}, action={}),
    )
    assert response.status_code == status.HTTP_201_CREATED
    return response.data


class TestWorkflowRowOwnership:
    def test_update_cannot_take_over_another_workflows_action(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - Two workflows, each with an email action
        WHEN:
            - The first is updated with the id of the second one's action and a changed
              email
        THEN:
            - The second workflow's action and email are untouched, the first gets its
              own action
        """
        first = make_workflow(admin_client, "first")
        second = make_workflow(admin_client, "second")
        foreign_action = second["actions"][0]
        foreign_email_id = foreign_action["email"]["id"]

        response = send_json(
            admin_client,
            "PUT",
            f"/api/workflows/{first['id']}/",
            workflow_body(
                "first",
                trigger={"id": first["triggers"][0]["id"]},
                action={
                    "id": foreign_action["id"],
                    "email": {**EMAIL, "subject": "taken over"},
                },
            ),
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.data["actions"][0]["id"] != foreign_action["id"]
        assert WorkflowActionEmail.objects.get(pk=foreign_email_id).subject == (
            "original"
        )
        second_actions = list(
            WorkflowAction.objects.filter(workflows__pk=second["id"]),
        )
        assert [a.pk for a in second_actions] == [foreign_action["id"]]

    def test_update_cannot_take_over_another_workflows_trigger(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - Two workflows
        WHEN:
            - The first is updated with the id of the second one's trigger and a
              different filter
        THEN:
            - The second workflow's trigger is untouched
        """
        first = make_workflow(admin_client, "first")
        second = make_workflow(admin_client, "second")
        foreign_trigger_id = second["triggers"][0]["id"]

        response = send_json(
            admin_client,
            "PUT",
            f"/api/workflows/{first['id']}/",
            workflow_body(
                "first",
                trigger={"id": foreign_trigger_id, "filter_filename": "taken"},
                action={"id": first["actions"][0]["id"]},
            ),
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.data["triggers"][0]["id"] != foreign_trigger_id
        assert WorkflowTrigger.objects.get(pk=foreign_trigger_id).filter_filename != (
            "taken"
        )
        assert list(
            WorkflowTrigger.objects.filter(workflows__pk=second["id"]).values_list(
                "pk",
                flat=True,
            ),
        ) == [foreign_trigger_id]

    def test_nested_email_id_of_another_action_is_ignored(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - Two workflows with email actions
        WHEN:
            - The first is updated, keeping its own action, with the second action's
              email id in the nested email
        THEN:
            - The other email is untouched and the action's own email is the one
              changed
        """
        first = make_workflow(admin_client, "first")
        second = make_workflow(admin_client, "second")
        own_action = first["actions"][0]
        own_email_id = own_action["email"]["id"]
        foreign_email_id = second["actions"][0]["email"]["id"]

        response = send_json(
            admin_client,
            "PUT",
            f"/api/workflows/{first['id']}/",
            workflow_body(
                "first",
                trigger={"id": first["triggers"][0]["id"]},
                action={
                    "id": own_action["id"],
                    "email": {**EMAIL, "id": foreign_email_id, "subject": "mine"},
                },
            ),
        )

        assert response.status_code == status.HTTP_200_OK
        assert WorkflowActionEmail.objects.get(pk=foreign_email_id).subject == (
            "original"
        )
        assert response.data["actions"][0]["email"]["id"] == own_email_id
        assert WorkflowActionEmail.objects.get(pk=own_email_id).subject == "mine"

    def test_nested_email_id_beyond_the_database_range_is_ignored(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - A workflow with an email action
        WHEN:
            - It is updated with a nested email id larger than a column can hold
        THEN:
            - The request succeeds and the action keeps its own email row
        """
        workflow = make_workflow(admin_client, "workflow")
        action = workflow["actions"][0]

        response = send_json(
            admin_client,
            "PUT",
            f"/api/workflows/{workflow['id']}/",
            workflow_body(
                "workflow",
                trigger={"id": workflow["triggers"][0]["id"]},
                action={
                    "id": action["id"],
                    "email": {**EMAIL, "id": 2**63},
                },
            ),
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.data["actions"][0]["email"]["id"] == action["email"]["id"]

    def test_create_ignores_ids_of_existing_rows(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An existing workflow
        WHEN:
            - A new workflow is created that carries that workflow's trigger and
              action ids
        THEN:
            - New rows are created and the existing ones are untouched
        """
        existing = make_workflow(admin_client, "existing")

        response = send_json(
            admin_client,
            "POST",
            "/api/workflows/",
            workflow_body(
                "new",
                trigger={
                    "id": existing["triggers"][0]["id"],
                    "filter_filename": "taken",
                },
                action={"id": existing["actions"][0]["id"]},
            ),
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["triggers"][0]["id"] != existing["triggers"][0]["id"]
        assert response.data["actions"][0]["id"] != existing["actions"][0]["id"]
        assert WorkflowTrigger.objects.get(
            pk=existing["triggers"][0]["id"],
        ).filter_filename != ("taken")

    def test_editing_a_workflow_keeps_its_row_ids(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - A workflow read back from the API, as the UI does before an edit
        WHEN:
            - It is sent back with a changed name and email subject
        THEN:
            - Its trigger, action and email keep their ids and no rows are added
        """
        workflow = make_workflow(admin_client, "workflow")
        body = admin_client.get(f"/api/workflows/{workflow['id']}/").data
        body = json.loads(json.dumps(body))
        body["name"] = "renamed"
        body["actions"][0]["email"]["subject"] = "edited"

        response = send_json(
            admin_client,
            "PUT",
            f"/api/workflows/{workflow['id']}/",
            body,
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.data["triggers"][0]["id"] == workflow["triggers"][0]["id"]
        assert response.data["actions"][0]["id"] == workflow["actions"][0]["id"]
        assert (
            response.data["actions"][0]["email"]["id"]
            == (workflow["actions"][0]["email"]["id"])
        )
        assert response.data["actions"][0]["email"]["subject"] == "edited"
        assert WorkflowAction.objects.count() == 1
        assert WorkflowActionEmail.objects.count() == 1
        assert WorkflowTrigger.objects.count() == 1

    def test_a_new_action_in_an_update_is_added_beside_the_existing_one(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - A workflow with one action
        WHEN:
            - It is updated with that action plus a new one without an id
        THEN:
            - The first action keeps its id and a second one is created
        """
        workflow = make_workflow(admin_client, "workflow")
        body = json.loads(
            json.dumps(admin_client.get(f"/api/workflows/{workflow['id']}/").data),
        )
        body["actions"].append({"type": 1, "assign_title": "added"})

        response = send_json(
            admin_client,
            "PUT",
            f"/api/workflows/{workflow['id']}/",
            body,
        )

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data["actions"]) == 2
        assert response.data["actions"][0]["id"] == workflow["actions"][0]["id"]
