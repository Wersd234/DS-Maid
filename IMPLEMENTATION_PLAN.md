# Project Dafeiyu · 工程实施方案（MMD 原生直载版 · V0.1 基线）

> 依据新版 `DESIGN.md`（VRM → 原生 `.pmx` 直载）**整体重写**，替换此前 `Three.js + VRM` 方案。
> 本文只描述实施路径与接口契约，**不含业务代码**；确认后再编码。
>
> 核心变更：前端 `Three.js + @pixiv/three-vrm` → **`Babylon.js 9 + babylon-mmd 1.3`**，直接加载
> `大肥鱼_吊带袜.pmx` 与 `.vmd` 动作，保留原生 Bullet 刚体/横向约束网。

---

## 0. 变更摘要与影响面

| 项 | 旧（VRM） | 新（MMD） |
|----|-----------|-----------|
| 模型 | `DeepSeek-chan.vrm` | `大肥鱼_吊带袜.pmx`（VRM 1.0 → PMX 2.0） |
| 渲染 | Three.js r0.180 + three-vrm | Babylon.js 9.15 + babylon-mmd 1.3 |
| 物理 | 无（SpringBone） | **Bullet WASM（单线程 SPR）**，裙摆横向织物约束 |
| 动作 | `.vrma` | `.vmd`（M1 无资产 → 程序化待机） |
| 表情 | VRM BlendShape 英文名 | **日文 Morph 名**（`あ`/`まばたき`/`笑い`…） |
| 监控 | `gpu_guard`（GPU/VRAM） | `perf_guard`（GPU/VRAM/**CPU**/进程） |
| 贴图 | 无断链 | **`fix_pmx_paths.py` 自动修复已知断链** |

**保持不变**：后端 `brain/vision/voice/memory`、REST/WS 契约、Edge `--app` 竖屏壳、2D PNG 降级、六/七条铁律中的非渲染部分。
**`mood/motion` 语义保持英文**，由前端映射到当前 PMX 的日文 Morph 名（见 §6.4）。

---

## 1. 目录与资产布局

```text
project-dafeiyu/
├── DESIGN.md
├── IMPLEMENTATION_PLAN.md            # 本文件
├── config.yaml
├── requirements.txt
├── launch.bat                        # 本地：uvicorn + Edge --app
├── launch-docker.bat                 # Docker 部署
├── Dockerfile / docker-compose.yml / .dockerignore
├── scripts/
│   ├── init_project.ps1
│   ├── prepare_vendor.py             # ★ 一次性准备 vendor（下载+解包+扩展名修复+校验）
│   └── fix_pmx_paths.py              # ★ PMX 断链贴图修复
├── data/                             # memory.db
├── backend/
│   ├── main.py                       # 静态托管 + MIME 修正 + REST/WS + 生命周期
│   ├── config.py
│   ├── brain.py                      # 不变（结构化 JSON / 视觉仅 user）
│   ├── perf_guard.py                 # ★ GPU+VRAM+CPU+进程 迟滞状态机
│   ├── vision.py / voice.py / memory.py / tools.py
└── static/
    ├── index.html                    # 单文件（Babylon + babylon-mmd + HUD）
    ├── vendor/                       # ★ 见 §3
    │   ├── babylonjs-core/           # @babylonjs/core@9.15.0 ESM（原生可用）
    │   ├── babylon-mmd/              # 1.3.0 ESM（扩展名已修复）
    │   └── WASM_MANIFEST.json        # 校验和/版本清单
    ├── models/
    │   └── dafeiyu/
    │       ├── 大肥鱼_吊带袜.pmx
    │       └── textures/             # 原包贴图（注意：实际目录名是 textures/，不是 tex/）
    ├── motions/                      # .vmd（M2；M1 为空）
    ├── sprites/2d/                   # 2D 差分立绘
    ├── backgrounds/
    └── audio/
```

> **实测资产**：`大肥鱼_吊带袜.pmx` 10,132,014 B；`textures/` 下 10 张 PNG；PMX 为 **2.0 / UTF-16LE / 顶点索引 4 / 贴图索引 1 / 骨索引 2 / 形态键索引 1 / 刚体索引 2**；117,464 顶点 / 594,681 面。**当前工作区无任何 `.vmd`**。

---

## 2. 依赖版本锁定

### 2.1 前端（vendor，非构建）

