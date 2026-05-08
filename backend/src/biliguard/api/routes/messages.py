"""
消息管理API — 完整的评论/动态内容管理与举报中心

举报产品逻辑（已重构为队列模式）：
1. 监控服务抓取内容，命中关键词/黑名单时保存并标记 matched 状态
2. 管理员在消息列表审核，对命中内容决定是否举报：
   - 单条举报（选择举报理由）→ 加入举报队列
   - 批量举报（勾选 + 统一举报理由）→ 批量加入举报队列
   - 忽略（标记为 ignored，不再举报）
3. 举报队列后台异步消费：账号轮流、有最小间隔、安全举报
"""

import logging
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, func, or_, asc, desc
from sqlalchemy.ext.asyncio import AsyncSession

from biliguard.database.connection import get_db
from biliguard.models.message import Message, MessageStatus
from biliguard.models.report import ReportRecord
from biliguard.core.config import settings
from biliguard.sdk.client import BiliClient, CookieManager
from biliguard.services.account_pool import account_pool
from biliguard.services.report_queue import report_queue, ReportTask

router = APIRouter(prefix="/messages", tags=["消息管理"])
logger = logging.getLogger(__name__)


# ==================== 举报理由字典（供前端展示） ====================
REPORT_REASONS = [
    {"code": 2,     "text": "违法违禁",         "category": "illegal"},
    {"code": 3,     "text": "色情低俗",          "category": "porn"},
    {"code": 5,     "text": "赌博诈骗",          "category": "gambling"},
    {"code": 6,     "text": "血腥暴力",          "category": "violence"},
    {"code": 7,     "text": "人身攻击",          "category": "abuse"},
    {"code": 9,     "text": "引战",              "category": "war"},
    {"code": 10014, "text": "涉政谣言",          "category": "political"},
    {"code": 10015, "text": "涉社会事件谣言",    "category": "rumor"},
    {"code": 10017, "text": "虚假不实信息",      "category": "fake"},
    {"code": 10018, "text": "违规推广/广告",     "category": "spam"},
    {"code": 10020, "text": "危险行为",          "category": "dangerous"},
    {"code": 10021, "text": "观感不适",          "category": "uncomfortable"},
    {"code": 10022, "text": "其他",              "category": "other"},
]
REASON_CODE_MAP = {r["code"]: r["text"] for r in REPORT_REASONS}


class ReportRequest(BaseModel):
    """单条举报请求"""
    reason: int = 10022        # 举报理由代码，默认"其他"
    note: Optional[str] = ""  # 附加说明（目前B站API不一定支持，仅记录）


class BatchReportRequest(BaseModel):
    """批量举报请求"""
    message_ids: List[str]
    reason: int = 10022


class IgnoreRequest(BaseModel):
    """忽略请求"""
    message_ids: List[str]


# ==================== 查询接口 ====================

@router.get("/reasons")
async def get_report_reasons():
    """获取所有可用的举报理由列表（供前端下拉选择）"""
    return {"items": REPORT_REASONS}


@router.get("/stats")
async def get_message_stats(db: AsyncSession = Depends(get_db)):
    """获取消息统计数据（一次请求获取所有状态数量）"""
    # 总数
    total_r = await db.execute(select(func.count()).select_from(Message))
    total = total_r.scalar() or 0
    
    # 按状态分组
    status_r = await db.execute(
        select(Message.status, func.count()).group_by(Message.status)
    )
    status_counts = {row[0]: row[1] for row in status_r.all()}
    
    # is_matched
    matched_r = await db.execute(
        select(func.count()).select_from(Message).where(Message.is_matched == True)
    )
    matched = matched_r.scalar() or 0
    
    # is_blacklisted
    blacklisted_r = await db.execute(
        select(func.count()).select_from(Message).where(Message.is_blacklisted == True)
    )
    blacklisted = blacklisted_r.scalar() or 0
    
    return {
        "total": total,
        "pending": status_counts.get("pending", 0),
        "matched": matched,           # is_matched=True 的数量
        "blacklisted": blacklisted,   # is_blacklisted=True 的数量
        "reported": status_counts.get("reported", 0),
        "ignored": status_counts.get("ignored", 0),
    }


