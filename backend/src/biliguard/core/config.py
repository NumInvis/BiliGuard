"""
统一配置管理 - 字节架构师设计
支持多环境配置、热加载、配置验证
"""

from functools import lru_cache
from typing import List, Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseConfig(BaseSettings):
    """数据库配置 - 默认使用SQLite"""
    model_config = SettingsConfigDict(env_prefix="DB_")
    
    # SQLite配置（默认）
    sqlite_path: str = "./biliguard.db"
    
    # PostgreSQL配置（可选）
    host: str = "localhost"
    port: int = 5432
    name: str = "biliguard"
    user: str = "biliguard"
    password: str = ""
    pool_size: int = 20
    max_overflow: int = 10
    use_postgres: bool = False  # 是否使用PostgreSQL
    
    @property
    def url(self) -> str:
        if self.use_postgres:
            return f"postgresql+asyncpg://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"
        else:
            # 使用SQLite
            return f"sqlite+aiosqlite:///{self.sqlite_path}"


class RedisConfig(BaseSettings):
    """Redis配置"""
    model_config = SettingsConfigDict(env_prefix="REDIS_")
    
    host: str = "localhost"
    port: int = 6379
    db: int = 0
    password: Optional[str] = None
    
    @property
    def url(self) -> str:
        auth = f":{self.password}@" if self.password else ""
        return f"redis://{auth}{self.host}:{self.port}/{self.db}"


class BiliAPIConfig(BaseSettings):
    """B站API配置"""
    model_config = SettingsConfigDict(env_prefix="BILI_")
    
    request_timeout: int = 30
    retry_attempts: int = 3
    retry_base_delay: float = 1.0
    retry_max_delay: float = 60.0
    rate_limit_per_minute: int = 60
    wbi_refresh_interval: int = 3600  # WBI签名刷新间隔
    
    # 风控处理配置
    cooldown_on_412: int = 300  # 412风控冷却时间(秒)
    max_failures_before_cooldown: int = 3


class MonitorConfig(BaseSettings):
    """监控配置"""
    model_config = SettingsConfigDict(env_prefix="MONITOR_")
    
    enabled: bool = True
    interval_seconds: int = 30
    batch_size: int = 10
    max_concurrent_tasks: int = 5
    comment_page_size: int = 20
    max_comment_pages: int = 5
    message_retention_days: int = 30


class ReportConfig(BaseSettings):
    """举报配置"""
    model_config = SettingsConfigDict(env_prefix="REPORT_")
    
    enabled: bool = True
    dry_run: bool = False  # 测试模式，不实际举报
    min_interval_seconds: int = 60  # 同评论最小举报间隔
    account_cooldown_seconds: int = 300
    max_reports_per_account_per_hour: int = 50
    
    # 举报理由权重配置
    reason_weights: dict = Field(default_factory=lambda: {
        "2": 1,      # 违法违禁
        "5": 1,      # 赌博诈骗
        "10025": 1,  # 违法信息外链
        "10014": 3,  # 涉政谣言
        "10015": 4,  # 涉社会事件谣言
        "10017": 1,  # 虚假不实信息
        "10018": 6,  # 违规推广
        "52": 4,     # 转载/自制错误
        "10019": 2,  # 其他不规范行为
        "7": 1,      # 人身攻击
        "9": 1,      # 引战
        "3": 1,      # 色情低俗
        "10020": 2,  # 危险行为
        "10021": 1,  # 观感不适
        "6": 1,      # 血腥暴力
        "10000": 1,  # 青少年不良信息
        "10022": 1,  # 其他
    })


class SecurityConfig(BaseSettings):
    """安全配置"""
    model_config = SettingsConfigDict(env_prefix="SECURITY_")
    
    secret_key: str = "your-secret-key-change-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7天
    cookie_encryption_key: str = ""
    
    @field_validator("cookie_encryption_key")
    @classmethod
    def validate_encryption_key(cls, v: str) -> str:
        if v and len(v) >= 32:
            return v
        # 尝试从本地密钥文件读取，确保重启后密钥一致
        import os
        from pathlib import Path
        key_file = Path(__file__).parent.parent.parent.parent / ".secret_key"
        if key_file.exists():
            stored = key_file.read_text().strip()
            if len(stored) >= 32:
                return stored
        # 生成新密钥并持久化
        import secrets
        new_key = secrets.token_urlsafe(32)
        try:
            key_file.write_text(new_key)
            import logging
            logging.getLogger(__name__).warning(
                f"已自动生成Cookie加密密钥并保存至 {key_file}。"
                "建议设置环境变量 SECURITY_COOKIE_ENCRYPTION_KEY 以获得更好的安全性。"
            )
        except Exception:
            pass
        return new_key


class LLMConfig(BaseSettings):
    """LLM 大语言模型配置 - 用于AI智能分析"""
    model_config = SettingsConfigDict(env_prefix="LLM_")

    api_key: str = ""                                           # API密钥（必填）
    base_url: str = "https://api.openai.com/v1"               # API基础URL
    model: str = "gpt-4o-mini"                                  # 模型名称
    max_tokens: int = 4096                                      # 最大输出token
    timeout: int = 60                                           # 请求超时（秒）
    temperature: float = 0.3                                    # 温度（越低越稳定）


class Settings(BaseSettings):
    """全局配置"""
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )
    
    # 应用配置
    app_name: str = "BiliGuard"
    debug: bool = False
    version: str = "2.0.0"
    
    # API配置
    api_host: str = "0.0.0.0"
    api_port: int = 8001
    api_workers: int = 1
    
    # CORS配置
    cors_origins: List[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"])
    
    # 子配置
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    redis: RedisConfig = Field(default_factory=RedisConfig)
    biliapi: BiliAPIConfig = Field(default_factory=BiliAPIConfig)
    monitor: MonitorConfig = Field(default_factory=MonitorConfig)
    report: ReportConfig = Field(default_factory=ReportConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    
    # 日志配置
    log_level: str = "INFO"
    log_format: str = "json"  # json 或 text


@lru_cache()
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()


# 全局配置实例
settings = get_settings()
