"""metrics 단위 테스트. 작은 가상 거래표로 계산 규칙을 검증한다 (실데이터 아님)."""
from __future__ import annotations

import math

import pandas as pd
import pytest

from data_pipeline.metrics import (
    apply_filters, area_bucket, attach_rent_ids, compute_units, hist_windows, make_windows, quarter_index,
    quarter_label, tag_windows,
)

AS_OF = pd.Timestamp("2026-12-14")
CFG = {
    "window_months": 12,
    "filters": {"exclude_cancelled": True, "include_direct": False, "exclude_land_lease": True},
    "sample": {"low_sample_n": 3, "min_cagr_n": 3, "min_rolling_n": 3, "min_jeonse_n": 3},
    "jeonse": {"exclude_renewal": True},
    "history": {"max_years": 10, "short_change_years": [1, 2, 3], "min_years_5": 3, "min_years_10": 5, "min_index_units": 1},
    "recent_trades_limit": 5,
}


def trade(apt="A-1", date="2026-06-01", price=100_000, area=84.0, group="84", **kw) -> dict:
    row = {
        "apt_id": apt, "sgg_cd": "11680", "gu_name": "강남구", "umd_name": "대치동", "apt_name": f"단지{apt}",
        "jibun": "1-1", "road_name": "길", "build_year": 2000, "deal_date": pd.Timestamp(date), "price": price,
        "area_m2": area, "price_per_m2": price / area, "area_group": group, "floor": 5,
        "is_cancelled": False, "is_direct": False, "is_land_lease": False, "deal_method": "중개거래",
    }
    row.update(kw)
    return row


def frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df["price"] = df["price"].astype("Int64")
    return df


def test_windows_are_calendar_aligned():
    w = make_windows(AS_OF, 12)
    assert w["recent"] == (pd.Timestamp("2025-12-14"), pd.Timestamp("2026-12-14"))
    assert w["y5"] == (pd.Timestamp("2020-12-14"), pd.Timestamp("2021-12-14"))
    assert w["y10"] == (pd.Timestamp("2015-12-14"), pd.Timestamp("2016-12-14"))


def test_quarter_helpers():
    qi = quarter_index(pd.Series([pd.Timestamp("2026-12-14"), pd.Timestamp("2016-01-01")]))
    assert [quarter_label(int(v)) for v in qi] == ["2026Q4", "2016Q1"]


def test_filters_drop_cancelled_direct_land_lease():
    df = frame([
        trade(price=1), trade(price=2, is_cancelled=True), trade(price=3, is_direct=True, deal_method="직거래"),
        trade(price=4, is_land_lease=True), trade(price=5, deal_method="미상"),
    ])
    kept = apply_filters(df, CFG)
    assert kept["price"].tolist() == [1, 5]  # 구분값 없는 옛 자료(미상)는 남는다
    assert apply_filters(df, {**CFG, "filters": {**CFG["filters"], "include_direct": True}})["price"].tolist() == [1, 3, 5]


def base_rows() -> list[dict]:
    rows = []
    # 최근 12개월: 중위 110,000 (직거래 50,000과 해제 1,000은 빠져야 함)
    rows += [trade(date="2026-03-01", price=100_000), trade(date="2026-06-01", price=110_000), trade(date="2026-09-01", price=120_000)]
    rows += [trade(date="2026-10-01", price=50_000, is_direct=True, deal_method="직거래")]
    rows += [trade(date="2026-10-02", price=1_000, is_cancelled=True)]
    # 5년 전 창(2020-12-15~2021-12-14): 3건, 중위 80,000
    rows += [trade(date=d, price=80_000) for d in ("2021-02-01", "2021-05-01", "2021-08-01")]
    # 10년 전 창: 2건뿐 → 10년 상승률 계산 안 함
    rows += [trade(date=d, price=50_000) for d in ("2016-03-01", "2016-06-01")]
    # 전고점: 2023년에 거래 3건 150,000
    rows += [trade(date=d, price=150_000) for d in ("2023-02-01", "2023-03-01", "2023-03-15")]
    # 표본 적은 다른 단위
    rows += [trade(apt="B-1", date="2026-11-01", price=70_000, area=59.0, group="59")]
    return rows


