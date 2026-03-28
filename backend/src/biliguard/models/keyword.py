"""
关键词模型 - 阿里后端工程师设计
"""

from enum import Enum
from sqlalchemy import String, Integer, Boolean, Index
from sqlalchemy.orm import Mapped, mapped_column

from biliguard.models.base import BaseModel


class KeywordCategory(str, Enum):
    """关键词分类"""
    POLITICAL = "political"         # 政治敏感
    PORNOGRAPHY = "pornography"     # 色情低俗
    VIOLENCE = "violence"           # 暴力血腥
    GAMBLING = "gambling"           # 赌博诈骗
    ABUSE = "abuse"                 # 人身攻击
    SPAM = "spam"                   # 垃圾广告
    OTHER = "other"                 # 其他


class Keyword(BaseModel):
    """关键词模型"""
    
    __tablename__ = "keywords"
    
    # 关键词信息
    text: Mapped[str] = mapped_column(
        String(200),
        unique=True,
        nullable=False,
        comment="关键词文本"
    )
    category: Mapped[KeywordCategory] = mapped_column(
        String(30),
        default=KeywordCategory.OTHER,
        nullable=False,
        comment="分类"
    )
    
    # 匹配配置
    is_regex: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否正则表达式"
    )
    is_case_sensitive: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否区分大小写"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="是否启用"
    )
    
    # 权重和优先级
    weight: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
        comment="权重(用于举报理由选择)"
    )
    priority: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
        comment="优先级(1-10)"
    )
    
    # 统计
    hit_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="命中次数"
    )
    
    # 元数据
    description: Mapped[str] = mapped_column(
        String(500),
        default="",
        nullable=False,
        comment="描述"
    )
    
    # 索引
    __table_args__ = (
        Index("idx_keyword_category", "category"),
        Index("idx_keyword_active", "is_active"),
    )
    
    def record_hit(self):
        """记录命中"""
        self.hit_count += 1
