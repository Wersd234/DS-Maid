# 大肥鱼（Project Dafeiyu）V0.1 工程实施方案

> 依据 `DESIGN.md` 拆解。本方案仅描述**实施路径**与**接口契约**，不包含业务代码实现。
> 方案确认后再编写 V0.1 代码。

---

## 0. 方案总览

| 里程碑 | 本次范围 | 交付物 |
|--------|----------|--------|
| M1 · V0.1 | 双模渲染骨架 + 基础大脑 + 语音 + GPU Guard | 目录骨架、`main.py`、`brain.py`、`vision.py`、`voice.py`、`gpu_guard.py`、`index.html`、`launch.bat` |
| M2+ | 不在本次 | 延后 |

**M1 硬边界**：单文件原生前端（无构建链）、Edge `--app` 竖屏壳、3D/2D 迟滞切换、DeepSeek 对话+看屏、edge-tts 朗读、NVML 监控。**`.vrma` 播放、Raycaster 点击、记忆、STT 均不在 M1**（M1 用程序化 A-Pose 微摆回退）。

---

## 1. 目录初始化脚本

### 1.1 目标目录结构（M1 落地形态）

```text
project-dafeiyu/
├── DESIGN.md
├── IMPLEMENTATION_PLAN.md        # 本文件
├── config.yaml
├── requirements.txt
├── launch.bat                    # 本地运行：拉起 Python uvicorn + Edge
├── launch-docker.bat             # Docker 部署：拉起容器 + 无框 Edge
├── Dockerfile                    # 后端镜像（FastAPI + 静态资源）
├── docker-compose.yml            # 容器编排（含数据卷/健康检查）
├── .dockerignore                 # 镜像构建上下文排除
├── README.md
├── .gitignore
├── scripts/
│   └── init_project.ps1          # 目录初始化脚本（含占位文件生成）
├── data/
│   └── .gitkeep
├── backend/
│   ├── __init__.py
│   ├── config.py
│   ├── main.py
│   ├── brain.py
│   ├── gpu_guard.py
│   ├── vision.py
│   ├── voice.py
│   └── memory.py                 # M1 仅建表/占位，M3 启用
├── static/
│   ├── index.html
│   ├── vendor/                   # 离线回退（可选，M1 留空 + README 说明）
│   ├── models/
│   │   └── DeepSeek-chan.vrm     # 占位（需用户从 tegnike/deepseek-chan-vrm 获取）
│   ├── motions/                  # M2 使用，M1 留空 + .gitkeep
│   ├── sprites/
│   │   └── 2d/                   # M1 留空 + .gitkeep（M2 生成快照）
│   ├── backgrounds/
│   │   └── bg_placeholder.jpg    # 占位背景（M1 先用纯色/渐变 CSS 兜底）
│   └── audio/                    # 运行时 TTS 临时目录（启动自动清理）
```

### 1.2 初始化脚本 `scripts/init_project.ps1`

- **职责**：幂等地创建上述全部目录与占位文件；校验 Python ≥ 3.10；生成 `.gitignore`；打印后续手动步骤清单（下载 VRM、设置 `DEEPSEEK_API_KEY`）。
- **幂等规则**：目录已存在不报错；占位文件存在则跳过（`-Force` 仅在明确参数下覆盖）。
- **占位背景兜底**：M1 无真实背景图时，前端用 4 段 CSS 渐变模拟 `morning/day/dusk/night`，不阻塞验收。

### 1.3 `launch.bat`（M1 一键启动）

```bat
@echo off
title 大肥鱼 Dafeiyu
cd /d "%~dp0"
:: 1) 启动 Python venv 或系统 Python，后台拉起 uvicorn main:app --host 127.0.0.1 --port 8765
:: 2) 等待 /health 就绪（timeout 轮询）
:: 3) msedge --app=http://127.0.0.1:8765 --window-size=480,800 --window-position=...
::    窗口位置记忆：M1 用前端 localStorage 记录并二次拉起传参；或 M1 固定 480,800 居中。
:: 4) 退出时杀掉 uvicorn 子进程（标签化任务 / PID 文件）
```

---

## 2. 依赖版本锁定

### 2.1 Python 依赖（`requirements.txt`，锁定主版本）

