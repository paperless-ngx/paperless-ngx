import json
from collections.abc import Iterator
from contextlib import closing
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
from paperless_testing.factories import DocumentFactory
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


@pytest.mark.parametrize("scheme", ["Token", "Bearer"])
def test_tools(client: TestClient, scheme: str) -> None:
    user = UserFactory()
    grant_global(user, "view_document")
    token = Token.objects.create(user=user)
    client.headers["Authorization"] = f"{scheme} {token.key}"
    tools = rpc(client, "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == {"get_document", "search_documents"}
    assert all(t["annotations"]["readOnlyHint"] for t in tools)

    own = DocumentFactory(title="Invoice", content="My purchase", owner=user)
    private = DocumentFactory(title="Invoice", content="Private", owner=UserFactory())
    for doc in (own, private):
        get_backend().add_or_update(doc)

    def call(name: str, **arguments: Any) -> dict[str, Any]:
        response = rpc(client, "tools/call", name=name, arguments=arguments)
        return response.json()["result"]

    result = call("search_documents", query="invoice")
    hits = json.loads(result["content"][0]["text"])
    assert hits["count"] == 1
    assert [hit["id"] for hit in hits["results"]] == [own.id]
    assert "content" not in hits["results"][0]

    result = call("get_document", document_id=own.id)
    assert json.loads(result["content"][0]["text"])["content"] == own.content
    denied = call("get_document", document_id=private.id)
    assert denied["isError"]
    assert private.content not in str(denied)
    assert call("get_document", document_id=0)["isError"]
    token.delete()
    assert rpc(client, "tools/list").status_code == 401
