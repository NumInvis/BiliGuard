"""
税收服务模块
"""
from typing import List, Tuple, Optional
import aiosqlite

from config import CONFIG
from utils import today_str, mask_id, safe_int
from user_repository import UserRepository


class TaxService:
    """税收服务"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.user_repo = UserRepository(db_path)
    
    async def collect_tax(self) -> Optional[Tuple]:
        """
        收取每日税收 - 使用原子INSERT OR IGNORE防止并发重复收税
        """
        today = today_str()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            
            try:
                # 使用INSERT OR IGNORE原子操作防止并发重复收税
                cursor = await db.execute(
                    """INSERT OR IGNORE INTO tax_pool 
                        (date, total_tax, bonus_pool, claimed, top10_list, wealth_gap_ratio, extra_tax_rate)
                        VALUES (?, 0, 0, 0, '处理中...', 0, 0)""",
                    (today,)
                )
                
                if cursor.rowcount == 0:
                    # 已经收过税了
                    await db.commit()
                    return None
                
                # 获取所有用户资产（使用聚合查询替代N+1）
                cursor = await db.execute(
                    """SELECT u.user_id, 
                               COALESCE(u.balance, 0) + COALESCE(u.bank_balance, 0) + 
                               COALESCE((SELECT SUM(sh.remaining * sp.current_price)
                                        FROM stock_holdings sh
                                        JOIN stock_prices sp ON sh.stock_name = sp.stock_name
                                        WHERE sh.user_id = u.user_id AND sh.remaining > 0 AND sp.delisted = 0), 0) as total
                       FROM users u
                       ORDER BY total DESC
                       LIMIT 10"""
                )
                sorted_assets = [(row[0], safe_int(row[1])) for row in await cursor.fetchall()]
                
                # 计算贫富差距
                all_totals = [w for _, w in sorted_assets if w > 0]
                
                if len(all_totals) >= 5:
                    rich_count = max(1, len(all_totals) // 5)
                    rich_avg = sum(all_totals[:rich_count]) // rich_count
                    poor_avg = sum(all_totals[-rich_count:]) // rich_count
                    poor_avg = max(1, poor_avg)
                    wealth_ratio = rich_avg / poor_avg
                else:
                    wealth_ratio, rich_avg, poor_avg = 1.0, 0, 0
                
                extra_rate = wealth_ratio / CONFIG.WEALTH_GAP_DIVISOR if wealth_ratio > 1 else 0
                
                if not sorted_assets or sorted_assets[0][1] <= 0:
                    await db.execute(
                        """UPDATE tax_pool SET top10_list = ?, wealth_gap_ratio = ?
                           WHERE date = ?""",
                        ("无人上榜", wealth_ratio, today)
                    )
                    await db.commit()
                    return (0, 0, [], 0, wealth_ratio)
                
                total_tax = 0
                details = []
                
                for i, (uid, total_wealth) in enumerate(sorted_assets):
                    if i >= len(CONFIG.TAX_RATES):
                        break
                    if total_wealth <= 0:
                        continue
                    
                    rate = min(CONFIG.TAX_RATES[i] + extra_rate, CONFIG.MAX_TAX_RATE)
                    tax = int(total_wealth * rate)
                    
                    if tax <= 0:
                        continue
                    
                    # 原子扣税（使用UPDATE WHERE防止透支）
                    cursor = await db.execute(
                        """UPDATE users 
                           SET balance = CASE 
                               WHEN balance >= ? THEN balance - ?
                               ELSE 0
                           END,
                           bank_balance = CASE
                               WHEN balance >= ? THEN bank_balance
                               ELSE MAX(0, bank_balance - (? - balance))
                           END
                           WHERE user_id = ?""",
                        (tax, tax, tax, tax, uid)
                    )
                    
                    if cursor.rowcount > 0:
                        total_tax += tax
                        details.append(f"第{i+1}名({mask_id(uid)}):-{tax}")
                
                bonus_pool = int(total_tax * 0.5)
                
                await db.execute(
                    """UPDATE tax_pool 
                       SET total_tax = ?, bonus_pool = ?, top10_list = ?, 
                           wealth_gap_ratio = ?, extra_tax_rate = ?
                       WHERE date = ?""",
                    (total_tax, bonus_pool, " | ".join(details), wealth_ratio, extra_rate, today)
                )
                
                await db.commit()
                
                return (total_tax, bonus_pool, details, extra_rate, wealth_ratio)
                
            except Exception:
                await db.rollback()
                raise
    
    async def claim_tax_bonus(self, user_id: str) -> Tuple[int, int]:
        """
        领取税收分红 - 使用原子UPDATE防止超发
        """
        today = today_str()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            
            try:
                # 原子更新：确保不会超发
                cursor = await db.execute(
                    """UPDATE tax_pool 
                       SET claimed = claimed + MIN(
                           bonus_pool - claimed,
                           MAX(bonus_pool // 50, 1)
                       )
                       WHERE date = ? AND claimed < bonus_pool""",
                    (today,)
                )
                
                if cursor.rowcount == 0:
                    await db.commit()
                    return 0, 0
                
                # 获取更新后的值
                cursor = await db.execute(
                    "SELECT bonus_pool, claimed FROM tax_pool WHERE date = ?",
                    (today,)
                )
                row = await cursor.fetchone()
                
                if not row:
                    await db.commit()
                    return 0, 0
                
                bonus_pool, claimed = row
                share = min(bonus_pool - claimed + (bonus_pool // 50), bonus_pool - claimed)
                remaining = bonus_pool - claimed
                
                # 给用户发放分红
                await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                    (share, user_id)
                )
                
                await db.commit()
                
                return share, remaining
                
            except Exception:
                await db.rollback()
                raise
    
    async def get_tax_info(self) -> dict:
        """获取今日税收信息"""
        today = today_str()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT total_tax, bonus_pool, claimed, top10_list, wealth_gap_ratio
                   FROM tax_pool WHERE date = ?""",
                (today,)
            )
            row = await cursor.fetchone()
            
            if row:
                return {
                    "total_tax": safe_int(row[0]),
                    "bonus_pool": safe_int(row[1]),
                    "claimed": safe_int(row[2]),
                    "top10_list": row[3],
                    "wealth_gap_ratio": float(row[4]) if row[4] else 0.0
                }
            else:
                return {
                    "total_tax": 0,
                    "bonus_pool": 0,
                    "claimed": 0,
                    "top10_list": "",
                    "wealth_gap_ratio": 0.0
                }
