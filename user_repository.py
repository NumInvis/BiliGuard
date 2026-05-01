"""
用户数据访问层 (Repository Pattern)
集中管理所有用户相关的数据库操作
"""
import aiosqlite
from typing import Optional, Tuple, Dict, List
from utils import safe_int, today_str, now_str


class UserRepository:
    """用户数据仓库 - 所有用户相关的数据库操作"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
    
    # ============== 基础用户操作 ==============
    
    async def get_or_create(self, user_id: str, db: Optional[aiosqlite.Connection] = None) -> dict:
        """获取用户，如果不存在则创建"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            cursor = await db.execute(
                """SELECT user_id, balance, bank_balance, last_signin_date, 
                          consecutive_days, bank_last_date, favor_value 
                   FROM users WHERE user_id = ?""",
                (user_id,)
            )
            row = await cursor.fetchone()
            
            if row:
                return {
                    "user_id": row[0],
                    "balance": safe_int(row[1]),
                    "bank_balance": safe_int(row[2]),
                    "last_signin_date": row[3],
                    "consecutive_days": safe_int(row[4]),
                    "bank_last_date": row[5],
                    "favor_value": safe_int(row[6])
                }
            else:
                # 创建新用户
                await db.execute(
                    """INSERT INTO users (user_id, balance, bank_balance, consecutive_days, favor_value) 
                       VALUES (?, 0, 0, 0, 0)""",
                    (user_id,)
                )
                await db.commit()
                return {
                    "user_id": user_id,
                    "balance": 0,
                    "bank_balance": 0,
                    "last_signin_date": None,
                    "consecutive_days": 0,
                    "bank_last_date": None,
                    "favor_value": 0
                }
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def get_balance(self, user_id: str, db: Optional[aiosqlite.Connection] = None) -> int:
        """获取用户余额"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            cursor = await db.execute(
                "SELECT balance FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            return safe_int(row[0]) if row else 0
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def get_bank_balance(self, user_id: str, db: Optional[aiosqlite.Connection] = None) -> int:
        """获取用户银行余额"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            cursor = await db.execute(
                "SELECT bank_balance FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            return safe_int(row[0]) if row else 0
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def check_balance(self, user_id: str, required: int, 
                           db: Optional[aiosqlite.Connection] = None) -> Tuple[bool, int]:
        """检查余额是否充足，返回 (是否充足, 当前余额)"""
        current = await self.get_balance(user_id, db)
        return current >= required, current
    
    # ============== 资产计算 ==============
    
    async def get_stock_value(self, user_id: str, db: Optional[aiosqlite.Connection] = None) -> int:
        """获取用户股票市值"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            cursor = await db.execute(
                """SELECT COALESCE(SUM(sh.remaining * sp.current_price), 0)
                   FROM stock_holdings sh
                   JOIN stock_prices sp ON sh.stock_name = sp.stock_name
                   WHERE sh.user_id = ? AND sh.remaining > 0 AND sp.delisted = 0""",
                (user_id,)
            )
            row = await cursor.fetchone()
            return safe_int(row[0])
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def get_total_asset(self, user_id: str, db: Optional[aiosqlite.Connection] = None) -> Tuple[int, int, int, int]:
        """获取用户总资产，返回 (总资产, 现金, 银行存款, 股票市值)"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            user = await self.get_or_create(user_id, db)
            cash = user["balance"]
            bank = user["bank_balance"]
            stock = await self.get_stock_value(user_id, db)
            return cash + bank + stock, cash, bank, stock
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def get_all_assets(self, db: Optional[aiosqlite.Connection] = None) -> List[Tuple[str, int]]:
        """获取所有用户的总资产列表"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            cursor = await db.execute("SELECT user_id FROM users")
            users = await cursor.fetchall()
            
            result = []
            for (uid,) in users:
                total, _, _, _ = await self.get_total_asset(uid, db)
                result.append((uid, total))
            
            return result
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    # ============== 余额更新（原子操作） ==============
    
    async def update_balance(self, user_id: str, delta: int, 
                            db: Optional[aiosqlite.Connection] = None,
                            check_min: bool = True) -> Tuple[bool, int]:
        """
        原子更新余额
        
        Args:
            delta: 变化量（正为增加，负为减少）
            check_min: 是否检查余额不低于0
            
        Returns:
            (是否成功, 更新后的余额)
        """
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            if check_min and delta < 0:
                # 原子检查+扣款
                cursor = await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id = ? AND balance >= ?",
                    (delta, user_id, abs(delta))
                )
                if cursor.rowcount == 0:
                    # 余额不足
                    current = await self.get_balance(user_id, db)
                    return False, current
            else:
                await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                    (delta, user_id)
                )
            
            await db.commit()
            new_balance = await self.get_balance(user_id, db)
            return True, new_balance
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def update_bank_balance(self, user_id: str, delta: int,
                                 db: Optional[aiosqlite.Connection] = None) -> Tuple[bool, int]:
        """原子更新银行余额"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            if delta < 0:
                cursor = await db.execute(
                    "UPDATE users SET bank_balance = bank_balance + ? WHERE user_id = ? AND bank_balance >= ?",
                    (delta, user_id, abs(delta))
                )
                if cursor.rowcount == 0:
                    current = await self.get_bank_balance(user_id, db)
                    return False, current
            else:
                await db.execute(
                    "UPDATE users SET bank_balance = bank_balance + ? WHERE user_id = ?",
                    (delta, user_id)
                )
            
            await db.commit()
            new_balance = await self.get_bank_balance(user_id, db)
            return True, new_balance
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    # ============== 用户信息更新 ==============
    
    async def update_user_field(self, user_id: str, field: str, value,
                               db: Optional[aiosqlite.Connection] = None) -> bool:
        """更新用户字段"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            # 白名单字段，防止SQL注入
            allowed_fields = {
                "balance", "bank_balance", "last_signin_date", "consecutive_days",
                "bank_last_date", "favor_value"
            }
            if field not in allowed_fields:
                return False
            
            await db.execute(
                f"UPDATE users SET {field} = ? WHERE user_id = ?",
                (value, user_id)
            )
            await db.commit()
            return True
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    # ============== 昵称管理 ==============
    
    async def get_nickname_map(self, user_ids: Optional[List[str]] = None,
                              db: Optional[aiosqlite.Connection] = None) -> Dict[str, str]:
        """获取用户昵称映射"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            if user_ids:
                placeholders = ','.join(['?'] * len(user_ids))
                cursor = await db.execute(
                    f"SELECT user_id, nickname FROM user_info WHERE user_id IN ({placeholders}) AND nickname IS NOT NULL",
                    user_ids
                )
            else:
                cursor = await db.execute(
                    "SELECT user_id, nickname FROM user_info WHERE nickname IS NOT NULL"
                )
            
            rows = await cursor.fetchall()
            return {row[0]: row[1] for row in rows}
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
