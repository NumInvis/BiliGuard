"""
事务管理模块
提供统一的数据库事务管理和连接池
"""
import aiosqlite
from contextlib import asynccontextmanager
from typing import Optional


class TransactionManager:
    """事务管理器 - 统一管理数据库连接和事务"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
    
    @asynccontextmanager
    async def transaction(self):
        """
        事务上下文管理器
        
        使用方式:
            async with transaction_manager.transaction() as db:
                await db.execute("...")
                # 如果抛出异常，自动回滚
                # 如果没有异常，自动提交
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise
    
    async def execute(self, sql: str, params: tuple = ()) -> int:
        """执行单条SQL并返回rowcount"""
        async with self.transaction() as db:
            cursor = await db.execute(sql, params)
            return cursor.rowcount
    
    async def fetchone(self, sql: str, params: tuple = ()):
        """查询单条记录"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(sql, params)
            return await cursor.fetchone()
    
    async def fetchall(self, sql: str, params: tuple = ()):
        """查询多条记录"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(sql, params)
            return await cursor.fetchall()
