"""
黑名单模型 - 阿里后端工程师设计
"""

from sqlalchemy import String, Text, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from biliguard.models.base import BaseModel


class Blacklist(BaseModel):
    """黑名单模型"""
    
    __tablename__ = "blacklist"
    
    # 用户信息
    uid: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False,
        comment="B站UID"
    )
    name: Mapped[str] = mapped_column(
        String(100),
        default="",
        nullable=False,
        comment="用户名"
    )
    
    # 封禁信息
    reason: Mapped[str] = mapped_column(
        Text,
        default="",
        nullable=False,
        comment="封禁原因"
    )
    evidence: Mapped[str] = mapped_column(
        Text,
        default="",
        nullable=False,
        comment="证据截图/链接"
    )
    
    # 来源
    source: Mapped[str] = mapped_column(
        String(50),
        default="manual",
        nullable=False,
        comment="来源(manual/auto/import)"
    )
    
    # 统计
    hit_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="命中次数"
    )
    
    # 索引
    __table_args__ = (
        Index("idx_blacklist_uid", "uid"),
    )
    
    def record_hit(self):
        """记录命中"""
        self.hit_count += 1
