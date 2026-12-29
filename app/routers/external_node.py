"""HB custom routes: external node management (admin only).

External nodes are third-party proxies merged into every subscription
(Clash + links). Config is a Clash proxy dict; credentials stay in DB.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db import AsyncSession, get_db
from app.db.models import ExternalNode
from app.models.admin import AdminDetails
from app.subscription.config_cache import clear_sub_config_cache

from .authentication import require_permission

router = APIRouter(tags=["ExternalNode"])


class ExternalNodeBody(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    config: dict = Field(default_factory=dict)
    enabled: int = 1
    sort: int = 0


def _dump(node: ExternalNode) -> dict:
    return {
        "id": node.id,
        "name": node.name,
        "config": node.config,
        "enabled": node.enabled,
        "sort": node.sort,
    }


@router.get("/api/external-nodes")
async def list_external_nodes(
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("nodes", "read")),
):
    rows = (await db.execute(select(ExternalNode).order_by(ExternalNode.sort, ExternalNode.id))).scalars().all()
    return [_dump(r) for r in rows]


@router.post("/api/external-nodes", status_code=201)
async def create_external_node(
    body: ExternalNodeBody,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("nodes", "create")),
):
    node = ExternalNode(name=body.name, config=body.config, enabled=body.enabled, sort=body.sort)
    db.add(node)
    await db.commit()
    await db.refresh(node)
    clear_sub_config_cache()
    return _dump(node)


@router.put("/api/external-nodes/{node_id}")
async def update_external_node(
    node_id: int,
    body: ExternalNodeBody,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("nodes", "update")),
):
    node = await db.get(ExternalNode, node_id)
    if not node:
        raise HTTPException(404, "external node not found")
    node.name, node.config, node.enabled, node.sort = body.name, body.config, body.enabled, body.sort
    await db.commit()
    clear_sub_config_cache()
    return _dump(node)


@router.delete("/api/external-nodes/{node_id}")
async def delete_external_node(
    node_id: int,
    db: AsyncSession = Depends(get_db),
    admin: AdminDetails = Depends(require_permission("nodes", "delete")),
):
    node = await db.get(ExternalNode, node_id)
    if not node:
        raise HTTPException(404, "external node not found")
    await db.delete(node)
    await db.commit()
    clear_sub_config_cache()
    return {"ok": True}
