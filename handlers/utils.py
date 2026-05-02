"""
AstrBot标准异常处理工具
遵循 AstrBot 最佳实践：
- 捕获可能的异常
- 给用户明确的反馈
- 使用logger记录错误
"""
import functools
import traceback
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent


def handle_errors(error_msg: str = "操作失败"):
    """
    命令处理器异常处理装饰器
    
    Args:
        error_msg: 发生错误时给用户的基础提示信息
    
    用法:
        @handle_errors("签到失败")
        async def cmd_signin(self, event):
            ...
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(self, event: AstrMessageEvent, *args, **kwargs):
            try:
                async for result in func(self, event, *args, **kwargs):
                    yield result
            except TimeoutError:
                logger.warning(f"[{func.__name__}] 操作超时")
                yield event.plain_result(f"⏳ {error_msg}：操作超时，请稍后重试。")
            except ValueError as e:
                logger.warning(f"[{func.__name__}] 参数错误: {e}")
                yield event.plain_result(f"❌ {error_msg}：{e}")
            except aiosqlite.Error as e:
                logger.error(f"[{func.__name__}] 数据库错误: {e}")
                yield event.plain_result(f"💥 {error_msg}：数据库错误，请联系管理员。")
            except Exception as e:
                logger.error(f"[{func.__name__}] 未捕获异常: {e}")
                logger.error(traceback.format_exc())
                yield event.plain_result(f"💥 {error_msg}：发生未知错误，请稍后重试或联系管理员。")
        return wrapper
    return decorator


async def safe_reply(event: AstrMessageEvent, msg: str):
    """安全地发送回复消息"""
    try:
        yield event.plain_result(msg)
    except Exception as e:
        logger.error(f"发送消息失败: {e}")
