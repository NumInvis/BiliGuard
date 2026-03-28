"""
黑名单管理API
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from biliguard.database.connection import get_db
from biliguard.models.blacklist import Blacklist

router = APIRouter(prefix="/blacklist", tags=["黑名单管理"])


class BlacklistCreate(BaseModel):
    """创建黑名单请求"""
    uid: str = Field(..., min_length=1, description="用户UID")
    name: str = Field(default="", description="用户名")
    reason: str = Field(default="", description="拉黑原因")
    evidence: str = Field(default="", description="证据链接")
    source: str = Field(default="manual", description="来源(manual/ai/monitor)")


class BlacklistUpdate(BaseModel):
    """更新黑名单请求（不修改uid）"""
    name: Optional[str] = Field(default=None, description="用户名")
    reason: Optional[str] = Field(default=None, description="拉黑原因")
    evidence: Optional[str] = Field(default=None, description="证据链接")


@router.get("")
async def list_blacklist(db: AsyncSession = Depends(get_db)):
    """获取黑名单列表"""
    result = await db.execute(
        select(Blacklist).order_by(Blacklist.created_at.desc())
    )
    blacklist = result.scalars().all()
    return {
        "total": len(blacklist),
        "items": [b.to_dict() for b in blacklist]
    }


@router.post("")
async def add_blacklist(data: BlacklistCreate, db: AsyncSession = Depends(get_db)):
    """添加黑名单"""
    if not data.uid or not data.uid.strip():
        raise HTTPException(status_code=400, detail="UID不能为空")

    uid = data.uid.strip()

    if not uid.isdigit():
        raise HTTPException(status_code=400, detail="UID必须是纯数字")

    result = await db.execute(select(Blacklist).where(Blacklist.uid == uid))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="该UID已在黑名单中")

    blacklist = Blacklist(
        uid=uid,
        name=data.name.strip() if data.name else "",
        reason=data.reason.strip() if data.reason else "",
        evidence=data.evidence.strip() if data.evidence else "",
        source=data.source or "manual",
    )
    db.add(blacklist)
    await db.commit()
    await db.refresh(blacklist)

    return blacklist.to_dict()


@router.put("/{blacklist_id}")
async def update_blacklist(
    blacklist_id: str,
    data: BlacklistUpdate,
    db: AsyncSession = Depends(get_db)
):
    """更新黑名单（原子操作，避免先删后加的数据丢失风险）"""
    result = await db.execute(select(Blacklist).where(Blacklist.id == blacklist_id))
    blacklist = result.scalar_one_or_none()

    if not blacklist:
        raise HTTPException(status_code=404, detail="黑名单不存在")

    if data.name is not None:
        blacklist.name = data.name.strip()
    if data.reason is not None:
        blacklist.reason = data.reason.strip()
    if data.evidence is not None:
        blacklist.evidence = data.evidence.strip()

    await db.commit()
    await db.refresh(blacklist)
    return blacklist.to_dict()


@router.delete("/{blacklist_id}")
async def delete_blacklist(blacklist_id: str, db: AsyncSession = Depends(get_db)):
    """删除黑名单"""
    result = await db.execute(select(Blacklist).where(Blacklist.id == blacklist_id))
    blacklist = result.scalar_one_or_none()

    if not blacklist:
        raise HTTPException(status_code=404, detail="黑名单不存在")

    await db.delete(blacklist)
    await db.commit()

    return {"message": "删除成功"}


@router.post("/from-message/{message_id}")
async def add_blacklist_from_message(
    message_id: str,
    db: AsyncSession = Depends(get_db)
):
    """
    从消息拉黑用户：将消息作者加入黑名单
    理由自动填写为消息内容，证据链接为消息来源
    """
    from biliguard.models.message import Message
    
    # 查找消息
    result = await db.execute(select(Message).where(Message.id == message_id))
    message = result.scalar_one_or_none()
    
    if not message:
        raise HTTPException(status_code=404, detail="消息不存在")
    
    # 检查是否已在黑名单
    result = await db.execute(select(Blacklist).where(Blacklist.uid == message.author_uid))
    existing = result.scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="该用户已在黑名单中")
    
    # 构建证据链接
    evidence = ""
    if message.source == "video_comment" and message.source_id:
        evidence = f"https://www.bilibili.com/video/av{message.source_id}"
        if message.rpid:
            evidence += f"/#reply{message.rpid}"
    elif message.source in ("dynamic", "dynamic_comment") and message.source_id:
        evidence = f"https://t.bilibili.com/{message.source_id}"
    elif message.source == "live_danmaku" and message.source_id:
        evidence = f"https://live.bilibili.com/{message.source_id}"
    elif message.source == "video_danmaku" and message.source_id:
        evidence = f"https://www.bilibili.com/video/av{message.source_id}"
    
    # 创建黑名单记录
    blacklist = Blacklist(
        uid=message.author_uid,
        name=message.author_name,
        reason=f"[{message.source}] {message.content[:100]}{'...' if len(message.content) > 100 else ''}",
        evidence=evidence,
        source="monitor"
    )
    
    db.add(blacklist)
    await db.commit()
    await db.refresh(blacklist)
    
    return blacklist.to_dict()
