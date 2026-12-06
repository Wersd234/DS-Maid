"""FastAPI 主入口：静态托管、REST、WebSocket 广播、后台协程生命周期、MIME 修正。"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import mimetypes
import sys
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# 必须在挂载 StaticFiles 前注册，覆盖 Windows 注册表可能给出的错误 MIME
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/octet-stream", ".pmx")
mimetypes.add_type("application/octet-stream", ".vmd")

from .brain import Brain, BrainError  # noqa: E402
from .config import ConfigBundle, load_config  # noqa: E402
from .memory import Memory  # noqa: E402
from .perf_guard import PerfGuard  # noqa: E402
from .stt import SttService  # noqa: E402
from .tools import ToolRegistry  # noqa: E402
from .vision import Vision  # noqa: E402
from .voice import Voice  # noqa: E402

STATIC_DIR = BASE_DIR / "static"
AUDIO_DIR = STATIC_DIR / "audio"
MOTIONS_DIR = STATIC_DIR / "motions"
DATA_DIR = BASE_DIR / "data"

cfg: ConfigBundle = load_config()

# 模型真实包围盒（来自 PMX 顶点），供前端精确取景；解析失败则为空
MODEL_BOUNDS: dict = {}


def _compute_model_bounds() -> None:
    global MODEL_BOUNDS
    try:
        from scripts.fix_pmx_paths import parse_texture_section

        pmx_fs = BASE_DIR / cfg.model.pmx_path.lstrip("/")
        if not pmx_fs.is_file():
            return
        info = parse_texture_section(pmx_fs)
        vmin, vmax = info["vmin"], info["vmax"]
        MODEL_BOUNDS = {
            "min_x": round(vmin[0], 3),
            "max_x": round(vmax[0], 3),
            "min_y": round(vmin[1], 3),
            "max_y": round(vmax[1], 3),
            "min_z": round(vmin[2], 3),
            "max_z": round(vmax[2], 3),
            "height": round(vmax[1] - vmin[1], 3),
            "width": round(vmax[0] - vmin[0], 3),
        }
        print(f"[startup] model bounds: {MODEL_BOUNDS}")
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] 计算模型包围盒失败: {exc}")


_compute_model_bounds()

app = FastAPI(title="dafeiyu", version="0.1.0")

memory = Memory(DATA_DIR / "memory.db")
vision = Vision(cfg.vision)
voice = Voice(cfg.voice, AUDIO_DIR)
tool_registry = ToolRegistry(memory)
brain = Brain(cfg.llm, memory, vision, tool_registry)


class WSManager:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, payload: dict) -> None:
        async with self._lock:
            clients = list(self._clients)
        for ws in clients:
            try:
                await ws.send_json(payload)
            except Exception:  # noqa: BLE001
                await self.disconnect(ws)


ws_manager = WSManager()


async def ws_broadcast(payload: dict) -> None:
    await ws_manager.broadcast(payload)


async def _handle_voice_text(text: str) -> None:
    """STT 识别结果进入同一条对话链：Brain → TTS → WS。"""
    try:
        reply = await brain.chat(text, source="voice")
        audio_url = await voice.speak(reply.reply)
        await ws_manager.broadcast(
            {
                "type": "assistant_speak",
                "mood": reply.mood,
                "motion": reply.motion,
                "reply": reply.reply,
                "audio_url": audio_url,
            }
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[stt] 语音对话失败：{exc}")
        await ws_manager.broadcast({"type": "stt_error", "message": f"对话失败：{exc}"})


stt_service = SttService(cfg.stt, BASE_DIR, _handle_voice_text, ws_manager.broadcast)


perf_guard = PerfGuard(cfg.perf_guard, ws_broadcast)


# ---- 请求体模型 ----
class ChatRequest(BaseModel):
    text: str = ""
    watch_screen: bool = False
    source: str = Field(default="text", pattern="^(text|tap|voice)$")


class ModeRequest(BaseModel):
    override: str = Field(pattern="^(auto|force_3d|force_2d)$")


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=120)


class DndRequest(BaseModel):
    enabled: bool


# ---- 生命周期 ----
def _run_pmx_fix() -> None:
    """启动时修复 PMX 断链贴图（幂等）。"""
    try:
        from scripts.fix_pmx_paths import fix as fix_pmx

        pmx_fs = BASE_DIR / cfg.model.pmx_path.lstrip("/")
        if pmx_fs.is_file():
            rep = fix_pmx(pmx_fs, mode="copy", check_only=False)
            s = rep["summary"]
            print(f"[startup] pmx fix: fixed={s['fixed']} ok={s['already_ok']} unresolved={s['unresolved']}")
        else:
            print(f"[startup] 未找到 PMX，跳过贴图修复: {pmx_fs}")
    except Exception as exc:  # noqa: BLE001
        print(f"[startup] PMX 贴图修复失败（不阻断启动）: {exc}")


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    voice.cleanup(keep_last=3)
    await asyncio.to_thread(_run_pmx_fix)
    stt_service.attach_loop(asyncio.get_running_loop())
    await asyncio.to_thread(stt_service.prewarm)
    stt_service.start()
    tasks = [
        asyncio.create_task(perf_guard.run()),
    ]
    try:
        yield
    finally:
        stt_service.stop()
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await t
        perf_guard.shutdown()


app.router.lifespan_context = lifespan


def _list_motions() -> list[str]:
    if not MOTIONS_DIR.exists():
        return []
    return sorted(f"/static/motions/{p.name}" for p in MOTIONS_DIR.glob("*.vmd"))


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "mode": perf_guard.active_mode()}


@app.get("/")
async def index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="static/index.html 缺失")
    return FileResponse(index_path)


@app.get("/api/config")
async def api_config() -> dict:
    period = _current_period()
    return {
        "pmx_path": cfg.model.pmx_path,
        "motions": _list_motions(),
        "morph_map": cfg.model.morph_map,
        "motion_map": cfg.model.motion_map,
        "bone_map": cfg.model.bone_map,
        "model_bounds": MODEL_BOUNDS,
        "default_mode": perf_guard.active_mode(),
        "override": perf_guard.override,
        "period": period,
        "bg_url": f"/static/backgrounds/bg_{period}.jpg",
        "metrics": perf_guard.snapshot(),
        "voice_ready": True,
        "stt": stt_service.status(),
    }


@app.post("/api/chat")
async def api_chat(req: ChatRequest) -> dict:
    try:
        reply = await brain.chat(req.text, watch_screen=req.watch_screen, source=req.source)  # type: ignore[arg-type]
    except BrainError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    audio_url = await voice.speak(reply.reply)
    return {
        "mood": reply.mood,
        "motion": reply.motion,
        "reply": reply.reply,
        "audio_url": audio_url,
        "memory_note": reply.memory_note,
    }


@app.post("/api/mode")
async def api_mode(req: ModeRequest) -> dict:
    perf_guard.set_override(req.override)
    return {"override": perf_guard.override, "active_mode": perf_guard.active_mode()}


@app.post("/api/tts")
async def api_tts(req: TTSRequest) -> dict:
    """短句 TTS（点击互动用）：不经过 LLM，按文本+音色缓存，失败返回空 URL。"""
    text = req.text.strip()
    if not text:
        return {"audio_url": ""}
    key = hashlib.sha256(f"{cfg.voice.edge_voice}\0{text}".encode("utf-8")).hexdigest()[:16]
    cache_dir = AUDIO_DIR / "cache"
    cached = cache_dir / f"{key}.mp3"
    if cached.is_file():
        return {"audio_url": f"/static/audio/cache/{key}.mp3"}

    audio_url = await voice.speak(text)
    if not audio_url:
        return {"audio_url": ""}
    src = AUDIO_DIR / Path(audio_url).name
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        src.replace(cached)
        return {"audio_url": f"/static/audio/cache/{key}.mp3"}
    except OSError:
        return {"audio_url": audio_url}


@app.post("/api/dnd")
async def api_dnd(req: DndRequest) -> dict:
    vision.set_dnd(req.enabled)
    return {"enabled": vision.dnd}


@app.get("/api/stt/status")
async def api_stt_status() -> dict:
    return stt_service.status()


@app.post("/api/stt/toggle")
async def api_stt_toggle() -> dict:
    """🎙️ 按钮：点一下开始录音，再点一下停止并识别。"""
    return await asyncio.to_thread(stt_service.toggle)


@app.post("/api/save_sprite")
async def api_save_sprite() -> JSONResponse:
    return JSONResponse(status_code=501, content={"detail": "M2 启用：3D 立绘快照导出"})


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        await ws.send_json(
            {
                "type": "hello",
                "mode": perf_guard.active_mode(),
                "override": perf_guard.override,
                "metrics": perf_guard.snapshot(),
                "stt": stt_service.status(),
            }
        )
        bg_period = _current_period()
        await ws.send_json(
            {
                "type": "bg_change",
                "period": bg_period,
                "bg_url": f"/static/backgrounds/bg_{bg_period}.jpg",
            }
        )
        while True:
            msg = await ws.receive_text()
            if msg.strip() == '{"type":"ping"}':
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        await ws_manager.disconnect(ws)
    except Exception:  # noqa: BLE001
        await ws_manager.disconnect(ws)


def _current_period() -> str:
    hour = datetime.now().hour
    if 5 <= hour < 9:
        return "morning"
    if 9 <= hour < 17:
        return "day"
    if 17 <= hour < 19:
        return "dusk"
    return "night"


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
