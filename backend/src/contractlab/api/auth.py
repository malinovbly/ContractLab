"""Opaque sessions and a distinct revocable, installation-scoped CI identity."""

import secrets
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field, SecretStr
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from contractlab.adapters.crypto import token_hash
from contractlab.adapters.database import transaction
from contractlab.adapters.models import ApiToken, AuditEvent, AuthSession, LoginLimit, Operator, now
from contractlab.domain.configuration import DTO
from contractlab.domain.openapi import InputError
from contractlab.settings import settings

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
hasher = PasswordHasher()
# Constant dummy hash prevents a cheaper path for unknown login names.
DUMMY = hasher.hash(secrets.token_urlsafe(24))


class ApiError(InputError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code, message=message)
        self.status = status


class Login(DTO):
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=500)


def check_origin(request: Request) -> None:
    if request.headers.get("origin") != settings().origin:
        raise ApiError(403, "origin_forbidden", "Источник запроса не разрешён")


def identity(request: Request) -> dict:
    authorization = request.headers.get("authorization")
    if authorization is not None:
        if not authorization.startswith("Bearer ") or len(authorization) > 300:
            raise ApiError(401, "unauthorized", "Требуется вход")
        with transaction() as db:
            token = db.scalar(
                select(ApiToken).where(
                    ApiToken.token_hash == token_hash(authorization[7:]),
                    ApiToken.revoked_at.is_(None),
                    ApiToken.expires_at > now(),
                )
            )
            if token is None:
                raise ApiError(401, "unauthorized", "Требуется вход")
            return {"role": "ci", "id": str(token.id), "csrf": None}
    value = request.cookies.get("contractlab_session", "")
    if not value or len(value) > 200:
        raise ApiError(401, "unauthorized", "Требуется вход")
    with transaction() as db:
        session = db.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == token_hash(value),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now(),
            )
        )
        if session is None:
            raise ApiError(401, "session_expired", "Сессия истекла. Войдите снова")
        csrf = token_hash(value + ":csrf")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            check_origin(request)
            if not secrets.compare_digest(
                token_hash(request.headers.get("x-csrf-token", "")), session.csrf_hash
            ):
                raise ApiError(403, "csrf_invalid", "Защитный токен недействителен")
        return {"role": "operator", "id": str(session.id), "csrf": csrf}


def operator(user: Annotated[dict, Depends(identity)]) -> dict:
    if user["role"] != "operator":
        raise ApiError(403, "operator_required", "Действие доступно только оператору")
    return user


@router.post("/login")
def login(payload: Login, request: Request, response: Response) -> dict:
    check_origin(request)
    key = token_hash(
        (request.client.host if request.client else "local") + ":" + payload.login.casefold()
    )
    failed = False
    with transaction() as db:
        db.execute(
            insert(LoginLimit)
            .values(key=key, failures=0, window_start=now())
            .on_conflict_do_nothing()
        )
        limit = db.get(LoginLimit, key, with_for_update=True)
        if limit is None:
            raise ApiError(503, "limiter_unavailable", "Вход временно недоступен")
        if limit.window_start + timedelta(minutes=1) <= now():
            limit.failures, limit.window_start = 0, now()
        if limit.failures >= 5:
            raise ApiError(429, "login_rate_limit", "Слишком много попыток. Повторите через минуту")
        account = db.scalar(select(Operator).where(Operator.login == payload.login))
        valid: bool
        try:
            valid = hasher.verify(
                account.password_hash if account else DUMMY, payload.password.get_secret_value()
            )
        except VerificationError:
            valid = False
        if not valid or account is None:
            limit.failures += 1
            failed = True
        else:
            value = secrets.token_urlsafe(32)
            csrf = token_hash(value + ":csrf")
            # Revoke prior cookie session on login rotation.
            previous = request.cookies.get("contractlab_session")
            if previous:
                prior = db.scalar(
                    select(AuthSession).where(AuthSession.token_hash == token_hash(previous))
                )
                if prior:
                    prior.revoked_at = now()
            db.add(
                AuthSession(
                    token_hash=token_hash(value),
                    csrf_hash=token_hash(csrf),
                    expires_at=now() + timedelta(hours=8),
                )
            )
            db.add(AuditEvent(actor="operator", action="login", outcome="success"))
            limit.failures = 0
    if failed:
        raise ApiError(401, "invalid_credentials", "Неверный логин или пароль")
    response.set_cookie(
        "contractlab_session",
        value,
        httponly=True,
        secure=settings().mode == "production",
        samesite="strict",
        max_age=28800,
        path="/",
    )
    return {"role": "operator", "csrf": csrf, "login": settings().operator_login}


@router.get("/me")
def me(user: Annotated[dict, Depends(identity)]) -> dict:
    return {**user, "login": settings().operator_login if user["role"] == "operator" else "CI"}


@router.post("/logout")
def logout(response: Response, user: Annotated[dict, Depends(operator)]) -> dict:
    with transaction() as db:
        session = db.get(AuthSession, UUID(user["id"]))
        if session is not None:
            session.revoked_at = now()
    response.delete_cookie("contractlab_session", path="/")
    return {"status": "logged_out"}


class TokenInput(DTO):
    label: str = Field(min_length=1, max_length=100)
    days: int = Field(default=30, ge=1, le=30)


@router.get("/ci-tokens", dependencies=[Depends(operator)])
def tokens() -> list[dict]:
    with transaction() as db:
        return [
            {
                "id": row.id,
                "label": row.label,
                "expires_at": row.expires_at,
                "revoked_at": row.revoked_at,
            }
            for row in db.scalars(select(ApiToken).order_by(ApiToken.created_at.desc()).limit(100))
        ]


@router.post("/ci-tokens", dependencies=[Depends(operator)])
def issue_token(payload: TokenInput) -> dict:
    value = secrets.token_urlsafe(32)
    with transaction() as db:
        token = ApiToken(
            label=payload.label,
            token_hash=token_hash(value),
            expires_at=now() + timedelta(days=payload.days),
        )
        db.add(token)
        db.flush()
        return {"id": token.id, "token": value, "expires_at": token.expires_at, "role": "ci"}


@router.delete("/ci-tokens/{token_id}", dependencies=[Depends(operator)])
def revoke_token(token_id: UUID) -> dict:
    with transaction() as db:
        token = db.get(ApiToken, token_id)
        if token is None:
            raise ApiError(404, "not_found", "Токен не найден")
        token.revoked_at = token.revoked_at or now()
    return {"status": "revoked"}
