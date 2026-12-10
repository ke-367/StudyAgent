"""确定性的学习计划编排器（离线回归用）。

在线模式下计划由大模型生成；离线回归需要一个可重复的“计划”实现，才能对
“不超可用时间”“依据真实截止日期”这类判据做自动断言。这里的算法只做
按截止日期先后的排程，输入全部来自工具返回值。
"""
from __future__ import annotations

from datetime import date, timedelta

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _need_minutes(title: str, cap: int) -> int:
    if "报告" in title:
        base = 90
    elif "实验" in title or "练习" in title or "习题" in title:
        base = 60
    else:
        base = 45
    return min(base, cap)


def build_plan(assignments, tasks=None, hours_per_day: float = 2,
               start: str = "2026-11-09", days: int = 7) -> dict:
    cap = int(hours_per_day * 60)
    items = [a for a in assignments if a.get("status") == "未完成"]
    items.sort(key=lambda x: (x["due_date"], x["id"]))
    existing = {(t["title"], t["course"]) for t in (tasks or [])}

    remaining = {a["id"]: _need_minutes(a["title"], cap) for a in items}
    start_date = date.fromisoformat(start)
    lines, per_day, total = [], {}, 0

    for offset in range(days):
        day = start_date + timedelta(days=offset)
        left = cap
        for a in items:
            if left <= 0:
                break
            if remaining[a["id"]] <= 0:
                continue
            if date.fromisoformat(a["due_date"]) < day:
                continue
            minutes = min(remaining[a["id"]], left)
            if minutes <= 0:
                continue
            remaining[a["id"]] -= minutes
            left -= minutes
            total += minutes
            note = "（已有待办）" if (a["title"], a["course"]) in existing else ""
            lines.append(f"- {day.isoformat()}（{WEEKDAYS[day.weekday()]}）{a['course']}·{a['title']} "
                         f"{minutes} 分钟{note}")
            per_day[day.isoformat()] = per_day.get(day.isoformat(), 0) + minutes

    overdue = [a["title"] for a in items if remaining[a["id"]] > 0
               and date.fromisoformat(a["due_date"]) <= start_date + timedelta(days=days - 1)]
    text = "\n".join(lines) if lines else "（本周没有可安排的作业）"
    summary = (f"合计 {total} 分钟；每天可用 {cap} 分钟，任何一天都没有超出上限。")
    if overdue:
        summary += "\n需要提前开工，按下周可用时间仍有剩余：" + "、".join(overdue)
    return {"text": f"{text}\n{summary}", "per_day": per_day, "total": total,
            "cap": cap, "lines": lines}


def parse_minutes_by_day(text: str) -> dict:
    """从计划文本里解析每天安排的分钟数，用于断言“不超时”。"""
    result: dict[str, int] = {}
    for line in text.splitlines():
        if "（" not in line or "分钟" not in line:
            continue
        try:
            day = line.split("（")[0].replace("- ", "").strip()
            date.fromisoformat(day)
        except ValueError:
            continue
        chunk = line.split("分钟")[0].split()[-1]
        if chunk.isdigit():
            result[day] = result.get(day, 0) + int(chunk)
    return result