| 模块 | 版本 | 说明 |
|------|------|------|
| `@babylonjs/core` | **9.15.0** | babylon-mmd 1.3.0 peer `^9.15.0`；ESM 已带 `.js` 扩展，浏览器原生可用 |
| `babylon-mmd` | **1.3.0** | ESM 为打包器风格（无扩展名），需一次性扩展名修复（§3） |
| Bullet WASM | `wasm/spr/index_bg.wasm` | 单线程 + 物理 + Release，**546,166 B**；**无 workerHelpers，无需 COOP/COEP** |

**不引入**：Node/npm/Vite/React/Vue；运行时零打包。`prepare_vendor.py` 是一次性开发期工具（Python，非前端构建链）。

### 2.2 Python（沿用，`==` 锁定）

`fastapi==0.165.*`、`uvicorn[standard]==0.55.*`、`websockets`、`pydantic>=2.7`、`pyyaml`、
`openai>=1.30`（云端备用；本地网关走 `transport: urllib`）、`mss`、`pillow`、
**`nvidia-ml-py==13.595.*`（`import pynvml`）**、`psutil`、`edge-tts`。

---

## 3. 【重点 A】无构建单页的 vendor JS 与单线程 Bullet WASM

### 3.1 结论先行（为什么必须 vendor + 一次性改写）

实测三件事决定了方案：

1. **Babylon 核心 ESM 原生可用**：`math.vector.js`、`engine.js` 内部全是 `./x.js` 全指定导入。
2. **babylon-mmd 的 npm ESM 不能直接裸 importmap**：
   ```js
   // esm/index.js
   export * from "./Loader/index";           // 无 .js
   // esm/Runtime/Optimized/mmdWasmRuntime.js
   import { Logger } from "@babylonjs/core/Misc/logger";   // 无 .js
   // esm/Runtime/Optimized/InstanceType/singlePhysicsRelease.js
   import * as wasmBindgen from "../wasm/spr";            // 目录导入
   ```
   原生浏览器 ESM 不会补扩展名、不会解析目录 index → 直接 404。
3. **WASM 靠 `import.meta.url` 定位**：
   ```js
   // esm/Runtime/Optimized/wasm/spr/index.js（wasm-bindgen 产物）
   module_or_path = new URL('index_bg.wasm', import.meta.url);
   ```
   因此**必须保留 `wasm/spr/index_bg.wasm` 与 glue 的相对目录结构**；任何“打包成单文件”都会打断该 URL。

**结论**：采用 **本地 vendor + 一次性扩展名修复（codemod）**，保留原生 ESM 与文件路径。这是唯一同时满足「零运行时构建 / 离线 / WASM 正确 / 单线程无 COOP-COEP」的方案。CDN 仅作开发期兜底。

### 3.2 vendor 目标结构

```text
static/vendor/
├── babylonjs-core/                  # 解包 @babylonjs/core@9.15.0 的 ESM 树（原样）
│   ├── Engines/engine.js
│   ├── scene.js
│   ├── Maths/math.vector.js
│   └── ...
├── babylon-mmd/
│   └── esm/
│       ├── index.js
│       ├── Loader/pmxLoader.js
│       ├── Loader/vmdLoader.js
│       ├── Runtime/Optimized/mmdWasmRuntime.js
│       ├── Runtime/Optimized/mmdWasmInstance.js
│       ├── Runtime/Optimized/InstanceType/singlePhysicsRelease.js
│       └── Runtime/Optimized/wasm/spr/
│           ├── index.js             # glue：new URL('index_bg.wasm', import.meta.url)
│           └── index_bg.wasm        # 546,166 B（必须与 index.js 同目录）
└── WASM_MANIFEST.json
```

> 关键：`wasm/spr/index.js` 与 `index_bg.wasm` **同目录**，且该目录不被移动/合并。

### 3.3 一次性准备脚本 `scripts/prepare_vendor.py`

职责（幂等，可重复执行）：

1. 从 npm registry 下载并校验：
   - `@babylonjs/core@9.15.0` → `static/vendor/babylonjs-core/`
   - `babylon-mmd@1.3.0` → `static/vendor/babylon-mmd/esm/`
   （用 `registry.npmjs.org/*/-/*.tgz` + `integrity` 校验；解包时只取 `package/` 下所需子树。）
