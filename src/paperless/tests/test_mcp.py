import json
from collections.abc import Iterator
from contextlib import closing
from datetime import date
from typing import Any

import httpx2
import pytest
from pytest_django.fixtures import Settings
from rest_framework.authtoken.models import Token
from starlette.testclient import TestClient

from documents.search import get_backend
from documents.search import reset_backend
from paperless.asgi import create_application
from paperless_testing.dirs import PaperlessDirs
from paperless_testing.factories import CorrespondentFactory
from paperless_testing.factories import CustomFieldFactory
from paperless_testing.factories import CustomFieldInstanceFactory
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import DocumentTypeFactory
from paperless_testing.factories import StoragePathFactory
from paperless_testing.factories import TagFactory
from paperless_testing.factories import UserFactory
from paperless_testing.permissions import grant_global

pytestmark = pytest.mark.django_db(transaction=True)


def rpc(client: TestClient, method: str, **params: Any) -> httpx2.Response:
    return client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


@pytest.fixture
def client(settings: Settings, paperless_dirs: PaperlessDirs) -> Iterator[TestClient]:
    settings.MCP_ENABLED = True
    settings.PAPERLESS_URL = None
    reset_backend()
    # Match Granian asginl by skipping TestClient's lifespan handshake.
    with closing(
        TestClient(create_application(), base_url="http://localhost:8000"),
    ) as client:
        client.headers["Accept"] = "application/json, text/event-stream"
        client.headers["MCP-Protocol-Version"] = "2025-11-25"
        yield client
    reset_backend()


def test_disabled(settings: Settings) -> None:
    settings.MCP_ENABLED = False
    with closing(TestClient(create_application())) as client:
        # Unregistered POST paths reach the frontend's CSRF protection.
        assert rpc(client, "tools/list").status_code == 403


def test_authentication(client: TestClient) -> None:
    assert rpc(client, "tools/list").status_code == 401
    for header in ("", "Basic abc", "Token invalid", "Bearer", "Token a b"):
        client.headers["Authorization"] = header
        assert rpc(client, "tools/list").status_code == 401


def test_transport_security(client: TestClient) -> None:
    token = Token.objects.create(user=UserFactory())
    client.headers["Authorization"] = f"Bearer {token.key}"
    client.headers["Origin"] = "https://untrusted.example"
    assert rpc(client, "tools/list").status_code == 403
    del client.headers["Origin"]
    client.headers["Host"] = "untrusted.example"
    assert rpc(client, "tools/list").status_code == 421


def test_missing_document_permission(client: TestClient) -> None:
    token = Token.objects.create(user=UserFactory())
    client.headers["Authorization"] = f"Token {token.key}"
    response = rpc(
        client,
        "tools/call",
        name="search_documents",
        arguments={"query": "invoice"},
    )
    assert response.json()["result"]["isError"]


def call(client: TestClient, tool: str, **arguments: Any) -> dict[str, Any]:
    response = rpc(client, "tools/call", name=tool, arguments=arguments)
    return response.json()["result"]


def read(client: TestClient, tool: str, **arguments: Any) -> dict[str, Any]:
    result = call(client, tool, **arguments)
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


@pytest.mark.parametrize("scheme", ["Token", "Bearer"])
def test_tools(client: TestClient, scheme: str) -> None:
    user = UserFactory()
    grant_global(user, "view_document")
    token = Token.objects.create(user=user)
    client.headers["Authorization"] = f"{scheme} {token.key}"
    tools = rpc(client, "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == {
        "get_document",
        "search_documents",
        "list_correspondents",
        "list_tags",
        "list_document_types",
        "list_storage_paths",
        "list_custom_fields",
    }
    assert all(t["annotations"]["readOnlyHint"] for t in tools)

    own = DocumentFactory(title="Invoice", content="My purchase", owner=user)
    private = DocumentFactory(title="Invoice", content="Private", owner=UserFactory())
    for doc in (own, private):
        get_backend().add_or_update(doc)

    hits = read(client, "search_documents", query="invoice")
    assert hits["count"] == 1
    assert [hit["id"] for hit in hits["results"]] == [own.id]
    assert "content" not in hits["results"][0]
    assert hits["results"][0]["url"] == f"http://localhost:8000/documents/{own.id}"

    assert read(client, "get_document", document_id=own.id)["content"] == own.content
    denied = call(client, "get_document", document_id=private.id)
    assert denied["isError"]
    assert private.content not in str(denied)
    assert call(client, "get_document", document_id=0)["isError"]
    assert call(client, "search_documents", more_like_id=private.id)["isError"]
    token.delete()
    assert rpc(client, "tools/list").status_code == 401