| 包 | 锁定版本 | 用途 | 说明 |
|----|----------|------|------|
| `fastapi` | `==0.165.*` | Web 框架 | 与 uvicorn 兼容 |
| `uvicorn[standard]` | `==0.55.*` | ASGI 服务器 | 注意 0.55 起不再支持 Py3.10，见兼容性注记 |
| `websockets` | `>=14,<16` | WebSocket | 由 uvicorn 依赖解析 |
| `pydantic` | `>=2.7` | 数据校验 | fastapi 依赖 |
| `pyyaml` | `>=6.0` | 配置读取 | |
| `openai` | `>=1.30` | AsyncOpenAI(DeepSeek) | 必须使用 `AsyncOpenAI` 异步客户端 |
| `mss` | `>=9.0` | 截屏 | |
| `pillow` | `>=10.0` | 图像缩放/JPEG | |
| **`nvidia-ml-py`** | `==13.595.*` | GPU 监控 | **官方包，代码内 `import pynvml`**，禁用旧第三方 `pynvml` |
| `psutil` | `>=5.9` | 进程/全屏检测 | |
| `edge-tts` | `==7.3.*` | 语音合成 | MVP |

**兼容性注记**：`uvicorn 0.55` 已移除 Python 3.10 支持；M1 目标解释器取 **Python 3.11/3.12**，并在 README 说明。若环境锁定 3.10，则回退锁定 `uvicorn==0.30.*` 并在本表更新（实施时按实测环境定版）。

### 2.2 前端 CDN 依赖（`<script type="importmap">` 锁定）

| 模块 | 锁定版本 | CDN 地址 | 说明 |
|------|----------|----------|------|
| `three` | `0.180.0` | `https://cdn.jsdelivr.net/npm/three@0.180.0/build/three.module.js` | 与 three-vrm 3.5.x 官方示例配对 |
| `three/addons/` | `0.180.0` | `https://cdn.jsdelivr.net/npm/three@0.180.0/examples/jsm/` | GLTFLoader 等 |
| `@pixiv/three-vrm` | `3.5.5` | `https://cdn.jsdelivr.net/npm/@pixiv/three-vrm@3/lib/three-vrm.module.min.js` | VRM 1.0 加载 |
| `@pixiv/three-vrm/animation` | `3.5.5` | `https://cdn.jsdelivr.net/npm/@pixiv/three-vrm@3/lib/three-vrm-animation.module.min.js` | M2 `.vrma` 播放用（M1 仅预留 import 注释） |

- **配对依据**：three-vrm 3.5.x 官方示例使用 `three@0.180.0`，peer 依赖 `three >= 0.137`；本次用 WebGLRenderer（非 WebGPU），锁 `0.180.0` 安全。
- **离线回退**：`static/vendor/` 放置同版本 `.module.js`，前端 `importmap` 优先本地、CDN 兜底（或按可用性探测回退）。

### 2.3 `.vrma` / VRM 规格锁定

| 资产 | 规格锁定 | 说明 |
|------|----------|------|
| 角色模型 | **VRM 1.0**（`.vrm`） | three-vrm 3.x 仅完整支持 VRM 1.0；M1 加载 `DeepSeek-chan.vrm` |
| 动画文件 | **`.vrma`（VRMC_vrm_animation-1.0 规格）** | 需包含 `humanoid bone` + `expression` track；由 `@pixiv/three-vrm/animation` 的 `VRMAnimationLoaderUtils` 解析 |
| M1 动作策略 | 无 `.vrma` 时回退**程序化 A-Pose 微摆** | 放下 T-Pose 双臂 + 正弦呼吸 + 随机眨眼 + lookAt |
| 资产来源 | 模型：`tegnike/deepseek-chan-vrm` 仓库 | 需用户手动下载放入 `static/models/` |

---

## 3. 前后端模块接口签名

### 3.1 后端模块接口（Python 签名级）

#### `backend/config.py`
```python
@dataclass
class AppConfig: host: str; port: int; window_width: int; window_height: int
@dataclass
class LLMConfig: base_url: str; model: str; api_key_env: str; max_history_turns: int
@dataclass
class GpuGuardConfig: default_override: str; poll_interval_sec: float
    to_2d_gpu_pct: int; to_2d_vram_pct: int; to_2d_hold_sec: float
    to_3d_gpu_pct: int; to_3d_vram_pct: int; to_3d_hold_sec: float
    release_vram_pct: int; game_whitelist: list[str]
@dataclass
class VisionConfig: monitor_index: int; auto_watch_enabled: bool; auto_watch_interval_min: int
@dataclass
class VoiceConfig: tts_provider: str; edge_voice: str; stt_enabled: bool; ptt_hotkey: str

def load_config(path: str) -> ConfigBundle: ...          # YAML + 环境变量覆盖(API Key)
```

