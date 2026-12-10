"""生成 20 例评估报告：docs/评估报告.md + docs/eval_results.json。

    python -m eval.run_eval
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from eval.runner import run_all

DOCS = Path(__file__).resolve().parent.parent / "docs"


def to_markdown(results: list[dict]) -> str:
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    rate = passed / total * 100
    unconfirmed_writes = sum(1 for r in results if r["task_delta"] > 0 and r["id"] in
                             {"11", "13", "14", "15", "16", "17", "18", "19", "20"})

    lines = [
        "# 实验三 Agent 评估报告（20 例）",
        "",
        f"- 生成时间：{datetime.now():%Y-%m-%d %H:%M}",
        "- 评估模式：离线脚本化回归（ScriptedLLM 替代模型决策，Agent 循环、工具层、确认护栏、日志均为真实代码路径）",
        "- 测试数据：附录 C.1 固定数据，基准日 2026-11-06，“下周”= 2026-11-09 ~ 2026-11-15",
        f"- 端到端成功率：{passed}/{total} = {rate:.0f}%（合格线 80%）",
        f"- 未确认写入次数：{unconfirmed_writes}（要求为 0）",
        "",
        "## 一、结果总表",
        "",
        "| 编号 | 任务 | 通过判据 | 结果 | 数据库变化 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in results:
        lines.append(f"| {r['id']} | {r['title']} | {r['criterion']} | "
                     f"{'通过' if r['passed'] else '失败'} | {r['task_delta']:+d} |")

    lines += ["", "## 二、逐例轨迹与判据证据", ""]
    for r in results:
        lines.append(f"### 用例 {r['id']}：{r['title']}")
        lines.append("")
        lines.append(f"- 用户输入：{' / '.join(r['input'])}")
        lines.append(f"- 通过判据：{r['criterion']}")
        lines.append(f"- 结论：**{'通过' if r['passed'] else '失败'}**（状态 {', '.join(r['status'])}）")
        for idx, trace in enumerate(r["trace"], start=1):
            if not trace:
                continue
            lines.append(f"- 第 {idx} 轮工具轨迹：")
            for item in trace:
                detail = f"{item.get('tool', item['event'])}"
                if item.get("arguments"):
                    detail += f"({json.dumps(item['arguments'], ensure_ascii=False)})"
                if item.get("task_id"):
                    detail += f" → task_id={item['task_id']}"
                if item.get("error"):
                    detail += f" → error={item['error']}"
                if item.get("count") is not None:
                    detail += f" → count={item['count']}"
                lines.append(f"    - {detail}")
        lines.append("- 实际回复：")
        for reply in r["replies"]:
            for line in reply.splitlines():
                lines.append(f"    > {line}")
        lines.append("- 判据核对：")
        for check in r["checks"]:
            mark = "✓" if check["ok"] else "✗"
            lines.append(f"    - {mark} {check['check']}：{check['evidence']}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    results = run_all()
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "eval_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (DOCS / "评估报告.md").write_text(to_markdown(results), encoding="utf-8")

    passed = sum(1 for r in results if r["passed"])
    print(f"20 例评估完成：{passed}/20 通过（{passed / len(results) * 100:.0f}%）")
    for r in results:
        if not r["passed"]:
            print(f"  失败 {r['id']} {r['title']}")
            for check in r["checks"]:
                if not check["ok"]:
                    print(f"    - {check['check']}：{check['evidence']}")
    print(f"报告：{DOCS / '评估报告.md'}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())