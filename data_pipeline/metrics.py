"""정제 테이블 → 단지·구·서울 지표.

용어
- 단위(unit): 단지(apt_id) × 면적 그룹(area_group). 목록과 상세의 기본 단위다.
- 기준일(as_of): 데이터 수집일(KST). 최근 12개월 = (기준일 − 12개월, 기준일].
- 5년·10년 전 창: 최근 12개월 창을 정확히 5년·10년 앞으로 옮긴 기간.

계산 규칙 (config/metrics.yaml, 자세한 설명은 docs/metrics.md)
- 집계 대상: 해제 거래 제외, 직거래 제외(표시만), 토지임대부 제외
- 가격 지표는 모두 중위값
- 상승률(CAGR): (최근 창 ㎡당 중위가 ÷ 과거 창 ㎡당 중위가)^(1/년수) − 1.
  두 창 모두 거래가 min_cagr_n 이상일 때만 계산한다.
- 구·서울 상승률은 같은 단지끼리 비교한다: 두 창에 모두 거래가 min_cagr_n건 이상인 단위마다 상승 배수를 구하고
  그 중위값("가운데 단지")을 쓴다. 구·서울 전체 거래의 중위가는 어느 지역·단지가 많이 거래됐는지에 따라 흔들린다
  (예: 2025-10 토지거래허가구역 지정 뒤 고가 지역 거래 비중이 줄어 서울 전체 중위가는 1년 새 내렸지만 같은 단지끼리는 올랐다).
- 전고점: 분기마다 "그 분기까지 4개 분기(12개월) 이동 중위가"를 구해 그 최댓값. 현재 위치 = 지금 기준 가격 ÷ 최댓값 − 1
  (v0.8~. 그 전에는 마지막 분기 이동 중위가를 썼는데, 값이 오를 때 늦게 따라와 전고점 근처에서 거래되는 단지도 한참 낮아 보였다)
- 전세가율: 같은 단지·같은 전용면적(1㎡ 단위로 내림)끼리 최근 12개월 신규 전세(월세 0) 보증금 중위값 ÷ 매매 중위가.
  서로 다른 면적의 전세가와 매매가는 섞지 않는다. 한 단위에 면적이 여러 개면 면적별 전세가율을 매매 거래 수로 가중평균한다.
- 과거 창: 최근 12개월 창을 k년(0~history.max_years) 앞으로 옮긴 창 k. 아래 지표는 모두 이 창으로 계산한다.
  · 1·2·3년 누적 변화 = 최근 창 ㎡당 중위가 ÷ k년 전 창 ㎡당 중위가 − 1 (두 창 모두 min_cagr_n건 이상)
  · 구 대비 상대 위치 = 단위 ㎡당 중위가 ÷ 구 기준값. 구 기준값은 최근 창 구 ㎡당 중위가(모든 면적)를
    같은 단지 기준 상승 배수로 과거 창까지 되돌린 값. 현재 값과 직전 5·10년(k=1~5, 1~10) 평균
  · 전세가율 과거 평균 = 창 k마다 같은 면적끼리 구한 전세가율의 직전 5·10년 평균
  직전 평균은 값이 있는 창이 history.min_years_5 / min_years_10개 이상일 때만 낸다.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from .now_price import index_change, month_effects, now_config, now_prices
from .settings import load_config

log = logging.getLogger(__name__)

UNIT = ["apt_id", "area_group"]
WINDOW_YEARS = {"recent": 0, "y5": 5, "y10": 10}


def metric_config() -> dict:
    return load_config("metrics")


def _empty_unit_frame(columns: list[str]) -> pd.DataFrame:
    """단위(단지×면적) 색인을 가진 빈 표 — join할 때 색인 이름이 맞아야 한다."""
    return pd.DataFrame(columns=columns, index=pd.MultiIndex.from_tuples([], names=UNIT))


def apply_filters(trades: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """집계 대상 거래만 남긴다."""
    f = cfg["filters"]
    keep = pd.Series(True, index=trades.index)
    if f.get("exclude_cancelled", True):
        keep &= ~trades["is_cancelled"].astype(bool)
    if not f.get("include_direct", False):
        keep &= ~trades["is_direct"].astype(bool)
    if f.get("exclude_land_lease", True):
        keep &= ~trades["is_land_lease"].astype(bool)
    return trades[keep.to_numpy()]


def make_windows(as_of: pd.Timestamp, months: int) -> dict[str, tuple[pd.Timestamp, pd.Timestamp]]:
    """{이름: (시작(미포함), 끝(포함))}. 달력 기준 months개월 창을 5·10년 앞으로 옮긴다."""
    end = pd.Timestamp(as_of).normalize()
    out = {}
    for name, years in WINDOW_YEARS.items():
        e = end - pd.DateOffset(years=years)
        out[name] = (e - pd.DateOffset(months=months), e)
    return out


def in_window(dates: pd.Series, win: tuple[pd.Timestamp, pd.Timestamp]) -> pd.Series:
    return (dates > win[0]) & (dates <= win[1])


def quarter_index(dates: pd.Series) -> pd.Series:
    return (dates.dt.year * 4 + (dates.dt.month - 1) // 3).astype("int64")


def quarter_label(qi: int) -> str:
    return f"{qi // 4}Q{qi % 4 + 1}"


def cagr(now: pd.Series, past: pd.Series, years: int, ok: pd.Series) -> pd.Series:
    ratio = now.astype("float64") / past.astype("float64")
    out = np.power(ratio, 1.0 / years) - 1.0
    return out.where(ok & (past > 0))


def window_stats(df: pd.DataFrame, windows: dict, by: list[str] | None) -> pd.DataFrame:
    """창별 거래 수, 중위가, ㎡당 중위가. by=None이면 전체 한 줄."""
    frames = []
    for name, win in windows.items():
        sub = df[in_window(df["deal_date"], win).to_numpy()]
        if by:
            agg = sub.groupby(by, observed=True).agg(
                n=("price", "size"), med=("price", "median"), ppm=("price_per_m2", "median")
            )
        else:
            agg = pd.DataFrame(
                {"n": [len(sub)], "med": [sub["price"].median()], "ppm": [sub["price_per_m2"].median()]}
            )
        agg.columns = [f"{c}_{name}" for c in agg.columns]
        frames.append(agg)
    out = pd.concat(frames, axis=1)
    for name in windows:
        out[f"n_{name}"] = out[f"n_{name}"].fillna(0).astype("int64")
    return out


def add_cagr(stats: pd.DataFrame, min_n: int) -> pd.DataFrame:
    for name, years in (("y5", 5), ("y10", 10)):
        ok = (stats["n_recent"] >= min_n) & (stats[f"n_{name}"] >= min_n)
        stats[f"cagr_{name}"] = cagr(stats["ppm_recent"], stats[f"ppm_{name}"], years, ok)
    return stats


def complex_info(trades: pd.DataFrame) -> pd.DataFrame:
    """단지 기본 정보: 가장 최근 거래의 이름·주소, 가장 흔한 건축년도."""
    latest = trades.sort_values("deal_date").groupby("apt_id").agg(
        name=("apt_name", "last"), dong=("umd_name", "last"), jibun=("jibun", "last"),
        road=("road_name", "last"), sgg_cd=("sgg_cd", "last"), gu=("gu_name", "last"),
    )
    by_year = trades.dropna(subset=["build_year"]).groupby(["apt_id", "build_year"]).size().reset_index(name="cnt")
    built = by_year.sort_values(["apt_id", "cnt", "build_year"], ascending=[True, False, False]).drop_duplicates("apt_id")
    latest["built"] = built.set_index("apt_id")["build_year"]
    return latest


def rolling_peak(trades_f: pd.DataFrame, last_qi: int, min_n: int) -> pd.DataFrame:
    """단위별 4개 분기 이동 중위가의 최댓값(전고점)과 마지막 분기 값."""
    base = trades_f[UNIT + ["price"]].copy()
    base["qi"] = quarter_index(trades_f["deal_date"]).to_numpy()
    parts = []
    for k in range(4):  # 각 거래는 자신이 속한 분기부터 3개 분기 뒤까지의 이동 창에 들어간다
        p = base.copy()
        p["end"] = p["qi"] + k
        parts.append(p)
    ex = pd.concat(parts, ignore_index=True)
    ex = ex[ex["end"] <= last_qi]
    roll = ex.groupby(UNIT + ["end"], observed=True).agg(n=("price", "size"), med=("price", "median")).reset_index()
    roll = roll[roll["n"] >= min_n]
    if roll.empty:
        return _empty_unit_frame(["peak_qi", "peak", "roll_now", "dd"])
    peak = roll.loc[roll.groupby(UNIT, observed=True)["med"].idxmax(), UNIT + ["end", "med"]]
    peak = peak.rename(columns={"end": "peak_qi", "med": "peak"}).set_index(UNIT)
    now = roll[roll["end"] == last_qi].set_index(UNIT)["med"].rename("roll_now")
    out = peak.join(now, how="left")
    out["dd"] = out["roll_now"] / out["peak"] - 1
    return out


def series(trades_f: pd.DataFrame, freq: str) -> pd.DataFrame:
    """단위별 분기(q) 또는 연(y) 중위가와 거래 수."""
    t = trades_f[UNIT + ["price"]].copy()
    t["p"] = quarter_index(trades_f["deal_date"]).to_numpy() if freq == "q" else trades_f["deal_date"].dt.year.to_numpy()
    return t.groupby(UNIT + ["p"], observed=True).agg(med=("price", "median"), n=("price", "size")).reset_index()


def area_series(trades_f: pd.DataFrame, by: str | None) -> pd.DataFrame:
    """구(by='sgg_cd') 또는 서울 전체(by=None)의 분기별 ㎡당 중위가."""
    t = trades_f[["price_per_m2", "sgg_cd"]].copy()
    t["p"] = quarter_index(trades_f["deal_date"]).to_numpy()
    keys = ([by] if by else []) + ["p"]
    return t.groupby(keys, observed=True).agg(ppm=("price_per_m2", "median"), n=("price_per_m2", "size")).reset_index()


def attach_rent_ids(rents: pd.DataFrame, trades: pd.DataFrame) -> pd.DataFrame:
    """전월세 거래에 매매 단지 ID를 붙인다. aptSeq가 없으면 (시군구, 법정동, 지번)으로 매매 단지를 찾는다."""
    rents = rents.copy()
    has_seq = "apt_seq" in rents.columns and rents["apt_seq"].fillna("").ne("").any()
    if has_seq:
        rents["apt_id"] = rents["apt_seq"].where(rents["apt_seq"].fillna("").ne(""), rents["apt_id"])
        return rents
    key_cols = ["sgg_cd", "umd_name", "jibun"]
    lookup = (
        trades.groupby(key_cols + ["apt_id"], observed=True).size().reset_index(name="cnt")
        .sort_values("cnt", ascending=False).drop_duplicates(key_cols)
    )
    merged = rents.merge(lookup[key_cols + ["apt_id"]].rename(columns={"apt_id": "matched_id"}), on=key_cols, how="left")
    merged["apt_id"] = merged["matched_id"].fillna(merged["apt_id"])
    matched = merged["matched_id"].notna().mean() if len(merged) else 0
    log.info(f"전월세 → 매매 단지 매칭률 {matched:.1%}")
    return merged.drop(columns=["matched_id"])


def area_bucket(area: pd.Series, step: float) -> pd.Series:
    """전용면적을 step㎡ 단위로 내린 값. 같은 값끼리만 같은 평형으로 보고 전세가·매매가를 짝짓는다."""
    return (np.floor(area.astype(float) / step + 1e-9) * step).round(2)


def hist_windows(as_of: pd.Timestamp, months: int, max_years: int) -> list[tuple[int, tuple[pd.Timestamp, pd.Timestamp]]]:
    """[(k, (시작(미포함), 끝(포함)))]: 최근 months개월 창을 k년(0~max_years) 앞으로 옮긴 창들."""
    end = pd.Timestamp(as_of).normalize()
    out = []
    for k in range(max_years + 1):
        e = end - pd.DateOffset(years=k)
        out.append((k, (e - pd.DateOffset(months=months), e)))
    return out


def tag_windows(df: pd.DataFrame, wins) -> pd.DataFrame:
    """창에 든 행만 남기고 창 번호 k를 붙인다 (창이 겹치면 그 행은 창마다 한 번씩 나온다)."""
    parts = [df[in_window(df["deal_date"], win).to_numpy()].assign(k=k) for k, win in wins]
    return pd.concat(parts, ignore_index=True)


def window_table(df: pd.DataFrame, wins, by: list[str] | None) -> pd.DataFrame:
    """창 k별 거래 수·중위가·㎡당 중위가. 긴 표 by + [k, n, med, ppm]."""
    by = list(by or [])
    t = tag_windows(df[by + ["deal_date", "price", "price_per_m2"]], wins)
    return t.groupby(by + ["k"], observed=True).agg(
        n=("price", "size"), med=("price", "median"), ppm=("price_per_m2", "median")
    ).reset_index()


def _avg_years(wide: pd.DataFrame, ks: range, min_years: int) -> pd.Series:
    """창 k(열)들의 평균. 값이 있는 창이 min_years개 미만이면 NaN."""
    cols = [k for k in ks if k in wide.columns]
    if not cols:
        return pd.Series(np.nan, index=wide.index, dtype="float64")
    sub = wide[cols].astype("float64")
    return sub.mean(axis=1).where(sub.notna().sum(axis=1) >= min_years)


def short_changes(w: pd.DataFrame, by: list[str], years: list[int], min_n: int) -> pd.DataFrame:
    """최근 창 ㎡당 중위가 ÷ k년 전 창 ㎡당 중위가 − 1 (두 창 모두 min_n건 이상). 열 ch1, ch2 ..."""
    ok = w[w["n"] >= min_n]
    wide = ok.set_index(by + ["k"])["ppm"].unstack("k") if by else ok.set_index("k")["ppm"].to_frame().T
    out = pd.DataFrame(index=wide.index)
    for y in years:
        out[f"ch{y}"] = (wide[0] / wide[y] - 1) if (0 in wide.columns and y in wide.columns) else np.nan
    return out


def same_complex_index(unit_w: pd.DataFrame, unit_gu: pd.Series | None, min_n: int, max_years: int, min_units: int) -> pd.DataFrame:
    """같은 단지 기준 상승 배수 (구별 또는 서울 전체).

    최근 창(k=0)과 k년 전 창에 모두 거래가 min_n건 이상인 단위(단지 × 면적)마다 ㎡당 중위가 비율(최근 ÷ k년 전)을 구하고,
    그 중위값을 g_k로 쓴다 — "그 구(서울)의 가운데 단지가 k년 동안 몇 배가 됐나".
    구·서울 전체 거래의 중위가와 달리 어느 지역·단지가 많이 거래됐는지(거래 구성)가 바뀌어도 흔들리지 않는다.
    단위가 min_units개 미만인 k는 비운다. k=0은 1.
    반환: [sgg_cd(구별일 때), k, g, units]
    """
    w = unit_w[unit_w["n"] >= min_n][UNIT + ["k", "ppm"]]
    now = w[w["k"] == 0][UNIT + ["ppm"]].rename(columns={"ppm": "ppm0"})
    pair = w[w["k"] > 0].merge(now, on=UNIT)
    pair["ratio"] = pair["ppm0"] / pair["ppm"]
    by: list[str] = []
    if unit_gu is not None:
        pair["sgg_cd"] = pair["apt_id"].map(unit_gu).astype("string")
        by = ["sgg_cd"]
    agg = pair.groupby(by + ["k"])["ratio"].agg(g="median", units="size").reset_index()
    agg.loc[agg["units"] < min_units, "g"] = np.nan
    keys = agg[by].drop_duplicates() if by else pd.DataFrame(index=[0])
    grid = keys.merge(pd.DataFrame({"k": range(max_years + 1)}), how="cross")
    out = grid.merge(agg, on=by + ["k"], how="left")
    out.loc[out["k"] == 0, "g"] = 1.0
    out["units"] = out["units"].fillna(0).astype(int)
    return out[by + ["k", "g", "units"]]


def index_changes(ix: pd.DataFrame, years: list[int]) -> dict:
    """같은 단지 기준 변화: ch{y} = g_y − 1 (누적), cagr_y5·y10 = g^(1/년) − 1."""
    g = ix.set_index("k")["g"]
    get = lambda k: float(g.get(k, np.nan))  # noqa: E731
    out = {f"ch{y}": get(y) - 1 for y in years}
    for y in (5, 10):
        out[f"cagr_y{y}"] = get(y) ** (1 / y) - 1
    return out


def relative_position(
    unit_w: pd.DataFrame, gu_w: pd.DataFrame, gu_ix: pd.DataFrame, unit_gu: pd.Series, min_n: int, hcfg: dict
) -> pd.DataFrame:
    """구 대비 상대 위치 = 단위 ㎡당 중위가 ÷ 구 기준값.

    - 구 기준값(창 k) = 최근 창의 구 ㎡당 중위가(모든 면적) ÷ 구의 같은 단지 기준 상승 배수 g_k
      (과거 창에 구 전체 거래 중위가를 쓰지 않는 것은 거래 구성 변화의 영향을 빼려는 것)
    - 그래서 현재 ÷ k년 전 상대 위치 = (1 + 이 단위 k년 상승률) ÷ (1 + 구 가운데 단지 k년 상승률)
    - 현재(rel_now)와 직전 5·10년(k=1~5, 1~10) 평균. 단위 거래가 min_n건 이상인 창만 쓴다.
    """
    w = unit_w[unit_w["n"] >= min_n].copy()
    w["sgg_cd"] = w["apt_id"].map(unit_gu).astype("string")
    g0 = gu_w[gu_w["k"] == 0][["sgg_cd", "ppm"]].rename(columns={"ppm": "gu_ppm0"})
    g0["sgg_cd"] = g0["sgg_cd"].astype("string")
    ix = gu_ix[["sgg_cd", "k", "g"]].copy()
    ix["sgg_cd"] = ix["sgg_cd"].astype("string")
    w = w.merge(g0, on="sgg_cd", how="left").merge(ix, on=["sgg_cd", "k"], how="left")
    w["rel"] = w["ppm"] * w["g"] / w["gu_ppm0"]
    rel = w.set_index(UNIT + ["k"])["rel"].unstack("k")
    out = pd.DataFrame(index=rel.index)
    out["rel_now"] = rel[0] if 0 in rel.columns else np.nan
    out["rel_avg5"] = _avg_years(rel, range(1, 6), int(hcfg.get("min_years_5", 3)))
    out["rel_avg10"] = _avg_years(rel, range(1, 11), int(hcfg.get("min_years_10", 5)))
    return out


def jeonse_history(
    rents: pd.DataFrame | None, trades: pd.DataFrame, trades_f: pd.DataFrame, wins, jcfg: dict, min_jn: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """같은 단지·같은 전용면적끼리 창 k별 전세가율.

    - 전세: 전세(월세 0). jcfg["exclude_renewal"]이면 갱신 계약을 뺀다(계약구분이 빈 거래는 포함 — 2021년 무렵 이전은 모두 빈 값).
    - 매매: 집계 대상 매매(trades_f).
    - 면적: 전용면적을 jcfg["area_step_m2"](기본 1㎡) 단위로 내려 같은 값끼리만 짝짓는다.
    - 면적별 전세가율 = 전세 보증금 중위 ÷ 매매 중위 (그 창에 전세 min_jn건 이상 + 매매 1건 이상인 면적만)
    - 단위 전세가율 = 면적별 전세가율을 그 면적의 매매 거래 수로 가중평균

    반환 (긴 표)
    - by_area: UNIT + [k, ab, n, smed, jn, jmed, jr]
    - by_unit: UNIT + [k, jn_all(그 창의 신규 전세 전체 수), jr, n_m, jn_m(짝지은 매매·전세 수)]
    """
    area_cols = UNIT + ["k", "ab", "n", "smed", "jn", "jmed", "jr"]
    unit_cols = UNIT + ["k", "jn_all", "jr", "n_m", "jn_m"]
    if rents is None or rents.empty:
        return pd.DataFrame(columns=area_cols), pd.DataFrame(columns=unit_cols)
    step = float(jcfg.get("area_step_m2", 1))
    r = attach_rent_ids(rents, trades)
    keep = r["is_jeonse"].astype(bool).to_numpy()
    if jcfg.get("exclude_renewal", False) and "is_renewal" in r.columns:
        keep = keep & ~r["is_renewal"].astype(bool).to_numpy()
    r = tag_windows(r.loc[keep, UNIT + ["deal_date", "deposit", "area_m2"]], wins)
    r["ab"] = area_bucket(r["area_m2"], step)
    jn_all = r.groupby(UNIT + ["k"], observed=True).size().rename("jn_all")
    rent_area = r.groupby(UNIT + ["k", "ab"], observed=True)["deposit"].agg(jn="size", jmed="median")

    s = tag_windows(trades_f[UNIT + ["deal_date", "price", "area_m2"]], wins)
    s["ab"] = area_bucket(s["area_m2"], step)
    sale_area = s.groupby(UNIT + ["k", "ab"], observed=True)["price"].agg(n="size", smed="median")

    by_area = sale_area.join(rent_area, how="inner")
    by_area = by_area[(by_area["jn"] >= min_jn) & (by_area["n"] >= 1)].copy()
    by_area["smed"] = by_area["smed"].astype("float64")
    by_area["jr"] = by_area["jmed"].astype("float64") / by_area["smed"]
    by_area["wjr"] = by_area["jr"] * by_area["n"]
    g = by_area.groupby(level=UNIT + ["k"], observed=True)
    matched = pd.DataFrame({"n_m": g["n"].sum(), "jn_m": g["jn"].sum(), "wsum": g["wjr"].sum()})
    matched["jr"] = matched["wsum"] / matched["n_m"]
    by_unit = pd.DataFrame({"jn_all": jn_all}).join(matched[["jr", "n_m", "jn_m"]], how="outer").reset_index()
    n0 = by_area.xs(0, level="k").shape[0] if 0 in by_area.index.get_level_values("k") else 0
    log.info(
        f"전세가율: 최근 12개월 신규 전세 {int(jn_all.xs(0, level='k').sum()) if 0 in jn_all.index.get_level_values('k') else 0:,}건 · "
        f"같은 면적 매매와 짝지은 면적 {n0:,}개 · 과거 창 포함 면적×창 {len(by_area):,}개 (면적 단위 {step:g}㎡)"
    )
    return by_area.drop(columns="wjr").reset_index()[area_cols], by_unit[unit_cols]


def compute_units(trades: pd.DataFrame, rents: pd.DataFrame | None, as_of: pd.Timestamp, cfg: dict) -> dict:
    """목록·상세용 단위 지표와 구·서울 비교 지표를 계산한다."""
    windows = make_windows(as_of, cfg["window_months"])
    smp = cfg["sample"]
    trades_f = apply_filters(trades, cfg)
    last_qi = int(quarter_index(pd.Series([pd.Timestamp(as_of)])).iloc[0])

    # 단위 요약 (최근 12개월 거래가 있는 단위만)
    stats = add_cagr(window_stats(trades_f, windows, UNIT), smp["min_cagr_n"])
    stats = stats[stats["n_recent"] >= 1]
    recent = trades_f[in_window(trades_f["deal_date"], windows["recent"]).to_numpy()]
    area_rng = recent.groupby(UNIT, observed=True)["area_m2"].agg(amin="min", amax="max")
    last = trades_f.sort_values("deal_date").groupby(UNIT, observed=True).agg(
        last_date=("deal_date", "last"), last_price=("price", "last")
    )
    stats = stats.join(area_rng).join(last).join(rolling_peak(trades_f, last_qi, smp["min_rolling_n"]))
    # 지금 기준 가격(추정): 최근 거래 몇 건을 같은 구의 달별 가격 흐름으로 기준 달에 맞춘 값 (data_pipeline/now_price.py)
    ncfg = now_config(cfg)
    now_eff, now_target = month_effects(trades_f, as_of, ncfg)
    now_u, now_used = now_prices(trades_f, as_of, windows["recent"], now_eff, now_target, ncfg)
    stats = stats.join(now_u)
    # 전고점 대비 = 지금 기준 가격 ÷ 전고점 − 1 (v0.8~, 마지막 분기 이동 중위가 roll_now는 상세 표시용으로 남긴다)
    stats["dd"] = stats["now"] / stats["peak"] - 1
    # 과거 창(최근 12개월 창을 0~max_years년 앞으로 옮김): 단기 변화, 구 대비 상대 위치, 전세가율 과거 평균
    hcfg = cfg.get("history", {})
    wins = hist_windows(as_of, cfg["window_months"], int(hcfg.get("max_years", 10)))
    years = [int(y) for y in hcfg.get("short_change_years", [1, 2, 3])]
    unit_w = window_table(trades_f, wins, UNIT)
    gu_w = window_table(trades_f, wins, ["sgg_cd"])
    info = complex_info(trades)
    stats = stats.join(short_changes(unit_w, UNIT, years, smp["min_cagr_n"]))
    kmax, min_units = int(hcfg.get("max_years", 10)), int(hcfg.get("min_index_units", 10))
    gu_ix = same_complex_index(unit_w, info["sgg_cd"], smp["min_cagr_n"], kmax, min_units)
    seoul_ix = same_complex_index(unit_w, None, smp["min_cagr_n"], kmax, min_units)
    stats = stats.join(relative_position(unit_w, gu_w, gu_ix, info["sgg_cd"], smp["min_cagr_n"], hcfg))

    j_area_k, j_unit_k = jeonse_history(rents, trades, trades_f, wins, cfg.get("jeonse", {}), smp["min_jeonse_n"])
    j0 = j_unit_k[j_unit_k["k"] == 0].set_index(UNIT)[["jn_all", "jr"]].rename(columns={"jn_all": "jn"})
    stats = stats.join(j0.astype("float64"))
    if not j_unit_k.empty:
        jr_wide = j_unit_k.dropna(subset=["jr"]).set_index(UNIT + ["k"])["jr"].unstack("k")
        stats = stats.join(pd.DataFrame({
            "jr_avg5": _avg_years(jr_wide, range(1, 6), int(hcfg.get("min_years_5", 3))),
            "jr_avg10": _avg_years(jr_wide, range(1, 11), int(hcfg.get("min_years_10", 5))),
        }))
    else:
        stats["jr_avg5"] = np.nan
        stats["jr_avg10"] = np.nan
    # 시장 흐름별 과거 기록 (v0.16~, data_pipeline/market.py, config/market.yaml): 해마다 같은 구 가운데 대비 변화(최근 20년),
    # 서울이 많이 오른 해·약했던 해 평균(상승기 탄력 mu·약세기 방어력 mw). market이 이 모듈을 쓰므로 여기서 불러온다
    from .market import market_config, market_facts
    market = market_facts(trades_f, as_of, cfg, market_config(), info["sgg_cd"])
    stats = stats.join(market["sens"])
    stats["low_sample"] = stats["n_recent"] < smp["low_sample_n"]
    stats = stats.reset_index()
    stats = stats.join(info, on="apt_id")

    # 상세용 시계열·최근 거래 (해제 제외, 직거래는 표시용으로 포함, 토지임대부 제외)
    keys = stats[UNIT]
    q = series(trades_f, "q").merge(keys, on=UNIT)
    y = series(trades_f, "y").merge(keys, on=UNIT)
    shown = trades[~trades["is_cancelled"].astype(bool).to_numpy() & ~trades["is_land_lease"].astype(bool).to_numpy()]
    shown = shown.merge(keys, on=UNIT).sort_values("deal_date", ascending=False)
    shown = shown.groupby(UNIT, observed=True).head(cfg["recent_trades_limit"])

    # 구·서울 비교: ㎡당 중위가는 모든 면적 그룹을 합친 값, 상승률은 같은 단지 기준(가운데 단지의 상승 배수)으로 계산한다
    # (구·서울 전체 중위가는 거래 구성에 따라 흔들린다 — 예: 2025-10 토허제 뒤 고가 지역 거래 비중 감소)
    gu_stats = window_stats(trades_f, windows, ["sgg_cd"])
    for col in [f"ch{y}" for y in years] + ["cagr_y5", "cagr_y10"]:
        gu_stats[col] = np.nan
    for code, ix in gu_ix.groupby("sgg_cd"):
        if code in gu_stats.index:
            for col, v in index_changes(ix, years).items():
                gu_stats.loc[code, col] = v
    seoul_stats = window_stats(trades_f, windows, None)
    for col, v in index_changes(seoul_ix, years).items():
        seoul_stats[col] = v

    return {
        "as_of": pd.Timestamp(as_of).normalize(),
        "windows": windows,
        "last_qi": last_qi,
        "units": stats,
        "q": q,
        "y": y,
        "recent_trades": shown,
        "now": {
            "cfg": ncfg,
            "target": now_target,
            "change": index_change(now_eff, now_target),
            "used": now_used.merge(keys, on=UNIT),
        },
        "jeonse_area": j_area_k[j_area_k["k"] == 0].drop(columns="k").merge(keys, on=UNIT),
        "jeonse_hist": j_unit_k.dropna(subset=["jr"]).merge(keys, on=UNIT),
        "unit_w": unit_w.merge(keys, on=UNIT),
        "market": {**market, "unit": market["unit"].merge(keys, on=UNIT)},
        "gu_ix": gu_ix,
        "seoul_ix": seoul_ix,
        "hist_windows": wins,
        "short_years": years,
        "gu": gu_stats,
        "seoul": seoul_stats.iloc[0],
        "gu_series": area_series(trades_f, "sgg_cd"),
        "seoul_series": area_series(trades_f, None),
        "counts": {
            "trades_total": int(len(trades)),
            "trades_used": int(len(trades_f)),
            "cancelled": int(trades["is_cancelled"].astype(bool).sum()),
            "direct": int(trades["is_direct"].astype(bool).sum()),
            "land_lease": int(trades["is_land_lease"].astype(bool).sum()),
            "unknown_method": int((trades["deal_method"] == "미상").sum()),
        },
    }
