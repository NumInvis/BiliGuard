"""
关键词管理API
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

from biliguard.database.connection import get_db
from biliguard.models.keyword import Keyword, KeywordCategory

router = APIRouter(prefix="/keywords", tags=["关键词管理"])


class KeywordCreate(BaseModel):
    """创建关键词请求"""
    text: str
    category: str = "other"
    is_regex: bool = False
    is_case_sensitive: bool = False
    description: str = ""
    priority: int = 1


class KeywordUpdate(BaseModel):
    """更新关键词请求"""
    category: Optional[str] = None
    is_regex: Optional[bool] = None
    is_case_sensitive: Optional[bool] = None
    description: Optional[str] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None


@router.get("")
async def list_keywords(db: AsyncSession = Depends(get_db)):
    """获取关键词列表"""
    result = await db.execute(
        select(Keyword).order_by(Keyword.priority.desc(), Keyword.created_at.desc())
    )
    keywords = result.scalars().all()
    return {
        "total": len(keywords),
        "items": [k.to_dict() for k in keywords]
    }


@router.post("")
async def add_keyword(data: KeywordCreate, db: AsyncSession = Depends(get_db)):
    """添加关键词"""
    if not data.text or not data.text.strip():
        raise HTTPException(status_code=400, detail="关键词不能为空")

    text = data.text.strip()

    # 检查是否已存在
    result = await db.execute(select(Keyword).where(Keyword.text == text))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"关键词 '{text}' 已存在")

    keyword = Keyword(
        text=text,
        category=data.category or KeywordCategory.OTHER,
        is_regex=data.is_regex,
        is_case_sensitive=data.is_case_sensitive,
        description=data.description or "",
        priority=data.priority or 1,
    )
    db.add(keyword)
    await db.commit()
    await db.refresh(keyword)

    return keyword.to_dict()


@router.put("/{keyword_id}")
async def update_keyword(
    keyword_id: str,
    data: KeywordUpdate,
    db: AsyncSession = Depends(get_db)
):
    """更新关键词（部分更新）"""
    result = await db.execute(select(Keyword).where(Keyword.id == keyword_id))
    keyword = result.scalar_one_or_none()
    if not keyword:
        raise HTTPException(status_code=404, detail="关键词不存在")

    if data.category is not None:
        keyword.category = data.category
    if data.is_regex is not None:
        keyword.is_regex = data.is_regex
    if data.is_case_sensitive is not None:
        keyword.is_case_sensitive = data.is_case_sensitive
    if data.description is not None:
        keyword.description = data.description
    if data.priority is not None:
        keyword.priority = data.priority
    if data.is_active is not None:
        keyword.is_active = data.is_active

    await db.commit()
    await db.refresh(keyword)
    return keyword.to_dict()


@router.post("/{keyword_id}/toggle")
async def toggle_keyword(keyword_id: str, db: AsyncSession = Depends(get_db)):
    """切换关键词启用状态"""
    result = await db.execute(select(Keyword).where(Keyword.id == keyword_id))
    keyword = result.scalar_one_or_none()
    if not keyword:
        raise HTTPException(status_code=404, detail="关键词不存在")

    keyword.is_active = not keyword.is_active
    await db.commit()
    await db.refresh(keyword)
    return keyword.to_dict()


@router.delete("/{keyword_id}")
async def delete_keyword(keyword_id: str, db: AsyncSession = Depends(get_db)):
    """删除关键词"""
    result = await db.execute(select(Keyword).where(Keyword.id == keyword_id))
    keyword = result.scalar_one_or_none()
    if not keyword:
        raise HTTPException(status_code=404, detail="关键词不存在")

    await db.delete(keyword)
    await db.commit()
    return {"message": "删除成功"}
