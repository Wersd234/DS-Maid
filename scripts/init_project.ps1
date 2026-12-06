# Project Dafeiyu（大肥鱼桌面 AI 伴侣）目录初始化脚本
# 用途：幂等地创建 M1 所需目录与占位文件；校验 Python 版本。
# 用法：powershell -ExecutionPolicy Bypass -File scripts\init_project.ps1
# 说明：可重复执行；已存在的目录/占位文件会被跳过（不覆盖）。

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

Write-Host "==> 初始化 Project Dafeiyu 工程目录于: $root" -ForegroundColor Cyan

# 1) 校验 Python >= 3.11
$pyVersion = & python -c "import sys; print('.'.join(map(str, sys.version_info[:2])))" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $pyVersion) {
    Write-Host "[错误] 未检测到 python，请先安装 Python 3.11/3.12 并加入 PATH。" -ForegroundColor Red
    exit 1
}
$pyMajorMinor = [version]$pyVersion
if ($pyMajorMinor -lt [version]"3.11") {
    Write-Host "[错误] 需要 Python >= 3.11，当前为 $pyVersion。请升级。" -ForegroundColor Red
    exit 1
}
Write-Host "    Python 版本: $pyVersion" -ForegroundColor Green

# 2) 创建目录（幂等）
$dirs = @(
    "data",
    "backend",
    "scripts",
    "static\vendor",
    "static\models",
    "static\motions",
    "static\sprites\2d",
    "static\backgrounds",
    "static\audio"
)
foreach ($d in $dirs) {
    $target = Join-Path $root $d
    if (-not (Test-Path $target)) {
        New-Item -ItemType Directory -Path $target -Force | Out-Null
        Write-Host "    [创建目录] $d"
    }
}

# 3) 创建占位文件（已存在则跳过）
function Ensure-File($relPath, $content) {
    $target = Join-Path $root $relPath
    if (-not (Test-Path $target)) {
        Set-Content -Path $target -Value $content -Encoding UTF8
        Write-Host "    [创建文件] $relPath"
    }
}

Ensure-File "data\.gitkeep" ""
Ensure-File "static\models\PLACEHOLDER.txt" "请从 https://github.com/tegnike/deepseek-chan-vrm 下载 DeepSeek-chan.vrm 放入本目录，命名为 DeepSeek-chan.vrm"
Ensure-File "static\motions\.gitkeep" ""
Ensure-File "static\sprites\2d\.gitkeep" ""
Ensure-File "static\backgrounds\README.txt" "M1 先使用前端 CSS 渐变占位背景。放入 bg_morning/bg_day/bg_dusk/bg_night.jpg 后，前端会自动切换到真实图片。"
Ensure-File "static\vendor\README.txt" "离线回退目录（M1 仅预留，不强制下载）。如需离线，请放置 three@0.180.0 与 @pixiv/three-vrm@3.5.5 的 .module.js 文件。"
Ensure-File "static\audio\.gitkeep" ""

Write-Host "==> 骨架初始化完成。" -ForegroundColor Cyan
Write-Host "后续手动步骤:" -ForegroundColor Yellow
Write-Host "  1) 设置系统环境变量 DEEPSEEK_API_KEY"
Write-Host "  2) python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt"
Write-Host "  3) 下载 DeepSeek-chan.vrm 放入 static\models\"
Write-Host "  4) 双击 launch.bat 启动"
