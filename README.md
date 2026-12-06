# Project Dafeiyu（大肥鱼桌面 AI 伴侣）

轻量级 Windows 桌面 AI 伴侣，二次元看板娘质感，基于 DeepSeek 鲸鱼女仆「大肥鱼」。

![大肥鱼 MMD 原生渲染预览](docs/mmd_preview.png)

## 互动与视角

- **视角**：在角色区域按住鼠标拖动旋转、滚轮缩放；点底部 `📷` 依次切换「全身 / 半身 / 近景 / 侧面」。
- **动作**：把 `.vmd` 动作文件放入 `static/motions/` 后，点底部 `🎭` 依次播放；对话返回的 `motion` 若匹配到同名 `.vmd` 也会自动播放。无 `.vmd` 时退化为「点头/摇摆/思考」等头部程序化动作。
- **表情 / 口型**：对话 `mood` 映射到日文形态键；TTS 播放时按音频振幅驱动 `あ` 口型。
- **物理**：裙摆 / 发丝为原生 Bullet 物理（SPR 单线程 WASM），已做步长钳位与防炸处理。

## 两种运行方式

| 方式 | 命令 | 适用 |
|------|------|------|
| **Docker 部署（推荐/最终形态）** | `launch-docker.bat` | 后端容器化，客户端仅无框 Edge 网址 |
| 本地开发调试 | `launch.bat` | 便于调试 GPU 监控 / 看屏截屏 |

## 快速开始（本地开发）

```powershell
# 1. 初始化工程骨架（幂等）
powershell -ExecutionPolicy Bypass -File scripts\init_project.ps1

# 2. 创建虚拟环境并安装依赖（要求 Python 3.11/3.12）
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 3. 准备前端 vendor（Babylon 9.15 + babylon-mmd 1.3，一次性，需网络）
python scripts\prepare_vendor.py

# 4. 放置模型：大肥鱼_吊带袜.pmx + textures/ 放入 static\models\dafeiyu\
#    （首次启动会自动修复已知断链贴图）

# 5. 设置 API Key / 本地网关（见下方「接入模型服务」）

# 6. 启动（launch.bat 会自动检查 vendor 并修复贴图）
launch.bat
```

## 快速开始（Docker 部署）

```powershell
# 1. 准备 .env（或设置环境变量 DEEPSEEK_API_KEY）
copy .env.example .env
#    编辑 .env，填入 DEEPSEEK_API_KEY

# 2. 一键启动：构建镜像 + 拉起容器 + 无框 Edge 竖屏窗
launch-docker.bat

# 或手动：
docker compose up -d --build
start msedge --app=http://127.0.0.1:8765 --window-size=480,800

# 停止：
docker compose down
```

> 客户端只是一个**无框 Edge 窗口**，指向 `http://127.0.0.1:8765`，无需安装 Python 或其他运行时。
> 容器内 `mss` 看屏受限（默认无法截宿主机屏幕），本地模式正常；NVML 需 GPU 直通配置（见 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) §7）。

## 目录结构

见 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) §1.1 与 [DESIGN.md](DESIGN.md) §7。

## 里程碑

| 版本 | 内容 | 状态 |
|------|------|------|
| V0.1 (M1) | 原生 MMD `.pmx` 直载 + 裙摆 Bullet 物理 + 双模 + 基础大脑 + edge-tts 对口型 | 进行中 |
| V0.2 (M2) | `.vmd` 动作、`scene.pick` 部位互动、背景切换、2D 快照工具 | 规划 |
| V0.3 (M3) | 持久记忆、离线 STT、定时看屏关怀、本地工具 | 规划 |
| V1.0 (M4) | GPT-SoVITS 定制音色、离线打包、断线重连与日志 | 规划 |

## 环境要求

- Windows 10/11
- 本地开发：Python 3.11 / 3.12
- Docker 部署：Docker Desktop
- 可选 NVIDIA 显卡（无 NVIDIA 卡时 Perf Guard 自动降级为 CPU/进程检测模式）
- 依赖 Edge 浏览器（`msedge --app` 模式拉起竖屏窗口）

## 接入模型服务

`config.yaml` 的 `llm` 段决定对话后端：

```yaml
llm:
  base_url: "http://192.168.0.58:1234/v1"   # 本地网关（OpenAI 兼容）
  model: "deepseek-v4-flash"
  api_key: "123"                            # 或设置环境变量 DEEPSEEK_API_KEY
  transport: "urllib"                       # urllib=stdlib，兼容 HTTP/1.0 网关；openai=httpx
```

> 说明：本地网关若基于 HTTP/1.0（如 Python `http.server`），`httpx`/`AsyncOpenAI` 会挂起，
> 因此默认 `transport: urllib`（stdlib，经 `asyncio.to_thread` 非阻塞）。切换到标准云端
> DeepSeek/OpenAI 时改 `transport: openai` 即可。模型偶发不遵守 JSON 契约时，前端会回退为
> 白话台词，不会中断对话。
