"""命令行聊天入口。

    python chat_cli.py                 # 对话（需要 LLM_API_KEY）
    python chat_cli.py --db data/test.db
    python chat_cli.py --show-trace    # 每轮额外打印工具轨迹

对话内命令：/trace 查看上一轮工具轨迹，/reset 清空上下文，/quit 退出。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from agent import StudyAgent
from llm import LLMError, OpenAICompatClient


def load_dotenv() -> None:
    """极简 .env 读取，避免为一个变量引入第三方依赖。"""
    env_file = Path(__file__).resolve().parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> int:
    parser = argparse.ArgumentParser(description="StudyAgent 命令行对话")
    parser.add_argument("--db", default=None, help="数据库文件路径，默认 data/study.db")
    parser.add_argument("--show-trace", action="store_true", help="打印工具调用轨迹")
    args = parser.parse_args()

    load_dotenv()
    agent = StudyAgent(db_path=args.db, llm=OpenAICompatClient())
    print("StudyAgent 已就绪（输入 /quit 退出，/trace 看轨迹，/reset 清空上下文）")
    last = None
    while True:
        try:
            text = input("\n你：").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            continue
        if text in ("/quit", "/exit"):
            break
        if text == "/reset":
            agent.reset()
            print("已清空对话上下文")
            continue
        if text == "/trace":
            if last:
                for rec in last["trace"]:
                    print(json.dumps(rec, ensure_ascii=False))
            continue
        try:
            last = agent.handle(text)
        except LLMError as exc:
            print(f"助理：（模型不可用）{exc}")
            continue
        print(f"助理：{last['reply']}")
        if args.show_trace:
            for rec in last["trace"]:
                if rec["event"] in ("tool_result", "write_pending", "write_executed", "write_blocked"):
                    print("  · " + json.dumps(rec, ensure_ascii=False))
    agent.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())