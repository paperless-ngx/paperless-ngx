import os
from typing import TYPE_CHECKING
from typing import cast

from django.conf import settings
from django.core.asgi import get_asgi_application

# Fetch Django ASGI application early to ensure AppRegistry is populated
# before importing consumers and AuthMiddlewareStack that may import ORM
# models.

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "paperless.settings")
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter  # noqa: E402
from channels.routing import URLRouter  # noqa: E402

from paperless.urls import websocket_urlpatterns  # noqa: E402

if TYPE_CHECKING:
    from starlette.types import ASGIApp

paperless_app = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AuthMiddlewareStack(URLRouter(websocket_urlpatterns)),
    },
)


def create_application() -> "ASGIApp":
    # Channels and Django use narrower ASGI scope types than Starlette.
    default = cast("ASGIApp", paperless_app)
    if settings.MCP_ENABLED:
        from paperless.mcp import mcp_router

        return mcp_router(default, cast("ASGIApp", django_asgi_app))

    return default


application = create_application()

import logging  # noqa: E402

from paperless.version import __full_version_str__  # noqa: E402

logger = logging.getLogger("paperless.asgi")
logger.info(f"[init] Paperless-ngx version: v{__full_version_str__}")
