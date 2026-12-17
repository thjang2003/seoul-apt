"""value(조건 대비 가격) 단위 테스트. 작은 가상 단지표로 조건 계수·자기 단지 빼기·같은 구만 비교를 검증한다 (실데이터 아님)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from data_pipeline.value import accuracy, condition_value, effects, label_shares

CFG = {
    "bandwidth_m": 250, "same_gu_only": True, "gu_prior": 0.5, "weight_cap": 10, "baseline_group": "59",
    "age_knots": [5, 10, 20, 30, 40], "sd_knots_m": [300, 800], "hill_knots_m": [10], "el_knots_m": [400],
    "comparables": 4, "label": {"low": -0.1, "high": 0.1, "very_low": -0.2, "very_high": 0.2},
}
YEAR = 2026
DLAT = 1 / 110_574.0  # 1m


def _units(seed: int = 0, cheap: str | None = None, cheap_by: float = 0.0) -> pd.DataFrame:
    """구 2곳에 단지 격자(100m 간격). 가격 = 위치 효과(동쪽으로 갈수록 비쌈) × 세대수 효과 × 평형 효과, 잡음 조금."""
    rng = np.random.default_rng(seed)
    rows = []
    for gu, lat0 in (("11110", 37.55), ("11140", 37.60)):
        for i in range(12):
            for j in range(6):
                aid = f"{gu}-{i}-{j}"
                hh = float(rng.choice([150, 400, 1000, 2500]))
                loc = 0.002 * i  # 100m당 +0.2%
                for g, gfx in (("59", 0.0), ("84", -0.1)):
                    lp = 7.0 + loc + 0.15 * math.log(hh) + gfx + rng.normal(0, 0.005)
                    if aid == cheap:
                        lp += math.log(1 + cheap_by)
                    rows.append({
                        "apt_id": aid, "area_group": g, "ppm": math.exp(lp), "n": 5.0, "sgg_cd": gu, "dong": f"{gu}-d{i // 4}",
                        "built": 2006.0, "hh": hh, "sd": 500.0, "hl": 2.0, "el": 300.0, "ac": 100.0, "cm": 2.0,
                        "lat": lat0 + j * 100 * DLAT, "lon": 127.0 + i * 100 / (111_320.0 * math.cos(math.radians(37.55))),
                    })
    return pd.DataFrame(rows)


def test_recovers_household_effect_and_fair_units_are_near_zero():
    out, _, fit = condition_value(_units(), YEAR, CFG)
    assert abs(fit["beta"]["log_hh"] - 0.15) < 0.02
    assert abs(fit["beta"]["g84"] - (-0.1)) < 0.02
    # 위치 효과가 매끄럽고 조건을 고쳤으니 대부분 단위가 2% 안
    assert (np.abs(np.expm1(out["vr"])) < 0.02).mean() > 0.9


def test_cheap_complex_shows_negative_value_and_neighbors_stay_fair():
    u = _units(cheap="11110-6-3", cheap_by=-0.2)
    out, comps, _ = condition_value(u, YEAR, CFG, top=4)
    v = np.expm1(out.loc[("11110-6-3", "59"), "vr"])
    assert -0.23 < v < -0.17
    # 이웃 단지는 싼 단지 하나 때문에 크게 흔들리지 않는다
    assert abs(np.expm1(out.loc[("11110-5-3", "59"), "vr"])) < 0.06
    # 비교 단위에는 자기 단지(다른 평형 포함)가 없고, 몫은 0~1
    rows = comps[("11110-6-3", "59")]
    assert rows and all(r[0] != "11110-6-3" for r in rows)
    assert all(0 < r[5] <= 1 for r in rows)
    # 조건 보정 배수: 같은 평형·같은 조건이면 세대수 차이만큼 (exp(0.15 × log 비))
    for aid, g, _, _, fa, _ in rows:
        hh_i = u.loc[(u.apt_id == "11110-6-3") & (u.area_group == "59"), "hh"].iloc[0]
        hh_j = u.loc[(u.apt_id == aid) & (u.area_group == g), "hh"].iloc[0]
        gfx = 0.1 if g == "84" else 0.0  # 84형 → 59형으로 고치면 ㎡당 +10%
        assert abs(math.log(fa) - (0.15 * math.log(hh_i / hh_j) + gfx)) < 0.03


def test_other_gu_neighbors_are_not_used():
    u = _units()
    # 두 번째 구 단지 하나를 첫 번째 구 단지 바로 옆(10m)으로 옮겨도(가격은 그대로) 첫 번째 구 단지 결과는 같다.
    # (조건 계수는 서울 전체 회귀라 가격을 바꾸면 조금 움직이므로, 위치만 옮겨 주변 평균만 본다)
    base, _, _ = condition_value(u, YEAR, CFG)
    m = u["apt_id"] == "11140-0-0"
    u.loc[m, "lat"] = u.loc[u["apt_id"] == "11110-0-0", "lat"].iloc[0] + 10 * DLAT
    u.loc[m, "lon"] = u.loc[u["apt_id"] == "11110-0-0", "lon"].iloc[0]
    moved, comps, _ = condition_value(u, YEAR, CFG, top=4)
    assert abs(moved.loc[("11110-0-0", "59"), "vr"] - base.loc[("11110-0-0", "59"), "vr"]) < 1e-9
    assert all(r[0].startswith("11110") for r in comps[("11110-0-0", "59")])
    # 같은 구라면 바로 옆 단지가 가장 큰 몫을 받는다
    cfg = {**CFG, "same_gu_only": False}
    _, comps2, _ = condition_value(u, YEAR, cfg, top=4)
    assert comps2[("11110-0-0", "59")][0][0] == "11140-0-0"


def test_accuracy_labels_and_effects():
    out, _, fit = condition_value(_units(), YEAR, CFG)
    acc = accuracy(out["vr"], pd.Series(5.0, index=out.index))
    assert acc["units"] == len(out) and acc["median"] < 0.02 and acc["by_n"][0][0] == "5~9건"
    sh = label_shares(pd.Series(np.log([0.7, 0.85, 1.0, 1.15, 1.3])), CFG["label"])
    assert sh == {"많이 낮음": 0.2, "낮은 편": 0.2, "비슷함": 0.2, "높은 편": 0.2, "많이 높음": 0.2}
    eff = dict(effects(fit, CFG, YEAR))
    assert abs(eff["세대수 300 → 1,000세대"] - (math.exp(0.15 * math.log(1000 / 300)) - 1)) < 0.03
    assert abs(eff["전용 59형 → 84형(㎡당)"] - (math.exp(-0.1) - 1)) < 0.02


# ---- 같은 평형끼리 비교 (v0.20, 2026-12-17 사용자 요청: "조건 대비 가격을 비교할 때 같은 평형대로 비교해 주세요") ----
SG = {**CFG, "same_group": True, "group_prior": 3}


def _units_gap(seed: int = 1) -> pd.DataFrame:
    """_units와 같은 격자인데 84형의 ㎡당 할인이 동네마다 다르다: 서쪽(i < 6) −20%, 동쪽 0%. 서울 평균(−10%)으로 고치면 쏠린다."""
    u = _units(seed)
    i = u["apt_id"].str.split("-").str[1].astype(int)
    west = (u["area_group"] == "84") & (i < 6)
    east = (u["area_group"] == "84") & (i >= 6)
    u.loc[west, "ppm"] *= math.exp(-0.1)
    u.loc[east, "ppm"] *= math.exp(0.1)
    return u


def test_same_group_uses_only_same_area_group_and_removes_local_gap():
    u = _units_gap()
    i = u["apt_id"].str.split("-").str[1].astype(int).to_numpy()
    far = (i <= 2) | (i >= 9)  # 동네 경계(i = 5·6)에서 300m 넘게 떨어진 단지
    old, _, _ = condition_value(u, YEAR, CFG)
    new, comps, fit = condition_value(u, YEAR, SG, top=4)
    key = pd.MultiIndex.from_frame(u[["apt_id", "area_group"]])
    e_old = np.abs(np.expm1(old.loc[key, "vr"].to_numpy()))[far]
    e_new = np.abs(np.expm1(new.loc[key, "vr"].to_numpy()))[far]
    # 모든 평형을 섞어 서울 평균 평형 차이로 고치면 동네마다 ±5% 안팎 쏠리고, 같은 평형끼리면 거의 0
    assert np.median(e_old) > 0.03
    assert np.median(e_new) < 0.01
    # 비교 단위는 모두 같은 평형, 조건 계수는 그대로 잡힌다
    assert all(r[1] == g for (_, g), rows in comps.items() for r in rows)
    assert abs(fit["beta"]["log_hh"] - 0.15) < 0.02 and fit["same_group"] is True
    # 같은 평형만 비교하므로 조건 보정 배수에는 평형 차이가 없다 (세대수 차이만)
    for aid, g, _, _, fa, _ in comps[("11110-1-3", "84")]:
        hh_i = u.loc[(u.apt_id == "11110-1-3") & (u.area_group == "84"), "hh"].iloc[0]
        hh_j = u.loc[(u.apt_id == aid) & (u.area_group == g), "hh"].iloc[0]
        assert abs(math.log(fa) - 0.15 * math.log(hh_i / hh_j)) < 0.03


def test_same_group_without_nearby_same_group_uses_gu_group_average():
    u = _units()
    # 114형은 첫 번째 구 서쪽 끝과 동쪽 끝(1,100m 떨어짐, 1km 넘으면 무게 0) 두 단지에만 있다. ㎡당 59형보다 −15%
    extra = []
    for aid in ("11110-0-0", "11110-11-5"):
        r = u[(u.apt_id == aid) & (u.area_group == "59")].iloc[0].to_dict()
        r.update(area_group="114", ppm=r["ppm"] * math.exp(-0.15))
        extra.append(r)
    u = pd.concat([u, pd.DataFrame(extra)], ignore_index=True)
    out, comps, _ = condition_value(u, YEAR, SG, top=4)
    for aid in ("11110-0-0", "11110-11-5"):
        row = out.loc[(aid, "114")]
        assert row["ws"] == 0 and row["prior"] == 1  # 주변에 같은 평형이 없어 구의 같은 평형 평균만 쓴다
        assert comps[(aid, "114")] == []
        # 구의 114형 평균(다른 한 단지)으로 맞혀 위치 차이(1,100m × 0.2%/100m ≈ 2%)와 세대수 보정 오차 안
        assert abs(np.expm1(row["vr"])) < 0.06
