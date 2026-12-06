\# Project Dafeiyu（大肥鱼桌面 AI 伴侣）完整设计档案 · MMD 原生直载版



> \*\*文档用途与变更说明\*\*：

> 本档案为 \*\*VRM → 原生 MMD (`.pmx`) 直载替换版\*\*基线文档，供开发/架构 Agent 据此重新规划工程档案与实施代码。

> \*\*核心架构变更\*\*：为彻底保留原作者精细调优的\*\*横向织物防劈开裙摆物理\*\*与原模高精度颜值，前端渲染由 `Three.js + VRM` 替换为 \*\*`Babylon.js + babylon-mmd`\*\*，直接加载原生 \*\*`大肥鱼\_吊带袜.pmx`\*\* 与 \*\*`.vmd`\*\* 动作，无需经过 Blender 转格式。



\---



\## 1. 项目概览与核心目标



\### 1.1 产品定位

构建一款具备\*\*“二次元手游（二游）看板娘主界面质感”\*\*的轻量级 Windows 桌面 AI 伴侣（角色原型：DeepSeek 鲸鱼女仆“大肥鱼” `Akazure` 原版精修模型）。



\### 1.2 核心体验目标

1\. \*\*高颜值与真实织物物理\*\*：独立竖屏应用窗口 + 动态二次元背景图 + 原生 MMD `.pmx` 渲染 + 磨砂玻璃 HUD。直接运行 `.pmx` 原带 Bullet 刚体与横向约束网，走动、转身时裙摆与围裙保持完整织物包裹感，避免 VRM 门帘劈开问题。

2\. \*\*二游级活人感\*\*：具备自然呼吸与 `.vmd` 动作播放、眼骨/头骨视线追踪鼠标、部位点击互动、MMD 形态键表情切换及音频振幅实时对口型。

3\. \*\*自适应低开销（CPU + GPU 双保护）\*\*：主机闲时开启 3D 与完整物理模拟；主机高负载（打游戏、渲染等）时自动平滑降级为近似零开销的 2D 差分立绘模式，立刻停止渲染与 Bullet 物理计算，并按显存压力决定是否销毁释放 VRAM。

4\. \*\*真有用的 AI 伴侣\*\*：支持文字/本地语音交互、DeepSeek 多模态看懂主屏幕画面、长期记忆与本地桌面效率工具调用。



\---



\## 2. 硬性技术约束与避坑准则（Agent 严禁违反）



1\. \*\*禁止使用桌面透明穿透窗口\*\*：

&#x20;  \* 不使用 `pywebview` 透明模式、`QWebEngineView` 透明窗口、`C# WebView2` 透明穿透或 Godot 透明层。

&#x20;  \* \*\*窗口载体\*\*：纯非透明独立应用窗口，通过 Windows 自带 Edge App 模式拉起（`msedge --app=http://127.0.0.1:{port} --window-size=480,800`）。

2\. \*\*禁止复杂前端构建工具链（尽量零 Node 构建）\*\*：

&#x20;  \* 不引入 Vue / React / Angular 等前端框架，保持 Python 后端主导。

&#x20;  \* 前端以\*\*原生 ES Module (`index.html`)\*\* 加载 `Babylon.js` (`@babylonjs/core`) 与 `babylon-mmd`（优先使用 `static/vendor/` 本地静态托管或 CDN `<script type="importmap">`）。

&#x20;  \* \*\*WASM 物理线程模式约束\*\*：若使用 `babylon-mmd` 多线程 WASM 物理需要配置 `COOP/COEP` 响应头（会拦截外部未授权 CDN 资源），因此\*\*工程优先采用单线程 `MmdWasmPhysics`（或 `ammo.js` + `MmdPhysics`）并配合本地 `static/vendor/` 资源托管\*\*，确保无需复杂跨域头即可稳定启动物理。

3\. \*\*2D 降级模式禁止使用 Live2D / 禁止仅隐藏 DOM\*\*：

