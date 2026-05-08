"""
账号池服务 - 高性能多账号管理
"""
import asyncio
import random
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set
from dataclasses import dataclass, field
from enum import Enum

from biliguard.core.logger import logger
from biliguard.models.account import BiliAccount, AccountStatus


class AccountState(Enum):
    """账号状态"""
    AVAILABLE = "available"      # 可用
    IN_USE = "in_use"           # 使用中
    COOLDOWN = "cooldown"       # 冷却中
    INVALID = "invalid"         # 已失效
    RISK_CONTROL = "risk"       # 风控中


@dataclass
class AccountWrapper:
    """账号包装器"""
    account: BiliAccount
    state: AccountState = AccountState.AVAILABLE
    last_used: Optional[datetime] = None
    cooldown_until: Optional[datetime] = None
    failure_count: int = 0
    success_count: int = 0
    total_requests: int = 0
    
    @property
    def is_available(self) -> bool:
        """检查账号是否可用"""
        if self.state == AccountState.INVALID:
            return False
        if self.state == AccountState.COOLDOWN and self.cooldown_until:
            if datetime.now() < self.cooldown_until:
                return False
            self.state = AccountState.AVAILABLE
            self.cooldown_until = None
        return self.state == AccountState.AVAILABLE
    
    def mark_used(self):
        """标记为已使用"""
        self.last_used = datetime.now()
        self.total_requests += 1
        self.state = AccountState.IN_USE
    
    def mark_success(self):
        """标记成功"""
        self.success_count += 1
        self.failure_count = max(0, self.failure_count - 1)
        self.state = AccountState.AVAILABLE
    
    def mark_failure(self, cooldown_seconds: int = 0):
        """标记失败"""
        self.failure_count += 1
        if cooldown_seconds > 0:
            self.cooldown_until = datetime.now() + timedelta(seconds=cooldown_seconds)
            self.state = AccountState.COOLDOWN
        elif self.failure_count >= 5:
            self.state = AccountState.INVALID
        else:
            self.state = AccountState.AVAILABLE
    
    def mark_invalid(self):
        """标记为无效"""
        self.state = AccountState.INVALID


class AccountPool:
    """
    高性能账号池
    
    特性：
    - 线程安全
    - 智能轮询
    - 自动冷却
    - 失败统计
    """
    
    def __init__(self):
        self._accounts: Dict[str, AccountWrapper] = {}
        self._lock = asyncio.Lock()
        self._available_queue: asyncio.Queue[str] = asyncio.Queue()
        self._last_refresh = 0
        
    async def load_accounts(self, accounts: List[BiliAccount]):
        """加载账号列表"""
        async with self._lock:
            self._accounts.clear()
            for account in accounts:
                if account.status == AccountStatus.ACTIVE:
                    wrapper = AccountWrapper(account=account)
                    self._accounts[account.id] = wrapper
                    await self._available_queue.put(account.id)
            
            logger.info(f"账号池加载完成: {len(self._accounts)} 个账号")
    
    async def get_account(self, timeout: float = 30.0) -> Optional[AccountWrapper]:
        """
        获取可用账号
        
        Args:
            timeout: 等待超时时间
            
        Returns:
            可用账号包装器，如果没有则返回None
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            try:
                # 尝试从队列获取
                account_id = await asyncio.wait_for(
                    self._available_queue.get(), 
                    timeout=1.0
                )
                
                async with self._lock:
                    wrapper = self._accounts.get(account_id)
                    if wrapper and wrapper.is_available:
                        wrapper.mark_used()
                        return wrapper
                    
            except asyncio.TimeoutError:
                # 检查是否有账号冷却结束
                async with self._lock:
                    for account_id, wrapper in self._accounts.items():
                        if wrapper.is_available:
                            wrapper.mark_used()
                            return wrapper
                
                await asyncio.sleep(0.5)
        
        return None
    
    async def release_account(self, account_id: str, success: bool = True, cooldown: int = 0):
        """
        释放账号
        
        Args:
            account_id: 账号ID
            success: 是否成功
            cooldown: 冷却时间（秒）
        """
        async with self._lock:
            wrapper = self._accounts.get(account_id)
            if not wrapper:
                return
            
            if success:
                wrapper.mark_success()
            else:
                wrapper.mark_failure(cooldown)
            
            # 如果账号仍然可用，放回队列
            if wrapper.is_available:
                await self._available_queue.put(account_id)
    
    async def mark_invalid(self, account_id: str):
        """标记账号为无效"""
        async with self._lock:
            wrapper = self._accounts.get(account_id)
            if wrapper:
                wrapper.mark_invalid()
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        stats = {
            "total": len(self._accounts),
            "available": 0,
            "in_use": 0,
            "cooldown": 0,
            "invalid": 0,
            "accounts": []
        }
        
        for wrapper in self._accounts.values():
            if wrapper.state == AccountState.AVAILABLE:
                stats["available"] += 1
            elif wrapper.state == AccountState.IN_USE:
                stats["in_use"] += 1
            elif wrapper.state == AccountState.COOLDOWN:
                stats["cooldown"] += 1
            elif wrapper.state == AccountState.INVALID:
                stats["invalid"] += 1
            
            stats["accounts"].append({
                "id": wrapper.account.id,
                "uid": wrapper.account.uid,
                "state": wrapper.state.value,
                "success": wrapper.success_count,
                "failure": wrapper.failure_count,
                "total": wrapper.total_requests
            })
        
        return stats


# 全局账号池实例
account_pool = AccountPool()