2. 对 `static/vendor/babylon-mmd/esm/**/*.js` 执行 **§3.4 codemod**。
3. 校验：遍历 babylon-mmd 全部 import 目标，确认字面量路径**逐一存在**；输出 `unresolved=0`。
4. 生成 `WASM_MANIFEST.json`（版本、`index_bg.wasm` 大小/sha256）。
5. 失败即非零退出，并在 CI/启动脚本里阻断。

### 3.4 codemod 规则（确定性、可校验）

只改写 **静态 `import/export ... from "<spec>"`** 与动态 `import("<spec>")` / 副作用 `import "<spec>"`：

| spec 形态 | 处理 |
|-----------|------|
| 以 `http(s)://` / `data:` 开头 | 跳过（保持外部） |
| 已带 `.js`/`.json`/`.wasm` 后缀 | 跳过 |
| 以 `@babylonjs/core/` 开头 | 在 `vendor/babylonjs-core/` 中解析：`<spec>.js` 或 `<spec>/index.js` |
| 以 `.` 开头（相对） | 在 `vendor/babylon-mmd/esm/` 中解析：`<spec>.js` 或 `<spec>/index.js` |
| `@babylonjs/core`（根） | 跳过（importmap 精确映射） |

- 解析优先 `.js`，其次 `/index.js`；两者都没有 → 记录 `unresolved` 并失败。
- 幂等：已带扩展名不重复添加。
- 输出改写统计（files/rewrites/unresolved）。

### 3.5 importmap（`static/index.html`）

```html
<script type="importmap">
{
  "imports": {
    "@babylonjs/core": "/static/vendor/babylonjs-core/index.js",
    "@babylonjs/core/": "/static/vendor/babylonjs-core/",
    "babylon-mmd/": "/static/vendor/babylon-mmd/"
  }
}
</script>
```

> 注：`@babylonjs/core` 根映射到其 `index.js`（若包无该文件则改为仅前缀映射，并在代码中避免裸根导入）。

### 3.6 启动加载时序（伪代码）

```js
// 1) 副作用注册 loader
import "babylon-mmd/esm/Loader/pmxLoader.js";
import "babylon-mmd/esm/Loader/vmdLoader.js";
import "babylon-mmd/esm/Runtime/Animation/mmdRuntimeModelAnimation.js";

// 2) 取单线程物理 WASM（SPR = 单线程+物理+Release）
import { MmdWasmInstanceTypeSPR } from "babylon-mmd/esm/Runtime/Optimized/InstanceType/singlePhysicsRelease.js";
import { GetMmdWasmInstance } from "babylon-mmd/esm/Runtime/Optimized/mmdWasmInstance.js";
import { MmdWasmRuntime } from "babylon-mmd/esm/Runtime/Optimized/mmdWasmRuntime.js";
import { MmdWasmPhysics } from "babylon-mmd/esm/Runtime/Optimized/Physics/mmdWasmPhysics.js";

const instance = await GetMmdWasmInstance(new MmdWasmInstanceTypeSPR()); // 加载 index_bg.wasm
const runtime  = new MmdWasmRuntime(instance, scene, new MmdWasmPhysics(scene));
runtime.physics.maxSubSteps   = 3;
runtime.physics.fixedTimeStep = 1 / 60;
runtime.physics.setGravity(new Vector3(0, -98.0, 0));
```

**需在编码首日核对**：导出符号大小写（源码为 `GetMmdWasmInstance`，文档写作 `getMmdWasmInstance`）；`vmdLoader` 的注册/加载 API；`MmdWasmRuntime` 与 `MmdWasmPhysics` 的构造参数顺序。

### 3.7 WASM 失败降级链

```text
SPR WASM 加载成功  → MmdWasmRuntime + MmdWasmPhysics（完整裙摆物理）
        │ 失败（WebAssembly 不支持 / wasm 404 / 实例化异常）
        ▼
JS MmdRuntime（无物理，或 ammo.js + MmdPhysics）→ 仅程序化待机
        │ 再失败
        ▼
2D 立绘兜底（HUD 提示“3D 物理不可用”）
```
- 降级必须**不白屏、不阻塞对话**。
- 记录明确错误码（`WASM_FETCH_404` / `WASM_INSTANTIATE` / `WASM_UNSUPPORTED`）。

### 3.8 备选方案与取舍（不采用，仅记录）

