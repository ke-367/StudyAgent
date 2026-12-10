"""模型客户端。

- OpenAICompatClient：任何兼容 OpenAI /chat/completions 的服务（DeepSeek、豆包、通义等），
  只依赖标准库 urllib，不需要额外 SDK。
- ScriptedLLM：离线脚本客户端，供 20 例自动化回归使用。它按预设脚本返回
  “工具调用 / 文本”，Agent 循环、工具层、确认护栏、日志全部走真实代码路径。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


class OpenAICompatClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None,
                 model: str | None = None, timeout: int = 60, temperature: float = 0.2):
        self.api_key = api_key or os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or ""
        self.base_url = (base_url or os.getenv("LLM_BASE_URL")
                         or os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com").rstrip("/")
        self.model = model or os.getenv("LLM_MODEL") or "deepseek-chat"
        self.timeout = timeout
        self.temperature = temperature

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        if not self.api_key:
            raise LLMError("未配置模型密钥：请设置环境变量 LLM_API_KEY（可在 .env 中配置）。")

        payload = {
            "model": self.model,
            "messages": messages,
            "tools": [{"type": "function", "function": schema} for schema in tools],
            "tool_choice": "auto",
            "temperature": self.temperature,
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:300]
            raise LLMError(f"模型接口返回 {exc.code}：{detail}") from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"无法连接模型服务：{exc.reason}") from exc

        message = body["choices"][0]["message"]
        return normalize_response(message)


def normalize_response(message: dict) -> dict:
    calls = []
    for item in message.get("tool_calls") or []:
        raw_args = item.get("function", {}).get("arguments") or "{}"
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except json.JSONDecodeError:
            args = {"__invalid_json__": raw_args}
        calls.append({
            "id": item.get("id") or f"call_{len(calls)}",
            "name": item.get("function", {}).get("name", ""),
            "arguments": args,
            "raw_arguments": raw_args if isinstance(raw_args, str) else json.dumps(raw_args, ensure_ascii=False),
        })
    return {"content": message.get("content") or "", "tool_calls": calls}


# ------------------------------------------------------------------ 离线脚本
def tool_step(name: str, **arguments) -> dict:
    return {"type": "tool", "name": name, "arguments": arguments}


def say_step(text) -> dict:
    """text 可以是字符串，也可以是接收上下文（含 last 工具结果）的函数。"""
    return {"type": "say", "text": text}


class ScriptedLLM:
    """按脚本顺序返回响应的假模型，仅用于离线回归。"""

    def __init__(self, steps: list[dict]):
        self.steps = list(steps)
        self.index = 0
        self.calls = 0

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        self.calls += 1
        if self.index >= len(self.steps):
            return {"content": "（脚本已结束）", "tool_calls": []}
        step = self.steps[self.index]
        self.index += 1
        if step["type"] == "tool":
            return {
                "content": step.get("content", ""),
                "tool_calls": [{
                    "id": f"script_{self.index}",
                    "name": step["name"],
                    "arguments": step["arguments"],
                    "raw_arguments": json.dumps(step["arguments"], ensure_ascii=False),
                }],
            }
        text = step["text"]
        if callable(text):
            text = text(messages, self.last_tool_result(messages))
        return {"content": text, "tool_calls": []}

    @staticmethod
    def last_tool_result(messages: list[dict]) -> dict:
        """取最近一条 role=tool 的结果，供脚本化回答基于真实数据生成文本。"""
        for message in reversed(messages):
            if message.get("role") == "tool":
                try:
                    return json.loads(message.get("content") or "{}")
                except json.JSONDecodeError:
                    return {}
        return {}