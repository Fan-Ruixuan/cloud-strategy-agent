# 云策Agent 魔搭创空间部署 Dockerfile
# 单进程部署：FastAPI 同时托管后端 API 和前端 SPA 静态资源

FROM python:3.11-slim

# 安装系统依赖（OpenCV/Pillow 需要的系统库）
# 注意：python:3.11-slim 基于 Debian Trixie，libgl1-mesa-glx 已被废弃，新包名是 libgl1
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 优先复制依赖清单利用 Docker 层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目源码
COPY . .

# 环境变量（魔搭创空间环境变量面板会覆盖）
ENV API_HOST=0.0.0.0 \
    API_PORT=7860 \
    DEMO_MODE=true \
    KMP_DUPLICATE_LIB_OK=TRUE

EXPOSE 7860

# 启动：单进程运行，FastAPI 同时托管 API 和前端 dist
CMD ["python", "main.py"]
