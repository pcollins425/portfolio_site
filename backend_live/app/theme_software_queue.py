"""Theme/Software validation queue — Dashboard → Validation → Theme/Software.

Durable rows: ``projects.catalog_resolve_candidate``.

Theme-first (2026-12-02): Link / Promote invent or bind ``vendors.themes`` only.
Compliance attaches software (+ cabinet) later. Edit rectifies title formatting
and re-scores; it is not reject.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException

from app import mssql
from app import permission_catalog as cat

THEME_SOFTWARE_AREA = cat.THEME_SOFTWARE_QUEUE_AREA

_RESOLVE_STATUSES = {
    "link": "confirmed_alias",
    "alias": "confirmed_alias",  # back-compat
    "promote": "created",
    "create": "created",  # back-compat
    "reject": "rejected",
    "defer_software": "software_deferred",
}

_TBD_THEME = "TH-05758"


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
    # Field profile: theme invent triggers touch logs DB; dashboard_perf_ro cannot.
    return mssql.query(
        sql, params=params, database=_catalog(), profile="field", load_env=False
    )


def _execute(sql: str, params=None) -> int:
    return mssql.execute(
        sql, params=params, database=_catalog(), profile="field", load_env=False
    )


def _actor(user: dict[str, Any] | None) -> str:
    if not user:
        return "unknown"
    return str(user.get("email") or user.get("employee_id") or user.get("name") or "unknown")


def _norm_theme(s: str | None) -> str:
    s = (s or "").lower()
    s = re.sub(r"[:\-–—]+", " ", s)
    s = re.sub(r"(.)\1{2,}", r"\1\1", s)
    return "".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _fingerprint(*parts: str) -> str:
    raw = "|".join((p or "").strip().lower() for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:40]


def _parse_json_field(val: Any) -> Any:
    if isinstance(val, str) and val.strip():
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            return val
    return val


def _vendor_name_map(vendor_ids: list[str]) -> dict[str, str]:
    ids = sorted({str(v).strip() for v in vendor_ids if v})
    if not ids:
        return {}
    placeholders = ", ".join(["%s"] * len(ids))
    try:
        rows = _query(
            f"""
            SELECT reference_key, vendor_name
            FROM vendors.vendors
            WHERE reference_key IN ({placeholders})
            """,
            tuple(ids),
        )
    except Exception:
        return {}
    return {
        str(r["reference_key"]): str(r.get("vendor_name") or r["reference_key"])
        for r in rows
    }


def _theme_label_map(theme_ids: list[str]) -> dict[str, dict[str, str]]:
    ids = sorted({str(t).strip() for t in theme_ids if t})
    if not ids:
        return {}
    placeholders = ", ".join(["%s"] * len(ids))
    try:
        rows = _query(
            f"""
            SELECT t.reference_key, t.theme_name, t.vendor_id, v.vendor_name
            FROM vendors.themes t
            LEFT JOIN vendors.vendors v ON v.reference_key = t.vendor_id
            WHERE t.reference_key IN ({placeholders})
            """,
            tuple(ids),
        )
    except Exception:
        return {}
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        out[str(r["reference_key"])] = {
            "theme_name": str(r.get("theme_name") or ""),
            "vendor_id": str(r.get("vendor_id") or ""),
            "vendor_name": str(r.get("vendor_name") or r.get("vendor_id") or ""),
        }
    return out


def _row_to_flag(
    row: dict[str, Any],
    *,
    vendor_names: dict[str, str] | None = None,
    theme_labels: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    vendor_names = vendor_names or {}
    theme_labels = theme_labels or {}
    vendor_id = row.get("vendor_id")
    near_id = row.get("near_miss_theme_id")
    near_meta = theme_labels.get(str(near_id or ""), {})
    near_misses = _parse_json_field(row.get("near_miss_json"))
    if isinstance(near_misses, list):
        enriched = []
        for m in near_misses:
            if not isinstance(m, dict):
                continue
            item = dict(m)
            vid = str(item.get("vendor_id") or "")
            if not item.get("vendor_name") and vid:
                item["vendor_name"] = vendor_names.get(vid) or theme_labels.get(
                    str(item.get("theme_id") or ""), {}
                ).get("vendor_name")
            enriched.append(item)
        near_misses = enriched
    return {
        "id": str(row["id"]),
        "fingerprint": row.get("fingerprint"),
        "kind": row.get("kind"),
        "status": row.get("status"),
        "vendor_id": vendor_id,
        "vendor_name": (
            row.get("vendor_name")
            or vendor_names.get(str(vendor_id or ""))
            or None
        ),
        "theme_hint": row.get("theme_hint"),
        "theme_hint_normalized": row.get("theme_hint_normalized"),
        "proposed_theme_name": row.get("proposed_theme_name"),
        "near_miss_theme_id": near_id,
        "near_miss_theme_name": near_meta.get("theme_name") or None,
        "near_miss_vendor_name": near_meta.get("vendor_name") or None,
        "near_miss_score": row.get("near_miss_score"),
        "near_misses": near_misses,
        "media_hint": row.get("media_hint"),
        "os_hint": row.get("os_hint"),
        "cabinet_hint": row.get("cabinet_hint"),
        # Prefer joined catalog name; fall back if hint was stored as a display name
        "cabinet_name": (
            row.get("cabinet_name")
            or (
                str(row.get("cabinet_hint") or "").strip()
                if row.get("cabinet_hint")
                and not str(row.get("cabinet_hint")).strip().upper().startswith("CAB-")
                else None
            )
        ),
        "proposed_cabinet_id": (
            str(row.get("cabinet_hint")).strip()
            if row.get("cabinet_hint")
            and str(row.get("cabinet_hint")).strip().upper().startswith("CAB-")
            else None
        ),
        "proposed_cabinet_name": (
            row.get("cabinet_name")
            or (
                str(row.get("cabinet_hint") or "").strip()
                if row.get("cabinet_hint")
                and not str(row.get("cabinet_hint")).strip().upper().startswith("CAB-")
                else None
            )
        ),
        "theme_id": row.get("theme_id"),
        "chosen_theme_id": row.get("chosen_theme_id"),
        "chosen_software_id": row.get("chosen_software_id"),
        "ims_id": row.get("ims_id"),
        "project_catalog_id": row.get("project_catalog_id"),
        "source_path": row.get("source_path"),
        "source_kind": row.get("source_kind"),
        "unverified_theme_id": (
            str(row["unverified_theme_id"]) if row.get("unverified_theme_id") else None
        ),
        "serials": _parse_json_field(row.get("serials_json")),
        "note": row.get("note"),
        "created_at": row.get("created_at").isoformat() if row.get("created_at") else None,
        "created_by": row.get("created_by"),
        "resolved_at": row.get("resolved_at").isoformat() if row.get("resolved_at") else None,
        "resolved_by": row.get("resolved_by"),
    }


def _theme_select_sql(*, with_vendor_name: bool) -> str:
    if with_vendor_name:
        return """
            SELECT
                t.reference_key AS theme_id,
                t.theme_name,
                t.vendor_id,
                v.vendor_name
            FROM vendors.themes t
            LEFT JOIN vendors.vendors v ON v.reference_key = t.vendor_id
        """
    return """
        SELECT
            t.reference_key AS theme_id,
            t.theme_name,
            t.vendor_id,
            CAST(NULL AS nvarchar(200)) AS vendor_name
        FROM vendors.themes t
    """


def _fetch_theme_rows(sql: str, params: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
    try:
        return _query(sql, params)
    except Exception:
        return []


def _score_near_misses(
    theme_name: str,
    vendor_id: str | None,
    *,
    limit: int = 8,
) -> tuple[str | None, float | None, list[dict[str, Any]]]:
    """Rank catalog themes. Exact / normalized hits first — never TOP-N alphabetical only."""
    name = (theme_name or "").strip()
    if not name:
        return None, None, []
    needle = _norm_theme(name)
    if not needle:
        return None, None, []

    vendor_clause = "AND t.vendor_id = %s" if vendor_id else ""
    active = f"""
        (t.delete_request IS NULL OR LTRIM(RTRIM(t.delete_request)) = N'')
        AND t.reference_key <> N'{_TBD_THEME}'
    """

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(batch: list[dict[str, Any]]) -> None:
        for r in batch:
            tid = str(r.get("theme_id") or "")
            if not tid or tid in seen:
                continue
            seen.add(tid)
            rows.append(r)

    # 1) Exact display-name match (case/trim insensitive)
    for with_vname in (True, False):
        params: list[Any] = [name]
        if vendor_id:
            params.append(vendor_id)
        sql = f"""
            {_theme_select_sql(with_vendor_name=with_vname)}
            WHERE {active}
              AND LOWER(LTRIM(RTRIM(t.theme_name))) = LOWER(LTRIM(RTRIM(%s)))
              {vendor_clause}
        """
        batch = _fetch_theme_rows(sql, tuple(params))
        if batch or with_vname is False:
            _add(batch)
            break

    # 2) Token AND search (significant words) — catches punctuation / spacing variants
    tokens = [t for t in re.findall(r"[a-z0-9]{4,}", name.lower())]
    tokens = tokens[:4]
    if tokens:
        likes = " AND ".join(["t.theme_name LIKE %s"] * len(tokens))
        like_params: list[Any] = [f"%{tok}%" for tok in tokens]
        if vendor_id:
            like_params.append(vendor_id)
        for with_vname in (True, False):
            sql = f"""
                {_theme_select_sql(with_vendor_name=with_vname)}
                WHERE {active}
                  AND {likes}
                  {vendor_clause}
            """
            batch = _fetch_theme_rows(sql, tuple(like_params))
            if batch or with_vname is False:
                _add(batch)
                break

    # 3) Vendor-scoped pool when we know the OEM (fuzzy leftovers)
    if vendor_id:
        for with_vname in (True, False):
            sql = f"""
                {_theme_select_sql(with_vendor_name=with_vname)}
                WHERE {active}
                  AND t.vendor_id = %s
            """
            batch = _fetch_theme_rows(sql, (vendor_id,))
            if batch or with_vname is False:
                _add(batch)
                break

    scored: list[dict[str, Any]] = []
    for r in rows:
        cand = str(r.get("theme_name") or "")
        key = _norm_theme(cand)
        if not key:
            continue
        if needle == key:
            score = 1.0
        elif needle in key or key in needle:
            score = 0.92
        else:
            score = float(SequenceMatcher(None, needle, key).ratio())
        if score < 0.72:
            continue
        scored.append(
            {
                "theme_id": r["theme_id"],
                "theme_name": cand,
                "vendor_id": r.get("vendor_id"),
                "vendor_name": r.get("vendor_name"),
                "score": round(score, 4),
            }
        )
    scored.sort(key=lambda x: (-x["score"], x["theme_name"]))
    top = scored[:limit]
    if not top:
        return None, None, []
    return top[0]["theme_id"], float(top[0]["score"]), top


def queue_summary() -> dict[str, Any]:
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
        "theme_first": True,
        "software_invent": False,
    }


def queue_list(*, status: str = "open", kind: str = "all", limit: int = 200) -> dict[str, Any]:
    limit = max(1, min(int(limit or 200), 500))
    clauses = ["1=1"]
    params: list[Any] = []

    if status == "open":
        clauses.append("c.status = N'pending'")
    elif status == "resolved":
        clauses.append("c.status <> N'pending'")
    elif status != "all":
        raise HTTPException(status_code=400, detail="status must be open|resolved|all")

    if kind and kind != "all":
        if kind not in ("near_miss", "new_candidate", "software_missing"):
            raise HTTPException(status_code=400, detail="invalid kind")
        clauses.append("c.kind = %s")
        params.append(kind)

    where = " AND ".join(clauses)
    try:
        rows = _query(
            f"""
            SELECT TOP ({limit})
                c.id, c.fingerprint, c.kind, c.status, c.vendor_id,
                v.vendor_name,
                c.theme_hint, c.theme_hint_normalized, c.proposed_theme_name,
                c.near_miss_theme_id, c.near_miss_score, c.near_miss_json,
                c.media_hint, c.os_hint, c.cabinet_hint, cab.cabinet_name,
                c.theme_id, c.chosen_theme_id, c.chosen_software_id,
                c.ims_id, c.project_catalog_id, c.source_path, c.source_kind,
                c.unverified_theme_id, c.serials_json, c.note,
                c.created_at, c.created_by, c.resolved_at, c.resolved_by
            FROM projects.catalog_resolve_candidate c
            LEFT JOIN vendors.vendors v ON v.reference_key = c.vendor_id
            LEFT JOIN vendors.cabinets cab ON cab.reference_key = c.cabinet_hint
            WHERE {where}
            ORDER BY
                CASE WHEN c.status = N'pending' THEN 0 ELSE 1 END,
                c.id DESC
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

    vendor_ids: list[str] = []
    theme_ids: list[str] = []
    for r in rows:
        if r.get("vendor_id"):
            vendor_ids.append(str(r["vendor_id"]))
        if r.get("near_miss_theme_id"):
            theme_ids.append(str(r["near_miss_theme_id"]))
        near = _parse_json_field(r.get("near_miss_json"))
        if isinstance(near, list):
            for m in near:
                if isinstance(m, dict):
                    if m.get("vendor_id"):
                        vendor_ids.append(str(m["vendor_id"]))
                    if m.get("theme_id"):
                        theme_ids.append(str(m["theme_id"]))
    vendor_names = _vendor_name_map(vendor_ids)
    theme_labels = _theme_label_map(theme_ids)
    flags = [
        _row_to_flag(r, vendor_names=vendor_names, theme_labels=theme_labels)
        for r in rows
    ]
    return {
        "open_count": int((open_rows[0]["n"] if open_rows else 0) or 0),
        "count": len(flags),
        "status": status,
        "kind": kind,
        "flags": flags,
        "apply_catalog": True,
        "theme_first": True,
        "software_invent": False,
        "note": (
            "Theme-first: Edit / Link / Promote invents or binds vendors.themes only. "
            "Compliance attaches software (+ cabinet) later."
        ),
    }


