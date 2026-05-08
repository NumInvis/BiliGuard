"""
举报队列服务

设计理念：
1. 命中的消息只标记 matched，不立即举报
2. 管理员审核后手动提交举报，进入队列
3. 后台异步消费队列：账号轮流、有最小间隔、安全举报
"""
import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional, List
from datetime import datetime, timezone

from biliguard.core.config import settings
from biliguard.core.logger import logger

logger = logging.getLogger(__name__)


@dataclass
class ReportTask:
    """举报任务"""
    task_id: str
    message_id: str
    source: str          # video_comment / dynamic / dynamic_comment / live_danmaku
    source_id: str
    rpid: str
    author_uid: str
    author_name: str
    content: str
    reason: int
    reason_text: str
    created_at: float = field(default_factory=time.time)
    retry_count: int = 0
    max_retries: int = 2


class ReportQueueService:
    """举报队列服务 - 保证举报安全节奏"""

    def __init__(self):
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._is_running = False
        self._worker_task: Optional[asyncio.Task] = None
        self._stats = {
            "enqueued": 0,
            "success": 0,
            "failed": 0,
            "skipped": 0,
        }
        # 记录最后一次举报时间（全局）
        self._last_report_time: float = 0.0
        # 账号轮换索引（使用 account_pool 内置的，这里只是额外保护层）

    async def start(self):
        """启动队列消费worker"""
        if not self._is_running:
            self._is_running = True
            self._worker_task = asyncio.create_task(self._worker_loop())
            logger.info("举报队列服务已启动")

    async def stop(self):
        """停止队列消费"""
        self._is_running = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        logger.info("举报队列服务已停止")

    async def enqueue(self, task: ReportTask) -> bool:
        """将举报任务加入队列
        
        Returns: True表示成功入队，False表示队列已满
        """
        try:
            self._queue.put_nowait(task)
            self._stats["enqueued"] += 1
            logger.info(
                f"举报任务入队: message_id={task.message_id}, "
                f"rpid={task.rpid}, 队列大小={self._queue.qsize()}"
            )
            return True
        except asyncio.QueueFull:
            logger.warning(f"举报队列已满，跳过: message_id={task.message_id}")
            self._stats["skipped"] += 1
            return False

    def queue_size(self) -> int:
        return self._queue.qsize()

    def get_stats(self) -> dict:
        return {
            **self._stats,
            "queue_size": self._queue.qsize(),
            "is_running": self._is_running,
        }

    async def _worker_loop(self):
        """后台消费循环 - 按安全节奏举报"""
        from biliguard.services.account_pool import account_pool
        from biliguard.sdk.client import BiliClient, CookieManager
        from biliguard.models.message import Message, MessageStatus
        from biliguard.models.report import ReportRecord
        from biliguard.database.connection import get_session
        from sqlalchemy import select

        logger.info("举报队列消费者启动")

        while self._is_running:
            try:
                # 等待队列中有任务（最多等5秒，然后继续循环）
                try:
                    task: ReportTask = await asyncio.wait_for(
                        self._queue.get(), timeout=5.0
                    )
                except asyncio.TimeoutError:
                    continue

                # ---- 全局最小间隔保护 ----
                now = time.time()
                min_interval = settings.report.min_interval_seconds  # 直接使用配置值
                elapsed = now - self._last_report_time
                if elapsed < min_interval:
                    wait_time = min_interval - elapsed
                    logger.debug(f"举报间隔保护，等待 {wait_time:.1f}s")
                    await asyncio.sleep(wait_time)

                # ---- 获取账号 ----
                account_wrapper = await account_pool.get_account(timeout=10.0)
                if not account_wrapper:
                    logger.warning("没有可用账号，举报任务重新入队")
                    if task.retry_count < task.max_retries:
                        task.retry_count += 1
                        await self._queue.put(task)
                        # 重试时不调用 task_done()，任务重新入队继续计数
                    else:
                        self._stats["failed"] += 1
                        self._queue.task_done()  # 彻底失败，释放计数
                    # 指数退避等待
                    await asyncio.sleep(min(30, 5 * (2 ** min(task.retry_count, 4))))
                    continue

                success = False
                code = -1
                message_text = ""
                task_done_called = False

                try:
                    cookie_manager = CookieManager(settings.security.cookie_encryption_key)
                    cookies = cookie_manager.decrypt(account_wrapper.account.encrypted_cookies)

                    async with BiliClient(cookies) as client:
                        if task.source in ("video_comment",):
                            success, code, message_text = await client.report_comment(
                                int(task.source_id), int(task.rpid), task.reason, type_=1
                            )
                        elif task.source in ("dynamic",):
                            # 举报动态本身
                            success, code, message_text = await client.report_dynamic(
                                task.rpid, task.reason
                            )
                        elif task.source in ("dynamic_comment",):
                            # 举报动态下的评论
                            try:
                                rpid_int = int(task.rpid)
                            except (ValueError, TypeError):
                                rpid_int = 0
                            success, code, message_text = await client.report_comment(
                                int(task.source_id) if task.source_id.isdigit() else 0,
                                rpid_int, task.reason, type_=17
                            )
                        else:
                            logger.warning(f"不支持举报来源: {task.source}")
                            self._stats["skipped"] += 1
                            await account_pool.release_account(account_wrapper.account.id, success=True)
                            self._queue.task_done()
                            task_done_called = True
                            continue

                    self._last_report_time = time.time()

                    if success:
                        self._stats["success"] += 1
                        logger.info(
                            f"举报成功 [账号:{account_wrapper.account.uid}]: "
                            f"source={task.source}, rpid={task.rpid}, reason={task.reason_text}"
                        )
                    else:
                        logger.warning(
                            f"举报失败 [账号:{account_wrapper.account.uid}]: "
                            f"rpid={task.rpid}, code={code}, msg={message_text}"
                        )
                        if code == 412:
                            # 412 风控：直接设置账号冷却，不再累积failure_count
                            account_wrapper.account.set_cooldown(3600)  # 冷却1小时
                            logger.warning(f"账号 {account_wrapper.account.uid} 触发412风控，已冷却1小时")
                        else:
                            self._stats["failed"] += 1

                    await account_pool.release_account(account_wrapper.account.id, success=success)

                    # 更新数据库中消息状态
                    async with get_session() as session:
                        result = await session.execute(
                            select(Message).where(Message.id == task.message_id)
                        )
                        msg_obj = result.scalar_one_or_none()
                        if msg_obj:
                            if success:
                                msg_obj.status = MessageStatus.REPORTED
                                msg_obj.report_count = (msg_obj.report_count or 0) + 1
                                msg_obj.last_reported_at = datetime.now(timezone.utc)
                            else:
                                # 举报失败则恢复为 matched，允许重新手动举报
                                msg_obj.status = MessageStatus.MATCHED

                        # 保存举报记录
                        record = ReportRecord(
                            id=str(uuid.uuid4()),
                            target_type=task.source,
                            target_id=task.rpid,
                            content=task.content[:500] if task.content else None,
                            author_uid=task.author_uid,
                            author_name=task.author_name,
                            reason=task.reason,
                            reason_text=task.reason_text,
                            account_id=account_wrapper.account.id,
                            account_uid=account_wrapper.account.uid,
                            success=success,
                            response_code=code,
                            response_message=message_text[:255] if message_text else None,
                            message_id=task.message_id,
                        )
                        session.add(record)
                        await session.commit()

                    # 处理完毕，释放队列计数
                    self._queue.task_done()
                    task_done_called = True

                except Exception as e:
                    self._stats["failed"] += 1
                    logger.error(f"举报队列处理异常: {e}")
                    try:
                        await account_pool.release_account(account_wrapper.account.id, success=False)
                    except Exception:
                        pass
                    # 异常时也要释放计数，否则队列join()会永久阻塞
                    if not task_done_called:
                        self._queue.task_done()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"举报队列消费者异常: {e}")
                await asyncio.sleep(5)

        logger.info("举报队列消费者退出")


# 全局举报队列实例
report_queue = ReportQueueService()
