"""云策Agent 项目主入口

启动 FastAPI 服务（uvicorn），端口从 config.settings.server 读取
（默认 7860，匹配魔搭创空间标准端口；本地开发可用 API_PORT=8000 覆盖）。
前端静态资源通过 FastAPI StaticFiles 挂载 frontend/dist，实现单进程部署。

启动命令:
    python main.py
    本地开发: API_PORT=8000 python main.py
    开发模式: uvicorn main:app --reload --host 127.0.0.1 --port 8000
"""

import logging
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles

from api.app import create_app
from config import settings

# 标准化日志配置（沿用 settings.logging 统一格式）
logging.basicConfig(
    level=settings.logging.level,
    format=settings.logging.format,
)

BASE_DIR = Path(__file__).resolve().parent
# Vite SSR 构建产物：dist/client（SPA 静态资源）+ dist/server（SSR 代码，Python 托管时忽略）
# Python 托管仅需 dist/client：包含 index.html + assets/*，支持 React Router SPA fallback
FRONTEND_DIST = BASE_DIR / "frontend" / "dist" / "client"

app = create_app()

# 挂载前端构建产物（单进程部署：FastAPI 同时托管后端 API 和前端静态页面）
# 注意：必须用 dist/client 而非 dist 根目录（Vite SSR 产物分层）
# 注：frontend/dist 在构建阶段由 `cd frontend && bun run build` 生成
if FRONTEND_DIST.is_dir():
    # html=True 开启 SPA fallback：未知路径返回 index.html（React Router 处理）
    # FastAPI 路由匹配优先级高于 mount，/api/* 请求不受影响
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
else:
    logging.warning(
        "frontend/dist/client 不存在，将只提供后端 API。"
        "请先执行 `cd frontend && bun run build` 生成前端构建产物。"
    )


if __name__ == "__main__":
    logging.info(
        "云策Agent 启动: host=%s port=%s dist=%s",
        settings.server.host,
        settings.server.port,
        FRONTEND_DIST,
    )
    uvicorn.run(
        "main:app",
        host=settings.server.host,
        port=settings.server.port,
        reload=False,
    )
