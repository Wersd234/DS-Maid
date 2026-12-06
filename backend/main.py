"""FastAPI 主入口：静态托管、REST、WebSocket 广播、后台协程生命周期。"""

from __future__ import annotations

import asyncio
import contextlib
import os
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .brain import Brain, BrainError
from .config import ConfigBundle, load_config
from .gpu_guard import GPUGuard
from .memory import Memory
from .vision import Vision
from .voice import Voice

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
AUDIO_DIR = STATIC_DIR / "audio"
DATA_DIR = BASE_DIR / "data"

cfg: ConfigBundle = load_config()

app = FastAPI(title="dafeiyu", version="0.1.0")

# ---- 组件实例化 ----
memory = Memory(DATA_DIR / "memory.db")
vision = Vision(cfg.vision)
voice = Voice(cfg.voice, AUDIO_DIR)
brain = Brain(cfg.llm, memory, vision)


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
            except Exception:  # noqa: BLE001 - 单个连接失败不影响其它
                await self.disconnect(ws)


ws_manager = WSManager()


async def ws_broadcast(payload: dict) -> None:
    await ws_manager.broadcast(payload)


gpu_guard = GPUGuard(cfg.gpu_guard, ws_broadcast)


# ---- 请求体模型 ----
class ChatRequest(BaseModel):
    text: str = ""
    watch_screen: bool = False
    source: str = Field(default="text", pattern="^(text|tap|voice)$")


class ModeRequest(BaseModel):
    override: str = Field(pattern="^(auto|force_3d|force_2d)$")


class DndRequest(BaseModel):
    enabled: bool


# ---- 生命周期 ----
@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    voice.cleanup(keep_last=3)
    tasks = [
        asyncio.create_task(gpu_guard.run()),
        asyncio.create_task(vision.auto_watch_loop()),
    ]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await t
        gpu_guard.shutdown()


app.router.lifespan_context = lifespan


# ---- 静态与基础路由 ----
@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "mode": gpu_guard.active_mode()}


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
        "default_mode": gpu_guard.active_mode(),
        "override": gpu_guard.override,
        "period": period,
        "bg_url": f"/static/backgrounds/bg_{period}.jpg",
        "model_path": "/static/models/DeepSeek-chan.vrm",
        "actions": ["idle", "nod", "wave", "shy", "think"],
        "voice_ready": True,
        "metrics": gpu_guard.snapshot(),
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
    gpu_guard.set_override(req.override)
    return {"override": gpu_guard.override, "active_mode": gpu_guard.active_mode()}


@app.post("/api/dnd")
async def api_dnd(req: DndRequest) -> dict:
    vision.set_dnd(req.enabled)
    return {"enabled": vision.dnd}


@app.post("/api/save_sprite")
async def api_save_sprite() -> JSONResponse:
    # M2 开发辅助接口，M1 预留
    return JSONResponse(status_code=501, content={"detail": "M2 启用：3D 立绘快照导出"})


# ---- WebSocket ----
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        await ws.send_json(
            {
                "type": "hello",
                "mode": gpu_guard.active_mode(),
                "override": gpu_guard.override,
                "metrics": gpu_guard.snapshot(),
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


# 静态资源挂载（放在最后，避免覆盖 API 路由）
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
