"""backtest 단위 테스트. 작은 가상 거래표로 시점 정렬·미래 자료 차단·순위 상관을 검증한다 (실데이터 아님)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from data_pipeline.backtest import by_dims, evaluate, forward_changes, run, signals_at, summarize
from data_pipeline.metrics import UNIT, apply_filters, complex_info, hist_windows, window_table
from data_pipeline.tests.test_metrics import AS_OF, CFG, _in_window, frame, trade


def _unit_w(rows):
    tf = apply_filters(frame(rows), CFG)
    return tf, window_table(tf, hist_windows(AS_OF, 12, 10), UNIT)


def test_forward_change_starts_after_the_reference_window():
    # 창 k의 ㎡당 가격 = 1000 × (k가 작을수록 커짐). 기준 시점 T = 3년 전(창 3) → 출발 창 2, 1년 뒤 창 1, 2년 뒤 창 0
    rows = [trade(date=_in_window(k), price=(1_000 + 100 * (5 - k)) * 50, area=50.0, group="49") for k in range(6) for _ in range(3)]
    _, uw = _unit_w(rows)
    f = forward_changes(uw, 3, [1, 2, 3], 3).iloc[0]
    assert math.isclose(f["f1"], 1_400 / 1_300 - 1)
    assert math.isclose(f["f2"], 1_500 / 1_300 - 1)
    assert pd.isna(f["f3"])                                        # 창 −1은 아직 없다


def test_signals_ignore_trades_after_reference_date():
    rows = []
    for k in range(6):
        rows += [trade(date=_in_window(k), price=(1_000 + 50 * (5 - k)) * 50, area=50.0, group="49") for _ in range(3)]
    later = [trade(date=_in_window(k), price=9_999 * 50, area=50.0, group="49") for k in (0, 1) for _ in range(5)]
    sig = []
    for data in (rows, rows + later):                              # 기준 시점(2년 전) 뒤 거래만 다르다
        tf, uw = _unit_w(data)
        gw = window_table(tf, hist_windows(AS_OF, 12, 10), ["sgg_cd"])
        j_unit = pd.DataFrame(columns=UNIT + ["k", "jn_all", "jr", "n_m", "jn_m"])
        sig.append(signals_at(2, AS_OF, uw, gw, j_unit, tf, complex_info(frame(data)), CFG))
    cols = ["n", "ppm", "c1", "c2", "c3", "dd", "rn", "age"]
    pd.testing.assert_frame_equal(sig[0][cols], sig[1][cols])
    assert math.isclose(sig[0]["c1"].iloc[0], 1_150 / 1_100 - 1)   # 기준 시점 창(창 2)과 1년 전(창 3)
    assert sig[0]["age"].iloc[0] == 2024 - 2000


def test_within_gu_rank_correlation_and_spread():
    # 두 구 각 20개 단위. 구 안에서 기준값이 클수록 이후 변화가 작다(완전한 역순) → ρ = −1, 상위−하위 < 0
    rows = []
    for gu, shift in (("11110", 0.0), ("11680", 0.5)):            # 구마다 수준이 달라도 구 안 순위만 본다
        for i in range(20):
            rows.append({"sgg_cd": gu, "t": pd.Timestamp("2020-12-14"), "s": i + shift * 100, "f1": shift - i / 100})
    res = evaluate(pd.DataFrame(rows), ["s"], [1])
    r = res.iloc[0]
    assert math.isclose(r["rho"], -1.0) and r["spread"] < 0 and r["n"] == 40
    assert summarize(res).iloc[0]["verdict"] == "판단 보류"         # 시점 1개뿐


def test_run_end_to_end_detects_reversal():
    # 단위 40개(한 구). 기준 시점 T = 창 2, 이후 변화 = 창 1 → 창 0
    # 짝수 단위: 창 3 → 2에 30% 오르고 이후 제자리 / 홀수 단위: 창 1까지 제자리, 창 1 → 0에 30% 오름(따라잡기)
    rows = []
    for u in range(40):
        for k in range(6):
            if u % 2 == 0:
                ppm = 1_000 if k >= 3 else 1_300
            else:
                ppm = 1_000 if k >= 1 else 1_300
            ppm += u                                                  # 단위마다 조금씩 다르게
            rows += [trade(apt=f"U{u}", date=_in_window(k), price=ppm * 50, area=50.0, group="49") for _ in range(3)]
    panel, res, summ = run(frame(rows), None, AS_OF, CFG, [2], [1])
    r = res[(res["signal"] == "c1") & (res["h"] == 1)].iloc[0]
    assert r["n"] == 40 and r["rho"] < -0.5                           # 기준 시점(창 2)까지 많이 오른 단위가 이후 덜 오름
    assert np.isclose(panel["f1"].median(), 0.15, atol=0.02)


def test_verdict_share_and_camps():
    """시점의 4분의 3 이상이 같은 방향이고, 정부 계열마다 과반도 같은 방향일 때만 방향을 정한다 (v0.15~)."""
    ts = pd.date_range("2006-12-14", periods=8, freq="12MS") + pd.Timedelta(days=13)
    rows = []
    # 8개 시점 중 6개 +, 2개 − (+6/8 = 75%)
    for i, t in enumerate(ts):
        rows.append({"signal": "s", "h": 1, "t": t, "n": 100, "rho": 0.1 if i < 6 else -0.05, "spread": 0.01})
    res = pd.DataFrame(rows)
    assert summarize(res).iloc[0]["verdict"] == "높을수록"
    # 앞 4개 시점 = 보수, 뒤 4개 = 민주: 민주 쪽은 +2/4로 과반이 아니라 일정하지 않음
    camp = {pd.Timestamp(t): ("보수" if i < 4 else "민주") for i, t in enumerate(ts)}
    s = summarize(res, camp).iloc[0]
    assert s["verdict"] == "일정하지 않음"
    assert s["dates_민주"] == 4 and s["rho_pos_민주"] == 2 and s["rho_pos_보수"] == 4
    # 민주 쪽도 +3/4면 높을수록
    camp2 = {pd.Timestamp(t): ("보수" if i < 3 else "민주") for i, t in enumerate(ts)}
    assert summarize(res, camp2).iloc[0]["verdict"] == "높을수록"
    # 5/8(62.5%)은 4분의 3에 못 미친다
    res2 = res.copy()
    res2.loc[5, "rho"] = -0.05
    assert summarize(res2).iloc[0]["verdict"] == "일정하지 않음"


def test_by_dims_groups_dates():
    ts = [pd.Timestamp(f"{y}-12-14") for y in (2010, 2011, 2012, 2013)]
    res = pd.DataFrame({"signal": "s", "h": 1, "t": ts, "n": 100, "rho": [0.1, -0.2, 0.3, 0.05], "spread": 0.0})
    d = by_dims(res, {"market": {ts[0]: "up", ts[1]: "down", ts[2]: "up", ts[3]: None}})
    up = d[(d["group"] == "up")].iloc[0]
    assert math.isclose(up["rho_mean"], 0.2) and up["rho_pos"] == 2 and up["dates"] == 2
    assert d[(d["group"] == "down")].iloc[0]["rho_pos"] == 0 and len(d) == 2   # None인 시점은 뺀다


def test_market_signals_use_only_years_before_reference_date():
    # 한 구 세 단위, 창 0~5. 기준 시점 = 창 2 → 창 2 이전(창 번호 ≥ 2)의 해만 써야 한다
    from data_pipeline.market import market_facts
    rows = []
    # 창 k별 ㎡당 가격 (k=0이 최근). 서울(=구) 가운데 변화: 창 0 +7%(많이 오른 해), 창 1 +4%, 창 2~4 +5% 이상
    for apt, ppm in (("A", [1_500, 1_400, 1_300, 1_200, 1_100, 1_000]), ("B", [1_100, 1_000, 1_000, 1_000, 1_000, 1_000]),
                     ("C", [1_300, 1_300, 1_250, 1_150, 1_050, 1_000])):
        for k in range(6):
            rows += [trade(apt=apt, date=(AS_OF - pd.DateOffset(years=k, months=11)).strftime("%Y-%m-%d"),
                           price=ppm[k] * 50, area=50.0, group="49") for _ in range(3)]
    df = frame(rows)
    tf = apply_filters(df, CFG)
    mcfg = {"max_years": 5, "max_missing_days": 31, "min_units": 1, "clip": 0.3, "min_years": 1,
            "phase": {"strong": 0.05, "weak": 0.02}}
    mk = market_facts(tf, AS_OF, CFG, mcfg, complex_info(df)["sgg_cd"])
    market = {"unit": mk["unit"], "phase": mk["phase"], "min_years": 1}
    uw = window_table(tf, hist_windows(AS_OF, 12, 10), UNIT)
    gw = window_table(tf, hist_windows(AS_OF, 12, 10), ["sgg_cd"])
    j_unit = pd.DataFrame(columns=UNIT + ["k", "jn_all", "jr", "n_m", "jn_m"])
    sig = signals_at(2, AS_OF, uw, gw, j_unit, tf, complex_info(df), CFG, market=market).set_index("apt_id")
    full = mk["sens"].reset_index().set_index("apt_id")
    used = mk["unit"][mk["unit"]["k"] >= 2]
    exp_a = used[(used["apt_id"] == "A") & used["k"].map(mk["phase"]).eq("up")]["x"].mean()
    assert math.isclose(sig.loc["A", "mu"], exp_a)
    assert not math.isclose(sig.loc["A", "mu"], full.loc["A", "mu"])   # 전체 기간 값과 다르다 (T 뒤 해를 쓰지 않음)
