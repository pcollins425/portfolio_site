"""Theme/Software validation queue API — gated by dgs_theme_software_queue."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app import theme_software_queue as q
from app.auth_deps import require_demo_user

router = APIRouter(prefix="/api/theme-software-queue", tags=["theme-software-queue"])


class ResolveBody(BaseModel):
    id: str = Field(min_length=1)
    action: str
    note: str
    chosen_theme_id: str | None = None
    chosen_software_id: str | None = None
    proposed_theme_name: str | None = None
    vendor_id: str | None = None


@router.get("/summary")
def theme_software_summary(
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    q.assert_read(user)
    return q.queue_summary()


@router.get("/vendors")
def theme_software_vendors(
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Manufacturer dropdown — names first, ids only as values."""
    q.assert_read(user)
    return q.list_vendors()


@router.get("/queue")
def theme_software_queue(
    status: str = Query("open"),
    kind: str = Query("all"),
    limit: int = Query(200, ge=1, le=500),
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    q.assert_read(user)
    return q.queue_list(status=status, kind=kind, limit=limit)


@router.post("/queue/sync")
def theme_software_sync(
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    """Pull Workbench temps + OPEN project theme hints into the queue."""
    q.assert_write(user)
    return q.sync_queue(user=user)


@router.post("/queue/resolve")
def theme_software_resolve(
    body: ResolveBody,
    user: Annotated[dict[str, Any] | None, Depends(require_demo_user)] = None,
):
    q.assert_write(user)
    saved = q.resolve_candidate(
        candidate_id=body.id,
        action=body.action,
        note=body.note,
        user=user,
        chosen_theme_id=body.chosen_theme_id,
        chosen_software_id=body.chosen_software_id,
        proposed_theme_name=body.proposed_theme_name,
        vendor_id=body.vendor_id,
    )
    return {"ok": True, **saved}
