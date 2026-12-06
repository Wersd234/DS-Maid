"""配置加载：YAML + 环境变量覆盖（API Key 优先读环境变量）。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"

# 抽象 mood/motion → 当前 PMX 的日文形态键（前端也使用同一份，来自 /api/config）
DEFAULT_MORPH_MAP: dict[str, str] = {
    "mouth_open": "あ",
    "blink": "まばたき",
    "happy": "笑い",
    "tease": "にこり",
    "surprised": "びっくり",
    "sleepy": "困る",
    "angry": "怒り",
}

DEFAULT_BONE_MAP: dict[str, str] = {
    "head": "頭",
    "neck": "首",
    "left_eye": "左目",
    "right_eye": "右目",
    "upper_body": "上半身",
    "left_shoulder": "左肩",
    "right_shoulder": "右肩",
    "left_arm": "左腕",
    "right_arm": "右腕",
    "left_elbow": "左ひじ",
    "right_elbow": "右ひじ",
    "left_wrist": "左手首",
    "right_wrist": "右手首",
}


@dataclass
class AppConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    window_width: int = 480
    window_height: int = 800


@dataclass
class ModelConfig:
    pmx_path: str = "/static/models/dafeiyu/大肥鱼_吊带袜.pmx"
    morph_map: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MORPH_MAP))
    bone_map: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_BONE_MAP))


@dataclass
class LLMConfig:
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    api_key_env: str = "DEEPSEEK_API_KEY"
    api_key: str = ""
    transport: str = "urllib"  # urllib（stdlib，兼容本地 HTTP/1.0 网关）| openai（httpx）
    max_history_turns: int = 12


@dataclass
class PerfGuardConfig:
    default_override: str = "auto"
    poll_interval_sec: float = 2.0
    to_2d_gpu_pct: int = 65
    to_2d_vram_pct: int = 80
    to_2d_cpu_pct: int = 85
    to_2d_hold_sec: float = 5.0
    to_3d_gpu_pct: int = 35
    to_3d_vram_pct: int = 65
    to_3d_cpu_pct: int = 55
    to_3d_hold_sec: float = 30.0
    release_vram_pct: int = 80
    game_whitelist: list[str] = field(default_factory=list)


@dataclass
class VisionConfig:
    monitor_index: int = 1
    auto_watch_enabled: bool = False
    auto_watch_interval_min: int = 25


@dataclass
class VoiceConfig:
    tts_provider: str = "edge_tts"
    edge_voice: str = "zh-CN-XiaoyiNeural"
    stt_enabled: bool = False
    ptt_hotkey: str = "ctrl+alt+space"


@dataclass
class ConfigBundle:
    app: AppConfig = field(default_factory=AppConfig)
    model: ModelConfig = field(default_factory=ModelConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    perf_guard: PerfGuardConfig = field(default_factory=PerfGuardConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key) or {}
    if not isinstance(value, dict):
        raise ValueError(f"config.yaml 中 `{key}` 必须是映射（dict）")
    return value


def load_config(path: str | Path | None = None) -> ConfigBundle:
    """加载 YAML 配置并注入环境变量中的 API Key。"""
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    raw: dict[str, Any] = {}
    if cfg_path.exists():
        with open(cfg_path, "r", encoding="utf-8") as fh:
            loaded = yaml.safe_load(fh) or {}
        if not isinstance(loaded, dict):
            raise ValueError("config.yaml 顶层必须是映射")
        raw = loaded

    app = AppConfig(**_section(raw, "app"))
    model = ModelConfig(**_section(raw, "model"))
    llm = LLMConfig(**_section(raw, "llm"))
    perf = PerfGuardConfig(**_section(raw, "perf_guard"))
    vision = VisionConfig(**_section(raw, "vision"))
    voice = VoiceConfig(**_section(raw, "voice"))

    env_key = os.environ.get(llm.api_key_env, "").strip()
    if env_key:
        llm.api_key = env_key

    return ConfigBundle(
        app=app, model=model, llm=llm, perf_guard=perf, vision=vision, voice=voice
    )
