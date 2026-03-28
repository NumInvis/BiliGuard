"""
系统设置API
"""

import os
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from biliguard.database.connection import get_db
from biliguard.core.config import settings

router = APIRouter(prefix="/settings", tags=["系统设置"])

# 设置持久化文件路径（存放在后端根目录的 .env 文件中）
_SETTINGS_FILE = Path(__file__).parent.parent.parent.parent.parent / "settings_override.env"


def _read_existing_lines() -> dict:
    """读取已有的持久化配置"""
    lines_map = {}
    if _SETTINGS_FILE.exists():
        try:
            for line in _SETTINGS_FILE.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and '=' in line and not line.startswith('#'):
                    key, _, val = line.partition('=')
                    lines_map[key.strip()] = val.strip()
        except Exception:
            pass
    return lines_map


def _persist_settings(data: dict):
    """将设置持久化到文件，合并不覆盖其他已有配置"""
    existing = _read_existing_lines()
    
    mapping = {
        "monitor_interval":  "MONITOR_INTERVAL_SECONDS",
        "batch_size":        "MONITOR_BATCH_SIZE",
        "comment_pages":     "MONITOR_MAX_COMMENT_PAGES",
        "dry_run":           "REPORT_DRY_RUN",
        "report_interval":   "REPORT_MIN_INTERVAL_SECONDS",
        "llm_api_key":       "LLM_API_KEY",
        "llm_base_url":      "LLM_BASE_URL",
        "llm_model":         "LLM_MODEL",
        "llm_max_tokens":    "LLM_MAX_TOKENS",
        "llm_temperature":   "LLM_TEMPERATURE",
        "llm_timeout":       "LLM_TIMEOUT",
    }
    
    for field, env_key in mapping.items():
        if data.get(field) is not None:
            val = data[field]
            if isinstance(val, bool):
                val = str(val).lower()
            existing[env_key] = str(val)
    
    try:
        lines = [f"{k}={v}" for k, v in existing.items()]
        _SETTINGS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"设置持久化失败: {e}")


class SettingsUpdate(BaseModel):
    monitor_interval: Optional[int] = None
    batch_size: Optional[int] = None
    comment_pages: Optional[int] = None
    dry_run: Optional[bool] = None
    report_interval: Optional[int] = None
    # LLM配置
    llm_api_key: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_model: Optional[str] = None
    llm_max_tokens: Optional[int] = None
    llm_temperature: Optional[float] = None
    llm_timeout: Optional[int] = None


@router.get("")
async def get_settings():
    """获取系统设置（含LLM配置）"""
    return {
        "monitor_interval": settings.monitor.interval_seconds,
        "batch_size": settings.monitor.batch_size,
        "comment_pages": settings.monitor.max_comment_pages,
        "dry_run": settings.report.dry_run,
        "report_interval": settings.report.min_interval_seconds,
        # LLM 配置（返回时隐藏API Key部分字符）
        "llm_api_key": _mask_key(settings.llm.api_key),
        "llm_base_url": settings.llm.base_url,
        "llm_model": settings.llm.model,
        "llm_max_tokens": settings.llm.max_tokens,
        "llm_temperature": settings.llm.temperature,
        "llm_timeout": settings.llm.timeout,
        "llm_enabled": bool(settings.llm.api_key),
    }


def _mask_key(key: str) -> str:
    """隐藏API Key中间部分"""
    if not key:
        return ""
    if len(key) <= 8:
        return "***"
    return key[:4] + "*" * (len(key) - 8) + key[-4:]


@router.post("")
async def update_settings(settings_update: SettingsUpdate):
    """更新系统设置（内存 + 持久化到文件）"""
    changed = {}
    
    if settings_update.monitor_interval is not None:
        settings.monitor.interval_seconds = settings_update.monitor_interval
        changed["monitor_interval"] = settings_update.monitor_interval
    if settings_update.batch_size is not None:
        settings.monitor.batch_size = settings_update.batch_size
        changed["batch_size"] = settings_update.batch_size
    if settings_update.comment_pages is not None:
        settings.monitor.max_comment_pages = settings_update.comment_pages
        changed["comment_pages"] = settings_update.comment_pages
    if settings_update.dry_run is not None:
        settings.report.dry_run = settings_update.dry_run
        changed["dry_run"] = settings_update.dry_run
    if settings_update.report_interval is not None:
        settings.report.min_interval_seconds = settings_update.report_interval
        changed["report_interval"] = settings_update.report_interval
    
    # LLM 配置（只有非空才更新，避免前端空字符串清除已有的key）
    if settings_update.llm_api_key is not None:
        # 不是掩码字符串才更新（前端回传 *** 时忽略）
        if '***' not in settings_update.llm_api_key:
            settings.llm.api_key = settings_update.llm_api_key
            changed["llm_api_key"] = settings_update.llm_api_key
    if settings_update.llm_base_url is not None:
        settings.llm.base_url = settings_update.llm_base_url
        changed["llm_base_url"] = settings_update.llm_base_url
    if settings_update.llm_model is not None:
        settings.llm.model = settings_update.llm_model
        changed["llm_model"] = settings_update.llm_model
    if settings_update.llm_max_tokens is not None:
        settings.llm.max_tokens = settings_update.llm_max_tokens
        changed["llm_max_tokens"] = settings_update.llm_max_tokens
    if settings_update.llm_temperature is not None:
        settings.llm.temperature = settings_update.llm_temperature
        changed["llm_temperature"] = settings_update.llm_temperature
    if settings_update.llm_timeout is not None:
        settings.llm.timeout = settings_update.llm_timeout
        changed["llm_timeout"] = settings_update.llm_timeout
    
    # 持久化到文件
    _persist_settings(changed)

    return {
        "success": True,
        "message": "设置已更新并持久化",
    }
