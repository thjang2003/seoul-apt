"""market 단위 테스트. 작은 가상 거래표로 해마다 변화·시장 흐름·상승기 탄력/약세기 방어력 규칙을 검증한다 (실데이터 아님)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from data_pipeline.market import market_facts, phases, scope_yearly, sensitivity, unit_excess, unit_yearly, year_windows
from data_pipeline.metrics import UNIT, apply_filters, complex_info, hist_windows, window_table
from data_pipeline.tests.test_metrics import AS_OF, CFG, frame, trade

MCFG = {
    "max_years": 4, "max_missing_days": 31, "min_units": 1,
    "phase": {"strong": 0.05, "weak": 0.02, "labels": {"up": "많이 오른 해", "mid": "보통", "down": "약했던 해"}},
    "clip": 0.3, "min_years": 2,
}


def _in_window(k: int) -> str:
    """창 k(기준일 2026-12-14에서 k년 앞) 한가운데 날."""
    return (AS_OF - pd.DateOffset(years=k, months=6)).strftime("%Y-%m-%d")


def _early(k: int) -> str:
    """창 k가 시작하고 한 달쯤 뒤 (자료 첫날이 창 시작에 가깝게)."""
    return (AS_OF - pd.DateOffset(years=k, months=11)).strftime("%Y-%m-%d")


def _rows(apt: str, ppm_by_k: dict[int, float], n: int = 3, gu: str = "11680", at=_in_window) -> list[dict]:
    return [trade(apt=apt, date=at(k), price=int(p * 50), area=50.0, group="49", sgg_cd=gu)
            for k, p in ppm_by_k.items() for _ in range(n)]


def test_unit_yearly_compares_each_window_with_the_one_before():
    tf = apply_filters(frame(_rows("A", {0: 1_100, 1: 1_000, 2: 1_000, 3: 800})), CFG)
    uw = window_table(tf, hist_windows(AS_OF, 12, 4), UNIT)
    uy = unit_yearly(uw, 3).set_index("k")["ch"]
    assert math.isclose(uy[0], 0.1)
    assert math.isclose(uy[1], 0.0)
    assert math.isclose(uy[2], 0.25)
    assert 3 not in uy.index                                       # 창 4가 없어 k=3 변화는 없다


def test_unit_yearly_needs_min_trades_in_both_windows():
    rows = _rows("A", {0: 1_100, 2: 1_000}) + _rows("A", {1: 1_000}, n=2)
    tf = apply_filters(frame(rows), CFG)
    uy = unit_yearly(window_table(tf, hist_windows(AS_OF, 12, 4), UNIT), 3)
    assert uy.empty                                                # 창 1이 2건뿐이라 k=0·1 모두 비교하지 않는다


def test_scope_uses_median_unit_and_min_units():
    uy = pd.DataFrame({"apt_id": ["A", "B", "C", "D"], "area_group": ["49"] * 4, "k": [0, 0, 0, 0], "ch": [0.1, 0.2, 0.3, -0.5]})
    gu = pd.Series({"A": "1", "B": "1", "C": "1", "D": "2"})
    seoul, g = scope_yearly(uy, gu, 2)
    assert math.isclose(seoul.loc[0, "ch"], 0.15)                 # 서울 = 네 단위 변화의 중위값
    gi = g.set_index("sgg_cd")
    assert math.isclose(gi.loc["1", "ch"], 0.2)
    assert pd.isna(gi.loc["2", "ch"]) and gi.loc["2", "units"] == 1   # 단위 1개 < 2 → 비움


def test_phases_use_thresholds():
    s = pd.DataFrame({"k": [0, 1, 2, 3, 4], "ch": [0.05, 0.049, 0.02, 0.0199, np.nan]})
    assert phases(s, MCFG).tolist() == ["up", "mid", "mid", "down", None]


def test_excess_clips_and_sensitivity_counts_years():
    uy = pd.DataFrame({
        "apt_id": ["A"] * 5, "area_group": ["49"] * 5, "k": [0, 1, 2, 3, 4], "ch": [0.20, 0.10, 0.90, -0.10, 0.0],
    })
    gu = pd.DataFrame({"sgg_cd": ["1"] * 5, "k": [0, 1, 2, 3, 4], "ch": [0.10, 0.12, 0.10, -0.05, 0.01], "units": [10] * 5})
    ux = unit_excess(uy, gu, pd.Series({"A": "1"}), 0.3)
    x = ux.set_index("k")["x"]
    assert math.isclose(x[0], 0.10) and math.isclose(x[1], -0.02) and math.isclose(x[2], 0.3)   # 0.8 → 0.3에서 자름
    ph = pd.Series({0: "up", 1: "up", 2: "up", 3: "down", 4: "down"})
    s = sensitivity(ux, ph, 2).iloc[0]
    assert math.isclose(s["mu"], (0.10 - 0.02 + 0.3) / 3) and s["mun"] == 3 and s["mup"] == 2
    assert math.isclose(s["mw"], (-0.05 - 0.01) / 2) and s["mwn"] == 2 and s["mwp"] == 0
    s2 = sensitivity(ux, ph, 2, ks=[2, 3, 4]).iloc[0]              # 백테스트: T까지의 해만
    assert pd.isna(s2["mu"]) and s2["mun"] == 1                    # 많이 오른 해 1개 < 2 → 비움
    assert math.isclose(s2["mw"], -0.03)


def test_year_windows_drop_windows_before_data():
    wins = year_windows(AS_OF, 12, MCFG, pd.Timestamp("2023-01-01"))
    # 창 3은 2022-12-14에 시작(자료 첫날보다 18일 앞, 31일 안)이라 남고, 창 4(2021-12-14~)는 뺀다
    assert [k for k, _ in wins] == [0, 1, 2, 3]


def test_market_facts_end_to_end():
    # 구 하나에 세 단지. 서울(=구) 가운데 변화: k=0 +10%, k=1 0%, k=2 +10%
    rows = (_rows("A", {0: 1_210, 1: 1_100, 2: 1_100, 3: 1_000}, at=_early)     # +10%, 0%, +10%
            + _rows("B", {0: 1_320, 1: 1_100, 2: 1_100, 3: 1_000}, at=_early)   # +20%, 0%, +10%
            + _rows("C", {0: 1_100, 1: 1_100, 2: 1_100, 3: 1_000}, at=_early))  # 0%, 0%, +10%
    df = frame(rows)
    tf = apply_filters(df, CFG)
    res = market_facts(tf, AS_OF, CFG, MCFG, complex_info(df)["sgg_cd"])
    seoul = res["seoul"].set_index("k")["ch"]
    assert math.isclose(seoul[0], 0.1) and math.isclose(seoul[1], 0.0, abs_tol=1e-12) and math.isclose(seoul[2], 0.1)
    assert res["phase"].to_dict() == {0: "up", 1: "down", 2: "up"}
    sens = res["sens"]
    b = sens.loc[("B", "49")]
    assert math.isclose(b["mu"], (0.1 + 0.0) / 2) and b["mun"] == 2 and b["mup"] == 1
    assert pd.isna(b["mw"]) and b["mwn"] == 1                      # 약했던 해 1개 < 2
    c = sens.loc[("C", "49")]
    assert math.isclose(c["mu"], -0.05)


def test_market_facts_with_less_than_a_year_of_data():
    df = frame(_rows("A", {0: 1_000}))
    res = market_facts(apply_filters(df, CFG), AS_OF, CFG, MCFG, complex_info(df)["sgg_cd"])
    assert res["seoul"].empty and res["unit"].empty
    assert list(res["sens"].columns) == ["mu", "mun", "mup", "mw", "mwn", "mwp"] and res["sens"].empty
