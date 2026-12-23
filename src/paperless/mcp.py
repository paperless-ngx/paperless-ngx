from typing import Annotated
from typing import Any

import httpx2
from asgiref.sync import ThreadSensitiveContext
from channels.db import database_sync_to_async
from django.conf import settings
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.routing import Route
from starlette.routing import Router
from starlette.types import ASGIApp
from starlette.types import Receive
from starlette.types import Scope
from starlette.types import Send


class TokenAuth:
    """Require a valid API token even for initialization and tool discovery."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = Headers(scope=scope).getlist("authorization")
        parts = headers[0].split() if len(headers) == 1 else []
        try:
            if len(parts) != 2 or parts[0].lower() not in {"bearer", "token"}:
                raise AuthenticationFailed
            authenticate = TokenAuthentication().authenticate_credentials
            async with ThreadSensitiveContext():
                await database_sync_to_async(authenticate)(parts[1])
        except AuthenticationFailed:
            response = Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def mcp_router(default: ASGIApp, django_app: ASGIApp) -> Router:
    server = MCPServer("Paperless-ngx")
    read_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    async def api_get(ctx: Context, path: str, **params: str | int) -> dict[str, Any]:
        # A fresh client per call keeps credentials and cookies request-local.
        request = ctx.request_context.request
        if request is None:
            raise ToolError("Missing HTTP request.")
        token = request.headers["authorization"].split()[1]
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=django_app),
            base_url=f"http://localhost{settings.BASE_URL}api/documents/",
            headers={"Authorization": f"Token {token}"},
        ) as client:
            response = await client.get(path, params=params)
        if not response.is_success:
            raise ToolError(f"Document request failed (HTTP {response.status_code}).")
        return response.json()

    @server.tool(annotations=read_only)
    async def search_documents(
        query: Annotated[str, Field(min_length=1)],
        ctx: Context,
        page: Annotated[int, Field(ge=1)] = 1,
    ) -> dict[str, Any]:
        """Search Paperless full text. Returns ten matches per page with document IDs."""
        data = await api_get(
            ctx,
            "",
            query=query,
            fields="id,title,created,correspondent",
            page=page,
            page_size=10,
        )
        return {"count": data["count"], "results": data["results"]}

    @server.tool(annotations=read_only)
    async def get_document(
        document_id: Annotated[int, Field(gt=0)],
        ctx: Context,
    ) -> dict[str, Any]:
        """Get a Paperless document's metadata and extracted text by ID."""
        return await api_get(
            ctx,
            f"{document_id}/",
            fields="id,title,created,correspondent,document_type,tags,content",
        )

    hosts = [host for host in settings.ALLOWED_HOSTS if host != "*"]
    hosts.extend(["localhost", "127.0.0.1", "[::1]"])
    security = TransportSecuritySettings(
        allowed_hosts=hosts + [f"{host}:*" for host in hosts],
        allowed_origins=settings.CORS_ALLOWED_ORIGINS,
    )

    async def handle_request(scope: Scope, receive: Receive, send: Send) -> None:
        # Granian's asginl mode sends no lifespan events. Each stateless
        # request owns a single-use session manager and closes it on return.
        app = server.streamable_http_app(
            streamable_http_path="/mcp/",
            stateless_http=True,
            json_response=True,
            transport_security=security,
        )
        async with app.router.lifespan_context(app):
            await app(scope, receive, send)

    return Router(
        routes=[Route("/mcp/", TokenAuth(handle_request))],
        default=default,
    )
