"""
工具函数模块 - 所有公共工具函数集中在此
"""
from datetime import datetime, timezone, timedelta
from typing import Optional


# ============== 日期时间工具 ==============

def today_str() -> str:
    """获取今日日期字符串（UTC）"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def now_str() -> str:
    """获取当前时间字符串（UTC）"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def yesterday_str() -> str:
    """获取昨日日期字符串（UTC）"""
    return (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")


def days_between(date1_str: str, date2_str: str, fmt: str = "%Y-%m-%d") -> int:
    """计算两个日期之间的天数差"""
    try:
        d1 = datetime.strptime(date1_str, fmt)
        d2 = datetime.strptime(date2_str, fmt)
        return abs((d2 - d1).days)
    except (ValueError, TypeError):
        return 0


def minutes_remaining(target_time_str: str, fmt: str = "%Y-%m-%d %H:%M:%S") -> int:
    """计算距离目标时间还有多少分钟"""
    try:
        target = datetime.strptime(target_time_str, fmt)
        now = datetime.now()
        diff = target - now
        return max(0, int(diff.total_seconds() // 60))
    except (ValueError, TypeError):
        return 0


# ============== 数值安全转换 ==============

def safe_int(value, default: int = 0) -> int:
    """安全地将值转换为整数"""
    try:
        return int(value) if value is not None else default
    except (ValueError, TypeError):
        return default


def safe_float(value, default: float = 0.0) -> float:
    """安全地将值转换为浮点数"""
    try:
        return float(value) if value is not None else default
    except (ValueError, TypeError):
        return default


# ============== 格式化工具 ==============

def format_num(n: int) -> str:
    """格式化数字，添加千位分隔符"""
    try:
        return f"{int(n):,}"
    except (ValueError, TypeError):
        return "0"


def mask_id(uid: str) -> str:
    """隐藏用户ID中间部分"""
    if not uid or len(uid) <= 4:
        return uid or "未知"
    return f"{uid[:3]}***{uid[-2:]}"


# ============== 消息格式化 ==============

MSG_SEPARATOR = "═══════════════════"
MSG_SEPARATOR_THIN = "───────────────────"


def format_balance_check_error(current: int, required: int, resource_name: str = "星声") -> str:
    """格式化余额不足错误消息"""
    return f"❌ {resource_name}不足！需要 {format_num(required)}，当前 {format_num(current)}"


def format_success(msg: str) -> str:
    """格式化成功消息"""
    return f"✅ {msg}"


def format_error(msg: str) -> str:
    """格式化错误消息"""
    return f"❌ {msg}"


def format_info(msg: str) -> str:
    """格式化信息消息"""
    return f"ℹ️ {msg}"


# ============== 验证工具 ==============

def is_valid_user_id(user_id) -> bool:
    """验证用户ID是否有效"""
    if not user_id:
        return False
    try:
        str(user_id)
        return True
    except (ValueError, TypeError):
        return False


def is_positive_int(value) -> bool:
    """检查是否为正整数"""
    try:
        n = int(value)
        return n > 0
    except (ValueError, TypeError):
        return False


def clamp(value, min_val, max_val):
    """将值限制在范围内"""
    return max(min_val, min(max_val, value))


# ============== 保留向后兼容的别名 ==============
# 为了兼容现有代码，保留旧函数名
mask_user_id = mask_id  # society_service.py 中使用的是 mask_user_id
