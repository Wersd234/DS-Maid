@echo off
chcp 65001 >nul
title 大肥鱼 Dafeiyu
setlocal

cd /d "%~dp0"

REM ---- 1. 选择解释器 ----
set "PYTHON="
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if not defined PYTHON ( where py >nul 2>&1 && set "PYTHON=py -3" )
if not defined PYTHON ( where python >nul 2>&1 && set "PYTHON=python" )
if not defined PYTHON (
    echo [错误] 未找到 Python 解释器。请先运行 scripts\init_project.ps1 创建 .venv，或安装 Python 3.11/3.12。
    pause
    exit /b 1
)

REM ---- 2. 准备 vendor / 贴图修复 ----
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

REM ---- 3. 后端未运行则拉起 ----
if not exist "data" mkdir "data"
>nul 2>&1 curl -s --max-time 2 "http://127.0.0.1:8765/health"
if errorlevel 1 (
    start "dafeiyu-backend" cmd /c "%PYTHON% -m uvicorn backend.main:app --host 127.0.0.1 --port 8765 > data\server.log 2>&1"
)

REM ---- 4. 等待就绪（最多 60 秒）----
set "READY="
for /l %%i in (1,1,60) do (
    >nul 2>&1 curl -s --max-time 2 "http://127.0.0.1:8765/health"
    if not errorlevel 1 (
        set "READY=1"
        goto :ready
    )
    >nul ping -n 2 127.0.0.1
)
:ready
if not defined READY (
    echo [错误] 后端未在 60 秒内就绪，请查看 data\server.log。
    pause
    exit /b 1
)

REM ---- 5. 无框 Edge 竖屏窗 ----
start "dafeiyu" msedge --app=http://127.0.0.1:8765 --window-size=480,800

echo 大肥鱼已启动。
echo 关闭后端：taskkill /FI "WINDOWTITLE eq dafeiyu-backend"
pause