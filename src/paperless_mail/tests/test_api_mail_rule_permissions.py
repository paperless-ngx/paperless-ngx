import pytest
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient

from paperless_mail.models import MailAccount
from paperless_mail.models import MailRule
from paperless_mail.tests.factories import MailAccountFactory
from paperless_mail.tests.factories import MailRuleFactory
from paperless_testing.permissions import grant_global

pytestmark = pytest.mark.django_db

URL = "/api/mail_rules/"


def _rule_payload(account: MailAccount) -> dict:
    return {
        "name": "rule",
        "account": account.pk,
        "action": MailRule.MailAction.MARK_READ,
    }


class TestMailRuleAccountPermission:
    """
    Unowned accounts are shared, but only between users who may edit mail
    accounts at all.
    """

    def test_create_without_change_mailaccount_is_refused(
        self,
        user_client: APIClient,
        regular_user: User,
    ) -> None:
        grant_global(regular_user, "add_mailrule", "view_mailaccount")
        account = MailAccountFactory(owner=None)

        response = user_client.post(URL, _rule_payload(account), format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert not MailRule.objects.exists()

    def test_create_on_unowned_account_with_change_mailaccount(
        self,
        user_client: APIClient,
        regular_user: User,
    ) -> None:
        grant_global(regular_user, "add_mailrule", "change_mailaccount")
        account = MailAccountFactory(owner=None)

        response = user_client.post(URL, _rule_payload(account), format="json")

        assert response.status_code == status.HTTP_201_CREATED

    def test_repoint_without_change_mailaccount_is_refused(
        self,
        user_client: APIClient,
        regular_user: User,
    ) -> None:
        grant_global(regular_user, "change_mailrule", "view_mailaccount")
        rule = MailRuleFactory(owner=regular_user)
        other = MailAccountFactory(owner=None)

        response = user_client.patch(
            f"{URL}{rule.pk}/",
            {"account": other.pk},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        rule.refresh_from_db()
        assert rule.account_id != other.pk
