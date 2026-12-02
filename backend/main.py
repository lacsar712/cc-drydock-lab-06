"""坞检台 Starlette application entry."""
from __future__ import annotations

from starlette.applications import Starlette

from starlette.middleware.sessions import SessionMiddleware

from auth import session_middleware_kwargs
from routes.api import api_routes
from routes.pages import page_routes
from routes.stubs import stub_routes
from seed import seed_data

seed_data()

app = Starlette(
    debug=False,
    routes=[*page_routes, *api_routes, *stub_routes],
)
app.add_middleware(SessionMiddleware, **session_middleware_kwargs())