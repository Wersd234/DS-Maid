"""视觉陪伴：mss 截屏 → PIL 等比缩放 → JPEG Base64；定时主动看屏（默认关闭）。

所有阻塞操作（mss / PIL）均通过 asyncio.to_thread 执行，避免阻塞事件循环。
"""

from __future__ import annotations

import asyncio
import base64
import io

import mss
from PIL import Image

from .config import VisionConfig

MAX_W, MAX_H = 1280, 720
JPEG_QUALITY = 80


class ScreenCapture:
    """无状态截屏工具。"""

    @staticmethod
    def _grab_png(monitor_index: int) -> bytes:
        with mss.mss() as sct:
            monitors = sct.monitors
            idx = monitor_index if 0 <= monitor_index < len(monitors) else 0
            target = monitors[idx] if idx < len(monitors) else monitors[0]
            shot = sct.grab(target)
            return shot.rgb, shot.size  # type: ignore[return-value]

    @staticmethod
    def capture_jpeg_b64(monitor_index: int = 1) -> str:
        rgb, size = ScreenCapture._grab_png(monitor_index)
        img = Image.frombytes("RGB", size, rgb)
        img.thumbnail((MAX_W, MAX_H), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=JPEG_QUALITY)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"


class Vision:
    def __init__(self, cfg: VisionConfig, ws_broadcast=None):
        self.cfg = cfg
        self.ws_broadcast = ws_broadcast
        self.dnd = False
        self._auto_task: asyncio.Task | None = None

    def set_dnd(self, enabled: bool) -> None:
        self.dnd = bool(enabled)

    async def capture(self) -> str:
        """异步截屏并返回 data URI；失败返回空串。"""
        try:
            return await asyncio.to_thread(
                ScreenCapture.capture_jpeg_b64, self.cfg.monitor_index
            )
        except Exception as exc:  # noqa: BLE001 - 截屏失败不应中断对话
            print(f"[vision] 截屏失败: {exc}")
            return ""

    # ---- 自动主动看屏（M1 默认关闭，仅提供骨架）----
    def should_skip(self) -> bool:
        if self.dnd:
            return True
        return False

    async def auto_watch_loop(self) -> None:
        interval = max(1, self.cfg.auto_watch_interval_min) * 60
        while True:
            await asyncio.sleep(interval)
            if not self.cfg.auto_watch_enabled or self.should_skip():
                continue
            # 主动看屏的判定与播报由 main 层的 assistant 流程负责；M1 仅保留调度骨架
