"""
账号管理API - 整合所有项目的账号管理功能
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from biliguard.database.connection import get_db
from biliguard.models.account import BiliAccount, AccountStatus
from biliguard.sdk.client import BiliClient
from biliguard.services.account import AccountService


class ConfirmQRLoginRequest(BaseModel):
    """扫码登录确认请求体"""
    cookies: str


class AddAccountRequest(BaseModel):
    """手动添加账号请求体"""
    uid: str
    cookies: str

router = APIRouter(prefix="/accounts", tags=["账号管理"])


@router.get("", response_model=dict)
async def list_accounts(
    status: AccountStatus | None = None,
    db: AsyncSession = Depends(get_db)
):
    """获取账号列表"""
    query = select(BiliAccount)
    if status:
        query = query.where(BiliAccount.status == status)
    
    result = await db.execute(query.order_by(BiliAccount.priority.desc()))
    accounts = result.scalars().all()
    
    return {
        "total": len(accounts),
        "items": [acc.to_dict(exclude={"encrypted_cookies"}) for acc in accounts]
    }


@router.post("", response_model=dict)
async def add_account(
    body: AddAccountRequest,
    db: AsyncSession = Depends(get_db)
):
    """添加账号"""
    uid = body.uid
    cookies = body.cookies
    # 验证Cookie有效性
    async with BiliClient(cookies) as client:
        if not await client.validate_cookie():
            raise HTTPException(status_code=400, detail="Cookie无效")
        
        user_info = await client.get_user_info()
    
    # 检查是否已存在
    result = await db.execute(select(BiliAccount).where(BiliAccount.uid == uid))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="账号已存在")
    
    # 加密存储Cookie
    from biliguard.core.config import settings
    from biliguard.sdk.client import CookieManager
    
    cookie_manager = CookieManager(settings.security.cookie_encryption_key)
    encrypted = cookie_manager.encrypt(cookies)
    
    account = BiliAccount(
        uid=uid,
        username=user_info.get("name", ""),
        encrypted_cookies=encrypted,
        level=user_info.get("level_info", {}).get("current_level", 0),
        face_url=user_info.get("face", "")
    )
    
    db.add(account)
    await db.commit()
    
    return account.to_dict(exclude={"encrypted_cookies"})


@router.delete("/{account_id}")
async def delete_account(
    account_id: str,
    db: AsyncSession = Depends(get_db)
):
    """删除账号"""
    result = await db.execute(select(BiliAccount).where(BiliAccount.id == account_id))
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    
    await db.delete(account)
    await db.commit()
    
    return {"message": "账号已删除"}


@router.post("/{account_id}/validate")
async def validate_account(
    account_id: str,
    db: AsyncSession = Depends(get_db)
):
    """验证账号有效性"""
    result = await db.execute(select(BiliAccount).where(BiliAccount.id == account_id))
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    
    # 解密Cookie并验证
    from biliguard.core.config import settings
    from biliguard.sdk.client import CookieManager
    
    cookie_manager = CookieManager(settings.security.cookie_encryption_key)
    cookies = cookie_manager.decrypt(account.encrypted_cookies)
    
    async with BiliClient(cookies) as client:
        is_valid = await client.validate_cookie()
    
    if not is_valid:
        account.status = AccountStatus.INVALID
        await db.commit()
        return {"valid": False, "message": "Cookie已失效"}
    
    return {"valid": True, "message": "账号正常"}


# ==================== 扫码登录API ====================

@router.post("/qr-code/generate", response_model=dict)
async def generate_qr_code():
    """生成扫码登录二维码

    Returns:
        {
            "qrcode_key": "xxx",
            "url": "https://passport.bilibili.com/x/passport-login/web/qr?xxx"
        }
    """
    try:
        async with BiliClient() as client:
            qr_data = await client.generate_qr_code()

        return {
            "success": True,
            "qrcode_key": qr_data["qrcode_key"],
            "url": qr_data["url"]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成二维码失败: {str(e)}")


@router.post("/qr-code/poll", response_model=dict)
async def poll_qr_code(qrcode_key: str):
    """轮询二维码登录状态

    Args:
        qrcode_key: 二维码key

    Returns:
        {
            "code": 0,  # 0=成功, 86038=过期, 86090=已扫码待确认, 86101=未扫码
            "message": "",
            "cookies": "bili_jct=xxx; SESSDATA=xxx; DedeUserID=xxx"  # 成功时返回
        }
    """
    try:
        async with BiliClient() as client:
            result = await client.poll_qr_code_status(qrcode_key)

        return {
            "success": result["code"] == 0,
            "code": result["code"],
            "message": result["message"],
            "cookies": result.get("cookies")
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"轮询失败: {str(e)}")


@router.post("/qr-code/confirm", response_model=dict)
async def confirm_qr_login(
    body: ConfirmQRLoginRequest,
    db: AsyncSession = Depends(get_db)
):
    """确认扫码登录并添加账号

    Args:
        body: 包含 cookies 字符串的请求体

    Returns:
        添加的账号信息
    """
    try:
        cookies = body.cookies
        if not cookies:
            raise HTTPException(status_code=400, detail="cookies不能为空")

        # 验证Cookie并获取用户信息
        async with BiliClient(cookies) as client:
            user_info = await client.get_user_info()

        uid = str(user_info.get("mid", ""))
        if not uid:
            raise HTTPException(status_code=400, detail="无法获取用户UID")

        # 加密存储Cookie
        from biliguard.core.config import settings
        from biliguard.sdk.client import CookieManager

        cookie_manager = CookieManager(settings.security.cookie_encryption_key)
        encrypted = cookie_manager.encrypt(cookies)

        # 检查是否已存在（重新扫码时更新Cookie）
        result = await db.execute(select(BiliAccount).where(BiliAccount.uid == uid))
        existing = result.scalar_one_or_none()

        if existing:
            # 账号已存在，更新Cookie（续期）
            existing.encrypted_cookies = encrypted
            existing.username = user_info.get("name", existing.username)
            existing.level = user_info.get("level_info", {}).get("current_level", existing.level)
            existing.face_url = user_info.get("face", existing.face_url)
            existing.status = AccountStatus.ACTIVE
            await db.commit()
            return {
                "success": True,
                "message": "Cookie已更新（账号重新登录）",
                "account": existing.to_dict(exclude={"encrypted_cookies"})
            }

        account = BiliAccount(
            uid=uid,
            username=user_info.get("name", ""),
            encrypted_cookies=encrypted,
            level=user_info.get("level_info", {}).get("current_level", 0),
            face_url=user_info.get("face", "")
        )

        db.add(account)
        await db.commit()

        return {
            "success": True,
            "message": "扫码登录成功",
            "account": account.to_dict(exclude={"encrypted_cookies"})
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"登录失败: {str(e)}")
