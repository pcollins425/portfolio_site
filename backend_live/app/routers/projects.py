"""DGS Projects module API — calendar (projects.ims) + catalog (projects.project_catalog).

Read-only v1 (2026-07-09 plan):
  - GET /api/projects/calendar          — IMS schedule rows for a date window,
    plus pre-eMaint catalog headers (``ims_id`` NULL), grouped per day, with
    catalog cross-link ("Completed" badge; was "Details Available")
  - GET /api/projects/ims               — IMS list for one casino (catalog-style)
  - GET /api/projects/catalog           — catalog headers (search + paging)
  - GET /api/projects/catalog/{ref}     — header + per-action line summary
  - GET /api/projects/catalog/{ref}/printout — projects.project_printout rows
  - GET /api/projects/catalog/{ref}/fsr-days — filled projects.fsr_day (+ notes)
  - GET/POST /api/projects/ims/{ims_id}/fsr-submit — tech walkthrough (2026-12-03)
"""

from __future__ import annotations

import json
import math
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import mssql
from app import dgs_projects_permissions as perms
from app import fsr_daily_submit as fsr_submit
from app.auth_deps import require_demo_user
from app import dgs_org_access as org
from app.casino_scope import (
    assigned_employee_id,
    columns_contain_any,
)

# eMaint stores a free-text name, not an EMP key. These are the forms that
# do not match ``first_name + last_name`` for the current route techs.
_PROJECT_NAME_ALIASES: dict[str, tuple[str, ...]] = {
    "EMP-000090": ("DQ Danzy",),
    "EMP-000091": ("Don Buning",),
    "EMP-000103": ("Jim Click",),
    "EMP-000109": ("Jacob B",),
    "EMP-000111": ("Ricky Garrison",),
    "EMP-000113": ("Dom Carratini", "Domingo Carattini"),
    "EMP-000115": ("Lorent Pritchard",),
    "EMP-000088": ("Ardy Socatero", "Ardy Socotero"),
}

router = APIRouter(prefix="/api/projects", tags=["projects"])

PRINTOUT_COLUMNS = [
    "casino_name",
    "project_number",
    "zone",
    "bank",
    "location",
    "serial_number",
    "class",
    "theme_name",
    "vendor_name",
    "cabinet_type",
    "work_notes",
    "display_type",
    "program_storage",
    "paytable_id",
    "denom",
    "theo_inc_prog",
    "reels",
    "lines_or_ways",
    "bet_per_line",
    "max_coin_bet",
    "bet_multipliers",
    "progressive_level_count",
    "progressive_reset_1",
    "progressive_reset_2",
    "progressive_reset_3",
    "progressive_reset_4",
    "progressive_reset_5",
    "progressive_reset_6",
    "progressive_reset_7",
    "progressive_reset_8",
    "progressive_rate_1",
    "progressive_rate_2",
    "progressive_rate_3",
    "progressive_rate_4",
    "progressive_rate_5",
    "progressive_rate_6",
    "progressive_rate_7",
    "progressive_rate_8",
    "tribe_name",
]


def _catalog_db() -> str:
    return (os.environ.get("MSSQL_DATABASE") or "dgs_application_db").strip()


def _query(sql: str, params=None) -> list[dict]:
    return mssql.query(
        sql,
        params=params,
        database=_catalog_db(),
        profile="field",
        load_env=False,
    )


def _project_needles(user: dict[str, Any] | None) -> list[str]:
    """Names to look for in lead_tech / assistant_techs / assigned_to / assignto."""
    employee_id = assigned_employee_id(user)
    if not employee_id:
        return []
    rows = _query(
        """
        SELECT first_name, last_name, name
        FROM employees.employee_roles
        WHERE reference_key = %s
        """,
        (employee_id,),
    )
    needles: list[str] = []
    if rows:
        first = str(rows[0].get("first_name") or "").strip()
        last = str(rows[0].get("last_name") or "").strip()
        if first and last:
            needles.append(f"{first} {last}")
        short = str(rows[0].get("name") or "").strip()
        if short and short not in needles:
            needles.append(short)
    for alias in _PROJECT_NAME_ALIASES.get(employee_id, ()):
        if alias not in needles:
            needles.append(alias)
    return needles


def _house_or_named(
    user: dict[str, Any] | None,
    casino_alias: str,
    name_columns: list[str],
) -> tuple[str, tuple]:
    """Tech sees a project only when named as lead / assistant / assigned_to.

    ``casino_alias`` is kept for call-site compatibility; house-route casino
    membership is intentionally not enough (Dev view / tech browse).
    """
    del casino_alias  # house route no longer widens project visibility
    employee_id = assigned_employee_id(user)
    if not employee_id:
        return "", ()
    named_sql, named_params = columns_contain_any(name_columns, _project_needles(user))
    return f" AND {named_sql}", named_params


def _catalog_scope(user: dict[str, Any] | None) -> tuple[str, tuple]:
    """Catalog row is visible when the tech is on the IMS crew or assigned_to."""
    employee_id = assigned_employee_id(user)
    if not employee_id:
        return "", ()
    needles = _project_needles(user)
    crew_sql, crew_params = columns_contain_any(
        ["ims.lead_tech", "ims.assistant_techs"],
        needles,
    )
    assigned_sql, assigned_params = columns_contain_any(["pc.assigned_to"], needles)
    sql = f""" AND (
        EXISTS (
            SELECT 1
            FROM projects.ims AS ims
            WHERE ims.reference_key = pc.ims_id
              AND {crew_sql}
        )
        OR {assigned_sql}
    )"""
    return sql, crew_params + assigned_params


