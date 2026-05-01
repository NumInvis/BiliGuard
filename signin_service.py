"""
签到服务模块
"""
from typing import Dict
from datetime import datetime, timezone
import aiosqlite

from utils import today_str, safe_int
from config import CONFIG


class SigninService:
    """签到服务"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
    
    async def signin(self, user_id: str, percentile: float) -> Dict:
        """
        用户签到 - 使用事务保证原子性
        
        Args:
            user_id: 用户ID
            percentile: 用户资产排名百分位（用于低保加成）
            
        Returns:
            签到结果字典
        """
        today = today_str()
        base_reward = CONFIG.BASE_SIGNIN_REWARD
        
        async with aiosqlite.connect(self.db_path) as db:
            # 使用事务确保原子性
            await db.execute("BEGIN IMMEDIATE")
            
            try:
                # 获取用户信息（显式列名，避免依赖列顺序）
                cursor = await db.execute(
                    """SELECT balance, last_signin_date, consecutive_days, favor_value 
                       FROM users WHERE user_id = ?""",
                    (user_id,)
                )
                row = await cursor.fetchone()
                
                if row:
                    balance = safe_int(row[0])
                    last_signin_date = row[1]
                    consecutive_days = safe_int(row[2])
                    favor_value = safe_int(row[3])
                else:
                    # 创建新用户
                    balance = 0
                    last_signin_date = None
                    consecutive_days = 0
                    favor_value = 0
                    await db.execute(
                        "INSERT INTO users (user_id, balance, bank_balance, consecutive_days, favor_value) VALUES (?, 0, 0, 0, 0)",
                        (user_id,)
                    )
                
                # 检查是否已签到 - 使用唯一约束防止并发重复签到
                cursor = await db.execute(
                    "SELECT 1 FROM user_sign WHERE user_id = ? AND last_sign_date = ?",
                    (user_id, today)
                )
                if await cursor.fetchone():
                    await db.commit()
                    return {
                        "success": False,
                        "message": "今日已签到",
                        "balance": balance,
                        "consecutive_days": consecutive_days
                    }
                
                # 计算连续签到天数
                if last_signin_date:
                    try:
                        last = datetime.strptime(last_signin_date, "%Y-%m-%d")
                        today_date = datetime.strptime(today, "%Y-%m-%d")
                        days_diff = (today_date - last).days
                        
                        if days_diff == 1:
                            consecutive = consecutive_days + 1
                        elif days_diff == 0:
                            # 同一天重复签到（防御性编程）
                            await db.commit()
                            return {
                                "success": False,
                                "message": "今日已签到",
                                "balance": balance,
                                "consecutive_days": consecutive_days
                            }
                        else:
                            consecutive = 1
                    except (ValueError, TypeError):
                        consecutive = 1
                else:
                    consecutive = 1
                
                # 计算签到奖励
                bonus = int(base_reward * (consecutive * 0.1))
                
                # 计算成就加成
                signin_extra, signin_favor_bonus = await self._get_achievement_bonuses(db, user_id)
                
                # 低保加成（根据排名）
                low_income_bonus = int(base_reward * max(0.1, percentile))
                
                total = base_reward + bonus + signin_extra + low_income_bonus
                new_balance = balance + total
                
                # 更新用户数据
                await db.execute(
                    """UPDATE users SET 
                        balance = ?, 
                        last_signin_date = ?, 
                        consecutive_days = ?,
                        favor_value = favor_value + ?
                       WHERE user_id = ?""",
                    (new_balance, today, consecutive, signin_favor_bonus, user_id)
                )
                
                # 记录签到日志（使用INSERT OR IGNORE防止并发重复）
                await db.execute(
                    """INSERT OR IGNORE INTO user_sign (user_id, last_sign_date, continuous_days, total_days)
                       VALUES (?, ?, ?, COALESCE((SELECT total_days FROM user_sign WHERE user_id = ?), 0) + 1)""",
                    (user_id, today, consecutive, user_id)
                )
                
                # 更新总天数（如果INSERT成功）
                await db.execute(
                    """UPDATE user_sign SET total_days = total_days + 1 
                       WHERE user_id = ? AND last_sign_date = ?""",
                    (user_id, today)
                )
                
                await db.commit()
                
                return {
                    "success": True,
                    "base": base_reward,
                    "bonus": bonus,
                    "signin_extra": signin_extra,
                    "signin_favor_bonus": signin_favor_bonus,
                    "low_income_bonus": low_income_bonus,
                    "total": total,
                    "balance": new_balance,
                    "consecutive_days": consecutive
                }
                
            except Exception:
                await db.rollback()
                raise
    
    async def _get_achievement_bonuses(self, db: aiosqlite.Connection, user_id: str) -> tuple:
        """获取签到相关的成就加成"""
        # 蓝色成就：每日签到额外增加星声
        cursor = await db.execute(
            """SELECT COALESCE(SUM(bonus_value), 0) 
               FROM achievement_bonuses 
               WHERE user_id = ? AND bonus_type = 'signin_extra'""",
            (user_id,)
        )
        row = await cursor.fetchone()
        signin_extra = safe_int(row[0])
        
        # 彩色成就：每日签到额外获得好感值
        cursor = await db.execute(
            """SELECT COALESCE(SUM(bonus_value), 0) 
               FROM achievement_bonuses 
               WHERE user_id = ? AND bonus_type = 'signin_favor_bonus'""",
            (user_id,)
        )
        row = await cursor.fetchone()
        signin_favor_bonus = safe_int(row[0])
        
        return signin_extra, signin_favor_bonus
    
    async def get_signin_status(self, user_id: str) -> Dict:
        """获取用户签到状态"""
        today = today_str()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT u.balance, u.last_signin_date, u.consecutive_days,
                          s.total_days
                   FROM users u
                   LEFT JOIN user_sign s ON u.user_id = s.user_id
                   WHERE u.user_id = ?""",
                (user_id,)
            )
            row = await cursor.fetchone()
            
            if row:
                return {
                    "balance": safe_int(row[0]),
                    "last_signin_date": row[1],
                    "consecutive_days": safe_int(row[2]),
                    "total_days": safe_int(row[3]),
                    "is_today_signed": row[1] == today
                }
            else:
                return {
                    "balance": 0,
                    "last_signin_date": None,
                    "consecutive_days": 0,
                    "total_days": 0,
                    "is_today_signed": False
                }