#### `backend/main.py`
```python
app = FastAPI(title="dafeiyu", version="0.1.0")
@app.get("/")                                  -> FileResponse(static/index.html)
@app.get("/api/config")                        -> ConfigView   # 非敏感初始化数据
@app.post("/api/chat")                         -> ChatReply    # 见 3.3
@app.post("/api/mode")                         -> ModeResult    # 见 3.3
@app.post("/api/dnd")                          -> DndResult
@app.post("/api/save_sprite")                  -> SaveSpriteResult  # M2，M1 预留
@app.websocket("/ws")                          -> ws_handler(websocket)
def startup_hooks(): ...                        # 清理 audio/、启动 gpu_guard/vision 后台协程
```

#### `backend/brain.py`
```python
class Brain:
    def __init__(self, cfg, memory, vision, voice): ...
    async def chat(self, text: str, watch_screen: bool,
                   source: Literal["text","tap","voice"]) -> BrainReply
        # BrainReply: mood, motion, reply, audio_url, memory_note
    async def _call_deepseek(self, messages) -> dict     # AsyncOpenAI + json_object
    def _build_system_prompt(self, memories) -> str      # 性格 + 记忆注入 + <=60字限制
```
- 视觉图像 Base64 仅放入 `user` 角色 `content` 列表（铁律 5）。
- 所有 `openai` 调用使用 `AsyncOpenAI`（铁律 6）。

#### `backend/gpu_guard.py`
```python
class GPUGuard:
    def __init__(self, cfg, ws_broadcast): ...
    async def run(self): ...               # 每 2.0s 采样 + 迟滞状态机 + 广播 render_mode
    def _sample(self) -> GPUMetrics | None  # 走 asyncio.to_thread 调 pynvml（防阻塞）
    def _detect_game(self) -> bool          # psutil 进程名 ∩ whitelist
    def _transition(self, metrics) -> Optional[RenderModeCmd]
    def set_override(self, mode: str) -> ModeResult
    def shutdown(self): ...                  # nvmlShutdown 兜底
```

#### `backend/vision.py`
```python
class Vision:
    def __init__(self, cfg, ws_broadcast): ...
    async def capture_and_analyze(self) -> Optional[str]  # mss 截屏→PIL→Base64→Brain
    async def auto_watch_loop(self): ...       # 默认关闭；勿扰/全屏/无活动跳过
    def _should_skip(self) -> bool             # 勿扰 || 游戏 || 无键鼠活动
```

#### `backend/voice.py`
```python
class BaseTTSProvider(ABC):                 # 抽象基类，供 M4 替换 GPT-SoVITS
    @abstractmethod async def synthesize(self, text, out_path) -> None
class EdgeTTSProvider(BaseTTSProvider): ...
class Voice:
    def __init__(self, cfg): ...
    async def speak(self, text) -> str        # 返回 /static/audio/xxx.mp3 相对 URL
    def cleanup(self, keep_last=3): ...       # 启动时清理过期音频
```

#### `backend/memory.py`（M1 仅建表与占位）
```python
class Memory:
    def __init__(self, db_path): ...
    def init_schema(self): ...                # messages / memories 两表
    def load_recent(self, turns: int) -> list[Message]
    def add_message(self, role, content, mood): ...
    def save_memory_note(self, note): ...
```

### 3.2 前端模块（`static/index.html` 内部模块划分）

