@echo off
chcp 65001 >nul
title 大肥鱼 Dafeiyu（Docker 部署）
setlocal
cd /d "%~dp0"

REM ---- 0. 环境检查 ----
where docker >nul 2>&1 || (echo [错误] 未检测到 docker，请先安装并启动 Docker Desktop。 & pause & exit /b 1)

REM ---- 1. 构建并启动容器 ----
echo == 构建并启动后端容器 ...
docker compose up -d --build
if errorlevel 1 (echo [错误] docker compose 启动失败。 & pause & exit /b 1)

REM ---- 2. 等待就绪（最多 120 秒）----
set "READY="
for /l %%i in (1,1,120) do (
    >nul 2>&1 curl -s --max-time 2 "http://127.0.0.1:8765/health"
    if not errorlevel 1 (
        set "READY=1"
        goto :ready
    )
    >nul ping -n 2 127.0.0.1
)
:ready
if not defined READY (
    echo [错误] 后端未在 120 秒内就绪，请运行 docker compose logs dafeiyu 查看日志。
    pause
    exit /b 1
)

REM ---- 3. 无框 Edge 竖屏窗 ----
start "dafeiyu" msedge --app=http://127.0.0.1:8765 --window-size=480,800

echo 大肥鱼（Docker）已启动。
pause