&#x20;  \* 2D 省电模式必须采用\*\*透明 PNG 情绪差分立绘 + 纯 CSS 呼吸微动画\*\*，且切入 2D 时必须停止 Babylon `RenderLoop` 与 MMD 物理步进，彻底释放 CPU/GPU 开销。

4\. \*\*MMD 防物理爆炸机制（必须实现）\*\*：

&#x20;  \* Bullet 刚体物理在帧率骤降或切屏恢复时极易发生裙摆/长发抽搐爆炸。渲染循环必须严格限制单帧步长（`maxDeltaTime` 钳位及 `maxSubSteps` 上限），并在切回 3D 时短暂重置/阻尼稳定物理位置。

5\. \*\*NVIDIA GPU 监控库规范\*\*：

&#x20;  \* 必须安装官方维护包 \*\*`nvidia-ml-py`\*\*（代码内 `import pynvml`），严禁使用废弃冲突的旧 `pynvml` 包。

6\. \*\*DeepSeek 视觉 API 调用限制\*\*：

&#x20;  \* 调用 `deepseek-flash` 多模态接口时，`image\_url`（Base64 图像）\*\*只能放入 `user` 消息的 `content` 列表中\*\*，严禁放入 `system` 或 `assistant` 消息中。

7\. \*\*主线程非阻塞原则\*\*：

&#x20;  \* FastAPI 异步循环严禁被 `openai` 同步请求、`mss` 截屏、NVML/CPU 轮询或语音推理阻塞，须使用 `AsyncOpenAI` 或 `asyncio.to\_thread()`。



\---



\## 3. 模型资产与 MMD 专属适配规范



\### 3.1 模型文件与已知贴图路径修复

\* \*\*目标模型\*\*：`Akazure / 银月风尘` 发布的 \*\*`大肥鱼\_吊带袜.pmx`\*\*（置于 `static/models/dafeiyu/`，保留原 `tex/` 等贴图目录结构）。

\* \*\*已知缺失贴图兜底（重要）\*\*：

&#x20; \* 该 `.pmx` 原包中吊带袜材质引用了缺失路径 `textures/ds\_吊带\_DS\_M\_Pantyhose\_BaseC...`，而实际贴图位于 `tex/DS\_T\_Shoes\_Pantyhose\_BaseColor.png`。

&#x20; \* \*\*工程启动自检脚本要求\*\*：在后端 `main.py` 启动前或提供 `scripts/fix\_pmx\_paths.py`，\*\*自动解析 `.pmx` 中的材质纹理列表\*\*，若检测到存在指向 `textures/...Pantyhose...` 的断链且 `tex/DS\_T\_Shoes\_Pantyhose\_BaseColor.png` 存在，自动在模型同级目录复制/映射到对应缺失路径（或直接更新贴图引用路径），确保网页端绝不出现缺贴图白模或紫袜子。



\### 3.2 实际骨骼与表情形态键映射（禁止硬编码假设英文名）

\* 注意：\*\*原生 `.pmx` 内部使用的是原始日文骨名与形态键名\*\*（不同于 Blender 转换后的 `.L/.R` 命名）。

\* \*\*已知基础参考名\*\*（初始化加载 `MmdModel` 后应在控制台打印完整骨名与 Morph 列表并做模糊匹配容错）：

&#x20; \* \*\*说话张嘴（LipSync）\*\*：`あ`（辅以 `い`、`う`、`え`、`お`）

&#x20; \* \*\*眨眼（Blink）\*\*：`まばたき`

&#x20; \* \*\*情绪（Mood）\*\*：`笑い` / `にこり`（开心）、`びっくり`（惊讶）、`困る` / `悲しい`（委屈/难过）、`怒り`（生气/吐槽）

