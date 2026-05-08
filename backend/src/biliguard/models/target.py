"""
监控目标模型 - 阿里后端工程师设计
"""

from datetime import datetime
from enum import Enum
from typing import Optional
from sqlalchemy import String, Integer, Boolean, DateTime, Text, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from biliguard.models.base import BaseModel


class TargetType(str, Enum):
    """目标类型"""
    USER = "user"               # 用户
    VIDEO = "video"             # 视频
    DYNAMIC = "dynamic"         # 动态
    LIVE = "live"               # 直播间


class TargetStatus(str, Enum):
    """目标状态"""
    ACTIVE = "active"           # 监控中
    PAUSED = "paused"           # 已暂停
    COMPLETED = "completed"     # 已完成
    ERROR = "error"             # 错误


class MonitorTarget(BaseModel):
    """监控目标模型"""
    
    __tablename__ = "monitor_targets"
    
    # 目标信息
    uid: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
        comment="目标UID"
    )
    target_type: Mapped[TargetType] = mapped_column(
        String(20),
        default=TargetType.USER,
        nullable=False,
        comment="目标类型"
    )
    name: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="目标名称"
    )
    
    # 监控配置
    status: Mapped[TargetStatus] = mapped_column(
        String(20),
        default=TargetStatus.ACTIVE,
        nullable=False,
        comment="监控状态"
    )
    monitor_video: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="监控视频"
    )
    monitor_dynamic: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="监控动态"
    )
    monitor_live: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="监控直播"
    )
    
    # 监控参数
    check_interval: Mapped[int] = mapped_column(
        Integer,
        default=30,
        nullable=False,
        comment="检查间隔(秒)"
    )
    max_videos: Mapped[int] = mapped_column(
        Integer,
        default=20,
        nullable=False,
        comment="最大监控视频数"
    )
    max_comment_pages: Mapped[int] = mapped_column(
        Integer,
        default=5,
        nullable=False,
        comment="最大评论页数"
    )
    
    # 状态追踪
    last_check_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="最后检查时间"
    )
    last_content_id: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="最后处理的内容ID"
    )
    total_checks: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="总检查次数"
    )
    total_comments: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="总获取评论数"
    )
    total_matches: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="总命中数"
    )
    
    # 错误处理
    error_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="连续错误次数"
    )
    last_error: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="最后错误信息"
    )
    
    # 元数据
    description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="描述"
    )
    tags: Mapped[Optional[str]] = mapped_column(
        String(200),
        nullable=True,
        comment="标签(逗号分隔)"
    )
    
    # 索引
    __table_args__ = (
        Index("idx_target_uid", "uid", "target_type"),
        Index("idx_target_status", "status"),
        Index("idx_target_last_check", "last_check_at"),
    )
    
    def should_check(self) -> bool:
        """判断是否应该检查"""
        if self.status != TargetStatus.ACTIVE:
            return False
        if not self.last_check_at:
            return True
        elapsed = (datetime.now() - self.last_check_at).total_seconds()
        return elapsed >= self.check_interval
    
    def record_check(self, comment_count: int = 0, match_count: int = 0):
        """记录检查"""
        self.last_check_at = datetime.now()
        self.total_checks += 1
        self.total_comments += comment_count
        self.total_matches += match_count
        self.error_count = 0
        self.last_error = None
    
    def record_error(self, error: str):
        """记录错误"""
        self.error_count += 1
        self.last_error = error
        if self.error_count >= 5:
            self.status = TargetStatus.ERROR
