"""
LLM 智能分析 API — AI 辅助推荐关键词和黑名单

端点说明：
- POST /ai/analyze          分析最近的命中消息，返回推荐
- POST /ai/analyze/target   分析指定监控目标的消息
- POST /ai/apply/keyword    一键采纳关键词推荐
- POST /ai/apply/blacklist  一键采纳黑名单推荐
- GET  /ai/status           获取LLM配置状态
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from biliguard.database.connection import get_db
from biliguard.models.message import Message
from biliguard.models.keyword import Keyword, KeywordCategory
from biliguard.models.blacklist import Blacklist
from biliguard.services.llm_analysis import llm_service

router = APIRouter(prefix="/ai", tags=["AI智能分析"])
logger = logging.getLogger(__name__)


# ==================== 请求体 ====================

class AnalyzeRequest(BaseModel):
    """分析请求"""
    limit: int = 50                      # 分析最近N条命中消息
    target_id: Optional[str] = None     # 指定监控目标（不指定则全局分析）
    include_pending: bool = False        # 是否包含未命中的消息（用于发现新违规模式）
    focus: Optional[str] = None         # 分析重点描述，如"重点关注广告行为"


class ApplyKeywordRequest(BaseModel):
    """采纳关键词推荐"""
    text: str
    is_regex: bool = False
    category: str = "other"
    description: str = ""


class ApplyBlacklistRequest(BaseModel):
    """采纳黑名单推荐"""
    uid: str
    name: str = ""
    reason: str = ""


class BatchApplyRequest(BaseModel):
    """批量采纳"""
    keywords: List[ApplyKeywordRequest] = []
    blacklist_uids: List[ApplyBlacklistRequest] = []


# ==================== 状态查询 ====================

@router.get("/status")
async def get_ai_status():
    """获取AI分析功能状态和配置指引"""
    return {
        "available": llm_service.is_available(),
        "model": getattr(getattr(llm_service, 'model', None), '__str__', lambda: 'N/A')() if llm_service.is_available() else None,
        "base_url": getattr(llm_service, 'base_url', None) if llm_service.is_available() else None,
        "config_guide": {
            "description": "在后端 .env 文件中添加以下配置来启用AI功能",
            "fields": [
                {
                    "key": "LLM_API_KEY",
                    "description": "API密钥",
                    "example": "sk-xxxx（OpenAI）或 你的模型密钥"
                },
                {
                    "key": "LLM_BASE_URL",
                    "description": "API基础URL（默认OpenAI，可改为其他兼容服务）",
                    "example": "https://api.openai.com/v1"
                },
                {
                    "key": "LLM_MODEL",
                    "description": "模型名称",
                    "examples": [
                        "gpt-4o-mini（推荐，性价比高）",
                        "gpt-4o（效果最好）",
                        "qwen-max（通义千问，需改base_url）",
                        "glm-4（智谱清言，需改base_url）",
                        "ollama/llama3（本地部署）"
                    ]
                },
                {
                    "key": "LLM_MAX_TOKENS",
                    "description": "最大输出token数（默认4096）",
                    "example": "4096"
                }
            ],
            "providers": [
                {
                    "name": "OpenAI",
                    "base_url": "https://api.openai.com/v1",
                    "get_key": "https://platform.openai.com/api-keys"
                },
                {
                    "name": "通义千问（阿里云）",
                    "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                    "get_key": "https://dashscope.console.aliyun.com/apiKey",
                    "models": ["qwen-max", "qwen-plus", "qwen-turbo"]
                },
                {
                    "name": "智谱清言（GLM）",
                    "base_url": "https://open.bigmodel.cn/api/paas/v4",
                    "get_key": "https://open.bigmodel.cn/usercenter/apikeys",
                    "models": ["glm-4-plus", "glm-4-flash"]
                },
                {
                    "name": "DeepSeek",
                    "base_url": "https://api.deepseek.com/v1",
                    "get_key": "https://platform.deepseek.com/api_keys",
                    "models": ["deepseek-chat", "deepseek-reasoner"]
                },
                {
                    "name": "本地模型（Ollama）",
                    "base_url": "http://localhost:11434/v1",
                    "get_key": "ollama（无需密钥，填任意字符串）",
                    "models": ["llama3.1", "qwen2.5", "gemma2"]
                }
            ]
        }
    }


# ==================== 分析接口 ====================

@router.post("/analyze")
async def analyze_messages(
    req: AnalyzeRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    AI分析最近的命中消息，推荐关键词和黑名单
    
    分析逻辑：
    1. 从数据库取最近 limit 条命中消息（is_matched=True 或 is_blacklisted=True）
    2. 可选：也包含未命中的消息（帮助发现新的违规模式）
    3. 调用 LLM 分析违规模式
    4. 返回关键词推荐和黑名单推荐，每条带有详细理由和证据链接
    """
    if not llm_service.is_available():
        raise HTTPException(
            status_code=503,
            detail={
                "message": "AI功能未配置，请先在设置中填写LLM API密钥",
                "config_url": "/api/ai/status"
            }
        )

    # 构建查询
    query = select(Message).order_by(Message.created_at.desc())

    if req.target_id:
        query = query.where(Message.target_id == req.target_id)

    if req.include_pending:
        # 包含所有消息，让AI自己判断哪些是违规
        pass
    else:
        # 只分析已命中的消息
        from sqlalchemy import or_
        query = query.where(
            or_(Message.is_matched == True, Message.is_blacklisted == True)
        )

    query = query.limit(req.limit)
    result = await db.execute(query)
    messages = result.scalars().all()

    if not messages:
        return {
            "success": False,
            "message": "没有找到可分析的命中消息，请先启动监控并等待系统发现违规内容",
            "keywords": [],
            "blacklist_uids": [],
            "summary": ""
        }

    # 获取目标信息
    target_info = None
    if req.target_id:
        from biliguard.models.target import MonitorTarget
        target_result = await db.execute(
            select(MonitorTarget).where(MonitorTarget.id == req.target_id)
        )
        target = target_result.scalar_one_or_none()
        if target:
            target_info = f"UP主：{target.name}（UID：{target.uid}）"

    if req.focus:
        target_info = f"{target_info or ''}\n分析重点：{req.focus}"

    # 转换为字典格式
    messages_data = [m.to_dict() for m in messages]

    # 调用LLM分析
    logger.info(f"开始AI分析，样本数量: {len(messages_data)}")
    analysis = await llm_service.analyze_messages(messages_data, target_info)

    if "error" in analysis:
        raise HTTPException(status_code=500, detail=analysis["error"])

    # 标记已存在的关键词和黑名单（避免重复采纳）
    existing_kw_result = await db.execute(select(Keyword.text))
    existing_kw_texts = {row[0] for row in existing_kw_result.all()}

    existing_bl_result = await db.execute(select(Blacklist.uid))
    existing_bl_uids = {row[0] for row in existing_bl_result.all()}

    for kw in analysis.get("keywords", []):
        kw["already_exists"] = kw.get("text", "") in existing_kw_texts

    for bl in analysis.get("blacklist_uids", []):
        bl["already_exists"] = bl.get("uid", "") in existing_bl_uids

    return {
        "success": True,
        "analyzed_count": len(messages_data),
        "summary": analysis.get("summary", ""),
        "keywords": analysis.get("keywords", []),
        "blacklist_uids": analysis.get("blacklist_uids", []),
        "not_recommended": analysis.get("not_recommended", []),
        "message": f"已分析 {len(messages_data)} 条消息，发现 {len(analysis.get('keywords', []))} 个关键词建议和 {len(analysis.get('blacklist_uids', []))} 个黑名单建议"
    }


