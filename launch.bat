@echo off
chcp 65001 >nul
title 大肥鱼 Dafeiyu
setlocal

cd /d "%~dp0"

REM ---- 1. 选择解释器：优先 .venv，其次 py -3，最后 python ----
set "PYTHON="
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if not defined PYTHON ( where py >nul 2>&1 && set "PYTHON=py -3" )
if not defined PYTHON ( where python >nul 2>&1 && set "PYTHON=python" )
if not defined PYTHON (
    echo [错误] 未找到 Python 解释器。请先运行 scripts\init_project.ps1 创建 .venv，或安装 Python 3.11/3.12。
    pause
    exit /b 1
)

REM ---- 1.5 准备 vendor（首次运行）与贴图修复 ----
if not exist "static\vendor\babylon-mmd\esm\index.js" (
    echo [准备] 首次运行：下载并准备 Babylon / babylon-mmd vendor ...
    %PYTHON% scripts\prepare_vendor.py
    if errorlevel 1 (
        echo [错误] vendor 准备失败，请检查网络后重试。
        pause
        exit /b 1
    )
)
echo [检查] 修复 PMX 断链贴图 ...
%PYTHON% scripts\fix_pmx_paths.py

REM ---- 2. 后台拉起 uvicorn（独立窗口，标题 dafeiyu-backend）----
if not exist "data" mkdir "data"
start "dafeiyu-backend" cmd /c "%PYTHON% -m uvicorn backend.main:app --host 127.0.0.1 --port 8765 > data\server.log 2>&1"

REM ---- 3. 等待后端就绪（轮询 /health，最多 30 秒）----
set "READY="
for /l %%i in (1,1,60) do (
    >nul 2>&1 curl -s "http://127.0.0.1:8765/health"
    if not errorlevel 1 (
        set "READY=1"
        goto :ready
    )
    timeout /t 0.5 /nobreak >nul
)
:ready
if not defined READY (
    echo [错误] 后端未在 30 秒内就绪，请查看 data\server.log。
    pause
    exit /b 1
)

REM ---- 4. 拉起无框 Edge 竖屏窗（客户端 = 网址）----
start "dafeiyu" msedge --app=http://127.0.0.1:8765 --window-size=480,800

echo 大肥鱼已启动（后端窗口标题：dafeiyu-backend）。
echo 关闭后端：关闭 dafeiyu-backend 窗口，或执行：
echo   taskkill /FI "WINDOWTITLE eq dafeiyu-backend"
pause
