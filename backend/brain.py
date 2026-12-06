"""AI 大脑：DeepSeek 兼容对话、结构化 JSON 契约、看屏多模态注入。

传输层（cfg.transport）：
- "urllib"（默认）：stdlib urllib + asyncio.to_thread。兼容基于 HTTP/1.0 的本地网关
  （httpx 对这类服务会挂起），同时支持 https 云端。
- "openai"：AsyncOpenAI（httpx），适用于标准云端 OpenAI 兼容端点。

铁律：
- 视觉图片 Base64 只能放在 user 角色消息的 content 列表中（严禁 system/assistant）。
- 所有网络请求异步执行，绝不阻塞 FastAPI 事件循环。
"""

from __future__ import annotations

import asyncio
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Literal

from .config import LLMConfig
from .memory import Memory
from .vision import Vision

VALID_MOODS = {"neutral", "happy", "tease", "surprised", "sleepy"}
VALID_MOTIONS = {"idle", "nod", "wave", "shy", "think"}


class BrainError(RuntimeError):
    """大脑调用失败（缺 Key、网络、解析等）。"""


def _extract_json_object(text: str) -> str | None:
    """从夹杂的白话中提取最外层 JSON 对象。"""
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        return text[start : end + 1]
    return None


_PAREN_PREFIX = re.compile(r"^\s*[（(][^）)]*[）)]\s*")


def _clean_reply(text: str) -> str:
    """去掉开头的动作括注（如「（摇摇尾巴）」），避免 TTS 朗读括号动作。"""
    return _PAREN_PREFIX.sub("", text).strip()


@dataclass
class BrainReply:
    mood: str
    motion: str
    reply: str
    memory_note: str | None = None


SYSTEM_PROMPT_TEMPLATE = """你是「大肥鱼」，一只住在主人桌面上的 DeepSeek 鲸鱼女仆。
性格：元气、贴心、带轻微幽默吐槽，称呼用户为「主人」。
说话要求：
1. 口语化、简短，单次回复严格不超过 60 个字。
2. 禁止使用 *、#、` 等 Markdown 符号，避免语音合成误读。
3. 必须严格输出 JSON 对象，仅包含以下字段：
   - mood: neutral | happy | tease | surprised | sleepy
   - motion: idle | nod | wave | shy | think
   - reply: 你要说的话
   - memory_note: 值得长期记住的用户事实；没有则填 null
4. 只输出这个 JSON 对象本身，不要任何解释、不要 Markdown 代码块围栏。
{long_term_memory}"""