# ==================== 采纳接口 ====================

@router.post("/apply/keyword")
async def apply_keyword_recommendation(
    req: ApplyKeywordRequest,
    db: AsyncSession = Depends(get_db)
):
    """采纳单条关键词推荐，加入关键词库"""
    if not req.text or not req.text.strip():
        raise HTTPException(status_code=400, detail="关键词不能为空")

    text = req.text.strip()

    # 检查是否已存在
    existing = await db.execute(select(Keyword).where(Keyword.text == text))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"关键词 '{text}' 已存在")

    # 映射分类
    try:
        category = KeywordCategory(req.category)
    except ValueError:
        category = KeywordCategory.OTHER

    keyword = Keyword(
        text=text,
        is_regex=req.is_regex,
        category=category,
        description=req.description or f"由AI推荐 - {req.description}",
        is_active=True
    )
    db.add(keyword)
    await db.commit()
    await db.refresh(keyword)

    return {
        "success": True,
        "message": f"关键词 '{text}' 已添加",
        "keyword": keyword.to_dict()
    }


@router.post("/apply/blacklist")
async def apply_blacklist_recommendation(
    req: ApplyBlacklistRequest,
    db: AsyncSession = Depends(get_db)
):
    """采纳单条黑名单推荐"""
    if not req.uid or not req.uid.strip():
        raise HTTPException(status_code=400, detail="UID不能为空")

    uid = req.uid.strip()
    if not uid.isdigit():
        raise HTTPException(status_code=400, detail="UID必须是纯数字")

    existing = await db.execute(select(Blacklist).where(Blacklist.uid == uid))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"UID {uid} 已在黑名单中")

    blacklist = Blacklist(
        uid=uid,
        name=req.name.strip() if req.name else "",
        reason=req.reason.strip() if req.reason else "AI推荐加入黑名单",
        source="auto"
    )
    db.add(blacklist)
    await db.commit()
    await db.refresh(blacklist)

    return {
        "success": True,
        "message": f"用户 {uid} 已加入黑名单",
        "blacklist": blacklist.to_dict()
    }


