"""나홀로 아파트 판정: 동 이름 정리, 동 수 어림, 동마다 나뉜 단지 묶기, 주변 단지와 상업지역 판정 (v0.19)."""
import numpy as np
import pandas as pd

from data_pipeline.dem import M_PER_DEG_LAT
from data_pipeline.solo import (
    ALONE,
    COMM,
    ONE,
    base_name,
    estimate_dongs,
    group_split,
    is_solo,
    norm_dong,
    solo_table,
    summary,
    trade_dongs,
)

CFG = {"radius_m": 300, "multi_dong": 2, "dong": {"trade_since": "2023-01-01", "group_m": 300},
       "zone": {"commercial": ["일반상업지역", "근린상업지역"]}}
LAT0, LON0 = 37.55, 127.0


def north(m: float) -> float:
    """기준점에서 북쪽으로 m 떨어진 위도."""
    return LAT0 + m / M_PER_DEG_LAT


def test_norm_dong():
    assert norm_dong("101동") == "101"
    assert norm_dong(" 0101 ") == "101"
    assert norm_dong("A동") == "A"
    assert norm_dong("동") is None
    assert norm_dong("") is None
    assert norm_dong(None) is None
    assert norm_dong(float("nan")) is None


def test_trade_dongs_counts_names_since_date():
    t = pd.DataFrame({
        "apt_id": ["a", "a", "a", "a", "b", "b"],
        "deal_date": ["2022-05-01", "2023-02-01", "2024-03-01", "2025-01-01", "2023-06-01", "2024-01-01"],
        "apt_dong": ["103동", "101동", "0101", "102", None, ""],
    })
    got = trade_dongs(t, "2023-01-01").set_index("apt_id")
    # 2022년 거래(103동)는 세지 않는다. '101동'과 '0101'은 같은 동
    assert got.loc["a"].tolist() == [3, 3, 2]
    assert got.loc["b"].tolist() == [2, 0, 0]


def test_base_name():
    assert base_name("MID그린(7동)") == "MID그린"
    assert base_name("이안 용산1차(101동)") == "이안용산1차"
    assert base_name(None) == ""


def test_estimate_dongs_takes_larger_of_kapt_and_trade_names():
    kapt = pd.DataFrame({"apt_id": ["k1", "k2", "k3"], "kapt_code": ["A1", "A2", "A3"], "dong_cnt": [1, 5, 1]})
    td = pd.DataFrame({"apt_id": ["k1", "k2", "k3", "t1", "t2"], "n_trade": [4, 9, 0, 6, 3],
                       "n_lab": [4, 9, 0, 6, 0], "n_name": [3, 2, 0, 2, 0]})
    got = estimate_dongs(pd.Series(["k1", "k2", "k3", "t1", "t2", "none"]), kapt, td).set_index("apt_id")
    # K-apt 1개 동이어도 신고 동 이름이 3개면 3개 동(trade), K-apt 값이 더 크면 K-apt
    assert (got.loc["k1", "dn"], got.loc["k1", "dsrc"]) == (3, "trade")
    assert (got.loc["k2", "dn"], got.loc["k2", "dsrc"]) == (5, "kapt")
    assert (got.loc["k3", "dn"], got.loc["k3", "dsrc"]) == (1, "kapt")
    assert (got.loc["t1", "dn"], got.loc["t1", "dsrc"]) == (2, "trade")
    # K-apt에 없고 동 이름이 모두 빈칸이면 1개 동으로 본다
    assert (got.loc["t2", "dn"], got.loc["t2", "dsrc"]) == (1, "blank")
    # 2023년 이후 거래도 K-apt도 없으면 모른다
    assert np.isnan(got.loc["none", "dn"]) and got.loc["none", "dsrc"] == ""


def test_group_split_same_gu_name_and_distance():
    df = pd.DataFrame({
        "apt_id": ["11110-1", "11110-2", "11110-3", "11140-4", "11110-5"],
        "name": ["MID그린(1동)", "MID그린(2동)", "MID그린(3동)", "MID그린(4동)", "다른단지"],
        "lat": [north(0), north(100), north(900), north(50), north(10)],
        "lon": [LON0] * 5,
    })
    g = group_split(df, 300).tolist()
    assert g[0] == g[1]               # 같은 구, 같은 이름, 100m
    assert g[2] != g[0]               # 900m 떨어짐
    assert g[3] != g[0]               # 다른 구
    assert g[4] not in (g[0], g[2], g[3])