def _upsert_candidate(
    *,
    fingerprint: str,
    kind: str,
    vendor_id: str | None,
    theme_name: str,
    source_kind: str,
    actor: str,
    unverified_theme_id: str | None = None,
    ims_id: str | None = None,
    project_catalog_id: str | None = None,
    source_path: str | None = None,
    media_hint: str | None = None,
    os_hint: str | None = None,
    cabinet_hint: str | None = None,
    serials: list[Any] | None = None,
    note: str | None = None,
) -> str:
    """Insert or refresh a pending candidate. Returns 'inserted'|'updated'|'skipped'."""
    name = " ".join((theme_name or "").split())
    if len(name) < 2:
        return "skipped"
    norm = _norm_theme(name)
    near_id, near_score, near_list = _score_near_misses(name, vendor_id)
    # Exact catalog hit can supply manufacturer when Workbench left no cabinet/vendor
    if (
        not vendor_id
        and near_list
        and near_score is not None
        and near_score >= 0.99
        and near_list[0].get("vendor_id")
    ):
        vendor_id = str(near_list[0]["vendor_id"])
    if near_score is not None and near_score >= 0.92 and kind != "software_missing":
        kind = "near_miss"
    elif kind != "software_missing":
        kind = "new_candidate" if not near_id else "near_miss"

    existing = _query(
        """
        SELECT id, status
        FROM projects.catalog_resolve_candidate
        WHERE fingerprint = %s
        """,
        (fingerprint,),
    )
    near_json = json.dumps(near_list) if near_list else None
    serials_json = json.dumps(serials) if serials is not None else None
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    if existing:
        row = existing[0]
        if str(row.get("status") or "") != "pending":
            return "skipped"
        _execute(
            """
            UPDATE projects.catalog_resolve_candidate
            SET
                kind = %s,
                vendor_id = COALESCE(%s, vendor_id),
                theme_hint = %s,
                theme_hint_normalized = %s,
                proposed_theme_name = %s,
                near_miss_theme_id = %s,
                near_miss_score = %s,
                near_miss_json = %s,
                media_hint = COALESCE(%s, media_hint),
                os_hint = COALESCE(%s, os_hint),
                cabinet_hint = COALESCE(%s, cabinet_hint),
                ims_id = COALESCE(%s, ims_id),
                project_catalog_id = COALESCE(%s, project_catalog_id),
                source_path = COALESCE(%s, source_path),
                source_kind = COALESCE(%s, source_kind),
                unverified_theme_id = COALESCE(%s, unverified_theme_id),
                serials_json = COALESCE(%s, serials_json),
                note = COALESCE(%s, note),
                update_date = %s,
                update_by = %s
            WHERE id = %s AND status = N'pending'
            """,
            (
                kind,
                vendor_id,
                name,
                norm,
                name,
                near_id,
                near_score,
                near_json,
                media_hint,
                os_hint,
                cabinet_hint,
                ims_id,
                project_catalog_id,
                source_path,
                source_kind,
                unverified_theme_id,
                serials_json,
                note,
                now,
                actor,
                int(row["id"]),
            ),
        )
        return "updated"

    _execute(
        """
        INSERT INTO projects.catalog_resolve_candidate (
            fingerprint, kind, status, vendor_id,
            theme_hint, theme_hint_normalized, proposed_theme_name,
            near_miss_theme_id, near_miss_score, near_miss_json,
            media_hint, os_hint, cabinet_hint,
            ims_id, project_catalog_id, source_path, source_kind,
            unverified_theme_id, serials_json, note,
            created_at, created_by, update_date, update_by
        )
        VALUES (
            %s, %s, N'pending', %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s
        )
        """,
        (
            fingerprint,
            kind,
            vendor_id,
            name,
            norm,
            name,
            near_id,
            near_score,
            near_json,
            media_hint,
            os_hint,
            cabinet_hint,
            ims_id,
            project_catalog_id,
            source_path,
            source_kind,
            unverified_theme_id,
            serials_json,
            note,
            now,
            actor,
            now,
            actor,
        ),
    )
    return "inserted"