@router.post("/apply/batch")
async def batch_apply_recommendations(
    req: BatchApplyRequest,
    db: AsyncSession = Depends(get_db)
):
    """批量采纳关键词和黑名单推荐"""
    results = {
        "keywords_added": [],
        "keywords_skipped": [],
        "blacklist_added": [],
        "blacklist_skipped": []
    }

    # 批量添加关键词
    for kw in req.keywords:
        if not kw.text or not kw.text.strip():
            continue
        text = kw.text.strip()
        existing = await db.execute(select(Keyword).where(Keyword.text == text))
        if existing.scalar_one_or_none():
            results["keywords_skipped"].append(text)
            continue
        try:
            category = KeywordCategory(kw.category)
        except ValueError:
            category = KeywordCategory.OTHER
        keyword = Keyword(
            text=text,
            is_regex=kw.is_regex,
            category=category,
            description=kw.description or "AI推荐",
            is_active=True
        )
        db.add(keyword)
        results["keywords_added"].append(text)

    # 批量添加黑名单
    for bl in req.blacklist_uids:
        if not bl.uid or not bl.uid.strip().isdigit():
            continue
        uid = bl.uid.strip()
        existing = await db.execute(select(Blacklist).where(Blacklist.uid == uid))
        if existing.scalar_one_or_none():
            results["blacklist_skipped"].append(uid)
            continue
        blacklist = Blacklist(
            uid=uid,
            name=bl.name.strip() if bl.name else "",
            reason=bl.reason.strip() if bl.reason else "AI推荐",
            source="auto"
        )
        db.add(blacklist)
        results["blacklist_added"].append(uid)

    await db.commit()

    total_added = len(results["keywords_added"]) + len(results["blacklist_added"])
    return {
        "success": True,
        "total_added": total_added,
        "results": results,
        "message": f"批量采纳完成：新增关键词 {len(results['keywords_added'])} 个，新增黑名单 {len(results['blacklist_added'])} 个"
    }
