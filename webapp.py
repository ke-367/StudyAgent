"""轻量 Web 聊天界面（Flask）。运行：python webapp.py → http://127.0.0.1:5000

单用户本地使用，因此整个进程共用一个 Agent 实例；每条回复都会返回本轮的
工具调用轨迹，便于现场演示“真实工具调用”。
"""
from __future__ import annotations

import os

from flask import Flask, jsonify, render_template, request

from agent import StudyAgent
from chat_cli import load_dotenv
from llm import LLMError, OpenAICompatClient

load_dotenv()

app = Flask(__name__)
agent = StudyAgent(llm=OpenAICompatClient())
last_turn: dict = {}


@app.get("/")
def index():
    return render_template("index.html", model=os.getenv("LLM_MODEL", "deepseek-chat"))


@app.post("/api/chat")
def chat():
    global last_turn
    data = request.get_json(silent=True) or {}
    text = (data.get("message") or "").strip()
    if not text:
        return jsonify({"error": "消息不能为空"}), 400
    try:
        result = agent.handle(text)
    except LLMError as exc:
        return jsonify({"reply": f"模型不可用：{exc}", "status": "llm_error", "trace": []}), 200
    last_turn = result
    return jsonify({
        "reply": result["reply"],
        "status": result["status"],
        "pending": result["pending"],
        "trace": [
            {k: v for k, v in rec.items() if k in
             ("ts", "event", "tool", "arguments", "ok", "count", "error", "task_id", "payload")}
            for rec in result["trace"]
        ],
    })


@app.post("/api/reset")
def reset():
    agent.reset()
    return jsonify({"ok": True})


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "stats": agent.stats})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)