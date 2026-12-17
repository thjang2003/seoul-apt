"""macro 단위 테스트. 가상 월별 표로 창 평균·해마다 변화·인상 기간·나눠 보기 이름표를 검증한다 (실데이터 아님)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from data_pipeline.macro import dim_labels, hike_periods, load_macro, rate_steps, window_means, yearly_macro
from data_pipeline.metrics import hist_windows

MCFG = {"dims": {"kospi": {"name": "주가 흐름"}, "base_rate": {"name": "금리 흐름", "step": 0.25}}}


def _monthly(start: str, end: str, **series) -> pd.DataFrame:
    yms = [str(p) for p in pd.period_range(start, end, freq="M")]
    df = pd.DataFrame({"ym": yms})
    for c in ("base_rate", "mortgage_rate", "ktb3", "kospi"):
        v = series.get(c)
        df[c] = v(yms) if callable(v) else (np.nan if v is None else v)
    return df


def test_window_means_use_months_whose_15th_is_in_window():
    # 기준일 12-16 → 창 0 = (2025-12-16, 2026-12-16]: 15일 기준으로 2026-01~2026-12
    m = _monthly("2025-01", "2026-12", kospi=lambda yms: [1000.0 if y.startswith("2025") else 2000.0 for y in yms])
    w = window_means(m, hist_windows(pd.Timestamp("2026-12-16"), 12, 1), 9).set_index("k")
    assert math.isclose(w.at[0, "kospi"], 2000.0)
    assert math.isclose(w.at[1, "kospi"], 1000.0)
    assert pd.isna(w.at[0, "base_rate"])                          # 값이 없는 계열은 비운다


def test_window_means_need_min_months():
    m = _monthly("2026-01", "2026-12", kospi=lambda yms: [100.0 if i < 8 else np.nan for i, _ in enumerate(yms)])
    w = window_means(m, hist_windows(pd.Timestamp("2026-12-16"), 12, 0), 9).set_index("k")
    assert pd.isna(w.at[0, "kospi"])                              # 8개월뿐 < 9


def test_yearly_macro_ratio_for_kospi_and_difference_for_rates():
    means = pd.DataFrame({"k": [0, 1, 2], "base_rate": [3.0, 2.5, 2.5], "mortgage_rate": [4.0, 4.5, np.nan],
                          "ktb3": [np.nan] * 3, "kospi": [2200.0, 2000.0, 2500.0]})
    y = yearly_macro(means).set_index("k")
    assert list(y.index) == [0, 1]                                # 창 3이 없어 k=2 변화는 없다
    assert math.isclose(y.at[0, "kospi_ch"], 0.1) and math.isclose(y.at[1, "kospi_ch"], -0.2)
    assert math.isclose(y.at[0, "base_rate_ch"], 0.5) and math.isclose(y.at[1, "base_rate_ch"], 0.0)
    assert math.isclose(y.at[0, "mortgage_rate_ch"], -0.5) and pd.isna(y.at[1, "mortgage_rate_ch"])


def test_hike_periods_group_hikes_until_a_cut():
    rates = [2.0, 2.25, 2.25, 2.5, 2.5, 2.25, 2.0, 2.0, 2.25]   # 2월·4월 인상 → 6월 인하 → 9월 인상(끝까지)
    m = _monthly("2020-01", "2020-09", base_rate=rates)
    assert hike_periods(m) == [("2020-02", "2020-04"), ("2020-09", "2020-09")]


def test_dim_labels():
    y = pd.DataFrame({"k": [0, 1, 2, 3], "kospi_ch": [0.05, -0.01, np.nan, 0.0],
                      "base_rate_ch": [0.25, -0.30, 0.1, np.nan]})
    lab = dim_labels(y, MCFG)
    assert lab["kospi"].tolist() == ["up", "down", None, "up"]
    assert lab["base_rate"].tolist() == ["up", "down", "flat", None]


def test_load_macro_missing_file(tmp_path):
    assert load_macro(tmp_path / "none.csv") is None
    p = tmp_path / "m.csv"
    p.write_text("ym,base_rate,kospi\n2026-01,3.0,2500\n", encoding="utf-8")
    df = load_macro(p)
    assert df["ym"].tolist() == ["2026-01"] and pd.isna(df.at[0, "ktb3"])   # 없는 열은 빈 값으로 채운다


def test_macro_corr_same_year_and_lag():
    from data_pipeline.macro import macro_corr

    seoul = pd.Series([0.12, -0.03, 0.08, 0.03], index=[0, 1, 2, 3])
    yearly = pd.DataFrame({
        "k": [0, 1, 2, 3, 4],
        "kospi_ch": [0.2, -0.1, 0.15, 0.01, 0.05],
        "base_rate_ch": [0.0, 0.0, 0.0, 0.0, 0.0],
    })
    out = macro_corr(seoul, yearly, cols=["kospi", "base_rate", "ktb3"]).set_index("series")
    assert list(out.index) == ["kospi", "base_rate"]   # 열이 없는 계열은 뺀다
    assert out.at["kospi", "same_n"] == 4
    assert out.at["kospi", "same"] == pytest.approx(np.corrcoef([0.12, -0.03, 0.08, 0.03], [0.2, -0.1, 0.15, 0.01])[0, 1])
    # 1년 전: 서울 k=0 ↔ 코스피 k=1, …, 서울 k=3 ↔ 코스피 k=4
    assert out.at["kospi", "lag_n"] == 4
    assert out.at["kospi", "lag"] == pytest.approx(np.corrcoef([0.12, -0.03, 0.08, 0.03], [-0.1, 0.15, 0.01, 0.05])[0, 1])
    # 값이 모두 같으면 상관을 내지 않는다
    assert np.isnan(out.at["base_rate", "same"])


def test_rate_steps_keep_first_month_and_changes_only():
    m = pd.DataFrame({
        "ym": ["2020-01", "2020-02", "2020-03", "2020-04", "2020-05", "2020-06"],
        "base_rate": [1.25, 1.25, 0.75, None, 0.5, 0.5],
    })
    out = rate_steps(m)
    assert out == {"last": "2020-06", "steps": [["2020-01", 1.25], ["2020-03", 0.75], ["2020-05", 0.5]]}


def test_rate_steps_none_without_values():
    m = pd.DataFrame({"ym": ["2020-01"], "base_rate": [None]})
    assert rate_steps(m) is None
