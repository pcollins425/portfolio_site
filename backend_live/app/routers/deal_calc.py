"""Native Deal Calculator — Ready-WH rates + version / approval store.

Math lives in the browser (same lease engine as TJ Ready-WH calc).
This router serves catalog/rates and persists deal versions in
``sales.deal_calc_version``.

Management approve (Slice 1): role from ``employees.employee_roles`` /
``employees.roles`` is management when it is **not** Sales, Sales Support,
or Technician. Refine later.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import mssql
from app import permission_catalog as cat
from app.auth_deps import require_area_read, require_demo_user

router = APIRouter(
    prefix="/api/sales/deal-calc",
    tags=["deal-calc"],
    dependencies=[Depends(require_area_read(cat.DEALS_AREA))],
)

# Roles that are NOT management for approve (quick start — refine later).
_NON_MANAGEMENT_ROLES = frozenset({"Sales", "Sales Support", "Technician"})

_RATES_PATH = Path(__file__).resolve().parents[1] / "static_data" / "deal_calc_rates.json"
_RATES_CACHE: dict[str, Any] | None = None
_RATES_MTIME: float | None = None


def _catalog() -> str:
    return (os.environ.get("MSSQL_DATABASE") or "dgs_application_db").strip()


def _q(sql: str, params=None):
    return mssql.query(sql, params=params, database=_catalog(), profile="field", load_env=False)


def _x(sql: str, params=None) -> int:
    return mssql.execute(sql, params=params, database=_catalog(), profile="field", load_env=False)


def _s(v: Any) -> str:
    return "" if v is None else str(v).strip()


def _actor(user: dict[str, Any] | None) -> tuple[str, str, str]:
    if not user:
        return "LOCAL", "Local (auth off)", ""
    return (
        _s(user.get("employee_id")) or "UNKNOWN",
        _s(user.get("name")) or _s(user.get("email")) or "Unknown",
        _s(user.get("role")),
    )


def is_management(user: dict[str, Any] | None) -> bool:
    """True when the signed-in role may approve yellow-light deals."""
    if user is None:
        return True
    role = _s(user.get("role"))
    if not role:
        return False
    return role not in _NON_MANAGEMENT_ROLES


def _load_rates() -> dict[str, Any]:
    global _RATES_CACHE, _RATES_MTIME
    if not _RATES_PATH.is_file():
        raise HTTPException(status_code=503, detail="Deal calc rates file missing")
    mtime = _RATES_PATH.stat().st_mtime
    if _RATES_CACHE is None or _RATES_MTIME != mtime:
        with _RATES_PATH.open(encoding="utf-8") as f:
            _RATES_CACHE = json.load(f)
        _RATES_MTIME = mtime
    return _RATES_CACHE


def _next_key() -> tuple[str, int]:
    rows = _q("SELECT NEXT VALUE FOR sales.seq_deal_calc_version_index_key AS n")
    n = int(rows[0]["n"])
    return f"DCV-{n:06d}", n


def _row_out(row: dict[str, Any]) -> dict[str, Any]:
    deal = None
    result = None
    try:
        deal = json.loads(row.get("deal_json") or "{}")
    except json.JSONDecodeError:
        deal = {}
    try:
        raw = row.get("result_json")
        result = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        result = None
    return {
        "id": row.get("reference_key"),
        "created_by_employee_id": row.get("created_by_employee_id"),
        "created_by_name": row.get("created_by_name"),
        "title": row.get("title"),
        "casino_name": row.get("casino_name"),
        "status": row.get("status"),
        "payback_months": row.get("payback_months"),
        "light": row.get("light"),
        "deal": deal,
        "result": result,
        "rates_as_of": row.get("rates_as_of").isoformat() if row.get("rates_as_of") else None,
        "approved_by_employee_id": row.get("approved_by_employee_id"),
        "approved_by_name": row.get("approved_by_name"),
        "approved_at": row.get("approved_at").isoformat() if row.get("approved_at") else None,
        "approval_note": row.get("approval_note"),
        "insert_date": row.get("insert_date").isoformat() if row.get("insert_date") else None,
        "update_date": row.get("update_date").isoformat() if row.get("update_date") else None,
        "update_by": row.get("update_by"),
    }


class SaveBody(BaseModel):
    title: str | None = None
    casino_name: str | None = None
    deal: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    payback_months: float | None = None
    light: Literal["green", "yellow", "red"] | None = None
    submit: bool = False
    id: str | None = None


class DecideBody(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = None


@router.get("/meta")
def meta(user: Annotated[dict[str, Any] | None, Depends(require_demo_user)]):
    eid, name, role = _actor(user)
    return {
        "management": is_management(user),
        "role": role,
        "employee_id": eid,
        "name": name,
        "non_management_roles": sorted(_NON_MANAGEMENT_ROLES),
        "lights": {
            "green": "Payback ≤ 18 months — no approval needed",
            "yellow": "Payback 18–24 months — management approval required",
            "red": "Payback > 24 months — change terms before sending",
        },
    }


@router.get("/rates")
def rates():
    data = _load_rates()
    mtime = datetime.fromtimestamp(_RATES_PATH.stat().st_mtime, tz=timezone.utc)
    return {
        "as_of": mtime.isoformat(),
        "source": "static_data/deal_calc_rates.json",
        "note": "Ready Warehouse catalog; lease investment uses remaining book",
        "rates": data,
    }


@router.get("/versions")
def list_versions(
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)],
    status: str | None = None,
    mine: bool = False,
    limit: int = 50,
):
    lim = max(1, min(int(limit or 50), 200))
    eid, _, _ = _actor(user)
    clauses: list[str] = []
    params: list[Any] = []
    st = _s(status).lower()
    if st:
        clauses.append("status = %s")
        params.append(st)
    if mine and eid and eid != "LOCAL":
        clauses.append("created_by_employee_id = %s")
        params.append(eid)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    # TOP uses a bounded literal (1–200); filter params stay parameterized.
    rows = _q(
        f"""
        SELECT TOP ({lim})
            reference_key, created_by_employee_id, created_by_name, title, casino_name,
            status, payback_months, light, deal_json, result_json, rates_as_of,
            approved_by_employee_id, approved_by_name, approved_at, approval_note,
            insert_date, update_date, update_by
        FROM sales.deal_calc_version
        {where}
        ORDER BY update_date DESC
        """,
        params,
    )
    return {
        "management": is_management(user),
        "versions": [_row_out(r) for r in rows],
    }


@router.get("/versions/{version_id}")
def get_version(version_id: str):
    vid = _s(version_id)
    if not vid:
        raise HTTPException(status_code=400, detail="Missing id")
    rows = _q(
        """
        SELECT TOP 1
            reference_key, created_by_employee_id, created_by_name, title, casino_name,
            status, payback_months, light, deal_json, result_json, rates_as_of,
            approved_by_employee_id, approved_by_name, approved_at, approval_note,
            insert_date, update_date, update_by
        FROM sales.deal_calc_version
        WHERE reference_key = %s
        """,
        (vid,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Version not found")
    return _row_out(rows[0])


@router.post("/versions")
def save_version(
    body: SaveBody,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)],
):
    eid, name, _ = _actor(user)
    if not body.deal:
        raise HTTPException(status_code=400, detail="deal required")

    light = body.light
    if light is None and body.result and isinstance(body.result.get("light"), str):
        light = body.result.get("light")  # type: ignore[assignment]
    if light not in (None, "green", "yellow", "red"):
        raise HTTPException(status_code=400, detail="Invalid light")

    status = "draft"
    if body.submit:
        if light == "red":
            raise HTTPException(
                status_code=400,
                detail="Red light deals cannot be submitted — change terms first",
            )
        if light == "green":
            status = "approved"
        else:
            status = "pending_approval"

    deal_json = json.dumps(body.deal, separators=(",", ":"))
    result_json = json.dumps(body.result, separators=(",", ":")) if body.result is not None else None
    title = _s(body.title)[:200] or None
    casino = _s(body.casino_name)[:200] or _s(body.deal.get("casino"))[:200] or None
    rates_as_of = datetime.fromtimestamp(_RATES_PATH.stat().st_mtime, tz=timezone.utc) if _RATES_PATH.is_file() else None

    existing_id = _s(body.id)
    if existing_id:
        rows = _q(
            "SELECT TOP 1 reference_key, status, created_by_employee_id FROM sales.deal_calc_version WHERE reference_key = %s",
            (existing_id,),
        )
        if not rows:
            raise HTTPException(status_code=404, detail="Version not found")
        if rows[0].get("status") in ("approved", "rejected"):
            raise HTTPException(
                status_code=400,
                detail="Closed versions are read-only — start a new draft",
            )
        if (
            eid not in ("LOCAL", "UNKNOWN")
            and rows[0].get("created_by_employee_id") != eid
            and not is_management(user)
        ):
            raise HTTPException(status_code=403, detail="Not your version")

        new_status = status if body.submit else rows[0]["status"]
        auto_approve = new_status == "approved"
        _x(
            """
            UPDATE sales.deal_calc_version
            SET update_date = SYSUTCDATETIME(),
                update_by = %s,
                title = %s,
                casino_name = %s,
                status = %s,
                payback_months = %s,
                light = %s,
                deal_json = %s,
                result_json = %s,
                rates_as_of = %s,
                approved_by_employee_id = CASE WHEN %s = 1 THEN %s ELSE approved_by_employee_id END,
                approved_by_name = CASE WHEN %s = 1 THEN %s ELSE approved_by_name END,
                approved_at = CASE WHEN %s = 1 THEN SYSUTCDATETIME() ELSE approved_at END,
                approval_note = CASE WHEN %s = 1 THEN N'Auto-approved (green light)' ELSE approval_note END
            WHERE reference_key = %s
            """,
            (
                name[:100],
                title,
                casino,
                new_status,
                body.payback_months,
                light,
                deal_json,
                result_json,
                rates_as_of.replace(tzinfo=None) if rates_as_of else None,
                1 if auto_approve else 0,
                eid[:25],
                1 if auto_approve else 0,
                name[:200],
                1 if auto_approve else 0,
                1 if auto_approve else 0,
                existing_id,
            ),
        )
        return get_version(existing_id)

    key, index_key = _next_key()
    auto_note = "Auto-approved (green light)" if status == "approved" else None
    approved_at = datetime.utcnow() if status == "approved" else None
    _x(
        """
        INSERT INTO sales.deal_calc_version (
            reference_key, index_key, update_by, created_by_employee_id, created_by_name,
            title, casino_name, status, payback_months, light,
            deal_json, result_json, rates_as_of,
            approved_by_employee_id, approved_by_name, approved_at, approval_note
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s
        )
        """,
        (
            key,
            index_key,
            name[:100],
            eid[:25],
            name[:200],
            title,
            casino,
            status,
            body.payback_months,
            light,
            deal_json,
            result_json,
            rates_as_of.replace(tzinfo=None) if rates_as_of else None,
            eid[:25] if status == "approved" else None,
            name[:200] if status == "approved" else None,
            approved_at,
            auto_note,
        ),
    )
    return get_version(key)


@router.post("/versions/{version_id}/decide")
def decide(
    version_id: str,
    body: DecideBody,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)],
):
    if not is_management(user):
        raise HTTPException(
            status_code=403,
            detail="Management only (not Sales, Sales Support, or Technician)",
        )
    vid = _s(version_id)
    rows = _q(
        "SELECT TOP 1 reference_key, status FROM sales.deal_calc_version WHERE reference_key = %s",
        (vid,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Version not found")
    if rows[0].get("status") != "pending_approval":
        raise HTTPException(status_code=400, detail="Only pending versions can be decided")

    eid, name, _ = _actor(user)
    note = _s(body.note)[:500] or None
    _x(
        """
        UPDATE sales.deal_calc_version
        SET status = %s,
            update_date = SYSUTCDATETIME(),
            update_by = %s,
            approved_by_employee_id = %s,
            approved_by_name = %s,
            approved_at = SYSUTCDATETIME(),
            approval_note = %s
        WHERE reference_key = %s
        """,
        (body.decision, name[:100], eid[:25], name[:200], note, vid),
    )
    return get_version(vid)
