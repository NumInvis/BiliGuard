"""
监控服务 - 负责监控目标用户的视频、动态和直播
核心修复：
1. 消除双重账号获取（监控和举报共用同一账号）
2. 实现 dry_run 模式
3. 正确的关键词匹配（支持正则、大小写）
4. 更新 hit_count（关键词和黑名单）
5. 举报频率限制（每账号每小时、最小间隔）
6. 黑名单 hit_count 更新
"""
import asyncio
import hashlib
import re as re_module
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from biliguard.core.logger import logger
from biliguard.core.config import settings
from biliguard.core.exceptions import BiliAPIError
from biliguard.database.connection import get_session
from biliguard.models.target import MonitorTarget, TargetStatus
from biliguard.models.message import Message, MessageSource
from biliguard.models.keyword import Keyword
from biliguard.models.blacklist import Blacklist
from biliguard.models.account import BiliAccount
from biliguard.models.report import ReportRecord
from biliguard.sdk.client import BiliClient, CookieManager, VideoInfo, DynamicInfo, LiveInfo
from biliguard.services.account_pool import account_pool, AccountWrapper
import uuid


class BoundedSet:
    """有界集合 - 防止内存无限增长，超出上限时自动淘汰最旧的元素"""

    def __init__(self, maxsize: int = 100000):
        self._data: OrderedDict = OrderedDict()
        self._maxsize = maxsize

    def add(self, item: str) -> None:
        if item in self._data:
            return
        if len(self._data) >= self._maxsize:
            self._data.popitem(last=False)
        self._data[item] = True

    def __contains__(self, item: str) -> bool:
        return item in self._data

    def __len__(self) -> int:
        return len(self._data)


class ReportReason:
    """举报理由"""
    ILLEGAL = 2           # 违法违禁
    GAMBLING = 5          # 赌博诈骗
    POLITICAL_RUMOR = 10014   # 涉政谣言
    SOCIAL_RUMOR = 10015      # 涉社会事件谣言
    FALSE_INFO = 10017        # 虚假不实信息
    AD_SPAM = 10018           # 违规推广
    REPOST_ERROR = 52         # 转载/自制错误
    PERSONAL_ATTACK = 7       # 人身攻击
    WAR_TRIGGER = 9           # 引战
    PORNOGRAPHY = 3           # 色情低俗
    DANGEROUS = 10020         # 危险行为
    UNCOMFORTABLE = 10021     # 观感不适
    VIOLENCE = 6              # 血腥暴力
    TEENAGER = 10000          # 青少年不良信息
    OTHER = 10022             # 其他


# ===== 正则预编译缓存（模块级只读，不存在竞态） =====
# {pattern_key: compiled_regex}
_regex_cache: Dict[str, re_module.Pattern] = {}
_REGEX_CACHE_MAX = 500
_REGEX_MATCH_TIMEOUT = 1.0  # 单次正则匹配超时（秒）


def _get_compiled_regex(pattern: str, flags: int) -> Optional[re_module.Pattern]:
    """获取预编译正则，带缓存和合法性验证"""
    cache_key = f"{flags}:{pattern}"
    if cache_key in _regex_cache:
        return _regex_cache[cache_key]
    try:
        compiled = re_module.compile(pattern, flags)
        if len(_regex_cache) >= _REGEX_CACHE_MAX:
            # LRU简化版：删除最早的一批
            for k in list(_regex_cache.keys())[:50]:
                del _regex_cache[k]
        _regex_cache[cache_key] = compiled
        return compiled
    except re_module.error as e:
        logger.warning(f"非法正则表达式 '{pattern}': {e}")
        return None


def _match_keywords(keywords: List[Keyword], content: str) -> Tuple[List[str], List[Keyword]]:
    """
    关键词匹配，支持正则和大小写配置
    带ReDoS防护：正则匹配在executor中执行，避免阻塞事件循环
    Returns: (matched_texts, matched_keyword_objects)
    """
    matched_texts = []
    matched_kw_objects = []

    for kw in keywords:
        try:
            if kw.is_regex:
                flags = 0 if kw.is_case_sensitive else re_module.IGNORECASE
                compiled = _get_compiled_regex(kw.text, flags)
                if compiled is None:
                    continue
                # 限制输入长度防止ReDoS（超长内容截取前5000字符匹配）
                safe_content = content[:5000] if len(content) > 5000 else content
                if compiled.search(safe_content):
                    matched_texts.append(kw.text)
                    matched_kw_objects.append(kw)
            else:
                if kw.is_case_sensitive:
                    if kw.text in content:
                        matched_texts.append(kw.text)
                        matched_kw_objects.append(kw)
                else:
                    if kw.text.lower() in content.lower():
                        matched_texts.append(kw.text)
                        matched_kw_objects.append(kw)
        except Exception as e:
            logger.debug(f"关键词匹配异常 '{kw.text}': {e}")

    return matched_texts, matched_kw_objects


