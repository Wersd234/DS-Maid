"""本地工具：时间、系统音量、待办。

工具由 Brain 在模型输出 `tool` 字段后执行，只允许这里注册的固定工具；
所有参数都做类型/范围校验，不执行任意命令。
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any, Callable

from .memory import Memory


@dataclass
class ToolResult:
    ok: bool
    text: str
    data: dict[str, Any] | None = None


class ToolRegistry:
    def __init__(self, memory: Memory):
        self.memory = memory
        self._handlers: dict[str, Callable[[dict], ToolResult]] = {
            "get_time": self._get_time,
            "get_volume": self._get_volume,
            "set_volume": self._set_volume,
            "todo_add": self._todo_add,
            "todo_list": self._todo_list,
            "todo_done": self._todo_done,
        }

    def catalog(self) -> str:
        return (
            "可用本地工具（仅在主人明确要求时调用，不要为了聊天硬调）：\n"
            "- get_time：查询当前日期/时间，arguments 为空对象\n"
            "- get_volume：查询系统音量，arguments 为空对象\n"
            "- set_volume：设置系统音量，arguments 为 {\"percent\": 0 到 100 的整数}\n"
            "- todo_add：添加待办，arguments 为 {\"text\": \"待办内容\"}\n"
            "- todo_list：列出未完成待办，arguments 为空对象\n"
            "- todo_done：完成一条待办，arguments 为 {\"id\": 待办编号}\n"
            "调用工具时在 JSON 里增加字段 \"tool\": {\"name\": \"工具名\", \"arguments\": {...}}，"
            "此时 reply 可以为空字符串。工具执行完后会再给你一次组织回复的机会，不要重复调用。"
        )

    def call(self, name: str, arguments: dict | None = None) -> ToolResult:
        handler = self._handlers.get(str(name or "").strip())
        if handler is None:
            return ToolResult(False, f"没有这个工具：{name}")
        args = arguments if isinstance(arguments, dict) else {}
        try:
            return handler(args)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(False, f"工具执行失败：{exc}")

    # ---- 时间 ----
    @staticmethod
    def _get_time(_args: dict) -> ToolResult:
        now = datetime.datetime.now()
        week = "一二三四五六日"[now.weekday()]
        return ToolResult(True, f"现在是 {now:%Y年%m月%d日} 星期{week} {now:%H:%M}。")

    # ---- 音量 ----
    @staticmethod
    def _with_volume():
        """在当前线程初始化 COM，返回 (endpoint, comtypes 模块)。"""
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        try:
            devices = AudioUtilities.GetSpeakers()
            return devices.EndpointVolume, comtypes
        except Exception:
            comtypes.CoUninitialize()
            raise

    def _get_volume(self, _args: dict) -> ToolResult:
        endpoint, comtypes = self._with_volume()
        try:
            percent = round(endpoint.GetMasterVolumeLevelScalar() * 100)
            return ToolResult(True, f"当前系统音量是 {percent}%。")
        finally:
            comtypes.CoUninitialize()

    def _set_volume(self, args: dict) -> ToolResult:
        raw = args.get("percent", args.get("value"))
        try:
            percent = int(round(float(raw)))
        except (TypeError, ValueError):
            return ToolResult(False, "音量参数必须是 0 到 100 的数字。")
        percent = max(0, min(100, percent))
        endpoint, comtypes = self._with_volume()
        try:
            endpoint.SetMasterVolumeLevelScalar(percent / 100.0, None)
            return ToolResult(True, f"音量已调到 {percent}%。")
        finally:
            comtypes.CoUninitialize()

    # ---- 待办 ----
    def _todo_add(self, args: dict) -> ToolResult:
        text = str(args.get("text") or "").strip()
        if not text:
            return ToolResult(False, "待办内容不能为空。")
        todo_id = self.memory.add_todo(text)
        return ToolResult(True, f"已记下待办 #{todo_id}：{text}", {"id": todo_id})

    def _todo_list(self, _args: dict) -> ToolResult:
        todos = self.memory.list_todos(include_done=False)
        if not todos:
            return ToolResult(True, "现在没有未完成的待办。")
        lines = [f"#{t['id']} {t['text']}" for t in todos[:20]]
        suffix = "" if len(todos) <= 20 else f"\n…还有 {len(todos) - 20} 条"
        return ToolResult(True, "未完成待办：\n" + "\n".join(lines) + suffix, {"todos": todos})

    def _todo_done(self, args: dict) -> ToolResult:
        try:
            todo_id = int(args.get("id"))
        except (TypeError, ValueError):
            return ToolResult(False, "待办编号必须是整数。")
        if not self.memory.complete_todo(todo_id):
            return ToolResult(False, f"没有找到未完成的待办 #{todo_id}。")
        return ToolResult(True, f"待办 #{todo_id} 已完成。", {"id": todo_id})