&#x20; \* \*\*视线与头部跟随（LookAt）\*\*：通过程序化骨骼旋转叠加驱动 `頭`（头部微转）及眼球骨 `左目`、`右目` 朝向窗口鼠标指针位置（`目` 旋转角度钳位在上下左右 `±12°` 以内防翻白眼）。



\---



\## 4. 视觉与交互设计规范（UI/UX）



\### 4.1 窗口规格与三层画面结构

\* \*\*默认窗口尺寸\*\*：竖屏 `480 × 800`（支持自由缩放及 `F11` 全屏，适配外接竖屏副屏）。

\* \*\*三层架构\*\*：

&#x20; 1. \*\*Layer 1 · 场景背景层\*\*：根据系统时间自动切换 4 套背景图（清晨/日间/黄昏/深夜），支持轻量鼠标反向视差位移（`±8px`）。

&#x20; 2. \*\*Layer 2 · 角色舞台层\*\*：

&#x20;    \* \*\*3D 状态\*\*：透明背景 `Babylon.js` `<canvas>` 叠加在背景图之上。\*\*默认采用全身构图（Full-Body Framing）\*\*：从头顶呆毛到脚底皮鞋完整落在底部磨砂 HUD 上方，打光采用正面柔和方向光 + 环境光 + 蓝白边缘轮廓光，还原二游通透皮肤质感（注意调高自发光/环境光避免刘海下脸部发灰）。

&#x20;    \* \*\*2D 状态\*\*：暂停/卸载 `<canvas>`，显示同视角透明 PNG 差分立绘 + 纯 CSS `@keyframes` 轻微呼吸浮动（`±3px`）。

&#x20; 3. \*\*Layer 3 · 二游风 HUD 交互层\*\*：

&#x20;    \* \*\*顶部轻量状态栏\*\*：模式切换胶囊（`自动` / `锁定3D` / `锁定2D`）、实时 GPU/CPU 紧凑徽章、`勿扰模式`开关、背景切换按钮。

&#x20;    \* \*\*底部磨砂玻璃对话框\*\*：角色名牌（`🐳 大肥鱼`）+ 情绪标签 + 打字机字幕 + 输入框 + 快捷按钮（`👀 看屏`、`🎙️ 语音`、`🎭 动作`）。



\### 4.2 角色交互状态机（3D 模式）

\* \*\*Idle（待机态）\*\*：播放循环待机 `.vmd` 动作（若无外部 `.vmd` 时，程序化驱动 `上半身`/`腕` 保持自然优雅垂手微呼吸站姿）；每 3\~5 秒随机触发 `まばたき` 眨眼；`左目`/`右目` 与 `頭` 轻柔跟随鼠标；支持切换 `Wave`、`Walk` 等 `.vmd` 动作。

\* \*\*Tap（部位点击互动）\*\*：通过 Babylon `scene.pick` 射线命中对应区域/网格（如 `001\_DS\_M\_head` / `008\_DS\_M\_BackHair` 视为摸头，`004\_DS\_M\_Apron` / `013\_DS\_M\_Skirt` 视为互动），触发对应表情与短语音回应。

\* \*\*Thinking（思考态）\*\*：请求 LLM 期间切换微歪头姿态并展示字幕等待动画。

\* \*\*Speaking（说话态）\*\*：激活对应 `Mood` 形态键；Web Audio `AnalyserNode` 实时提取播放音频振幅，映射驱动 `あ`（及轻微 `お`）形态键权重；2D 模式下切换张闭嘴帧或伴随轻量节奏动效。



\---



\## 5. 自适应 3D / 2D 双模调度系统（Perf Guard）



由于 MMD Bullet 物理同时消耗 CPU 与 GPU，本系统采用 \*\*GPU + 显存 + CPU + 游戏进程\*\* 联合迟滞调度：



\### 5.1 迟滞防抖状态机（Hysteresis）

后端每 `2.0s` 轮询一次硬件与进程状态：

\* \*\*切入 2D（快切保护，连续持续 `>= 5s`）\*\*：