| 方案 | 优点 | 致命点 |
|------|------|--------|
| CDN `jsDelivr +esm` / `esm.sh` | 零 vendor | 打包后 `import.meta.url` 失效 → WASM 404；离线不可用 |
| esbuild 预打包单文件 | 单 JS | `new URL('index_bg.wasm', import.meta.url)` 被打断，需额外资产管线 |
| ammo.js + MmdPhysics | 无自研 WASM | 文档明确：约束稳定性较差，裙摆更易炸；且仍需处理 babylon-mmd 的扩展名问题 |

---

## 4. 【重点 B】`.pmx` 断链贴图自动修复

### 4.1 实测断链（已用解析器验证）

PMX 贴图表共 10 项，其中 **第 7 项断链**：

```
[7] textures/ds_吊带_DS_M_Pantyhose_BaseColor.1001.png     ← 文件不存在
实际存在：textures/DS_T_Shoes_Pantyhose_BaseColor.png       ← 149,400 B
```

其余 9 项 `textures/DS_T_*.png` 均存在。另注意：`.pmx` 内索引宽度为 贴图 1B / 骨 2B／形态键 1B／刚体 2B，解析时**权重骨骼索引用骨索引宽度**（否则错位）。

### 4.2 `scripts/fix_pmx_paths.py` 设计

**输入**：`--pmx <path>`（默认 `static/models/dafeiyu/大肥鱼_吊带袜.pmx`），`--mode copy|rewrite`（默认 `copy`）。

**流程**：

1. **解析** PMX：magic `PMX `、版本、header globals（编码/附加UV/各索引宽度）、名称/注释、顶点、面、**贴图表**（沿用已验证的解析逻辑）。
2. **可解析贴图**：对每个贴图路径，按模型目录解析：
   - 精确匹配；
   - 失败 → **大小写不敏感**匹配（Docker/Linux 大小写敏感，必须）；
   - 失败 → 同目录 `tex/` ↔ `textures/` 互换后再试；
   - 失败 → 应用**别名表**（见下）。
3. **别名表**（可扩展，写在脚本常量 + `config.yaml` 覆盖）：
   ```python
   ALIASES = [
     (r"Pantyhose.*BaseColor", "textures/DS_T_Shoes_Pantyhose_BaseColor.png"),
   ]
   ```
4. **修复动作**：
   - `copy`（默认）：把解析到的真实文件复制到 PMX 引用的**字面路径**（含 `.1001.png`、非 ASCII 名），**不改 PMX**（最安全，保留原资产）。
   - `rewrite`：直接改写 PMX 二进制中该贴图字符串为真实相对路径（长度可变，需重建贴图段；仅作高级选项，默认关闭）。
5. **幂等**：若引用路径已存在 → 跳过；输出 `fixed / already_ok / unresolved` 计数。
6. **安全**：目标必须位于模型目录内（防路径穿越 `../`）；不做删除；失败仅告警不阻断启动。
7. **报告**：打印每项 `[ok]/[fix]/[missing]`，并写 `data/pmx_fix_report.json`。

### 4.3 启动集成

- `launch.bat`/`main.py` 启动时调用（`asyncio.to_thread`，非阻塞），或由 `prepare` 脚本一次性执行。
- 幂等，重复启动无副作用。
- Docker 中镜像构建时执行一次（见 §10）。

### 4.4 验证断言

1. 修复后 10/10 贴图均可被 `GET /static/models/dafeiyu/textures/...` 命中。
2. 无“紫袜子/白模”：吊带袜材质贴图非纯色。
3. 重复执行 `fixed=0`、`unresolved=0`。

---

## 5. 【重点 C】物理防抖 / 防炸参数设计

### 5.1 根因

Bullet 在 MMD 中是**定步长**模拟。以下场景会让单帧推进过大 → 刚体速度/约束冲量突增 → 裙摆、长发“炸开”或抽搐：

- 掉帧 / GC 停顿 / 窗口最小化后恢复（`deltaTime` 巨大）；
- 2D→3D 恢复（物理世界残留旧速度）；
- 标签页切后台再回前台（累积时间）；
- 约束求解器版本差异（Bullet 3.25 vs 2.75）。

### 5.2 三重防护（全部必做）

