"""
消息/评论模型 - 阿里后端工程师设计
"""

from datetime import datetime
from enum import Enum
from typing import Optional
from sqlalchemy import String, Integer, Boolean, Text, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from biliguard.models.base import BaseModel


class MessageSource(str, Enum):
    """消息来源"""
    VIDEO_COMMENT = "video_comment"     # 视频评论
    DYNAMIC = "dynamic"                 # 动态内容本身
    DYNAMIC_COMMENT = "dynamic_comment" # 动态下的评论
    LIVE_DANMAKU = "live_danmaku"       # 直播弹幕
    VIDEO_DANMAKU = "video_danmaku"     # 视频弹幕（历史弹幕）
    REPLY = "reply"                     # 回复（子评论）


class MessageStatus(str, Enum):
    """消息状态"""
    PENDING = "pending"                 # 待处理
    MATCHED = "matched"                 # 已命中
    REPORTING = "reporting"             # 举报中（已加入队列，等待执行）
    REPORTED = "reported"               # 已举报
    IGNORED = "ignored"                 # 已忽略
    WHITELISTED = "whitelisted"         # 白名单


class Message(BaseModel):
    """消息/评论模型"""
    
    __tablename__ = "messages"
    
    # 消息来源
    source: Mapped[MessageSource] = mapped_column(
        String(30),
        nullable=False,
        comment="消息来源"
    )
    source_id: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="来源ID(视频AID/动态ID)"
    )
    source_title: Mapped[Optional[str]] = mapped_column(
        String(200),
        nullable=True,
        comment="来源标题"
    )
    
    # 评论信息
    rpid: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="评论ID"
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="评论内容"
    )
    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="内容哈希(去重)"
    )
    
    # 作者信息
    author_uid: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
        comment="作者UID"
    )
    author_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="作者昵称"
    )
    
    # 时间戳
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="评论发布时间"
    )
    
    # 处理状态
    status: Mapped[MessageStatus] = mapped_column(
        String(20),
        default=MessageStatus.PENDING,
        nullable=False,
        comment="处理状态"
    )
    
    # 匹配信息
    is_matched: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否命中关键词"
    )
    matched_keywords: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="命中的关键词"
    )
    is_blacklisted: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否在黑名单"
    )
    
    # 举报信息
    report_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="举报次数"
    )
    last_reported_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="最后举报时间"
    )
    report_results: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="举报结果记录(JSON)"
    )
    
    # 来源链接（用于跳转查看完整内容，包括图片）
    source_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="来源链接（视频/动态/直播间URL）"
    )
    
    # 关联目标
    target_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("monitor_targets.id"),
        nullable=True,
        comment="关联监控目标"
    )
    target: Mapped[Optional["MonitorTarget"]] = relationship("MonitorTarget")
    
    # 关联举报记录
    reports: Mapped[list["ReportRecord"]] = relationship("ReportRecord", back_populates="message")
    
    # 索引
    __table_args__ = (
        Index("idx_message_source", "source", "source_id"),
        Index("idx_message_author", "author_uid"),
        Index("idx_message_status", "status"),
        Index("idx_message_source_status", "source", "status"),  # 组合索引
        Index("idx_message_posted", "posted_at"),
        Index("idx_message_hash", "content_hash"),
    )
