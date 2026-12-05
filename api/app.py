"""FastAPI 应用工厂

创建 FastAPI 应用，注册健康检测与问答路由。
不改动存量源码，仅聚合新增 api 模块。
"""

import logging

from fastapi import FastAPI

from api.qa_routes import router as qa_router
from config import settings

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例

    Returns:
        配置好路由的 FastAPI 应用（端口由 main.py 从 settings.server 读取）
    """
    app = FastAPI(
        title=settings.app.name + " API",
        version=settings.app.version,
    )

    # ── 健康检测（轻量，不触发 RAG 重依赖）──
    @app.get("/api/health", tags=["health"])
    async def health():
        """后端服务心跳检测，对齐前端 GET /api/health 约定"""
        return {
            "status": "ok",
            "app": settings.app.name,
            "version": settings.app.version,
        }

    # ── 注册问答路由（SSE 流式 + 同步调试）──
    app.include_router(qa_router)

    # ── 注册知识库管理路由（upload / build / status / files / delete / activity/*）──
    from api.kb_routes import router as kb_router

    app.include_router(kb_router)

    logger.info(
        "FastAPI 应用创建完成 | 路由: /api/health, /api/qa/stream, /api/qa/sync, "
        "/api/knowledge-base/{upload,build,status,files}, /api/activity/{create,list}"
    )
    return app
