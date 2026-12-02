"""Theme/Software validation queue — Dashboard → Validation → Theme/Software.

Durable rows live in ``projects.catalog_resolve_candidate``. Poller ingest
enqueues unresolved theme/software; humans resolve in the app. This module
does **not** invent ``vendors.themes`` / ``vendors.software`` on resolve yet —
disposition only (alias / create / reject). Catalog apply + OPEN ``software_id``
patch land when planned ingest starts feeding the queue.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from app import mssql
from app import permission_catalog as cat

THEME_SOFTWARE_AREA = cat.THEME_SOFTWARE_QUEUE_AREA

_RESOLVE_STATUSES = {
    "alias": "confirmed_alias",
    "create": "created",
    "reject": "rejected",
}


def _user_perms(user: dict[str, Any] | None) -> dict[str, str]:
    if user is None:
        return {}
    raw = user.get("permissions") or {}
    return raw if isinstance(raw, dict) else cat.parse_permissions_blob(str(raw))


def can_read(user: dict[str, Any] | None) -> bool:
    if user is None:
        return True
    return cat.has_area_read(_user_perms(user), THEME_SOFTWARE_AREA)


def can_write(user: dict[str, Any] | None) -> bool:
    if user is None:
        return True
    return cat.has_area_write(_user_perms(user), THEME_SOFTWARE_AREA)


def assert_read(user: dict[str, Any] | None) -> None:
    if not can_read(user):
        raise HTTPException(status_code=403, detail="No dgs_theme_software_queue read access")


def assert_write(user: dict[str, Any] | None) -> None:
    if not can_write(user):
        raise HTTPException(status_code=403, detail="No dgs_theme_software_queue write access")


def _catalog() -> str:
    return (os.environ.get("MSSQL_DATABASE") or "dgs_application_db").strip()


def _query(sql: str, params=None) -> list[dict]:
    return mssql.query(sql, params=params, database=_catalog(), load_env=False)


def _execute(sql: str, params=None) -> int:
    return mssql.execute(sql, params=params, database=_catalog(), load_env=False)


def _actor(user: dict[str, Any] | None) -> str:
    if not user:
        return "unknown"
    return str(user.get("email") or user.get("employee_id") or user.get("name") or "unknown")


def _row_to_flag(row: dict[str, Any]) -> dict[str, Any]:
    near = row.get("near_miss_json")
    if isinstance(near, str) and near.strip():
        try:
            near = json.loads(near)
        except json.JSONDecodeError:
            near = near
    serials = row.get("serials_json")
    if isinstance(serials, str) and serials.strip():
        try:
            serials = json.loads(serials)
        except json.JSONDecodeError:
            serials = serials
    return {
        "id": str(row["id"]),
        "fingerprint": row.get("fingerprint"),
        "kind": row.get("kind"),
        "status": row.get("status"),
        "vendor_id": row.get("vendor_id"),
        "theme_hint": row.get("theme_hint"),
        "theme_hint_normalized": row.get("theme_hint_normalized"),
        "proposed_theme_name": row.get("proposed_theme_name"),
        "near_miss_theme_id": row.get("near_miss_theme_id"),
        "near_miss_score": row.get("near_miss_score"),
        "near_misses": near,
        "media_hint": row.get("media_hint"),
        "os_hint": row.get("os_hint"),
        "theme_id": row.get("theme_id"),
        "chosen_theme_id": row.get("chosen_theme_id"),
        "chosen_software_id": row.get("chosen_software_id"),
        "ims_id": row.get("ims_id"),
        "project_catalog_id": row.get("project_catalog_id"),
        "source_path": row.get("source_path"),
        "serials": serials,
        "note": row.get("note"),
        "created_at": row.get("created_at").isoformat() if row.get("created_at") else None,
        "resolved_at": row.get("resolved_at").isoformat() if row.get("resolved_at") else None,
        "resolved_by": row.get("resolved_by"),
    }


def queue_summary() -> dict[str, Any]:
    """Open-count badge payload (not month-scoped)."""
    try:
        rows = _query(
            """
            SELECT kind, COUNT(*) AS n
            FROM projects.catalog_resolve_candidate
            WHERE status = N'pending'
            GROUP BY kind
            """
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"catalog_resolve_candidate unavailable: {exc}",
        ) from exc

    by_kind = {str(r["kind"]): int(r["n"] or 0) for r in rows}
    open_count = sum(by_kind.values())
    return {
        "open_count": open_count,
        "by_kind": {
            "near_miss": by_kind.get("near_miss", 0),
            "new_candidate": by_kind.get("new_candidate", 0),
            "software_missing": by_kind.get("software_missing", 0),
        },
    }


def queue_list(*, status: str = "open", kind: str = "all", limit: int = 200) -> dict[str, Any]:
    limit = max(1, min(int(limit or 200), 500))
    clauses = ["1=1"]
    params: list[Any] = []

    if status == "open":
        clauses.append("status = N'pending'")
    elif status == "resolved":
        clauses.append("status <> N'pending'")
    elif status != "all":
        raise HTTPException(status_code=400, detail="status must be open|resolved|all")

    if kind and kind != "all":
        if kind not in ("near_miss", "new_candidate", "software_missing"):
            raise HTTPException(status_code=400, detail="invalid kind")
        clauses.append("kind = %s")
        params.append(kind)

    where = " AND ".join(clauses)
    try:
        rows = _query(
            f"""
            SELECT TOP ({limit})
                id, fingerprint, kind, status, vendor_id,
                theme_hint, theme_hint_normalized, proposed_theme_name,
                near_miss_theme_id, near_miss_score, near_miss_json,
                media_hint, os_hint, theme_id, chosen_theme_id, chosen_software_id,
                ims_id, project_catalog_id, source_path, serials_json, note,
                created_at, resolved_at, resolved_by
            FROM projects.catalog_resolve_candidate
            WHERE {where}
            ORDER BY
                CASE WHEN status = N'pending' THEN 0 ELSE 1 END,
                id DESC
            """,
            tuple(params) if params else None,
        )
        open_rows = _query(
            """
            SELECT COUNT(*) AS n
            FROM projects.catalog_resolve_candidate
            WHERE status = N'pending'
            """
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"catalog_resolve_candidate unavailable: {exc}",
        ) from exc

    flags = [_row_to_flag(r) for r in rows]
    return {
        "open_count": int((open_rows[0]["n"] if open_rows else 0) or 0),
        "count": len(flags),
        "status": status,
        "kind": kind,
        "flags": flags,
        "apply_catalog": False,
        "note": (
            "Disposition only for now — vendors.themes/software invent and OPEN "
            "software_id patch land when planned ingest feeds this queue."
        ),
    }


def resolve_candidate(
    *,
    candidate_id: str,
    action: str,
    note: str,
    user: dict[str, Any] | None,
    chosen_theme_id: str | None = None,
    chosen_software_id: str | None = None,
) -> dict[str, Any]:
    action = (action or "").strip().lower()
    if action not in _RESOLVE_STATUSES:
        raise HTTPException(status_code=400, detail="action must be alias|create|reject")

    note_clean = (note or "").strip()
    if len(note_clean) < 3:
        raise HTTPException(status_code=400, detail="note required (min 3 chars)")

    try:
        cid = int(str(candidate_id).strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="id must be numeric") from exc

    rows = _query(
        """
        SELECT id, status, kind
        FROM projects.catalog_resolve_candidate
        WHERE id = %s
        """,
        (cid,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="candidate not found")
    if str(rows[0].get("status") or "") != "pending":
        raise HTTPException(status_code=409, detail="candidate already resolved")

    new_status = _RESOLVE_STATUSES[action]
    theme_id = (chosen_theme_id or "").strip() or None
    software_id = (chosen_software_id or "").strip() or None

    if action == "alias" and not theme_id:
        raise HTTPException(status_code=400, detail="chosen_theme_id required for alias")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    actor = _actor(user)

    _execute(
        """
        UPDATE projects.catalog_resolve_candidate
        SET
            status = %s,
            note = %s,
            chosen_theme_id = COALESCE(%s, chosen_theme_id),
            chosen_software_id = COALESCE(%s, chosen_software_id),
            resolved_at = %s,
            resolved_by = %s,
            update_date = %s,
            update_by = %s
        WHERE id = %s AND status = N'pending'
        """,
        (new_status, note_clean, theme_id, software_id, now, actor, now, actor, cid),
    )

    return {
        "id": str(cid),
        "status": new_status,
        "action": action,
        "apply_catalog": False,
        "resolved_by": actor,
        "resolved_at": now.isoformat() + "Z",
    }