class Brain:
    def __init__(self, cfg: LLMConfig, memory: Memory, vision: Vision):
        self.cfg = cfg
        self.memory = memory
        self.vision = vision
        self._client = None  # 仅 openai transport 使用

    # ---- 传输层 ----
    def _ensure_key(self) -> None:
        if not self.cfg.api_key:
            raise BrainError(
                f"未配置 API Key：请在 config.yaml 的 llm.api_key 填写，或设置环境变量 {self.cfg.api_key_env}。"
            )

    def _urllib_chat(self, messages: list[dict], response_format: dict | None) -> str:
        url = self.cfg.base_url.rstrip("/") + "/chat/completions"
        payload: dict = {
            "model": self.cfg.model,
            "messages": messages,
            "temperature": 0.8,
        }
        if response_format:
            payload["response_format"] = response_format
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.cfg.api_key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise BrainError(f"模型服务返回 {exc.code}：{detail}") from exc
        except urllib.error.URLError as exc:
            raise BrainError(f"无法连接模型服务 {self.cfg.base_url}：{exc.reason}") from exc
        try:
            obj = json.loads(body)
        except json.JSONDecodeError as exc:
            raise BrainError(f"模型服务返回非 JSON：{body[:200]}") from exc
        try:
            return (obj["choices"][0]["message"].get("content") or "").strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise BrainError(f"模型响应结构异常：{body[:200]}") from exc

    async def _openai_chat(self, messages: list[dict], response_format: dict | None) -> str:
        try:
            from openai import AsyncOpenAI  # 延迟导入，urllib 路径无需依赖
        except ImportError as exc:  # pragma: no cover
            raise BrainError("transport=openai 需要安装 openai 包") from exc
        if self._client is None:
            self._client = AsyncOpenAI(api_key=self.cfg.api_key, base_url=self.cfg.base_url)
        kwargs: dict = {
            "model": self.cfg.model,
            "messages": messages,
            "temperature": 0.8,
        }
        if response_format:
            kwargs["response_format"] = response_format
        resp = await self._client.chat.completions.create(**kwargs)
        return (resp.choices[0].message.content or "").strip()

    async def _call_llm(self, messages: list[dict]) -> str:
        self._ensure_key()
        fmt = {"type": "json_object"}
        try:
            if self.cfg.transport == "openai":
                return await self._openai_chat(messages, fmt)
            return await asyncio.to_thread(self._urllib_chat, messages, fmt)
        except BrainError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转 BrainError 由上层返回 500
            raise BrainError(f"调用模型失败：{exc}") from exc

    # ---- Prompt 组装 ----
    async def _build_messages(self, text: str, watch_screen: bool) -> list[dict]:
        memories = await asyncio.to_thread(self.memory.load_memories, 15) if self.memory else []
        if memories:
            lines = "\n".join(f"- {m.fact}（{m.category}）" for m in memories)
            memory_block = f"\n你记得主人的这些信息：\n{lines}\n"
        else:
            memory_block = "\n"
        system = SYSTEM_PROMPT_TEMPLATE.format(long_term_memory=memory_block)

        messages: list[dict] = [{"role": "system", "content": system}]

        history = await asyncio.to_thread(self.memory.load_recent, self.cfg.max_history_turns)
        for msg in history:
            messages.append({"role": msg.role, "content": msg.content})

        if watch_screen:
            image_uri = await self.vision.capture()
            content: list[dict] = [{"type": "text", "text": text or "看看我的屏幕，说点什么吧。"}]
            if image_uri:
                # 铁律 5：图片仅在 user 角色 content 列表中
                content.append({"type": "image_url", "image_url": {"url": image_uri}})
            messages.append({"role": "user", "content": content})
        else:
            messages.append({"role": "user", "content": text})

        return messages

    # ---- 解析 ----
    @staticmethod
    def _parse_reply(raw: str) -> BrainReply:
        text = (raw or "").strip()
        # 去除模型可能包裹的 Markdown 代码围栏
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
            text = text.strip().strip("`").strip()

        data = None
        for candidate in (text, _extract_json_object(text)):
            if not candidate:
                continue
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                data = parsed
                break

        if isinstance(data, dict) and str(data.get("reply") or "").strip():
            mood = str(data.get("mood") or "neutral")
            motion = str(data.get("motion") or "idle")
            raw_reply = str(data.get("reply") or "").strip()
            reply = _clean_reply(raw_reply) or raw_reply
            memory_note = data.get("memory_note")
            if memory_note in (None, "", "null"):
                memory_note = None
            return BrainReply(
                mood=mood if mood in VALID_MOODS else "neutral",
                motion=motion if motion in VALID_MOTIONS else "idle",
                reply=reply,
                memory_note=str(memory_note) if memory_note else None,
            )

        # 回退：模型未遵守 JSON 契约，直接把原文当作台词，保证对话不中断
        fallback = text.strip().strip('"').strip()
        fallback = _clean_reply(fallback) or fallback
        if not fallback:
            raise BrainError("模型返回为空")
        return BrainReply(mood="neutral", motion="idle", reply=fallback, memory_note=None)

    async def chat(
        self,
        text: str,
        watch_screen: bool = False,
        source: Literal["text", "tap", "voice"] = "text",
    ) -> BrainReply:
        messages = await self._build_messages(text, watch_screen)
        raw = await self._call_llm(messages)
        reply = self._parse_reply(raw)

        # 落库（后台线程，避免阻塞）
        await asyncio.to_thread(self.memory.add_message, "user", text or "[看屏]", None)
        await asyncio.to_thread(self.memory.add_message, "assistant", reply.reply, reply.mood)
        if reply.memory_note:
            await asyncio.to_thread(self.memory.save_memory_note, reply.memory_note)
        return reply
