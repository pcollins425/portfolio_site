from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import auth_service
from app import settings as app_settings
from app import view_as
from app.routers import account_guide, admin_employees, analyst, assistant, assets, auth, capacity_dashboard, commerce, commission_contract, container_logs, contracts, deal_calc, distribution_agreements, documents, emaint_demo, employees, expenses, field, field_dashboard, hubspot_webhook, mail_intake, market, master_revenue, media, page_chat, parts_bom, parts_catalog, parts_inventory, parts_shop_accounts, performance_intake, projects, projects_workbench, public_inquire, sales_goals, slot_master, software_vault, theme_hub, theme_software_queue, truck_inventory, view_as as view_as_router, warehouse_inventory, work_orders
from app.routers.v1 import health as v1_health

app_settings.load_local_env()

import logging
import os

_log = logging.getLogger("app.startup")
_media_mode = (os.environ.get("NAS_MEDIA_MODE") or "").replace("\r", "").strip() or "filesystem"
_log.info("NAS_MEDIA_MODE=%s", _media_mode)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    paths = sorted(
        {getattr(r, "path", "") for r in app.routes if "analyst" in getattr(r, "path", "")}
    )
    _log.info("analyst routes: %s", paths)
    yield
    from app import mssql

    mssql.close_pools()


app = FastAPI(title="Portfolio API (live)", version="0.1.0", lifespan=_lifespan)


@app.middleware("http")
async def dev_view_readonly(request: Request, call_next):
    detail = view_as.reject_write(request.method, request.headers.get(view_as.HEADER))
    if detail:
        return JSONResponse(status_code=403, content={"detail": detail})
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=auth_service.frontend_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(account_guide.router)
app.include_router(master_revenue.router)
app.include_router(market.router)
app.include_router(analyst.router)
app.include_router(commission_contract.router)
app.include_router(theme_software_queue.router)
app.include_router(field.router)
app.include_router(auth.router)
app.include_router(view_as_router.router)
app.include_router(employees.router)
app.include_router(admin_employees.router)
app.include_router(emaint_demo.router)
app.include_router(warehouse_inventory.router)
app.include_router(contracts.router)
app.include_router(commerce.casinos_router)
app.include_router(commerce.vendors_router)
app.include_router(distribution_agreements.router)
app.include_router(commerce.deals_router)
app.include_router(sales_goals.router)
app.include_router(deal_calc.router)
app.include_router(hubspot_webhook.router)
app.include_router(assets.router)
app.include_router(media.router)
app.include_router(documents.router)
app.include_router(slot_master.router)
app.include_router(software_vault.router)
app.include_router(parts_inventory.router)
app.include_router(truck_inventory.router)
app.include_router(parts_catalog.router)
app.include_router(parts_bom.router)
app.include_router(parts_shop_accounts.router)
app.include_router(projects.router)
app.include_router(field_dashboard.router)
app.include_router(capacity_dashboard.router)
app.include_router(work_orders.router)
app.include_router(projects_workbench.router)
app.include_router(theme_hub.router)
app.include_router(theme_software_queue.router)
app.include_router(performance_intake.router)
app.include_router(mail_intake.router)
app.include_router(expenses.router)
app.include_router(assistant.router)
app.include_router(container_logs.router)
app.include_router(page_chat.router)
app.include_router(public_inquire.router)
app.include_router(v1_health.router, prefix="/api/v1", tags=["v1"])
app.include_router(v1_health.router, prefix="/v1", tags=["v1"])


@app.get("/health")
def health_probe():
    """Lightweight probe; full DB status lives at GET /api/health."""
    return {"ok": True, "environment": "live"}
