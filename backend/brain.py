"""AI 大脑：AsyncOpenAI(DeepSeek) 对话、结构化 JSON 契约、看屏多模态注入。

铁律：
- 视觉图片 Base64 只能放在 user 角色消息的 content 列表中（严禁 system/assistant）。
- 使用 AsyncOpenAI，避免阻塞事件循环。
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Literal

from openai import AsyncOpenAI

from .config import LLMConfig
from .memory import Memory
from .vision import Vision

VALID_MOODS = {"neutral", "happy", "tease", "surprised", "sleepy"}
VALID_MOTIONS = {"idle", "nod", "wave", "shy", "think"}


class BrainError(RuntimeError):
    """大脑调用失败（缺 Key、网络、解析等）。"""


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
{long_term_memory}"""


class Brain:
    def __init__(self, cfg: LLMConfig, memory: Memory, vision: Vision):
        self.cfg = cfg
        self.memory = memory
        self.vision = vision
        self._client: AsyncOpenAI | None = None

    def _ensure_client(self) -> AsyncOpenAI:
        if not self.cfg.api_key:
            raise BrainError(
                f"未配置 DeepSeek API Key：请设置环境变量 {self.cfg.api_key_env} 后重试。"
            )
        if self._client is None:
            self._client = AsyncOpenAI(api_key=self.cfg.api_key, base_url=self.cfg.base_url)
        return self._client

    async def _build_messages(self, text: str, watch_screen: bool) -> list[dict]:
        memories = await asyncio.to_thread(
            self.memory.load_memories, 15
        ) if self.memory else []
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

    @staticmethod
    def _parse_reply(raw: str) -> BrainReply:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise BrainError(f"DeepSeek 返回非合法 JSON：{raw[:200]}") from exc
        mood = str(data.get("mood") or "neutral")
        motion = str(data.get("motion") or "idle")
        reply = str(data.get("reply") or "").strip()
        if not reply:
            raise BrainError("DeepSeek 返回的 reply 为空")
        memory_note = data.get("memory_note")
        if memory_note in (None, "", "null"):
            memory_note = None
        return BrainReply(
            mood=mood if mood in VALID_MOODS else "neutral",
            motion=motion if motion in VALID_MOTIONS else "idle",
            reply=reply,
            memory_note=str(memory_note) if memory_note else None,
        )

    async def chat(
        self,
        text: str,
        watch_screen: bool = False,
        source: Literal["text", "tap", "voice"] = "text",
    ) -> BrainReply:
        client = self._ensure_client()
        messages = await self._build_messages(text, watch_screen)

        try:
            resp = await client.chat.completions.create(
                model=self.cfg.model,
                messages=messages,  # type: ignore[arg-type]
                response_format={"type": "json_object"},
                temperature=0.8,
            )
            raw = (resp.choices[0].message.content or "").strip()
        except BrainError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转 BrainError 由上层返回 500
            raise BrainError(f"调用 DeepSeek 失败：{exc}") from exc

        reply = self._parse_reply(raw)

        # 落库（后台线程，避免阻塞）
        await asyncio.to_thread(self.memory.add_message, "user", text or "[看屏]", None)
        await asyncio.to_thread(
            self.memory.add_message, "assistant", reply.reply, reply.mood
        )
        if reply.memory_note:
            await asyncio.to_thread(self.memory.save_memory_note, reply.memory_note)
        return reply
