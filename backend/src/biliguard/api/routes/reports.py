"""
举报记录API
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from biliguard.database.connection import get_db
from biliguard.models.report import ReportRecord

router = APIRouter(prefix="/reports", tags=["举报记录"])


@router.get("")
async def list_reports(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    success: Optional[bool] = None,
    db: AsyncSession = Depends(get_db)
):
    """获取举报记录列表"""
    # 构建查询
    query = select(ReportRecord).order_by(ReportRecord.created_at.desc())
    
    if success is not None:
        query = query.where(ReportRecord.success == success)
    
    # 获取总数
    count_result = await db.execute(
        select(func.count()).select_from(ReportRecord)
    )
    total = count_result.scalar()
    
    # 分页
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)
    
    result = await db.execute(query)
    reports = result.scalars().all()
    
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [r.to_dict() for r in reports]
    }


@router.get("/stats")
async def get_report_stats(db: AsyncSession = Depends(get_db)):
    """获取举报统计"""
    # 总举报数
    total_result = await db.execute(
        select(func.count()).select_from(ReportRecord)
    )
    total = total_result.scalar()
    
    # 成功数
    success_result = await db.execute(
        select(func.count()).select_from(ReportRecord)
        .where(ReportRecord.success == True)
    )
    success_count = success_result.scalar() or 0
    
    # 今日举报数
    from datetime import datetime, timedelta
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today_result = await db.execute(
        select(func.count()).select_from(ReportRecord)
        .where(ReportRecord.created_at >= today)
    )
    today_count = today_result.scalar()
    
    return {
        "total": total,
        "success": success_count,
        "failed": (total or 0) - (success_count or 0),
        "today": today_count,
        "success_rate": round(success_count / total * 100, 2) if total else 0
    }


@router.delete("/{report_id}")
async def delete_report(report_id: str, db: AsyncSession = Depends(get_db)):
    """删除举报记录"""
    result = await db.execute(
        select(ReportRecord).where(ReportRecord.id == report_id)
    )
    report = result.scalar_one_or_none()
    
    if not report:
        raise HTTPException(status_code=404, detail="举报记录不存在")
    
    await db.delete(report)
    await db.commit()
    
    return {"message": "删除成功"}
