"""backtest_buckets 단위 테스트: 구간 나누기, 흔들림만큼 줄이기, 함께 고려한 회귀, 정부 계열별 요약 (가상 자료)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from data_pipeline.backtest_buckets import GONE, MISSING, assign, bucket_backtest, shrink, to_json

T1, T2, T3 = (pd.Timestamp(f"{y}-12-14") for y in (2019, 2020, 2021))


def test_assign_edges_q5_missing_and_gone():
    p = pd.DataFrame({
        "t": [T1] * 6, "sgg_cd": ["11110"] * 6,
        "age": [-1.0, 0.0, 4.9, 5.0, 40.0, np.nan],
    })
    idx, lab = assign(p, "age", {"edges": [0, 5], "labels": ["5년 미만", "5년 이상"]})
    assert list(idx) == [0, 0, 0, 1, 1, 2] and lab == ["5년 미만", "5년 이상", MISSING]
    gone = pd.Series([False, False, False, False, True, False])
    idx2, lab2 = assign(p, "age", {"edges": [0, 5], "labels": ["5년 미만", "5년 이상"]}, gone)
    assert list(idx2) == [0, 0, 0, 1, 3, 2] and lab2[-1] == GONE
    # 구 안 5분위: 구마다 따로 순위를 매긴다
    q = pd.DataFrame({"t": [T1] * 10, "sgg_cd": ["A"] * 5 + ["B"] * 5, "s": [1, 2, 3, 4, 5, 10, 20, 30, 40, 50]})
    qi, ql = assign(q, "s", {"q5": True})
    assert list(qi) == [0, 1, 2, 3, 4] * 2 and len(ql) == 5


def test_shrink_keeps_consistent_and_drops_mixed():
    assert shrink(np.array([0.02, 0.021, 0.019, 0.02])) > 0.019
    assert shrink(np.array([0.03, -0.03, 0.02, -0.02])) == 0.0
    assert shrink(np.array([0.02, 0.02])) == 0.0          # 시점 3개 미만


def _panel(seed: int = 0) -> pd.DataFrame:
    """A 기준: 구간 1이면 이듬해 +2%p. B 기준: A와 겹치지만(구간이 같을 확률 높음) 효과 없음."""
    rng = np.random.default_rng(seed)
    rows = []
    for t in (T1, T2, T3):
        for i in range(600):
            a = int(rng.random() < 0.5)
            b = a if rng.random() < 0.8 else 1 - a
            rows.append({"t": t, "sgg_cd": "11110" if i % 2 else "11680", "a": float(a), "b": float(b),
                         "f1": 0.05 + 0.02 * a + rng.normal(0, 0.005)})
    return pd.DataFrame(rows)


def test_joint_separates_overlapping_criteria():
    p = _panel()
    spec = {"edges": [0, 1], "labels": ["0", "1"]}
    res = bucket_backtest(p, {"a": spec, "b": spec}, min_units=20)
    ua, ub = res["a"]["uni"]["mean"], res["b"]["uni"]["mean"]
    ja, jb = res["a"]["joint"]["mean"], res["b"]["joint"]["mean"]
    assert ua[1] - ua[0] > 0.015          # 단독: A 구간 차이 약 2%p
    assert ub[1] - ub[0] > 0.008          # 단독: B도 A와 겹쳐 차이가 보인다
    assert abs((ja[1] - ja[0]) - 0.02) < 0.003   # 함께 고려: A만 2%p
    assert abs(jb[1] - jb[0]) < 0.003             # 함께 고려: B는 0 근처
    assert res["a"]["joint"]["used"][1] > 0.005 and res["a"]["joint"]["pos"][1] == 3


def test_to_json_groups():
    p = _panel(1)
    spec = {"edges": [0, 1], "labels": ["0", "1"]}
    res = bucket_backtest(p, {"a": spec}, min_units=20)
    out = to_json(res, groups={T1: "보수", T2: "보수", T3: "민주"})
    g = out["a"]["byg"]
    assert set(g) == {"보수", "민주"} and g["보수"]["dates"] == [2, 2] and g["민주"]["dates"] == [1, 1]
    assert g["민주"]["joint"][1] > 0 and out["a"]["kind"] == "edges" and out["a"]["labels"] == ["0", "1"]


def test_to_json_dims():
    p = _panel(1)
    spec = {"edges": [0, 1], "labels": ["0", "1"]}
    res = bucket_backtest(p, {"a": spec}, min_units=20)
    out = to_json(res, dims={"market": {T1: "up", T2: "down", T3: "up"}, "kospi": {T1: None, T2: None, T3: None}})
    d = out["a"]["byd"]
    assert set(d) == {"market"}                                   # 값이 하나도 없는 나눠 보기는 싣지 않는다
    assert d["market"]["up"]["dates"] == [2, 2] and d["market"]["down"]["dates"] == [1, 1]
    assert "byg" not in out["a"]
