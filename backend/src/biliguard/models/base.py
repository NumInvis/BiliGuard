"""
数据模型基础 - 阿里后端工程师设计
统一的数据模型基类和混合类
"""

from datetime import datetime
from typing import Any, Dict
from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
import uuid


class Base(DeclarativeBase):
    """SQLAlchemy基础模型"""
    
    # 通用JSON类型转换
    type_annotation_map = {
        datetime: DateTime(timezone=True)
    }


class TimestampMixin:
    """时间戳混合类"""
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )


class SoftDeleteMixin:
    """软删除混合类"""
    
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )
    is_deleted: Mapped[bool] = mapped_column(
        default=False,
        nullable=False
    )


class UUIDMixin:
    """UUID主键混合类"""
    
    id: Mapped[str] = mapped_column(
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True
    )


class AuditMixin:
    """审计字段混合类"""
    
    created_by: Mapped[str | None] = mapped_column(
        nullable=True,
        comment="创建者"
    )
    updated_by: Mapped[str | None] = mapped_column(
        nullable=True,
        comment="更新者"
    )


class BaseModel(Base, UUIDMixin, TimestampMixin):
    """完整基础模型"""
    
    __abstract__ = True
    
    def to_dict(self, exclude: set | None = None) -> Dict[str, Any]:
        """转换为字典"""
        exclude = exclude or set()
        result = {}
        for column in self.__table__.columns:
            if column.name not in exclude:
                value = getattr(self, column.name)
                if isinstance(value, datetime):
                    value = value.isoformat()
                result[column.name] = value
        return result
    
    def __repr__(self) -> str:
        """字符串表示"""
        attrs = [f"{k}={v}" for k, v in self.to_dict().items() if k != "id"]
        return f"<{self.__class__.__name__}(id={self.id}, {', '.join(attrs)})>"
