"""Sales Goals — HubSpot goal_targets rollup (same shape as TJ Sales Team Performance).

Source: ``clients.hubspot_goal_target`` + ``clients.hubspot_owner`` joined to
``employees.employee_roles.active``. Only active employees count in team totals;
inactive stay under ``excluded_inactive``.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app import mssql
from app import permission_catalog as cat
from app.auth_deps import require_area_read, require_demo_user

router = APIRouter(
    prefix="/api/sales/goals",
    tags=["sales-goals"],
    dependencies=[Depends(require_area_read(cat.DEALS_AREA))],
)


def _catalog() -> str:
    return (os.environ.get("MSSQL_DATABASE") or "dgs_application_db").strip()


def _field_query(sql: str, params=None):
    return mssql.query(sql, params=params, database=_catalog(), profile="field", load_env=False)


def _id(v: Any) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s


def _s(v: Any) -> str:
    return "" if v is None else str(v).strip()


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _goals_from_rows(goal_targets: list[dict], owners: list[dict]) -> dict:
    """Yearly per-rep rollup — mirrors ``sql_feeds._goals_from_sql``."""
    year = str(date.today().year)
    as_of = datetime.now().isoformat(timespec="seconds")

    owner_by_id: dict[str, dict] = {}
    owner_by_user: dict[str, dict] = {}
    for o in owners:
        oid = _id(o.get("hubspot_owner_id"))
        uid = _id(o.get("hubspot_user_id"))
        team = _s(o.get("primary_team"))
        emp_active = o.get("employee_active")
        row = {
            "id": oid,
            "firstName": o.get("first_name") or "",
            "lastName": o.get("last_name") or "",
            "teams": [{"name": team, "primary": True}] if team else [],
            "employee_active": None if emp_active is None else bool(emp_active),
        }
        if oid:
            owner_by_id[oid] = row
        if uid:
            owner_by_user[uid] = row

    if not goal_targets:
        return {
            "source": "sql",
            "as_of": as_of,
            "year": year,
            "goals": [],
            "excluded_inactive": [],
        }

    fam: dict[str, dict] = {}
    excluded: dict[str, dict] = {}

    for t in goal_targets:
        start = _s(t.get("start_date"))
        if start[:4] != year:
            continue
        oid = _id(t.get("hubspot_owner_id"))
        uid = _id(t.get("assignee_user_id"))
        owner = owner_by_id.get(oid) or owner_by_user.get(uid)
        name = "Unassigned (deleted user)"
        team = ""
        emp_active = None
        owner_key = oid or uid or "unassigned"
        if owner:
            name = f"{owner.get('firstName') or ''} {owner.get('lastName') or ''}".strip() or name
            teams = owner.get("teams") or []
            team = (teams[0].get("name") if teams else "") or ""
            emp_active = owner.get("employee_active")
            owner_key = owner.get("id") or owner_key

        goal_name = (_s(t.get("goal_name")) or _s(t.get("group_correlation_uuid")) or "Goal")
        target = _f(t.get("target_amount"))
        progress = _f(t.get("kpi_value"))
        month_key = start[:7]

        if emp_active is not True:
            ex = excluded.setdefault(
                owner_key,
                {
                    "name": name,
                    "team": team,
                    "target": 0.0,
                    "progress": 0.0,
                    "owner_id": owner_key,
                },
            )
            ex["target"] += target
            ex["progress"] += progress
            continue

        bucket = fam.setdefault(goal_name, {})
        u = bucket.setdefault(
            owner_key,
            {
                "owner_id": owner_key,
                "name": name,
                "team": team,
                "target": 0.0,
                "progress": 0.0,
                "months": {},
            },
        )
        u["target"] += target
        u["progress"] += progress
        m = u["months"].setdefault(month_key, {"target": 0.0, "progress": 0.0})
        m["target"] += target
        m["progress"] += progress

    goals = []
    for gname, users in fam.items():
        goals.append(
            {
                "name": gname,
                "unit": "units",
                "users": sorted(users.values(), key=lambda u: -u["target"]),
            }
        )
    goals.sort(key=lambda g: -sum(u["target"] for u in g["users"]))
    excluded_list = sorted(excluded.values(), key=lambda u: -u["target"])
    return {
        "source": "sql",
        "as_of": as_of,
        "year": year,
        "goals": goals,
        "excluded_inactive": excluded_list,
    }


@router.get("")
def sales_goals(
    user: Annotated[dict, Depends(require_demo_user)],
) -> dict:
    """Current-year HubSpot Sales Goals rollup for the DGS App Sales → Goals page."""
    _ = user
    owners = _field_query(
        """
        SELECT o.hubspot_owner_id, o.email, o.first_name, o.last_name, o.archived,
               o.hubspot_user_id, o.primary_team, o.employee_id, e.active AS employee_active
        FROM clients.hubspot_owner o
        LEFT JOIN employees.employee_roles e ON e.reference_key = o.employee_id
        """
    )
    goal_targets = _field_query(
        """
        SELECT hubspot_goal_target_id, goal_name, group_correlation_uuid,
               start_date, end_date, target_amount, kpi_value,
               hubspot_owner_id, assignee_user_id, kpi_display_unit
        FROM clients.hubspot_goal_target
        """
    )
    return _goals_from_rows(goal_targets, owners)
