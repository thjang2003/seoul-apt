"""지금 기준 가격(data_pipeline/now_price.py) 단위 테스트. 거래는 로직 검증용으로 만든 값이다."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from data_pipeline.now_price import (
    adjust_factors, evaluate, index_change, month_effects, month_label, now_config, now_prices, twfe,
)

AS_OF = pd.Timestamp("2026-07-10")
CFG = now_config({"now_price": {"min_month_n": 3, "target_min_n": 5, "index_months": 12}})


def trades(rows: list[tuple]) -> pd.DataFrame:
    """rows: (단지, 면적 그룹, 구, 계약일, 가격(만원), 전용면적)."""
    df = pd.DataFrame(rows, columns=["apt_id", "area_group", "sgg_cd", "deal_date", "price", "area_m2"])
    df["deal_date"] = pd.to_datetime(df["deal_date"])
    df["price_per_m2"] = df["price"] / df["area_m2"]
    df["floor"] = 5
    return df


def trending(gu: str, monthly: float, units: int = 6, months=range(1, 7), base: float = 80_000, day: int = 15) -> list[tuple]:
    """한 구에 단위 units개가 매달 한 번씩 거래되고, 가격이 달마다 monthly배로 움직인다."""
    rows = []
    for u in range(units):
        level = base * (1 + 0.1 * u)
        for m in months:
            rows.append((f"{gu}-{u}", "84", gu, f"2026-{m:02d}-{day:02d}", level * monthly ** (m - 1), 84.0))
    return rows


def test_twfe_recovers_month_differences():
    rng = np.random.default_rng(1)
    unit = np.repeat(np.arange(20), 5)
    cell = np.tile(np.arange(5), 20)
    keep = rng.random(unit.size) > 0.2  # 빠진 칸이 있어도 된다
    unit, cell = unit[keep], cell[keep]
    true_cell = np.array([0.0, 0.02, 0.05, 0.04, 0.09])
    y = rng.normal(0, 1, 20)[unit] + true_cell[cell]
    _, unit = np.unique(unit, return_inverse=True)
    est = twfe(y, unit, cell)
    assert np.allclose(est - est[0], true_cell - true_cell[0], atol=1e-6)


def test_month_effects_per_gu_and_target_month():
    df = trades(trending("11110", 1.01) + trending("11140", 1.00))
    eff, target = month_effects(df, AS_OF, CFG)
    assert month_label(target) == "2026-06"  # 기준일이 속한 7월이 아니라 바로 앞 달
    e = eff.set_index(["sgg_cd", "mi"])["eff"]
    jan, jun = 2026 * 12, 2026 * 12 + 5
    assert e[("11110", jun)] - e[("11110", jan)] == pytest.approx(5 * math.log(1.01), abs=1e-6)
    assert e[("11140", jun)] - e[("11140", jan)] == pytest.approx(0.0, abs=1e-6)
    assert not eff["filled"].any()


def test_thin_months_use_seoul_flow():
    # 구마다 한 달 6건인데 최소 7건을 요구하면 모든 달을 서울 흐름(두 구 평균)으로 채운다
    df = trades(trending("11110", 1.02) + trending("11140", 1.00))
    eff, _ = month_effects(df, AS_OF, {**CFG, "min_month_n": 7})
    assert eff["filled"].all()
    e = eff.set_index(["sgg_cd", "mi"])["eff"]
    jan, jun = 2026 * 12, 2026 * 12 + 5
    for gu in ("11110", "11140"):
        assert e[(gu, jun)] - e[(gu, jan)] == pytest.approx(5 * math.log(1.02) / 2, abs=1e-6)


def test_target_steps_back_when_previous_month_is_thin():
    # 6월 거래가 한 건뿐이면(서울 표본 < target_min_n) 기준 달은 5월
    rows = trending("11110", 1.01, months=range(1, 6)) + [("11110-0", "84", "11110", "2026-06-20", 90_000, 84.0)]
    _, target = month_effects(trades(rows), AS_OF, CFG)
    assert month_label(target) == "2026-05"


def test_adjust_factors_rules():
    df = trades(trending("11110", 1.01))
    eff, target = month_effects(df, AS_OF, CFG)
    mi = np.array([2026 * 12, 2026 * 12 + 5, 2026 * 12 + 6, 2026 * 12])
    f = adjust_factors(pd.Series(["11110", "11110", "11110", "99999"]), mi, eff, target)
    assert f[0] == pytest.approx(1.01 ** 5)
    assert f[1] == pytest.approx(1.0)
    assert f[2] == 1.0          # 기준 달(6월)보다 뒤 거래는 그대로
    assert f[3] == 1.0          # 효과를 모르는 구도 그대로


def test_now_prices_latest_trades_adjusted_to_target():
    rows = trending("11110", 1.01) + [
        # 7월(기준 달 뒤) 거래는 보정 없이 쓴다
        ("11110-0", "84", "11110", "2026-07-02", 86_000, 84.0),
    ]
    df = trades(rows)
    eff, target = month_effects(df, AS_OF, CFG)
    win = (AS_OF - pd.DateOffset(months=12), AS_OF)
    units, used = now_prices(df, AS_OF, win, eff, target, CFG)
    # 단위 1: 4·5·6월 거래가 모두 6월 가격으로 맞춰진다
    u1 = units.loc[("11110-1", "84")]
    assert u1["now"] == pytest.approx(88_000 * 1.01 ** 5, rel=1e-6)
    assert u1["now_n"] == 3 and not u1["stale"]
    # 단위 0: 7월 86,000(그대로), 6월·5월 → 6월 기준 80,000×1.01^5 ≈ 84,081 → 가운데 값
    u0 = used[used["apt_id"] == "11110-0"].sort_values("deal_date", ascending=False)
    assert list(u0["factor"].round(6)) == [1.0, 1.0, round(1.01, 6)]
    assert units.loc[("11110-0", "84"), "now"] == pytest.approx(80_000 * 1.01 ** 5, rel=1e-6)


def test_now_prices_mixed_sizes_use_typical_size():
    # 한 면적 그룹에 13㎡와 30㎡가 섞인 단위: 최근 3건이 어느 타입이든 ㎡당 가격으로 맞춘 뒤 대표 크기(중위 면적)로 바꾼다
    rows = trending("11110", 1.00)
    rows += [("mix", "40", "11110", f"2026-0{m}-10", 33_000, 30.0) for m in (1, 2, 3, 4)]
    rows += [("mix", "40", "11110", f"2026-0{m}-20", 14_300, 13.0) for m in (4, 5, 6)]
    df = trades(rows)
    eff, target = month_effects(df, AS_OF, CFG)
    units, _ = now_prices(df, AS_OF, (AS_OF - pd.DateOffset(months=12), AS_OF), eff, target, CFG)
    mix = units.loc[("mix", "40")]
    assert mix["ref_area"] == pytest.approx(30.0)      # 7건의 가운데 면적
    assert mix["now"] == pytest.approx(1_100 * 30.0)   # ㎡당 1,100만원 × 30㎡ (최근 3건이 모두 13㎡여도)


def test_stale_flag_and_empty_window():
    rows = trending("11110", 1.00) + [("old", "59", "11110", "2025-12-01", 60_000, 59.0)]
    df = trades(rows)
    eff, target = month_effects(df, AS_OF, CFG)
    units, _ = now_prices(df, AS_OF, (AS_OF - pd.DateOffset(months=12), AS_OF), eff, target, CFG)
    assert bool(units.loc[("old", "59"), "stale"]) is True
    assert bool(units.loc[("11110-0", "84"), "stale"]) is False
    empty, used = now_prices(df, AS_OF, (pd.Timestamp("2010-01-01"), pd.Timestamp("2010-12-31")), eff, target, CFG)
    assert empty.empty and used.empty


def test_index_change_and_evaluate_beats_12_month_median():
    rows = trending("11110", 1.02, months=range(1, 13)) + trending("11140", 1.02, months=range(1, 13))
    df = trades(rows)
    t = pd.Timestamp("2026-09-30")
    cfg = {**CFG, "index_months": 9}
    eff, target = month_effects(df[df["deal_date"] <= t], t, cfg)
    ch = index_change(eff, target, months=3)
    assert ch["seoul"] == pytest.approx(1.02 ** 3 - 1, rel=1e-6)
    assert ch["gu"]["11110"] == pytest.approx(1.02 ** 3 - 1, rel=1e-6)
    ev = evaluate(df, t, cfg, hold_months=2)
    m = ev["methods"]
    assert m["now"]["units"] == 12
    assert m["now"]["mdape"] < m["med12"]["mdape"]
    assert m["med12"]["bias"] < 0          # 오르는 시장에서 12개월 중위가는 낮게 나온다
    assert ev["detail"]["now_n"].max() == 3


def test_trades_far_from_latest_are_not_used():
    # 마지막 거래(10월)에서 3개월 넘게 앞선 2·3월 거래는 쓰지 않는다 (구 흐름으로 크게 올린 옛 거래가 최근 거래를 덮지 않게)
    rows = trending("11110", 1.01, months=range(1, 11))
    rows += [("lone", "74", "11110", "2026-02-13", 31_380, 65.46), ("lone", "74", "11110", "2026-03-06", 32_240, 65.46),
             ("lone", "74", "11110", "2026-10-06", 30_500, 65.46)]
    df = trades(rows)
    as_of = pd.Timestamp("2026-11-20")
    eff, target = month_effects(df, as_of, CFG)
    units, used = now_prices(df, as_of, (as_of - pd.DateOffset(months=12), as_of), eff, target, CFG)
    lone = units.loc[("lone", "74")]
    assert lone["now_n"] == 1
    assert lone["now"] == pytest.approx(30_500, rel=1e-6)  # 10월 = 기준 달이라 보정 배수 1
    assert set(used[used["apt_id"] == "lone"]["deal_date"].dt.month) == {10}