| 模块 | 职责 | 关键导出（顶层函数/对象） |
|------|------|--------------------------|
| `Renderer3D` | 创建 WebGL canvas、加载 VRM、渲染循环、呼吸/眨眼/lookAt/A-Pose | `init()`, `disposeLevel1()`, `disposeLevel2()`, `rebuild()`, `setMood()`, `setLipSync(weight)` |
| `Renderer2D` | PNG 立绘 + CSS 呼吸微动画、闭嘴/张嘴切换 | `enter()`, `exit()`, `setMouth(open: bool)`, `setMood()` |
| `ModeManager` | 监听 `/ws` render_mode，执行 0.3s 淡入淡出 + 资源分级释放 | `applyMode(cmd)`, `transition(duration)` |
| `HUD` | 顶部状态栏/底部磨砂对话框/输入框/按钮 | `setModeBadge()`, `setGpuBadge(m)`, `typewriter(text)` |
| `AudioLayer` | Web Audio `AnalyserNode` 实时频谱 → 口型权重 | `play(url)`, `getLipWeight()` |
| `WSClient` | 连接 `/ws`、重连、事件分发 | `connect()`, `on(event,cb)` |
| `Background` | 4 时段背景 + 视差 | `setPeriod(p)`, `onMouseMove(parallax)` |

### 3.3 REST / WebSocket 契约（沿用 DESIGN §6.5，补充状态码与错误语义）

| 接口 | 请求 | 成功响应 | 错误语义 |
|------|------|----------|----------|
| `GET /api/config` | — | `{default_mode, period, bg_url, model_path, actions:[...], voice_ready}` | 404 静态缺失时兜底默认 |
| `POST /api/chat` | `{text, watch_screen=false, source}` | `{mood, motion, reply, audio_url}` | 500 + `{detail}`（无 Key 时提示配置） |
| `POST /api/mode` | `{override: auto\|force_3d\|force_2d}` | `{override, active_mode}` | 400 非法值 |
| `POST /api/dnd` | `{enabled: bool}` | `{enabled}` | — |
| `WS /ws` | 客户端发 `{type:"ping"}` | 服务端推送 `render_mode` / `assistant_speak` / `bg_change` | 断线自动重连（前端指数退避） |

---

## 4. 异常边界处理方案

### 4.1 NVML（`nvidia-ml-py`）异常边界

| 场景 | 处理策略 |
|------|----------|
| `nvmlInit()` 失败（无驱动/无 NVIDIA 卡/库缺失，抛 `NVMLError`） | 捕获 → `gpu_guard` 进入**跨显卡降级模式**：仅 `psutil` 进程白名单 + 全屏检测触发 2D；保留手动三态；每 60s 重试 `nvmlInit`（驱动更新后可恢复） |
| 单次采样异常（显卡被占用/瞬时不可用，抛 `NVMLError`） | 本次采样返回 `None`，**跳过本周期状态机**，不崩溃协程；错误计数累加 |
| `nvmlDeviceGetUtilizationRates` 返回 0/异常 | 兜底默认 0；以内存占用为辅 |
| 线程安全 | 所有 pynvml 调用经 `asyncio.to_thread` 且用同一 `threading.Lock` 串行化（NVML 非线程安全） |
| 主循环非阻塞 | 采样、游戏检测全部 `asyncio.to_thread`，**FastAPI 事件循环只做状态机与广播**（铁律 6） |
| 退出清理 | 注册 `atexit`/生命周期钩子调用 `nvmlShutdown()`，并置 `self._shutdown=True` 终止循环 |

**降级模式决策树**：`override != auto` → 直接采纳；`NVML 可用` → 迟滞状态机；`NVML 不可用` → 进程/全屏规则。

### 4.2 Three.js 资源销毁异常边界

| 场景 | 处理策略 |
|------|----------|
| **Level 1（停帧）** | `cancelAnimationFrame(rafId)` 幂等（重复调用无害）；canvas `hidden` 类隐藏；**不 dispose** 以保缓存 |
| **Level 2（释放显存）** | 遍历场景树：`geometry`/`material`/`texture` 逐项 `dispose()`，**按 `uuid` 去重**避免共享资源二次 dispose；随后 `renderer.dispose()` + `renderer.forceContextLoss()`；移除 canvas 节点 |
| 上下文已丢失（`webglcontextlost` 事件） | 统一走 Level 2 路径；重建时先检查 `WebGLRenderingContext` 是否存在再创建，避免死循环创建失败 |
| 重复/竞态销毁（mode 快速切换） | 每次 dispose 前置 `state` 标记（`'2d'|'3d'|'disposing'`），`rebuild()` 仅在 `state==='2d'` 时允许；dispose 与 rebuild 均幂等 |
| dispose 抛错（材质/纹理为 null） | 全链路 try/catch，单项失败记日志跳过，不中断其余项；finally 置状态为完成 |
| 重建失败（VRM 文件缺失/损坏） | 捕获 loader 错误 → 前端回退 2D 兜底立绘 + HUD 提示；不白屏 |
| 窗口缩放/DPR 变化 | resize 监听重建 viewport，`renderer.setSize` 幂等 |