def sync_queue(*, user: dict[str, Any] | None) -> dict[str, Any]:
    """Enqueue Workbench unverified themes + OPEN project lines with theme= in note."""
    actor = _actor(user)
    inserted = updated = skipped = 0

    uv_rows = _query(
        """
        SELECT
            ut.uuid,
            ut.reference_key,
            ut.display_name,
            ut.status,
            MIN(u.cabinet_id) AS cabinet_id,
            MIN(p.casino_id) AS casino_id,
            MIN(p.reference_key) AS proposal_ref,
            COUNT(u.uuid) AS unit_count
        FROM projects.unverified_theme ut
        LEFT JOIN projects.proposal_unit u ON u.unverified_theme_id = ut.uuid
        LEFT JOIN projects.proposal p ON p.uuid = u.proposal_id
        WHERE ut.status = N'unverified'
        GROUP BY ut.uuid, ut.reference_key, ut.display_name, ut.status
        """
    )
    for r in uv_rows:
        name = str(r.get("display_name") or "").strip()
        uv = str(r["uuid"])
        fp = _fingerprint("workbench_temp", uv, _norm_theme(name))
        # Best-effort vendor from cabinet on linked units; orphan UV (0 units)
        # still gets manufacturer from an exact catalog title hit in upsert.
        vendor_id = None
        cab = r.get("cabinet_id")
        cabinet_name = None
        vendor_label = None
        if cab:
            try:
                vrows = _query(
                    """
                    SELECT TOP 1 c.vendor_id, c.cabinet_name, v.vendor_name
                    FROM vendors.cabinets c
                    LEFT JOIN vendors.vendors v ON v.reference_key = c.vendor_id
                    WHERE c.reference_key = %s
                    """,
                    (str(cab),),
                )
                if vrows:
                    vendor_id = vrows[0].get("vendor_id")
                    cabinet_name = vrows[0].get("cabinet_name")
                    vendor_label = vrows[0].get("vendor_name") or vendor_id
            except Exception:
                vendor_id = None
                vendor_label = None
        if not cab:
            # Units may already be on the real TH-* while UV remains unverified
            try:
                prior = _query(
                    """
                    SELECT TOP 1 c.reference_key AS cabinet_id, c.cabinet_name,
                           c.vendor_id, v.vendor_name
                    FROM projects.proposal_unit u
                    INNER JOIN vendors.themes t ON t.reference_key = u.proposed_theme_id
                    INNER JOIN vendors.cabinets c ON c.reference_key = u.cabinet_id
                    LEFT JOIN vendors.vendors v ON v.reference_key = c.vendor_id
                    WHERE LOWER(LTRIM(RTRIM(t.theme_name))) = LOWER(LTRIM(RTRIM(%s)))
                      AND u.cabinet_id IS NOT NULL
                    """,
                    (name,),
                )
                if prior:
                    cab = prior[0].get("cabinet_id")
                    vendor_id = prior[0].get("vendor_id")
                    cabinet_name = prior[0].get("cabinet_name")
                    vendor_label = prior[0].get("vendor_name") or vendor_id
            except Exception:
                pass
        note_bits = [
            f"Workbench temp {r.get('reference_key')}",
            f"{int(r.get('unit_count') or 0)} unit(s)",
        ]
        if vendor_label:
            note_bits.append(str(vendor_label))
        if cabinet_name:
            note_bits.append(str(cabinet_name))
        result = _upsert_candidate(
            fingerprint=fp,
            kind="new_candidate",
            vendor_id=vendor_id,
            theme_name=name,
            source_kind="workbench_temp",
            actor=actor,
            unverified_theme_id=uv,
            source_path=str(r.get("proposal_ref") or r.get("reference_key") or ""),
            cabinet_hint=str(cab) if cab else None,
            note=" · ".join(note_bits),
        )
        if result == "inserted":
            inserted += 1
        elif result == "updated":
            updated += 1
        else:
            skipped += 1

    # Planned OPEN lines: worksheet ingest stamps theme= on child *_notes
    # (installation_notes / conversion_notes / …), not project_details.notes.
    open_rows: list[dict[str, Any]] = []
    try:
        open_rows = _query(
            """
            SELECT
                pd.reference_key AS detail_ref,
                pd.project_id,
                pd.action_type AS action,
                ast.serial_number,
                COALESCE(cab.vendor_id, ast.vendor_id) AS line_vendor_id,
                cab.reference_key AS cabinet_id,
                cab.cabinet_name,
                pc.reference_key AS catalog_ref,
                pc.ims_id,
                CAST(pc.ims_project_number AS nvarchar(50)) AS ims_pn,
                COALESCE(
                    id.software_id, cd.software_id, ud.software_id,
                    rd.software_id, ad.software_id
                ) AS software_id,
                COALESCE(
                    id.installation_notes, cd.conversion_notes, ud.upgrade_notes,
                    md.move_notes, rd.reconfigure_notes, ad.acquisition_notes,
                    pd.notes
                ) AS theme_src
            FROM projects.project_details pd
            INNER JOIN projects.project_catalog pc ON pc.reference_key = pd.project_id
            LEFT JOIN inventory.assets ast ON ast.reference_key = pd.asset_id
            LEFT JOIN vendors.cabinets cab ON cab.reference_key = ast.cabinet_id
            LEFT JOIN projects.installation_details id
              ON id.project_detail_id = pd.reference_key
            LEFT JOIN projects.conversion_details cd
              ON cd.project_detail_id = pd.reference_key
            LEFT JOIN projects.upgrade_details ud
              ON ud.project_detail_id = pd.reference_key
            LEFT JOIN projects.move_details md
              ON md.project_detail_id = pd.reference_key
            LEFT JOIN projects.reconfigure_details rd
              ON rd.project_detail_id = pd.reference_key
            LEFT JOIN projects.acquisition_details ad
              ON ad.project_detail_id = pd.reference_key
            WHERE pd.status = N'OPEN'
              AND (
                    id.installation_notes LIKE N'%theme=%'
                 OR cd.conversion_notes LIKE N'%theme=%'
                 OR ud.upgrade_notes LIKE N'%theme=%'
                 OR md.move_notes LIKE N'%theme=%'
                 OR rd.reconfigure_notes LIKE N'%theme=%'
                 OR ad.acquisition_notes LIKE N'%theme=%'
                 OR pd.notes LIKE N'%theme=%'
              )
              AND (
                    COALESCE(
                        id.software_id, cd.software_id, ud.software_id,
                        rd.software_id, ad.software_id
                    ) IS NULL
                 OR LTRIM(RTRIM(COALESCE(
                        id.software_id, cd.software_id, ud.software_id,
                        rd.software_id, ad.software_id
                    ))) = N''
              )
            """
        )
    except Exception:
        open_rows = []

    # One Validation row per distinct theme title (serials / projects rolled up).
    # Skip MOVE-only — move printout has no software join; exact themes are not a queue job.
    open_by_theme: dict[str, dict[str, Any]] = {}
    for r in open_rows:
        action = str(r.get("action") or "").strip().upper()
        if action == "MOVE":
            continue
        src = str(r.get("theme_src") or "")
        m = re.search(r"theme=([^;|]*)", src, flags=re.I)
        if not m:
            continue
        name = " ".join(m.group(1).split())
        if not name or name.lower() in {"tbd", "n/a", "na", ""}:
            continue
        norm = _norm_theme(name)
        if not norm:
            continue
        bucket = open_by_theme.get(norm)
        if not bucket:
            bucket = {
                "name": name,
                "serials": [],
                "details": [],
                "catalogs": [],
                "ims_ids": [],
                "ims_pns": [],
                "actions": set(),
                "vendor_votes": {},
                "cabinet_votes": {},
                "cabinet_names": {},
            }
            open_by_theme[norm] = bucket
        ser = r.get("serial_number")
        if ser and str(ser) not in bucket["serials"]:
            bucket["serials"].append(str(ser))
        detail_ref = str(r.get("detail_ref") or "")
        if detail_ref and detail_ref not in bucket["details"]:
            bucket["details"].append(detail_ref)
        cat = str(r.get("catalog_ref") or "")
        if cat and cat not in bucket["catalogs"]:
            bucket["catalogs"].append(cat)
        ims = str(r.get("ims_id") or "")
        if ims and ims not in bucket["ims_ids"]:
            bucket["ims_ids"].append(ims)
        pn = str(r.get("ims_pn") or "").strip()
        if pn and pn not in bucket["ims_pns"]:
            bucket["ims_pns"].append(pn)
        act = str(r.get("action") or "").strip()
        if act:
            bucket["actions"].add(act)
        # Manufacturer from the project line (cabinet OEM, else asset OEM)
        vid = str(r.get("line_vendor_id") or "").strip()
        if vid:
            votes: dict[str, int] = bucket["vendor_votes"]
            votes[vid] = int(votes.get(vid) or 0) + 1
        # Proposed cabinet = project asset cabinet (CAB-* id; name via join in queue)
        cab_id = str(r.get("cabinet_id") or "").strip()
        cab_name = str(r.get("cabinet_name") or "").strip()
        if cab_id:
            cvotes: dict[str, int] = bucket["cabinet_votes"]
            cvotes[cab_id] = int(cvotes.get(cab_id) or 0) + 1
            names_map: dict[str, str] = bucket["cabinet_names"]
            if cab_name and cab_id not in names_map:
                names_map[cab_id] = cab_name

    for norm, bucket in open_by_theme.items():
        name = str(bucket["name"])
        fp = _fingerprint("project_open", norm, "theme")
        pns = ", ".join(bucket["ims_pns"][:8])
        if len(bucket["ims_pns"]) > 8:
            pns += "…"
        acts = "/".join(sorted(bucket["actions"])) or "OPEN"
        # Majority vote when lines agree; single OEM when unanimous / dominant
        vendor_id = None
        votes = bucket.get("vendor_votes") or {}
        if votes:
            vendor_id = max(votes.items(), key=lambda kv: (kv[1], kv[0]))[0]
        # Store CAB-* in cabinet_hint (same contract as Workbench temps)
        cabinet_hint = None
        cvotes = bucket.get("cabinet_votes") or {}
        if cvotes:
            cabinet_hint = max(cvotes.items(), key=lambda kv: (kv[1], kv[0]))[0]
        names_map = bucket.get("cabinet_names") or {}
        cab_label = names_map.get(cabinet_hint or "") if cabinet_hint else None
        extra_cabs = [
            names_map[c] for c in names_map if c != cabinet_hint and names_map[c]
        ]
        note = (
            f"Project {acts} · {len(bucket['details'])} line(s)"
            + (f" · IMS {pns}" if pns else "")
        )
        if cab_label:
            note = f"{note} · cabinet {cab_label}"
        if extra_cabs:
            note = f"{note} (+{len(extra_cabs)} other cab)"
        result = _upsert_candidate(
            fingerprint=fp,
            kind="new_candidate",
            vendor_id=vendor_id,
            theme_name=name,
            source_kind="project_open",
            actor=actor,
            ims_id=bucket["ims_ids"][0] if bucket["ims_ids"] else None,
            project_catalog_id=bucket["catalogs"][0] if bucket["catalogs"] else None,
            source_path=";".join(bucket["details"][:40]),
            serials=bucket["serials"][:80] or None,
            cabinet_hint=cabinet_hint,
            note=note[:2000],
        )
        if result == "inserted":
            inserted += 1
        elif result == "updated":
            updated += 1
        else:
            skipped += 1
    summary = queue_summary()
    return {
        "ok": True,
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        **summary,
    }


