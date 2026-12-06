"""配置加载：YAML + 环境变量覆盖（API Key 优先读环境变量）。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


@dataclass
class AppConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    window_width: int = 480
    window_height: int = 800
    model_path: str = "/static/models/DeepSeek-chan.vrm"


@dataclass
class LLMConfig:
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    api_key_env: str = "DEEPSEEK_API_KEY"
    api_key: str = ""
    transport: str = "urllib"  # urllib（stdlib，兼容 HTTP/1.0 网关）| openai（httpx）
    max_history_turns: int = 12


@dataclass
class GpuGuardConfig:
    default_override: str = "auto"
    poll_interval_sec: float = 2.0
    to_2d_gpu_pct: int = 65
    to_2d_vram_pct: int = 80
    to_2d_hold_sec: float = 5.0
    to_3d_gpu_pct: int = 35
    to_3d_vram_pct: int = 65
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
    llm: LLMConfig = field(default_factory=LLMConfig)
    gpu_guard: GpuGuardConfig = field(default_factory=GpuGuardConfig)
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
    llm = LLMConfig(**_section(raw, "llm"))
    gpu = GpuGuardConfig(**_section(raw, "gpu_guard"))
    vision = VisionConfig(**_section(raw, "vision"))
    voice = VoiceConfig(**_section(raw, "voice"))

    # API Key：环境变量优先；未设置则保持空串，由 brain 在请求时给出明确指引
    env_key = os.environ.get(llm.api_key_env, "").strip()
    if env_key:
        llm.api_key = env_key

    return ConfigBundle(app=app, llm=llm, gpu_guard=gpu, vision=vision, voice=voice)