&#x20; \* `(GPU 利用率 >= 65% 或 显存占用率 >= 80%)` \*\*或\*\* `命中全屏高负载游戏白名单` \*\*或\*\* `(整机 CPU 持续 >= 85% 且处于高负载场景)` 👉 切换至 `2d`。

\* \*\*切回 3D（慢切恢复，连续稳定 `>= 30s`）\*\*：

&#x20; \* `GPU <= 35% 且 显存 <= 65% 且 CPU <= 55% 且 未命中游戏白名单` 👉 切换至 `3d`。

\* \*\*跨显卡兼容降级\*\*：无 N 卡时（NVML 不可用），自动降级为 `psutil` CPU 阈值 + 全屏进程白名单判断，并保留手动三态开关。



\### 5.2 前端两级资源释放策略

\* \*\*Level 1 · 停帧停物理保留缓存（`mode="2d", release\_vram=false`）\*\*：

&#x20; \* 调用 `engine.stopRenderLoop()` 停止渲染与 Bullet 物理步进，隐藏 `<canvas>` 淡出至 2D 立绘。

&#x20; \* \*\*效果\*\*：\*\*GPU 计算与 Bullet 物理 CPU 开销立即降为 0%\*\*，恢复 3D 时可在 \*\*0.1 秒内无缝恢复\*\*。

\* \*\*Level 2 · 彻底销毁释放显存与 WASM 堆（`mode="2d", release\_vram=true`，当 `VRAM >= 80%`）\*\*：

&#x20; \* 调用 Babylon `scene.dispose()`、`engine.dispose()` 并销毁物理实例、从 DOM 移除 `<canvas>`；

&#x20; \* \*\*效果\*\*：\*\*彻底释放全部显存与 WASM 物理内存\*\*；回到 3D 时重新初始化引擎与 `.pmx`。



\### 5.3 2D 立绘视觉一致性生成工具

\* 前端需提供一个开发期快照模式（如 URL 参数 `?capture=1` 或控制台指令）：在 3D 舞台下分别激活 `neutral`、`笑い`、`びっくり`、`困る`、`怒り` 表情保持全身视角，自动导出透明背景 PNG 保存至 `static/sprites/2d/`，确保 3D/2D 切换视觉零割裂。



\---



\## 6. 系统架构与技术栈



```text

+-------------------------------------------------------------------+

|  前端视图壳: Edge --app 模式 (http://127.0.0.1:8765)               |

|  static/index.html (ES Module + static/vendor/ 本地JS/WASM兜底)    |

|  ├── 背景层: 4时段背景图像 + 鼠标视差                              |

|  ├── 舞台层: Babylon.js + babylon-mmd (.pmx/.vmd) <==> CSS 2D立绘  |

|  ├── 物理层: MmdWasmPhysics(单线程) / ammo.js + 步长防爆钳位       |

|  └── 交互层: Web Audio LipSync / scene.pick / WebSocket 状态同步   |

+-------------------------------▲-----------------------------------+

&#x20;                               │ REST API + WebSocket (/ws)

&#x20;                               ▼

+-------------------------------------------------------------------+

|  后端核心服务: Python 3.10+ (FastAPI + Uvicorn)                   |

|  ├── main.py       : 静态托管、MIME修正(.pmx/.vmd/.wasm)、WS广播    |

|  ├── brain.py      : AsyncOpenAI(deepseek-flash) + Tool Calls     |

|  ├── vision.py     : mss 截屏压缩 + 定时陪伴调度 + 全屏免打扰       |

|  ├── perf\_guard.py : nvidia-ml-py + psutil CPU + 游戏白名单状态机  |

|  ├── voice.py      : edge-tts / GPT-SoVITS(接口) + sherpa-onnx    |

|  ├── memory.py     : SQLite 短期滑动窗口 + 长期记忆摘要            |

|  └── tools.py      : 本地效率工具集（待办/音量/切背景/搜索）        |

+-------------------------------------------------------------------+

```