def edit_candidate(
    *,
    candidate_id: str,
    proposed_theme_name: str,
    note: str,
    user: dict[str, Any] | None,
    vendor_id: str | None = None,
) -> dict[str, Any]:
    """Fix title formatting; re-score; stay pending (or surface better near-miss)."""
    name = " ".join((proposed_theme_name or "").split())
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="proposed_theme_name required")
    note_clean = (note or "").strip()
    if len(note_clean) < 3:
        raise HTTPException(status_code=400, detail="note required (min 3 chars)")

    try:
        cid = int(str(candidate_id).strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="id must be numeric") from exc

    rows = _query(
        """
        SELECT id, status, vendor_id, unverified_theme_id
        FROM projects.catalog_resolve_candidate
        WHERE id = %s
        """,
        (cid,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="candidate not found")
    if str(rows[0].get("status") or "") != "pending":
        raise HTTPException(status_code=409, detail="candidate already resolved")

    vid = (vendor_id or "").strip() or rows[0].get("vendor_id")
    near_id, near_score, near_list = _score_near_misses(name, vid)
    kind = "near_miss" if near_id else "new_candidate"
    if near_score is not None and near_score >= 0.92:
        kind = "near_miss"
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    actor = _actor(user)
    near_json = json.dumps(near_list) if near_list else None
    norm = _norm_theme(name)

    _execute(
        """
        UPDATE projects.catalog_resolve_candidate
        SET
            kind = %s,
            vendor_id = COALESCE(%s, vendor_id),
            theme_hint = %s,
            theme_hint_normalized = %s,
            proposed_theme_name = %s,
            near_miss_theme_id = %s,
            near_miss_score = %s,
            near_miss_json = %s,
            note = %s,
            update_date = %s,
            update_by = %s
        WHERE id = %s AND status = N'pending'
        """,
        (
            kind,
            vid,
            name,
            norm,
            name,
            near_id,
            near_score,
            near_json,
            note_clean,
            now,
            actor,
            cid,
        ),
    )

    # Keep Workbench temp display name in sync when linked
    uv = rows[0].get("unverified_theme_id")
    if uv:
        key = norm
        _execute(
            """
            UPDATE projects.unverified_theme
            SET
                display_name = %s,
                name_key = %s,
                update_date = SYSUTCDATETIME(),
                update_by = %s
            WHERE uuid = %s AND status = N'unverified'
            """,
            (name, key, actor, str(uv)),
        )

    refreshed = _query(
        """
        SELECT TOP 1
            c.id, c.fingerprint, c.kind, c.status, c.vendor_id, v.vendor_name,
            c.theme_hint, c.theme_hint_normalized, c.proposed_theme_name,
            c.near_miss_theme_id, c.near_miss_score, c.near_miss_json,
            c.media_hint, c.os_hint, c.cabinet_hint, cab.cabinet_name, c.theme_id,
            c.chosen_theme_id, c.chosen_software_id,
            c.ims_id, c.project_catalog_id, c.source_path, c.source_kind,
            c.unverified_theme_id, c.serials_json, c.note,
            c.created_at, c.created_by, c.resolved_at, c.resolved_by
        FROM projects.catalog_resolve_candidate c
        LEFT JOIN vendors.vendors v ON v.reference_key = c.vendor_id
        LEFT JOIN vendors.cabinets cab ON cab.reference_key = c.cabinet_hint
        WHERE c.id = %s
        """,
        (cid,),
    )
    flag = None
    if refreshed:
        r0 = refreshed[0]
        vids = [str(r0["vendor_id"])] if r0.get("vendor_id") else []
        tids = [str(r0["near_miss_theme_id"])] if r0.get("near_miss_theme_id") else []
        flag = _row_to_flag(
            r0,
            vendor_names=_vendor_name_map(vids),
            theme_labels=_theme_label_map(tids),
        )
    return {
        "ok": True,
        "action": "edit",
        "status": "pending",
        "flag": flag,
        "resolved_by": actor,
    }


def list_vendors() -> dict[str, Any]:
    """Human-readable manufacturer list for promote/link UI."""
    try:
        rows = _query(
            """
            SELECT reference_key AS vendor_id, vendor_name
            FROM vendors.vendors
            WHERE vendor_name IS NOT NULL
              AND LTRIM(RTRIM(vendor_name)) <> N''
            ORDER BY vendor_name
            """
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"vendors unavailable: {exc}") from exc
    return {
        "count": len(rows),
        "vendors": [
            {
                "vendor_id": str(r["vendor_id"]),
                "vendor_name": str(r.get("vendor_name") or r["vendor_id"]),
            }
            for r in rows
        ],
    }


def _create_theme(*, theme_name: str, vendor_id: str | None, actor: str) -> str:
    name = " ".join((theme_name or "").split())
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="theme name too short")
    if not vendor_id:
        raise HTTPException(
            status_code=400,
            detail="vendor_id required to promote/create a theme",
        )
    # Exact under vendor?
    hit = _query(
        """
        SELECT reference_key
        FROM vendors.themes
        WHERE vendor_id = %s
          AND LOWER(LTRIM(RTRIM(theme_name))) = LOWER(%s)
          AND (delete_request IS NULL OR LTRIM(RTRIM(delete_request)) = N'')
        """,
        (vendor_id, name),
    )
    if hit:
        return str(hit[0]["reference_key"])

    _execute(
        """
        INSERT INTO vendors.themes (theme_name, vendor_id, update_by, change_log)
        VALUES (%s, %s, %s, %s)
        """,
        (
            name,
            vendor_id,
            actor,
            "theme_software_queue promote",
        ),
    )
    created = _query(
        """
        SELECT reference_key
        FROM vendors.themes
        WHERE vendor_id = %s
          AND LOWER(LTRIM(RTRIM(theme_name))) = LOWER(%s)
          AND (delete_request IS NULL OR LTRIM(RTRIM(delete_request)) = N'')
        ORDER BY insert_date DESC
        """,
        (vendor_id, name),
    )
    if not created:
        raise HTTPException(status_code=500, detail="theme insert did not return a key")
    return str(created[0]["reference_key"])


