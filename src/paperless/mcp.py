from datetime import date
from typing import Annotated
from typing import Any
from typing import Literal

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
from pydantic import PositiveInt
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

PageSize = Annotated[int, Field(ge=1, le=50)]
DOCUMENT_FIELDS = (
    "id,title,created,added,archive_serial_number,correspondent,document_type,tags"
)


def paginated(data: dict[str, Any], page: int, page_size: int) -> dict[str, Any]:
    return {
        "count": data["count"],
        "page": page,
        "page_size": page_size,
        "has_more": bool(data["next"]),
        "results": data["results"],
    }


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

    async def api_get(
        ctx: Context,
        path: str,
        *,
        optional: bool = False,
        **params: str | int | date | None,
    ) -> dict[str, Any]:
        # A fresh client per call keeps credentials and cookies request-local.
        request = ctx.request_context.request
        if request is None:
            raise ToolError("Missing HTTP request.")
        token = request.headers["authorization"].split()[1]
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=django_app),
            base_url=f"http://localhost{settings.BASE_URL}api/",
            headers={"Authorization": f"Token {token}"},
        ) as client:
            response = await client.get(
                path,
                params={
                    k: str(v) if isinstance(v, date) else v
                    for k, v in params.items()
                    if v is not None
                },
            )
        if optional and response.status_code == 403:
            return {"results": []}
        if not response.is_success:
            raise ToolError(
                f"Paperless API request failed (HTTP {response.status_code}).",
            )
        return response.json()

    async def describe_documents(ctx: Context, docs: list[dict[str, Any]]) -> None:
        # Resolve each kind of metadata once per page, subject to its own permissions.
        async def names(resource: str, ids: set[int]) -> dict[int, str]:
            if not ids:
                return {}
            data = await api_get(
                ctx,
                f"{resource}/",
                optional=True,
                id__in=",".join(map(str, ids)),
                page_size=len(ids),
            )
            return {item["id"]: item["name"] for item in data["results"]}

        request = ctx.request_context.request
        origin = settings.PAPERLESS_URL or (
            str(request.url.replace(path="/", query="")) if request else ""
        )
        origin = origin.rstrip("/")
        for doc in docs:
            doc["url"] = f"{origin}{settings.BASE_URL}documents/{doc['id']}"
        for field in ("correspondent", "document_type", "storage_path"):
            labels = await names(f"{field}s", {d[field] for d in docs if d.get(field)})
            for doc in docs:
                if doc.get(field) in labels:
                    doc[f"{field}_name"] = labels[doc[field]]
        tags = await names("tags", {tag for d in docs for tag in d["tags"]})
        fields = await names(
            "custom_fields",
            {f["field"] for d in docs for f in d.get("custom_fields", [])},
        )
        for doc in docs:
            for field_value in doc.get("custom_fields", []):
                if field_value["field"] in fields:
                    field_value["name"] = fields[field_value["field"]]
            doc["tag_names"] = [tags[tag] for tag in doc["tags"] if tag in tags]

    @server.tool(annotations=read_only)
    async def search_documents(
        ctx: Context,
        *,
        query: Annotated[str, Field(min_length=1)] | None = None,
        correspondent: str | None = None,
        document_type: str | None = None,
        tag: str | None = None,
        created_after: date | None = None,
        created_before: date | None = None,
        inbox: bool | None = None,
        untagged: bool | None = None,
        more_like_id: PositiveInt | None = None,
        ordering: Literal["created", "-created", "added", "-added", "title", "-title"]
        | None = None,
        page: PositiveInt = 1,
        page_size: PageSize = 10,
    ) -> dict[str, Any]:
        """List documents, search full text or find similar documents by more_like_id.

        Names match exactly, ignoring case. Creation dates are inclusive.
        Omit ordering for relevance in text searches. Use -added for newest uploads.
        """
        if query is not None and more_like_id is not None:
            raise ToolError("Use query or more_like_id, not both.")
        if more_like_id is not None and ordering is not None:
            raise ToolError("Similar documents are always ordered by relevance.")
        data = await api_get(
            ctx,
            "documents/",
            query=query,
            correspondent__name__iexact=correspondent,
            document_type__name__iexact=document_type,
            tags__name__iexact=tag,
            created__gte=created_after,
            created__lte=created_before,
            is_in_inbox=inbox,
            is_tagged=None if untagged is None else not untagged,
            more_like_id=more_like_id,
            ordering=ordering,
            fields=DOCUMENT_FIELDS,
            page=page,
            page_size=page_size,
        )
        await describe_documents(ctx, data["results"])
        return paginated(data, page, page_size)

    @server.tool(annotations=read_only)
    async def get_document(
        document_id: PositiveInt,
        ctx: Context,
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: PositiveInt | None = None,
    ) -> dict[str, Any]:
        """Read document metadata and text. Use a zero-based offset and a character limit."""
        doc = await api_get(
            ctx,
            f"documents/{document_id}/",
            fields=f"{DOCUMENT_FIELDS},storage_path,custom_fields,content",
        )
        await describe_documents(ctx, [doc])
        content = doc["content"]
        doc["content_length"] = len(content)
        doc["content"] = content[offset : None if limit is None else offset + limit]
        return doc

    def register_list_tool(resource: str) -> None:
        @server.tool(
            name=f"list_{resource}",
            description=f"List visible {resource.replace('_', ' ')}. Optionally filter by part of a name.",
            annotations=read_only,
        )
        async def list_metadata(
            ctx: Context,
            name: str | None = None,
            page: PositiveInt = 1,
            page_size: PageSize = 25,
        ) -> dict[str, Any]:
            data = await api_get(
                ctx,
                f"{resource}/",
                name__icontains=name,
                page=page,
                page_size=page_size,
            )
            fields = (
                "id",
                "name",
                "document_count",
                "is_inbox_tag",
                "parent",
                "data_type",
                "extra_data",
            )
            data["results"] = [
                {k: item[k] for k in fields if k in item} for item in data["results"]
            ]
            return paginated(data, page, page_size)

    for resource in (
        "tags",
        "correspondents",
        "document_types",
        "custom_fields",
        "storage_paths",
    ):
        register_list_tool(resource)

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
