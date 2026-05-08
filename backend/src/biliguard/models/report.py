"""
举报记录模型
"""
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, Boolean, ForeignKey, Text
from sqlalchemy.orm import relationship

from biliguard.models.base import Base


class ReportRecord(Base):
    """举报记录"""
    __tablename__ = "report_records"
    
    id = Column(String(36), primary_key=True)
    
    # 举报目标
    target_type = Column(String(20), nullable=False)  # comment/video
    target_id = Column(String(50), nullable=False)    # rpid/aid
    
    # 内容信息
    content = Column(Text, nullable=True)             # 被举报的内容
    author_uid = Column(String(20), nullable=True)    # 被举报者UID
    author_name = Column(String(100), nullable=True)  # 被举报者名称
    
    # 举报信息
    reason = Column(Integer, nullable=False)          # 举报理由代码
    reason_text = Column(String(100), nullable=True)  # 举报理由描述
    
    # 执行信息
    account_id = Column(String(36), ForeignKey("bili_accounts.id"), nullable=True)
    account_uid = Column(String(20), nullable=True)   # 执行举报的账号UID
    
    # 结果
    success = Column(Boolean, default=False)          # 是否成功
    response_code = Column(Integer, nullable=True)    # API返回码
    response_message = Column(String(255), nullable=True)  # API返回消息
    
    # 关联消息
    message_id = Column(String(36), ForeignKey("messages.id"), nullable=True)
    
    # 时间戳
    created_at = Column(DateTime, default=datetime.now)
    
    # 关系
    message = relationship("Message", back_populates="reports")
    account = relationship("BiliAccount", back_populates="reports")
    
    def to_dict(self):
        """转换为字典"""
        return {
            "id": self.id,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "content": self.content,
            "author_uid": self.author_uid,
            "author_name": self.author_name,
            "reason": self.reason,
            "reason_text": self.reason_text,
            "account_uid": self.account_uid,
            "success": self.success,
            "response_code": self.response_code,
            "response_message": self.response_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