def _stamp_unverified_promoted(*, uv_id: str | None, theme_id: str, actor: str) -> int:
    """Promote one UV and clear every proposal_unit on it. Returns unit count."""
    if not uv_id:
        return 0
    _execute(
        """
        UPDATE projects.unverified_theme
        SET
            status = N'promoted',
            promoted_theme_id = %s,
            update_date = SYSUTCDATETIME(),
            update_by = %s
        WHERE uuid = %s
        """,
        (theme_id, actor, uv_id),
    )
    before = _query(
        """
        SELECT COUNT(*) AS n
        FROM projects.proposal_unit
        WHERE unverified_theme_id = %s
        """,
        (uv_id,),
    )
    _execute(
        """
        UPDATE projects.proposal_unit
        SET
            proposed_theme_id = %s,
            unverified_theme_id = NULL,
            update_date = SYSUTCDATETIME(),
            update_by = %s
        WHERE unverified_theme_id = %s
        """,
        (theme_id, actor, uv_id),
    )
    return int((before[0]["n"] if before else 0) or 0)


def _cascade_theme_confirm(
    *,
    primary_id: int,
    theme_id: str,
    title: str,
    vendor_id: str | None,
    uv_id: str | None,
    status: str,
    note: str,
    actor: str,
    now: datetime,
) -> dict[str, int]:
    """One confirm clears matching Workbench temps, sibling queue rows, and OPEN notes.

    Match on normalized title (and catalog theme name). Same manufacturer when known.
    """
    catalog_name = title
    cat = _query(
        """
        SELECT theme_name, vendor_id
        FROM vendors.themes
        WHERE reference_key = %s
        """,
        (theme_id,),
    )
    if cat:
        catalog_name = str(cat[0].get("theme_name") or title)
        vendor_id = vendor_id or cat[0].get("vendor_id")

    norms = {
        _norm_theme(title),
        _norm_theme(catalog_name),
    }
    norms.discard("")
    # UV name_key is alphanumeric-only; same as our norm helper
    name_keys = set(norms)

    units = _stamp_unverified_promoted(uv_id=uv_id, theme_id=theme_id, actor=actor)

    # Any other still-open UV with the same normalized name
    uv_promoted = 1 if uv_id else 0
    if name_keys:
        placeholders = ", ".join(["%s"] * len(name_keys))
        other_uv = _query(
            f"""
            SELECT uuid
            FROM projects.unverified_theme
            WHERE status = N'unverified'
              AND name_key IN ({placeholders})
            """,
            tuple(name_keys),
        )
        for r in other_uv:
            oid = str(r["uuid"])
            if uv_id and oid == str(uv_id):
                continue
            units += _stamp_unverified_promoted(uv_id=oid, theme_id=theme_id, actor=actor)
            uv_promoted += 1

    # Sibling Validation queue rows (same normalized title / UV)
    sibling_closed = 0
    if norms:
        # Pull pending siblings and filter in Python (norm already stored)
        siblings = _query(
            """
            SELECT id, theme_hint_normalized, proposed_theme_name, theme_hint,
                   unverified_theme_id, vendor_id
            FROM projects.catalog_resolve_candidate
            WHERE status = N'pending'
              AND id <> %s
            """,
            (primary_id,),
        )
        for s in siblings:
            snorm = (
                str(s.get("theme_hint_normalized") or "").strip()
                or _norm_theme(str(s.get("proposed_theme_name") or s.get("theme_hint") or ""))
            )
            if snorm not in norms:
                continue
            svid = (s.get("vendor_id") or "").strip()
            if vendor_id and svid and svid != vendor_id:
                # Different OEM — leave alone
                continue
            cascade_note = (
                f"{note} · cascaded from #{primary_id} → {theme_id}"
            )
            _execute(
                """
                UPDATE projects.catalog_resolve_candidate
                SET
                    status = %s,
                    note = %s,
                    vendor_id = COALESCE(%s, vendor_id),
                    proposed_theme_name = COALESCE(%s, proposed_theme_name),
                    chosen_theme_id = %s,
                    theme_id = %s,
                    resolved_at = %s,
                    resolved_by = %s,
                    update_date = %s,
                    update_by = %s
                WHERE id = %s AND status = N'pending'
                """,
                (
                    status,
                    cascade_note[:2000],
                    vendor_id,
                    catalog_name,
                    theme_id,
                    theme_id,
                    now,
                    actor,
                    now,
                    actor,
                    int(s["id"]),
                ),
            )
            sibling_closed += 1
            if s.get("unverified_theme_id"):
                units += _stamp_unverified_promoted(
                    uv_id=str(s["unverified_theme_id"]),
                    theme_id=theme_id,
                    actor=actor,
                )

    # OPEN child *_notes with theme= (worksheet ingest); stamp theme_id=
    open_stamped = 0
    try:
        open_rows = _query(
            """
            SELECT
                pd.reference_key AS detail_ref,
                pd.action_type,
                COALESCE(
                    id.installation_notes, cd.conversion_notes, ud.upgrade_notes,
                    md.move_notes, rd.reconfigure_notes, ad.acquisition_notes,
                    pd.notes
                ) AS theme_src
            FROM projects.project_details pd
            LEFT JOIN projects.installation_details id
              ON id.project_detail_id = pd.reference_key
            LEFT JOIN projects.conversion_details cd
              ON cd.project_detail_id = pd.reference_key
            LEFT JOIN projects.upgrade_details ud
              ON ud.project_detail_id = pd.reference_key
            LEFT JOIN projects.move_details md
              ON md.project_detail_id = pd.reference_key
            LEFT JOIN projects.reconfigure_details rd
              ON rd.project_detail_id = pd.reference_key
            LEFT JOIN projects.acquisition_details ad
              ON ad.project_detail_id = pd.reference_key
            WHERE pd.status = N'OPEN'
              AND (
                    id.installation_notes LIKE N'%theme=%'
                 OR cd.conversion_notes LIKE N'%theme=%'
                 OR ud.upgrade_notes LIKE N'%theme=%'
                 OR md.move_notes LIKE N'%theme=%'
                 OR rd.reconfigure_notes LIKE N'%theme=%'
                 OR ad.acquisition_notes LIKE N'%theme=%'
                 OR pd.notes LIKE N'%theme=%'
              )
            """
        )
    except Exception:
        open_rows = []

    _CHILD_NOTE_UPDATE = {
        "INSTALL": (
            "projects.installation_details",
            "installation_notes",
            "project_detail_id",
        ),
        "CONVERT": (
            "projects.conversion_details",
            "conversion_notes",
            "project_detail_id",
        ),
        "CONVERSION": (
            "projects.conversion_details",
            "conversion_notes",
            "project_detail_id",
        ),
        "UPGRADE": (
            "projects.upgrade_details",
            "upgrade_notes",
            "project_detail_id",
        ),
        "MOVE": ("projects.move_details", "move_notes", "project_detail_id"),
        "RECONFIGURE": (
            "projects.reconfigure_details",
            "reconfigure_notes",
            "project_detail_id",
        ),
        "ACQUISITION": (
            "projects.acquisition_details",
            "acquisition_notes",
            "project_detail_id",
        ),
    }
    for pd in open_rows:
        note_pd = str(pd.get("theme_src") or "")
        m = re.search(r"theme=([^;|]*)", note_pd, flags=re.I)
        if not m:
            continue
        if _norm_theme(m.group(1)) not in norms:
            continue
        detail_ref = str(pd["detail_ref"])
        new_note = re.sub(
            r"theme=[^;|]*",
            f"theme={catalog_name}",
            note_pd,
            count=1,
            flags=re.I,
        )
        if re.search(r"theme_id=", new_note, flags=re.I):
            new_note = re.sub(
                r"theme_id=[^;|]*",
                f"theme_id={theme_id}",
                new_note,
                count=1,
                flags=re.I,
            )
        else:
            new_note = f"{new_note.rstrip(' ;')}; theme_id={theme_id}"
        action = str(pd.get("action_type") or "").strip().upper()
        target = _CHILD_NOTE_UPDATE.get(action)
        try:
            if target:
                table, col, key = target
                _execute(
                    f"""
                    UPDATE {table}
                    SET
                        {col} = %s,
                        update_date = SYSUTCDATETIME(),
                        update_by = %s
                    WHERE {key} = %s
                    """,
                    (new_note[:2000], actor, detail_ref),
                )
            else:
                _execute(
                    """
                    UPDATE projects.project_details
                    SET
                        notes = %s,
                        update_date = SYSUTCDATETIME(),
                        update_by = %s
                    WHERE reference_key = %s AND status = N'OPEN'
                    """,
                    (new_note[:2000], actor, detail_ref),
                )
            open_stamped += 1
        except Exception:
            continue
    return {
        "uv_promoted": uv_promoted,
        "proposal_units": units,
        "sibling_queue_closed": sibling_closed,
        "open_details_stamped": open_stamped,
    }


