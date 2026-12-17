"""Google OAuth + session JWT for DGS App / eMaint demo."""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app import auth_service
from app import view_as

router = APIRouter(prefix="/api/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)


class SessionExchangeBody(BaseModel):
    code: str = Field(..., min_length=8, max_length=200)


def _client_ip(request: Request) -> str:
    forwarded = (request.headers.get("cf-connecting-ip") or "").strip()
    if forwarded:
        return forwarded[:80]
    xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if xff:
        return xff[:80]
    if request.client and request.client.host:
        return request.client.host[:80]
    return "unknown"


def _user_agent(request: Request) -> str:
    return (request.headers.get("user-agent") or "")[:512]


@router.get("/config")
def auth_config():
    return {
        "required": auth_service.auth_required(),
        "domain": auth_service.allowed_email_domain(),
        "login_path": "/api/auth/google/start",
    }


@router.get("/google/start")
def google_start(return_to: str | None = Query(None, max_length=500)):
    if not auth_service.auth_required():
        raise HTTPException(status_code=400, detail="Demo auth is disabled on this server")
    try:
        url = auth_service.google_login_url(return_to)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RedirectResponse(url=url, status_code=302)


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
):
    ip = _client_ip(request)
    ua = _user_agent(request)
    login = auth_service.frontend_page("login.html")

    if error:
        auth_service.log_sign_in(
            outcome="failure",
            failure_reason="google_denied",
            ip=ip,
            user_agent=ua,
        )
        return RedirectResponse(
            url=f"{login}?error={quote(error)}",
            status_code=302,
        )
    if not code or not state:
        auth_service.log_sign_in(
            outcome="failure",
            failure_reason="missing_code_or_state",
            ip=ip,
            user_agent=ua,
        )
        raise HTTPException(status_code=400, detail="Missing code or state")
    try:
        user, return_to = await auth_service.exchange_code_for_user(code, state)
        login_code = auth_service.mint_exchange_code(
            employee_id=str(user["employee_id"]),
            email=str(user["email"]),
        )
    except auth_service.AuthFailure as exc:
        auth_service.log_sign_in(
            outcome="failure",
            failure_reason=exc.reason,
            email=exc.email,
            ip=ip,
            user_agent=ua,
        )
        return RedirectResponse(
            url=f"{login}?error={quote(str(exc))}",
            status_code=302,
        )
    except ValueError as exc:
        detail = str(exc)
        auth_service.log_sign_in(
            outcome="failure",
            failure_reason="other",
            ip=ip,
            user_agent=ua,
        )
        return RedirectResponse(
            url=f"{login}?error={quote(detail)}",
            status_code=302,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    sep = "&" if "?" in return_to else "?"
    dest = f"{return_to}{sep}login_code={quote(login_code)}"
    return RedirectResponse(url=dest, status_code=302)


@router.post("/session")
def auth_session(body: SessionExchangeBody, request: Request) -> dict[str, Any]:
    """Exchange one-time login_code for JWT. JWT never appears in a redirect URL."""
    if not auth_service.auth_required():
        raise HTTPException(status_code=400, detail="Demo auth is disabled on this server")
    ip = _client_ip(request)
    ua = _user_agent(request)
    try:
        user = auth_service.consume_exchange_code(body.code)
        token = auth_service.issue_jwt(user)
    except auth_service.AuthFailure as exc:
        auth_service.log_sign_in(
            outcome="failure",
            failure_reason=exc.reason,
            email=exc.email,
            ip=ip,
            user_agent=ua,
        )
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    auth_service.log_sign_in(
        outcome="success",
        email=user.get("email"),
        employee_id=user.get("employee_id"),
        ip=ip,
        user_agent=ua,
    )
    return {
        "token": token,
        "user": {
            "employee_id": user.get("employee_id"),
            "name": user.get("name"),
            "email": user.get("email"),
            "role": user.get("role"),
        },
    }


@router.get("/me")
def auth_me(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> dict[str, Any]:
    if not auth_service.auth_required():
        return {
            "auth_required": False,
            "user": None,
            "can_view_as": False,
            "view_as": None,
            "token": None,
        }
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Sign in required")
    raw = (credentials.credentials or "").strip()
    if not raw:
        raise HTTPException(status_code=401, detail="Sign in required")
    try:
        user, token = auth_service.refresh_user_session(raw)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    user = view_as.apply(user, request.headers.get(view_as.HEADER))
    return {
        "auth_required": True,
        "user": view_as.public_user(user),
        "can_view_as": bool(user.get("can_view_as")),
        "view_as": user.get("view_as"),
        "token": token,
    }