@router.post("/rescan")
async def rescan_messages(db: AsyncSession = Depends(get_db)):
    """重新扫描所有pending消息，用当前关键词/黑名单重新匹配
    
    使用场景：
    - 新增了关键词，需要对历史消息重新检查
    - 修改了关键词配置（如开启正则模式）
    """
    import re as re_module
    from biliguard.models.keyword import Keyword
    from biliguard.models.blacklist import Blacklist
    
    # 加载当前关键词和黑名单
    kw_result = await db.execute(select(Keyword).where(Keyword.is_active == True))
    keywords = kw_result.scalars().all()
    
    bl_result = await db.execute(select(Blacklist))
    blacklist_map = {bl.uid: bl for bl in bl_result.scalars().all()}
    
    # 获取所有 pending 消息（分批处理，每批200条，循环直到处理完）
    BATCH_SIZE = 200
    offset = 0
    total_scanned = 0
    updated = 0

    while True:
        result = await db.execute(
            select(Message)
            .where(Message.status == MessageStatus.PENDING)
            .offset(offset)
            .limit(BATCH_SIZE)
        )
        messages = result.scalars().all()
        if not messages:
            break

        for message in messages:
            if not message.content:
                continue
            
            # 黑名单检查
            is_blacklisted = message.author_uid in blacklist_map
            
            # 关键词匹配
            matched_texts = []
            for kw in keywords:
                try:
                    if kw.is_regex:
                        flags = 0 if kw.is_case_sensitive else re_module.IGNORECASE
                        if re_module.search(kw.text, message.content, flags=flags):
                            matched_texts.append(kw.text)
                    else:
                        if kw.is_case_sensitive:
                            if kw.text in message.content:
                                matched_texts.append(kw.text)
                        else:
                            if kw.text.lower() in message.content.lower():
                                matched_texts.append(kw.text)
                except Exception:
                    pass
            
            is_matched = len(matched_texts) > 0
            
            if is_matched or is_blacklisted:
                message.is_matched = is_matched
                message.is_blacklisted = is_blacklisted
                message.matched_keywords = ",".join(matched_texts) if matched_texts else None
                message.status = MessageStatus.MATCHED
                updated += 1

        total_scanned += len(messages)
        await db.commit()
        offset += BATCH_SIZE

        # 如果本批不满，说明已处理完毕
        if len(messages) < BATCH_SIZE:
            break
    
    return {
        "success": True,
        "total_scanned": total_scanned,
        "newly_matched": updated,
        "message": f"扫描完成：共扫描 {total_scanned} 条，新命中 {updated} 条"
    }


@router.get("")
async def list_messages(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    matched_only: bool = False,
    blacklisted_only: bool = False,
    status: Optional[str] = None,   # pending/matched/reported/ignored
    keyword: Optional[str] = None,
    source: Optional[str] = None,   # video_comment/dynamic/dynamic_comment/live_danmaku/video_danmaku
    sort_by: Optional[str] = None,  # author_name/status/source/posted_at
    sort_order: Optional[str] = "desc",  # asc/desc
    db: AsyncSession = Depends(get_db)
):
    """获取消息列表（支持分页+多维度筛选+排序）"""
    # 排序字段映射
    _sort_col_map = {
        "author_name": Message.author_name,
        "status":      Message.status,
        "source":      Message.source,
        "posted_at":   Message.posted_at,
        "created_at":  Message.created_at,
    }
    if sort_by and sort_by not in _sort_col_map:
        raise HTTPException(status_code=400, detail=f"不支持的排序字段: {sort_by}，可选: {list(_sort_col_map.keys())}")
    sort_col = _sort_col_map.get(sort_by, Message.created_at)
    if sort_order not in ("asc", "desc"):
        raise HTTPException(status_code=400, detail="sort_order 只能为 asc 或 desc")
    order_fn = asc if sort_order == "asc" else desc
    
    # keyword 长度限制
    if keyword and len(keyword) > 200:
        raise HTTPException(status_code=400, detail="搜索关键词长度不能超过200个字符")
    
    query = select(Message).order_by(order_fn(sort_col))
    count_query = select(func.count()).select_from(Message)

    # 筛选条件
    filters = []
    if matched_only:
        filters.append(Message.is_matched == True)
    if blacklisted_only:
        filters.append(Message.is_blacklisted == True)
    if status:
        filters.append(Message.status == status)
    if source:
        filters.append(Message.source == source)
    if keyword:
        # 搜索评论内容 OR 命中关键词 OR 作者名
        filters.append(or_(
            Message.content.contains(keyword),
            Message.matched_keywords.contains(keyword),
            Message.author_name.contains(keyword),
        ))

    for f in filters:
        query = query.where(f)
        count_query = count_query.where(f)

    # 总数
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # 分页
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)
    result = await db.execute(query)
    messages = result.scalars().all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [m.to_dict() for m in messages]
    }
@router.get("/queue/stats")
async def get_queue_stats():
    """获取举报队列状态"""
    return {
        "success": True,
        "queue": report_queue.get_stats(),
    }


# ==================== 单条操作 ====================

