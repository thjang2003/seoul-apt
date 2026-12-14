"""정제 테이블 → 단지·구·서울 지표.

용어
- 단위(unit): 단지(apt_id) × 면적 그룹(area_group). 목록과 상세의 기본 단위다.
- 기준일(as_of): 데이터 수집일(KST). 최근 12개월 = (기준일 − 12개월, 기준일].
- 5년·10년 전 창: 최근 12개월 창을 정확히 5년·10년 앞으로 옮긴 기간.

계산 규칙 (config/metrics.yaml, 자세한 설명은 docs/metrics.md)
- 집계 대상: 해제 거래 제외, 직거래 제외(표시만), 토지임대부 제외
- 가격 지표는 모두 중위값
- 상승률(CAGR): (최근 창 ㎡당 중위가 ÷ 과거 창 ㎡당 중위가)^(1/년수) − 1.
  두 창 모두 거래가 min_cagr_n 이상일 때만 계산한다. 단지·구·서울 모두 같은 방식이라 서로 비교할 수 있다.
- 전고점: 분기마다 "그 분기까지 4개 분기(12개월) 이동 중위가"를 구해 그 최댓값. 현재 위치 = 마지막 분기 값 ÷ 최댓값 − 1
- 전세가율: 같은 단지·같은 전용면적(1㎡ 단위로 내림)끼리 최근 12개월 신규 전세(월세 0) 보증금 중위값 ÷ 매매 중위가.
  서로 다른 면적의 전세가와 매매가는 섞지 않는다. 한 단위에 면적이 여러 개면 면적별 전세가율을 매매 거래 수로 가중평균한다.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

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


def jeonse_stats(
    rents: pd.DataFrame | None, trades: pd.DataFrame, trades_f: pd.DataFrame, windows: dict, jcfg: dict, min_jn: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """전세가율을 같은 단지·같은 전용면적끼리만 계산한다.

    - 전세: 최근 12개월 전세(월세 0). jcfg["exclude_renewal"]이면 갱신 계약을 뺀다(계약구분이 빈 거래는 포함).
    - 매매: 집계 대상 매매(trades_f)의 최근 12개월.
    - 면적: 전용면적을 jcfg["area_step_m2"](기본 1㎡) 단위로 내려 같은 값끼리 짝짓는다.
    - 면적별 전세가율 = 전세 보증금 중위 ÷ 매매 중위. 전세가 min_jn건 이상이고 매매가 1건 이상인 면적만 쓴다.
    - 단위 전세가율 = 면적별 전세가율을 그 면적의 매매 거래 수로 가중평균.

    반환: (단위별 [jn: 신규 전세 거래 수, jr: 전세가율], 면적별 표 [UNIT, ab, n, smed, jn, jmed, jr])
    """
    area_cols = UNIT + ["ab", "n", "smed", "jn", "jmed", "jr"]
    if rents is None or rents.empty:
        return _empty_unit_frame(["jn", "jr"]), pd.DataFrame(columns=area_cols)
    step = float(jcfg.get("area_step_m2", 1))
    r = attach_rent_ids(rents, trades)
    keep = r["is_jeonse"].astype(bool).to_numpy() & in_window(r["deal_date"], windows["recent"]).to_numpy()
    if jcfg.get("exclude_renewal", False) and "is_renewal" in r.columns:
        keep &= ~r["is_renewal"].astype(bool).to_numpy()
    r = r[keep]
    r = r.assign(ab=area_bucket(r["area_m2"], step))
    jn_unit = r.groupby(UNIT, observed=True).size().rename("jn")
    rent_area = r.groupby(UNIT + ["ab"], observed=True)["deposit"].agg(jn="size", jmed="median")

    s = trades_f[in_window(trades_f["deal_date"], windows["recent"]).to_numpy()]
    s = s.assign(ab=area_bucket(s["area_m2"], step))
    sale_area = s.groupby(UNIT + ["ab"], observed=True)["price"].agg(n="size", smed="median")

    by_area = sale_area.join(rent_area, how="inner")
    by_area = by_area[(by_area["jn"] >= min_jn) & (by_area["n"] >= 1)].copy()
    by_area["smed"] = by_area["smed"].astype(float)
    by_area["jr"] = by_area["jmed"].astype(float) / by_area["smed"]
    w = by_area["n"].astype(float)
    unit_jr = (by_area["jr"] * w).groupby(level=UNIT, observed=True).sum() / w.groupby(level=UNIT, observed=True).sum()
    units = pd.DataFrame({"jn": jn_unit}).join(unit_jr.rename("jr"), how="outer")
    log.info(
        f"전세가율: 신규 전세 {len(r):,}건 중 같은 면적 매매와 짝지은 면적 {len(by_area):,}개 · "
        f"전세가율 계산 단위 {int(units['jr'].notna().sum()):,}개 (면적 단위 {step:g}㎡)"
    )
    return units, by_area.reset_index()[area_cols]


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
    j_units, j_area = jeonse_stats(rents, trades, trades_f, windows, cfg.get("jeonse", {}), smp["min_jeonse_n"])
    stats = stats.join(j_units)
    stats["low_sample"] = stats["n_recent"] < smp["low_sample_n"]
    stats = stats.reset_index()

    info = complex_info(trades)
    stats = stats.join(info, on="apt_id")

    # 상세용 시계열·최근 거래 (해제 제외, 직거래는 표시용으로 포함, 토지임대부 제외)
    keys = stats[UNIT]
    q = series(trades_f, "q").merge(keys, on=UNIT)
    y = series(trades_f, "y").merge(keys, on=UNIT)
    shown = trades[~trades["is_cancelled"].astype(bool).to_numpy() & ~trades["is_land_lease"].astype(bool).to_numpy()]
    shown = shown.merge(keys, on=UNIT).sort_values("deal_date", ascending=False)
    shown = shown.groupby(UNIT, observed=True).head(cfg["recent_trades_limit"])

    # 구·서울 비교 (모든 면적 그룹을 합친 ㎡당 가격)
    gu_stats = add_cagr(window_stats(trades_f, windows, ["sgg_cd"]), smp["min_cagr_n"])
    seoul_stats = add_cagr(window_stats(trades_f, windows, None), smp["min_cagr_n"])

    return {
        "as_of": pd.Timestamp(as_of).normalize(),
        "windows": windows,
        "last_qi": last_qi,
        "units": stats,
        "q": q,
        "y": y,
        "recent_trades": shown,
        "jeonse_area": j_area.merge(keys, on=UNIT),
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