def _table(zones=None):
    """단지 배치: 홀로 있는 1개 동 s1, 2개 동 단지 m1 옆(200m)의 1개 동 s2, 동마다 나뉜 한 단지 p1·p2(각 1개 동),
    1개 동끼리 모인 c1·c2(250m), 상업지역 1개 동 z1(m1에서 150m)."""
    coords = pd.DataFrame({
        "id": ["11110-s1", "11110-m1", "11110-s2", "11110-p1", "11110-p2", "11110-c1", "11110-c2", "11110-z1"],
        "lat": [north(0), north(5000), north(5200), north(10000), north(10050), north(15000), north(15250), north(4850)],
        "lon": [LON0] * 8,
    })
    names = pd.Series({"11110-s1": "홀로", "11110-m1": "큰단지", "11110-s2": "옆단지", "11110-p1": "나뉜(101동)",
                       "11110-p2": "나뉜(102동)", "11110-c1": "모임1", "11110-c2": "모임2", "11110-z1": "상가위"})
    kapt = pd.DataFrame({"apt_id": ["11110-m1"], "kapt_code": ["A1"], "dong_cnt": [4]})
    td = pd.DataFrame({"apt_id": coords["id"], "n_trade": [5] * 8, "n_lab": [0] * 8, "n_name": [0] * 8})
    return solo_table(coords, names, kapt, td, CFG, zones).set_index("id")


def test_solo_table_bits():
    tab = _table()
    so = tab["so"].astype(int)
    assert so["11110-s1"] == ONE | ALONE          # 주변 300m 안에 단지 없음
    # 4개 동: 주변에 동 2개 이상 단지가 없다는 비트(2)만 서고 1개 동 비트가 없어 나홀로가 아니다
    assert so["11110-m1"] == ALONE
    assert so["11110-s2"] == ONE                  # 200m 안에 4개 동 단지
    # 동마다 나뉜 단지는 묶어 2개 동, 서로를 주변 단지로 세지 않는다
    assert tab.loc["11110-p1", "dn"] == 2 and tab.loc["11110-p1", "dsrc"] == "group" and so["11110-p1"] == ALONE
    assert tab.loc["11110-p1", "near"] == 0
    # 1개 동 단지끼리 모여 있어도 주변 아파트 단지로 세지 않는다
    assert so["11110-c1"] == ONE | ALONE and tab.loc["11110-c1", "near"] == 1
    assert so["11110-z1"] == ONE                  # 용도지역 자료가 없으면 상업지역 판정을 하지 않는다
    assert [is_solo(so[k]) for k in ("11110-s1", "11110-m1", "11110-s2", "11110-p1", "11110-c1", "11110-z1")] == \
        [True, False, False, False, True, False]


def test_solo_table_commercial_zone():
    tab = _table(pd.Series({"11110-z1": "일반상업지역", "11110-s2": "제2종일반주거지역", "11110-m1": "근린상업지역"}))
    so = tab["so"].astype(int)
    assert so["11110-z1"] == ONE | COMM and is_solo(so["11110-z1"])
    assert so["11110-s2"] == ONE and not is_solo(so["11110-s2"])
    assert so["11110-m1"] == ALONE | COMM and not is_solo(so["11110-m1"])   # 여러 동이면 상업지역이어도 나홀로가 아니다
    s = summary(tab.reset_index())
    # 나홀로 = s1·c1·c2(주변 단지 없음) + z1(상업지역)
    assert (s["complexes"], s["one"], s["solo"], s["alone"], s["commercial"]) == (8, 5, 4, 3, 1)


def test_is_solo_handles_missing():
    assert not is_solo(None) and not is_solo(np.nan) and not is_solo(pd.NA)
    assert not is_solo(ONE) and not is_solo(ALONE) and is_solo(ONE | ALONE) and is_solo(ONE | COMM)
