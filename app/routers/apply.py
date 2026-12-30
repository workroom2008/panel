"""HB custom routes: public application/portal pages + admin review APIs.

Admin endpoints reuse the existing RBAC resource "users" (read for lists,
create for approve, update for reject/portal edits) so no new permission
resource has to be seeded into roles.
"""

from datetime import datetime as dt

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.db import AsyncSession, get_db
from app.models.admin import AdminDetails
from app.operation import OperatorType
from app.operation.apply import ApplyOperation, request_origin
from app.templates import render_template
from app.utils import responses

from .authentication import require_permission

apply_operator = ApplyOperation(operator_type=OperatorType.API)
router = APIRouter(tags=["Apply"])


class ApplySubmit(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    contact: str = Field(default="", max_length=256)
    note: str = Field(default="", max_length=1000)
    captcha_id: str
    captcha_answer: str


class DeviceCreate(BaseModel):
    label: str = Field(default="", max_length=64)


class ApprovePayload(BaseModel):
    # 0 = unlimited devices / never expires; omitted = defaults (3 / 30 days).
    device_limit: int | None = Field(default=None, ge=0, le=100)
    expire_days: int | None = Field(default=None, ge=0, le=3650)
    # Per-person traffic cap in GB shared across devices; omitted = default
    # (HB_PORTAL_DATA_LIMIT_GB, 100), 0 = unlimited.
    data_limit_gb: float | None = Field(default=None, ge=0, le=1_000_000)


class PortalUserUpdate(BaseModel):
    device_limit: int | None = Field(default=None, ge=0, le=100)
    expire: dt | None = None
    data_limit: int | None = Field(default=None, ge=0)
    status: str | None = None


# ---------- public pages ----------
@router.get("/apply", response_class=HTMLResponse, include_in_schema=False)
async def apply_page():
    return render_template("apply/index.html")


@router.get("/portal/{token}", response_class=HTMLResponse, include_in_schema=False)
async def portal_page(token: str):
    return render_template("apply/portal.html", {"token": token})


# ---------- public APIs ----------
@router.get("/api/apply/captcha")
async def apply_captcha():
    return apply_operator.new_captcha()


@router.post("/api/apply", status_code=201)
async def submit_application(payload: ApplySubmit, request: Request, db: AsyncSession = Depends(get_db)):
    return await apply_operator.submit_application(db, payload, request)


@router.get("/api/apply/{query_code}")
async def query_application(query_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await apply_operator.query_application(db, query_code, request_origin(request))


@router.get("/api/portal/{token}")
async def portal_view(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await apply_operator.portal_view(db, token, request_origin(request))


@router.post("/api/portal/{token}/devices", status_code=201)
async def portal_add_device(
    token: str, payload: DeviceCreate, request: Request, db: AsyncSession = Depends(get_db)
):
    return await apply_operator.portal_add_device(db, token, payload.label, request_origin(request))


@router.delete("/api/portal/{token}/devices/{slot_id}")
async def portal_delete_device(token: str, slot_id: int, db: AsyncSession = Depends(get_db)):
    return await apply_operator.portal_delete_device(db, token, slot_id)


# ---------- admin APIs ----------
@router.get("/api/applications", responses={401: responses._401})
async def list_applications(
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "read")),
):
    return await apply_operator.list_applications(db, status)


@router.post("/api/applications/{application_id}/approve", responses={401: responses._401})
async def approve_application(
    application_id: int,
    request: Request,
    payload: ApprovePayload | None = None,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "create")),
):
    return await apply_operator.approve_application(db, application_id, payload, admin, request_origin(request))


@router.post("/api/applications/{application_id}/reject", responses={401: responses._401})
async def reject_application(
    application_id: int,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await apply_operator.reject_application(db, application_id, admin)


@router.get("/api/portal-users", responses={401: responses._401})
async def list_portal_users(
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "read")),
):
    return await apply_operator.list_portal_users(db, request_origin(request))


@router.put("/api/portal-users/{portal_user_id}", responses={401: responses._401})
async def update_portal_user(
    portal_user_id: int,
    payload: PortalUserUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await apply_operator.update_portal_user(db, portal_user_id, payload, request_origin(request))


@router.delete("/api/portal-users/{portal_user_id}/devices/{slot_id}", responses={401: responses._401})
async def delete_device(
    portal_user_id: int,
    slot_id: int,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "delete")),
):
    return await apply_operator.delete_device(db, portal_user_id, slot_id)


@router.delete("/api/portal-users/{portal_user_id}", responses={401: responses._401})
async def delete_portal_user(
    portal_user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "delete")),
):
    return await apply_operator.delete_portal_user(db, portal_user_id)


@router.post("/api/portal-users/{portal_user_id}/devices/{slot_id}/disable", responses={401: responses._401})
async def disable_device(
    portal_user_id: int,
    slot_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await apply_operator.set_slot_disabled(db, portal_user_id, slot_id, True, request_origin(request))


@router.post("/api/portal-users/{portal_user_id}/devices/{slot_id}/enable", responses={401: responses._401})
async def enable_device(
    portal_user_id: int,
    slot_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await apply_operator.set_slot_disabled(db, portal_user_id, slot_id, False, request_origin(request))
