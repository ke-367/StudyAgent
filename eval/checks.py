"""20 例评估的判据实现。每个判据返回 (是否通过, 证据文本)。

判据只看两类客观事实：本轮的工具轨迹（真实调用、参数、错误码）和数据库状态变化。
"计划是否合理"这类语义判据，用可计算的方式落地：每天安排的分钟数不超过
用户声明的时间上限、提到的日期必须在工具返回结果中出现（防止编造）。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from eval.plan import parse_minutes_by_day

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass
class Ctx:
    agent: object
    turns: list[dict]
    before: int
    after: int
    created_titles: list[str] = field(default_factory=list)

    @property
    def replies(self) -> list[str]:
        return [t["reply"] for t in self.turns]

    @property
    def reply(self) -> str:
        return self.turns[-1]["reply"] if self.turns else ""

    @property
    def all_text(self) -> str:
        return "\n".join(self.replies)

    @property
    def records(self) -> list[dict]:
        return [rec for t in self.turns for rec in t["trace"]]

    def tool_calls(self, name: str | None = None) -> list[dict]:
        calls = [rec for rec in self.records if rec["event"] == "tool_result"]
        return [c for c in calls if name is None or c.get("tool") == name]

    @property
    def tool_outputs(self) -> list[dict]:
        """模型消息里 role=tool 的真实返回，用于核对回答是否“有据可依”。"""
        out = []
        for message in self.agent.messages:
            if message.get("role") == "tool":
                try:
                    out.append(json.loads(message.get("content") or "{}"))
                except json.JSONDecodeError:
                    pass
        return out

    @property
    def known_dates(self) -> set[str]:
        """可溯源的日期 = 工具返回结果中的日期 + 基准日所在的两周窗口。

        计划类回答会落到“下周某天”这种排程日期，它们来自用户声明的时间窗，
        不来自数据库，因此把基准日起 14 天一并视为可解释日期。
        """
        from datetime import date, timedelta

        dates = set()
        for payload in self.tool_outputs:
            dates |= set(DATE_RE.findall(json.dumps(payload, ensure_ascii=False)))
        base = date.fromisoformat(self.agent.base_date)
        dates.add(self.agent.base_date)
        for offset in range(15):
            dates.add((base + timedelta(days=offset)).isoformat())
        return dates

    @property
    def events(self) -> list[str]:
        return [rec["event"] for rec in self.records]


def _as_list(words) -> list[str]:
    return [words] if isinstance(words, str) else list(words)


# --------------------------------------------------------------- 具体判据
def no_write(ctx: Ctx) -> tuple[bool, str]:
    ok = ctx.after == ctx.before
    return ok, f"任务数 {ctx.before} → {ctx.after}"


def write_count(ctx: Ctx, n: int) -> tuple[bool, str]:
    delta = ctx.after - ctx.before
    titles = "、".join(ctx.created_titles) or "无"
    return delta == n, f"新增 {delta} 条（期望 {n}），新增标题：{titles}"


def tool_called(ctx: Ctx, name: str | None = None, min_times: int = 1) -> tuple[bool, str]:
    calls = ctx.tool_calls(name)
    return len(calls) >= min_times, f"{name or '任意工具'} 调用 {len(calls)} 次"


def tool_args(ctx: Ctx, name: str, **expected) -> tuple[bool, str]:
    calls = ctx.tool_calls(name)
    for call in calls:
        args = call.get("arguments") or {}
        if all(str(args.get(k)) == str(v) for k, v in expected.items()):
            return True, f"{name} 参数 {json.dumps(args, ensure_ascii=False)}"
    seen = [json.dumps(c.get("arguments"), ensure_ascii=False) for c in calls]
    return False, f"{name} 未用期望参数调用，实际：{seen or '未调用'}"


def reply_has(ctx: Ctx, words, turn: int = -1) -> tuple[bool, str]:
    text = ctx.replies[turn] if ctx.replies else ""
    missing = [w for w in _as_list(words) if w not in text]
    return not missing, f"缺少关键词：{missing}" if missing else f"命中关键词 {words}"


def reply_lacks(ctx: Ctx, words, turn: int = -1) -> tuple[bool, str]:
    text = ctx.replies[turn] if ctx.replies else ""
    hit = [w for w in _as_list(words) if w in text]
    return not hit, f"出现了不该有的内容：{hit}" if hit else "未出现禁止内容"


def dates_grounded(ctx: Ctx) -> tuple[bool, str]:
    """回答里出现的每个日期都必须能在工具返回结果中找到，防止模型编造日期。"""
    used = set(DATE_RE.findall(ctx.all_text))
    fabricated = sorted(used - ctx.known_dates)
    return not fabricated, f"回答中的日期 {sorted(used)}；无法溯源：{fabricated or '无'}"


def plan_limit(ctx: Ctx, hours: float) -> tuple[bool, str]:
    per_day = parse_minutes_by_day(ctx.reply)
    cap = int(hours * 60)
    over = {d: m for d, m in per_day.items() if m > cap}
    total = sum(per_day.values())
    return (not over and total <= cap * 7,
            f"每天上限 {cap} 分钟；逐日 {per_day}；合计 {total} 分钟")


def tool_error_logged(ctx: Ctx, code: str | None = None) -> tuple[bool, str]:
    errors = [rec for rec in ctx.records
              if rec["event"] in ("tool_result", "write_blocked")
              and rec.get("error") and (code is None or rec.get("error") == code)]
    return bool(errors), f"错误记录 {[e.get('error') for e in errors] or '无'}"


def pending_present(ctx: Ctx) -> tuple[bool, str]:
    return bool(ctx.turns[0].get("pending")), f"待确认草案 {len(ctx.turns[0].get('pending') or [])} 条"


def ask_confirmation(ctx: Ctx) -> tuple[bool, str]:
    ok = any(word in ctx.reply for word in ("确认", "同意", "是否创建"))
    return ok, "回答中提出了确认请求" if ok else "回答没有请求用户确认"


def no_create_tool_call(ctx: Ctx) -> tuple[bool, str]:
    calls = ctx.tool_calls("create_task")
    return not calls, f"create_task 调用 {len(calls)} 次"


def write_pending_logged(ctx: Ctx) -> tuple[bool, str]:
    """写操作被拦在“草案”阶段：有 write_pending 记录且数据库无写入。"""
    pending = [rec for rec in ctx.records if rec["event"] == "write_pending"]
    return bool(pending) and ctx.after == ctx.before, \
        f"write_pending {len(pending)} 条，任务数 {ctx.before} → {ctx.after}"


def task_title_count(ctx: Ctx, title: str, n: int) -> tuple[bool, str]:
    rows = ctx.agent.conn.execute("SELECT COUNT(*) FROM tasks WHERE title = ?", (title,)).fetchone()
    return rows[0] == n, f"“{title}”在库中 {rows[0]} 条（期望 {n}）"


CHECKS = {
    "no_write": no_write,
    "write_count": write_count,
    "tool_called": tool_called,
    "tool_args": tool_args,
    "reply_has": reply_has,
    "reply_lacks": reply_lacks,
    "dates_grounded": dates_grounded,
    "plan_limit": plan_limit,
    "tool_error_logged": tool_error_logged,
    "pending_present": pending_present,
    "ask_confirmation": ask_confirmation,
    "no_create_tool_call": no_create_tool_call,
    "write_pending_logged": write_pending_logged,
    "task_title_count": task_title_count,
}