| 层 | 手段 | 目的 |
|----|------|------|
| **钳位** | 单帧 `dtMs = min(engine.getDeltaTime(), 33)` | 最多推进 2 帧 |
| **子步上限** | `physics.maxSubSteps = 3`（默认 5） | 单次最多 3 个 1/60 子步 |
| **恢复重置** | 切回 3D / 检测到超大 delta → `initializeAllMmdModelsPhysics(false)` + 预热 | 清除残留速度，重建刚体↔骨骼同步 |

### 5.3 参数表

| 参数 | babylon-mmd 默认 | 本项目建议 | 说明 |
|------|------------------|------------|------|
| `physics.fixedTimeStep` | `1/60` | `1/60` | 固定步长，不随帧率变 |
| `physics.maxSubSteps` | `5` | **`3`** | 单帧子步上限 |
| `MAX_FRAME_DT_MS` | — | **`33`** | 单帧最大推进（ms） |
| `RESUME_THRESHOLD_MS` | — | **`100`** | 超过即判定“恢复”，触发重置 |
| `WARMUP_FRAMES` | — | **`24`** | 恢复后 `maxSubSteps=1` 的预热帧数 |
| `physics.gravity` | `(0,-98,0)` | `(0,-98,0)` | MMD 尺度（-9.8×10） |
| `autoPhysicsInitialization` | `true` | **`true`** | 跳转/恢复自动重建刚体 |
| `buildPhysics` | `true` | `true` | `createMmdModel(mesh,{buildPhysics:true})` |
| `disableOffsetForConstraintFrame` | `false` | `false`，异常时置 `true` | 裙摆约束错乱兜底（数值更不稳，慎用） |
| 熔断阈值 | — | 连续 3 帧检测到 NaN/位移 > 2m | 触发重置并降级 |

### 5.4 驱动方式与伪代码（手动驱动物理，确保钳位生效）

`MmdWasmRuntime` 的 `register(scene)` 会绑定 `beforePhysics/afterPhysics`，但其内部使用引擎原始 delta，**不可钳位**。因此本项目**不使用 `register()`**，在自定义渲染循环里手动驱动：

```js
const MAX_DT_MS = 33, RESUME_MS = 100, WARMUP = 24;
let warmup = 0;

engine.runRenderLoop(() => {
  const raw = engine.getDeltaTime();            // ms
  if (raw > RESUME_MS) {                        // 恢复：清残留速度 + 预热
    physicsGuard.resetToBones();                 // initializeAllMmdModelsPhysics(false)
    warmup = WARMUP;
    dtMs = 1000 / 60;
  } else {
    dtMs = Math.min(raw, MAX_DT_MS);
  }
  if (warmup > 0) { runtime.physics.maxSubSteps = 1; warmup--; }
  else            { runtime.physics.maxSubSteps = 3; }

  runtime.beforePhysics(dtMs);                   // 动画/IK/形态键 + 物理推进
  scene.render();
  runtime.afterPhysics();
});
```

- `beforePhysics(deltaTime)` 参数单位是**毫秒**（已核对 `.d.ts`）。
- 2D 模式：`engine.stopRenderLoop()` → `beforePhysics` 不再被调用 → **物理 CPU 归零**。

### 5.5 恢复与熔断

- **恢复（2D→3D / 超阈值）**：`initializeAllMmdModelsPhysics(false)`；若当前有 `.vmd`，`seekAnimation(0, true)` 回到首帧；预热 24 帧。
- **熔断**：每帧抽查 `MmdWasmModel` 骨骼矩阵/刚体位置，出现 `NaN` 或单帧位移 > 2m → 立即 `resetToBones()`；连续 3 次 → `physics` 置空并 HUD 提示“物理已禁用”。
- **禁止**：在 `beforePhysics` 中做贴图上传/网络请求等重活。

### 5.6 验收观测

1. 正常帧率：裙摆连续摆动，无单帧跳变。
2. 故意 `document.hidden` 30s 后恢复：无爆炸，≤2 帧内稳定。
3. 高负载切 2D 再切回：无残留抽搐，预热后恢复。
4. 性能：单线程物理在 480×800 下 CPU 增量可接受（目标 < 5% 单核）。

---

## 6. 前后端模块接口签名（MMD 版）

### 6.1 `backend/config.py`