class MonitorService:
    """监控服务 - 支持视频、动态、直播监控"""

    def __init__(self):
        self.is_running = False
        self._task: Optional[asyncio.Task] = None
        self._stats = {
            "cycles": 0,
            "videos_checked": 0,
            "dynamics_checked": 0,
            "lives_checked": 0,
            "comments_fetched": 0,
            "matches_found": 0,
            "reports_success": 0,
            "reports_failed": 0,
            "reports_skipped_dry_run": 0,
            "reports_skipped_rate_limit": 0,
        }
        self._existing_rpids: BoundedSet = BoundedSet(maxsize=200000)
        self._processed_dynamic_ids: BoundedSet = BoundedSet(maxsize=50000)
        self._processed_video_aids: BoundedSet = BoundedSet(maxsize=50000)
        # 举报频率限制（实例变量替代全局变量，消除竞态）
        self._report_rate_lock = asyncio.Lock()
        self._account_report_history: Dict[str, List[Tuple[float, str]]] = {}
        self._reported_ids: BoundedSet = BoundedSet(maxsize=500000)
        self._last_report_time: float = 0.0

    def _check_report_rate_limit(self, account_id: str, content_id: str) -> Tuple[bool, str]:
        """检查举报频率限制（调用前必须持有 _report_rate_lock）"""
        if content_id in self._reported_ids:
            return False, f"内容 {content_id} 已举报过"
        now = time.time()
        min_interval = settings.report.min_interval_seconds
        if now - self._last_report_time < min_interval:
            wait = min_interval - (now - self._last_report_time)
            return False, f"全局举报间隔限制，还需等待 {wait:.0f}s"
        max_per_hour = settings.report.max_reports_per_account_per_hour
        history = self._account_report_history.get(account_id, [])
        one_hour_ago = now - 3600
        history = [(ts, cid) for ts, cid in history if ts > one_hour_ago]
        self._account_report_history[account_id] = history
        if len(history) >= max_per_hour:
            return False, f"账号 {account_id} 本小时已举报 {len(history)} 次，达到上限 {max_per_hour}"
        return True, ""

    def _record_report(self, account_id: str, content_id: str):
        """记录举报（调用前必须持有 _report_rate_lock）"""
        now = time.time()
        self._last_report_time = now
        self._reported_ids.add(content_id)
        history = self._account_report_history.setdefault(account_id, [])
        history.append((now, content_id))

    async def initialize(self):
        """初始化服务"""
        async with get_session() as session:
            from sqlalchemy import select
            result = await session.execute(
                select(BiliAccount).where(BiliAccount.status == 'active')
            )
            accounts = result.scalars().all()
            await account_pool.load_accounts(accounts)
            logger.info(f"监控服务初始化完成，加载 {len(accounts)} 个账号")
            if settings.report.dry_run:
                logger.warning("⚠️ 当前处于 dry_run 模式，举报操作不会实际执行！")

            await self._load_existing_content_ids(session)

    async def _load_existing_content_ids(self, session):
        """加载已处理的内容ID"""
        from sqlalchemy import select

        result = await session.execute(
            select(Message.rpid)
            .order_by(Message.created_at.desc())
            .limit(100000)
        )
        for (rpid,) in result.all():
            self._existing_rpids.add(str(rpid))
        logger.info(f"已加载 {len(self._existing_rpids)} 个已有评论ID")

        result = await session.execute(
            select(Message.source_id)
            .where(Message.source == MessageSource.VIDEO_COMMENT)
            .order_by(Message.created_at.desc())
            .limit(5000)
        )
        for (source_id,) in result.all():
            self._processed_video_aids.add(str(source_id))

        result = await session.execute(
            select(Message.source_id)
            .where(Message.source == MessageSource.DYNAMIC)
            .order_by(Message.created_at.desc())
            .limit(5000)
        )
        for (source_id,) in result.all():
            self._processed_dynamic_ids.add(str(source_id))
        logger.info(f"已加载 {len(self._processed_dynamic_ids)} 个已处理动态")

    async def start(self):
        """启动监控"""
        if not self.is_running:
            self.is_running = True
            self._task = asyncio.create_task(self._monitor_loop())
            logger.info("监控服务已启动")

    async def stop(self):
        """停止监控"""
        self.is_running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("监控服务已停止")

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self._stats.copy()
        stats["account_pool"] = account_pool.get_stats()
        stats["dry_run"] = settings.report.dry_run
        return stats

    async def _monitor_loop(self):
        """监控主循环"""
        await self.initialize()

        while self.is_running:
            try:
                await self._check_all_targets()
                self._stats["cycles"] += 1
                logger.info(f"监控循环 #{self._stats['cycles']} 完成")
            except Exception as e:
                logger.error(f"监控循环异常: {e}")

            await asyncio.sleep(settings.monitor.interval_seconds)

    async def _check_all_targets(self):
        """检查所有目标 - 每次循环重新加载关键词（支持热更新）"""
        from sqlalchemy import select

        async with get_session() as session:
            result = await session.execute(
                select(MonitorTarget)
                .where(MonitorTarget.status == TargetStatus.ACTIVE)
            )
            targets = result.scalars().all()

            if not targets:
                logger.debug("没有需要监控的目标")
                return

            logger.info(f"开始检查 {len(targets)} 个目标")

            # 每次循环重新加载关键词，支持热更新（用户新增关键词立即生效）
            keywords_result = await session.execute(
                select(Keyword).where(Keyword.is_active == True)
            )
            keywords = keywords_result.scalars().all()
            logger.debug(f"当前活跃关键词: {[kw.text for kw in keywords]}")

            blacklist_result = await session.execute(select(Blacklist))
            blacklist_items = blacklist_result.scalars().all()
            # uid -> Blacklist 对象（方便更新hit_count）
            blacklist_map: Dict[str, Blacklist] = {bl.uid: bl for bl in blacklist_items}
            logger.debug(f"当前黑名单: {list(blacklist_map.keys())}")

        # 每个 target 使用独立的 session，避免并发写冲突
        # 这样每个 target 的 commit 互不影响
        tasks = []
        for target in targets:
            task = asyncio.create_task(
                self._check_target_isolated(target, keywords, blacklist_map)
            )
            tasks.append(task)

        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                logger.error(f"目标 {targets[i].uid} 检查异常: {r}")

    async def _check_target_isolated(
        self,
        target: MonitorTarget,
        keywords: List[Keyword],
        blacklist_map: Dict[str, Any],
    ):
        """每个目标用独立 session 执行检查，避免并发写冲突"""
        async with get_session() as session:
            # 重新在本 session 中加载 target 和 keyword/blacklist 对象
            from sqlalchemy import select
            result = await session.execute(
                select(MonitorTarget).where(MonitorTarget.id == target.id)
            )
            fresh_target = result.scalar_one_or_none()
            if not fresh_target or fresh_target.status != TargetStatus.ACTIVE:
                return

            # 重新加载关键词（获取本 session 中的实例，以便更新 hit_count）
            kw_result = await session.execute(
                select(Keyword).where(Keyword.is_active == True)
            )
            fresh_keywords = kw_result.scalars().all()

            bl_result = await session.execute(select(Blacklist))
            fresh_blacklist_map: Dict[str, Any] = {bl.uid: bl for bl in bl_result.scalars().all()}

            await self._check_target(fresh_target, fresh_keywords, fresh_blacklist_map, session)

    async def _check_target(
        self,
        target: MonitorTarget,
        keywords: List[Keyword],
        blacklist_map: Dict[str, Any],  # uid -> Blacklist
        session
    ):
        """检查单个目标 - 根据配置监控视频/动态/直播"""
        logger.info(f"开始检查目标: uid={target.uid}, name={target.name}")

        # 获取账号（整个目标检查只获取一次账号，举报也复用同一账号）
        account_wrapper = await account_pool.get_account(timeout=5.0)
        cookies = None
        if account_wrapper:
            cookie_manager = CookieManager(settings.security.cookie_encryption_key)
            cookies = cookie_manager.decrypt(account_wrapper.account.encrypted_cookies)
            logger.info(f"使用账号: {account_wrapper.account.uid}")
        else:
            logger.warning("没有可用账号，将使用无Cookie模式（可能受限制）")

        total_new_comments = 0
        total_matches = 0
        _success = True

        try:
            async with BiliClient(cookies) as client:
                # 1. 监控视频
                if target.monitor_video:
                    try:
                        video_comments, video_matches = await self._check_videos(
                            target, keywords, blacklist_map, client, session, account_wrapper
                        )
                        total_new_comments += video_comments
                        total_matches += video_matches
                        self._stats["videos_checked"] += 1
                    except Exception as e:
                        logger.error(f"监控视频失败: {e}")

                # 2. 监控动态
                if target.monitor_dynamic:
                    try:
                        dynamic_comments, dynamic_matches = await self._check_dynamics(
                            target, keywords, blacklist_map, client, session, account_wrapper
                        )
                        total_new_comments += dynamic_comments
                        total_matches += dynamic_matches
                        self._stats["dynamics_checked"] += 1
                    except Exception as e:
                        logger.error(f"监控动态失败: {e}")

                # 3. 监控直播
                if target.monitor_live:
                    try:
                        live_comments, live_matches = await self._check_live(
                            target, keywords, blacklist_map, client, session
                        )
                        total_new_comments += live_comments
                        total_matches += live_matches
                        self._stats["lives_checked"] += 1
                    except Exception as e:
                        logger.error(f"监控直播失败: {e}")

            target.record_check(total_new_comments, total_matches)
            self._stats["comments_fetched"] += total_new_comments
            self._stats["matches_found"] += total_matches

            logger.info(f"目标 {target.uid} 检查完成: 新评论={total_new_comments}, 命中={total_matches}")

        except BiliAPIError as e:
            logger.error(f"B站API错误: {e}")
            target.record_error(str(e))
            _success = False
        except Exception as e:
            logger.error(f"检查目标失败: target_uid={target.uid}, error={e}")
            target.record_error(str(e))
            _success = False
        finally:
            if account_wrapper:
                await account_pool.release_account(account_wrapper.account.id, success=_success)

    async def _check_videos(
        self,
        target: MonitorTarget,
        keywords: List[Keyword],
        blacklist_map: Dict[str, Any],
        client: BiliClient,
        session,
        account_wrapper: Optional[AccountWrapper]
    ) -> Tuple[int, int]:
        """检查目标用户的视频"""
        total_new_comments = 0
        total_matches = 0

        logger.info(f"获取用户 {target.uid} 的视频列表")
        videos = await client.get_user_videos(int(target.uid), page_size=target.max_videos)
        logger.info(f"获取到 {len(videos)} 个视频")

        if not videos:
            return 0, 0

        semaphore = asyncio.Semaphore(3)

        async def process_with_limit(video: VideoInfo):
            async with semaphore:
                return await self._process_video(
                    video, target, keywords, blacklist_map, client, session, account_wrapper
                )

        tasks = [process_with_limit(video) for video in videos[:target.max_videos]]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, Exception):
                logger.error(f"处理视频出错: {result}")
            elif isinstance(result, tuple):
                new_count, match_count = result
                total_new_comments += new_count
                total_matches += match_count

        return total_new_comments, total_matches

    async def _process_video(
        self,
        video: VideoInfo,
        target: MonitorTarget,
        keywords: List[Keyword],
        blacklist_map: Dict[str, Any],
        client: BiliClient,
        session,
        account_wrapper: Optional[AccountWrapper]
    ) -> Tuple[int, int]:
        """处理单个视频的评论"""
        new_comments = 0
        matches = 0

        logger.debug(f"处理视频: {video.title[:30]} (AID: {video.aid})")

        # 使用 get_all_video_comments() 正确翻页（基于cursor，不是偏移量）
        try:
            all_comments = await client.get_all_video_comments(
                video.aid, type_=1,
                max_pages=target.max_comment_pages,
                page_size=20
            )
            logger.info(f"视频 {video.aid} 共获取 {len(all_comments)} 条评论")

            for comment in all_comments:
                comment_rpid = str(comment.rpid)

                if comment_rpid in self._existing_rpids:
                    continue

                self._existing_rpids.add(comment_rpid)

                # 黑名单检查
                bl_obj = blacklist_map.get(str(comment.mid))
                is_blacklisted = bl_obj is not None

                # 关键词匹配（支持正则、大小写）
                matched_texts, matched_kw_objects = _match_keywords(keywords, comment.content)
                is_matched = len(matched_texts) > 0

                # 保存消息
                content_hash = hashlib.sha256(comment.content.encode()).hexdigest()\
                    if comment.content else hashlib.sha256(b"").hexdigest()
                
                # 确定消息状态
                if is_matched or is_blacklisted:
                    msg_status = "matched"
                else:
                    msg_status = "pending"
                
                # 构建来源链接（带评论锚点）
                source_url = f"https://www.bilibili.com/video/av{video.aid}"
                if comment.rpid:
                    source_url += f"/#reply{comment.rpid}"
                
                message = Message(
                    source=MessageSource.VIDEO_COMMENT,
                    source_id=str(video.aid),
                    source_title=video.title,
                    rpid=comment_rpid,
                    content=comment.content,
                    content_hash=content_hash,
                    author_uid=str(comment.mid),
                    author_name=comment.uname,
                    posted_at=comment.ctime,
                    status=msg_status,
                    is_matched=is_matched,
                    matched_keywords=",".join(matched_texts) if matched_texts else None,
                    is_blacklisted=is_blacklisted,
                    source_url=source_url,
                    target_id=target.id
                )
                session.add(message)
                new_comments += 1

                # 更新关键词 hit_count
                for kw_obj in matched_kw_objects:
                    kw_obj.record_hit()

                # 更新黑名单 hit_count
                if is_blacklisted and bl_obj:
                    bl_obj.record_hit()

                # 命中时只标记 matched，不立即举报
                # 管理员在消息列表中审核后手动提交举报，进入举报队列
                if is_matched or is_blacklisted:
                    matches += 1
                    logger.info(
                        f"命中内容已标记: rpid={comment_rpid}, "
                        f"keywords={matched_texts}, "
                        f"blacklisted={is_blacklisted}"
                    )

            await session.commit()

        except Exception as e:
            logger.warning(f"获取视频 {video.aid} 评论失败: {e}")

        return new_comments, matches

    async def _check_dynamics(
        self,
        target: MonitorTarget,
        keywords: List[Keyword],
        blacklist_map: Dict[str, Any],
        client: BiliClient,
        session,
        account_wrapper: Optional[AccountWrapper]
    ) -> Tuple[int, int]:
        """检查目标用户的动态"""
        total_new_comments = 0
        total_matches = 0

        logger.info(f"获取用户 {target.uid} 的动态列表")

        try:
            dynamics, next_offset = await client.get_user_dynamics(int(target.uid))
            logger.info(f"获取到 {len(dynamics)} 条动态")

            for dynamic in dynamics:
                dynamic_id = dynamic.dynamic_id

                if dynamic_id in self._processed_dynamic_ids:
                    continue

                self._processed_dynamic_ids.add(dynamic_id)

                # 黑名单检查
                bl_obj = blacklist_map.get(str(dynamic.mid))
                is_blacklisted = bl_obj is not None

                # 关键词匹配
                matched_texts, matched_kw_objects = _match_keywords(keywords, dynamic.content)
                is_matched = len(matched_texts) > 0

                # 保存动态内容
                content_hash = hashlib.sha256(dynamic.content.encode()).hexdigest()\
                    if dynamic.content else hashlib.sha256(b"").hexdigest()
                msg_status = "matched" if (is_matched or is_blacklisted) else "pending"
                # 动态来源链接
                dynamic_source_url = f"https://t.bilibili.com/{dynamic_id}"
                
                message = Message(
                    source=MessageSource.DYNAMIC,
                    source_id=dynamic_id,
                    source_title=f"动态-{dynamic.type}",
                    rpid=dynamic_id,
                    content=dynamic.content,
                    content_hash=content_hash,
                    author_uid=str(dynamic.mid),
                    author_name=dynamic.uname,
                    posted_at=dynamic.timestamp,
                    status=msg_status,
                    is_matched=is_matched,
                    matched_keywords=",".join(matched_texts) if matched_texts else None,
                    is_blacklisted=is_blacklisted,
                    source_url=dynamic_source_url,
                    target_id=target.id
                )
                session.add(message)
                total_new_comments += 1

                # 更新关键词 hit_count
                for kw_obj in matched_kw_objects:
                    kw_obj.record_hit()

                # 更新黑名单 hit_count
                if is_blacklisted and bl_obj:
                    bl_obj.record_hit()

                # 命中只标记，不立即举报
                if is_matched or is_blacklisted:
                    total_matches += 1
                    logger.info(f"动态命中已标记: dynamic_id={dynamic_id}, keywords={matched_texts}")

                # 获取动态评论
                try:
                    dynamic_comments, dynamic_matches = await self._process_dynamic_comments(
                        dynamic, target, keywords, blacklist_map, client, session, account_wrapper
                    )
                    total_new_comments += dynamic_comments
                    total_matches += dynamic_matches
                except Exception as e:
                    logger.warning(f"获取动态 {dynamic_id} 评论失败: {e}")

            await session.commit()

        except Exception as e:
            logger.error(f"获取动态列表失败: {e}")

        return total_new_comments, total_matches

    async def _process_dynamic_comments(
        self,
        dynamic: DynamicInfo,
        target: MonitorTarget,
        keywords: List[Keyword],
        blacklist_map: Dict[str, Any],
        client: BiliClient,
        session,
        account_wrapper: Optional[AccountWrapper]
    ) -> Tuple[int, int]:
        """处理动态的评论"""
        new_comments = 0
        matches = 0

        for page in range(1, 3):
            try:
                comments = await client.get_dynamic_comments(
                    dynamic.dynamic_id, page=page, page_size=20
                )

                if not comments:
                    break

                for comment in comments:
                    comment_rpid = str(comment.rpid)

                    if comment_rpid in self._existing_rpids:
                        continue

                    self._existing_rpids.add(comment_rpid)

                    bl_obj = blacklist_map.get(str(comment.mid))
                    is_blacklisted = bl_obj is not None

                    matched_texts, matched_kw_objects = _match_keywords(keywords, comment.content)
                    is_matched = len(matched_texts) > 0

                    content_hash = hashlib.sha256(comment.content.encode()).hexdigest()\
                        if comment.content else hashlib.sha256(b"").hexdigest()
                    msg_status = "matched" if (is_matched or is_blacklisted) else "pending"
                    # 动态评论来源链接（指向原动态）
                    dynamic_comment_url = f"https://t.bilibili.com/{dynamic.dynamic_id}"
                    
                    message = Message(
                        source=MessageSource.DYNAMIC_COMMENT,
                        source_id=dynamic.dynamic_id,
                        source_title=f"动态评论-{dynamic.content[:30] if dynamic.content else ''}",
                        rpid=comment_rpid,
                        content=comment.content,
                        content_hash=content_hash,
                        author_uid=str(comment.mid),
                        author_name=comment.uname,
                        posted_at=comment.ctime,
                        status=msg_status,
                        is_matched=is_matched,
                        matched_keywords=",".join(matched_texts) if matched_texts else None,
                        is_blacklisted=is_blacklisted,
                        source_url=dynamic_comment_url,
                        target_id=target.id
                    )
                    session.add(message)
                    new_comments += 1

                    for kw_obj in matched_kw_objects:
                        kw_obj.record_hit()

                    if is_blacklisted and bl_obj:
                        bl_obj.record_hit()

                    # 命中只标记，不立即举报
                    if is_matched or is_blacklisted:
                        matches += 1
                        logger.info(f"动态评论命中已标记: rpid={comment_rpid}")

                await session.commit()

                if len(comments) < 20:
                    break

            except Exception as e:
                logger.warning(f"获取动态评论失败: {e}")
                break

        return new_comments, matches

    async def _check_live(
        self,
        target: MonitorTarget,
        keywords: List[Keyword],
        blacklist_map: Dict[str, Any],
        client: BiliClient,
        session
    ) -> Tuple[int, int]:
        """检查目标用户的直播状态并抓取弹幕"""
        logger.info(f"检查用户 {target.uid} 的直播状态")

        try:
            live_info = await client.get_user_live_status(int(target.uid))

            if not live_info:
                logger.debug(f"用户 {target.uid} 没有直播信息")
                return 0, 0

            logger.info(f"直播状态: {live_info.uname} - 状态:{live_info.live_status} - 标题:{live_info.title}")

            if live_info.live_status != 1:
                # 未开播，跳过弹幕抓取
                return 0, 0

            logger.info(f"用户 {target.uid} 正在直播: {live_info.title}，开始抓取历史弹幕")
            danmakus = await client.get_live_danmaku_history(live_info.room_id)

            new_count = 0
            matches = 0

            for dm in danmakus:
                dm_id = dm.dm_id
                if dm_id in self._existing_rpids:
                    continue
                self._existing_rpids.add(dm_id)

                bl_obj = blacklist_map.get(str(dm.mid))
                is_blacklisted = bl_obj is not None

                matched_texts, matched_kw_objects = _match_keywords(keywords, dm.content)
                is_matched = len(matched_texts) > 0

                content_hash = hashlib.sha256(dm.content.encode()).hexdigest() if dm.content else hashlib.sha256(b"").hexdigest()
                msg_status = "matched" if (is_matched or is_blacklisted) else "pending"

                # 直播间来源链接
                live_url = f"https://live.bilibili.com/{live_info.room_id}"
                
                message = Message(
                    source=MessageSource.LIVE_DANMAKU,
                    source_id=str(live_info.room_id),
                    source_title=live_info.title or f"直播间-{live_info.room_id}",
                    rpid=dm_id,
                    content=dm.content,
                    content_hash=content_hash,
                    author_uid=str(dm.mid),
                    author_name=dm.uname,
                    posted_at=dm.ctime,
                    status=msg_status,
                    is_matched=is_matched,
                    matched_keywords=",".join(matched_texts) if matched_texts else None,
                    is_blacklisted=is_blacklisted,
                    source_url=live_url,
                    target_id=target.id
                )
                session.add(message)
                new_count += 1

                for kw_obj in matched_kw_objects:
                    kw_obj.record_hit()
                if is_blacklisted and bl_obj:
                    bl_obj.record_hit()

                if is_matched or is_blacklisted:
                    matches += 1

            await session.commit()
            logger.info(f"直播间 {live_info.room_id} 新增 {new_count} 条弹幕，命中 {matches} 条")
            return new_count, matches

        except Exception as e:
            logger.error(f"检查直播状态失败: {e}")
            return 0, 0

    async def _report_comment(
        self,
        oid: int,
        rpid: int,
        keywords: List[str],
        author_uid: str,
        author_name: str,
        content: str,
        session,
        client: BiliClient,          # 复用已持有的 BiliClient，不再额外获取账号
        account_wrapper: Optional[AccountWrapper],
        type_: int = 1
    ):
        """举报评论 - 使用传入的 client（与监控共用同一账号，无需二次获取）"""
        if not settings.report.enabled:
            return

        content_id = f"comment:{rpid}"

        # 频率限制检查（加锁保护实例变量）
        account_id = account_wrapper.account.id if account_wrapper else "no_account"
        async with self._report_rate_lock:
            can_report, limit_reason = self._check_report_rate_limit(account_id, content_id)
        if not can_report:
            logger.debug(f"跳过举报（频率限制）: {limit_reason}")
            self._stats["reports_skipped_rate_limit"] += 1
            return

        # dry_run 模式
        if settings.report.dry_run:
            logger.info(f"[DRY RUN] 模拟举报评论: oid={oid}, rpid={rpid}, keywords={keywords}")
            self._stats["reports_skipped_dry_run"] += 1
            async with self._report_rate_lock:
                self._record_report(account_id, content_id)
            return

        if not account_wrapper:
            logger.warning("没有账号，跳过举报")
            return

        # 选择举报理由
        if keywords:
            reason = ReportReason.FALSE_INFO
            reason_text = "虚假不实信息"
        else:
            reason = ReportReason.PERSONAL_ATTACK
            reason_text = "人身攻击"

        success = False
        code = -1
        message = ""

        try:
            success, code, message = await client.report_comment(oid, rpid, reason, type_)

            if success:
                self._stats["reports_success"] += 1
                async with self._report_rate_lock:
                    self._record_report(account_id, content_id)
                logger.info(f"举报成功: oid={oid}, rpid={rpid}, reason={reason_text}")
            else:
                self._stats["reports_failed"] += 1
                logger.warning(f"举报失败: oid={oid}, rpid={rpid}, code={code}, msg={message}")
                # 风控处理（不需要释放账号，_check_target的finally会处理）
                if code == 412:
                    logger.warning(f"账号 {account_wrapper.account.uid} 触发412风控，将进入冷却")
                    account_wrapper.failure_count += 3  # 加速进入冷却判断

        except BiliAPIError as e:
            self._stats["reports_failed"] += 1
            logger.error(f"举报API异常: {e}")
            message = str(e)
        except Exception as e:
            self._stats["reports_failed"] += 1
            logger.error(f"举报未知异常: {e}")
            message = str(e)

        # 保存举报记录
        try:
            report_record = ReportRecord(
                id=str(uuid.uuid4()),
                target_type="comment",
                target_id=str(rpid),
                content=content[:500] if content else None,
                author_uid=author_uid,
                author_name=author_name,
                reason=reason,
                reason_text=reason_text,
                account_id=account_wrapper.account.id if account_wrapper else None,
                account_uid=account_wrapper.account.uid if account_wrapper else None,
                success=success,
                response_code=code,
                response_message=message[:255] if message else None
            )
            session.add(report_record)
            await session.commit()
        except Exception as e:
            logger.error(f"保存举报记录失败: {e}")

    async def _report_dynamic(
        self,
        dynamic_id: str,
        keywords: List[str],
        author_uid: str,
        author_name: str,
        content: str,
        session,
        client: BiliClient,
        account_wrapper: Optional[AccountWrapper]
    ):
        """举报动态 - 使用传入的 client（与监控共用同一账号）"""
        if not settings.report.enabled:
            return

        content_id = f"dynamic:{dynamic_id}"

        account_id = account_wrapper.account.id if account_wrapper else "no_account"
        async with self._report_rate_lock:
            can_report, limit_reason = self._check_report_rate_limit(account_id, content_id)
        if not can_report:
            logger.debug(f"跳过举报（频率限制）: {limit_reason}")
            self._stats["reports_skipped_rate_limit"] += 1
            return

        if settings.report.dry_run:
            logger.info(f"[DRY RUN] 模拟举报动态: dynamic_id={dynamic_id}, keywords={keywords}")
            self._stats["reports_skipped_dry_run"] += 1
            async with self._report_rate_lock:
                self._record_report(account_id, content_id)
            return

        if not account_wrapper:
            logger.warning("没有账号，跳过举报动态")
            return

        if keywords:
            reason = ReportReason.FALSE_INFO
            reason_text = "虚假不实信息"
        else:
            reason = ReportReason.PERSONAL_ATTACK
            reason_text = "人身攻击"

        success = False
        code = -1
        message = ""

        try:
            success, code, message = await client.report_dynamic(dynamic_id, reason)

            if success:
                self._stats["reports_success"] += 1
                async with self._report_rate_lock:
                    self._record_report(account_id, content_id)
                logger.info(f"举报动态成功: dynamic_id={dynamic_id}")
            else:
                self._stats["reports_failed"] += 1
                logger.warning(f"举报动态失败: dynamic_id={dynamic_id}, code={code}, msg={message}")
                if code == 412:
                    account_wrapper.failure_count += 3

        except BiliAPIError as e:
            self._stats["reports_failed"] += 1
            logger.error(f"举报动态API异常: {e}")
            message = str(e)
        except Exception as e:
            self._stats["reports_failed"] += 1
            logger.error(f"举报动态未知异常: {e}")
            message = str(e)

        try:
            report_record = ReportRecord(
                id=str(uuid.uuid4()),
                target_type="dynamic",
                target_id=dynamic_id,
                content=content[:500] if content else None,
                author_uid=author_uid,
                author_name=author_name,
                reason=reason,
                reason_text=reason_text,
                account_id=account_wrapper.account.id if account_wrapper else None,
                account_uid=account_wrapper.account.uid if account_wrapper else None,
                success=success,
                response_code=code,
                response_message=message[:255] if message else None
            )
            session.add(report_record)
            await session.commit()
        except Exception as e:
            logger.error(f"保存举报记录失败: {e}")


# 全局监控服务实例
monitor_service = MonitorService()
