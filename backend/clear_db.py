#!/usr/bin/env python3
"""
清空数据库脚本
"""

import sys
import os

# 添加src到Python路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

# 设置使用SQLite
os.environ['USE_SQLITE'] = 'true'

import asyncio
from sqlalchemy import delete

async def clear_database():
    """清空所有数据表"""
    print("正在清空数据库...")
    
    from biliguard.database.connection import get_session
    from biliguard.models.account import BiliAccount
    from biliguard.models.target import MonitorTarget
    from biliguard.models.message import Message
    from biliguard.models.keyword import Keyword
    from biliguard.models.blacklist import Blacklist
    from biliguard.models.report import ReportLog
    
    async with get_session() as session:
        # 删除所有数据
        await session.execute(delete(ReportLog))
        await session.execute(delete(Message))
        await session.execute(delete(Blacklist))
        await session.execute(delete(Keyword))
        await session.execute(delete(MonitorTarget))
        await session.execute(delete(BiliAccount))
        
        await session.commit()
    
    print("✓ 数据库已清空")
    
    # 删除SQLite数据库文件
    db_file = "biliguard.db"
    if os.path.exists(db_file):
        os.remove(db_file)
        print(f"✓ 已删除数据库文件: {db_file}")

if __name__ == "__main__":
    asyncio.run(clear_database())
