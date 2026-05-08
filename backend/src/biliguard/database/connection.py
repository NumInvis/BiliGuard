import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import text, inspect
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine
)
from sqlalchemy.pool import NullPool

from biliguard.core.config import settings
from biliguard.models.base import Base

logger = logging.getLogger(__name__)

# 使用统一的配置决策数据库类型
_db_url = settings.database.url

# SQLite 使用 NullPool（不支持连接池），PostgreSQL 使用连接池
if "sqlite" in _db_url:
    engine = create_async_engine(
        _db_url,
        echo=settings.debug,
        poolclass=NullPool,
    )
else:
    engine = create_async_engine(
        _db_url,
        echo=settings.debug,
        pool_size=settings.database.pool_size,
        max_overflow=settings.database.max_overflow,
        pool_pre_ping=True,
    )

# 创建会话工厂
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)


async def _sqlite_migrate_missing_columns(conn):
    """
    SQLite 自动迁移：检测模型中定义但数据库中缺失的列，自动用 ALTER TABLE ADD COLUMN 补上。
    
    SQLite 的 create_all 只会创建不存在的表，不会给已有表添加新列。
    当 ORM 模型新增字段后，需要手动迁移。此函数在启动时自动处理。
    """
    if "sqlite" not in _db_url:
        return
    
    # 获取所有已存在的表名
    result = await conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table'")
    )
    existing_tables = {row[0] for row in result.all()}
    
    for table_name, table_obj in Base.metadata.tables.items():
        if table_name not in existing_tables:
            continue
        
        # 获取数据库中该表的实际列名
        result = await conn.execute(text(f"PRAGMA table_info('{table_name}')"))
        db_columns = {row[1] for row in result.all()}
        
        # 获取模型中定义的列名
        model_columns = {col.name for col in table_obj.columns}
        
        # 找出缺失的列
        missing = model_columns - db_columns
        if not missing:
            continue
        
        logger.info(f"自动迁移: 表 {table_name} 缺少 {len(missing)} 列: {missing}")
        
        for col_name in missing:
            col_obj = table_obj.columns[col_name]
            # 构建 SQLite 兼容的类型字符串
            col_type = str(col_obj.type).upper()
            # SQLite 的 ALTER TABLE ADD COLUMN 语法
            nullable = "" if col_obj.nullable else " NOT NULL"
            default = ""
            if col_obj.nullable:
                default = " DEFAULT NULL"
            elif col_obj.server_default is not None:
                default = f" DEFAULT {col_obj.server_default.arg}"
            
            alter_sql = f"ALTER TABLE '{table_name}' ADD COLUMN '{col_name}' {col_type}{nullable}{default}"
            try:
                await conn.execute(text(alter_sql))
                logger.info(f"  已添加列: {table_name}.{col_name} ({col_type})")
            except Exception as e:
                logger.warning(f"  添加列失败 {table_name}.{col_name}: {e}")


async def init_db():
    """初始化数据库 - 创建所有表 + 自动迁移缺失列"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # SQLite 自动迁移缺失列
        await _sqlite_migrate_missing_columns(conn)


async def close_db():
    """关闭数据库连接"""
    await engine.dispose()


@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库会话的上下文管理器"""
    session = AsyncSessionLocal()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI依赖注入用的数据库会话生成器"""
    async with get_session() as session:
        yield session