def _reject_hidden_casino(user: dict[str, Any] | None, casino_id: str) -> None:
    employee_id = assigned_employee_id(user)
    if not employee_id:
        return
    needles = _project_needles(user)
    crew_sql, crew_params = columns_contain_any(
        ["ims.lead_tech", "ims.assistant_techs"],
        needles,
    )
    assigned_sql, assigned_params = columns_contain_any(["pc.assigned_to"], needles)
    rows = _query(
        f"""
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM projects.ims AS ims
                WHERE ims.casino_id = %s AND {crew_sql}
            ) OR EXISTS (
                SELECT 1 FROM projects.project_catalog AS pc
                WHERE pc.casino_id = %s AND {assigned_sql}
            ) THEN 1 ELSE 0
        END AS ok
        """,
        (casino_id, *crew_params, casino_id, *assigned_params),
    )
    if not rows or not rows[0].get("ok"):
        raise HTTPException(status_code=404, detail=f"casino not found: {casino_id!r}")

def _reject_hidden_catalog(user: dict[str, Any] | None, catalog_key: str) -> None:
    employee_id = assigned_employee_id(user)
    if not employee_id:
        return
    scope_sql, scope_params = _catalog_scope(user)
    rows = _query(
        f"""
        SELECT pc.reference_key
        FROM projects.project_catalog AS pc
        LEFT JOIN clients.casinos AS c ON c.reference_key = pc.casino_id
        WHERE pc.reference_key = %s
        {scope_sql}
        """,
        (catalog_key, *scope_params),
    )
    if not rows:
        raise HTTPException(status_code=404, detail=f"project not found: {catalog_key!r}")


def _reject_hidden_ims(user: dict[str, Any] | None, ims_id: str) -> None:
    """Tech-scoped users only see IMS they are named on (or house-routed)."""
    employee_id = assigned_employee_id(user)
    if not employee_id:
        return
    scope_sql, scope_params = _house_or_named(
        user,
        "c",
        ["ims.lead_tech", "ims.assistant_techs"],
    )
    rows = _query(
        f"""
        SELECT ims.reference_key
        FROM projects.ims AS ims
        LEFT JOIN clients.casinos AS c ON c.reference_key = ims.casino_id
        WHERE ims.reference_key = %s
        {scope_sql}
        """,
        (ims_id, *scope_params),
    )
    if not rows:
        raise HTTPException(status_code=404, detail=f"IMS not found: {ims_id!r}")


def _json_value(v: Any):
    if isinstance(v, datetime):
        return v.isoformat(sep=" ")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if v is None:
        return None
    return str(v).strip() if isinstance(v, str) else v


def _date_only(v: Any) -> str | None:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if v is None:
        return None
    return str(v)[:10]


def _parse_day(v: Any) -> date | None:
    raw = _date_only(v)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _fsr_ladder_for_project(
    *,
    ims_id: str | None,
    ims_status: str | None,
    has_catalog: bool,
    catalog_line_count: int,
    catalog_only: bool,
    days: list[dict[str, Any]],
    pause_until: date | None,
    date_start: date | None,
    date_end: date | None,
    today: date,
) -> str:
    """Derive FSR calendar ladder (Paul 2026-12-01).

    Model of reality: ``fsr_day`` rows exist only after a project has started
    (no future-project shells). Badge rules:

    - Canceled: IMS ``status`` is Canceled (noted chip; not FSR-driven).
    - Paused / Submitted / Completed: ``fsr_day`` (+ pause / catalog confirm).
    - Scheduled: **project detail lines** exist and the project has **not**
      started yet. ``fsr_day`` never drives Scheduled.
    - In progress: project has started and the latest due ``fsr_day`` is
      incomplete/blank (or no day row yet on/after start).
    """
    if str(ims_status or "").strip().lower() in {"canceled", "cancelled"}:
        return "canceled"

    if pause_until and pause_until >= today:
        return "paused"

    # Pre-eMaint catalog-only headers stay Completed (no fsr_day).
    if catalog_only and has_catalog:
        return "completed"

    has_project_lines = catalog_line_count > 0

    due: list[dict[str, Any]] = []
    for d in days:
        wd = _parse_day(d.get("work_date"))
        if wd is not None and wd <= today:
            due.append(d)

    def _day_incomplete(row: dict[str, Any]) -> bool:
        complete = row.get("is_complete")
        return complete is None or complete is False or complete == 0

    # fsr_day-driven complete / submitted
    if due:
        latest = max(
            due,
            key=lambda d: (
                int(d.get("day_number") or 0),
                _parse_day(d.get("work_date")) or date.min,
            ),
        )
        if not _day_incomplete(latest):
            # Complete on fsr_day: catalog/printout details ⇒ Completed; else Submitted
            if has_catalog and catalog_line_count > 0:
                return "completed"
            if has_catalog:
                return "completed"
            return "submitted_pending"

    # Started = IMS start reached (or a due fsr_day already exists).
    project_started = False
    if date_start is not None and date_start <= today:
        project_started = True
    elif due:
        project_started = True

    if project_started:
        if due and _day_incomplete(
            max(
                due,
                key=lambda d: (
                    int(d.get("day_number") or 0),
                    _parse_day(d.get("work_date")) or date.min,
                ),
            )
        ):
            return "in_progress"
        if not due:
            # Project started but no fsr_day yet (created on first submit path)
            return "in_progress"

    # Scheduled: project lines exist, project not started. No fsr_day involved.
    if has_project_lines and not project_started:
        return "scheduled"

    return ""