def resolve_candidate(
    *,
    candidate_id: str,
    action: str,
    note: str,
    user: dict[str, Any] | None,
    chosen_theme_id: str | None = None,
    chosen_software_id: str | None = None,
    proposed_theme_name: str | None = None,
    vendor_id: str | None = None,
) -> dict[str, Any]:
    action = (action or "").strip().lower()
    if action == "edit":
        return edit_candidate(
            candidate_id=candidate_id,
            proposed_theme_name=proposed_theme_name or "",
            note=note,
            user=user,
            vendor_id=vendor_id,
        )

    if action not in _RESOLVE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="action must be edit|link|promote|reject|defer_software",
        )

    note_clean = (note or "").strip()
    if len(note_clean) < 3:
        raise HTTPException(status_code=400, detail="note required (min 3 chars)")

    try:
        cid = int(str(candidate_id).strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="id must be numeric") from exc

    rows = _query(
        """
        SELECT
            id, status, kind, vendor_id, proposed_theme_name, theme_hint,
            near_miss_theme_id, unverified_theme_id, source_kind
        FROM projects.catalog_resolve_candidate
        WHERE id = %s
        """,
        (cid,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="candidate not found")
    row = rows[0]
    if str(row.get("status") or "") != "pending":
        raise HTTPException(status_code=409, detail="candidate already resolved")

    new_status = _RESOLVE_STATUSES[action]
    theme_id = (chosen_theme_id or "").strip() or None
    software_id = (chosen_software_id or "").strip() or None
    actor = _actor(user)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    vid = (vendor_id or "").strip() or row.get("vendor_id")
    title = " ".join(
        (proposed_theme_name or row.get("proposed_theme_name") or row.get("theme_hint") or "").split()
    )

    if action in ("link", "alias"):
        if not theme_id:
            theme_id = (row.get("near_miss_theme_id") or "").strip() or None
        if not theme_id:
            raise HTTPException(status_code=400, detail="chosen_theme_id required for link")
        exists = _query(
            "SELECT reference_key FROM vendors.themes WHERE reference_key = %s",
            (theme_id,),
        )
        if not exists:
            raise HTTPException(status_code=400, detail=f"theme {theme_id} not found")

    if action in ("promote", "create"):
        theme_id = _create_theme(theme_name=title, vendor_id=vid, actor=actor)

    if action == "defer_software":
        # Theme may already be chosen; software stays for compliance.
        if not theme_id:
            theme_id = (row.get("near_miss_theme_id") or row.get("chosen_theme_id") or "").strip() or None

    cascade: dict[str, int] = {
        "uv_promoted": 0,
        "proposal_units": 0,
        "sibling_queue_closed": 0,
        "open_details_stamped": 0,
    }
    if theme_id and action in ("link", "alias", "promote", "create"):
        cascade = _cascade_theme_confirm(
            primary_id=cid,
            theme_id=theme_id,
            title=title or "",
            vendor_id=vid,
            uv_id=str(row["unverified_theme_id"]) if row.get("unverified_theme_id") else None,
            status=new_status,
            note=note_clean,
            actor=actor,
            now=now,
        )

    # Never invent software here
    if software_id and action not in ("defer_software",):
        software_id = None

    _execute(
        """
        UPDATE projects.catalog_resolve_candidate
        SET
            status = %s,
            note = %s,
            vendor_id = COALESCE(%s, vendor_id),
            proposed_theme_name = COALESCE(%s, proposed_theme_name),
            chosen_theme_id = COALESCE(%s, chosen_theme_id),
            chosen_software_id = COALESCE(%s, chosen_software_id),
            theme_id = COALESCE(%s, theme_id),
            resolved_at = %s,
            resolved_by = %s,
            update_date = %s,
            update_by = %s
        WHERE id = %s AND status = N'pending'
        """,
        (
            new_status,
            note_clean,
            vid,
            title or None,
            theme_id,
            software_id,
            theme_id,
            now,
            actor,
            now,
            actor,
            cid,
        ),
    )

    return {
        "id": str(cid),
        "status": new_status,
        "action": action,
        "chosen_theme_id": theme_id,
        "apply_catalog": True,
        "theme_first": True,
        "software_invent": False,
        "cascade": cascade,
        "resolved_by": actor,
        "resolved_at": now.isoformat() + "Z",
    }
