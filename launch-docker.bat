@echo off
title 大肥鱼 Dafeiyu（Docker 部署）
setlocal
cd /d "%~dp0"

REM ---- 0. 环境检查 ----
where docker >nul 2>&1 || (echo [错误] 未检测到 docker，请先安装并启动 Docker Desktop。 & pause & exit /b 1)

REM ---- 1. 构建并启动容器 ----
echo == 构建并启动后端容器 ...
docker compose up -d --build
if errorlevel 1 (echo [错误] docker compose 启动失败。 & pause & exit /b 1)

REM ---- 2. 等待后端就绪（轮询 /health，最多 60 秒）----
set "READY="
for /l %%i in (1,1,120) do (
    >nul 2>&1 curl -s "http://127.0.0.1:8765/health"
    if not errorlevel 1 (
        set "READY=1"
        goto ready
    )
    timeout /t 0.5 /nobreak >nul
)
:ready
if not defined READY (
    echo [错误] 后端未在 60 秒内就绪，请运行 docker compose logs dafeiyu 查看日志。
    pause
    exit /b 1
)

REM ---- 3. 拉起无框 Edge 竖屏窗（客户端 = 无框网址）----
set "URL=http://127.0.0.1:8765"
start "" msedge --app=%URL% --window-size=480,800

echo 大肥鱼（Docker）已启动。客户端为无框窗口，关闭后可用 docker compose down 停止后端。
pause
