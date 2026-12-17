"""Google Workspace sign-in + JWT (employees.employee_roles)."""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
import jwt
from jwt import InvalidTokenError

from app import emaint_demo_permissions as perms
from app import mssql
from app.settings import api_port

_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
_JWT_ALG = "HS256"
_SESSION_MAX_SECONDS = 60 * 60 * 24 * 5  # absolute max from first sign-in
_EXCHANGE_CODE_TTL_SECONDS = 120
_ACTIVE_CACHE_TTL_SECONDS = 60
_log = logging.getLogger("app.auth_service")
_active_cache_lock = threading.Lock()
_active_cache: dict[str, tuple[float, bool]] = {}


class AuthFailure(ValueError):
    """Login rejection with optional email + stable reason code for audit."""

    def __init__(
        self,
        message: str,
        *,
        reason: str = "other",
        email: str | None = None,
    ):
        super().__init__(message)
        self.reason = reason
        self.email = email


def auth_required() -> bool:
    return (os.environ.get("EMAINT_DEMO_AUTH_REQUIRED") or "true").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def allowed_email_domain() -> str:
    return (os.environ.get("EMAINT_DEMO_ALLOWED_EMAIL_DOMAIN") or "dynamicgamingsolutions.com").strip().lower()


def jwt_secret() -> str:
    secret = (os.environ.get("EMAINT_DEMO_JWT_SECRET") or "").strip()
    if not secret:
        raise RuntimeError("EMAINT_DEMO_JWT_SECRET is not configured")
    return secret


def google_client_id() -> str:
    value = (os.environ.get("GOOGLE_OAUTH_CLIENT_ID") or "").strip()
    if not value:
        raise RuntimeError("GOOGLE_OAUTH_CLIENT_ID is not configured")
    return value