> \*\*重要工程细节（MIME 类型）\*\*：FastAPI 托管 `.wasm`、`.pmx`、`.vmd` 静态文件时，Windows 注册表有时会导致 `.wasm` 或 `.pmx` MIME 类型异常，后端需显式确保 `.wasm` 以 `application/wasm` 返回、二进制模型文件以 `application/octet-stream` 正常响应。



\---



\## 7. 接口与数据契约（REST / WebSocket / SQLite）



\### 7.1 LLM 结构化输出约定（`deepseek-flash`）

```json

{

&#x20; "mood": "neutral | happy | tease | surprised | sleepy",

&#x20; "motion": "idle | wave | nod | walk",

&#x20; "reply": "不超过60字的口语化台词（禁止Markdown星号）",

&#x20; "memory\_note": "提炼出的长期偏好事实，无则传 null"

}

```

\*(前端负责将抽象语义 `mood` 映射到当前 `.pmx` 的具体日文 Morph 名，如 `happy -> 笑い`、`surprised -> びっくり`、`sleepy -> 困る`、`tease -> にこり`。)\*



\### 7.2 REST 与 WebSocket (`/ws`) 协议

\* `GET /api/config`：返回模型文件路径（`.pmx`）、可用 `.vmd` 动作列表、当前背景时段、骨骼/表情映射表及默认模式。

\* `POST /api/chat`：`{"text": "str", "watch\_screen": false, "source": "text | tap | voice"}` -> `{"mood", "motion", "reply", "audio\_url"}`

\* `POST /api/mode`：`{"override": "auto | force\_3d | force\_2d"}`

\* `POST /api/dnd`：切换勿扰模式

\* `POST /api/save\_sprite`：保存前端导出的 2D 差分透明 PNG

\* \*\*WS `/ws` 下行\*\*：

&#x20; \* `render\_mode`: `{"type": "render\_mode", "mode": "3d|2d", "release\_vram": false, "metrics": {"gpu": 12, "vram": 34.5, "cpu": 18.0}, "reason": "..."}`

&#x20; \* `assistant\_speak`: `{"type": "assistant\_speak", "mood": "...", "motion": "...", "reply": "...", "audio\_url": "..."}`

&#x20; \* `bg\_change`: `{"type": "bg\_change", "period": "...", "bg\_url": "..."}`



\### 7.3 SQLite 存储 (`data/memory.db`)

\* `messages(id, role, content, mood, created\_at)`：保存历史对话，启动加载最近 12 轮上下文。

\* `memories(id, fact, category, importance, created\_at)`：持久化长期记忆条目，按重要性与最近时间检索注入 System Prompt。



\---



\## 8. 推荐工程目录结构 \& 配置文件



```text

project-dafeiyu/

├── DESIGN.md                      # 本设计档案

├── config.yaml                    # 配置项（API Key 读环境变量 DEEPSEEK\_API\_KEY）

├── requirements.txt

├── launch.bat                     # 一键启动后端并弹出 Edge App 480x800 竖屏窗

├── scripts/

│   └── fix\_pmx\_paths.py           # 启动前检测并修复原版 PMX 已知断链贴图路径

├── data/

│   └── memory.db

├── backend/

│   ├── main.py

│   ├── config.py

│   ├── brain.py

│   ├── perf\_guard.py              # GPU + VRAM + CPU + 游戏进程状态机

│   ├── vision.py

│   ├── voice.py

│   ├── memory.py

│   └── tools.py

└── static/

&#x20;   ├── index.html                 # 单文件主界面（Babylon.js + babylon-mmd + HUD）

&#x20;   ├── vendor/                    # 本地化的 Babylon.js / babylon-mmd / Bullet WASM 静态库

&#x20;   ├── models/

&#x20;   │   └── dafeiyu/

&#x20;   │       ├── 大肥鱼\_吊带袜.pmx

&#x20;   │       └── tex/               # 原包贴图文件夹

&#x20;   ├── motions/                   # .vmd 动作资产（idle.vmd, wave.vmd, walk.vmd...）

&#x20;   ├── sprites/2d/                # 2D 省电模式立绘 PNG

&#x20;   ├── backgrounds/               # 4 时段背景图

&#x20;   └── audio/                     # 临时 TTS 音频（启动清理，仅保留最近3条）

```



