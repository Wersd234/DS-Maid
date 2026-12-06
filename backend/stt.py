"""本地语音输入：SenseVoice（sherpa-onnx）+ 麦克风 + 全局按住说话。

设计：
- 识别在独立线程执行，绝不在 FastAPI 事件循环里跑 ONNX。
- 全局热键（默认 Ctrl+Alt+Space）按住录音、松开识别；也可由 `/api/stt/toggle` 按钮控制。
- 识别结果通过 `on_text` 异步回调交给 main.py，进入 Brain → TTS → WS 同一条链。
- 依赖/模型缺失时只降级 STT，不影响主程序启动。
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from pathlib import Path
from typing import Awaitable, Callable, Optional

import numpy as np

from .config import SttConfig

BroadcastFn = Callable[[dict], Awaitable[None]]
TextHandler = Callable[[str], Awaitable[None]]


class SttError(RuntimeError):
    """语音输入不可用或识别失败。"""


def _normalize_text(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"\[[^\]]*\]", "", text)  # 去掉 SenseVoice 可能带的标签
    text = re.sub(r"\s+", " ", text).strip()
    return text


class SenseVoiceRecognizer:
    """懒加载 sherpa-onnx SenseVoice；首次加载约 1~2 秒。"""

    def __init__(self, cfg: SttConfig, base_dir: str | Path):
        self.cfg = cfg
        self.root = (Path(base_dir) / cfg.model_dir).resolve()
        self._recognizer = None
        self._lock = threading.Lock()
        self.error = ""

    @property
    def ready(self) -> bool:
        return self._recognizer is not None

    def load(self) -> None:
        with self._lock:
            if self._recognizer is not None:
                return
            model = self.root / self.cfg.model_file
            tokens = self.root / self.cfg.tokens_file
            if not model.is_file() or not tokens.is_file():
                raise SttError(f"STT 模型缺失：{model}")
            try:
                import sherpa_onnx  # 延迟导入，缺依赖时不影响其他功能
            except Exception as exc:  # noqa: BLE001
                raise SttError(f"sherpa-onnx 未安装：{exc}") from exc
            try:
                self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                    model=str(model),
                    tokens=str(tokens),
                    num_threads=max(1, int(self.cfg.num_threads)),
                    language=self.cfg.language or "zh",
                    use_itn=bool(self.cfg.use_itn),
                )
            except Exception as exc:  # noqa: BLE001
                raise SttError(f"SenseVoice 加载失败：{exc}") from exc
            self.error = ""

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> str:
        self.load()
        if samples.size == 0:
            return ""
        samples = samples.astype(np.float32, copy=False).reshape(-1)
        if sample_rate != self.cfg.sample_rate:
            # 线性重采样到模型采样率；麦克风一般直接 16k，这里只做兜底
            duration = samples.size / float(sample_rate)
            target_n = max(1, int(duration * self.cfg.sample_rate))
            x_old = np.linspace(0.0, 1.0, num=samples.size, endpoint=False)
            x_new = np.linspace(0.0, 1.0, num=target_n, endpoint=False)
            samples = np.interp(x_new, x_old, samples).astype(np.float32)
        assert self._recognizer is not None
        stream = self._recognizer.create_stream()
        stream.accept_waveform(self.cfg.sample_rate, samples)
        self._recognizer.decode_stream(stream)
        return _normalize_text(stream.result.text)


class MicRecorder:
    """sounddevice 单声道录音；优先 16k，失败时回退 48k 并重采样。"""

    def __init__(self, cfg: SttConfig):
        self.cfg = cfg
        self._stream = None
        self._frames: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._capture_rate = cfg.sample_rate

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self._stream is not None:
            return
        try:
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001
            raise SttError(f"sounddevice 未安装：{exc}") from exc
        self._frames = []
        last_error = None
        for rate in (self.cfg.sample_rate, 48000, 44100):
            try:
                def callback(indata, frames, time_info, status):  # noqa: ARG001
                    if status:
                        print(f"[stt] 录音状态：{status}")
                    with self._lock:
                        self._frames.append(indata.copy())

                stream = sd.InputStream(
                    samplerate=rate,
                    channels=1,
                    dtype="float32",
                    device=self.cfg.device,
                    callback=callback,
                )
                stream.start()
                self._stream = stream
                self._capture_rate = rate
                return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                try:
                    if "stream" in locals():
                        stream.close()
                except Exception:  # noqa: BLE001
                    pass
        raise SttError(f"麦克风打开失败：{last_error}") from last_error

    def stop(self) -> tuple[np.ndarray, int]:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            finally:
                try:
                    stream.close()
                except Exception:  # noqa: BLE001
                    pass
        with self._lock:
            frames = self._frames
            self._frames = []
        if not frames:
            return np.zeros(0, dtype=np.float32), self._capture_rate
        return np.concatenate(frames, axis=0).reshape(-1), self._capture_rate


def _key_token(key) -> Optional[str]:
    """把 pynput 的按键规范化为组合键 token。"""
    try:
        from pynput.keyboard import Key, KeyCode
    except Exception:  # noqa: BLE001
        return None
    if isinstance(key, KeyCode):
        if key.char:
            return key.char.lower()
        return f"vk_{key.vk}"
    mapping = {
        Key.ctrl: "ctrl", Key.ctrl_l: "ctrl", Key.ctrl_r: "ctrl",
        Key.alt: "alt", Key.alt_l: "alt", Key.alt_r: "alt", Key.alt_gr: "alt",
        Key.shift: "shift", Key.shift_l: "shift", Key.shift_r: "shift",
        Key.cmd: "win", Key.cmd_l: "win", Key.cmd_r: "win",
        Key.space: "space",
    }
    if key in mapping:
        return mapping[key]
    name = getattr(key, "name", None) or str(key).replace("Key.", "")
    return name.lower()


class SttService:
    """麦克风 + 热键 + 识别任务的生命周期管理。"""

    def __init__(
        self,
        cfg: SttConfig,
        base_dir: str | Path,
        on_text: TextHandler,
        broadcast: Optional[BroadcastFn] = None,
    ):
        self.cfg = cfg
        self.recognizer = SenseVoiceRecognizer(cfg, base_dir)
        self.recorder = MicRecorder(cfg)
        self.on_text = on_text
        self.broadcast = broadcast
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._listener = None
        self._pressed: set[str] = set()
        self._hotkey_active = False
        self._recording = False
        self._transcribing = False
        self._started_at = 0.0
        self._max_timer: Optional[threading.Timer] = None
        self._last_text = ""
        self._status_message = ""
        self._hotkey_tokens = {t.strip().lower() for t in (cfg.hotkey or "").split("+") if t.strip()}

    # ---- 生命周期 ----
    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def prewarm(self) -> None:
        try:
            self.recognizer.load()
            self._status_message = "STT 就绪"
            print("[stt] SenseVoice 模型加载完成")
        except Exception as exc:  # noqa: BLE001
            self.recognizer.error = str(exc)
            self._status_message = str(exc)
            print(f"[stt] 初始化失败（STT 降级）：{exc}")

    def start(self) -> None:
        if not self.cfg.enabled or not self._hotkey_tokens:
            return
        try:
            from pynput import keyboard
        except Exception as exc:  # noqa: BLE001
            self._status_message = f"pynput 未安装，热键不可用：{exc}"
            print(f"[stt] {self._status_message}")
            return
        try:
            self._listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            self._listener.daemon = True
            self._listener.start()
            print(f"[stt] 全局热键已启用：{self.cfg.hotkey}")
        except Exception as exc:  # noqa: BLE001
            self._status_message = f"热键监听失败：{exc}"
            print(f"[stt] {self._status_message}")

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:  # noqa: BLE001
                pass
            self._listener = None
        self._cancel_max_timer()
        if self.recorder.recording:
            try:
                self.recorder.stop()
            except Exception:  # noqa: BLE001
                pass

    # ---- 状态 ----
    def status(self) -> dict:
        return {
            "enabled": bool(self.cfg.enabled),
            "ready": self.recognizer.ready,
            "recording": self._recording,
            "transcribing": self._transcribing,
            "hotkey": self.cfg.hotkey,
            "message": self._status_message or self.recognizer.error,
        }

    def _broadcast(self, payload: dict) -> None:
        if self.broadcast is None or self._loop is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(payload), self._loop)
        except Exception:  # noqa: BLE001
            pass

    def _broadcast_state(self) -> None:
        payload = {"type": "stt_state", **self.status()}
        self._broadcast(payload)

    # ---- 录音 / 识别 ----
    def _cancel_max_timer(self) -> None:
        if self._max_timer is not None:
            self._max_timer.cancel()
            self._max_timer = None

    def start_recording(self) -> dict:
        if not self.cfg.enabled:
            return {**self.status(), "ok": False, "message": "STT 已关闭"}
        if self._recording:
            return {**self.status(), "ok": True, "message": "正在录音"}
        if self._transcribing:
            return {**self.status(), "ok": False, "message": "正在识别上一句"}
        if not self.recognizer.ready:
            return {**self.status(), "ok": False, "message": self.recognizer.error or "模型加载中，请稍等"}
        try:
            self.recorder.start()
        except Exception as exc:  # noqa: BLE001
            self._status_message = str(exc)
            print(f"[stt] {exc}")
            return {**self.status(), "ok": False, "message": str(exc)}
        self._recording = True
        self._started_at = time.monotonic()
        self._status_message = "正在听…"
        self._broadcast_state()
        self._max_timer = threading.Timer(max(1.0, self.cfg.max_record_sec), self.stop_recording)
        self._max_timer.daemon = True
        self._max_timer.start()
        return {**self.status(), "ok": True, "message": "正在听…"}

    def stop_recording(self) -> dict:
        self._cancel_max_timer()
        if not self._recording:
            return {**self.status(), "ok": False, "message": "当前没有录音"}
        self._recording = False
        try:
            samples, rate = self.recorder.stop()
        except Exception as exc:  # noqa: BLE001
            self._status_message = str(exc)
            self._broadcast_state()
            return {**self.status(), "ok": False, "message": str(exc)}
        duration = samples.size / float(rate) if rate else 0.0
        if duration < max(0.1, self.cfg.min_record_sec):
            self._status_message = "太短了，没听清"
            self._broadcast_state()
            return {**self.status(), "ok": False, "message": "太短了，没听清"}
        rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2))) if samples.size else 0.0
        if rms < float(self.cfg.min_rms):
            self._status_message = "没听清，再说一次？"
            self._broadcast_state()
            return {**self.status(), "ok": False, "message": "没听清，再说一次？"}
        self._transcribing = True
        self._status_message = "识别中…"
        self._broadcast_state()
        worker = threading.Thread(target=self._transcribe_worker, args=(samples, rate), daemon=True)
        worker.start()
        return {**self.status(), "ok": True, "message": "识别中…"}

    def toggle(self) -> dict:
        return self.stop_recording() if self._recording else self.start_recording()

    def _transcribe_worker(self, samples: np.ndarray, rate: int) -> None:
        text = ""
        error = ""
        try:
            text = self.recognizer.transcribe(samples, rate)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            self.recognizer.error = error
            print(f"[stt] 识别失败：{exc}")
        try:
            if text:
                self._last_text = text
                self._status_message = f"听到：{text}"
                self._broadcast({"type": "user_speech", "text": text})
                self._dispatch_text(text)
            elif not error:
                self._status_message = "没听清，再说一次？"
                self._broadcast({"type": "stt_error", "message": self._status_message})
            else:
                self._status_message = error
                self._broadcast({"type": "stt_error", "message": error})
        finally:
            self._transcribing = False
            self._broadcast_state()

    def _dispatch_text(self, text: str) -> None:
        if self._loop is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.on_text(text), self._loop)
        except Exception as exc:  # noqa: BLE001
            print(f"[stt] 回调失败：{exc}")

    # ---- 全局热键 ----
    def _on_press(self, key) -> None:
        token = _key_token(key)
        if not token:
            return
        if token in self._hotkey_tokens:
            self._pressed.add(token)
        if self._hotkey_tokens and self._hotkey_tokens.issubset(self._pressed) and not self._hotkey_active:
            self._hotkey_active = True
            self.start_recording()

    def _on_release(self, key) -> None:
        token = _key_token(key)
        if not token:
            return
        if token in self._hotkey_tokens:
            self._pressed.discard(token)
            if self._hotkey_active and token in self._hotkey_tokens:
                self._hotkey_active = False
                self.stop_recording()
