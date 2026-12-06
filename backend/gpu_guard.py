"""GPU Guard：NVML 采样 + 游戏进程白名单 + 迟滞状态机 + WebSocket 广播。

设计要点：
- 采样与进程检测走 asyncio.to_thread，FastAPI 事件循环只做状态机与广播（铁律 6）。
- 无 NVIDIA 卡 / NVML 初始化失败 → 跨显卡降级：仅进程/全屏规则触发 2D。
- 迟滞：切入 2D 快（连续 5s），切回 3D 慢（连续 30s），中间死区维持。
"""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

import psutil

from .config import GpuGuardConfig

try:  # 官方 nvidia-ml-py（代码内 import pynvml）
    import pynvml  # type: ignore

    _HAS_NVML = True
except Exception:  # noqa: BLE001
    pynvml = None  # type: ignore
    _HAS_NVML = False


@dataclass
class GPUMetrics:
    gpu: float = 0.0
    vram: float = 0.0


@dataclass
class RenderModeCmd:
    mode: str  # "3d" | "2d"
    release_vram: bool
    reason: str
    metrics: GPUMetrics = field(default_factory=GPUMetrics)

    def to_dict(self) -> dict:
        return {
            "type": "render_mode",
            "mode": self.mode,
            "release_vram": self.release_vram,
            "metrics": {"gpu": round(self.metrics.gpu, 1), "vram": round(self.metrics.vram, 1)},
            "reason": self.reason,
        }


BroadcastFn = Callable[[dict], Awaitable[None]]


class GPUGuard:
    def __init__(self, cfg: GpuGuardConfig, ws_broadcast: BroadcastFn):
        self.cfg = cfg
        self.ws_broadcast = ws_broadcast

        self.override: str = cfg.default_override
        self.mode: str = "3d"
        self._last_metrics = GPUMetrics()

        self._nvml_ok = False
        self._nvml_lock = threading.Lock()
        self._nvml_handle = None
        self._last_nvml_retry = 0.0
        self._shutdown = False

        self._high_since: Optional[float] = None  # 切入 2D 条件成立起点
        self._low_since: Optional[float] = None  # 切回 3D 条件成立起点

        self._try_nvml_init()

    # ---- NVML 生命周期 ----
    def _try_nvml_init(self) -> bool:
        if not _HAS_NVML:
            print("[gpu_guard] 未安装 nvidia-ml-py，降级为进程/全屏检测模式")
            self._nvml_ok = False
            return False
        try:
            with self._nvml_lock:
                pynvml.nvmlInit()
                self._nvml_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            self._nvml_ok = True
            print("[gpu_guard] NVML 初始化成功")
            return True
        except Exception as exc:  # noqa: BLE001 - 无卡/无驱动均降级
            print(f"[gpu_guard] NVML 初始化失败，降级为进程/全屏检测: {exc}")
            self._nvml_ok = False
            self._nvml_handle = None
            return False

    def _sample_nvml(self) -> Optional[GPUMetrics]:
        if not self._nvml_ok or self._nvml_handle is None:
            return None
        try:
            with self._nvml_lock:
                util = pynvml.nvmlDeviceGetUtilizationRates(self._nvml_handle)
                mem = pynvml.nvmlDeviceGetMemoryInfo(self._nvml_handle)
            vram_pct = (mem.used / mem.total * 100.0) if mem.total else 0.0
            return GPUMetrics(gpu=float(util.gpu), vram=float(vram_pct))
        except Exception as exc:  # noqa: BLE001 - 单次采样异常跳过本周期
            print(f"[gpu_guard] 单次采样异常，跳过: {exc}")
            self._nvml_ok = False
            return None

    def _detect_game(self) -> bool:
        whitelist = {name.lower() for name in (self.cfg.game_whitelist or [])}
        if not whitelist:
            return False
        try:
            for proc in psutil.process_iter(["name"]):
                name = (proc.info.get("name") or "").lower()
                if name in whitelist:
                    return True
        except (psutil.Error, OSError):
            return False
        return False

    async def _sample(self) -> GPUMetrics:
        metrics = await asyncio.to_thread(self._sample_nvml)
        if metrics is None:
            return GPUMetrics(0.0, 0.0)
        return metrics

    # ---- 迟滞状态机 ----
    def _evaluate(self, metrics: GPUMetrics, game: bool, now: float) -> Optional[RenderModeCmd]:
        cfg = self.cfg
        high = (
            metrics.gpu >= cfg.to_2d_gpu_pct
            or metrics.vram >= cfg.to_2d_vram_pct
            or game
        )
        low = (
            metrics.gpu <= cfg.to_3d_gpu_pct
            and metrics.vram <= cfg.to_3d_vram_pct
            and not game
        )

        if high:
            self._low_since = None
            if self._high_since is None:
                self._high_since = now
            if self.mode != "2d" and (now - self._high_since) >= cfg.to_2d_hold_sec:
                release = metrics.vram >= cfg.release_vram_pct
                reason = "game_whitelist" if game else "high_gpu_load"
                self.mode = "2d"
                self._high_since = None
                return RenderModeCmd("2d", release, reason, metrics)
            return None

        if low:
            self._high_since = None
            if self._low_since is None:
                self._low_since = now
            if self.mode != "3d" and (now - self._low_since) >= cfg.to_3d_hold_sec:
                self.mode = "3d"
                self._low_since = None
                return RenderModeCmd("3d", False, "idle_recover", metrics)
            return None

        # 死区：维持当前状态
        self._high_since = None
        self._low_since = None
        return None

    async def run(self) -> None:
        while not self._shutdown:
            try:
                metrics = await self._sample()
                self._last_metrics = metrics
                game = await asyncio.to_thread(self._detect_game)

                if self.override != "auto":
                    desired = "3d" if self.override == "force_3d" else "2d"
                    if desired != self.mode:
                        self.mode = desired
                        release = desired == "2d" and metrics.vram >= self.cfg.release_vram_pct
                        await self.ws_broadcast(
                            RenderModeCmd(desired, release, "user_override", metrics).to_dict()
                        )
                else:
                    cmd = self._evaluate(metrics, game, time.monotonic())
                    if cmd is not None:
                        await self.ws_broadcast(cmd.to_dict())

                if not self._nvml_ok and _HAS_NVML:
                    # 周期重试 NVML（驱动更新等原因短暂不可用后可恢复），60s 节流
                    now_mono = time.monotonic()
                    if now_mono - self._last_nvml_retry >= 60.0:
                        self._last_nvml_retry = now_mono
                        await asyncio.to_thread(self._try_nvml_init)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 不让监控循环崩溃
                print(f"[gpu_guard] 采样循环异常: {exc}")

            await asyncio.sleep(self.cfg.poll_interval_sec)

    def set_override(self, mode: str) -> "GPUGuard":
        if mode not in {"auto", "force_3d", "force_2d"}:
            raise ValueError("override 必须为 auto | force_3d | force_2d")
        self.override = mode
        self._high_since = None
        self._low_since = None
        return self

    def active_mode(self) -> str:
        if self.override == "force_3d":
            return "3d"
        if self.override == "force_2d":
            return "2d"
        return self.mode

    def snapshot(self) -> dict:
        return {"gpu": round(self._last_metrics.gpu, 1), "vram": round(self._last_metrics.vram, 1)}

    def shutdown(self) -> None:
        self._shutdown = True
        if self._nvml_ok and _HAS_NVML:
            try:
                with self._nvml_lock:
                    pynvml.nvmlShutdown()
            except Exception:  # noqa: BLE001
                pass
            self._nvml_ok = False