@router.post("/{message_id}/report")
async def report_message(
    message_id: str,
    req: ReportRequest,
    db: AsyncSession = Depends(get_db)
):
    """手动举报单条消息（加入举报队列，后台轮流账号安全举报）"""
    result = await db.execute(select(Message).where(Message.id == message_id))
    message = result.scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail="消息不存在")

    if message.status == MessageStatus.IGNORED:
        raise HTTPException(status_code=400, detail="该消息已被忽略，如需举报请先取消忽略")

    if message.status == MessageStatus.REPORTED:
        raise HTTPException(status_code=400, detail="该消息已举报过")

    reason_text = REASON_CODE_MAP.get(req.reason, "其他")

    # 加入举报队列
    task = ReportTask(
        task_id=str(uuid.uuid4()),
        message_id=message.id,
        source=str(message.source.value) if hasattr(message.source, 'value') else str(message.source),
        source_id=message.source_id or "",
        rpid=message.rpid or "",
        author_uid=message.author_uid or "",
        author_name=message.author_name or "",
        content=message.content or "",
        reason=req.reason,
        reason_text=reason_text,
    )

    enqueued = await report_queue.enqueue(task)
    if not enqueued:
        raise HTTPException(status_code=503, detail="举报队列已满，请稍后再试")

    # 标记消息状态为 reporting（排队等待举报），避免用户重复提交
    # 实际举报成功后由队列消费者更新为 reported
    message.status = MessageStatus.REPORTING
    await db.commit()

    return {
        "success": True,
        "message": f"举报已加入队列（理由：{reason_text}），将由后台轮流账号安全举报",
        "queue_size": report_queue.queue_size(),
    }


@router.post("/{message_id}/ignore")
async def ignore_message(
    message_id: str,
    db: AsyncSession = Depends(get_db)
):
    """忽略单条消息（不再举报）"""
    result = await db.execute(select(Message).where(Message.id == message_id))
    message = result.scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail="消息不存在")
    message.status = MessageStatus.IGNORED
    await db.commit()
    return {"success": True, "message": "已忽略"}


@router.post("/{message_id}/unignore")
async def unignore_message(
    message_id: str,
    db: AsyncSession = Depends(get_db)
):
    """取消忽略，重新标记为待处理"""
    result = await db.execute(select(Message).where(Message.id == message_id))
    message = result.scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail="消息不存在")
    # 如果有命中或黑名单则标记为matched，否则pending
    if message.is_matched or message.is_blacklisted:
        message.status = MessageStatus.MATCHED
    else:
        message.status = MessageStatus.PENDING
    await db.commit()
    return {"success": True, "message": "已取消忽略"}


# ==================== 批量操作 ====================

@router.post("/batch/report")
async def batch_report(
    req: BatchReportRequest,
    db: AsyncSession = Depends(get_db)
):
    """批量举报（最多50条，加入举报队列，后台安全消费）"""
    if len(req.message_ids) > 50:
        raise HTTPException(status_code=400, detail="批量举报一次最多50条")

    reason_text = REASON_CODE_MAP.get(req.reason, "其他")

    results = {"enqueued": 0, "skipped": 0, "errors": []}

    for mid in req.message_ids:
        result = await db.execute(select(Message).where(Message.id == mid))
        message = result.scalar_one_or_none()
        if not message:
            results["skipped"] += 1
            continue
        if message.status == MessageStatus.IGNORED:
            results["skipped"] += 1
            continue
        if message.status == MessageStatus.REPORTED:
            results["skipped"] += 1
            continue

        task = ReportTask(
            task_id=str(uuid.uuid4()),
            message_id=message.id,
            source=str(message.source.value) if hasattr(message.source, 'value') else str(message.source),
            source_id=message.source_id or "",
            rpid=message.rpid or "",
            author_uid=message.author_uid or "",
            author_name=message.author_name or "",
            content=message.content or "",
            reason=req.reason,
            reason_text=reason_text,
        )
        enqueued = await report_queue.enqueue(task)
        if enqueued:
            message.status = MessageStatus.REPORTING
            results["enqueued"] += 1
        else:
            results["skipped"] += 1
            results["errors"].append(f"{mid}: 队列已满")

    return {
        "total": len(req.message_ids),
        "enqueued": results["enqueued"],
        "skipped": results["skipped"],
        "errors": results["errors"][:10],
        "message": (
            f"已加入举报队列：{results['enqueued']}条，跳过{results['skipped']}条。"
            f"后台将轮流账号安全举报，当前队列：{report_queue.queue_size()}条"
        ),
    }


@router.post("/batch/ignore")
async def batch_ignore(
    req: IgnoreRequest,
    db: AsyncSession = Depends(get_db)
):
    """批量忽略"""
    if len(req.message_ids) > 200:
        raise HTTPException(status_code=400, detail="批量忽略一次最多200条")

    count = 0
    for mid in req.message_ids:
        result = await db.execute(select(Message).where(Message.id == mid))
        message = result.scalar_one_or_none()
        if message:
            message.status = MessageStatus.IGNORED
            count += 1

    await db.commit()
    return {"success": True, "count": count, "message": f"已忽略 {count} 条消息"}


# ==================== 删除 ====================

@router.delete("/{message_id}")
async def delete_message(
    message_id: str,
    db: AsyncSession = Depends(get_db)
):
    """删除消息记录"""
    result = await db.execute(select(Message).where(Message.id == message_id))
    message = result.scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail="消息不存在")
    await db.delete(message)
    await db.commit()
    return {"success": True, "message": "删除成功"}

# ==================== 内部工具 ====================

def _get_reason_text(reason: int) -> str:
    return REASON_CODE_MAP.get(reason, "其他")