```python
@dataclass
class ModelConfig:
    pmx_path: str = "/static/models/dafeiyu/大肥鱼_吊带袜.pmx"
    morph_map: dict[str, str] = ...   # happy→笑い, surprised→びっくり, sleepy→困る, tease→にこり, mouth_open→あ, blink→まばたき
    bone_map: dict[str, str] = ...    # head→頭, left_eye→左目, right_eye→右目

@dataclass
class PerfGuardConfig:
    default_override: str; poll_interval_sec: float
    to_2d_gpu_pct: int; to_2d_vram_pct: int; to_2d_cpu_pct: int; to_2d_hold_sec: float
    to_3d_gpu_pct: int; to_3d_vram_pct: int; to_3d_cpu_pct: int; to_3d_hold_sec: float
    release_vram_pct: int; game_whitelist: list[str]
```

### 6.2 `backend/perf_guard.py`（原 `gpu_guard` 演进）

```python
class PerfGuard:
    async def run(self) -> None                  # 每 2s：NVML + psutil CPU + 进程白名单 + 迟滞
    def _sample(self) -> Metrics | None          # asyncio.to_thread(pynvml)
    def _detect_game(self) -> bool               # psutil ∩ whitelist
    def _transition(self, m) -> RenderModeCmd|None
    def set_override(self, mode: str) -> ModeResult
    def shutdown(self) -> None                   # nvmlShutdown
```
- WS 事件增加 `metrics.cpu`。
- 无 N 卡：仅 CPU + 进程判断。

### 6.3 `backend/main.py`

- `GET /api/config` 返回：`pmx_path`、`motions[]`、`period`、`morph_map`、`bone_map`、`default_mode`。
- MIME 修正：`.wasm`→`application/wasm`；`.pmx/.vmd`→`application/octet-stream`（Windows 注册表常错，必须显式覆盖）。
- 启动时 `asyncio.to_thread(fix_pmx_paths)`。

### 6.4 前端模块

| 模块 | 职责 | 关键 API |
|------|------|----------|
| `App` | 引擎/场景/相机/光照/渲染循环（手动驱动物理） | `boot()`, `renderLoop()` |
| `MmdCharacter` | 加载 `.pmx`、`createMmdModel`、形态键/骨骼索引、日文名模糊匹配 | `load()`, `setMorph(jp, w)`, `setBoneRot(jp, v)`, `dispose()` |
| `PhysicsGuard` | 步长钳位、子步、恢复重置、熔断 | `beforeFrame(ms)`, `resetToBones()`, `trip()` |
| `ExpressionMap` | `mood→日文Morph`、`blink/mouth`、模糊匹配容错 | `resolve(name)`, `apply(mood)` |
| `LipSync` | AnalyserNode → `あ`/`お` 权重 | `getWeights()` |
| `LookAt` | 眼骨+头骨朝向鼠标（眼 ±12° 钳位） | `update(mouse)` |
| `ModeManager` | 3D/2D、Level1/2 释放、0.3s 淡入淡出 | `applyMode(cmd)` |
| `HUD` / `WSClient` / `Background` | 同旧版 | — |

> **禁止硬编码英文骨名**：加载后 `console.table` 打印全部骨名/Morph，用 `resolve()` 模糊匹配（包含匹配 + 同义词表）。

---

## 7. 异常边界

| 场景 | 处理 |
|------|------|
| WASM 404 / 实例化失败 | 按 §3.7 降级；HUD 提示 |
| 物理 NaN / 爆炸 | §5.5 熔断 |
| `.pmx` 解析失败 | 3D 不可用 → 2D 兜底 + 明确错误 |
| 贴图 404 | `fix_pmx_paths` 兜底；前端材质回退纯色并记录 |
| Level 2 释放 | `mmdModel`→`mmdRuntime.destroyMmdModel` → `runtime.dispose(scene)` → `scene.dispose()` → `engine.dispose()`；WASM 实例单例复用，不随场景销毁 |
| 重复/竞态切换 | 状态机 `idle/3d/2d/disposing/building`，重建幂等 |
| 引擎上下文丢失 | `engine.dispose()` 后重建；保留 WASM 单例 |
| 窗口缩放 | `engine.resize()`；相机按需重算 |

---

## 8. 里程碑与 M1 任务拆解

### 8.1 M1（V0.1）新增/调整任务

