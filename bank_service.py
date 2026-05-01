"""银行服务模块"""
import aiosqlite
from config import CONFIG
from utils import today_str, format_num, safe_int


class BankService:
    """银行服务类"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
    
    async def has_vip_card(self, user_id: str, db: aiosqlite.Connection = None) -> bool:
        """检查是否有贵宾卡"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            cursor = await db.execute(
                "SELECT quantity FROM inventory WHERE user_id = ? AND item_name = ?",
                (user_id, "莫塔里贵宾卡")
            )
            row = await cursor.fetchone()
            return row is not None and safe_int(row[0]) > 0
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def get_interest_rate(self, user_id: str, db: aiosqlite.Connection = None) -> float:
        """获取用户实际利率（含成就加成）"""
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            has_vip = await self.has_vip_card(user_id, db)
            base_rate = CONFIG.BANK_VIP_RATE if has_vip else CONFIG.BANK_NORMAL_RATE
            
            # 应用紫色成就加成
            cursor = await db.execute(
                """SELECT COALESCE(SUM(bonus_value), 0) 
                   FROM achievement_bonuses 
                   WHERE user_id = ? AND bonus_type = 'bank_rate_bonus'""",
                (user_id,)
            )
            row = await cursor.fetchone()
            rate_bonus = safe_float(row[0]) if row else 0.0
            
            return base_rate + rate_bonus
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def update_bank_interest(self, user_id: str, db: aiosqlite.Connection = None) -> tuple:
        """
        更新银行利息 - 单连接事务内完成
        
        Returns:
            (银行余额, 利率)
        """
        should_close = db is None
        if db is None:
            db = await aiosqlite.connect(self.db_path).__aenter__()
        
        try:
            rate = await self.get_interest_rate(user_id, db)
            
            cursor = await db.execute(
                "SELECT bank_balance, bank_last_date FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            
            if not row:
                return 0, rate
            
            balance = safe_int(row[0])
            last_date = row[1]
            
            if balance <= 0:
                return balance, rate
            if last_date == today_str():
                return balance, rate
            
            # 计算复利
            try:
                from datetime import datetime
                d1 = datetime.strptime(last_date, "%Y-%m-%d")
                d2 = datetime.strptime(today_str(), "%Y-%m-%d")
                days = (d2 - d1).days
                if days > 0:
                    new_balance = int(balance * ((1 + rate) ** days))
                    await db.execute(
                        "UPDATE users SET bank_balance = ?, bank_last_date = ? WHERE user_id = ?",
                        (new_balance, today_str(), user_id)
                    )
                    return new_balance, rate
            except (ValueError, TypeError):
                pass
            
            return balance, rate
        finally:
            if should_close:
                await db.__aexit__(None, None, None)
    
    async def get_bank_info(self, user_id: str) -> dict:
        """获取银行信息"""
        async with aiosqlite.connect(self.db_path) as db:
            bank, rate = await self.update_bank_interest(user_id, db)
            rate_pct = int(rate * 100)
            
            cursor = await db.execute(
                "SELECT balance FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            balance = safe_int(row[0]) if row else 0
            
            has_vip = await self.has_vip_card(user_id, db)
            
            return {
                "bank": bank,
                "balance": balance,
                "rate": rate,
                "rate_pct": rate_pct,
                "has_vip": has_vip
            }
    
    async def deposit(self, user_id: str, amount: int) -> dict:
        """
        存款 - 单连接事务内完成所有操作
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            
            try:
                # 先更新利息
                bank, rate = await self.update_bank_interest(user_id, db)
                
                # 检查余额（原子检查）
                cursor = await db.execute(
                    "SELECT balance FROM users WHERE user_id = ?",
                    (user_id,)
                )
                row = await cursor.fetchone()
                if not row:
                    await db.commit()
                    return {"success": False, "message": "用户不存在"}
                
                balance = safe_int(row[0])
                
                if balance < amount:
                    await db.commit()
                    return {
                        "success": False, 
                        "message": f"❌ 星声不足！需要 {format_num(amount)}，当前 {format_num(balance)}"
                    }
                
                # 原子扣款+存款
                new_bank = bank + amount
                new_cash = balance - amount
                
                await db.execute(
                    """UPDATE users 
                       SET balance = ?, bank_balance = ?, bank_last_date = ? 
                       WHERE user_id = ?""",
                    (new_cash, new_bank, today_str(), user_id)
                )
                
                await db.commit()
                
                has_vip = await self.has_vip_card(user_id, db)
                
                return {
                    "success": True,
                    "new_bank": new_bank,
                    "new_cash": new_cash,
                    "rate_pct": int(rate * 100),
                    "has_vip": has_vip
                }
                
            except Exception:
                await db.rollback()
                raise
    
    async def withdraw(self, user_id: str, amount: int) -> dict:
        """
        取款 - 单连接事务内完成所有操作
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            
            try:
                # 先更新利息
                bank, rate = await self.update_bank_interest(user_id, db)
                
                # 检查存款余额
                if bank < amount:
                    await db.commit()
                    return {
                        "success": False, 
                        "message": f"❌ 存款不足！当前：{format_num(bank)}星声"
                    }
                
                # 检查现金余额（需要手续费）
                has_vip = await self.has_vip_card(user_id, db)
                fee = 0 if has_vip else max(1, int(amount * CONFIG.BANK_WITHDRAW_FEE))
                actual = amount - fee
                
                cursor = await db.execute(
                    "SELECT balance FROM users WHERE user_id = ?",
                    (user_id,)
                )
                row = await cursor.fetchone()
                balance = safe_int(row[0]) if row else 0
                
                new_bank = bank - amount
                new_cash = balance + actual
                
                await db.execute(
                    """UPDATE users 
                       SET balance = ?, bank_balance = ? 
                       WHERE user_id = ?""",
                    (new_cash, new_bank, user_id)
                )
                
                await db.commit()
                
                return {
                    "success": True,
                    "amount": amount,
                    "fee": fee,
                    "actual": actual,
                    "new_bank": new_bank,
                    "new_cash": new_cash,
                    "has_vip": has_vip
                }
                
            except Exception:
                await db.rollback()
                raise


# 避免循环导入的辅助函数
def safe_float(value, default: float = 0.0) -> float:
    try:
        return float(value) if value is not None else default
    except (ValueError, TypeError):
        return default
