"""
BiliGuard API入口
整合所有项目的功能，提供统一的API服务
"""

import sys
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from biliguard.core.config import settings
from biliguard.database.connection import init_db, close_db
from biliguard.api.routes import accounts, targets, monitor, messages, keywords, blacklist, reports
from biliguard.api.routes.settings import router as settings_router
from biliguard.api.routes.ai_analysis import router as ai_router
from biliguard.services.report_queue import report_queue

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动时初始化
    logger.info(f"BiliGuard starting... version={settings.version}")
    try:
        await init_db()
        logger.info("Database initialized")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        # 数据库初始化失败也可以继续运行

    # 启动举报队列后台服务
    try:
        await report_queue.start()
        logger.info("Report queue service started")
    except Exception as e:
        logger.error(f"Report queue start failed: {e}")

    yield
    
    # 关闭时清理
    logger.info("BiliGuard shutting down...")
    try:
        await report_queue.stop()
        logger.info("Report queue service stopped")
    except Exception as e:
        logger.error(f"Report queue stop failed: {e}")
    await close_db()


# 创建FastAPI应用
app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description="Bilibili Guardian System - 统一的B站守护系统",
    lifespan=lifespan
)

# 配置CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(accounts.router, prefix="/api")
app.include_router(targets.router, prefix="/api")
app.include_router(monitor.router, prefix="/api")
app.include_router(messages.router, prefix="/api")
app.include_router(keywords.router, prefix="/api")
app.include_router(blacklist.router, prefix="/api")
app.include_router(reports.router, prefix="/api")
app.include_router(settings_router, prefix="/api")
app.include_router(ai_router, prefix="/api")


@app.get("/")
async def root():
    """根路径"""
    return {
        "name": settings.app_name,
        "version": settings.version,
        "docs": "/docs"
    }


@app.get("/health")
async def health_check():
    """健康检查"""
    return {"status": "healthy"}


@app.get("/api/health")
async def api_health_check():
    """API健康检查"""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "biliguard.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
        workers=1 if settings.debug else settings.api_workers
    )
