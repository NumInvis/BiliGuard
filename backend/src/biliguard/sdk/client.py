"""
Bilibili API SDK - 统一封装
整合所有项目的B站API调用逻辑
"""

import asyncio
import hashlib
import json
import re
import time
import urllib.parse
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass, field
import logging

import httpx

from biliguard.core.exceptions import BiliAPIError, BiliAuthError
from biliguard.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    """视频信息"""
    aid: int
    bvid: str
    title: str
    mid: int
    author: str
    comment_count: int
    created: datetime
    description: str = ""


@dataclass
class CommentInfo:
    """评论信息"""
    rpid: int
    oid: int
    type: int
    mid: int
    content: str
    uname: str
    ctime: datetime
    parent: int = 0


@dataclass
class DynamicInfo:
    """动态信息"""
    dynamic_id: str
    type: str
    mid: int
    uname: str
    content: str
    timestamp: datetime
    pics: List[str]
    orig_dynamic: Optional[Dict] = None


@dataclass
class LiveInfo:
    """直播信息"""
    room_id: int
    uid: int
    uname: str
    title: str
    live_status: int  # 0: 未开播, 1: 直播中, 2: 轮播中
    online: int


@dataclass
class DanmakuInfo:
    """弹幕信息"""
    dm_id: str
    oid: int
    mid: int
    uname: str
    content: str
    ctime: datetime


@dataclass
class BiliResponse:
    code: int
    message: str
    data: Any
    raw: Dict[str, Any]


class CookieManager:
    """Cookie管理器 - 加密存储"""

    def __init__(self, encryption_key: str):
        from cryptography.fernet import Fernet
        import base64
        import hashlib

        key_hash = hashlib.sha256(encryption_key.encode()).digest()
        key_b64 = base64.urlsafe_b64encode(key_hash)
        self.cipher = Fernet(key_b64)

    def encrypt(self, cookies: str) -> str:
        """加密Cookie"""
        return self.cipher.encrypt(cookies.encode()).decode()

    def decrypt(self, encrypted: str) -> str:
        """解密Cookie"""
        return self.cipher.decrypt(encrypted.encode()).decode()

    @staticmethod
    def parse_cookies(cookie_str: str) -> Dict[str, str]:
        """解析Cookie字符串"""
        cookies = {}
        for item in cookie_str.split(';'):
            item = item.strip()
            if '=' in item:
                key, value = item.split('=', 1)
                cookies[key.strip()] = value.strip()
        return cookies


class WbiSigner:
    """WBI签名器 - 参考AsoulGuard实现"""

    MIXIN_KEY_ENC_TAB = [
        46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
        27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
        37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
        22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52
    ]

    def __init__(self):
        self._img_key: Optional[str] = None
        self._sub_key: Optional[str] = None
        self._expires_at: float = 0

    def _build_mixin_key(self, img_key: str, sub_key: str) -> str:
        source = img_key + sub_key
        result = []
        for i in self.MIXIN_KEY_ENC_TAB:
            if i < len(source):
                result.append(source[i])
            if len(result) >= 32:
                break
        return ''.join(result)

    def _filter_value(self, value: str) -> str:
        for char in ['!', "'", '(', ')', '*']:
            value = value.replace(char, '')
        return value

    async def get_wbi_keys(self, client: httpx.AsyncClient) -> Tuple[str, str]:
        import time as time_module
        if time_module.time() < self._expires_at and self._img_key and self._sub_key:
            return self._img_key, self._sub_key

        resp = await client.get(
            "https://api.bilibili.com/x/web-interface/nav",
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://www.bilibili.com",
            }
        )
        data = resp.json()

        if data.get("code") not in [0, -101]:
            raise BiliAPIError(f"获取WBI密钥失败: {data.get('message')}")

        wbi_img = data.get("data", {}).get("wbi_img", {})
        img_url = wbi_img.get("img_url", "")
        sub_url = wbi_img.get("sub_url", "")

        self._img_key = img_url.split('/')[-1].split('.')[0] if img_url else ""
        self._sub_key = sub_url.split('/')[-1].split('.')[0] if sub_url else ""
        self._expires_at = time_module.time() + 1800

        return self._img_key, self._sub_key

    async def sign(self, client: httpx.AsyncClient, params: Dict[str, Any]) -> Dict[str, Any]:
        img_key, sub_key = await self.get_wbi_keys(client)

        signed_params = {k: self._filter_value(str(v)) for k, v in params.items()}
        signed_params['wts'] = str(int(time.time()))

        ordered = sorted(signed_params.items(), key=lambda x: x[0])
        query = '&'.join([f'{k}={urllib.parse.quote(str(v), safe="")}' for k, v in ordered])

        mixin_key = self._build_mixin_key(img_key, sub_key)
        w_rid = hashlib.md5((query + mixin_key).encode()).hexdigest()

        signed_params['w_rid'] = w_rid
        return signed_params


