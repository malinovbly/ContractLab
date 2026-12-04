"""Same-origin API and built React assets. No CDN or public business endpoints."""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from contractlab.adapters.database import ready
from contractlab.adapters.logging import configure_logging
from contractlab.api.auth import ApiError, operator
from contractlab.api.auth import router as auth_router
from contractlab.api.routes import router
from contractlab.application.runs import reconcile
from contractlab.domain.openapi import InputError

logger = logging.getLogger("contractlab")
configure_logging("api")
FRONTEND = Path(__file__).resolve().parents[4] / "frontend" / "dist"


async def reconciliation_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(reconcile)
        except Exception:
            logger.error(json.dumps({"event": "reconcile_unavailable"}))
        await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if not ready():
        raise RuntimeError("Database schema mismatch; run singleton migration before API startup")
    task = asyncio.create_task(reconciliation_loop())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(
    title="ContractLab",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
app.include_router(auth_router)
app.include_router(router)


def problem(
    request: Request, status: int, code: str, detail: str, fields: list | None = None
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    headers = {"Retry-After": "60"} if status == 429 else None
    return JSONResponse(
        {
            "type": "about:blank",
            "title": "Ошибка запроса",
            "status": status,
            "code": code,
            "detail": detail,
            "instance": getattr(request.scope.get("route"), "path", "/"),
            "request_id": request_id,
            "field_errors": fields or [],
        },
        status_code=status,
        headers=headers,
    )


@app.exception_handler(InputError)
async def input_error(request: Request, exc: InputError) -> JSONResponse:
    default_status = (
        413
        if exc.code == "upload_limit"
        else 400
        if exc.code in {"parse_error", "invalid_number", "duplicate_key"}
        else 503
        if exc.code == "parser_failed"
        else 422
    )
    status = getattr(exc, "status", default_status)
    return problem(
        request,
        status,
        exc.code,
        exc.message,
        [{"pointer": exc.pointer, "code": exc.code}] if exc.pointer else [],
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Never echo Pydantic input/context; it may contain a password/token.
    return problem(
        request,
        422,
        "validation_error",
        "Проверьте заполнение полей",
        [
            {"pointer": "/" + "/".join(str(x) for x in e["loc"]), "code": e["type"]}
            for e in exc.errors()
        ],
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error(
        json.dumps(
            {
                "event": "database_unavailable",
                "request_id": getattr(request.state, "request_id", None),
            }
        )
    )
    return problem(request, 503, "database_unavailable", "Хранилище временно недоступно")


@app.middleware("http")
async def security(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request.state.request_id = str(uuid.uuid4())
    started = time.monotonic()
    try:
        response = await call_next(request)
    except Exception:
        logger.error(
            json.dumps({"event": "request_failed", "request_id": request.state.request_id})
        )
        response = problem(request, 500, "internal_error", "Внутренняя ошибка")
    response.headers.update(
        {
            "X-Request-ID": request.state.request_id,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": response.headers.get(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'",
            ),
            "Cache-Control": "no-store",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    route = request.scope.get("route")
    logger.info(
        json.dumps(
            {
                "event": "request",
                "request_id": request.state.request_id,
                "route": route.path if route else "unmatched",
                "method": request.method,
                "status": response.status_code,
                "elapsed_ms": int((time.monotonic() - started) * 1000),
            }
        )
    )
    return response


class BodyLimit:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("method") in {"POST", "PATCH", "PUT", "DELETE"}:
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > 2 * 1024 * 1024 + 65536:
                    response = JSONResponse(
                        {
                            "type": "about:blank",
                            "title": "Ошибка запроса",
                            "status": 413,
                            "code": "upload_limit",
                            "detail": "Превышен размер запроса",
                            "instance": "/",
                            "request_id": str(uuid.uuid4()),
                            "field_errors": [],
                        },
                        status_code=413,
                    )
                    await response(scope, receive, send)
                    return
                if not message.get("more_body"):
                    break
            delivered = False

            async def replay_body() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, replay_body, send)
        else:
            await self.app(scope, receive, send)


app.add_middleware(BodyLimit)


@app.get("/health/live", include_in_schema=False)
def live() -> dict[str, str]:
    return {"status": "live"}


@app.get("/health/ready", include_in_schema=False)
def readiness() -> JSONResponse:
    return JSONResponse(
        {"status": "ready" if ready() else "unavailable"}, status_code=200 if ready() else 503
    )


@app.get("/api/v1/openapi.json", dependencies=[Depends(operator)], include_in_schema=False)
def openapi() -> dict[str, Any]:
    return app.openapi()


if (FRONTEND / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")

if (FRONTEND / "docs-assets").exists():
    app.mount("/docs-assets", StaticFiles(directory=FRONTEND / "docs-assets"), name="docs-assets")


@app.get("/api/v1/docs", dependencies=[Depends(operator)], include_in_schema=False)
def api_documentation() -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="ru"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>ContractLab API</title><link rel="stylesheet" href="/docs-assets/swagger-ui.css">'
        '<body><div id="swagger-ui"></div>'
        '<script src="/docs-assets/swagger-ui-bundle.js"></script>'
        '<script src="/docs-assets/init.js"></script></body></html>'
    )


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str) -> Response:
    if path.startswith(("api/", "health/")):
        raise ApiError(404, "not_found", "Ресурс не найден")
    if not (FRONTEND / "index.html").exists():
        return JSONResponse(
            {"status": "ui_not_built", "detail": "Frontend build pending"}, status_code=503
        )
    return FileResponse(FRONTEND / "index.html")