def test_search_and_retrieve(client: TestClient, settings: Settings) -> None:
    settings.PAPERLESS_URL = "https://example.org"
    settings.BASE_URL = "/archive/"
    settings.FORCE_SCRIPT_NAME = "/archive"
    token = Token.objects.create(user=UserFactory(superuser=True))
    client.headers["Authorization"] = f"Bearer {token.key}"
    doc = DocumentFactory(
        title="Invoice",
        created=date(2025, 1, 1),
        content="Electricity bill",
        correspondent=CorrespondentFactory(name="Grid"),
        document_type=DocumentTypeFactory(name="Bill"),
        storage_path=StoragePathFactory(name="Finance"),
        archive_serial_number=123,
    )
    doc.tags.add(TagFactory(name="Review", is_inbox_tag=True))
    field = CustomFieldInstanceFactory(document=doc, value_text="Paid")
    other = DocumentFactory(
        title="Other",
        created=date(2024, 1, 1),
        content="Electricity",
    )
    for item in (doc, other):
        get_backend().add_or_update(item)

    def search(**kwargs: Any) -> dict[str, Any]:
        return read(client, "search_documents", **kwargs)

    page = search(ordering="-created", page_size=1)
    assert page["count"] == 2
    assert page["has_more"]
    assert page["results"][0]["id"] == doc.id
    assert (
        search(ordering="-created", page_size=1, page=2)["results"][0]["id"] == other.id
    )
    for filters in (
        {"tag": "review"},
        {"inbox": True},
        {"untagged": False},
        {"document_type": "bill"},
        {"correspondent": "grid"},
        {"created_after": "2025-01-01", "created_before": "2025-01-01"},
    ):
        results = search(query="electricity", **filters)["results"]
        assert [hit["id"] for hit in results] == [doc.id]
        assert results[0]["__search_hit__"]["highlights"]
    assert search(inbox=False, untagged=True)["results"][0]["id"] == other.id

    detail = read(client, "get_document", document_id=doc.id, offset=2, limit=3)
    assert detail["content"] == doc.content[2:5]
    assert detail["content_length"] == len(doc.content)
    assert detail["url"] == f"https://example.org/archive/documents/{doc.id}"
    assert detail["tag_names"] == ["Review"]
    assert detail["correspondent_name"] == "Grid"
    assert detail["document_type_name"] == "Bill"
    assert detail["storage_path_name"] == "Finance"
    assert detail["archive_serial_number"] == 123
    assert detail["custom_fields"] == [
        {"field": field.field_id, "name": field.field.name, "value": "Paid"},
    ]


def test_metadata_permissions(client: TestClient) -> None:
    user = UserFactory()
    grant_global(user, "view_document", "view_tag")
    token = Token.objects.create(user=user)
    client.headers["Authorization"] = f"Token {token.key}"
    doc = DocumentFactory(owner=user, correspondent=CorrespondentFactory())
    public = TagFactory(name="Travel")
    private = TagFactory(name="Private", owner=UserFactory())
    doc.tags.add(public, private)
    detail = read(client, "get_document", document_id=doc.id)
    assert detail["tag_names"] == ["Travel"]
    assert "correspondent_name" not in detail
    assert call(client, "list_correspondents")["isError"]
    assert read(client, "list_tags")["count"] == 1


def test_metadata_lists(client: TestClient) -> None:
    token = Token.objects.create(user=UserFactory(superuser=True))
    client.headers["Authorization"] = f"Bearer {token.key}"
    for name, factory in (
        ("tags", TagFactory),
        ("document_types", DocumentTypeFactory),
        ("correspondents", CorrespondentFactory),
        ("storage_paths", StoragePathFactory),
        ("custom_fields", CustomFieldFactory),
    ):
        item = factory(name="Electricity")
        factory(name="Gas")
        data = read(client, f"list_{name}", name="LECT", page_size=1)
        assert data["count"] == 1
        assert data["results"][0]["id"] == item.id
        assert data["results"][0]["name"] == item.name
        assert "match" not in data["results"][0]


def test_similar_documents(client: TestClient) -> None:
    token = Token.objects.create(user=UserFactory(superuser=True))
    client.headers["Authorization"] = f"Token {token.key}"
    seed = DocumentFactory(title="Bank statement", content="Payments in August")
    match = DocumentFactory(title="Bank statement", content="Payments in September")
    for doc in (seed, match, DocumentFactory(title="Recipe", content="Milk and eggs")):
        get_backend().add_or_update(doc)
    hits = read(client, "search_documents", more_like_id=seed.id)
    assert match.id in [doc["id"] for doc in hits["results"]]
    for invalid in ({"query": "bank"}, {"ordering": "title"}, {"page_size": 51}):
        assert call(client, "search_documents", more_like_id=seed.id, **invalid)[
            "isError"
        ]