class BiliClient:
    """B站API客户端"""

    BASE_URL = "https://api.bilibili.com"

    def __init__(self, cookies: Optional[str] = None):
        self.cookies = cookies or ""
        self.cookie_manager = CookieManager(settings.security.cookie_encryption_key)
        self.wbi_signer = WbiSigner()
        self._client: Optional[httpx.AsyncClient] = None
        self._failure_count = 0

    async def __aenter__(self):
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.biliapi.request_timeout),
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._client:
            await self._client.aclose()

    @property
    def client(self) -> httpx.AsyncClient:
        if not self._client:
            raise RuntimeError("Client not initialized. Use async context manager.")
        return self._client

    def _get_headers(self, referer: str = None) -> Dict[str, str]:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Connection": "keep-alive",
            "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        }

        if referer:
            headers["Referer"] = referer
            headers["Origin"] = referer.split("/")[0] + "//" + referer.split("/")[2]
        else:
            headers["Referer"] = "https://www.bilibili.com"
            headers["Origin"] = "https://www.bilibili.com"

        if self.cookies:
            headers["Cookie"] = self.cookies
        return headers

    def _parse_response(self, resp: httpx.Response) -> BiliResponse:
        """解析B站API响应，健壮处理各种编码/压缩情况"""
        try:
            # httpx 会自动处理 gzip/br 解压缩，但某些情况下需要手动处理
            data = resp.json()
        except Exception:
            # 尝试手动解码：先获取原始bytes，再尝试各种编码
            raw_bytes = resp.content
            # 如果是gzip压缩，手动解压
            if raw_bytes[:2] == b'\x1f\x8b':
                import gzip
                try:
                    raw_bytes = gzip.decompress(raw_bytes)
                except Exception:
                    pass
            # 尝试多种编码
            text = None
            for encoding in ('utf-8', 'gbk', 'gb2312', 'utf-8-sig'):
                try:
                    text = raw_bytes.decode(encoding)
                    break
                except (UnicodeDecodeError, LookupError):
                    continue
            if text is None:
                text = raw_bytes.decode('utf-8', errors='replace')
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                logger.error(f"B站API返回非JSON响应: status={resp.status_code}, content={text[:200]}")
                raise BiliAPIError(f"API返回非JSON响应: {text[:100]}") from e

        return BiliResponse(
            code=data.get("code", -1),
            message=data.get("message", ""),
            data=data.get("data"),
            raw=data
        )

    async def get(self, path: str, params: Dict[str, Any] = None, base_url: str = None) -> BiliResponse:
        url = f"{base_url or self.BASE_URL}{path}"
        last_err: Exception = RuntimeError("未知错误")
        for attempt in range(1, settings.biliapi.retry_attempts + 1):
            try:
                resp = await self.client.get(url, params=params, headers=self._get_headers())
                return self._parse_response(resp)
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_err = e
                if attempt < settings.biliapi.retry_attempts:
                    wait = min(settings.biliapi.retry_base_delay * (2 ** (attempt - 1)), settings.biliapi.retry_max_delay)
                    logger.warning(f"GET {path} 请求失败(第{attempt}次), {wait:.1f}s后重试: {e}")
                    await asyncio.sleep(wait)
        raise BiliAPIError(f"请求失败(已重试{settings.biliapi.retry_attempts}次): {last_err}")

    async def post(self, path: str, data: Dict[str, Any] = None, params: Dict[str, Any] = None, base_url: str = None) -> BiliResponse:
        url = f"{base_url or self.BASE_URL}{path}"
        last_err: Exception = RuntimeError("未知错误")
        for attempt in range(1, settings.biliapi.retry_attempts + 1):
            try:
                resp = await self.client.post(url, data=data, params=params, headers=self._get_headers())
                return self._parse_response(resp)
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_err = e
                if attempt < settings.biliapi.retry_attempts:
                    wait = min(settings.biliapi.retry_base_delay * (2 ** (attempt - 1)), settings.biliapi.retry_max_delay)
                    logger.warning(f"POST {path} 请求失败(第{attempt}次), {wait:.1f}s后重试: {e}")
                    await asyncio.sleep(wait)
        raise BiliAPIError(f"请求失败(已重试{settings.biliapi.retry_attempts}次): {last_err}")

    # ==================== 账号相关API ====================

    async def get_user_info(self) -> Dict[str, Any]:
        resp = await self.get("/x/space/myinfo")
        if resp.code == -101:
            raise BiliAuthError("未登录或Cookie无效")
        if resp.code != 0:
            raise BiliAPIError(f"获取用户信息失败: {resp.message}")
        return resp.data

    async def get_user_card(self, mid: int) -> Dict[str, Any]:
        resp = await self.get("/x/web-interface/card", params={"mid": mid})
        if resp.code != 0:
            raise BiliAPIError(f"获取用户卡片失败: {resp.message}")
        return resp.data.get("card", {})

    async def get_user_space_info(self, mid: int) -> Dict[str, Any]:
        params = {"mid": mid}
        signed_params = await self.wbi_signer.sign(self.client, params)
        resp = await self.get("/x/space/wbi/acc/info", params=signed_params)
        if resp.code != 0:
            raise BiliAPIError(f"获取用户信息失败: {resp.message}")
        return resp.data

    async def validate_cookie(self) -> bool:
        """验证Cookie是否有效，失败时返回False而非抛出异常"""
        try:
            await self.get_user_info()
            return True
        except BiliAuthError:
            return False
        except Exception as e:
            logger.warning(f"Cookie验证时发生异常: {e}")
            return False

    # ==================== 视频相关API ====================

    async def get_user_videos(self, mid: int, page_size: int = 30, page: int = 1) -> List[VideoInfo]:
        """获取用户视频列表 - 使用WBI签名"""
        videos = []

        params = {
            "mid": mid,
            "ps": min(page_size, 30),
            "pn": page,
            "order": "pubdate",
            "order_avoided": "true"
        }

        signed_params = await self.wbi_signer.sign(self.client, params)

        resp = await self.client.get(
            f"{self.BASE_URL}/x/space/wbi/arc/search",
            params=signed_params,
            headers=self._get_headers(f"https://space.bilibili.com/{mid}")
        )

        data = resp.json()
        code = data.get("code", -1)

        if code != 0:
            raise BiliAPIError(f"获取视频列表失败: code={code}, msg={data.get('message')}")

        vlist = data.get("data", {}).get("list", {}).get("vlist", []) or []
        for item in vlist:
            aid = item.get("aid")
            if aid:
                videos.append(VideoInfo(
                    aid=aid,
                    bvid=item.get("bvid", ""),
                    title=item.get("title", ""),
                    mid=item.get("mid", 0),
                    author=item.get("author", ""),
                    comment_count=item.get("comment", 0),
                    created=datetime.fromtimestamp(item.get("created", 0)),
                    description=item.get("description", "")
                ))

        return videos

    async def get_video_comments(self, oid: int, type_: int = 1, page: int = 1, page_size: int = 20) -> List[CommentInfo]:
        """获取视频/动态评论（使用B站新版评论API /x/v2/reply/main）
        
        重要说明：
        - 新版API翻页通过 cursor.next 字段，不是偏移量
        - page 参数在此函数中是第几轮请求（1-based），通过 cursor_next_val 传递
        - 外部代码应使用 get_all_video_comments() 获取全量评论
        """
        # 新版API cursor.next 翻页：第1页固定传0，后续页传上一页返回的 cursor.next 值
        # 注意：page 参数在此作为 cursor_next 的直接传入值（由 get_all_video_comments 维护）
        next_val = 0 if page == 1 else page  # page==1时传0，否则外部传入的是cursor.next值
        
        resp = await self.get(
            "/x/v2/reply/main",
            params={
                "type": type_,
                "oid": oid,
                "mode": 3,   # 3=按时间排序（最新评论优先监控）
                "ps": min(page_size, 20),
                "next": next_val,
            }
        )

        if resp.code != 0:
            # 降级到旧版API
            resp = await self.get(
                "/x/v2/reply",
                params={
                    "type": type_,
                    "oid": oid,
                    "pn": page,
                    "ps": min(page_size, 20),
                    "sort": 0,   # 0=最新，不能用2(热评模式只有3条)
                }
            )
            if resp.code != 0:
                raise BiliAPIError(f"获取评论失败: {resp.message}")

        return self._parse_comment_response(resp, oid, type_)

    def _parse_comment_response(self, resp, oid: int, type_: int) -> List[CommentInfo]:
        """解析评论响应数据"""
        data = resp.data or {}
        replies = data.get("replies", []) or []
        top_replies = data.get("top_replies", []) or []
        
        all_replies = list(top_replies) + list(replies)
        comments = []
        for rp in all_replies:
            if not rp:
                continue
            member = rp.get("member", {})
            content = rp.get("content", {})
            ctime = rp.get("ctime", 0)
            comments.append(CommentInfo(
                rpid=rp.get("rpid", 0),
                oid=rp.get("oid", oid),
                type=rp.get("type", type_),
                mid=rp.get("mid", 0),
                content=content.get("message", ""),
                uname=member.get("uname", ""),
                ctime=datetime.fromtimestamp(ctime) if ctime else datetime.now(),
                parent=rp.get("parent", 0)
            ))
            # 同时抓取楼中楼回复
            sub_replies = rp.get("replies", []) or []
            for sub_rp in sub_replies:
                sub_member = sub_rp.get("member", {})
                sub_content = sub_rp.get("content", {})
                sub_ctime = sub_rp.get("ctime", 0)
                comments.append(CommentInfo(
                    rpid=sub_rp.get("rpid", 0),
                    oid=sub_rp.get("oid", oid),
                    type=sub_rp.get("type", type_),
                    mid=sub_rp.get("mid", 0),
                    content=sub_content.get("message", ""),
                    uname=sub_member.get("uname", ""),
                    ctime=datetime.fromtimestamp(sub_ctime) if sub_ctime else datetime.now(),
                    parent=sub_rp.get("parent", 0)
                ))
        return comments

    async def get_all_video_comments(self, oid: int, type_: int = 1, max_pages: int = 5, page_size: int = 20) -> List[CommentInfo]:
        """获取视频全量评论 - 使用 cursor.next 正确翻页
        
        B站新版API翻页逻辑：
        - 第1页: next=0
        - 后续页: next = 上一页 cursor.next 的值
        - 直到 cursor.is_end=True 或 cursor.next==0
        """
        all_comments = []
        next_cursor = 0  # 第一页传0
        
        for page_num in range(1, max_pages + 1):
            try:
                resp = await self.get(
                    "/x/v2/reply/main",
                    params={
                        "type": type_,
                        "oid": oid,
                        "mode": 3,   # 时间排序
                        "ps": min(page_size, 20),
                        "next": next_cursor,
                    }
                )
                
                if resp.code != 0:
                    # 降级到旧版API
                    resp = await self.get(
                        "/x/v2/reply",
                        params={
                            "type": type_,
                            "oid": oid,
                            "pn": page_num,
                            "ps": min(page_size, 20),
                            "sort": 0,
                        }
                    )
                    if resp.code != 0:
                        break
                    # 旧版API没有cursor，按数量判断
                    page_comments = self._parse_comment_response(resp, oid, type_)
                    all_comments.extend(page_comments)
                    if len(page_comments) < page_size:
                        break
                    continue
                
                data = resp.data or {}
                page_comments = self._parse_comment_response(resp, oid, type_)
                all_comments.extend(page_comments)
                
                # 通过 cursor 决定是否还有下一页
                cursor = data.get("cursor", {}) or {}
                is_end = cursor.get("is_end", True)
                next_cursor = cursor.get("next", 0)
                
                logger.debug(f"评论翻页: oid={oid} page={page_num} 本页={len(page_comments)} 累计={len(all_comments)} is_end={is_end} next_cursor={next_cursor}")
                
                if is_end or next_cursor == 0 or not page_comments:
                    break
                    
            except Exception as e:
                logger.warning(f"获取评论第{page_num}页失败: {e}")
                break
        
        return all_comments

    async def get_video_info(self, aid: int) -> Dict[str, Any]:
        resp = await self.get(
            "/x/web-interface/view",
            params={"aid": aid}
        )
        if resp.code != 0:
            raise BiliAPIError(f"获取视频信息失败: {resp.message}")
        return resp.data

    # ==================== 动态相关API ====================

    async def get_user_dynamics(self, uid: int, offset: str = "") -> Tuple[List[DynamicInfo], str]:
        """获取用户动态列表"""
        dynamics = []

        params = {
            "host_mid": uid,
            "offset": offset,
            "type": "all"
        }

        resp = await self.client.get(
            f"{self.BASE_URL}/x/polymer/web-dynamic/v1/feed/space",
            params=params,
            headers=self._get_headers(f"https://space.bilibili.com/{uid}/dynamic")
        )

        data = resp.json()
        code = data.get("code", -1)

        if code != 0:
            raise BiliAPIError(f"获取动态列表失败: code={code}, msg={data.get('message')}")

        items = data.get("data", {}).get("items", []) or []
        next_offset = data.get("data", {}).get("offset", "")

        for item in items:
            try:
                dynamic_id = item.get("id_str", "")
                dynamic_type = item.get("type", "")
                modules = item.get("modules", {})
                module_author = modules.get("module_author", {})
                module_dynamic = modules.get("module_dynamic", {})

                mid = module_author.get("mid", 0)
                uname = module_author.get("name", "")
                timestamp = module_author.get("pub_ts", 0)

                # 解析动态内容
                desc = module_dynamic.get("desc", {})
                content = desc.get("text", "")

                # 获取图片
                pics = []
                major = module_dynamic.get("major", {})
                if major:
                    draw = major.get("draw", {})
                    if draw:
                        items_pic = draw.get("items", [])
                        pics = [p.get("src", "") for p in items_pic]

                # 获取转发信息
                orig_dynamic = None
                if "orig" in item:
                    orig = item.get("orig", {})
                    orig_modules = orig.get("modules", {})
                    orig_author = orig_modules.get("module_author", {})
                    orig_dynamic_data = orig_modules.get("module_dynamic", {})
                    orig_desc = orig_dynamic_data.get("desc", {})

                    orig_dynamic = {
                        "dynamic_id": orig.get("id_str", ""),
                        "uname": orig_author.get("name", ""),
                        "content": orig_desc.get("text", "")
                    }

                dynamics.append(DynamicInfo(
                    dynamic_id=dynamic_id,
                    type=dynamic_type,
                    mid=mid,
                    uname=uname,
                    content=content,
                    timestamp=datetime.fromtimestamp(timestamp) if timestamp else datetime.now(),
                    pics=pics,
                    orig_dynamic=orig_dynamic
                ))
            except Exception as e:
                logger.warning(f"解析动态失败: {e}")
                continue

        return dynamics, next_offset

    async def get_dynamic_comments(self, dynamic_id: str, page: int = 1, page_size: int = 20) -> List[CommentInfo]:
        """获取动态评论
        
        B站动态评论的 type 和 oid 规则：
        - 纯文字动态 (DYNAMIC_TYPE_WORD)：type=17, oid=dynamic_id
        - 图文动态 (DYNAMIC_TYPE_DRAW)：type=11, oid=dynamic_id  
        - 视频动态 (DYNAMIC_TYPE_AV)：type=1, oid=aid（视频的aid）
        
        由于我们无法在此处知道动态类型，先用 type=17 尝试，失败则用 type=11
        """
        # 先尝试 type=17（纯文字/最通用）
        for comment_type in [17, 11]:
            try:
                resp = await self.get(
                    "/x/v2/reply/main",
                    params={
                        "type": comment_type,
                        "oid": dynamic_id,
                        "mode": 2,  # 2=时间降序（最新在前）
                        "ps": min(page_size, 20),
                        "next": (page - 1) * page_size,
                    }
                )
                if resp.code == 0 and resp.data:
                    data = resp.data or {}
                    replies = data.get("replies", []) or []
                    if replies or page > 1:  # 有评论或者在翻页说明这个type是对的
                        comments = []
                        for rp in replies:
                            if not rp:
                                continue
                            member = rp.get("member", {})
                            content = rp.get("content", {})
                            ctime = rp.get("ctime", 0)
                            comments.append(CommentInfo(
                                rpid=rp.get("rpid", 0),
                                oid=rp.get("oid", int(dynamic_id) if dynamic_id.isdigit() else 0),
                                type=comment_type,
                                mid=rp.get("mid", 0),
                                content=content.get("message", ""),
                                uname=member.get("uname", ""),
                                ctime=datetime.fromtimestamp(ctime) if ctime else datetime.now(),
                                parent=rp.get("parent", 0)
                            ))
                            # 子回复
                            for sub_rp in (rp.get("replies", []) or []):
                                sub_member = sub_rp.get("member", {})
                                sub_content = sub_rp.get("content", {})
                                sub_ctime = sub_rp.get("ctime", 0)
                                comments.append(CommentInfo(
                                    rpid=sub_rp.get("rpid", 0),
                                    oid=sub_rp.get("oid", int(dynamic_id) if dynamic_id.isdigit() else 0),
                                    type=comment_type,
                                    mid=sub_rp.get("mid", 0),
                                    content=sub_content.get("message", ""),
                                    uname=sub_member.get("uname", ""),
                                    ctime=datetime.fromtimestamp(sub_ctime) if sub_ctime else datetime.now(),
                                    parent=sub_rp.get("parent", 0)
                                ))
                        return comments
            except Exception as e:
                logger.debug(f"获取动态评论(type={comment_type})失败: {e}")
                continue
        
        return []

    # ==================== 直播相关API ====================

    async def get_user_live_status(self, uid: int) -> Optional[LiveInfo]:
        """获取用户直播状态"""
        resp = await self.get(
            "/x/space/acc/info",
            params={"mid": uid}
        )

        if resp.code != 0:
            raise BiliAPIError(f"获取直播状态失败: {resp.message}")

        data = resp.data
        live_info = data.get("live_room", {})

        if not live_info:
            return None

        return LiveInfo(
            room_id=live_info.get("roomid", 0),
            uid=uid,
            uname=data.get("name", ""),
            title=live_info.get("title", ""),
            live_status=live_info.get("liveStatus", 0),
            online=live_info.get("online", 0)
        )

    async def get_live_danmaku_history(self, room_id: int) -> List[DanmakuInfo]:
        """获取直播间最近弹幕历史（HTTP API，非WebSocket实时流）
        
        B站提供 /xlive/web-room/v1/dM/gethistory 接口返回最近10分钟左右的弹幕记录
        适合定时拉取做文字内容审核，但不是实时的。
        """
        danmakus = []
        try:
            resp = await self.client.get(
                "https://api.live.bilibili.com/xlive/web-room/v1/dM/gethistory",
                params={
                    "roomid": room_id,
                    "csrf_token": "",
                },
                headers=self._get_headers(f"https://live.bilibili.com/{room_id}")
            )
            data = resp.json()
            code = data.get("code", -1)
            
            if code != 0:
                logger.debug(f"获取直播弹幕历史失败: room_id={room_id}, code={code}, msg={data.get('message')}")
                return []
            
            admin = data.get("data", {}).get("admin", []) or []
            room = data.get("data", {}).get("room", []) or []
            
            for item in (admin + room):
                # item 是一个列表: [uid, uname, is_admin, vip_type, 未知, 颜色, 时间戳, 未知, 内容, ...]
                # 参考 bilibili-Bomb-screen-decontamination 的格式
                try:
                    if isinstance(item, list) and len(item) >= 9:
                        uid_val = str(item[0])
                        uname_val = str(item[1]) if len(item) > 1 else ""
                        ts_val = int(item[6]) if len(item) > 6 else 0
                        content_val = str(item[8]) if len(item) > 8 else ""
                    elif isinstance(item, dict):
                        # 部分接口可能返回dict格式
                        uid_val = str(item.get("uid", ""))
                        uname_val = item.get("nickname", "")
                        ts_val = item.get("check_info", {}).get("ts", 0) if isinstance(item.get("check_info"), dict) else 0
                        content_val = item.get("text", "")
                    else:
                        continue

                    if not content_val:
                        continue

                    dm_id = f"live_{room_id}_{uid_val}_{ts_val}"
                    danmakus.append(DanmakuInfo(
                        dm_id=dm_id,
                        oid=room_id,
                        mid=int(uid_val) if uid_val.isdigit() else 0,
                        uname=uname_val,
                        content=content_val,
                        ctime=datetime.fromtimestamp(ts_val) if ts_val else datetime.now(),
                    ))
                except Exception as e:
                    logger.debug(f"解析弹幕条目失败: {e}, item={item}")
                    continue

        except Exception as e:
            logger.warning(f"获取直播弹幕历史异常: room_id={room_id}, error={e}")
        
        logger.debug(f"直播间 {room_id} 获取到 {len(danmakus)} 条历史弹幕")
        return danmakus

    # ==================== 举报相关API ====================

    async def report_comment(self, oid: int, rpid: int, reason: int, type_: int = 1) -> Tuple[bool, int, str]:
        """举报评论/动态"""
        cookies = CookieManager.parse_cookies(self.cookies)
        csrf = cookies.get("bili_jct", "")

        if not csrf:
            raise BiliAuthError("未找到CSRF token")

        resp = await self.post(
            "/x/v2/reply/report",
            data={
                "oid": oid,
                "type": type_,
                "rpid": rpid,
                "reason": reason,
                "csrf": csrf
            }
        )

        success = resp.code == 0
        return success, resp.code, resp.message

    async def report_dynamic(self, dynamic_id: str, reason: int) -> Tuple[bool, int, str]:
        """举报动态"""
        cookies = CookieManager.parse_cookies(self.cookies)
        csrf = cookies.get("bili_jct", "")

        if not csrf:
            raise BiliAuthError("未找到CSRF token")

        resp = await self.post(
            "/x/dynamic/feed/dynamic_report/add",
            data={
                "dynamic_id": dynamic_id,
                "reason": reason,
                "csrf": csrf
            }
        )

        success = resp.code == 0
        return success, resp.code, resp.message

    # ==================== 扫码登录API ====================

    async def _passport_get(self, path: str, params: Dict[str, Any] = None) -> BiliResponse:
        """专用Passport域名请求（与主API域名分开处理）"""
        url = f"https://passport.bilibili.com{path}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://www.bilibili.com",
            "Origin": "https://www.bilibili.com",
        }
        last_err: Exception = RuntimeError("未知错误")
        for attempt in range(1, settings.biliapi.retry_attempts + 1):
            try:
                resp = await self.client.get(url, params=params, headers=headers)
                return self._parse_response(resp)
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_err = e
                if attempt < settings.biliapi.retry_attempts:
                    await asyncio.sleep(min(settings.biliapi.retry_base_delay * (2 ** (attempt - 1)), 10))
            except BiliAPIError:
                raise
        raise BiliAPIError(f"Passport请求失败(已重试{settings.biliapi.retry_attempts}次): {last_err}")

    async def generate_qr_code(self) -> Dict[str, Any]:
        resp = await self._passport_get("/x/passport-login/web/qrcode/generate")

        if resp.code != 0:
            raise BiliAPIError(f"生成二维码失败: {resp.message}")

        data = resp.data or {}
        # B站新版passport API 用 qrcode_key，旧版用 oauth_key，两者兼容
        key = data.get("qrcode_key") or data.get("oauth_key") or ""
        return {
            "qrcode_key": key,
            "url": data.get("url", ""),
            "oauth_key": key,  # 向后兼容
        }

    async def poll_qr_code_status(self, qrcode_key: str) -> Dict[str, Any]:
        resp = await self._passport_get(
            "/x/passport-login/web/qrcode/poll",
            params={"qrcode_key": qrcode_key}
        )

        result = {
            "code": resp.code,
            "message": resp.message,
            "cookies": None
        }

        # code=0 表示扫码成功，data.url 中包含 cookies
        if resp.code == 0 and resp.data:
            url = resp.data.get("url", "")
            cookies = self._extract_cookies_from_url(url)
            if cookies:
                result["cookies"] = cookies
                result["code"] = 0
            else:
                logger.warning(f"扫码成功但未能提取Cookie，url={url[:100] if url else 'empty'}")

        return result

    def _extract_cookies_from_url(self, url: str) -> Optional[str]:
        if not url:
            return None

        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(url)
        params = parse_qs(parsed.query)

        cookies_parts = []

        if "bili_jct" in params:
            cookies_parts.append(f"bili_jct={params['bili_jct'][0]}")
        if "SESSDATA" in params:
            cookies_parts.append(f"SESSDATA={params['SESSDATA'][0]}")
        if "DedeUserID" in params:
            cookies_parts.append(f"DedeUserID={params['DedeUserID'][0]}")
        if "DedeUserID__ckMd5" in params:
            cookies_parts.append(f"DedeUserID__ckMd5={params['DedeUserID__ckMd5'][0]}")

        if cookies_parts:
            return "; ".join(cookies_parts)

        return None
