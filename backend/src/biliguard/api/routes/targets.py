"""
监控目标API - 整合所有项目的监控功能
"""

import logging
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from biliguard.database.connection import get_db
from biliguard.models.target import MonitorTarget, TargetStatus
from biliguard.sdk.client import BiliClient

router = APIRouter(prefix="/targets", tags=["监控目标"])
logger = logging.getLogger(__name__)


class TargetCreate(BaseModel):
    """创建目标请求体"""
    uid: str
    name: str = ""
    monitor_video: bool = True
    monitor_dynamic: bool = True
    monitor_live: bool = False

    class Config:
        json_schema_extra = {
            "example": {
                "uid": "123456",
                "name": "测试用户",
                "monitor_video": True,
                "monitor_dynamic": True,
                "monitor_live": False
            }
        }


async def _fetch_user_name(uid: str) -> str:
    """
    通过B站API查询用户昵称，无需登录Cookie。
    先尝试 card 接口，失败则降级到 space/wbi 接口。
    返回空字符串表示查询失败。
    """
    try:
        async with BiliClient() as client:
            try:
                card_info = await client.get_user_card(int(uid))
                name = card_info.get("name", "")
                if name:
                    logger.info(f"card接口获取用户名称: {uid} -> {name}")
                    return name
            except Exception as e:
                logger.warning(f"card接口失败 uid={uid}: {e}")

            try:
                space_info = await client.get_user_space_info(int(uid))
                name = space_info.get("name", "")
                if name:
                    logger.info(f"space接口获取用户名称: {uid} -> {name}")
                    return name
            except Exception as e:
                logger.warning(f"space接口失败 uid={uid}: {e}")
    except Exception as e:
        logger.error(f"查询用户名称失败 uid={uid}: {e}")

    return ""


@router.get("")
async def list_targets(
    status: TargetStatus | None = None,
    db: AsyncSession = Depends(get_db)
):
    """获取监控目标列表"""
    query = select(MonitorTarget)
    if status:
        query = query.where(MonitorTarget.status == status)

    result = await db.execute(query.order_by(MonitorTarget.created_at.desc()))
    targets = result.scalars().all()

    return {
        "total": len(targets),
        "items": [t.to_dict() for t in targets]
    }


@router.get("/lookup-user")
async def lookup_user(uid: str):
    """通过UID查询B站用户昵称，供黑名单等页面在添加前预查用户信息"""
    if not uid or not uid.strip() or not uid.strip().isdigit():
        raise HTTPException(status_code=400, detail="UID必须是纯数字")

    name = await _fetch_user_name(uid.strip())
    if not name:
        raise HTTPException(status_code=404, detail="未能获取到该用户信息，请手动填写昵称")

    return {"uid": uid.strip(), "name": name}


@router.post("")
async def add_target(
    data: TargetCreate,
    db: AsyncSession = Depends(get_db)
):
    """添加监控目标"""
    if not data.uid or not data.uid.strip():
        raise HTTPException(status_code=400, detail="UID不能为空")

    uid = data.uid.strip()
    if not uid.isdigit():
        raise HTTPException(status_code=400, detail="UID必须是纯数字")

    result = await db.execute(select(MonitorTarget).where(MonitorTarget.uid == uid))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="目标已存在")

    user_name = data.name.strip() if data.name else ""
    if not user_name:
        user_name = await _fetch_user_name(uid) or f"用户{uid}"

    target = MonitorTarget(
        uid=uid,
        name=user_name,
        monitor_video=data.monitor_video,
        monitor_dynamic=data.monitor_dynamic,
        monitor_live=data.monitor_live
    )

    db.add(target)
    await db.commit()
    await db.refresh(target)

    return target.to_dict()


@router.delete("/{target_id}")
async def delete_target(
    target_id: str,
    db: AsyncSession = Depends(get_db)
):
    """删除监控目标"""
    result = await db.execute(select(MonitorTarget).where(MonitorTarget.id == target_id))
    target = result.scalar_one_or_none()

    if not target:
        raise HTTPException(status_code=404, detail="目标不存在")

    await db.delete(target)
    await db.commit()

    return {"message": "目标已删除"}


@router.post("/{target_id}/toggle")
async def toggle_target(
    target_id: str,
    db: AsyncSession = Depends(get_db)
):
    """切换监控状态"""
    result = await db.execute(select(MonitorTarget).where(MonitorTarget.id == target_id))
    target = result.scalar_one_or_none()

    if not target:
        raise HTTPException(status_code=404, detail="目标不存在")

    target.status = (
        TargetStatus.PAUSED
        if target.status == TargetStatus.ACTIVE
        else TargetStatus.ACTIVE
    )
    await db.commit()

    return {"status": target.status}
