"""지금 기준 가격(추정): 지금 집을 사려는 사람에게 맞춘 단위(단지 × 면적 그룹) 가격. 설명과 검증은 docs/now_price.md

왜 바꿨나 (사용자 요청, 2026-12-15)
- 최근 12개월 중위가는 12개월 동안의 거래를 한데 모은 값이라, 가격이 움직이는 동안에는 지금 시세와 어긋난다.
  2025-12 → 2026-11 서울 같은 단지 기준 가격이 약 14% 올라, 12개월 중위가는 바로 다음 두 달 실제 거래보다 중위 8% 낮았다.

계산
1. 달별 가격 흐름(같은 단지끼리 비교): 기준일 전 index_months개월 거래로
   log(㎡당 가격) = 단위 효과 + 구×달 효과 를 맞춘다(두 방향 고정효과, 교대로 평균 빼기).
   두 달 이상에 거래가 있는 단위만 쓴다. 단위 효과가 단지·면적 차이를 흡수하므로 달 효과는 "같은 단위 가격의 달별 변화"다.
   서울 전체도 같은 방법으로 달 효과를 구한다.
2. 구 안 표본이 min_month_n보다 적은 달은 서울 달 효과 + 그 구의 평균 차이로 대신한다(거래가 적은 달의 흔들림을 막음).
3. 기준 달: 기준일이 속한 달의 바로 앞 달(서울 표본이 target_min_n보다 적으면 그 앞 달). 기준일이 속한 달은
   신고 기한(계약 후 30일) 때문에 거래가 덜 모여 있어 달 효과가 흔들린다.
4. 보정 배수 = exp(구 효과(기준 달) − 구 효과(거래 달)). 기준 달보다 뒤에 계약한 거래는 보정하지 않는다(배수 1).
5. 지금 기준 가격 = 최근 12개월 거래 중 가장 최근 last_trades건(가장 최근 거래에서 max_gap_months개월 안의 거래만)의
   보정 ㎡당 가격 중위값 × 기준 면적. 오래된 거래를 구 흐름으로 크게 끌어올려 최근 실제 거래를 덮지 않게 하려고
   가장 최근 거래와 멀리 떨어진 거래는 쓰지 않는다.
   기준 면적은 그 단위의 최근 12개월 거래 전용면적 중위값이다. 한 면적 그룹에 크기가 다른 타입이 섞여 있으면
   (예: 전용 13㎡와 30㎡) 최근 몇 건이 어느 타입이냐에 따라 가격이 크게 흔들리므로 ㎡당 가격으로 맞춘 뒤 대표 크기로 바꾼다.
   가장 최근 거래가 stale_days보다 오래됐으면 표시한다(오래된 거래일수록 추정 오차가 크다).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

UNIT = ["apt_id", "area_group"]
DEFAULTS = {
    "last_trades": 3,
    "max_gap_months": 3,
    "index_months": 24,
    "min_month_n": 10,
    "target_min_n": 300,
    "stale_days": 183,
}


def now_config(cfg: dict | None) -> dict:
    """config/metrics.yaml의 now_price (없는 값은 기본값)."""
    return {**DEFAULTS, **((cfg or {}).get("now_price") or {})}


def month_no(dates: pd.Series) -> np.ndarray:
    """달 번호 = 연 × 12 + 월 − 1."""
    return (dates.dt.year * 12 + dates.dt.month - 1).to_numpy(dtype="int64")


def month_label(mi: int) -> str:
    return f"{mi // 12}-{mi % 12 + 1:02d}"


def twfe(y: np.ndarray, unit: np.ndarray, cell: np.ndarray, iters: int = 2000, tol: float = 1e-10) -> np.ndarray:
    """y = 단위 효과[unit] + 칸 효과[cell]를 교대로 평균을 빼서 맞추고 칸 효과를 돌려준다.

    unit·cell은 0부터 시작하는 정수 번호(모든 번호에 관측이 하나 이상). 칸 효과는 단위 효과와의 상수 차이만큼 정해지지 않으므로
    같은 연결 묶음 안의 차이만 뜻이 있다(같은 구 안 달끼리의 차이).
    """
    cu = np.bincount(unit).astype(float)
    cc = np.bincount(cell).astype(float)
    ue = np.bincount(unit, weights=y) / cu
    ce = np.zeros(len(cc))
    for _ in range(iters):
        new = np.bincount(cell, weights=y - ue[unit], minlength=len(cc)) / cc
        ue = np.bincount(unit, weights=y - new[cell], minlength=len(cu)) / cu
        done = np.max(np.abs(new - ce)) < tol
        ce = new
        if done:
            break
    return ce


def month_effects(trades_f: pd.DataFrame, as_of: pd.Timestamp, ncfg: dict) -> tuple[pd.DataFrame, int | None]:
    """구×달 효과 표(sgg_cd, mi, eff, n, s_eff, s_n, filled)와 기준 달 번호.

    trades_f는 집계 대상 거래(metrics.apply_filters 뒤). 기준일 전 index_months개월만 쓴다.
    """
    end = pd.Timestamp(as_of).normalize()
    start = end - pd.DateOffset(months=int(ncfg["index_months"]))
    d = trades_f[((trades_f["deal_date"] > start) & (trades_f["deal_date"] <= end)).to_numpy()]
    cols = ["sgg_cd", "mi", "eff", "n", "s_eff", "s_n", "filled"]
    if d.empty:
        return pd.DataFrame(columns=cols), None
    mi = month_no(d["deal_date"])
    unit = d.groupby(UNIT, observed=True, sort=False).ngroup().to_numpy()
    # 두 달 이상에 거래가 있는 단위만 (한 달에만 거래된 단위는 달 사이 변화를 알려 주지 않는다)
    first = pd.Series(mi).groupby(unit).transform("min").to_numpy()
    last = pd.Series(mi).groupby(unit).transform("max").to_numpy()
    keep = first < last
    if not keep.any():
        return pd.DataFrame(columns=cols), None
    y = np.log(d["price_per_m2"].to_numpy(dtype=float)[keep])
    gu = d["sgg_cd"].astype(str).to_numpy()[keep]
    mi = mi[keep]
    _, unit = np.unique(unit[keep], return_inverse=True)

    # 서울 전체 달 효과
    s_months, s_cell = np.unique(mi, return_inverse=True)
    s_eff = twfe(y, unit, s_cell)
    s_n = np.bincount(s_cell)
    seoul = pd.DataFrame({"mi": s_months, "s_eff": s_eff, "s_n": s_n})

    # 구×달 효과 (단위는 한 구에만 속하므로 구마다 따로 맞춘 것과 같다)
    cell_key = pd.MultiIndex.from_arrays([gu, mi])
    codes, uniq = pd.factorize(cell_key)
    g_eff = twfe(y, unit, codes)
    g_n = np.bincount(codes)
    tab = pd.DataFrame({"sgg_cd": uniq.get_level_values(0), "mi": uniq.get_level_values(1).astype("int64"),
                        "g_eff": g_eff, "n": g_n})

    # 모든 구 × 모든 달 칸을 만들고, 표본이 적거나 없는 칸은 서울 효과 + 구 평균 차이로 채운다
    grid = pd.MultiIndex.from_product([sorted(set(gu)), s_months], names=["sgg_cd", "mi"]).to_frame(index=False)
    tab = grid.merge(tab, on=["sgg_cd", "mi"], how="left").merge(seoul, on="mi", how="left")
    tab["n"] = tab["n"].fillna(0).astype("int64")
    ok = tab["n"] >= int(ncfg["min_month_n"])
    diff = (tab["g_eff"] - tab["s_eff"]).where(ok)
    w = tab["n"].where(ok, 0).astype(float)
    num = (diff.fillna(0) * w).groupby(tab["sgg_cd"]).sum()
    den = w.groupby(tab["sgg_cd"]).sum()
    c = (num / den.where(den > 0)).fillna(0.0)
    fill = tab["s_eff"] + tab["sgg_cd"].map(c)
    tab["eff"] = tab["g_eff"].where(ok, fill)
    tab["filled"] = ~ok
    tab["s_n"] = tab["s_n"].astype("int64")

    end_mi = end.year * 12 + end.month - 1
    cand = seoul[(seoul["s_n"] >= int(ncfg["target_min_n"])) & (seoul["mi"] < end_mi)]
    target = int(cand["mi"].max()) if not cand.empty else int(seoul["mi"].max())
    return tab[cols], target


def adjust_factors(gu: pd.Series, mi: np.ndarray, eff: pd.DataFrame, target: int | None) -> np.ndarray:
    """거래(구, 달)마다 기준 달로 옮기는 보정 배수. 기준 달보다 뒤거나 효과를 모르면 1."""
    if target is None or eff.empty:
        return np.ones(len(mi))
    e = eff.set_index(["sgg_cd", "mi"])["eff"]
    g = gu.astype(str).to_numpy()
    at_trade = e.reindex(pd.MultiIndex.from_arrays([g, mi])).to_numpy(dtype=float)
    at_target = e.reindex(pd.MultiIndex.from_arrays([g, np.full(len(mi), target)])).to_numpy(dtype=float)
    f = np.exp(at_target - at_trade)
    f[(mi > target) | ~np.isfinite(f)] = 1.0
    return f


def now_prices(trades_f: pd.DataFrame, as_of: pd.Timestamp, window: tuple[pd.Timestamp, pd.Timestamp],
               eff: pd.DataFrame, target: int | None, ncfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """단위별 지금 기준 가격과 쓴 거래.

    돌려주는 값
    - units: 색인 UNIT, 열 now(만원), now_n(쓴 거래 수), now_ppm(보정 ㎡당 가격 중위), ref_area(기준 면적),
      now_first·now_last(쓴 거래의 가장 이른·늦은 계약일), stale
    - used: 쓴 거래 (UNIT, deal_date, floor, price, area_m2, factor, adj(그 거래 면적 그대로 보정한 가격))
    """
    lo, hi = window
    w = trades_f[((trades_f["deal_date"] > lo) & (trades_f["deal_date"] <= hi)).to_numpy()]
    if w.empty:
        empty = pd.DataFrame(columns=["now", "now_n", "now_ppm", "ref_area", "now_first", "now_last", "stale"],
                             index=pd.MultiIndex.from_tuples([], names=UNIT))
        return empty, pd.DataFrame(columns=[*UNIT, "deal_date", "floor", "price", "area_m2", "factor", "adj"])
    # 같은 날 거래는 가격이 높은 쪽부터(결과가 늘 같도록)
    w = w.sort_values(["deal_date", "price"], ascending=[False, False], kind="mergesort")
    # 가장 최근 거래에서 max_gap_months개월 안의 거래만 (그중 최근 last_trades건)
    latest = w.groupby(UNIT, observed=True, sort=False)["deal_date"].transform("max")
    near = w[(w["deal_date"] >= latest - pd.DateOffset(months=int(ncfg["max_gap_months"]))).to_numpy()]
    used = near.groupby(UNIT, observed=True, sort=False).head(int(ncfg["last_trades"])).copy()
    used["factor"] = adjust_factors(used["sgg_cd"], month_no(used["deal_date"]), eff, target)
    used["adj"] = used["price"].astype(float) * used["factor"]
    used["adj_ppm"] = used["price_per_m2"].astype(float) * used["factor"]
    g = used.groupby(UNIT, observed=True)
    ref_area = w.groupby(UNIT, observed=True)["area_m2"].median()
    now_ppm = g["adj_ppm"].median()
    units = pd.DataFrame({
        "now": now_ppm * ref_area.reindex(now_ppm.index),
        "now_n": g.size(),
        "now_ppm": now_ppm,
        "ref_area": ref_area.reindex(now_ppm.index),
        "now_first": g["deal_date"].min(),
        "now_last": g["deal_date"].max(),
    })
    stale_before = pd.Timestamp(as_of).normalize() - pd.Timedelta(days=int(ncfg["stale_days"]))
    units["stale"] = units["now_last"] < stale_before
    keep = [*UNIT, "deal_date", "floor", "price", "area_m2", "factor", "adj"]
    return units, used[[c for c in keep if c in used.columns]].reset_index(drop=True)


def index_change(eff: pd.DataFrame, target: int | None, months: int = 12) -> dict:
    """기준 달까지 months개월 사이 같은 단지 기준 가격 변화: {'seoul': x, 'gu': {code: x}}."""
    if target is None or eff.empty:
        return {"seoul": None, "gu": {}}
    e = eff.set_index(["sgg_cd", "mi"])["eff"]
    out = {}
    for code in sorted(eff["sgg_cd"].unique()):
        a, b = e.get((code, target - months)), e.get((code, target))
        out[str(code)] = None if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)) else float(math.exp(b - a) - 1)
    s = eff.drop_duplicates("mi").set_index("mi")["s_eff"]
    a, b = s.get(target - months), s.get(target)
    seoul = None if a is None or b is None else float(math.exp(b - a) - 1)
    return {"seoul": seoul, "gu": out}


# ---------------------------------------------------------------- 과거 검증

def evaluate(trades_f: pd.DataFrame, t: pd.Timestamp, ncfg: dict, window_months: int = 12, hold_months: int = 2) -> dict:
    """시점 t까지의 거래만으로 단위 가격을 여러 방식으로 추정하고, t 뒤 hold_months개월 실제 거래(단위별 중위가)와 견준다.

    방식: med12(최근 12개월 중위가, 지난 방식), med3(최근 3개월 중위가, 없으면 12개월), last1(가장 최근 거래 1건),
    now(이 모듈: 최근 last_trades건 보정 중위), now5(최근 5건 보정 중위)
    """
    t = pd.Timestamp(t).normalize()
    known = trades_f[(trades_f["deal_date"] <= t).to_numpy()]
    win = (t - pd.DateOffset(months=window_months), t)
    w12 = known[(known["deal_date"] > win[0]).to_numpy()]
    fut = trades_f[((trades_f["deal_date"] > t) & (trades_f["deal_date"] <= t + pd.DateOffset(months=hold_months))).to_numpy()]
    actual = fut.groupby(UNIT, observed=True)["price"].median().astype(float)
    eff, target = month_effects(known, t, ncfg)

    g = w12.groupby(UNIT, observed=True)
    med12 = g["price"].median().astype(float)
    w3 = w12[(w12["deal_date"] > t - pd.DateOffset(months=3)).to_numpy()]
    med3 = w3.groupby(UNIT, observed=True)["price"].median().astype(float).combine_first(med12)
    last1 = w12.sort_values("deal_date", kind="mergesort").groupby(UNIT, observed=True)["price"].last().astype(float)
    now_u, _ = now_prices(known, t, win, eff, target, ncfg)
    now5_u, _ = now_prices(known, t, win, eff, target, {**ncfg, "last_trades": 5})
    est = pd.DataFrame({"med12": med12, "med3": med3, "last1": last1, "now": now_u["now"].astype(float),
                        "now5": now5_u["now"].astype(float)})
    est = est.join(actual.rename("actual"), how="inner")
    detail = est.join(now_u[["now_n", "now_last"]])
    detail["age_days"] = (t - detail["now_last"]).dt.days
    rows = {}
    for m in ["med12", "med3", "last1", "now", "now5"]:
        e = np.log(est[m] / est["actual"]).dropna()
        rows[m] = {
            "units": int(len(e)),
            "bias": float(e.median()),
            "mdape": float(e.abs().median()),
            "within5": float((e.abs() <= math.log(1.05)).mean()),
            "p90": float(e.abs().quantile(0.9)),
        }
    detail["err"] = np.log(detail["now"] / detail["actual"]).abs()
    return {"t": t, "target": target, "methods": rows, "detail": detail[["now_n", "age_days", "err"]]}
