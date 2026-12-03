"""FSR daily submit walkthrough — load planned lines + persist day / ZBL / discrepancies.

Locks (Paul 2026-12-03): Time In/Out; issue buckets + hours; software-return;
Project complete?; action-aware ZBL/Asset with identity visible and **no** floor
prefills; discrepancy before→after.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException

from app import mssql

_THEME_RE = re.compile(r"theme=([^;|]*)", re.I)
_THEME_ID_RE = re.compile(r"theme_id\s*=\s*(TH-\d+)", re.I)

# Casinos that do not use ZBL (extend as confirmed).
_NO_ZBL_CASINO_IDS = frozenset(
    {
        # Grand Portage Lodge and Casino — no ZBL on floor
        "CT-00245",
    }
)

_CHANGE_TYPES = frozenset(
    {"denom_par", "location", "theme_swap", "move_asset", "did_not_happen"}
)

_ISSUE_FIELDS = (
    ("hardware_issues", "hardware_hours"),
    ("software_issues", "software_hours"),
    ("operations_prep_issues", "operations_prep_hours"),
    ("casino_delay_issues", "casino_delay_hours"),
    ("project_issues", "project_issue_hours"),
)


def _catalog_db() -> str:
    return (os.environ.get("MSSQL_DATABASE") or "dgs_application_db").strip()


def _query(sql: str, params=None) -> list[dict]:
    return mssql.query(
        sql, params=params, database=_catalog_db(), profile="field", load_env=False
    )


def _execute(sql: str, params=None) -> int:
    return mssql.execute(
        sql, params=params, database=_catalog_db(), profile="field", load_env=False
    )


def _jsonable(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, time):
        return v.strftime("%H:%M")
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, bytes):
        return bool(v) and v != b"\x00"
    if isinstance(v, memoryview):
        return bool(bytes(v)) and bytes(v) != b"\x00"
    return v


def _bit(v: Any) -> bool:
    return v in (1, True, "1", b"\x01")


def _s(v: Any) -> str:
    return str(v or "").strip()


def _hours(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(Decimal(str(v)))
    except (InvalidOperation, ValueError):
        raise HTTPException(status_code=400, detail=f"invalid hours: {v!r}") from None


def _parse_time(v: Any) -> time | None:
    raw = _s(v)
    if not raw:
        return None
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p"):
        try:
            return datetime.strptime(raw, fmt).time().replace(microsecond=0)
        except ValueError:
            continue
    raise HTTPException(status_code=400, detail=f"invalid time: {raw!r}")


def _parse_date(v: Any) -> date | None:
    raw = _s(v)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid date: {raw!r}") from exc


def _user_label(user: dict[str, Any] | None) -> str | None:
    if not user:
        return None
    for key in ("email", "name", "preferred_username", "sub"):
        val = _s(user.get(key))
        if val:
            return val[:120]
    return None


def _theme_from_notes(notes: str) -> tuple[str | None, str | None]:
    tid = None
    m = _THEME_ID_RE.search(notes or "")
    if m:
        tid = m.group(1)
    name = None
    m2 = _THEME_RE.search(notes or "")
    if m2:
        name = m2.group(1).strip() or None
    return name, tid


def _action_fields(action: str, casino_id: str | None) -> dict[str, bool]:
    act = (action or "").strip().upper()
    no_zbl = (casino_id or "") in _NO_ZBL_CASINO_IDS
    if act in ("INSTALL", "CONVERT"):
        return {"need_zbl": not no_zbl, "need_asset": True}
    if act in ("MOVE", "MOVE_FROM", "MOVE_TO"):
        return {"need_zbl": not no_zbl, "need_asset": False}
    if act == "REMOVE":
        return {"need_zbl": False, "need_asset": False}
    # UPGRADE / RECONFIGURE / ACQUISITION / other — usually skip
    return {"need_zbl": False, "need_asset": False}


def load_ims_header(ims_id: str) -> dict[str, Any]:
    rows = _query(
        """
        SELECT
            ims.reference_key AS ims_id,
            ims.project_number,
            ims.start_date,
            ims.end_date,
            ims.status,
            ims.description,
            ims.casino_id,
            ims.lead_tech,
            ims.assistant_techs,
            c.casino_name,
            pc.reference_key AS catalog_id
        FROM projects.ims ims
        LEFT JOIN clients.casinos c ON c.reference_key = ims.casino_id
        LEFT JOIN projects.project_catalog pc ON pc.ims_id = ims.reference_key
        WHERE ims.reference_key = %s
        """,
        (ims_id,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail=f"IMS not found: {ims_id!r}")
    r = rows[0]
    return {
        "ims_id": _jsonable(r.get("ims_id")),
        "project_number": _jsonable(r.get("project_number")),
        "start_date": _jsonable(r.get("start_date"))[:10]
        if r.get("start_date")
        else None,
        "end_date": _jsonable(r.get("end_date"))[:10] if r.get("end_date") else None,
        "status": _jsonable(r.get("status")),
        "description": _jsonable(r.get("description")),
        "casino_id": _jsonable(r.get("casino_id")),
        "casino_name": _jsonable(r.get("casino_name")),
        "lead_tech": _jsonable(r.get("lead_tech")),
        "assistant_techs": _jsonable(r.get("assistant_techs")),
        "catalog_id": _jsonable(r.get("catalog_id")),
    }


def _load_planned_lines(catalog_id: str | None, casino_id: str | None) -> list[dict[str, Any]]:
    if not catalog_id:
        return []
    rows = _query(
        """
        SELECT
            pd.reference_key AS project_detail_id,
            pd.action_type,
            atype.action_name,
            a.serial_number,
            a.reference_key AS asset_id,
            cab.cabinet_name,
            v_cab.vendor_name AS vendor_name,
            COALESCE(id.zone, md.zone, ad.zone) AS plan_zone,
            COALESCE(id.bank, md.bank, ad.bank) AS plan_bank,
            COALESCE(id.location, md.location, ad.location) AS plan_location,
            COALESCE(
                id.software_id, cd.software_id, ud.software_id,
                rd.software_id, ad.software_id
            ) AS software_id,
            COALESCE(
                id.selected_settings, cd.selected_settings, ud.selected_settings,
                md.selected_settings, rd.selected_settings
            ) AS selected_settings,
            COALESCE(
                id.installation_notes, cd.conversion_notes, ud.upgrade_notes,
                md.move_notes, rd.reconfigure_notes, ad.acquisition_notes,
                pd.notes
            ) AS notes_src,
            th.reference_key AS theme_id_from_sw,
            th.theme_name AS theme_name_from_sw
        FROM projects.project_details pd
        LEFT JOIN projects.action_types atype ON atype.action_code = pd.action_type
        LEFT JOIN inventory.assets a ON a.reference_key = pd.asset_id
        LEFT JOIN vendors.cabinets cab ON cab.reference_key = a.cabinet_id
        LEFT JOIN vendors.vendors v_cab ON v_cab.reference_key = cab.vendor_id
        LEFT JOIN projects.installation_details id
          ON id.project_detail_id = pd.reference_key
        LEFT JOIN projects.conversion_details cd
          ON cd.project_detail_id = pd.reference_key
        LEFT JOIN projects.move_details md
          ON md.project_detail_id = pd.reference_key
        LEFT JOIN projects.upgrade_details ud
          ON ud.project_detail_id = pd.reference_key
        LEFT JOIN projects.reconfigure_details rd
          ON rd.project_detail_id = pd.reference_key
        LEFT JOIN projects.acquisition_details ad
          ON ad.project_detail_id = pd.reference_key
        LEFT JOIN vendors.software sw ON sw.reference_key = COALESCE(
            id.software_id, cd.software_id, ud.software_id, rd.software_id, ad.software_id
        )
        LEFT JOIN vendors.themes th ON th.reference_key = sw.theme_id
        WHERE pd.project_id = %s
        ORDER BY pd.action_type, a.serial_number, pd.reference_key
        """,
        (catalog_id,),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        notes = _s(r.get("notes_src"))
        theme_name, theme_id = _theme_from_notes(notes)
        if not theme_id:
            theme_id = _jsonable(r.get("theme_id_from_sw"))
        if not theme_name:
            theme_name = _jsonable(r.get("theme_name_from_sw"))
        action = _s(r.get("action_type")).upper()
        fields = _action_fields(action, casino_id)
        denom = None
        par = None
        settings_raw = r.get("selected_settings")
        if settings_raw:
            try:
                settings = (
                    json.loads(settings_raw)
                    if isinstance(settings_raw, str)
                    else settings_raw
                )
                if isinstance(settings, dict):
                    denom = settings.get("denom") or settings.get("Denom")
                    par = (
                        settings.get("par")
                        or settings.get("theo_inc_prog")
                        or settings.get("rtp")
                    )
            except (TypeError, json.JSONDecodeError):
                pass
        out.append(
            {
                "project_detail_id": _jsonable(r.get("project_detail_id")),
                "action_type": action or None,
                "action_name": _jsonable(r.get("action_name")),
                "serial_number": _jsonable(r.get("serial_number")),
                "asset_id": _jsonable(r.get("asset_id")),
                "vendor_name": _jsonable(r.get("vendor_name")),
                "cabinet_name": _jsonable(r.get("cabinet_name")),
                "theme_name": theme_name,
                "theme_id": theme_id,
                "need_zbl": fields["need_zbl"],
                "need_asset": fields["need_asset"],
                # Plan snapshot for discrepancy "before" only — never step-2 prefills.
                "plan": {
                    "zone": _jsonable(r.get("plan_zone")),
                    "bank": _jsonable(r.get("plan_bank")),
                    "location": _jsonable(r.get("plan_location")),
                    "denom": _jsonable(denom),
                    "par": _jsonable(par),
                    "theme_name": theme_name,
                    "theme_id": theme_id,
                },
                # Tech-entered values start empty on GET (filled from fsr_day_line if draft).
                "zone": None,
                "bank": None,
                "location": None,
                "asset_no": None,
            }
        )
    return out


def _day_row_to_dict(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "fsr_day_id": _jsonable(r.get("fsr_day_id")),
        "day_number": int(r.get("day_number") or 0),
        "work_date": str(r.get("work_date"))[:10] if r.get("work_date") else None,
        "is_complete": _bit(r.get("is_complete")),
        "project_complete": _bit(r.get("project_complete")),
        "time_in": _jsonable(r.get("time_in")),
        "time_out": _jsonable(r.get("time_out")),
        "hardware_issues": _jsonable(r.get("hardware_issues")),
        "hardware_hours": _jsonable(r.get("hardware_hours")),
        "software_issues": _jsonable(r.get("software_issues")),
        "software_hours": _jsonable(r.get("software_hours")),
        "operations_prep_issues": _jsonable(r.get("operations_prep_issues")),
        "operations_prep_hours": _jsonable(r.get("operations_prep_hours")),
        "casino_delay_issues": _jsonable(r.get("casino_delay_issues")),
        "casino_delay_hours": _jsonable(r.get("casino_delay_hours")),
        "project_issues": _jsonable(r.get("project_issues")),
        "project_issue_hours": _jsonable(r.get("project_issue_hours")),
        "comments": _jsonable(r.get("comments")),
        "software_return": _bit(r.get("software_return")),
        "software_return_note": _jsonable(r.get("software_return_note")),
        "submitted_at": _jsonable(r.get("submitted_at")),
        "submitted_by": _jsonable(r.get("submitted_by")),
        "notes": _jsonable(r.get("notes")),
    }


_DAY_SELECT = """
    fsr_day_id, day_number, work_date, is_complete, project_complete,
    time_in, time_out,
    hardware_issues, hardware_hours,
    software_issues, software_hours,
    operations_prep_issues, operations_prep_hours,
    casino_delay_issues, casino_delay_hours,
    project_issues, project_issue_hours,
    comments, software_return, software_return_note,
    submitted_at, submitted_by, notes
