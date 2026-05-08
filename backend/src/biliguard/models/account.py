"""
账号模型 - 阿里后端工程师设计
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from sqlalchemy import String, Integer, Boolean, Text, DateTime, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from biliguard.models.base import BaseModel


class AccountStatus(str, Enum):
    """账号状态"""
    ACTIVE = "active"           # 正常
    INACTIVE = "inactive"       # 未激活
    COOLDOWN = "cooldown"       # 冷却中
    INVALID = "invalid"         # 已失效
    SUSPENDED = "suspended"     # 已暂停


class AccountType(str, Enum):
    """账号类型"""
    NORMAL = "normal"           # 普通账号
    VIP = "vip"                 # 大会员
    BOT = "bot"                 # 机器人账号


class BiliAccount(BaseModel):
    """B站账号模型"""
    
    __tablename__ = "bili_accounts"
    
    # 账号信息
    uid: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        index=True,
        nullable=False,
        comment="B站UID"
    )
    username: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="用户名"
    )
    
    # Cookie信息 (加密存储)
    encrypted_cookies: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="加密后的Cookie"
    )
    
    # 状态管理
    status: Mapped[AccountStatus] = mapped_column(
        String(20),
        default=AccountStatus.ACTIVE,
        nullable=False,
        comment="账号状态"
    )
    account_type: Mapped[AccountType] = mapped_column(
        String(20),
        default=AccountType.NORMAL,
        nullable=False,
        comment="账号类型"
    )
    
    # 风控管理
    cooldown_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="冷却截止时间"
    )
    failure_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="连续失败次数"
    )
    last_used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="最后使用时间"
    )
    
    # 使用统计
    total_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="总请求次数"
    )
    total_reports: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="总举报次数"
    )
    reports_today: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="今日举报次数"
    )
    reports_reset_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="举报计数重置时间"
    )
    
    # 优先级和权重
    priority: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
        comment="优先级(1-10)"
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否主账号"
    )
    
    # 元数据
    level: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="账号等级"
    )
    face_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="头像URL"
    )
    
    # 关联举报记录
    reports: Mapped[list["ReportRecord"]] = relationship("ReportRecord", back_populates="account")
    
    # 索引
    __table_args__ = (
        Index("idx_account_status", "status"),
        Index("idx_account_cooldown", "cooldown_until"),
    )
    
    def is_available(self) -> bool:
        """检查账号是否可用"""
        if self.status != AccountStatus.ACTIVE:
            return False
        if self.cooldown_until and self.cooldown_until > datetime.now(timezone.utc):
            return False
        return True
    
    def is_in_cooldown(self) -> bool:
        """检查是否在冷却中"""
        if self.cooldown_until and self.cooldown_until > datetime.now(timezone.utc):
            return True
        return False
    
    def record_usage(self):
        """记录使用"""
        self.total_requests += 1
        self.last_used_at = datetime.now(timezone.utc)
    
    def record_report(self):
        """记录举报"""
        self.total_reports += 1
        self.reports_today += 1
        self.record_usage()
    
    def set_cooldown(self, seconds: int):
        """设置冷却"""
        from datetime import timedelta
        self.cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=seconds)
        self.status = AccountStatus.COOLDOWN
    
    def reset_daily_stats(self):
        """重置每日统计"""
        self.reports_today = 0
        self.reports_reset_at = datetime.now(timezone.utc)
