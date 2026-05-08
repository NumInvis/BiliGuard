"""
LLM 智能分析服务 — AI 辅助关键词/黑名单推荐

设计理念：
1. 分析最近N条被标记的消息，提取违规模式
2. LLM给出推荐关键词，并提供具体理由（含消息来源链接）
3. 推荐黑名单UID，说明该用户的违规历史
4. 用户可一键采纳推荐，也可忽略

支持的LLM后端（通过配置切换）：
- OpenAI/Azure OpenAI（标准Chat Completions API）
- 任何兼容 OpenAI 格式的本地模型（Ollama、LM Studio等）
- 也可通过 base_url 接入国内大模型（如通义千问、智谱等）
"""

import json
import logging
from typing import Any, Dict, List, Optional

import httpx

from biliguard.core.config import settings

logger = logging.getLogger(__name__)


ANALYSIS_SYSTEM_PROMPT = """你是一个B站内容审核专家，负责分析违规评论模式，帮助运营人员提炼关键词和识别违规用户。

你的任务：
1. 分析提供的违规评论样本
2. 提炼出具有普适性的关键词/正则表达式，使未来能自动拦截类似内容
3. 识别出频繁违规的用户（UID），建议加入黑名单
4. 每条建议必须附上具体理由和可追溯的证据（评论ID或动态ID链接）

输出格式严格按照以下JSON结构，不要输出任何额外文字：
{
  "summary": "本次分析的总体情况描述（2-3句话）",
  "keywords": [
    {
      "text": "关键词文本或正则表达式",
      "is_regex": false,
      "category": "spam|abuse|political|porn|violence|gambling|other",
      "reason": "推荐该关键词的详细理由，说明它能匹配什么类型的违规内容",
      "evidence": [
        {
          "content": "触发该关键词的原始评论内容片段",
          "source_url": "https://www.bilibili.com/video/...",  // 视频链接或动态链接
          "author": "评论者昵称"
        }
      ],
      "estimated_hit_rate": "预计命中率描述，如：高（当前样本中有X条类似内容）"
    }
  ],
  "blacklist_uids": [
    {
      "uid": "用户UID字符串",
      "name": "用户昵称",
      "reason": "建议拉黑的详细理由，包括违规次数、违规类型",
      "evidence": [
        {
          "content": "该用户的违规评论内容",
          "source_url": "https://www.bilibili.com/video/...",
          "timestamp": "发布时间"
        }
      ],
      "severity": "high|medium|low"
    }
  ],
  "not_recommended": [
    {
      "item": "不建议添加的关键词或UID",
      "reason": "不建议的理由（如：太宽泛会误伤正常评论，或者该用户只是偶发违规）"
    }
  ]
}"""