def _load_fsr_ladder_maps(ims_ids: list[str]) -> tuple[dict[str, list[dict]], dict[str, date | None]]:
    """Batch-load fsr_day rows + notification pause by ims_id."""
    ids = [i for i in dict.fromkeys(ims_ids) if i]
    days_by: dict[str, list[dict]] = {i: [] for i in ids}
    pause_by: dict[str, date | None] = {i: None for i in ids}
    if not ids:
        return days_by, pause_by

    # Chunk IN lists for safety
    chunk = 200
    for i in range(0, len(ids), chunk):
        part = ids[i : i + chunk]
        placeholders = ",".join(["%s"] * len(part))
        try:
            day_rows = _query(
                f"""
                SELECT ims_id, day_number, work_date, is_complete, submitted_at
                FROM projects.fsr_day
                WHERE ims_id IN ({placeholders})
                """,
                tuple(part),
            )
        except Exception:
            day_rows = []
        for r in day_rows:
            key = str(r.get("ims_id") or "")
            if key in days_by:
                days_by[key].append(r)

        try:
            pause_rows = _query(
                f"""
                SELECT ims_id, notification_pause_until
                FROM projects.fsr_worksheet_source
                WHERE ims_id IN ({placeholders})
                """,
                tuple(part),
            )
        except Exception:
            pause_rows = []
        for r in pause_rows:
            key = str(r.get("ims_id") or "")
            if key in pause_by:
                pause_by[key] = _parse_day(r.get("notification_pause_until"))

    return days_by, pause_by


def _attach_fsr_ladder(projects: list[dict[str, Any]], *, today: date | None = None) -> None:
    """Mutate project dicts in place with ``fsr_ladder``."""
    today = today or date.today()
    ims_ids = [
        str(p["reference_key"])
        for p in projects
        if p.get("reference_key") and not p.get("catalog_only")
    ]
    days_by, pause_by = _load_fsr_ladder_maps(ims_ids)
    for p in projects:
        ims_id = None if p.get("catalog_only") else (p.get("reference_key") or None)
        catalog = p.get("matching_catalog") or {}
        has_catalog = bool(catalog)
        line_count = int(catalog.get("line_count") or 0) if has_catalog else 0
        ladder = _fsr_ladder_for_project(
            ims_id=ims_id,
            ims_status=p.get("status"),
            has_catalog=has_catalog,
            catalog_line_count=line_count,
            catalog_only=bool(p.get("catalog_only")),
            days=days_by.get(str(ims_id), []) if ims_id else [],
            pause_until=pause_by.get(str(ims_id)) if ims_id else None,
            date_start=_parse_day(p.get("date_start")),
            date_end=_parse_day(p.get("date_end")),
            today=today,
        )
        p["fsr_ladder"] = ladder or None


def _assert_calendar(user: dict[str, Any] | None) -> None:
    if user is None:
        return
    if not perms.can_read_calendar(user.get("permissions") or {}):
        raise HTTPException(status_code=403, detail="No read access to projects calendar")


def _assert_catalog(user: dict[str, Any] | None) -> None:
    if user is None:
        return
    if not perms.can_read_catalog(user.get("permissions") or {}):
        raise HTTPException(status_code=403, detail="No read access to projects catalog")


