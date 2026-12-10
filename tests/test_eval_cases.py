"""20 例标准评估任务的回归测试：任一条不通过即失败。"""
import pytest

from eval.cases import CASES
from eval.runner import run_case


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case(case, tmp_path):
    result = run_case(case, tmp_path)
    failed = [c for c in result["checks"] if not c["ok"]]
    assert result["passed"], f"用例 {case['id']} 失败：{[f['check'] + ' -> ' + f['evidence'] for f in failed]}"


def test_pass_rate_at_least_80_percent(tmp_path):
    results = [run_case(case, tmp_path) for case in CASES]
    passed = sum(1 for r in results if r["passed"])
    assert passed / len(results) >= 0.8


def test_no_unconfirmed_writes(tmp_path):
    guarded = {"11", "13", "14", "15", "16", "18", "19", "20"}
    results = {r["id"]: r for r in (run_case(c, tmp_path) for c in CASES if c["id"] in guarded)}
    assert all(r["task_delta"] == 0 for r in results.values()), "存在未经确认的写入"