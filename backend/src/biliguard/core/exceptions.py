"""
统一异常体系 - 字节架构师设计
"""

from typing import Any, Dict, Optional
from fastapi import HTTPException, status


class BiliGuardException(Exception):
    """基础异常类"""
    
    def __init__(
        self,
        message: str,
        code: str = "INTERNAL_ERROR",
        status_code: int = 500,
        details: Optional[Dict[str, Any]] = None
    ):
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


class AuthenticationError(BiliGuardException):
    """认证错误"""
    
    def __init__(self, message: str = "认证失败", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="AUTHENTICATION_ERROR",
            status_code=status.HTTP_401_UNAUTHORIZED,
            details=details
        )


class AuthorizationError(BiliGuardException):
    """授权错误"""
    
    def __init__(self, message: str = "权限不足", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="AUTHORIZATION_ERROR",
            status_code=status.HTTP_403_FORBIDDEN,
            details=details
        )


class ValidationError(BiliGuardException):
    """验证错误"""
    
    def __init__(self, message: str = "数据验证失败", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=details
        )


class NotFoundError(BiliGuardException):
    """资源不存在"""
    
    def __init__(self, resource: str = "资源", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=f"{resource}不存在",
            code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
            details=details
        )


class ConflictError(BiliGuardException):
    """资源冲突"""
    
    def __init__(self, message: str = "资源冲突", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="CONFLICT",
            status_code=status.HTTP_409_CONFLICT,
            details=details
        )


# B站API相关异常
class BiliAPIError(BiliGuardException):
    """B站API错误"""
    
    def __init__(
        self,
        message: str = "B站API请求失败",
        api_code: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        self.api_code = api_code
        super().__init__(
            message=message,
            code="BILI_API_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details=details
        )


class BiliAuthError(BiliAPIError):
    """B站认证错误"""
    
    def __init__(self, message: str = "B站账号认证失败", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            api_code=-101,
            details=details
        )
        self.code = "BILI_AUTH_ERROR"
        self.status_code = status.HTTP_401_UNAUTHORIZED


class BiliRateLimitError(BiliAPIError):
    """B站限流错误"""
    
    def __init__(self, message: str = "请求过于频繁", retry_after: int = 60, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            api_code=412,
            details=details
        )
        self.code = "BILI_RATE_LIMIT"
        self.status_code = status.HTTP_429_TOO_MANY_REQUESTS
        self.retry_after = retry_after


class BiliRiskControlError(BiliAPIError):
    """B站风控错误"""
    
    def __init__(self, message: str = "触发风控", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            api_code=-352,
            details=details
        )
        self.code = "BILI_RISK_CONTROL"
        self.status_code = status.HTTP_429_TOO_MANY_REQUESTS


# 业务逻辑异常
class AccountError(BiliGuardException):
    """账号相关错误"""
    
    def __init__(self, message: str = "账号操作失败", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="ACCOUNT_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details
        )


class MonitorError(BiliGuardException):
    """监控服务错误"""
    
    def __init__(self, message: str = "监控操作失败", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="MONITOR_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details
        )


class ReportError(BiliGuardException):
    """举报服务错误"""
    
    def __init__(self, message: str = "举报操作失败", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="REPORT_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details
        )


def exception_to_http_error(exc: BiliGuardException) -> HTTPException:
    """将自定义异常转换为HTTPException"""
    return HTTPException(
        status_code=exc.status_code,
        detail={
            "code": exc.code,
            "message": exc.message,
            "details": exc.details
        }
    )
