# Project Dafeiyu（大肥鱼桌面 AI 伴侣）

轻量级 Windows 桌面 AI 伴侣，二次元看板娘质感，基于 DeepSeek 鲸鱼女仆「大肥鱼」。

> 人格基于 `大肥鱼角色卡.txt` 的「DeepSeek 小鲸鱼」设定，按桌面单用户、语音朗读和 JSON 动作契约做了改编。

![大肥鱼 MMD 原生渲染预览](docs/mmd_preview.png)

## 互动与视角

- **视角**：在角色区域按住鼠标拖动旋转、滚轮缩放；点底部 `📷` 依次切换「全身 / 半身 / 近景 / 侧面」。
- **动作**：待机使用 `原神少女 初始站立pose.vmd` 的定型站姿；对话返回后按 `mood` 从其他 `.vmd` 自动挑一个手势（如开心时摊手、害羞时放胸口），长语音会在中途再换一个手势，形成“边说边比划”的感觉。`🎭` 可手动轮播全部动作；`motion` 会先按 `config.yaml` 的 `model.motion_map` 映射到文件名关键词。动作切换带 0.28s 画面交叉淡化，动作播完自动回到待机姿势。
- **点击互动**：直接点角色头部会摸头（开心/害羞），点身体、裙摆、鞋子分别触发惊讶、害羞吐槽、怕痒反应；同时切换表情、播放短句语音并弹出爱心/符号反馈。按住拖动旋转视角不会误触，背景空白处点击无反应。
- **语音输入**：按住 `Ctrl+Alt+Space`（可在 `config.yaml` 改）或点底部 `🎙️` 说话，松开后本地 SenseVoice 识别，自动进入对话 → TTS → 表情/手势链路；静音或环境噪声会被过滤。
- **本地工具**：可以直接说“现在几点”“音量调到 40”“记个待办：明天买牛奶”，模型会调用本地时间/音量/待办工具，再用角色语气回复。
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

# 2. 创建虚拟环境并安装依赖（要求 Python 3.11+，当前验证 3.13）
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 3. 准备前端 vendor（Babylon 9.15 + babylon-mmd 1.3，一次性，需网络）
python scripts\prepare_vendor.py

# 4. 准备本地 STT 模型（SenseVoice int8，约 163MB，一次性）
python scripts\prepare_stt.py

# 5. 放置模型：大肥鱼_吊带袜.pmx + textures/ 放入 static\models\dafeiyu\
#    （首次启动会自动修复已知断链贴图）

# 6. 设置 API Key / 本地网关（见下方「接入模型服务」）

# 7. 启动（launch.bat 会自动检查 vendor 并修复贴图）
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
> **STT 依赖宿主机麦克风与全局热键，Docker 模式默认不可用**（模型也不进镜像）；语音输入请用本地 `launch.bat`。

## 目录结构

见 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) §1.1 与 [DESIGN.md](DESIGN.md) §7。

## 里程碑

| 版本 | 内容 | 状态 |
|------|------|------|
| V0.1 (M1) | 原生 MMD `.pmx` 直载 + 裙摆 Bullet 物理 + 双模 + 基础大脑 + edge-tts 对口型 | ✅ 已完成（2026-12-06） |
| V0.2 (M2) | `.vmd` 动作、`scene.pick` 部位互动、背景切换、2D 快照工具 | ✅ 当前范围完成：动作播放 / motion 映射 / 画面淡化 + `scene.pick` 摸头与身体互动；背景图与 3D 快照按需求不做 |
| V0.3 (M3) | 持久记忆、离线 STT、定时看屏关怀、本地工具 | ✅ 当前范围完成：SQLite 记忆 + SenseVoice STT/热键 + 本地工具（时间/音量/待办）；主动看屏按需求关闭 |
| V1.0 (M4) | GPT-SoVITS 定制音色、离线打包、断线重连与日志 | 规划 |

## 环境要求

- Windows 10/11
- 本地开发：Python 3.11+（当前验证 3.13）
- Docker 部署：Docker Desktop
- 可选 NVIDIA 显卡（无 NVIDIA 卡时 Perf Guard 自动降级为 CPU/进程检测模式）
- 依赖 Edge 浏览器（`msedge --app` 模式拉起竖屏窗口）

## 语音输入与本地工具

- 本地 STT 使用 `sherpa-onnx` + SenseVoice int8，模型约 163MB，运行 `python scripts\prepare_stt.py` 下载到 `models/stt/`。
- 默认按住 `Ctrl+Alt+Space` 说话，松开识别；也可以点对话框里的 🎙️ 按钮开始/停止。热键和模型路径在 `config.yaml` 的 `stt` 段。
- 识别结果会自动进入对话链（Brain → TTS → 表情/手势）；静音或环境噪声会被 RMS 阈值过滤，不会瞎编。
- 工具调用支持：查时间、查/调系统音量、添加/查看/完成待办。直接说“现在几点”“音量调到 40”“记个待办：明天买牛奶”即可。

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
