"""
账号服务
"""

from datetime import datetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from biliguard.models.account import BiliAccount, AccountStatus


class AccountService:
    """账号服务"""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def get_available_account(self) -> BiliAccount | None:
        """获取一个可用的账号"""
        result = await self.session.execute(
            select(BiliAccount)
            .where(BiliAccount.status == AccountStatus.ACTIVE)
            .where(
                (BiliAccount.cooldown_until.is_(None)) |
                (BiliAccount.cooldown_until < datetime.now())
            )
            .order_by(BiliAccount.priority.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()
    
    async def get_account_by_id(self, account_id: str) -> BiliAccount | None:
        """根据ID获取账号"""
        result = await self.session.execute(
            select(BiliAccount).where(BiliAccount.id == account_id)
        )
        return result.scalar_one_or_none()
    
    async def mark_account_cooldown(self, account_id: str, seconds: int):
        """标记账号冷却"""
        account = await self.get_account_by_id(account_id)
        if account:
            account.set_cooldown(seconds)
            await self.session.commit()
    
    async def increment_failure_count(self, account_id: str):
        """增加失败计数"""
        account = await self.get_account_by_id(account_id)
        if account:
            account.failure_count += 1
            if account.failure_count >= 5:
                account.status = AccountStatus.INVALID
            await self.session.commit()