@router.get("/permissions")
def projects_permissions(
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Which Projects views the signed-in user can open."""
    p = (user or {}).get("permissions") or {}
    open_access = user is None
    return {
        "calendar": open_access or perms.can_read_calendar(p),
        "catalog": open_access or perms.can_read_catalog(p),
        "ims": open_access or perms.can_read_calendar(p),
    }


@router.get("/ims")
def ims_list(
    casino_id: str = Query(..., min_length=1, max_length=25, description="Casino reference_key"),
    q: str = Query("", max_length=120, description="Search project #, description, status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """IMS schedule rows for one casino (catalog-style list), newest first."""
    _assert_calendar(user)

    cid = casino_id.strip()
    _reject_hidden_casino(user, cid)
    search = q.strip()
    search_sql = ""
    search_params: list[Any] = [cid]
    if search:
        like = f"%{search}%"
        search_sql = """
            AND (
                ims.project_number LIKE %s
                OR ims.description LIKE %s
                OR ims.status LIKE %s
                OR casinos.casino_name LIKE %s
            )
        """
        search_params.extend([like, like, like, like])
    scope_sql, scope_params = _house_or_named(
        user,
        "casinos",
        ["ims.lead_tech", "ims.assistant_techs"],
    )
    search_sql += scope_sql
    search_params.extend(scope_params)

    try:
        total = int(
            _query(
                f"""
                SELECT COUNT(*) AS n
                FROM projects.ims AS ims
                LEFT JOIN clients.casinos AS casinos ON casinos.reference_key = ims.casino_id
                WHERE ims.casino_id = %s
                {search_sql}
                """,
                tuple(search_params),
            )[0]["n"]
        )
        offset = (page - 1) * page_size
        rows = _query(
            f"""
            SELECT
                ims.reference_key,
                ims.project_number,
                ims.start_date,
                ims.end_date,
                ims.status,
                ims.project_type,
                ims.description,
                ims.comments,
                ims.lead_tech,
                ims.assistant_techs,
                ims.casino_id,
                casinos.casino_name AS property,
                tribes.tribe_name AS tribe,
                states.state,
                pc.reference_key AS catalog_reference_key,
                pc.project_name AS catalog_project_name,
                pc.notes AS catalog_notes,
                (
                    SELECT COUNT(*)
                    FROM projects.project_details pd
                    WHERE pd.project_id = pc.reference_key
                ) AS catalog_line_count
            FROM projects.ims AS ims
            LEFT JOIN clients.casinos AS casinos ON casinos.reference_key = ims.casino_id
            LEFT JOIN clients.tribes AS tribes ON tribes.reference_key = casinos.tribe_id
            LEFT JOIN clients.states AS states ON states.reference_key = casinos.state_id
            LEFT JOIN projects.project_catalog AS pc ON pc.ims_id = ims.reference_key
            WHERE ims.casino_id = %s
            {search_sql}
            ORDER BY COALESCE(ims.start_date, '1900-01-01') DESC, ims.project_number DESC
            OFFSET {offset} ROWS FETCH NEXT {page_size} ROWS ONLY
            """,
            tuple(search_params),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc

    items = []
    for r in rows:
        catalog_key = _json_value(r.get("catalog_reference_key"))
        items.append(
            {
                "reference_key": _json_value(r.get("reference_key")),
                "project_no": _json_value(r.get("project_number")),
                "date_start": _date_only(r.get("start_date")),
                "date_end": _date_only(r.get("end_date")),
                "status": _json_value(r.get("status")),
                "proj_type": _json_value(r.get("project_type")),
                "proj_desc": _json_value(r.get("description")),
                "comment": _json_value(r.get("comments")),
                "tech": _json_value(r.get("lead_tech")),
                "assisting": _json_value(r.get("assistant_techs")),
                "casino_id": _json_value(r.get("casino_id")),
                "property": _json_value(r.get("property")),
                "tribe": _json_value(r.get("tribe")),
                "state": _json_value(r.get("state")),
                "matching_catalog": (
                    {
                        "reference_key": catalog_key,
                        "project_name": _json_value(r.get("catalog_project_name")),
                        "line_count": int(r.get("catalog_line_count") or 0),
                        "notes": _json_value(r.get("catalog_notes")),
                    }
                    if catalog_key
                    else None
                ),
                "catalog_only": False,
            }
        )
    _attach_fsr_ladder(items)

    return {
        "items": items,
        "casino_id": cid,
        "search": search or None,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": max(1, math.ceil(total / page_size)) if total else 1,
    }


@router.get("/calendar")
def projects_calendar(
    start_date: str = Query(..., description="Window start YYYY-MM-DD"),
    end_date: str = Query(..., description="Window end YYYY-MM-DD"),
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Schedule rows overlapping [start_date, end_date], grouped per day.

    Sources:
      1. ``projects.ims`` (eMaint schedule), with catalog link when ``pc.ims_id`` matches
      2. Pre-eMaint ``projects.project_catalog`` rows with ``ims_id`` NULL (text
         ``ims_project_number`` such as ``CH - 102``) — appear under their own
         catalog key so "Completed" badge opens the catalog drawer

    Multi-day projects appear under every day they span inside the window.
    """
    _assert_calendar(user)

    try:
        window_start = date.fromisoformat(start_date)
        window_end = date.fromisoformat(end_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date format, use YYYY-MM-DD") from exc
    if window_end < window_start:
        raise HTTPException(status_code=400, detail="end_date before start_date")
    if (window_end - window_start).days > 190:
        raise HTTPException(status_code=400, detail="window too large (max ~6 months)")

    ims_scope_sql, ims_scope_params = _house_or_named(
        user,
        "casinos",
        ["ims.lead_tech", "ims.assistant_techs"],
    )
    catalog_scope_sql, catalog_scope_params = _house_or_named(
        user,
        "casinos",
        ["pc.assigned_to"],
    )
    try:
        rows = _query(
            f"""
            SELECT
                ims.reference_key,
                CAST(ims.project_number AS nvarchar(50)) AS project_number,
                ims.start_date,
                ims.end_date,
                ims.status,
                ims.project_type,
                ims.description,
                ims.comments,
                ims.lead_tech,
                ims.assistant_techs,
                ims.casino_id,
                casinos.casino_name AS property,
                tribes.tribe_name AS tribe,
                states.state,
                pc.reference_key AS catalog_reference_key,
                pc.project_name AS catalog_project_name,
                pc.notes AS catalog_notes,
                (
                    SELECT COUNT(*)
                    FROM projects.project_details pd
                    WHERE pd.project_id = pc.reference_key
                ) AS catalog_line_count,
                CAST(0 AS bit) AS is_catalog_only
            FROM projects.ims ims
            LEFT JOIN clients.casinos casinos ON ims.casino_id = casinos.reference_key
            LEFT JOIN clients.tribes tribes ON casinos.tribe_id = tribes.reference_key
            LEFT JOIN clients.states states ON casinos.state_id = states.reference_key
            LEFT JOIN projects.project_catalog pc ON pc.ims_id = ims.reference_key
            WHERE COALESCE(ims.start_date, '1900-01-01') <= %s
              AND COALESCE(ims.end_date, '2099-12-31') >= %s
            {ims_scope_sql}

            UNION ALL

            SELECT
                pc.reference_key,
                pc.ims_project_number AS project_number,
                pc.date_start AS start_date,
                pc.date_end AS end_date,
                pc.status,
                pc.project_type,
                pc.description,
                pc.notes AS comments,
                pc.assigned_to AS lead_tech,
                CAST(NULL AS nvarchar(100)) AS assistant_techs,
                pc.casino_id,
                casinos.casino_name AS property,
                tribes.tribe_name AS tribe,
                states.state,
                pc.reference_key AS catalog_reference_key,
                pc.project_name AS catalog_project_name,
                pc.notes AS catalog_notes,
                (
                    SELECT COUNT(*)
                    FROM projects.project_details pd
                    WHERE pd.project_id = pc.reference_key
                ) AS catalog_line_count,
                CAST(1 AS bit) AS is_catalog_only
            FROM projects.project_catalog pc
            LEFT JOIN clients.casinos casinos ON pc.casino_id = casinos.reference_key
            LEFT JOIN clients.tribes tribes ON casinos.tribe_id = tribes.reference_key
            LEFT JOIN clients.states states ON casinos.state_id = states.reference_key
            WHERE pc.ims_id IS NULL
              AND COALESCE(pc.date_start, '1900-01-01') <= %s
              AND COALESCE(pc.date_end, '2099-12-31') >= %s
            {catalog_scope_sql}
            ORDER BY start_date, project_number
            """,
            (
                window_end.isoformat(),
                window_start.isoformat(),
                *ims_scope_params,
                window_end.isoformat(),
                window_start.isoformat(),
                *catalog_scope_params,
            ),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc

    projects = []
    for r in rows:
        catalog_key = _json_value(r.get("catalog_reference_key"))
        projects.append(
            {
                "reference_key": _json_value(r.get("reference_key")),
                "project_no": _json_value(r.get("project_number")),
                "date_start": _date_only(r.get("start_date")),
                "date_end": _date_only(r.get("end_date")),
                "status": _json_value(r.get("status")),
                "proj_type": _json_value(r.get("project_type")),
                "proj_desc": _json_value(r.get("description")),
                "comment": _json_value(r.get("comments")),
                "tech": _json_value(r.get("lead_tech")),
                "assisting": _json_value(r.get("assistant_techs")),
                "casino_id": _json_value(r.get("casino_id")),
                "property": _json_value(r.get("property")),
                "tribe": _json_value(r.get("tribe")),
                "state": _json_value(r.get("state")),
                "catalog_only": bool(r.get("is_catalog_only")),
                "matching_catalog": (
                    {
                        "reference_key": catalog_key,
                        "project_name": _json_value(r.get("catalog_project_name")),
                        "line_count": int(r.get("catalog_line_count") or 0),
                        "notes": _json_value(r.get("catalog_notes")),
                    }
                    if catalog_key
                    else None
                ),
            }
        )
    _attach_fsr_ladder(projects)

    projects_by_date: dict[str, list[dict]] = {}
    for project in projects:
        raw_start = project["date_start"]
        if not raw_start:
            continue
        try:
            span_start = date.fromisoformat(raw_start)
        except ValueError:
            continue
        span_end = span_start
        if project["date_end"]:
            try:
                span_end = date.fromisoformat(project["date_end"])
            except ValueError:
                span_end = span_start
        if span_end < span_start:
            span_end = span_start

        day = max(span_start, window_start)
        last = min(span_end, window_end)
        while day <= last:
            projects_by_date.setdefault(day.isoformat(), []).append(project)
            day += timedelta(days=1)

    return {
        "start_date": window_start.isoformat(),
        "end_date": window_end.isoformat(),
        "projects": projects,
        "projects_by_date": projects_by_date,
        "total": len(projects),
    }


@router.get("/catalog")
def catalog_list(
    q: str = Query("", max_length=120, description="Search name, IMS no., casino, status"),
    casino_id: str = Query("", max_length=25, description="Exact casino reference_key filter"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Catalog headers, newest first, with line counts."""
    _assert_catalog(user)

    search = q.strip()
    casino = casino_id.strip()
    search_sql = ""
    search_params: list[Any] = []
    if search:
        like = f"%{search}%"
        search_sql += """
            AND (
                pc.project_name LIKE %s
                OR pc.reference_key LIKE %s
                OR pc.ims_project_number LIKE %s
                OR c.casino_name LIKE %s
                OR pc.status LIKE %s
            )
        """
        search_params.extend([like, like, like, like, like])
    if casino:
        search_sql += " AND pc.casino_id = %s "
        search_params.append(casino)
    scope_sql, scope_params = _catalog_scope(user)
    search_sql += scope_sql
    search_params.extend(scope_params)

    try:
        total = int(
            _query(
                f"""
                SELECT COUNT(*) AS n
                FROM projects.project_catalog pc
                LEFT JOIN clients.casinos c ON pc.casino_id = c.reference_key
                WHERE 1=1 {search_sql}
                """,
                tuple(search_params),
            )[0]["n"]
        )
        offset = (page - 1) * page_size
        rows = _query(
            f"""
            SELECT
                pc.reference_key,
                pc.project_name,
                pc.ims_project_number,
                pc.ims_id,
                pc.casino_id,
                c.casino_name,
                pc.project_type,
                pc.status,
                ps.status_name,
                pc.date_start,
                pc.date_end,
                pc.date_created,
                (
                    SELECT COUNT(*)
                    FROM projects.project_details pd
                    WHERE pd.project_id = pc.reference_key
                ) AS line_count
            FROM projects.project_catalog pc
            LEFT JOIN clients.casinos c ON pc.casino_id = c.reference_key
            LEFT JOIN projects.project_status ps ON pc.status = ps.status_code
            WHERE 1=1 {search_sql}
            ORDER BY pc.date_start DESC, pc.reference_key DESC
            OFFSET {offset} ROWS FETCH NEXT {page_size} ROWS ONLY
            """,
            tuple(search_params),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc

    items = [
        {
            "reference_key": _json_value(r.get("reference_key")),
            "project_name": _json_value(r.get("project_name")),
            "ims_project_number": _json_value(r.get("ims_project_number")),
            "ims_id": _json_value(r.get("ims_id")),
            "casino_id": _json_value(r.get("casino_id")),
            "casino_name": _json_value(r.get("casino_name")),
            "project_type": _json_value(r.get("project_type")),
            "status": _json_value(r.get("status")),
            "status_name": _json_value(r.get("status_name")),
            "date_start": _date_only(r.get("date_start")),
            "date_end": _date_only(r.get("date_end")),
            "date_created": _date_only(r.get("date_created")),
            "line_count": int(r.get("line_count") or 0),
        }
        for r in rows
    ]
    return {
        "items": items,
        "search": search or None,
        "casino_id": casino or None,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": max(1, math.ceil(total / page_size)) if total else 1,
    }


@router.get("/catalog/{reference_key}")
def catalog_detail(
    reference_key: str,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Catalog header + IMS link + action mix summary."""
    _assert_catalog(user)

    key = reference_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="reference_key is required")
    _reject_hidden_catalog(user, key)

    try:
        header_rows = _query(
            """
            SELECT
                pc.uuid,
                pc.reference_key,
                pc.project_name,
                pc.folder_name,
                pc.ims_project_number,
                pc.ims_id,
                pc.casino_id,
                c.casino_name,
                t.tribe_name,
                pc.project_type,
                pc.status,
                ps.status_name,
                pc.created_by,
                pc.assigned_to,
                pc.date_created,
                pc.date_start,
                pc.date_end,
                pc.description,
                pc.notes,
                pc.update_by,
                pc.update_date,
                ims.status AS ims_status,
                ims.lead_tech AS ims_lead_tech,
                ims.assistant_techs AS ims_assistant_techs,
                ims.description AS ims_description
            FROM projects.project_catalog pc
            LEFT JOIN clients.casinos c ON pc.casino_id = c.reference_key
            LEFT JOIN clients.tribes t ON c.tribe_id = t.reference_key
            LEFT JOIN projects.project_status ps ON pc.status = ps.status_code
            LEFT JOIN projects.ims ims ON ims.reference_key = pc.ims_id
            WHERE pc.reference_key = %s
            """,
            (key,),
        )
        if not header_rows:
            raise HTTPException(status_code=404, detail=f"project not found: {key!r}")

        action_rows = _query(
            """
            SELECT
                pd.action_type,
                at.action_name,
                COUNT(*) AS line_count
            FROM projects.project_details pd
            LEFT JOIN projects.action_types at ON at.action_code = pd.action_type
            WHERE pd.project_id = %s
            GROUP BY pd.action_type, at.action_name
            ORDER BY COUNT(*) DESC
            """,
            (key,),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc

    h = header_rows[0]
    actions = [
        {
            "action_type": _json_value(r.get("action_type")),
            "action_name": _json_value(r.get("action_name")),
            "line_count": int(r.get("line_count") or 0),
        }
        for r in action_rows
    ]
    return {
        "reference_key": _json_value(h.get("reference_key")),
        "project_name": _json_value(h.get("project_name")),
        "folder_name": _json_value(h.get("folder_name")),
        "ims_project_number": _json_value(h.get("ims_project_number")),
        "ims_id": _json_value(h.get("ims_id")),
        "casino_id": _json_value(h.get("casino_id")),
        "casino_name": _json_value(h.get("casino_name")),
        "tribe_name": _json_value(h.get("tribe_name")),
        "project_type": _json_value(h.get("project_type")),
        "status": _json_value(h.get("status")),
        "status_name": _json_value(h.get("status_name")),
        "created_by": _json_value(h.get("created_by")),
        "assigned_to": _json_value(h.get("assigned_to")),
        "date_created": _date_only(h.get("date_created")),
        "date_start": _date_only(h.get("date_start")),
        "date_end": _date_only(h.get("date_end")),
        "description": _json_value(h.get("description")),
        "notes": _json_value(h.get("notes")),
        "update_by": _json_value(h.get("update_by")),
        "update_date": _json_value(h.get("update_date")),
        "ims_status": _json_value(h.get("ims_status")),
        "ims_lead_tech": _json_value(h.get("ims_lead_tech")),
        "ims_assistant_techs": _json_value(h.get("ims_assistant_techs")),
        "ims_description": _json_value(h.get("ims_description")),
        "actions": actions,
        "line_count": sum(a["line_count"] for a in actions),
    }


def _theme_name_key(name: Any) -> str:
    return " ".join(str(name or "").split()).casefold()


def _theme_ids_by_name(names: list[Any]) -> dict[str, str]:
    """Map a printout theme name to a catalog id when exactly one theme uses it."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for name in names:
        text = " ".join(str(name or "").split())
        key = text.casefold()
        if not text or key in seen:
            continue
        seen.add(key)
        cleaned.append(text)
    if not cleaned:
        return {}
    marks = ", ".join(["%s"] * len(cleaned))
    rows = _query(
        f"""
        SELECT LTRIM(RTRIM(theme_name)) AS theme_name,
               MIN(reference_key) AS theme_id
        FROM vendors.themes
        WHERE LTRIM(RTRIM(theme_name)) IN ({marks})
        GROUP BY LTRIM(RTRIM(theme_name))
        HAVING COUNT(*) = 1
        """,
        tuple(cleaned),
    )
    out: dict[str, str] = {}
    for row in rows:
        theme_name = row.get("theme_name")
        theme_id = row.get("theme_id")
        if theme_name and theme_id:
            out[_theme_name_key(theme_name)] = str(theme_id)
    return out


@router.get("/catalog/{reference_key}/printout")
def catalog_printout(
    reference_key: str,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Commission-facing printout rows (projects.project_printout) for one project."""
    _assert_catalog(user)

    key = reference_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="reference_key is required")
    org.assert_performance_read(user)
    _reject_hidden_catalog(user, key)

    select_list = ", ".join(f"[{c}]" for c in PRINTOUT_COLUMNS)
    try:
        rows = _query(
            f"""
            SELECT {select_list}
            FROM projects.project_printout
            WHERE project_catalog_reference_key = %s
            ORDER BY work_notes, location, serial_number
            """,
            (key,),
        )
        asset_rows = _query(
            """
            SELECT
                a.serial_number,
                pd.asset_id,
                at.action_name
            FROM projects.project_details pd
            INNER JOIN inventory.assets a ON a.reference_key = pd.asset_id
            LEFT JOIN projects.action_types at ON at.action_code = pd.action_type
            WHERE pd.project_id = %s
              AND pd.asset_id IS NOT NULL
            """,
            (key,),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc

    by_serial_action: dict[tuple[str, str], str] = {}
    by_serial: dict[str, str] = {}
    for ar in asset_rows:
        serial = _json_value(ar.get("serial_number"))
        asset_id = _json_value(ar.get("asset_id"))
        action = _json_value(ar.get("action_name"))
        if not serial or not asset_id:
            continue
        by_serial[str(serial)] = str(asset_id)
        if action:
            by_serial_action[(str(serial), str(action))] = str(asset_id)

    out_rows = []
    for r in rows:
        row = {c: _json_value(r.get(c)) for c in PRINTOUT_COLUMNS}
        serial = row.get("serial_number")
        action = row.get("work_notes")
        asset_id = None
        if serial and action:
            asset_id = by_serial_action.get((str(serial), str(action)))
        if not asset_id and serial:
            asset_id = by_serial.get(str(serial))
        row["asset_id"] = asset_id
        out_rows.append(row)

    theme_ids = _theme_ids_by_name(
        [row.get("theme_name") for row in out_rows if row.get("theme_name")]
    )
    for row in out_rows:
        key = _theme_name_key(row.get("theme_name"))
        row["theme_id"] = theme_ids.get(key)

    return {
        "reference_key": key,
        "columns": PRINTOUT_COLUMNS,
        "rows": out_rows,
        "total": len(out_rows),
    }


def _fsr_day_text_present(row: dict[str, Any], *keys: str) -> bool:
    for key in keys:
        val = row.get(key)
        if val is not None and str(val).strip():
            return True
    return False


def _fsr_day_is_filled(row: dict[str, Any]) -> bool:
    """Day tab visible when complete, submitted, or any day narrative present."""
    if row.get("is_complete") in (1, True, "1", b"\x01"):
        return True
    if row.get("submitted_at"):
        return True
    if row.get("project_complete") in (1, True, "1", b"\x01"):
        return True
    if row.get("time_in") is not None or row.get("time_out") is not None:
        return True
    if _fsr_day_text_present(
        row,
        "notes",
        "comments",
        "hardware_issues",
        "software_issues",
        "operations_prep_issues",
        "casino_delay_issues",
        "project_issues",
        "software_return_note",
    ):
        return True
    return False


def _fsr_hours_value(v: Any):
    if v is None:
        return None
    if isinstance(v, Decimal):
        return float(v)
    try:
        return float(v)
    except (TypeError, ValueError):
        return _json_value(v)


def _fsr_time_value(v: Any) -> str | None:
    if v is None:
        return None
    if hasattr(v, "strftime"):
        try:
            return v.strftime("%H:%M")
        except Exception:
            pass
    text = str(v).strip()
    return text[:5] if len(text) >= 5 else text or None


@router.get("/catalog/{reference_key}/fsr-days")
def catalog_fsr_days(
    reference_key: str,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Filled-out FSR days for a catalog project (printout sheet tabs).

    Source: ``projects.fsr_day`` (incl. walkthrough narrative) + linked
    ``projects.fsr_note``. Empty shells are omitted.
    """
    _assert_catalog(user)

    key = reference_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="reference_key is required")
    org.assert_performance_read(user)
    _reject_hidden_catalog(user, key)

    try:
        cat_rows = _query(
            """
            SELECT ims_id
            FROM projects.project_catalog
            WHERE reference_key = %s
            """,
            (key,),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc

    if not cat_rows:
        raise HTTPException(status_code=404, detail=f"project not found: {key!r}")

    ims_id = _json_value(cat_rows[0].get("ims_id"))
    if not ims_id:
        return {"reference_key": key, "ims_id": None, "days": []}

    try:
        day_rows = _query(
            """
            SELECT
                fsr_day_id, day_number, work_date, is_complete, project_complete,
                time_in, time_out,
                hardware_issues, hardware_hours,
                software_issues, software_hours,
                operations_prep_issues, operations_prep_hours,
                casino_delay_issues, casino_delay_hours,
                project_issues, project_issue_hours,
                comments, software_return, software_return_note,
                notes, submitted_at, submitted_by
            FROM projects.fsr_day
            WHERE ims_id = %s
            ORDER BY day_number
            """,
            (ims_id,),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc

    filled = [r for r in day_rows if _fsr_day_is_filled(r)]
    day_ids = [str(r.get("fsr_day_id")) for r in filled if r.get("fsr_day_id")]

    notes_by_day: dict[str, list[dict[str, Any]]] = {d: [] for d in day_ids}
    disc_by_day: dict[str, list[dict[str, Any]]] = {d: [] for d in day_ids}
    if day_ids:
        placeholders = ",".join(["%s"] * len(day_ids))
        try:
            note_rows = _query(
                f"""
                SELECT note_id, fsr_day_id, note_type, body, created_by, created_at
                FROM projects.fsr_note
                WHERE fsr_day_id IN ({placeholders})
                ORDER BY created_at
                """,
                tuple(day_ids),
            )
        except Exception:
            note_rows = []
        for nr in note_rows:
            did = str(nr.get("fsr_day_id") or "")
            if did in notes_by_day:
                notes_by_day[did].append(
                    {
                        "note_id": _json_value(nr.get("note_id")),
                        "note_type": _json_value(nr.get("note_type")),
                        "body": _json_value(nr.get("body")),
                        "created_by": _json_value(nr.get("created_by")),
                        "created_at": _json_value(nr.get("created_at")),
                    }
                )

        try:
            disc_rows = _query(
                f"""
                SELECT
                    d.discrepancy_id,
                    d.fsr_day_id,
                    d.project_detail_id,
                    d.related_detail_id,
                    d.change_type,
                    d.before_json,
                    d.after_json,
                    d.note,
                    d.created_by,
                    d.created_at,
                    a.serial_number AS serial_number,
                    ar.serial_number AS related_serial_number
                FROM projects.fsr_discrepancy d
                LEFT JOIN projects.project_details pd
                  ON pd.reference_key = d.project_detail_id
                LEFT JOIN inventory.assets a ON a.reference_key = pd.asset_id
                LEFT JOIN projects.project_details pdr
                  ON pdr.reference_key = d.related_detail_id
                LEFT JOIN inventory.assets ar ON ar.reference_key = pdr.asset_id
                WHERE d.fsr_day_id IN ({placeholders})
                ORDER BY d.created_at
                """,
                tuple(day_ids),
            )
        except Exception:
            disc_rows = []
        for dr in disc_rows:
            did = str(dr.get("fsr_day_id") or "")
            if did not in disc_by_day:
                continue
            before = dr.get("before_json")
            after = dr.get("after_json")
            if isinstance(before, str):
                try:
                    before = json.loads(before)
                except Exception:
                    pass
            if isinstance(after, str):
                try:
                    after = json.loads(after)
                except Exception:
                    pass
            disc_by_day[did].append(
                {
                    "discrepancy_id": _json_value(dr.get("discrepancy_id")),
                    "change_type": _json_value(dr.get("change_type")),
                    "project_detail_id": _json_value(dr.get("project_detail_id")),
                    "related_detail_id": _json_value(dr.get("related_detail_id")),
                    "serial_number": _json_value(dr.get("serial_number")),
                    "related_serial_number": _json_value(dr.get("related_serial_number")),
                    "before": before,
                    "after": after,
                    "note": _json_value(dr.get("note")),
                    "created_by": _json_value(dr.get("created_by")),
                    "created_at": _json_value(dr.get("created_at")),
                }
            )

    days_out: list[dict[str, Any]] = []
    for r in filled:
        did = str(r.get("fsr_day_id") or "")
        complete = r.get("is_complete") in (1, True, "1", b"\x01")
        project_complete = r.get("project_complete") in (1, True, "1", b"\x01")
        software_return = r.get("software_return") in (1, True, "1", b"\x01")
        days_out.append(
            {
                "fsr_day_id": did or None,
                "day_number": int(r.get("day_number") or 0),
                "work_date": _date_only(r.get("work_date")),
                "is_complete": bool(complete),
                "project_complete": bool(project_complete),
                "time_in": _fsr_time_value(r.get("time_in")),
                "time_out": _fsr_time_value(r.get("time_out")),
                "hardware_issues": _json_value(r.get("hardware_issues")),
                "hardware_hours": _fsr_hours_value(r.get("hardware_hours")),
                "software_issues": _json_value(r.get("software_issues")),
                "software_hours": _fsr_hours_value(r.get("software_hours")),
                "operations_prep_issues": _json_value(r.get("operations_prep_issues")),
                "operations_prep_hours": _fsr_hours_value(r.get("operations_prep_hours")),
                "casino_delay_issues": _json_value(r.get("casino_delay_issues")),
                "casino_delay_hours": _fsr_hours_value(r.get("casino_delay_hours")),
                "project_issues": _json_value(r.get("project_issues")),
                "project_issue_hours": _fsr_hours_value(r.get("project_issue_hours")),
                "comments": _json_value(r.get("comments")),
                "software_return": bool(software_return),
                "software_return_note": _json_value(r.get("software_return_note")),
                "notes": _json_value(r.get("notes")),
                "submitted_at": _json_value(r.get("submitted_at")),
                "submitted_by": _json_value(r.get("submitted_by")),
                "notes_extra": notes_by_day.get(did, []),
                "discrepancies": disc_by_day.get(did, []),
            }
        )

    return {"reference_key": key, "ims_id": ims_id, "days": days_out}


class FsrSubmitLineBody(BaseModel):
    project_detail_id: str = Field(min_length=1)
    zone: str | None = None
    bank: str | None = None
    location: str | None = None
    asset_no: str | None = None


class FsrDiscrepancyBody(BaseModel):
    change_type: str = Field(min_length=1)
    project_detail_id: str | None = None
    related_detail_id: str | None = None
    before: Any = None
    after: Any = None
    note: str | None = None


class FsrSubmitBody(BaseModel):
    day_number: int | None = None
    work_date: str | None = None
    time_in: str
    time_out: str
    hardware_issues: str | None = None
    hardware_hours: float | None = None
    software_issues: str | None = None
    software_hours: float | None = None
    operations_prep_issues: str | None = None
    operations_prep_hours: float | None = None
    casino_delay_issues: str | None = None
    casino_delay_hours: float | None = None
    project_issues: str | None = None
    project_issue_hours: float | None = None
    comments: str | None = None
    software_return: bool = False
    software_return_note: str | None = None
    project_complete: bool = False
    lines: list[FsrSubmitLineBody] = Field(default_factory=list)
    discrepancies: list[FsrDiscrepancyBody] = Field(default_factory=list)


@router.get("/ims/{ims_id}/fsr-submit")
def fsr_submit_get(
    ims_id: str,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Load the guided FSR walkthrough for one IMS project-day."""
    _assert_calendar(user)
    key = ims_id.strip()
    if not key:
        raise HTTPException(status_code=400, detail="ims_id is required")
    _reject_hidden_ims(user, key)
    try:
        return fsr_submit.get_walkthrough(key)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc


@router.post("/ims/{ims_id}/fsr-submit")
def fsr_submit_post(
    ims_id: str,
    body: FsrSubmitBody,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Submit one FSR project-day (narrative + ZBL/Asset + discrepancies)."""
    _assert_calendar(user)
    key = ims_id.strip()
    if not key:
        raise HTTPException(status_code=400, detail="ims_id is required")
    _reject_hidden_ims(user, key)
    payload = body.model_dump()
    try:
        return fsr_submit.submit_walkthrough(key, payload, user=user)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database error: {exc}") from exc