def google_client_secret() -> str:
    value = (os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET") or "").strip()
    if not value:
        raise RuntimeError("GOOGLE_OAUTH_CLIENT_SECRET is not configured")
    return value


def oauth_redirect_uri() -> str:
    if _local_oauth_enabled():
        local = (os.environ.get("EMAINT_DEMO_OAUTH_REDIRECT_URI_LOCAL") or "").strip()
        if local:
            return local
    value = (os.environ.get("EMAINT_DEMO_OAUTH_REDIRECT_URI") or "").strip()
    if not value:
        raise RuntimeError("EMAINT_DEMO_OAUTH_REDIRECT_URI is not configured")
    return value


def _local_oauth_enabled() -> bool:
    if api_port() != 9002:
        return False
    return bool((os.environ.get("EMAINT_DEMO_OAUTH_REDIRECT_URI_LOCAL") or "").strip())


def frontend_app_path() -> str:
    explicit = (os.environ.get("EMAINT_DEMO_FRONTEND_APP_PATH") or "").strip()
    if explicit:
        return explicit if explicit.startswith("/") else f"/{explicit}"
    if _local_oauth_enabled():
        return "/"
    return "/dgsappv1"


def frontend_origins() -> list[str]:
    origins: list[str] = []
    local = (os.environ.get("EMAINT_DEMO_FRONTEND_ORIGIN_LOCAL") or "").strip()
    if local:
        origins.append(local.rstrip("/"))
    raw = (os.environ.get("EMAINT_DEMO_FRONTEND_ORIGIN") or "").strip()
    if raw:
        origins.extend(part.strip().rstrip("/") for part in raw.split(",") if part.strip())
    if not origins:
        if _local_oauth_enabled():
            origins.append("http://localhost:8080")
        else:
            origins.append("https://www.collinsmediallc.com")
    seen: set[str] = set()
    out: list[str] = []
    for origin in origins:
        if origin not in seen:
            seen.add(origin)
            out.append(origin)
    return out


def frontend_origin() -> str:
    return frontend_origins()[0]


def frontend_page(path: str) -> str:
    path = path.lstrip("/")
    base = frontend_app_path().rstrip("/")
    origin = frontend_origin()
    if base:
        return f"{origin}/{base}/{path}"
    return f"{origin}/{path}"


def _return_to_allowed(parsed) -> bool:
    if parsed.scheme not in ("http", "https"):
        return False
    for allowed in frontend_origins():
        origin = urlparse(allowed)
        if parsed.scheme == origin.scheme and parsed.netloc == origin.netloc:
            return True
    if _local_oauth_enabled() and parsed.hostname in ("localhost", "127.0.0.1"):
        return True
    return False


def _catalog() -> str:
    return (os.environ.get("MSSQL_DATABASE") or "dgs_application_db").strip()


def _employee_by_email(email: str) -> dict[str, Any] | None:
    rows = mssql.query(
        """
        SELECT TOP 1
            er.reference_key AS employee_id,
            er.name,
            er.email,
            er.active,
            er.override_permissions,
            r.role AS role_name,
            r.permissions AS role_permissions
        FROM employees.employee_roles er
        LEFT JOIN employees.roles r ON r.reference_key = er.role_id
        WHERE LOWER(LTRIM(RTRIM(er.email))) = LOWER(LTRIM(RTRIM(%s)))
          AND er.active = 1
        """,
        (email,),
        database=_catalog(),
        profile="dashboard",
        load_env=False,
    )
    return rows[0] if rows else None


def employee_by_id(employee_id: str) -> dict[str, Any] | None:
    eid = (employee_id or "").strip()
    if not eid or len(eid) > 25:
        return None
    rows = mssql.query(
        """
        SELECT TOP 1
            er.reference_key AS employee_id,
            er.name,
            er.email,
            er.active,
            er.override_permissions,
            r.role AS role_name,
            r.permissions AS role_permissions
        FROM employees.employee_roles er
        LEFT JOIN employees.roles r ON r.reference_key = er.role_id
        WHERE er.reference_key = %s
          AND er.active = 1
          AND NULLIF(LTRIM(RTRIM(er.email)), N'') IS NOT NULL
        """,
        (eid,),
        database=_catalog(),
        profile="dashboard",
        load_env=False,
    )
    return rows[0] if rows else None


def effective_permissions(employee: dict[str, Any]) -> dict[str, str]:
    return perms.merge_permissions(
        employee.get("role_permissions"),
        employee.get("override_permissions"),
    )


def build_user_payload(employee: dict[str, Any]) -> dict[str, Any]:
    permission_map = effective_permissions(employee)
    tables = perms.allowed_table_ids(permission_map)
    return {
        "employee_id": employee["employee_id"],
        "name": employee.get("name"),
        "email": employee.get("email"),
        "role": employee.get("role_name"),
        "permissions": permission_map,
        "tables": tables,
    }


def _session_start_from_claims(claims: dict[str, Any]) -> int:
    raw = claims.get("session_start")
    if raw is None:
        raw = claims.get("iat")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(time.time())


def issue_jwt(user: dict[str, Any], *, session_start: int | None = None) -> str:
    """Issue JWT. ``session_start`` is the absolute session clock (5-day cap)."""
    now = int(time.time())
    started = int(session_start) if session_start is not None else now
    if now < started:
        started = now
    if now - started > _SESSION_MAX_SECONDS:
        raise ValueError("Session expired — sign in again")
    payload = {
        "sub": user["email"],
        "employee_id": user["employee_id"],
        "name": user.get("name"),
        "role": user.get("role"),
        "permissions": user.get("permissions") or {},
        "tables": user.get("tables") or [],
        "iat": now,
        "session_start": started,
        "exp": started + _SESSION_MAX_SECONDS,
    }
    return jwt.encode(payload, jwt_secret(), algorithm=_JWT_ALG)


def decode_jwt(token: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(token, jwt_secret(), algorithms=[_JWT_ALG])
    except InvalidTokenError as exc:
        raise ValueError("invalid or expired token") from exc
    started = _session_start_from_claims(claims)
    if int(time.time()) - started > _SESSION_MAX_SECONDS:
        raise ValueError("Session expired — sign in again")
    return claims


def refresh_user_session(token: str) -> tuple[dict[str, Any], str]:
    """Rebuild permissions from SQL; keep the same 5-day session_start clock."""
    claims = decode_jwt(token)
    assert_session_employee_active(claims.get("employee_id"))
    started = _session_start_from_claims(claims)
    employee_id = str(claims.get("employee_id") or "").strip()
    employee = employee_by_id(employee_id) if employee_id else None
    if not employee:
        email = (claims.get("sub") or "").strip().lower()
        employee = _employee_by_email(email) if email else None
    if not employee:
        raise ValueError("Account is inactive")
    user = build_user_payload(employee)
    return user, issue_jwt(user, session_start=started)


def _employee_is_active(employee_id: str) -> bool:
    """Live active flag for offboard kill-switch (cached briefly)."""
    eid = (employee_id or "").strip()
    if not eid or len(eid) > 25:
        return False
    now = time.time()
    with _active_cache_lock:
        hit = _active_cache.get(eid)
        if hit and hit[0] > now:
            return hit[1]
    try:
        rows = mssql.query(
            """
            SELECT TOP 1 CAST(er.active AS int) AS active
            FROM employees.employee_roles er
            WHERE er.reference_key = %s
            """,
            (eid,),
            database=_catalog(),
            profile="dashboard",
            load_env=False,
        )
        active = bool(rows and int(rows[0].get("active") or 0) == 1)
    except Exception:
        _log.exception("employee active check failed for %s", eid)
        # Fail closed on DB errors during re-check — do not keep a dead session alive.
        active = False
    with _active_cache_lock:
        _active_cache[eid] = (now + _ACTIVE_CACHE_TTL_SECONDS, active)
    return active


def assert_session_employee_active(employee_id: str | None) -> None:
    """Raise if the JWT subject is inactive/missing (offboard lag kill)."""
    if not _employee_is_active(str(employee_id or "")):
        raise ValueError("Account is inactive")


def invalidate_active_cache(employee_id: str | None = None) -> None:
    """Drop cached active flags (optional after admin toggles active)."""
    with _active_cache_lock:
        if employee_id:
            _active_cache.pop((employee_id or "").strip(), None)
        else:
            _active_cache.clear()


def user_from_claims(claims: dict[str, Any]) -> dict[str, Any]:
    permission_map = claims.get("permissions") or {}
    if not isinstance(permission_map, dict):
        permission_map = perms.parse_permissions_blob(str(permission_map))
    tables = claims.get("tables")
    if not tables:
        tables = perms.allowed_table_ids(permission_map)
    return {
        "employee_id": claims.get("employee_id"),
        "name": claims.get("name"),
        "email": claims.get("sub"),
        "role": claims.get("role"),
        "permissions": permission_map,
        "tables": tables,
    }


def _safe_return_path(return_to: str | None) -> str:
    default = frontend_page("dashboard.html")
    if not return_to:
        return default
    parsed = urlparse(return_to)
    if not _return_to_allowed(parsed):
        return default
    return return_to


def issue_oauth_state(return_to: str | None) -> str:
    now = int(time.time())
    payload = {
        "typ": "oauth",
        "return_to": _safe_return_path(return_to),
        "nonce": secrets.token_urlsafe(16),
        "iat": now,
        "exp": now + 600,
    }
    return jwt.encode(payload, jwt_secret(), algorithm=_JWT_ALG)


def decode_oauth_state(token: str) -> str:
    try:
        claims = jwt.decode(token, jwt_secret(), algorithms=[_JWT_ALG])
    except InvalidTokenError as exc:
        raise ValueError("invalid OAuth state") from exc
    if claims.get("typ") != "oauth":
        raise ValueError("invalid OAuth state")
    return _safe_return_path(claims.get("return_to"))


def google_login_url(return_to: str | None) -> str:
    state_token = issue_oauth_state(return_to)
    params = {
        "client_id": google_client_id(),
        "redirect_uri": oauth_redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "online",
        "include_granted_scopes": "true",
        "hd": allowed_email_domain(),
        "state": state_token,
        "prompt": "select_account",
    }
    return f"{_GOOGLE_AUTH_URL}?{urlencode(params)}"


def _verify_email_domain(email: str) -> None:
    domain = allowed_email_domain()
    if not email or "@" not in email:
        raise AuthFailure("Google account has no email", reason="no_email")
    if email.split("@", 1)[1].lower() != domain:
        raise AuthFailure(
            f"Sign-in must use @{domain}",
            reason="domain",
            email=email,
        )


async def exchange_code_for_user(code: str, state_token: str) -> tuple[dict[str, Any], str]:
    try:
        return_to = decode_oauth_state(state_token)
    except ValueError as exc:
        raise AuthFailure(str(exc), reason="oauth_state") from exc

    async with httpx.AsyncClient(timeout=30.0) as client:
        token_res = await client.post(
            _GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": google_client_id(),
                "client_secret": google_client_secret(),
                "redirect_uri": oauth_redirect_uri(),
                "grant_type": "authorization_code",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_res.status_code >= 400:
            raise AuthFailure("Google token exchange failed", reason="google_token")
        token_json = token_res.json()
        access_token = token_json.get("access_token")
        if not access_token:
            raise AuthFailure(
                "Google did not return an access token",
                reason="google_token",
            )

        user_res = await client.get(
            _GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if user_res.status_code >= 400:
            raise AuthFailure("Google userinfo failed", reason="google_userinfo")
        profile = user_res.json()

    email = (profile.get("email") or "").strip().lower()
    if not profile.get("verified_email", True):
        raise AuthFailure(
            "Google email is not verified",
            reason="unverified_email",
            email=email or None,
        )
    _verify_email_domain(email)

    employee = _employee_by_email(email)
    if not employee:
        raise AuthFailure(
            "No active employee record for this email",
            reason="no_employee",
            email=email,
        )

    user = build_user_payload(employee)
    return user, return_to


def _code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def log_sign_in(
    *,
    outcome: str,
    email: str | None = None,
    employee_id: str | None = None,
    failure_reason: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Append-only audit. Never raise into the login path."""
    try:
        mssql.execute(
            """
            INSERT INTO employees.auth_sign_in (
                outcome, failure_reason, email, employee_id, ip, user_agent
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                outcome,
                (failure_reason or None),
                (email or None),
                (employee_id or None),
                (ip or None),
                ((user_agent or "")[:512] or None),
            ),
            database=_catalog(),
        )
    except Exception:
        _log.exception("auth_sign_in write failed")


def mint_exchange_code(*, employee_id: str, email: str) -> str:
    """Opaque one-time code; only SHA-256 hash is stored."""
    code = secrets.token_urlsafe(32)
    digest = _code_hash(code)
    try:
        mssql.execute(
            """
            DELETE FROM employees.auth_exchange_code
            WHERE expires_at < SYSUTCDATETIME() OR used_at IS NOT NULL
            """,
            database=_catalog(),
        )
    except Exception:
        _log.exception("auth_exchange_code cleanup failed")
    mssql.execute(
        """
        INSERT INTO employees.auth_exchange_code (
            code_hash, employee_id, email, expires_at
        )
        VALUES (
            %s, %s, %s,
            DATEADD(second, %s, SYSUTCDATETIME())
        )
        """,
        (digest, employee_id, email, _EXCHANGE_CODE_TTL_SECONDS),
        database=_catalog(),
    )
    return code


def consume_exchange_code(code: str) -> dict[str, Any]:
    """Single-use: mark used, rebuild user from SQL (fresh permissions)."""
    raw = (code or "").strip()
    if not raw or len(raw) > 200:
        raise AuthFailure("Invalid or expired login code", reason="exchange_code")
    digest = _code_hash(raw)
    rows = mssql.query(
        """
        UPDATE employees.auth_exchange_code
        SET used_at = SYSUTCDATETIME()
        OUTPUT INSERTED.employee_id, INSERTED.email
        WHERE code_hash = %s
          AND used_at IS NULL
          AND expires_at > SYSUTCDATETIME()
        """,
        (digest,),
        database=_catalog(),
    )
    if not rows:
        raise AuthFailure("Invalid or expired login code", reason="exchange_code")
    email = (rows[0].get("email") or "").strip().lower()
    employee = _employee_by_email(email)
    if not employee:
        raise AuthFailure(
            "No active employee record for this email",
            reason="no_employee",
            email=email,
        )
    return build_user_payload(employee)