### 4.3 其它共享边界

- **WebSocket 断线重连**：前端指数退避（1s→2s→…上限 30s），重连后重放当前 `render_mode` 快照。
- **TTS 并发**：同一时刻仅 1 个朗读（队列化），防多音频叠放冲突；audio 目录保留最近 3 条。

---

## 5. 里程碑总览与任务拆解（M1–M4）

> 命名约定：任务编号 `M{n}-T{m}`；`*` = 该里程碑新增/启用的能力。每个任务含验收断言；后端任务建议附带 `pytest` 冒烟测试。

### 5.0 里程碑总览

| 里程碑 | 版本 | 主题 | 核心交付 | 对应 DESIGN § |
|--------|------|------|----------|---------------|
| M1 | V0.1 | MVP 双模与基础大脑 | 双模渲染骨架 + DeepSeek 对话 + 看屏 + edge-tts + GPU Guard | §8.1 |
| M2 | V0.2 | 二游灵魂与互动体验 | `.vrma` 动作、Raycaster 部位互动、背景切换、2D 快照工具 | §8.2 |
| M3 | V0.3 | 脱手语音与持久记忆 | SQLite 记忆、离线 STT、定时看屏关怀、本地工具 | §8.3 |
| M4 | V1.0 | 声音定制与最终润色 | GPT-SoVITS 音色、离线打包、断线重连与日志 | §8.4 |

**全局横切关注点（贯穿全部里程碑）**：铁律 1–6（透明窗口禁用 / 无构建链 / 2D 禁 Live2D / 官方 nvidia-ml-py / 视觉图像仅 user / 主循环非阻塞）；异常边界方案（§4）随里程碑迭代维护。

---

### 5.1 Milestone 1 · V0.1（MVP 双模与基础大脑）

| # | 任务 | 涉及文件 | 验收断言 |
|---|------|----------|----------|
| M1-T1 | 运行 `init_project.ps1` 生成骨架 | 全部目录 | 目录/占位文件齐备、幂等可重复执行 |
| M1-T2 | `requirements.txt` + 虚拟环境安装 | `requirements.txt` | `pip install -r` 无冲突，`import pynvml` 来自官方包 |
| M1-T3 | `config.py` YAML+环境变量加载 | `config.py`, `config.yaml` | 缺 Key 时给出明确报错指引 |
| M1-T4 | `main.py` 静态托管 + 生命周期 + audio 清理 | `main.py` | `GET /` 返回 index.html；启动清理 audio/ |
| M1-T5 | `gpu_guard.py` NVML 采样 + 迟滞状态机 + WS 广播 | `gpu_guard.py`, `main.py` | 模拟阈值切换正确；无 NVIDIA 卡走降级模式不崩溃 |
| M1-T6 | `brain.py` AsyncOpenAI 对话 + JSON 契约 + 看屏注入 | `brain.py` | 返回合法 JSON；图像仅在 user content |
| M1-T7 | `vision.py` mss 截屏→PIL→Base64→Brain | `vision.py` | 1280×720 内 JPEG；异步不阻塞主循环 |
| M1-T8 | `voice.py` edge-tts 抽象 + 合成 + 清理 | `voice.py` | 生成 mp3 并返回 URL；保留最近 3 条 |
| M1-T9 | `memory.py` 建表占位 | `memory.py` | 两表可创建（M3 才启用读写） |
| M1-T10 | `index.html` 三层架构 + importmap + WS | `index.html` | 无构建链；CDN 可加载 three/vrm |
| M1-T11 | Renderer3D：加载 VRM + 呼吸/眨眼/lookAt/A-Pose 微摆 | `index.html` | 自然垂手、呼吸、眨眼、看鼠标 |
| M1-T12 | Renderer2D + ModeManager 分级释放 | `index.html` | Level1 停帧 GPU≈0、0.1s 恢复；Level2 彻底释放 |
| M1-T13 | HUD + 打字机 + 输入框 + 模式/勿扰/背景按钮 | `index.html` | 交互可用 |
| M1-T14 | `launch.bat` 一键拉起 Edge 480×800 | `launch.bat` | 无地址栏独立窗口 |
| M1-T15 | 端到端联调 + 三态手动切换 + 高负载自动降级验证 | 全部 | 对照 DESIGN §8.1 三项验收标准 |

