"""语音链路：TTS 抽象基类 + edge-tts 实现（MVP），预留 GPT-SoVITS 替换点。

注意：所有合成均为异步，避免阻塞 FastAPI 事件循环。
"""

from __future__ import annotations

import abc
import time
import uuid
from pathlib import Path

import edge_tts

from .config import VoiceConfig


class BaseTTSProvider(abc.ABC):
    """TTS 提供方抽象基类，便于 V1.0 无缝替换为本地 GPT-SoVITS。"""

    @abc.abstractmethod
    async def synthesize(self, text: str, out_path: Path, voice: str) -> None:
        """将 text 合成为音频文件写入 out_path。"""


class EdgeTTSProvider(BaseTTSProvider):
    """基于 edge-tts 的在线合成实现。"""

    async def synthesize(self, text: str, out_path: Path, voice: str) -> None:
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(str(out_path))


PROVIDERS: dict[str, type[BaseTTSProvider]] = {
    "edge_tts": EdgeTTSProvider,
}


class Voice:
    def __init__(self, cfg: VoiceConfig, audio_dir: str | Path):
        self.cfg = cfg
        self.audio_dir = Path(audio_dir)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        provider_cls = PROVIDERS.get(cfg.tts_provider, EdgeTTSProvider)
        self.provider: BaseTTSProvider = provider_cls()

    async def speak(self, text: str) -> str:
        """合成并返回可访问的 /static/audio/xxx.mp3 相对 URL。

        失败时返回空串，由上层决定是否降级为纯文本。
        """
        text = (text or "").strip()
        if not text:
            return ""
        name = f"reply_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}.mp3"
        out_path = self.audio_dir / name
        try:
            await self.provider.synthesize(text, out_path, self.cfg.edge_voice)
        except Exception as exc:  # noqa: BLE001 - 合成失败不应中断对话
            print(f"[voice] TTS 合成失败: {exc}")
            try:
                out_path.unlink(missing_ok=True)
            except OSError:
                pass
            return ""
        self.cleanup(keep_last=3)
        return f"/static/audio/{name}"

    def cleanup(self, keep_last: int = 3) -> None:
        """保留最近 keep_last 个音频文件，删除更旧的。"""
        try:
            files = sorted(
                (p for p in self.audio_dir.glob("*.mp3") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        for stale in files[keep_last:]:
            try:
                stale.unlink(missing_ok=True)
            except OSError:
                pass
