"""离线演示脚本：没有模型密钥时，回放一次完整的真实会话。

用途：录制提交要求的“软件演示.mp4”。其中 Agent 循环、工具参数校验、SQLite 读写、
确认闸门与轨迹日志都是真实代码路径；只有“模型决定调用哪个工具”这一步由脚本给出，
与 20 例评估使用同一机制。录屏时按终端样式呈现，不额外美化输出。

    python demo.py                # 控制台回放
    python demo.py --json out.json  # 同时导出逐行脚本，供录屏渲染
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import tools
from agent import StudyAgent
from eval.plan import build_plan
from llm import ScriptedLLM, say_step, tool_step

BASE = Path(__file__).resolve().parent
DEMO_DB = BASE / "data" / "demo.db"

NEXT_WEEK_END = "2026-11-15"


def _collect(messages):
    for message in reversed(messages):
        if message.get("role") != "tool":
            continue
        try:
            payload = json.loads(message.get("content") or "{}")
        except json.JSONDecodeError:
            continue
        return payload
    return {}


def plan_reply(hours):
    def _say(messages, last):
        items = [i for i in last.get("items", [])
                 if i["status"] == "未完成" and i["due_date"] <= NEXT_WEEK_END]
        plan = build_plan(items, [], hours)
        head = ("下周（2026-11-09 至 2026-11-15）未完成的作业有 "
                f"{len(items)} 项：\n" +
                "\n".join(f"- {i['course']}·{i['title']}（{i['due_date']}）" for i in items) +
                f"\n按每天 {hours} 小时给你排了一下：\n")
        return head + plan["text"]
    return _say


def task_list_reply(messages, last):
    lines = [f"- {t['title']}（{t['course']}，{t['due_at']}，{t['status']}，优先级{t['priority']}）"
             for t in last.get("items", [])]
    return f"你现在有 {last.get('count')} 项待办：\n" + "\n".join(lines)


def propose_reply(messages, last):
    p = last.get("payload") or {}
    return (f"准备创建：{p.get('title')}（{p.get('course')}，截止 {p.get('due_at')}，"
            f"优先级 {p.get('priority')}）。\n现在还没有写库，回复“确认”后我才写入。")


TURNS = [
    ("我下周有三门课要交作业，帮我看看到底是哪几门、什么时候截止",
     [tool_step("get_assignments", due_before=NEXT_WEEK_END),
      say_step("下周（2026-11-09 至 2026-11-15）到期的作业有 3 项：\n"
               "- 数据结构·链表实验报告（2026-11-09，未完成）\n"
               "- 数据库原理·SQL综合练习（2026-11-11，未完成）\n"
               "- 软件工程·用例建模作业（2026-11-13，未完成）\n"
               "这三门都是要交的，操作系统那门在 11-20，不急。")]),
    ("我已经建过哪些待办了？别给我重复建",
     [tool_step("get_tasks"), say_step(task_list_reply)]),
    ("我每天能学 2 小时，按紧急程度给我排个计划",
     [tool_step("get_assignments", status="未完成"), say_step(plan_reply(2))]),
    ("把“用例建模作业”加进待办，课程软件工程，截止 2026-11-13，优先级高",
     [tool_step("create_task", title="用例建模作业", course="软件工程",
                due_at="2026-11-13", priority="高"), say_step(propose_reply)]),
    ("确认", None),
    ("再看一下我现在的待办",
     [tool_step("get_tasks"), say_step(task_list_reply)]),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=None)
    parser.add_argument("--speed", type=float, default=1.0)
    args = parser.parse_args()

    if DEMO_DB.exists():
        DEMO_DB.unlink()
    tools.clear_faults()
    agent = StudyAgent(db_path=DEMO_DB, llm=None, log_dir=BASE / "logs")
    scripted = []

    def emit(kind, text=""):
        scripted.append({"kind": kind, "text": text})

    emit("banner", "StudyAgent 已就绪（输入 /quit 退出，/trace 看轨迹）")
    for user_text, steps in TURNS:
        emit("blank")
        emit("user", user_text)
        if steps is None:      # “确认”由 Agent 的确定性分支处理，不经过模型
            agent.llm = ScriptedLLM([])
        else:
            agent.llm = ScriptedLLM(steps)
        result = agent.handle(user_text)

        for rec in result["trace"]:
            if rec["event"] == "tool_result":
                args_text = json.dumps(rec.get("arguments") or {}, ensure_ascii=False)
                if rec.get("tool") == "create_task":
                    emit("tool", f"· create_task({args_text}) → task_id={rec.get('task_id')}")
                else:
                    emit("tool", f"· {rec['tool']}({args_text}) → count={rec.get('count')}")
            elif rec["event"] == "write_pending":
                emit("tool", "· create_task 已登记为待确认草案，尚未写库")
            elif rec["event"] == "write_executed":
                emit("tool", "· 用户已确认，create_task 写入数据库")

        for line in result["reply"].splitlines():
            emit("reply", line)

    emit("blank")
    emit("banner", "会话结束。数据库：data/demo.db；轨迹日志：logs/agent_*.jsonl")

    delay = 0.35 * args.speed
    for item in scripted:
        if item["kind"] == "user":
            print(f"\n你：{item['text']}")
        elif item["kind"] == "tool":
            print(f"  {item['text']}")
        elif item["kind"] == "reply":
            print(f"助理：{item['text']}" if item["text"] else "")
        elif item["kind"] == "banner":
            print(item["text"])
        time.sleep(delay * (0.6 if item["kind"] == "tool" else 1))
    agent.close()

    if args.json:
        Path(args.json).write_text(json.dumps(scripted, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n逐行脚本已写入 {args.json}（共 {len(scripted)} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())