**验收对照（DESIGN §8.1）**：
1. `launch.bat` 无报错拉起 480×800 独立窗，背景 + 3D 角色自然动起来。
2. 文本或看屏后 3s 内贴合人设台词 + 张嘴朗读。
3. 手动锁定 3D/2D + 实测高负载自动切 2D（GPU→~0%），退出负载 30s 恢复 3D。

---

### 5.2 Milestone 2 · V0.2（二游灵魂与互动体验）

> 前置：M1 完成。新增 `.vrma` 动作系统、Raycaster 点击、背景时段切换、2D 立绘快照导出工具。

| # | 任务 | 涉及文件 | 验收断言 |
|---|------|----------|----------|
| M2-T1 | `.vrma` 动作资产收集与校验 | `static/motions/` | 含 idle/wave/shy 等；`VRMAnimationLoaderUtils` 可解析 |
| M2-T2 | 前端动作播放器：加载 `.vrma` + `VRMAnimation` 队列 | `index.html` | idle 随机触发、说话/点头/挥手可插播、无 `.vrma` 回退 A-Pose |
| M2-T3 | 随机待机小动作调度（20~40s） | `index.html` | 歪头/整理围裙/摆尾随机触发 |
| M2-T4 | `Raycaster` 部位点击检测（head/chest/hips） | `index.html` | 点头→happy+短台词；身体/尾巴→害羞/吐槽气泡 |
| M2-T5 | 多时段背景自动切换（morning/day/dusk/night） | `index.html`, `main.py` | 按时间切图 + `bg_change` WS 同步；无图时 CSS 兜底 |
| M2-T6 | 2D 立绘快照导出工具（`?capture_sprites=1`） | `index.html`, `main.py` | 导出 5 情绪透明 PNG 保存 `static/sprites/2d/` |
| M2-T7 | `/api/save_sprite` 后端落盘（校验/限流） | `main.py` | Base64 PNG 写入对应 mood 文件 |
| M2-T8 | 3D/2D 视觉一致性对位调整 | `index.html`, `static/sprites/2d/` | 切换构图/服装/打光无割裂感 |

**验收对照（DESIGN §8.2）**：
1. 人物不再静态站立，具备随机待机小动作与说话配合动作。
2. 鼠标点击头部/身体触发不同表情与短回应。
3. 一键生成与 3D 视角一致的 5 张 2D 差分透明立绘，3D/2D 切换无割裂感。

---

### 5.3 Milestone 3 · V0.3（脱手语音与持久记忆）

> 前置：M1 完成。启用 `memory.py` 读写、离线 STT、定时看屏关怀、基础 `tools.py`。

| # | 任务 | 涉及文件 | 验收断言 |
|---|------|----------|----------|
| M3-T1 | `memory.py` 读写：短期窗口 + 长期记忆提炼/检索 | `memory.py`, `brain.py` | 启动载入最近 12 轮；`memory_note` 写入 memories；注入 System Prompt（≤15 条） |
| M3-T2 | 本地 STT：`sherpa-onnx` + SenseVoice + VAD | `voice.py` | 离线按住热键说话→文本→回复 |
| M3-T3 | STT 全局热键（按住说话）+ 端点检测 | `voice.py`, `main.py` | 热键按住录音，释放即识别 |
| M3-T4 | 定时主动看屏关怀（间隔可配、默认关） | `vision.py` | 仅键鼠活动 + 非游戏/勿扰时静默截屏；`should_speak:false` 不打扰 |
| M3-T5 | `tools.py` 工具集注册 + Tool Calling 接入 | `tools.py`, `brain.py`, `main.py` | `create_todo`/`adjust_volume`/`switch_background`/`capture_screen` 可被模型调用 |
| M3-T6 | 工具执行结果回环到回复 | `brain.py` | 工具副作用落地 + 台词体现 |
| M3-T7 | 游戏/勿扰全静默策略校验 | 全部 | 全屏游戏/勿扰下绝对静默不弹窗不说话 |

