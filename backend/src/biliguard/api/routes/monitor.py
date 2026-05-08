"""
监控控制API - 整合所有项目的监控控制功能
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from biliguard.database.connection import get_db
from biliguard.models.target import MonitorTarget, TargetStatus
from biliguard.models.account import BiliAccount, AccountStatus
from biliguard.models.message import Message
from biliguard.services.monitor import monitor_service

router = APIRouter(prefix="/monitor", tags=["监控控制"])


@router.get("/status")
async def get_monitor_status():
    """获取监控状态"""
    return {
        "running": monitor_service.is_running,
        "stats": monitor_service.get_stats()
    }


@router.post("/start")
async def start_monitor():
    """启动监控"""
    if monitor_service.is_running:
        raise HTTPException(status_code=400, detail="监控已在运行")
    
    await monitor_service.start()
    return {"message": "监控已启动", "running": True}


@router.post("/stop")
async def stop_monitor():
    """停止监控"""
    if not monitor_service.is_running:
        raise HTTPException(status_code=400, detail="监控未运行")
    
    await monitor_service.stop()
    return {"message": "监控已停止", "running": False}


@router.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    """获取统计数据"""
    from datetime import datetime, timedelta
    
    # 统计监控目标
    targets_result = await db.execute(
        select(func.count()).select_from(MonitorTarget)
        .where(MonitorTarget.status == TargetStatus.ACTIVE)
    )
    active_targets = targets_result.scalar() or 0
    
    # 统计所有目标
    total_targets_result = await db.execute(
        select(func.count()).select_from(MonitorTarget)
    )
    total_targets = total_targets_result.scalar() or 0
    
    # 统计在线账号
    accounts_result = await db.execute(
        select(func.count()).select_from(BiliAccount)
        .where(BiliAccount.status == AccountStatus.ACTIVE)
    )
    active_accounts = accounts_result.scalar() or 0
    
    # 统计所有账号
    total_accounts_result = await db.execute(
        select(func.count()).select_from(BiliAccount)
    )
    total_accounts = total_accounts_result.scalar() or 0
    
    # 统计消息
    messages_result = await db.execute(
        select(func.count()).select_from(Message)
    )
    total_messages = messages_result.scalar() or 0
    
    # 统计今日消息
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today_messages_result = await db.execute(
        select(func.count()).select_from(Message)
        .where(Message.created_at >= today)
    )
    today_messages = today_messages_result.scalar() or 0
    
    # 统计命中消息
    matched_messages_result = await db.execute(
        select(func.count()).select_from(Message)
        .where(Message.is_matched == True)
    )
    matched_messages = matched_messages_result.scalar() or 0
    
    # 统计黑名单命中
    blacklist_messages_result = await db.execute(
        select(func.count()).select_from(Message)
        .where(Message.is_blacklisted == True)
    )
    blacklist_messages = blacklist_messages_result.scalar() or 0
    
    # 获取监控服务统计
    service_stats = monitor_service.get_stats()
    
    return {
        "activeTargets": active_targets,
        "totalTargets": total_targets,
        "activeAccounts": active_accounts,
        "totalAccounts": total_accounts,
        "totalComments": total_messages,
        "todayComments": today_messages,
        "matchedMessages": matched_messages,
        "blacklistMessages": blacklist_messages,
        "successReports": 0,  # 从举报记录表统计
        "serviceStats": service_stats
    }


@router.get("/trend")
async def get_trend(
    days: int = 7,
    db: AsyncSession = Depends(get_db)
):
    """获取举报/命中趋势数据"""
    from datetime import datetime, timedelta
    
    result = []
    for i in range(days - 1, -1, -1):
        date = datetime.now() - timedelta(days=i)
        date_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        date_end = date.replace(hour=23, minute=59, second=59, microsecond=999999)
        
        # 统计当天的消息数
        count_result = await db.execute(
            select(func.count()).select_from(Message)
            .where(Message.created_at >= date_start)
            .where(Message.created_at <= date_end)
        )
        count = count_result.scalar() or 0
        
        result.append({
            "date": date.strftime("%m-%d"),
            "count": count
        })
    
    return result


@router.get("/distribution")
async def get_distribution(db: AsyncSession = Depends(get_db)):
    """获取命中分布数据"""
    # 关键词命中
    keyword_result = await db.execute(
        select(func.count()).select_from(Message)
        .where(Message.is_matched == True)
        .where(Message.is_blacklisted == False)
    )
    keyword_count = keyword_result.scalar() or 0
    
    # 黑名单命中
    blacklist_result = await db.execute(
        select(func.count()).select_from(Message)
        .where(Message.is_blacklisted == True)
    )
    blacklist_count = blacklist_result.scalar() or 0
    
    # 其他
    other_result = await db.execute(
        select(func.count()).select_from(Message)
        .where(Message.is_matched == False)
        .where(Message.is_blacklisted == False)
    )
    other_count = other_result.scalar() or 0
    
    return [
        {"name": "关键词命中", "value": keyword_count},
        {"name": "黑名单命中", "value": blacklist_count},
        {"name": "其他", "value": other_count}
    ]


@router.post("/check/{target_id}")
async def manual_check_target(
    target_id: str,
    use_cookie: bool = True,
    db: AsyncSession = Depends(get_db)
):
    """手动检查指定目标（调试用）
    
    Args:
        target_id: 目标ID
        use_cookie: 是否使用账号Cookie（默认True，设为False可无Cookie获取公开数据）
    """
    import logging
    logger = logging.getLogger(__name__)
    
    from biliguard.services.account import AccountService
    from biliguard.models.keyword import Keyword
    from biliguard.models.blacklist import Blacklist
    from biliguard.core.config import settings
    from biliguard.sdk.client import CookieManager, BiliClient
    
    # 获取目标
    result = await db.execute(
        select(MonitorTarget).where(MonitorTarget.id == target_id)
    )
    target = result.scalar_one_or_none()
    
    if not target:
        raise HTTPException(status_code=404, detail="目标不存在")
    
    # 获取关键词和黑名单
    keywords_result = await db.execute(
        select(Keyword).where(Keyword.is_active == True)
    )
    keywords = keywords_result.scalars().all()
    
    blacklist_result = await db.execute(select(Blacklist))
    blacklist = {bl.uid for bl in blacklist_result.scalars().all()}
    
    # 获取可用账号（可选）
    cookies = None
    account_info = None
    
    if use_cookie:
        account_service = AccountService(db)
        account = await account_service.get_available_account()
        
        if account:
            try:
                cookie_manager = CookieManager(settings.security.cookie_encryption_key)
                cookies = cookie_manager.decrypt(account.encrypted_cookies)
                account_info = {"uid": account.uid, "name": account.name}
            except Exception as e:
                logger.warning(f"解密Cookie失败: {e}")
    
    # 手动执行检查并返回详细结果
    debug_info = {
        "mode": "with_cookie" if cookies else "no_cookie",
        "account": account_info,
        "target": {"uid": target.uid, "name": target.name},
        "keywords": [kw.text for kw in keywords],
        "blacklist_count": len(blacklist),
        "videos": [],
        "comments_total": 0,
        "matches_total": 0,
        "errors": []
    }
    
    try:
        async with BiliClient(cookies) as client:
            # 获取用户视频（公开API，不需要Cookie）
            videos = await client.get_user_videos(int(target.uid), page_size=target.max_videos)
            debug_info["videos_count"] = len(videos)
            
            if not videos:
                debug_info["errors"].append("没有获取到任何视频")
                return debug_info
            
            for video in videos[:target.max_videos]:
                video_info = {
                    "aid": video.aid,
                    "bvid": video.bvid,
                    "title": video.title[:50],
                    "comments": []
                }
                
                # 获取多页评论
                for page in range(1, target.max_comment_pages + 1):
                    try:
                        comments = await client.get_video_comments(video.aid, page=page, page_size=20)
                        
                        if not comments:
                            break
                        
                        debug_info["comments_total"] += len(comments)
                        
                        for comment in comments[:5]:  # 只显示前5条
                            # 检查关键词匹配
                            matched = []
                            for kw in keywords:
                                if kw.text.lower() in comment.content.lower():
                                    matched.append(kw.text)
                            
                            video_info["comments"].append({
                                "rpid": comment.rpid,
                                "uname": comment.uname,
                                "content": comment.content[:100],
                                "matched": matched,
                                "is_blacklisted": str(comment.mid) in blacklist
                            })
                            
                            if matched or str(comment.mid) in blacklist:
                                debug_info["matches_total"] += 1
                                
                    except Exception as e:
                        video_info["error"] = str(e)
                        debug_info["errors"].append(f"视频 {video.aid} 第{page}页评论获取失败: {e}")
                        break
                
                debug_info["videos"].append(video_info)
        
        return debug_info
        
    except Exception as e:
        logger.error(f"手动检查失败: {e}")
        debug_info["errors"].append(f"检查失败: {str(e)}")
        return debug_info
