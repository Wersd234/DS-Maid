@echo off
title 大肥鱼 Dafeiyu
setlocal

cd /d "%~dp0"

REM ---- 0. 环境检查 ----
where python >nul 2>&1 || (echo [错误] 未检测到 python，请先安装并加入 PATH。 & pause & exit /b 1)

REM ---- 1. 选择解释器（优先虚拟环境，回退系统 Python）----
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"

REM ---- 2. 后台拉起后端（uvicorn）----
REM 将 uvicorn 作为独立进程启动；PID 记录到 data\server.pid 便于退出时回收
set "APP=backend.main:app"
start "dafeiyu-backend" /min cmd /c ""%PYTHON%" -m uvicorn %APP% --host 127.0.0.1 --port 8765 > data\server.log 2>&1 & echo %errorlevel% > data\server.pid"

REM ---- 3. 等待后端就绪（轮询 /health，最多 30 秒）----
set "READY="
for /l %%i in (1,1,60) do (
    >nul 2>&1 curl -s "http://127.0.0.1:8765/health"
    if not errorlevel 1 (
        set "READY=1"
        goto ready
    )
    timeout /t 0.5 /nobreak >nul
)
:ready
if not defined READY (
    echo [错误] 后端未在 30 秒内就绪，请查看 data\server.log。
    pause
    exit /b 1
)

REM ---- 4. 拉起 Edge App 竖屏窗 ----
REM 窗口位置记忆：M1 固定 480x800 居中；后续版本可由前端 localStorage 回写并二次拉起传参
set "URL=http://127.0.0.1:8765"
start "dafeiyu" msedge --app=%URL% --window-size=480,800

echo 大肥鱼已启动。关闭本窗口不会关闭程序。
echo 退出后端：taskkill /F /PID (见 data\server.pid)
pause