"""


def _pick_open_day(ims_id: str) -> dict[str, Any] | None:
    rows = _query(
        f"""
        SELECT {_DAY_SELECT}
        FROM projects.fsr_day
        WHERE ims_id = %s
        ORDER BY day_number
        """,
        (ims_id,),
    )
    if not rows:
        return None
    # Prefer first incomplete day; else next number after max.
    for r in rows:
        if not _bit(r.get("is_complete")) and not r.get("submitted_at"):
            return _day_row_to_dict(r)
    for r in rows:
        if not _bit(r.get("project_complete")) and not _bit(r.get("is_complete")):
            return _day_row_to_dict(r)
    return None


def _next_day_number(ims_id: str) -> int:
    rows = _query(
        "SELECT MAX(day_number) AS n FROM projects.fsr_day WHERE ims_id = %s",
        (ims_id,),
    )
    n = rows[0].get("n") if rows else None
    return int(n or 0) + 1


def _merge_saved_lines(
    lines: list[dict[str, Any]], fsr_day_id: str | None
) -> list[dict[str, Any]]:
    if not fsr_day_id:
        return lines
    saved = _query(
        """
        SELECT project_detail_id, zone, bank, location, asset_no
        FROM projects.fsr_day_line
        WHERE fsr_day_id = %s
        """,
        (fsr_day_id,),
    )
    by_id = {str(r["project_detail_id"]): r for r in saved if r.get("project_detail_id")}
    for line in lines:
        s = by_id.get(str(line.get("project_detail_id")))
        if not s:
            continue
        # Restore in-progress tech entries only (still not plan prefills).
        line["zone"] = _jsonable(s.get("zone"))
        line["bank"] = _jsonable(s.get("bank"))
        line["location"] = _jsonable(s.get("location"))
        line["asset_no"] = _jsonable(s.get("asset_no"))
    return lines


def _load_discrepancies(fsr_day_id: str | None) -> list[dict[str, Any]]:
    if not fsr_day_id:
        return []
    rows = _query(
        """
        SELECT
            discrepancy_id, project_detail_id, related_detail_id,
            change_type, before_json, after_json, note, created_by, created_at
        FROM projects.fsr_discrepancy
        WHERE fsr_day_id = %s
        ORDER BY created_at
        """,
        (fsr_day_id,),
    )
    out = []
    for r in rows:
        before = r.get("before_json")
        after = r.get("after_json")
        try:
            before = json.loads(before) if isinstance(before, str) else before
        except json.JSONDecodeError:
            pass
        try:
            after = json.loads(after) if isinstance(after, str) else after
        except json.JSONDecodeError:
            pass
        out.append(
            {
                "discrepancy_id": _jsonable(r.get("discrepancy_id")),
                "project_detail_id": _jsonable(r.get("project_detail_id")),
                "related_detail_id": _jsonable(r.get("related_detail_id")),
                "change_type": _jsonable(r.get("change_type")),
                "before": before,
                "after": after,
                "note": _jsonable(r.get("note")),
                "created_by": _jsonable(r.get("created_by")),
                "created_at": _jsonable(r.get("created_at")),
            }
        )
    return out


def get_walkthrough(ims_id: str) -> dict[str, Any]:
    header = load_ims_header(ims_id)
    day = _pick_open_day(ims_id)
    if day is None:
        day = {
            "fsr_day_id": None,
            "day_number": _next_day_number(ims_id),
            "work_date": None,
            "is_complete": False,
            "project_complete": False,
            "time_in": None,
            "time_out": None,
            "hardware_issues": None,
            "hardware_hours": None,
            "software_issues": None,
            "software_hours": None,
            "operations_prep_issues": None,
            "operations_prep_hours": None,
            "casino_delay_issues": None,
            "casino_delay_hours": None,
            "project_issues": None,
            "project_issue_hours": None,
            "comments": None,
            "software_return": False,
            "software_return_note": None,
            "submitted_at": None,
            "submitted_by": None,
            "notes": None,
        }
    lines = _load_planned_lines(header.get("catalog_id"), header.get("casino_id"))
    lines = _merge_saved_lines(lines, day.get("fsr_day_id"))
    editable = [ln for ln in lines if ln.get("need_zbl") or ln.get("need_asset")]
    return {
        "ims": header,
        "day": day,
        "lines": lines,
        "editable_lines": editable,
        "discrepancies": _load_discrepancies(day.get("fsr_day_id")),
        "change_types": sorted(_CHANGE_TYPES),
        "issue_buckets": [
            {"key": "hardware_issues", "hours_key": "hardware_hours", "label": "Hardware Issues?"},
            {"key": "software_issues", "hours_key": "software_hours", "label": "Software Issues?"},
            {
                "key": "operations_prep_issues",
                "hours_key": "operations_prep_hours",
                "label": "Operations Prep Issues?",
            },
            {
                "key": "casino_delay_issues",
                "hours_key": "casino_delay_hours",
                "label": "Delays from casino and reasons?",
            },
            {"key": "project_issues", "hours_key": "project_issue_hours", "label": "Project Issues?"},
            {"key": "comments", "hours_key": None, "label": "Comments?"},
        ],
    }


def _validate_issues(body: dict[str, Any]) -> None:
    for text_key, hours_key in _ISSUE_FIELDS:
        text = _s(body.get(text_key))
        hours = body.get(hours_key)
        if text and (hours is None or hours == ""):
            raise HTTPException(
                status_code=400,
                detail=f"{hours_key} required when {text_key} is filled",
            )
        if not text and hours not in (None, ""):
            # Allow clearing hours with empty text; ignore stray hours.
            body[hours_key] = None


def _location_shape_ok(zone: str | None, bank: str | None, location: str | None) -> bool:
    """Accept full ZBL, Bank+Location, or Location only (some floors skip zone)."""
    z, b, loc = bool(zone), bool(bank), bool(location)
    if z and b and loc:
        return True
    if (not z) and b and loc:
        return True
    if (not z) and (not b) and loc:
        return True
    return False


def _validate_lines(
    body_lines: list[dict[str, Any]],
    planned: list[dict[str, Any]],
    *,
    require_filled: bool,
) -> list[dict[str, Any]]:
    """Validate tech-entered lines.

    ``require_filled`` is True only when **Project complete?** is checked.
    Incomplete project days may submit blank or partial ZBL/Asset.
    """
    by_id = {str(p["project_detail_id"]): p for p in planned}
    out: list[dict[str, Any]] = []
    for raw in body_lines or []:
        did = _s(raw.get("project_detail_id"))
        if not did or did not in by_id:
            raise HTTPException(
                status_code=400, detail=f"unknown project_detail_id: {did!r}"
            )
        plan = by_id[did]
        zone = _s(raw.get("zone")) or None
        bank = _s(raw.get("bank")) or None
        location = _s(raw.get("location")) or None
        asset_no = _s(raw.get("asset_no")) or None
        # Soft shape check whenever any loc field is present (even if not required).
        if (zone or bank or location) and not _location_shape_ok(zone, bank, location):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Location for {plan.get('serial_number') or did} must be "
                    f"ZBL, Bank+Location, or Location only"
                ),
            )
        if require_filled:
            if plan.get("need_zbl") and not _location_shape_ok(zone, bank, location):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Location required for {plan.get('serial_number') or did} "
                        f"(ZBL, Bank+Location, or Location only)"
                    ),
                )
            if plan.get("need_asset") and not asset_no:
                raise HTTPException(
                    status_code=400,
                    detail=f"Asset # required for {plan.get('serial_number') or did}",
                )
        out.append(
            {
                "project_detail_id": did,
                "zone": zone,
                "bank": bank,
                "location": location,
                "asset_no": asset_no,
            }
        )
    if require_filled:
        seen = {x["project_detail_id"] for x in out}
        for plan in planned:
            if not (plan.get("need_zbl") or plan.get("need_asset")):
                continue
            if plan["project_detail_id"] not in seen:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"missing line for {plan.get('serial_number') or plan['project_detail_id']}"
                    ),
                )
    return out


def _validate_discrepancies(
    items: list[dict[str, Any]], planned_ids: set[str]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in items or []:
        ctype = _s(raw.get("change_type")).lower()
        if ctype not in _CHANGE_TYPES:
            raise HTTPException(status_code=400, detail=f"bad change_type: {ctype!r}")
        did = _s(raw.get("project_detail_id")) or None
        rid = _s(raw.get("related_detail_id")) or None
        if did and did not in planned_ids:
            raise HTTPException(status_code=400, detail=f"unknown detail: {did}")
        if rid and rid not in planned_ids:
            raise HTTPException(status_code=400, detail=f"unknown related detail: {rid}")
        note = _s(raw.get("note")) or None
        if ctype == "did_not_happen" and not note:
            raise HTTPException(
                status_code=400, detail="note required for did_not_happen"
            )
        if ctype == "theme_swap" and not (did and rid):
            raise HTTPException(
                status_code=400,
                detail="theme_swap needs project_detail_id and related_detail_id",
            )
        before = raw.get("before")
        after = raw.get("after")
        if before is not None and not isinstance(before, (dict, list, str, int, float, bool)):
            raise HTTPException(status_code=400, detail="before must be JSON-serializable")
        if after is not None and not isinstance(after, (dict, list, str, int, float, bool)):
            raise HTTPException(status_code=400, detail="after must be JSON-serializable")
        out.append(
            {
                "change_type": ctype,
                "project_detail_id": did,
                "related_detail_id": rid,
                "before": before,
                "after": after,
                "note": note,
            }
        )
    return out


def submit_walkthrough(
    ims_id: str,
    body: dict[str, Any],
    *,
    user: dict[str, Any] | None,
) -> dict[str, Any]:
    header = load_ims_header(ims_id)
    planned = _load_planned_lines(header.get("catalog_id"), header.get("casino_id"))
    planned_ids = {str(p["project_detail_id"]) for p in planned}

    time_in = _parse_time(body.get("time_in"))
    time_out = _parse_time(body.get("time_out"))
    if not time_in or not time_out:
        raise HTTPException(status_code=400, detail="time_in and time_out are required")

    _validate_issues(body)
    for text_key, hours_key in _ISSUE_FIELDS:
        if _s(body.get(text_key)):
            _hours(body.get(hours_key))  # validate

    software_return = bool(body.get("software_return"))
    software_return_note = _s(body.get("software_return_note")) or None
    if software_return and not software_return_note:
        raise HTTPException(
            status_code=400, detail="software_return_note required when software_return is set"
        )

    project_complete = bool(body.get("project_complete"))
    work_date = _parse_date(body.get("work_date")) or date.today()
    day_number = int(body.get("day_number") or 0) or None

    existing = _pick_open_day(ims_id)
    fsr_day_id = None
    if existing and existing.get("fsr_day_id"):
        fsr_day_id = existing["fsr_day_id"]
        day_number = int(existing["day_number"])
    elif day_number:
        rows = _query(
            f"""
            SELECT {_DAY_SELECT}
            FROM projects.fsr_day
            WHERE ims_id = %s AND day_number = %s
            """,
            (ims_id, day_number),
        )
        if rows:
            fsr_day_id = str(rows[0]["fsr_day_id"])
    else:
        day_number = _next_day_number(ims_id)

    lines = _validate_lines(
        body.get("lines") or [],
        planned,
        require_filled=project_complete,
    )
    discrepancies = _validate_discrepancies(
        body.get("discrepancies") or [], planned_ids
    )

    who = _user_label(user)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    is_complete = 1 if project_complete else 0

    params_common = [
        work_date,
        is_complete,
        1 if project_complete else 0,
        time_in,
        time_out,
        _s(body.get("hardware_issues")) or None,
        _hours(body.get("hardware_hours")) if _s(body.get("hardware_issues")) else None,
        _s(body.get("software_issues")) or None,
        _hours(body.get("software_hours")) if _s(body.get("software_issues")) else None,
        _s(body.get("operations_prep_issues")) or None,
        _hours(body.get("operations_prep_hours"))
        if _s(body.get("operations_prep_issues"))
        else None,
        _s(body.get("casino_delay_issues")) or None,
        _hours(body.get("casino_delay_hours"))
        if _s(body.get("casino_delay_issues"))
        else None,
        _s(body.get("project_issues")) or None,
        _hours(body.get("project_issue_hours")) if _s(body.get("project_issues")) else None,
        _s(body.get("comments")) or None,
        1 if software_return else 0,
        software_return_note,
        now,
        who,
        now,
    ]

    if fsr_day_id:
        _execute(
            """
            UPDATE projects.fsr_day SET
                work_date = %s,
                is_complete = %s,
                project_complete = %s,
                time_in = %s,
                time_out = %s,
                hardware_issues = %s,
                hardware_hours = %s,
                software_issues = %s,
                software_hours = %s,
                operations_prep_issues = %s,
                operations_prep_hours = %s,
                casino_delay_issues = %s,
                casino_delay_hours = %s,
                project_issues = %s,
                project_issue_hours = %s,
                comments = %s,
                software_return = %s,
                software_return_note = %s,
                submitted_at = %s,
                submitted_by = %s,
                updated_at = %s
            WHERE fsr_day_id = %s
            """,
            tuple(params_common + [fsr_day_id]),
        )
        _execute(
            "DELETE FROM projects.fsr_day_line WHERE fsr_day_id = %s",
            (fsr_day_id,),
        )
        _execute(
            "DELETE FROM projects.fsr_discrepancy WHERE fsr_day_id = %s",
            (fsr_day_id,),
        )
    else:
        _execute(
            """
            INSERT INTO projects.fsr_day (
                ims_id, day_number, work_date, is_complete, project_complete,
                time_in, time_out,
                hardware_issues, hardware_hours,
                software_issues, software_hours,
                operations_prep_issues, operations_prep_hours,
                casino_delay_issues, casino_delay_hours,
                project_issues, project_issue_hours,
                comments, software_return, software_return_note,
                submitted_at, submitted_by, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s,
                %s, %s,
                %s, %s,
                %s, %s,
                %s, %s,
                %s, %s,
                %s, %s, %s,
                %s, %s, %s
            )
            """,
            tuple([ims_id, day_number] + params_common),
        )
        rows = _query(
            """
            SELECT CAST(fsr_day_id AS nvarchar(36)) AS fsr_day_id
            FROM projects.fsr_day
            WHERE ims_id = %s AND day_number = %s
            """,
            (ims_id, day_number),
        )
        fsr_day_id = str(rows[0]["fsr_day_id"])

    for ln in lines:
        _execute(
            """
            INSERT INTO projects.fsr_day_line (
                fsr_day_id, project_detail_id, zone, bank, location, asset_no
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                fsr_day_id,
                ln["project_detail_id"],
                ln["zone"],
                ln["bank"],
                ln["location"],
                ln["asset_no"],
            ),
        )

    for d in discrepancies:
        _execute(
            """
            INSERT INTO projects.fsr_discrepancy (
                fsr_day_id, project_detail_id, related_detail_id,
                change_type, before_json, after_json, note, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                fsr_day_id,
                d["project_detail_id"],
                d["related_detail_id"],
                d["change_type"],
                json.dumps(d["before"]) if d["before"] is not None else None,
                json.dumps(d["after"]) if d["after"] is not None else None,
                d["note"],
                who,
            ),
        )

    return get_walkthrough(ims_id) | {
        "ok": True,
        "submitted_fsr_day_id": fsr_day_id,
        "project_complete": project_complete,
    }
