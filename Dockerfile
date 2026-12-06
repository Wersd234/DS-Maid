# Project Dafeiyu 后端 Docker 镜像
# 客户端为无框 Edge --app 窗口，仅需指向容器暴露的 URL。
# 构建：docker build -t dafeiyu .
# 或直接使用 docker-compose.yml。

FROM python:3.12-slim

# 设置工作目录与避免 .pyc/缓冲
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# 安装系统依赖（健康检查需要 curl）
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# 先拷贝依赖清单以利用层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 拷贝后端、脚本与静态资源
COPY backend/ backend/
COPY scripts/ scripts/
COPY static/ static/
COPY config.yaml .

# 准备 Babylon / babylon-mmd vendor（构建期一次性，需要网络）
RUN python scripts/prepare_vendor.py

ENV PYTHONPATH=/app

EXPOSE 8765

# 健康检查：后端就绪判定
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8765/health > /dev/null || exit 1

CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8765"]
