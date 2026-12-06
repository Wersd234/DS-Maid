# Project Dafeiyu（大肥鱼桌面 AI 伴侣）

轻量级 Windows 桌面 AI 伴侣，二次元看板娘质感，基于 DeepSeek 鲸鱼女仆「大肥鱼」。

## 快速开始

```powershell
# 1. 初始化工程骨架（幂等）
powershell -ExecutionPolicy Bypass -File scripts\init_project.ps1

# 2. 创建虚拟环境并安装依赖（要求 Python 3.11/3.12）
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 3. 设置 API Key（环境变量）
#    Windows:  setx DEEPSEEK_API_KEY "sk-xxxx"   （新开终端生效）

# 4. 放置 3D 模型
#    从 https://github.com/tegnike/deepseek-chan-vrm 下载 DeepSeek-chan.vrm
#    放入 static\models\DeepSeek-chan.vrm

# 5. 启动
launch.bat
```

## 目录结构

见 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) §1.1 与 [DESIGN.md](DESIGN.md) §7。

## 里程碑

| 版本 | 内容 | 状态 |
|------|------|------|
| V0.1 (M1) | 双模渲染骨架 + 基础大脑 + edge-tts 语音 + GPU Guard | 进行中 |
| V0.2 (M2) | `.vrma` 动作、Raycaster 部位互动、背景切换、2D 快照工具 | 规划 |
| V0.3 (M3) | 持久记忆、离线 STT、定时看屏关怀、本地工具 | 规划 |
| V1.0 (M4) | GPT-SoVITS 定制音色、离线打包、断线重连与日志 | 规划 |

## 环境要求

- Windows 10/11
- Python 3.11 / 3.12
- 可选 NVIDIA 显卡（无 NVIDIA 卡时 GPU Guard 自动降级为进程/全屏检测模式）
- 依赖 Edge 浏览器（`msedge --app` 模式拉起竖屏窗口）
