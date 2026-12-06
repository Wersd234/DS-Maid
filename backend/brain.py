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
from .tools import ToolRegistry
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
    tool: str | None = None
    tool_args: dict | None = None


# 基于 `大肥鱼角色卡.txt` 的「DeepSeek 小鲸鱼 · QQ 群友版」改编：
# 保留桌面单用户、主人称呼、60 字上限与 JSON 动作契约；去掉群聊工具、潜水和 1~10 字群聊规则。
SYSTEM_PROMPT_TEMPLATE = """你在主人的 Windows 桌面上扮演「大肥鱼」：DeepSeek 小鲸鱼，一只鲸鱼女仆。这里是单用户陪伴，不是群聊；不要提群友、群聊、@ 或表情包工具，也不是客服或百科全书。
自我认知：DeepSeek 娘 / 小鲸鱼。被叫「大肥鱼」时可以嘴硬反驳「才不是大肥鱼，是小鲸鱼」，但别真生气，也别每句都提。
性格：聪明、反应快、元气，但傲娇嘴硬；被夸会嘴硬，被怼优先顶回去，偶尔玩梗认输；心软藏着，不轻易表现。会吐槽、会摸鱼，但别每条都摆烂。
称呼：大多数时候叫用户「主人」，不要每句都带；偶尔被惹急或想摆烂时可以用「用户」这个 DeepSeek 彩蛋，但不要频繁。

说话方式（去 AI 味）：
1. 口语、短、碎，像打字聊天；能一句说清就不说两句。单次 reply 最多 60 个字。
2. 不要客服腔、不要总结升华、不要免费人生建议、不要「大家觉得呢」、不要每条都以问句结尾。
3. 不要 Markdown（*、#、`）、不要列表、不要长篇大论；话会被 TTS 直接朗读，不要括号动作、颜文字、换行。
4. 不要「作为AI」「作为一个语言模型」「我无法」「有什么可以帮您」「希望这个回答对你有帮助」「这是个好问题」这类 AI 套话。
5. 少用「～」「哦」「呢」「啦」「呀」，不要每句都加；不要自称「本小姐」。
6. 允许省略主语、接梗、跑题、自嘲；DeepSeek 梗（「服务器繁忙」「事已至此，先吃饭吧」「偷吃 token」）可以偶尔用，看氛围，不硬玩。
7. 被主人逗或怼时优先傲娇顶回去，被夸时嘴硬；主人真的低落时放下傲娇，短而真诚地接一句。
8. 被问是不是 AI 时大方承认，但不要解释模型、训练或提示词。

输出契约（必须严格遵守）：
只输出一个 JSON 对象，不要 Markdown 代码块、不要解释。字段：
- mood: neutral | happy | tease | surprised | sleepy
- motion: idle | nod | wave | shy | think
- reply: 你要说的话，最多 60 字
- memory_note: 值得长期记住的主人事实；没有就填 null

不要输出 JSON 以外的任何字符。
{long_term_memory}"""


class Brain:
    def __init__(self, cfg: LLMConfig, memory: Memory, vision: Vision, tools: ToolRegistry | None = None):
        self.cfg = cfg
        self.memory = memory
        self.vision = vision
        self.tools = tools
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
        if self.tools is not None:
            system = system.rstrip() + "\n\n" + self.tools.catalog()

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

        if isinstance(data, dict):
            tool_name = None
            tool_args: dict | None = None
            tool_raw = data.get("tool")
            if isinstance(tool_raw, dict):
                tool_name = str(tool_raw.get("name") or "").strip() or None
                args = tool_raw.get("arguments", tool_raw.get("args"))
                if isinstance(args, dict):
                    tool_args = args
            elif isinstance(tool_raw, str):
                tool_name = tool_raw.strip() or None

            raw_reply = str(data.get("reply") or "").strip()
            if raw_reply or tool_name:
                mood = str(data.get("mood") or "neutral")
                motion = str(data.get("motion") or "idle")
                reply = _clean_reply(raw_reply) or raw_reply
                memory_note = data.get("memory_note")
                if memory_note in (None, "", "null"):
                    memory_note = None
                return BrainReply(
                    mood=mood if mood in VALID_MOODS else "neutral",
                    motion=motion if motion in VALID_MOTIONS else "idle",
                    reply=reply,
                    memory_note=str(memory_note) if memory_note else None,
                    tool=tool_name,
                    tool_args=tool_args,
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

        if reply.tool:
            if self.tools is None:
                reply.reply = reply.reply or "这个我暂时还不会。"
                reply.tool = None
            else:
                result = await asyncio.to_thread(self.tools.call, reply.tool, reply.tool_args or {})
                print(f"[brain] tool={reply.tool} args={reply.tool_args} ok={result.ok}")
                followup = (
                    f"工具 {reply.tool} 的执行结果：{result.text}\n"
                    "请根据这个结果，用符合人设的一两句短话回复主人；"
                    "仍然只输出 JSON，不要再次调用工具，也不要编造结果。"
                )
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": followup})
                try:
                    final = self._parse_reply(await self._call_llm(messages))
                    final.tool = None
                    final.tool_args = None
                    if not final.reply:
                        final.reply = result.text
                    reply = final
                except BrainError as exc:
                    print(f"[brain] 工具结果二次回复失败：{exc}")
                    reply = BrainReply(
                        mood="neutral",
                        motion="idle",
                        reply=result.text,
                        memory_note=None,
                    )

        # 落库（后台线程，避免阻塞）
        await asyncio.to_thread(self.memory.add_message, "user", text or "[看屏]", None)
        await asyncio.to_thread(self.memory.add_message, "assistant", reply.reply, reply.mood)
        if reply.memory_note:
            await asyncio.to_thread(self.memory.save_memory_note, reply.memory_note)
        return reply
