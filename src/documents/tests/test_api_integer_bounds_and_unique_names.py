import pytest
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient

from documents.models import Correspondent
from documents.models import WorkflowAction
from documents.models import WorkflowTrigger
from paperless_mail.models import MailAccount
from paperless_testing.http import send_json

ACCOUNT = {
    "name": "Email",
    "username": "username",
    "password": "password",
    "imap_server": "server.example.com",
    "imap_port": 993,
    "imap_security": MailAccount.ImapSecurity.SSL,
    "character_set": "UTF-8",
}

TRIGGER = {"type": 2, "sources": [1, 2, 3], "matching_algorithm": 0}


def create_account(client: APIClient) -> int:
    response = send_json(client, "POST", "/api/mail_accounts/", ACCOUNT)
    assert response.status_code == status.HTTP_201_CREATED
    return response.data["id"]


class TestMailBounds:
    @pytest.mark.parametrize("port", [-1, 0, 65536, 2**40])
    def test_imap_port_outside_the_port_range_is_a_400(
        self,
        admin_client: APIClient,
        port: int,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A mail account is created with a port that cannot exist
        THEN:
            - The response is a 400
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/mail_accounts/",
            {**ACCOUNT, "imap_port": port},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "imap_port" in response.data

    @pytest.mark.parametrize("port", [1, 993, 65535])
    def test_imap_port_inside_the_range_is_accepted(
        self,
        admin_client: APIClient,
        port: int,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A mail account is created with a valid port
        THEN:
            - It is created
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/mail_accounts/",
            {**ACCOUNT, "imap_port": port},
        )

        assert response.status_code == status.HTTP_201_CREATED

    @pytest.mark.parametrize("method", ["PATCH", "PUT"])
    def test_updating_to_an_impossible_port_is_a_400(
        self,
        admin_client: APIClient,
        method: str,
    ) -> None:
        """
        GIVEN:
            - A mail account
        WHEN:
            - It is updated with a negative port
        THEN:
            - The response is a 400
        """
        account_id = create_account(admin_client)

        response = send_json(
            admin_client,
            method,
            f"/api/mail_accounts/{account_id}/",
            {**ACCOUNT, "imap_port": -5},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("order", [2**15, -(2**15) - 1, 2**40])
    def test_mail_rule_order_beyond_a_smallint_is_a_400(
        self,
        admin_client: APIClient,
        order: int,
    ) -> None:
        """
        GIVEN:
            - A mail account
        WHEN:
            - A rule is created with an order its column cannot hold
        THEN:
            - The response is a 400
        """
        account_id = create_account(admin_client)

        response = send_json(
            admin_client,
            "POST",
            "/api/mail_rules/",
            {"name": "rule", "account": account_id, "action": 3, "order": order},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "order" in response.data

    @pytest.mark.parametrize("order", [2**15 - 1, -(2**15)])
    def test_mail_rule_order_at_the_limits_is_accepted(
        self,
        admin_client: APIClient,
        order: int,
    ) -> None:
        """
        GIVEN:
            - A mail account
        WHEN:
            - A rule is created with the largest or smallest order
        THEN:
            - It is created
        """
        account_id = create_account(admin_client)

        response = send_json(
            admin_client,
            "POST",
            "/api/mail_rules/",
            {"name": "rule", "account": account_id, "action": 3, "order": order},
        )

        assert response.status_code == status.HTTP_201_CREATED

    @pytest.mark.parametrize(
        ("length", "expected"),
        [(256, status.HTTP_201_CREATED), (257, status.HTTP_400_BAD_REQUEST)],
    )
    def test_mail_rule_action_parameter_must_fit_the_column(
        self,
        admin_client: APIClient,
        length: int,
        expected: int,
    ) -> None:
        """
        GIVEN:
            - A mail account
        WHEN:
            - A rule is created with an action parameter at, or past, the column size
        THEN:
            - It is created, or rejected, accordingly
        """
        account_id = create_account(admin_client)

        response = send_json(
            admin_client,
            "POST",
            "/api/mail_rules/",
            {
                "name": "rule",
                "account": account_id,
                "action": 3,
                "action_parameter": "x" * length,
            },
        )

        assert response.status_code == expected

    def test_updating_a_mail_rule_to_an_impossible_order_is_a_400(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - A mail rule
        WHEN:
            - It is patched with an order beyond a smallint
        THEN:
            - The response is a 400
        """
        account_id = create_account(admin_client)
        rule = send_json(
            admin_client,
            "POST",
            "/api/mail_rules/",
            {"name": "rule", "account": account_id, "action": 3},
        )

        response = send_json(
            admin_client,
            "PATCH",
            f"/api/mail_rules/{rule.data['id']}/",
            {"order": 2**40},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST


class TestWorkflowOrder:
    @pytest.mark.parametrize(
        ("order", "expected"),
        [
            (2**31, status.HTTP_400_BAD_REQUEST),
            (-(2**31) - 1, status.HTTP_400_BAD_REQUEST),
            (2**40, status.HTTP_400_BAD_REQUEST),
            (2**31 - 1, status.HTTP_201_CREATED),
            (-(2**31), status.HTTP_201_CREATED),
        ],
    )
    def test_workflow_order_must_fit_the_column(
        self,
        admin_client: APIClient,
        order: int,
        expected: int,
    ) -> None:
        """
        GIVEN:
            - An authenticated client
        WHEN:
            - A workflow is created with an order beyond a 32 bit integer, or exactly
              at its limits
        THEN:
            - It is rejected, or created, accordingly
        """
        response = send_json(
            admin_client,
            "POST",
            "/api/workflows/",
            {
                "name": "workflow",
                "order": order,
                "enabled": True,
                "triggers": [TRIGGER],
                "actions": [{"type": 1, "assign_title": "title"}],
            },
        )

        assert response.status_code == expected


class TestStandaloneWorkflowRowIds:
    def test_trigger_created_with_an_existing_id_gets_its_own(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An existing workflow trigger
        WHEN:
            - A new trigger is created with that trigger's id in the payload
        THEN:
            - A new row is created and the existing one is untouched
        """
        existing = WorkflowTrigger.objects.create(
            type=2,
            sources="1",
            matching_algorithm=0,
        )

        response = send_json(
            admin_client,
            "POST",
            "/api/workflow_triggers/",
            {**TRIGGER, "id": existing.pk},
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["id"] != existing.pk
        assert WorkflowTrigger.objects.count() == 2

    def test_action_created_with_an_existing_id_gets_its_own(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - An existing workflow action
        WHEN:
            - A new action is created with that action's id in the payload
        THEN:
            - A new row is created and the existing one is untouched
        """
        existing = WorkflowAction.objects.create(type=1, assign_title="original")

        response = send_json(
            admin_client,
            "POST",
            "/api/workflow_actions/",
            {"type": 1, "assign_title": "new", "id": existing.pk},
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["id"] != existing.pk
        existing.refresh_from_db()
        assert existing.assign_title == "original"

    def test_put_cannot_overwrite_another_trigger_through_the_body_id(
        self,
        admin_client: APIClient,
    ) -> None:
        """
        GIVEN:
            - Two workflow triggers
        WHEN:
            - One is replaced with a body that carries the other's id
        THEN:
            - Only the trigger named in the URL changes
        """
        target = WorkflowTrigger.objects.create(
            type=2,
            sources="1",
            matching_algorithm=0,
        )
        other = WorkflowTrigger.objects.create(
            type=2,
            sources="1",
            matching_algorithm=0,
            filter_filename="keep",
        )

        response = send_json(
            admin_client,
            "PUT",
            f"/api/workflow_triggers/{target.pk}/",
            {**TRIGGER, "filter_filename": "changed", "id": other.pk},
        )

        assert response.status_code == status.HTTP_200_OK
        target.refresh_from_db()
        other.refresh_from_db()
        assert target.filter_filename == "changed"
        assert other.filter_filename == "keep"


class TestUniqueNameOnUpdate:
    @pytest.mark.parametrize("owner_kind", ["owned", "unowned"])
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
        Correspondent.objects.create(name="taken", owner=owner)
        other = Correspondent.objects.create(name="free", owner=owner)

        response = send_json(
            admin_client,
            "PATCH",
            f"/api/correspondents/{other.pk}/",
            {"name": "taken"},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        other.refresh_from_db()
        assert other.name == "free"

    @pytest.mark.parametrize("owner_kind", ["owned", "unowned"])
    def test_renaming_to_a_free_name_or_keeping_the_name_still_works(
        self,
        admin_client: APIClient,
        admin_user: User,
        owner_kind: str,
    ) -> None:
        """
        GIVEN:
            - A correspondent
        WHEN:
            - It is renamed to a free name, then saved again under that name
        THEN:
            - Both requests succeed
        """
        correspondent = Correspondent.objects.create(
            name="before",
            owner=admin_user if owner_kind == "owned" else None,
        )

        first = send_json(
            admin_client,
            "PATCH",
            f"/api/correspondents/{correspondent.pk}/",
            {"name": "after"},
        )
        second = send_json(
            admin_client,
            "PATCH",
            f"/api/correspondents/{correspondent.pk}/",
            {"name": "after"},
        )

        assert first.status_code == status.HTTP_200_OK
        assert second.status_code == status.HTTP_200_OK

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
        Correspondent.objects.create(name="shared name", owner=regular_user)
        mine = Correspondent.objects.create(name="mine", owner=admin_user)

        response = send_json(
            admin_client,
            "PATCH",
            f"/api/correspondents/{mine.pk}/",
            {"name": "shared name"},
        )

        assert response.status_code == status.HTTP_200_OK