def test_compute_units_core_metrics():
    res = compute_units(frame(base_rows()), None, AS_OF, CFG)
    u = res["units"].set_index(["apt_id", "area_group"])
    a = u.loc[("A-1", "84")]
    assert a["n_recent"] == 3 and a["med_recent"] == 110_000
    assert a["n_y5"] == 3 and a["med_y5"] == 80_000
    expected = (110_000 / 80_000) ** (1 / 5) - 1          # 면적이 같아 ㎡당 비율 = 가격 비율
    assert math.isclose(a["cagr_y5"], expected, rel_tol=1e-9)
    assert pd.isna(a["cagr_y10"])                           # 10년 전 창 표본 2건 < 3
    assert not a["low_sample"]
    assert a["peak"] == 150_000 and quarter_label(int(a["peak_qi"])) in {"2023Q1", "2023Q2", "2023Q3", "2023Q4"}
    # 마지막 분기(2026Q4까지 4개 분기) 이동 중위가: 100k,110k,120k → 110k (상세 표시용)
    assert a["roll_now"] == 110_000
    # 전고점 대비는 지금 기준 가격으로(v0.8~): 가장 최근 거래(09-01)에서 3개월 안의 2건 110k(6월)·120k(9월).
    # 구 가격 흐름을 이 단지 하나로 추정하니 6월 → 9월 +9.1%, 6월 거래도 120k로 맞춰진다 → 120k ÷ 150k − 1 = −20%
    assert math.isclose(a["now"], 120_000) and math.isclose(a["dd"], 120_000 / 150_000 - 1)
    b = u.loc[("B-1", "59")]
    assert b["low_sample"] and pd.isna(b["cagr_y5"]) and pd.isna(b["dd"])


def test_recent_trades_show_direct_but_not_cancelled():
    res = compute_units(frame(base_rows()), None, AS_OF, CFG)
    tr = res["recent_trades"]
    a = tr[tr["apt_id"] == "A-1"]
    assert len(a) == CFG["recent_trades_limit"]
    assert "직거래" in set(a["deal_method"]) and not a["is_cancelled"].any()
    assert a["deal_date"].is_monotonic_decreasing


def test_area_comparison_uses_price_per_m2():
    rows = [trade(date="2026-06-01", price=100_000, area=50.0, group="49")] * 3
    rows += [trade(date="2021-06-01", price=50_000, area=50.0, group="49")] * 3
    res = compute_units(frame(rows), None, AS_OF, CFG)
    assert math.isclose(res["seoul"]["ppm_recent"], 2000.0)
    assert math.isclose(res["seoul"]["cagr_y5"], 2 ** (1 / 5) - 1)
    assert math.isclose(res["gu"].loc["11680", "cagr_y5"], 2 ** (1 / 5) - 1)


def rent(apt_seq="", deposit=60_000, monthly=0, date="2026-06-01", group="84", jibun="1-1", ctype="", area=84.0) -> dict:
    return {
        "sgg_cd": "11680", "umd_name": "대치동", "jibun": jibun, "apt_name": "단지A-1", "apt_seq": apt_seq,
        "apt_id": f"11680|대치동|{jibun}|단지A-1", "deal_date": pd.Timestamp(date), "deposit": deposit,
        "monthly_rent": monthly, "is_jeonse": monthly == 0, "area_m2": area, "area_group": group,
        "contract_type": ctype, "is_renewal": ctype == "갱신",
    }


def test_rents_match_trade_complex_by_address():
    trades = frame(base_rows())
    rents = pd.DataFrame([rent(), rent(jibun="9-9")])
    matched = attach_rent_ids(rents, trades)
    assert matched["apt_id"].tolist()[0] == "A-1"
    assert matched["apt_id"].tolist()[1].startswith("11680|")   # 매매에 없는 단지는 주소 조합 그대로


def test_jeonse_ratio():
    rents = pd.DataFrame([rent(deposit=d) for d in (50_000, 60_000, 70_000)] + [rent(deposit=10_000, monthly=100)])
    res = compute_units(frame(base_rows()), rents, AS_OF, CFG)
    a = res["units"].set_index(["apt_id", "area_group"]).loc[("A-1", "84")]
    assert a["jn"] == 3                                   # 월세 거래 제외
    assert math.isclose(a["jr"], 60_000 / 110_000)
    row = res["jeonse_area"].iloc[0]                      # 84㎡대: 매매 3건 중위 110,000 / 전세 3건 중위 60,000
    assert (row["ab"], row["n"], row["smed"], row["jn"], row["jmed"]) == (84.0, 3, 110_000, 3, 60_000)


@pytest.mark.parametrize("exclude_renewal,jn,jmed", [(True, 3, 60_000), (False, 5, 50_000)])
def test_jeonse_ratio_renewal_option(exclude_renewal, jn, jmed):
    # 신규 2건 + 계약구분 빈 값 1건 + 갱신 2건(보증금이 낮다)
    rows = [rent(deposit=50_000, ctype="신규"), rent(deposit=70_000, ctype="신규"), rent(deposit=60_000)]
    rows += [rent(deposit=40_000, ctype="갱신"), rent(deposit=45_000, ctype="갱신")]
    cfg = {**CFG, "jeonse": {"exclude_renewal": exclude_renewal}}
    res = compute_units(frame(base_rows()), pd.DataFrame(rows), AS_OF, cfg)
    a = res["units"].set_index(["apt_id", "area_group"]).loc[("A-1", "84")]
    assert a["jn"] == jn and res["jeonse_area"].iloc[0]["jmed"] == jmed


