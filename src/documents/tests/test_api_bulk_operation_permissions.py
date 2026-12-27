"""Which permissions each document bulk operation requires, seen from the API."""

from typing import Any

import pytest
from django.contrib.auth.models import User
from pytest_mock import MockerFixture
from rest_framework.response import Response
from rest_framework.test import APIClient

from documents.models import Workflow
from documents.models import WorkflowAction
from documents.models import WorkflowTrigger
from paperless_testing.factories import CorrespondentFactory
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import TagFactory
from paperless_testing.factories import UserFactory
from paperless_testing.permissions import grant_global
from paperless_testing.permissions import grant_object

CHANGE = "change_document"
OWNER = "owner"
ADD = "add_document"
DELETE = "delete_document"
VIEW_WORKFLOW = "view_workflow"

EDIT = {"operations": [{"page": 1}]}
PASSWORD = {"password": "x"}

# (endpoint, request body without documents, everything the request needs)
Case = tuple[str, dict[str, Any], set[str]]
CASES: list[Case] = [
    *[
        ("bulk_edit", {"method": method}, {CHANGE})
        for method in (
            "set_correspondent",
            "set_document_type",
            "set_storage_path",
            "add_tag",
            "remove_tag",
            "modify_tags",
            "modify_custom_fields",
        )
    ],
    ("bulk_edit", {"method": "set_permissions"}, {CHANGE, OWNER}),
    ("bulk_edit", {"method": "run_workflow"}, {CHANGE, OWNER, VIEW_WORKFLOW}),
    ("delete", {}, {CHANGE, OWNER, DELETE}),
    ("reprocess", {}, {CHANGE}),
    ("run_zone_ocr", {}, {CHANGE}),
    ("merge_as_versions", {}, {CHANGE, OWNER, DELETE}),
    ("rotate", {"degrees": 90}, {CHANGE, OWNER}),
    ("merge", {}, {CHANGE, ADD}),
    ("merge", {"delete_originals": True}, {CHANGE, ADD, OWNER, DELETE}),
    ("bulk_edit", {"method": "split"}, {CHANGE, ADD}),
    (
        "bulk_edit",
        {"method": "split", "parameters": {"delete_originals": True}},
        {CHANGE, ADD, OWNER, DELETE},
    ),
    ("bulk_edit", {"method": "delete_pages"}, {CHANGE, OWNER}),
    ("edit_pdf", EDIT, {CHANGE, OWNER, ADD}),
    ("edit_pdf", {**EDIT, "delete_original": True}, {CHANGE, OWNER, ADD, DELETE}),
    ("edit_pdf", {**EDIT, "update_document": True}, {CHANGE, OWNER}),
    (
        "edit_pdf",
        {**EDIT, "update_document": True, "delete_original": True},
        {CHANGE, OWNER},
    ),
    ("remove_password", PASSWORD, {CHANGE, OWNER, ADD}),
    (
        "remove_password",
        {**PASSWORD, "delete_original": True},
        {CHANGE, OWNER, ADD, DELETE},
    ),
    ("remove_password", {**PASSWORD, "update_document": True}, {CHANGE, OWNER}),
    (
        "remove_password",
        {**PASSWORD, "update_document": True, "delete_original": True},
        {CHANGE, OWNER},
    ),
]


def _case_id(case: Case) -> str:
    endpoint, body, _ = case
    flags = [
        flag
        for flag in ("delete_originals", "delete_original", "update_document")
        if flag in body
    ]
    return "-".join([body.get("method", endpoint), *flags, *body.get("parameters", {})])


def _bulk_edit_parameters(method: str) -> dict[str, Any]:
    """The smallest valid parameters for a method of the bulk_edit endpoint."""
    if method == "set_correspondent":
        return {"correspondent": CorrespondentFactory().pk}
    if method in ("add_tag", "remove_tag"):
        return {"tag": TagFactory().pk}
    if method == "run_workflow":
        name = f"Manual {Workflow.objects.count()}"
        workflow = Workflow.objects.create(name=name, order=0)
        workflow.triggers.add(
            WorkflowTrigger.objects.create(
                type=WorkflowTrigger.WorkflowTriggerType.MANUAL,
            ),
        )
        workflow.actions.add(WorkflowAction.objects.create())
        return {"workflow": workflow.pk}
    return {
        "set_document_type": {"document_type": None},
        "set_storage_path": {"storage_path": None},
        "modify_tags": {"add_tags": [], "remove_tags": []},
        "modify_custom_fields": {
            "add_custom_fields": [],
            "remove_custom_fields": [],
        },
        "set_permissions": {"set_permissions": {}},
        "split": {"pages": "1"},
        "delete_pages": {"pages": [1]},
    }[method]


def _post_as(user: User, owner: User, case: Case) -> Response:
    """Post the case's request as user, for documents belonging to owner."""
    endpoint, body, _ = case
    documents = DocumentFactory.create_batch(
        2 if endpoint in ("merge", "merge_as_versions") else 1,
        owner=owner,
        mime_type="application/pdf",
        page_count=2,
    )
    if owner != user:
        for document in documents:
            grant_object(user, document, "view_document", "change_document")

    data = {**body, "documents": [document.pk for document in documents]}
    if method := body.get("method"):
        data["parameters"] = {
            **_bulk_edit_parameters(method),
            **body.get("parameters", {}),
        }
    if endpoint == "merge_as_versions":
        data["root_document_id"] = documents[0].pk
    client = APIClient()
    client.force_authenticate(user)
    return client.post(f"/api/documents/{endpoint}/", data, format="json")


@pytest.fixture
def enqueue(mocker: MockerFixture) -> None:
    """Accept queued operations without running them."""
    queue = mocker.patch("documents.views.execute_bulk_operation.apply_async")
    queue.return_value.id = "task"


@pytest.mark.django_db
@pytest.mark.usefixtures("enqueue")
@pytest.mark.parametrize("case", CASES, ids=_case_id)
def test_bulk_operation_permissions(case: Case) -> None:
    """
    GIVEN:
        - A document bulk operation request
    WHEN:
        - It is posted by a user holding exactly what it requires, and then by
          users each missing one of those requirements
    THEN:
        - Only the first request is accepted
    """
    required = case[2]
    for missing in [None, *sorted(required)]:
        held = required - {missing}
        user = UserFactory()
        grant_global(user, *(f"documents.{perm}" for perm in held - {OWNER}))
        # For the missing-ownership request the user may still view and change
        # the documents, so only ownership is missing
        owner = UserFactory() if missing == OWNER else user

        response = _post_as(user, owner, case)

        expected = 200 if missing is None else 403
        assert response.status_code == expected, (missing, response.content)


@pytest.mark.django_db
@pytest.mark.usefixtures("enqueue")
@pytest.mark.parametrize(
    "case",
    [case for case in CASES if OWNER not in case[2]],
    ids=_case_id,
)
def test_bulk_operation_does_not_require_ownership(case: Case) -> None:
    """
    GIVEN:
        - A user with change permission on documents owned by someone else
    WHEN:
        - They request an operation that leaves the original files alone
    THEN:
        - The request is accepted
    """
    user = UserFactory()
    grant_global(user, *(f"documents.{perm}" for perm in case[2]))

    response = _post_as(user, UserFactory(), case)

    assert response.status_code == 200, response.content