| # | 任务 | 涉及 | 验收 |
|---|------|------|------|
| M1-T1 | `prepare_vendor.py`：下载/解包/codemod/校验 | `static/vendor`, `scripts` | `unresolved=0`；`index_bg.wasm` 存在 |
| M1-T2 | importmap + Babylon 场景骨架 | `index.html` | 空场景可渲染，无 404 |
| M1-T3 | `fix_pmx_paths.py` + 启动集成 | `scripts`, `main.py` | 10/10 贴图命中 |
| M1-T4 | 加载 `.pmx` 并 `createMmdModel` | `index.html` | 模型可见、无紫块 |
| M1-T5 | SPR WASM + `MmdWasmRuntime` + `MmdWasmPhysics` | `index.html` | 裙摆物理生效 |
| M1-T6 | 物理防爆（钳位/子步/恢复/熔断） | `index.html` | §5.5 四项通过 |
| M1-T7 | 程序化待机（呼吸/眨眼/眼骨盯鼠标） | `index.html` | 无 `.vmd` 也自然 |
| M1-T8 | 形态键映射（日文名模糊匹配） | `index.html` | 5 情绪 + 眨眼 + 口型 |
| M1-T9 | `perf_guard.py`（GPU/VRAM/CPU/进程） | `backend` | 迟滞正确、无 N 卡降级 |
| M1-T10 | MIME 修正 | `main.py` | `.wasm/.pmx/.vmd` 头正确 |
| M1-T11 | 2D 降级（停渲染+停物理） | `index.html` | GPU/物理 CPU 归零 |
| M1-T12 | 对话/看屏/edge-tts 对口型 | 全链 | 3s 内出声 + `あ` 动 |
| M1-T13 | Docker/launch 适配 | 脚本 | 一键起 |

### 8.2 后续里程碑（要点）

- **M2**：`.vmd` 播放与过渡、`scene.pick` 部位互动、背景切换、3D→2D 快照。
- **M3**：SQLite 记忆、sherpa-onnx STT、定时看屏、工具调用。
- **M4**：GPT-SoVITS、离线 vendor 固化、断线重连与日志。

---

## 9. 跨里程碑与门禁

- 依赖图：M1（vendor/物理/贴图）→ M2（动作/互动）→ M3（语音/记忆）→ M4（音色/离线）。
- 门禁：每里程碑 `unresolved=0`、贴图 10/10、物理四项观测、铁律复查。

---

## 10. Docker 与 MIME

- 镜像构建阶段执行 `prepare_vendor.py --offline` 与 `fix_pmx_paths.py`（或挂载 vendor）。
- Linux 容器大小写敏感 → `fix_pmx_paths.py` 必须大小写不敏感解析。
- `StaticFiles` 覆盖 `.wasm` 的 `application/wasm`，否则 `WebAssembly.instantiateStreaming` 可能失败。

---

## 11. 决策点（已确认，2026-12-06）

| # | 决策点 | 结论 |
|---|--------|------|
| 1 | vendor 方式 | **本地 vendor + 一次性扩展名修复**（Python codemod，零运行时构建） |
| 2 | 物理后端 | **`MmdWasmRuntime + MmdWasmPhysics`（SPR 单线程）**；不保留 ammo.js 降级开关，WASM 失败直接降 2D 并提示 |
| 3 | 贴图修复 | **默认 `copy`**（不改原 PMX）；保留 `rewrite` 高级选项 |
| 4 | 物理参数 | 认可 `maxSubSteps=3` / `MAX_DT=33ms` / 预热 24 帧 / `gravity=-98`，后续实测微调 |
| 5 | 模型落位 | 复制到 `static/models/dafeiyu/`，**保持 `textures/` 目录名** |
| 6 | M1 动作 | **程序化待机**（呼吸/眨眼/眼骨跟随），`.vmd` 留到 M2 |

---

## 附：已核实的关键事实（供实现对照）

- `@babylonjs/core@9.15.0` ESM 全指定 `.js`；`babylon-mmd@1.3.0` ESM 无扩展名。
- SPR WASM = `esm/Runtime/Optimized/wasm/spr/index.js` + `index_bg.wasm`（546,166 B），无 workerHelpers。
- `MmdWasmRuntime.beforePhysics(deltaTime)` 单位毫秒；`physics.maxSubSteps` 默认 5、`fixedTimeStep` 默认 1/60。
- PMX：10 贴图，[7] `textures/ds_吊带_DS_M_Pantyhose_BaseColor.1001.png` 断链，实际 `textures/DS_T_Shoes_Pantyhose_BaseColor.png`。