\### `config.yaml` 关键配置示例

```yaml

app:

&#x20; host: "127.0.0.1"

&#x20; port: 8765

&#x20; window\_width: 480

&#x20; window\_height: 800



model:

&#x20; pmx\_path: "/static/models/dafeiyu/大肥鱼\_吊带袜.pmx"

&#x20; morph\_map:

&#x20;   mouth\_open: "あ"

&#x20;   blink: "まばたき"

&#x20;   happy: "笑い"

&#x20;   tease: "にこり"

&#x20;   surprised: "びっくり"

&#x20;   sleepy: "困る"

&#x20; bone\_map:

&#x20;   head: "頭"

&#x20;   left\_eye: "左目"

&#x20;   right\_eye: "右目"



llm:

&#x20; base\_url: "https://api.deepseek.com"

&#x20; model: "deepseek-flash"

&#x20; api\_key\_env: "DEEPSEEK\_API\_KEY"



perf\_guard:

&#x20; default\_override: "auto"

&#x20; poll\_interval\_sec: 2.0

&#x20; to\_2d\_gpu\_pct: 65

&#x20; to\_2d\_vram\_pct: 80

&#x20; to\_2d\_cpu\_pct: 85

&#x20; to\_2d\_hold\_sec: 5.0

&#x20; to\_3d\_gpu\_pct: 35

&#x20; to\_3d\_vram\_pct: 65

&#x20; to\_3d\_cpu\_pct: 55

&#x20; to\_3d\_hold\_sec: 30.0

&#x20; release\_vram\_pct: 80

&#x20; game\_whitelist: \["eldenring.exe", "YuanShen.exe", "StarRail.exe", "cs2.exe"]

```



\---



\## 9. 分阶段交付里程碑与验收标准



\* \*\*Milestone 1 · V0.1（PMX 原生点亮 + 双模与基础大脑）\*\*

&#x20; \* \*\*交付\*\*：`fix\_pmx\_paths.py` 解决吊带袜贴图、FastAPI + `babylon-mmd` 成功渲染全身 `大肥鱼\_吊带袜.pmx`（含完整裙摆 Bullet 物理、自然呼吸/眨眼/眼骨盯鼠标）、`deepseek-flash` 对话与 `👀 看屏`、`edge-tts` 对口型（`あ`）、`perf\_guard` 自动切 2D。

&#x20; \* \*\*验收\*\*：黑丝/白袜等全身贴图零发紫缺失；开启步态或摆动时裙摆织物整片摆动不劈开、物理步长限制下不炸毛；高负载时自动切 2D 使 GPU 与物理 CPU 归零。

\* \*\*Milestone 2 · V0.2（二游灵魂与互动体验）\*\*

&#x20; \* \*\*交付\*\*：接入 `.vmd` 动作播放与平滑过渡、`scene.pick` 摸头与身体部位互动、多时段背景切换、3D 快照导出 2D 差分立绘工具。

\* \*\*Milestone 3 · V0.3（脱手语音与长期记忆）\*\*

&#x20; \* \*\*交付\*\*：SQLite 长期记忆、`sherpa-onnx` 本地语音输入与热键、定时低频主动看屏关怀（带游戏免打扰）、本地工具调用。

\* \*\*Milestone 4 · V1.0（声音定制与打包润色）\*\*

&#x20; \* \*\*交付\*\*：本地 `GPT-SoVITS` 定制女仆音色 Provider、完整本地 `vendor/` 离线资源包与一键 `launch.bat`。

