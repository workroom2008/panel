"""HB custom routes: frps tunnel management (admin only)."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.db import AsyncSession, get_db
from app.models.admin import AdminDetails
from app.operation import frp as frp_operation
from app.utils import responses

from .authentication import require_permission

router = APIRouter(tags=["Frp"])


class MappingCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    proxy_type: str = "tcp"
    local_ip: str = "127.0.0.1"
    local_port: int = Field(ge=1, le=65535)
    remote_port: int = Field(ge=1, le=65535)
    domain: str = Field(default="", max_length=256)
    note: str = Field(default="", max_length=512)


class MappingUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    proxy_type: str | None = None
    local_ip: str | None = None
    local_port: int | None = Field(default=None, ge=1, le=65535)
    remote_port: int | None = Field(default=None, ge=1, le=65535)
    domain: str | None = Field(default=None, max_length=256)
    note: str | None = Field(default=None, max_length=512)


class PortRange(BaseModel):
    start: int = Field(ge=1, le=65535)
    end: int = Field(ge=1, le=65535)


class AllowPortsPayload(BaseModel):
    allow_ports: list[PortRange] = Field(min_length=1, max_length=50)


class KickPayload(BaseModel):
    kind: str
    remote_port: int | None = Field(default=None, ge=1, le=65535)
    ip: str | None = None


@router.get("/api/frp/overview", responses={401: responses._401})
async def frp_overview(
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "read")),
):
    return await frp_operation.overview(db)


@router.post("/api/frp/mappings", status_code=201, responses={401: responses._401})
async def frp_create_mapping(
    payload: MappingCreate,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "create")),
):
    return await frp_operation.create_mapping(db, payload)


@router.post("/api/frp/mappings/register", status_code=201, responses={401: responses._401})
async def frp_register_mapping(
    payload: MappingCreate,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "create")),
):
    return await frp_operation.register_existing_mapping(db, payload)


@router.put("/api/frp/mappings/{mapping_id}", responses={401: responses._401})
async def frp_update_mapping(
    mapping_id: int,
    payload: MappingUpdate,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await frp_operation.update_mapping(db, mapping_id, payload)


@router.delete("/api/frp/mappings/{mapping_id}", responses={401: responses._401})
async def frp_delete_mapping(
    mapping_id: int,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("users", "delete")),
):
    return await frp_operation.delete_mapping(db, mapping_id)


@router.put("/api/frp/allow-ports", responses={401: responses._401})
async def frp_set_allow_ports(
    payload: AllowPortsPayload,
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await frp_operation.set_allow_ports(payload)


@router.post("/api/frp/kick", responses={401: responses._401})
async def frp_kick(
    payload: KickPayload,
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await frp_operation.kick(payload)


@router.post("/api/frp/clear-offline", responses={401: responses._401})
async def frp_clear_offline(
    admin: AdminDetails = Depends(require_permission("users", "update")),
):
    return await frp_operation.clear_offline()