**验收对照（DESIGN §8.3）**：
1. 重启后仍记得用户偏好事实。
2. 支持离线按住热键语音提问并回复；游戏全屏/勿扰模式下绝对静默。

---

### 5.4 Milestone 4 · V1.0（声音定制与最终润色）

> 前置：M3 完成。声音定制、离线打包、健壮性收尾。

| # | 任务 | 涉及文件 | 验收断言 |
|---|------|----------|----------|
| M4-T1 | GPT-SoVITS 本地 TTS Provider | `voice.py` | 实现 `BaseTTSProvider`；配置切 `gpt_sovits` 生效 |
| M4-T2 | Provider 抽象完善 + 降级链 | `voice.py` | 主音色失败自动回退 edge-tts |
| M4-T3 | 离线资源打包（`vendor/` 完整 Three/three-vrm 本地化） | `static/vendor/`, `index.html` | 断网可完整运行 |
| M4-T4 | WebSocket 断线重连 + 消息缓冲 | `index.html` | 重连后重放 render_mode 快照 |
| M4-T5 | 统一日志体系（文件 + 轮转） | `main.py` | 后端/前端关键事件落日志 |
| M4-T6 | 性能与内存回归 + 最终验收 | 全部 | 对照 DESIGN §8.4 与全局铁律 |

**验收对照（DESIGN §8.4）**：本地 GPT-SoVITS 定制女仆音色可无缝替换；断网离线可运行；断线自动重连不丢状态；日志可追踪问题。

---

## 6. 跨里程碑实施顺序与依赖

### 6.1 里程碑依赖图

```
M1 ──► M2 ──► M3 ──► M4
       ▲        ▲
       │        └── M3-T2/T3 需 M1 的 voice.py 抽象（BaseTTSProvider）
       └── M2-T6/T7 需 M1 的 static 静态托管 + /api 框架
```
- **M1 是地基**，M2–M4 全部建立其上；里程碑之间不并行交付，但里程碑内部任务可并行。
- **跨里程碑保留接口**：`BaseTTSProvider`（M1 建 → M4 替换）、`/api/save_sprite`（M1 预留 → M2 启用）、`memory.py` 建表（M1 → M3 读写）、`tools.py` 注册表（M3 建，M2 无）。

### 6.2 M1 内部并行策略

```
M1-T1 ─► M1-T2 ─► M1-T3 ─► M1-T4 ─┬─► M1-T6 ─► M1-T7 ─► M1-T8
                                   └─► M1-T5 ─────────────► M1-T15
M1-T9 / M1-T10 ─► M1-T11 ─► M1-T12 ─► M1-T13 ─► M1-T14 ──┘
```
- 后端链路（M1-T3–T8）与前端渲染（M1-T10–T13）可**并行**推进，最后 M1-T14/T15 联调。
- 每个文件产出后运行冒烟测试，避免大合并后再修。

### 6.3 发布门禁（每个里程碑交付前必须通过）

1. 该里程碑全部任务验收断言通过。
2. 全局六条铁律复查无违例。
3. `pytest` 冒烟 + 手动端到端回归通过。
4. 更新 README 版本表与方案文档 §5 勾选状态。

---

## 7. Docker 部署方案

### 7.1 部署架构

```text
+---------------------------------------------------------------+
| 客户端（无框 Edge --app）                                        |
|   msedge --app=http://127.0.0.1:8765 --window-size=480,800    |
|   （不装任何运行时，仅浏览器）                                      |
+-------------------------------▲--------------------------------+
                                │ http://127.0.0.1:8765
                                ▼
+---------------------------------------------------------------+
| Docker 容器（后端，镜像 dafeiyu:latest）                         |
|   FastAPI + uvicorn :8765                                       |
|   ├── backend/   （main/brain/gpu_guard/vision/voice/...）     |
|   ├── static/    （index.html + 模型/背景/立绘）                 |
|   └── data/       → 命名卷 dafeiyu_data（持久化 SQLite）        |
+---------------------------------------------------------------+
```

- **客户端 = 无框网址**：客户端只是一个无框 Edge 窗口，指向容器暴露的 URL，**零安装、无需 Python**。后端的一切（AI、GPU 监控、TTS、静态资源）都在容器内。
- **端口**：容器内 `8765` → 宿主机 `127.0.0.1:8765`，Edge 直接访问。