class LLMAnalysisService:
    """LLM 智能分析服务"""

    def __init__(self):
        if not settings.llm.api_key:
            logger.info("LLM 未配置（LLM_API_KEY 为空），智能分析功能不可用")

    def is_available(self) -> bool:
        """动态检查 LLM 是否可用（支持运行时通过设置页热更新）"""
        return bool(settings.llm.api_key)

    @property
    def api_key(self) -> str:
        return settings.llm.api_key

    @property
    def base_url(self) -> str:
        return settings.llm.base_url

    @property
    def model(self) -> str:
        return settings.llm.model

    @property
    def max_tokens(self) -> int:
        return settings.llm.max_tokens

    @property
    def timeout(self) -> int:
        return settings.llm.timeout

    async def analyze_messages(
        self,
        messages: List[Dict[str, Any]],
        target_info: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        分析消息列表，返回关键词和黑名单推荐
        
        Args:
            messages: 消息列表，每条包含 content, author_uid, author_name, source_id, source, matched_keywords 等
            target_info: 监控目标信息（可选），如 "UP主：某某某，主要内容为..."
        
        Returns:
            分析结果，包含 keywords 推荐和 blacklist_uids 推荐
        """
        if not self.is_available():
            return {
                "error": "LLM未配置，请在设置页面填写API密钥和模型配置",
                "keywords": [],
                "blacklist_uids": []
            }

        if not messages:
            return {
                "error": "没有可分析的消息",
                "keywords": [],
                "blacklist_uids": []
            }

        # 构建分析内容
        user_content = self._build_analysis_prompt(messages, target_info)

        try:
            result = await self._call_llm(user_content)
            # 后处理：补充完整的B站链接
            result = self._enrich_evidence_urls(result, messages)
            return result
        except Exception as e:
            logger.error(f"LLM分析失败: {e}")
            return {
                "error": f"AI分析失败: {str(e)}",
                "keywords": [],
                "blacklist_uids": []
            }

    def _build_analysis_prompt(
        self,
        messages: List[Dict[str, Any]],
        target_info: Optional[str]
    ) -> str:
        """构建分析提示词"""
        lines = []

        if target_info:
            lines.append(f"【监控目标信息】\n{target_info}\n")

        lines.append(f"【待分析消息样本】（共 {len(messages)} 条）\n")

        for i, msg in enumerate(messages[:100], 1):  # 最多100条
            source = msg.get("source", "")
            source_id = msg.get("source_id", "")
            rpid = msg.get("rpid", "")
            author = msg.get("author_name", "未知")
            uid = msg.get("author_uid", "")
            content = msg.get("content", "")
            matched_kw = msg.get("matched_keywords", "")
            is_blacklisted = msg.get("is_blacklisted", False)

            # 构建来源链接
            if source == "video_comment":
                source_url = f"https://www.bilibili.com/video/av{source_id}/#reply{rpid}"
            elif source == "dynamic":
                source_url = f"https://t.bilibili.com/{source_id}"
            else:
                source_url = f"来源:{source}/{source_id}"

            flag = ""
            if matched_kw:
                flag += f" [命中关键词:{matched_kw}]"
            if is_blacklisted:
                flag += " [黑名单用户]"

            lines.append(
                f"{i}. 【{author}(UID:{uid})】{flag}\n"
                f"   内容：{content[:200]}\n"
                f"   链接：{source_url}\n"
            )

        lines.append("\n请基于以上样本，给出关键词推荐和黑名单推荐。注意：")
        lines.append("- 关键词要有普适性，能覆盖同类违规但不能过于宽泛导致误判")
        lines.append("- 黑名单用户必须有明确的多次或严重违规证据")
        lines.append("- 对于不确定的情况，宁可不推荐，附说明在 not_recommended 里")

        return "\n".join(lines)

    async def _call_llm(self, user_content: str) -> Dict[str, Any]:
        """调用LLM API"""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": ANALYSIS_SYSTEM_PROMPT},
                {"role": "user", "content": user_content}
            ],
            "max_tokens": self.max_tokens,
            "temperature": 0.3,  # 低temperature保证输出稳定性
            "response_format": {"type": "json_object"},  # 强制JSON输出（OpenAI支持）
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload
            )

            if resp.status_code != 200:
                error_text = resp.text[:500]
                raise ValueError(f"LLM API返回错误 {resp.status_code}: {error_text}")

            data = resp.json()
            content = data["choices"][0]["message"]["content"]

            try:
                result = json.loads(content)
            except json.JSONDecodeError:
                # 尝试提取JSON块
                import re
                json_match = re.search(r'\{.*\}', content, re.DOTALL)
                if json_match:
                    result = json.loads(json_match.group())
                else:
                    raise ValueError(f"LLM返回的内容不是有效JSON: {content[:200]}")

            return result

    def _enrich_evidence_urls(
        self,
        result: Dict[str, Any],
        original_messages: List[Dict]
    ) -> Dict[str, Any]:
        """补充证据链接（LLM可能生成不完整的链接，这里从原始数据中补充）"""
        # 建立内容到消息的快速索引
        content_to_msg = {}
        for msg in original_messages:
            key = msg.get("content", "")[:50]
            content_to_msg[key] = msg

        # 补充关键词证据
        for kw in result.get("keywords", []):
            for evidence in kw.get("evidence", []):
                if not evidence.get("source_url") or "bilibili.com" not in evidence.get("source_url", ""):
                    # 尝试从原始消息找到匹配的链接
                    ev_content = evidence.get("content", "")[:50]
                    if ev_content in content_to_msg:
                        msg = content_to_msg[ev_content]
                        source = msg.get("source", "")
                        source_id = msg.get("source_id", "")
                        rpid = msg.get("rpid", "")
                        if source == "video_comment":
                            evidence["source_url"] = f"https://www.bilibili.com/video/av{source_id}/#reply{rpid}"
                        elif source == "dynamic":
                            evidence["source_url"] = f"https://t.bilibili.com/{source_id}"

        return result


# 全局实例
llm_service = LLMAnalysisService()