def test_jeonse_ratio_needs_enough_samples():
    rents = pd.DataFrame([rent(deposit=d) for d in (50_000, 60_000)])
    res = compute_units(frame(base_rows()), rents, AS_OF, CFG)
    a = res["units"].set_index(["apt_id", "area_group"]).loc[("A-1", "84")]
    assert pd.isna(a["jr"])


def test_area_bucket_groups_same_size_only():
    got = area_bucket(pd.Series([84.43, 84.97, 85.01, 59.99, 84.0]), 1).tolist()
    assert got == [84.0, 84.0, 85.0, 59.0, 84.0]


def test_jeonse_ratio_never_mixes_areas():
    # 같은 면적 그룹(40형대 이하)이라도 매매는 20㎡, 전세는 35㎡뿐이면 전세가율을 만들지 않는다
    sales = [trade(apt="C-1", date=d, price=20_000, area=20.0, group="40") for d in ("2026-03-01", "2026-06-01", "2026-09-01")]
    rents = pd.DataFrame([rent(apt_seq="C-1", deposit=25_000, area=35.0, group="40") for _ in range(3)])
    res = compute_units(frame(sales), rents, AS_OF, CFG)
    c = res["units"].set_index(["apt_id", "area_group"]).loc[("C-1", "40")]
    assert c["jn"] == 3 and pd.isna(c["jr"])
    assert res["jeonse_area"].empty


def test_jeonse_ratio_weights_areas_by_sales():
    # 20㎡대: 매매 1건 20,000 / 전세 3건 18,000 → 90%
    # 35㎡대: 매매 3건 30,000 / 전세 3건 15,000 → 50%
    # 단위 전세가율 = (0.9×1 + 0.5×3) ÷ 4 = 60%
    sales = [trade(apt="C-1", date="2026-05-01", price=20_000, area=20.5, group="40")]
    sales += [trade(apt="C-1", date=d, price=30_000, area=35.2, group="40") for d in ("2026-03-01", "2026-06-01", "2026-09-01")]
    rents = [rent(apt_seq="C-1", deposit=18_000, area=20.1, group="40") for _ in range(3)]
    rents += [rent(apt_seq="C-1", deposit=15_000, area=35.9, group="40") for _ in range(3)]
    res = compute_units(frame(sales), pd.DataFrame(rents), AS_OF, CFG)
    c = res["units"].set_index(["apt_id", "area_group"]).loc[("C-1", "40")]
    assert c["jn"] == 6
    assert math.isclose(c["jr"], (0.9 * 1 + 0.5 * 3) / 4)
    assert res["jeonse_area"]["ab"].tolist() == [20.0, 35.0]


def _in_window(k: int) -> str:
    """k년 전 창 안의 날짜 (창 끝에서 3개월 앞)."""
    return (AS_OF - pd.DateOffset(years=k) - pd.DateOffset(months=3)).strftime("%Y-%m-%d")


def test_history_windows_boundaries():
    wins = hist_windows(AS_OF, 12, 10)
    assert dict(wins)[0] == (pd.Timestamp("2025-12-14"), pd.Timestamp("2026-12-14"))
    assert dict(wins)[10] == (pd.Timestamp("2015-12-14"), pd.Timestamp("2016-12-14"))
    rows = [trade(date=d) for d in ("2026-12-14", "2025-12-15", "2025-12-14", "2016-12-15", "2015-12-14")]
    t = tag_windows(frame(rows), wins)
    assert sorted(t["k"].tolist()) == [0, 0, 1, 9]       # 2015-12-14는 10년 전 창의 시작(미포함)이라 빠진다


def test_short_term_changes():
    res = compute_units(frame(base_rows()), None, AS_OF, CFG)
    a = res["units"].set_index(["apt_id", "area_group"]).loc[("A-1", "84")]
    assert math.isclose(a["ch3"], 110_000 / 150_000 - 1)  # 3년 전 창(2022-12-15~2023-12-14) 중위 150,000
    assert pd.isna(a["ch1"]) and pd.isna(a["ch2"])         # 1·2년 전 창에는 거래가 없다