### 7.2 交付文件与职责

| 文件 | 职责 |
|------|------|
| `Dockerfile` | 基于 `python:3.12-slim`，装依赖、拷贝 `backend/`+`static/`+`config.yaml`，`uvicorn` 监听 `0.0.0.0:8765`，含 `/health` 健康检查 |
| `docker-compose.yml` | 服务编排：端口映射、`DEEPSEEK_API_KEY` 注入、`dafeiyu_data` 卷持久化记忆、健康检查、可选 NVIDIA GPU 直通 |
| `.dockerignore` | 排除 `.venv`/`data/*`/大体积资产/本地脚本，只把运行时必要文件打进镜像 |
| `launch-docker.bat` | 一键：`docker compose up -d --build` → 轮询 `/health` 就绪 → 拉起无框 Edge 480×800 |

### 7.3 镜像内外的运行差异（边界）

| 能力 | 容器内 | 说明 |
|------|--------|------|
| NVML GPU 监控 | 无 GPU 直通时不可用 | GPU Guard 自动降级为**进程/全屏检测**（铁律 4 的跨显卡降级路径）；如需 NVML，配 `deploy.resources` GPU 直通 |
| `mss` 截屏（看屏） | **受限** | 容器默认无法截宿主机屏幕；M1 看屏功能在容器内标注「受限/降级」，宿主模式正常。需跨宿主的截屏方案时延至后续里程碑 |
| `edge-tts` | 可用 | 纯网络 API，容器内正常 |
| 静态资源（VRM/背景/立绘） | 默认打进镜像或卷挂载 | 大体积资产建议 volume 挂载（compose 已预留注释） |
| 记忆 SQLite | 持久化 | `data/` 挂到 `dafeiyu_data` 命名卷，容器重建不丢记忆 |

### 7.4 两种运行方式并存

- **本地开发（`launch.bat`）**：venv + 本机 uvicorn，便于调试 GPU/截屏。
- **Docker 部署（`launch-docker.bat`）**：最终交付形态，客户端仅无框网址。
- 二者共享同一 `config.yaml`、`static/` 与接口契约，切换零改动。

### 7.5 Docker 部署验收

1. `docker compose up -d --build` 成功，`/health` 返回 200。
2. `launch-docker.bat` 拉起无框 Edge 480×800，显示占位背景 + 3D 角色。
3. 容器重建后记忆仍保留（命名卷生效）。
4. 无 NVIDIA 直通时 GPU Guard 走降级模式不崩溃。

---

## 8. 决策点（已确认，2026-12-06）

| 决策点 | 结论 |
|--------|------|
| 解释器版本 | **Python 3.11/3.12**（`uvicorn==0.55.*`，锁定 `fastapi==0.165.*`） |
| 依赖锁定粒度 | **`==` 完全锁定** |
| VRM/背景资产 | 用户稍后提供；M1 先用 **CSS 渐变占位背景**，模型缺失时**前端回退 2D 兜底立绘** |
| TTS 音色 | **`zh-CN-XiaoyiNeural`**（默认） |
| 离线回退 | `static/vendor/` **仅预留目录**，不强制下载 |
| **最终部署方式** | **Docker 部署**：后端容器化，客户端仅无框 Edge 网址；`launch.bat` 保留作本地开发调试 |

## 9. 需你确认的决策点（确认后即开始写 V0.1 代码）

1. **解释器版本**：目标 Python 3.11/3.12（推荐，uvicorn 0.55 兼容）？还是必须兼容 3.10（则回退 uvicorn==0.30）？
2. **依赖锁定粒度**：`requirements.txt` 用 `==` 完全锁定（推荐）还是 `>=` 宽松约束？
3. **VRM 与背景资产**：`DeepSeek-chan.vrm` 与背景图需你手动下载放置；M1 先用 CSS 渐变占位背景可否？
4. **TTS 音色**：默认 `zh-CN-XiaoyiNeural`（设计默认）确认？
5. **前端回退**：`vendor/` 离线回退 M1 仅预留目录，不强制下载本地文件，可否？
6. **容器内看屏（mss）受限**：容器默认无法截宿主机屏幕，M1 的「看屏」在 Docker 部署下标注受限/降级，宿主本地模式正常，可否接受？
```
