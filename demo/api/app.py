"""Two isolated, read-only synthetic Orders targets; mode changes are local admin actions."""

from datetime import UTC, datetime
import secrets
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from contractlab.settings import settings


def create_demo(side: str) -> FastAPI:
    app = FastAPI(title=f"Orders demo {side}", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse({"error": "invalid_request"}, status_code=422)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse({"error": "unauthenticated"}, status_code=exc.status_code)

    def actor(authorization: str | None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Unauthenticated")
        token = authorization[7:]
        for name in ["alice", "bob", "admin"]:
            if secrets.compare_digest(token, settings().secret("demo-" + name)):
                return name
        raise HTTPException(401, "Unauthenticated")

    def broken() -> bool:
        return side == "candidate" and (settings().directory / "candidate-mode").read_text().strip() == "broken"

    def order() -> dict:
        body = {"id": "b-100" if side == "baseline" else "c-900", "owner": "alice", "total": 12900, "currency": "RUB", "updated_at": datetime.now(UTC).isoformat(), "request_id": str(uuid4())}
        if broken():
            body.pop("currency")
            body["total"] = "12900"
        return body

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/orders")
    def list_orders(limit: int = Query(default=10, ge=1, le=100), region: str | None = None, authorization: str | None = Header(default=None)):
        who = actor(authorization)
        if broken() and region is None:
            return JSONResponse({"error": "region_required"}, status_code=422)
        return {"items": [] if who == "bob" else [order()]}

    @app.get("/orders/{order_id}")
    def get_order(order_id: str, authorization: str | None = Header(default=None)):
        who = actor(authorization)
        expected_id = "b-100" if side == "baseline" else "c-900"
        if order_id != expected_id:
            return JSONResponse({"error": "not_found"}, status_code=404)
        if who == "bob" and not broken():
            return JSONResponse({"error": "forbidden"}, status_code=403)
        status = 202 if broken() and who != "bob" else 200
        return JSONResponse(order(), status_code=status)

    return app


baseline = create_demo("baseline")
candidate = create_demo("candidate")