@pytest.mark.parametrize("past_years,avg10", [(3, None), (5, 0.6)])
def test_relative_position_vs_gu(past_years, avg10):
    # 같은 구에 A(창마다 3건), B·C(창마다 4건): 최근 창 구 ㎡당 중위가는 2,000 (11건 중 6번째)
    # B·C는 가격이 그대로라 구 가운데 단지의 상승 배수는 1 → 과거 창 구 기준값도 2,000
    # 최근 창 A 1,000 / 2,000 → 0.5, 과거 창 A 1,200 / 2,000 → 0.6
    rows = []
    for k in range(past_years + 1):
        a_ppm = 1_000 if k == 0 else 1_200
        rows += [trade(apt="A-1", date=_in_window(k), price=a_ppm * 50, area=50.0, group="49") for _ in range(3)]
        rows += [trade(apt=apt, date=_in_window(k), price=2_000 * 50, area=50.0, group="49") for apt in ("B-1", "C-1") for _ in range(4)]
    res = compute_units(frame(rows), None, AS_OF, CFG)
    a = res["units"].set_index(["apt_id", "area_group"]).loc[("A-1", "49")]
    assert math.isclose(a["rel_now"], 0.5) and math.isclose(a["rel_avg5"], 0.6)
    if avg10 is None:
        assert pd.isna(a["rel_avg10"])                     # 과거 창 3개 < 10년 평균 최소 5개
    else:
        assert math.isclose(a["rel_avg10"], avg10)


def test_gu_change_ignores_trade_mix():
    # 세 단지 모두 1년 새 10% 올랐지만, 비싼 H 단지 거래가 10건 → 3건으로 줄고 싼 L 단지 거래가 3건 → 10건으로 늘었다
    # 전체 거래 ㎡당 중위가는 3,000 → 1,100 (−63%)으로 내려가지만, 같은 단지끼리 비교하면 +10%
    rows = []
    for apt, ppm, n_past, n_now in (("L-1", 1_000, 3, 10), ("M-1", 1_500, 3, 3), ("H-1", 3_000, 10, 3)):
        rows += [trade(apt=apt, date=_in_window(1), price=ppm * 50, area=50.0, group="49") for _ in range(n_past)]
        rows += [trade(apt=apt, date=_in_window(0), price=round(ppm * 1.1) * 50, area=50.0, group="49") for _ in range(n_now)]
    res = compute_units(frame(rows), None, AS_OF, CFG)
    assert math.isclose(res["seoul"]["ppm_recent"], 1_100)          # 수준(전체 거래 중위가)은 그대로 보여 준다
    assert math.isclose(res["seoul"]["ch1"], 0.1)
    assert math.isclose(res["gu"].loc["11680", "ch1"], 0.1)
    ix = res["seoul_ix"].set_index("k")
    assert math.isclose(ix.loc[1, "g"], 1.1) and ix.loc[1, "units"] == 3 and pd.isna(ix.loc[2, "g"])


def test_same_complex_index_needs_enough_units():
    rows = []
    for k in (0, 1):
        rows += [trade(apt="A-1", date=_in_window(k), price=100_000 if k == 0 else 80_000) for _ in range(3)]
    cfg = {**CFG, "history": {**CFG["history"], "min_index_units": 2}}
    res = compute_units(frame(rows), None, AS_OF, cfg)
    assert pd.isna(res["seoul"]["ch1"])                              # 비교한 단지가 1개 < 2개
    res = compute_units(frame(rows), None, AS_OF, CFG)
    assert math.isclose(res["seoul"]["ch1"], 0.25)


def test_jeonse_ratio_past_average():
    # 매매: 0~3년 전 창마다 3건 100,000 (84㎡). 전세: 최근 창 60,000 3건, 1~3년 전 창 50,000 3건
    rows, rents = [], []
    for k in range(4):
        rows += [trade(date=_in_window(k), price=100_000) for _ in range(3)]
        rents += [rent(apt_seq="A-1", deposit=60_000 if k == 0 else 50_000, date=_in_window(k)) for _ in range(3)]
    res = compute_units(frame(rows), pd.DataFrame(rents), AS_OF, CFG)
    a = res["units"].set_index(["apt_id", "area_group"]).loc[("A-1", "84")]
    assert math.isclose(a["jr"], 0.6) and math.isclose(a["jr_avg5"], 0.5)
    assert pd.isna(a["jr_avg10"])                          # 과거 창 3개 < 10년 평균 최소 5개
    assert sorted(res["jeonse_hist"]["k"].tolist()) == [0, 1, 2, 3]


@pytest.mark.parametrize("include_direct,expected", [(False, 110_000), (True, 105_000)])
def test_include_direct_option(include_direct, expected):
    cfg = {**CFG, "filters": {**CFG["filters"], "include_direct": include_direct}}
    res = compute_units(frame(base_rows()), None, AS_OF, cfg)
    a = res["units"].set_index(["apt_id", "area_group"]).loc[("A-1", "84")]
    assert a["med_recent"] == expected
