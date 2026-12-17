"""점수 기준 검증 (과거 자료 백테스트) — 2차 기획 1단계 (CLAUDE.md 11-4).

질문: 과거 어느 시점(기준 시점 T)에 각 기준값이 높았던 단지가 그 뒤에 더 올랐나, 덜 올랐나?
점수의 기본 방향(높을수록 좋게 볼지, 낮을수록 좋게 볼지)을 정하는 참고 자료이며, 미래 가격을 예측하지 않는다.

방법
- 기준 시점 T = 각 해의 기준일(월·일)과 같은 날. 기준값은 T까지의 거래만으로 계산한다(그 뒤 자료를 보지 않음).
  · 창은 최근 12개월 창을 1년씩 옮긴 것(metrics.hist_windows)이라, 기준일을 기준으로 한 해 창을 그대로 다시 쓴다.
  · 전고점 대비는 T까지의 거래로 전고점(4개 분기 이동 중위가의 최댓값)과 지금 기준 가격(now_price.py, T 기준)을 다시 계산한다.
- 이후 변화: T 다음 12개월 ㎡당 중위가 → 그다음 12개월(1년) / 그다음다음 12개월(2년) ㎡당 중위가 변화.
  T가 들어 있는 창을 출발점으로 쓰지 않는 것은, 같은 거래가 기준값(예: 1년 변화의 분자, 전세가율의 분모)과
  이후 변화의 출발점에 함께 들어가 생기는 가짜 되돌림(우연히 높게 찍힌 중위가가 다음 해 내려 보이는 것)을 막으려는 것이다.
- 대상: T까지 12개월 거래 3건 이상, 이후 두 창 모두 3건 이상인 단위(단지 × 면적 그룹).
- 같은 구 안에서 비교한다: 구마다 기준값·이후 변화를 백분위 순위로 바꾼 뒤 모아서 상관계수를 구한다(순위 상관).
  상위 20%(구 안 기준값 상위 5분위)와 하위 20%의 이후 변화 중위값 차이도 함께 본다.
"""
from __future__ import annotations

import math

from itertools import product

import numpy as np
import pandas as pd

from .metrics import (
    UNIT, apply_filters, complex_info, hist_windows, jeonse_history, quarter_index, relative_position,
    rolling_peak, same_complex_index, short_changes, window_table, _avg_years,
)
from .market import sensitivity
from .now_price import month_effects, now_config, now_prices
from .value import build_input, condition_value

# 검증하는 기준: key → (이름, 설명). 값의 방향은 "값이 클수록"으로 읽는다.
SIGNALS: dict[str, tuple[str, str]] = {
    "c1": ("1년 상승률", "최근 창 ÷ 1년 전 창 ㎡당 중위가 − 1"),
    "c2": ("2년 상승률", "최근 창 ÷ 2년 전 창 − 1"),
    "c3": ("3년 상승률", "최근 창 ÷ 3년 전 창 − 1"),
    "c5": ("5년 상승률", "최근 창 ÷ 5년 전 창 − 1 (연평균과 순위가 같다)"),
    "dd": ("전고점 대비", "지금 기준 가격 ÷ 전고점(4개 분기 이동 중위가의 최댓값) − 1 (0에 가까울수록 전고점 근처, v0.8~)"),
    "rn": ("구 대비 가격 수준", "단위 ㎡당 중위가 ÷ 구 기준값"),
    "rg": ("구 대비 수준 변화", "구 대비 가격 수준 ÷ 직전 5년 평균 − 1"),
    "jr": ("전세가율", "같은 면적 신규 전세 중위 ÷ 매매 중위"),
    "jg": ("전세가율 변화", "전세가율 − 직전 5년 평균 전세가율 (%p)"),
    "age": ("연식(경과 연수)", "기준 시점 연도 − 건축년도 (클수록 오래됨)"),
    "n": ("최근 거래량", "기준 시점까지 12개월 거래 수"),
    "hh": ("세대수", "공동주택 단지 정보의 세대수(같은 도로명주소의 임대 포함). 지금 값을 과거 시점에도 쓴다"),
    "sd": ("역까지 거리", "가장 가까운 지하철역까지 직선거리(m). 지금 역·단지 위치를 과거 시점에도 쓴다(그 뒤 연 역도 포함, v0.9~)"),
    "hl": ("역과 높이 차", "단지 지면과 가장 가까운 역 지면의 높이 차 크기(m, 근사). 지금 값을 과거 시점에도 쓴다(v0.9~)"),
    "el": ("초등학교까지 거리", "가장 가까운 공립 초등학교까지 직선거리(m). 지금 학교 위치를 과거 시점에도 쓴다(v0.10~)"),
    "ac": ("학원 수(1km 안)", "단지에서 직선 1km 안 입시·보습·어학 학원·교습소 수. 지금(2026-12) 학원 목록을 과거 시점에도 쓴다(v0.10~)"),
    "cm": ("업무지구 접근성", "강남·여의도·종각/광화문(+판교 0.5) 대중교통 가까움의 합. 지금 노선을 과거 시점에도 쓴다(v0.10~)"),
    "vr": ("조건 대비 가격", "T 기준 지금 기준 ㎡당 가격 ÷ 같은 구 주변 단지를 이 단지 조건으로 고친 예상 ㎡당 가격 − 1 (로그). "
                         "조건은 지금 값을 과거 시점에도 쓴다(v0.15~). 세대수 정보가 없는 단지는 앱처럼 뺀다(v0.23~)"),
    "mu": ("상승기 탄력", "T까지 서울이 많이 오른 해(같은 단지 기준 1년 +5% 이상)에 같은 구 가운데보다 더 오른 정도의 평균 "
                       "(그런 해 3개 이상, v0.16~)"),
    "mw": ("약세기 방어력", "T까지 서울이 약했던 해(+2% 미만)에 같은 구 가운데보다 더 오른 정도의 평균 (그런 해 3개 이상, v0.16~)"),
}


def _shift(w: pd.DataFrame, offset: int) -> pd.DataFrame:
    """기준일 창 번호 k를 T 기준(k' = k − offset)으로 바꾼다. T 이후 창(k < offset)은 버린다."""
    out = w[w["k"] >= offset].copy()
    out["k"] = out["k"] - offset
    return out


def signals_at(
    offset: int, as_of: pd.Timestamp, unit_w: pd.DataFrame, gu_w: pd.DataFrame, j_unit: pd.DataFrame,
    trades_f: pd.DataFrame, info: pd.DataFrame, cfg: dict,
    value_static: pd.DataFrame | None = None, vcfg: dict | None = None, market: dict | None = None,
) -> pd.DataFrame:
    """기준 시점 T = as_of − offset년에 T까지의 자료로 계산한 기준값 (단위별 한 행).

    value_static(value.static_table)과 vcfg가 있으면 T 기준 조건 대비 가격(vr)도 계산한다: T까지 거래로 낸 지금 기준 가격이
    있는 모든 단위(거래 1건 단위 포함)를 비교 대상으로 쓴다(앱과 같은 방법).
    market(market.market_facts의 unit·phase와 min_years)이 있으면 T까지 끝난 해(창 번호 ≥ offset)만으로
    상승기 탄력(mu)·약세기 방어력(mw)을 계산한다(v0.16~). 해마다 서울·구 변화와 시장 흐름은 그해 자료만으로 정해지므로 T 뒤 자료를 보지 않는다.
    """
    smp, hcfg = cfg["sample"], cfg.get("history", {})
    min_n = int(smp["min_cagr_n"])
    t = pd.Timestamp(as_of) - pd.DateOffset(years=offset)
    uw = _shift(unit_w, offset)
    base = uw[(uw["k"] == 0) & (uw["n"] >= min_n)].set_index(UNIT)[["n", "ppm"]]
    out = base.join(short_changes(uw, UNIT, [1, 2, 3, 5], min_n).rename(columns=lambda c: c.replace("ch", "c")))
    kmax = int(uw["k"].max()) if len(uw) else 0
    gix = same_complex_index(uw, info["sgg_cd"], min_n, kmax, int(hcfg.get("min_index_units", 10)))
    rel = relative_position(uw, _shift(gu_w, offset), gix, info["sgg_cd"], min_n, hcfg)
    out = out.join(rel[["rel_now", "rel_avg5"]])
    out["rn"] = out["rel_now"]
    out["rg"] = out["rel_now"] / out["rel_avg5"] - 1
    ju = _shift(j_unit, offset)
    jw = ju.set_index(UNIT + ["k"])["jr"].astype("float64").unstack("k")
    if 0 in jw.columns:
        jdf = pd.DataFrame({"jr": jw[0], "j5": _avg_years(jw, range(1, 6), int(hcfg.get("min_years_5", 3)))})
        out = out.join(jdf)
        out["jg"] = out["jr"] - out["j5"]
    else:
        out["jr"] = out["jg"] = np.nan
    last_qi = int(quarter_index(pd.Series([t])).iloc[0])
    known = trades_f[(trades_f["deal_date"] <= t).to_numpy()]
    peak = rolling_peak(known, last_qi, int(smp["min_rolling_n"]))
    # 전고점 대비 = T 기준 지금 기준 가격 ÷ 전고점 − 1 (metrics.compute_units와 같은 정의)
    ncfg = now_config(cfg)
    eff, target = month_effects(known, t, ncfg)
    now_u, _ = now_prices(known, t, (t - pd.DateOffset(months=int(cfg["window_months"])), t), eff, target, ncfg)
    out = out.join((now_u["now"].astype("float64") / peak["peak"] - 1).rename("dd"))
    if value_static is not None and vcfg is not None and not now_u.empty:
        win_start = t - pd.DateOffset(months=int(cfg["window_months"]))
        rec = known[(known["deal_date"] > win_start).to_numpy()]
        n12 = rec.groupby(UNIT, observed=True).size()
        vin = build_input(now_u[["now_ppm"]].astype("float64").dropna(), n12, info, value_static)
        vout, _, _ = condition_value(vin, t.year, vcfg)
        out = out.join(vout["vr"])
    if market is not None and not market["unit"].empty:
        ks = range(offset, int(market["unit"]["k"].max()) + 1)
        sens = sensitivity(market["unit"], market["phase"], int(market["min_years"]), ks=ks)
        out = out.join(sens[["mu", "mw"]])
    out = out.reset_index()
    out["built"] = out["apt_id"].map(info["built"])
    # 준공 전 거래(건축년도가 기준 연도보다 늦은 12개 단지 304건)는 신축(0년)으로 둔다 (value.py와 같은 처리)
    out["age"] = (t.year - out["built"].astype("float64")).clip(lower=0)
    out["sgg_cd"] = out["apt_id"].map(info["sgg_cd"]).astype("string")
    out["t"] = t
    return out


def forward_changes(unit_w: pd.DataFrame, offset: int, horizons: list[int], min_n: int) -> pd.DataFrame:
    """T 다음 12개월 창(k = offset − 1)에서 h년 뒤 창(k = offset − 1 − h)까지 ㎡당 중위가 변화. 열 f1, f2 ..."""
    w = unit_w[unit_w["n"] >= min_n].set_index(UNIT + ["k"])["ppm"].unstack("k")
    out = pd.DataFrame(index=w.index)
    start = offset - 1
    for h in horizons:
        end = start - h
        if start in w.columns and end in w.columns and end >= 0:
            out[f"f{h}"] = w[end] / w[start] - 1
        else:
            out[f"f{h}"] = np.nan
    return out


def _within_gu_pct(df: pd.DataFrame, col: str) -> pd.Series:
    return df.groupby("sgg_cd", observed=True)[col].rank(pct=True)


def evaluate(panel: pd.DataFrame, signals: list[str], horizons: list[int], min_gu_units: int = 10) -> pd.DataFrame:
    """기준 시점·기준·기간별 구 안 순위 상관과 5분위 차이.

    반환: [signal, h, t, n, rho, rho_all, q5, q1, spread]
      rho: 구 안 백분위 순위끼리의 상관 (구마다 비교 단위 min_gu_units개 이상인 구만)
      rho_all: 서울 전체 순위 상관 (참고)
      q5·q1: 구 안 기준값 상위·하위 20% 단위의 이후 변화 중위값, spread = q5 − q1
    """
    rows = []
    signals = [s for s in signals if s in panel.columns]  # 자료가 없는 기준(예: 단지 정보를 안 받은 경우)은 건너뛴다
    for t, s, h in product(sorted(panel["t"].unique()), signals, horizons):
        f = f"f{h}"
        d = panel[(panel["t"] == t)][["sgg_cd", s, f]].dropna()
        if d.empty:
            continue
        cnt = d.groupby("sgg_cd", observed=True)[s].transform("size")
        d = d[cnt >= min_gu_units]
        if len(d) < 30 or d[s].nunique() < 3:
            continue
        ps, pf = _within_gu_pct(d, s), _within_gu_pct(d, f)
        q = np.ceil(ps * 5).clip(1, 5)
        q5, q1 = d.loc[q == 5, f].median(), d.loc[q == 1, f].median()
        rows.append({
            "signal": s, "h": h, "t": pd.Timestamp(t), "n": len(d),
            "rho": float(np.corrcoef(ps, pf)[0, 1]),
            "rho_all": float(d[s].rank().corr(d[f].rank())),
            "q5": float(q5), "q1": float(q1), "spread": float(q5 - q1),
        })
    return pd.DataFrame(rows)


def summarize(res: pd.DataFrame, camp_of: dict | None = None) -> pd.DataFrame:
    """기준·기간별 요약: 시점 수, 상관 평균, 양(+)인 시점 수, 5분위 차이 평균·양인 시점 수, 판정.

    camp_of: {기준 시점: 묶음 이름} (예: 정부 계열 "민주"/"보수"). 주면 묶음마다 상관 평균·양인 시점·시점 수 열
    (rho_mean_{묶음}, rho_pos_{묶음}, dates_{묶음})을 붙이고, 판정에 "묶음마다 과반이 같은 방향"을 더한다.
    """
    g = res.groupby(["signal", "h"])
    out = g.agg(
        dates=("t", "size"), n_avg=("n", "mean"), rho_mean=("rho", "mean"),
        rho_pos=("rho", lambda x: int((x > 0).sum())), spread_mean=("spread", "mean"),
        spread_pos=("spread", lambda x: int((x > 0).sum())), rho_min=("rho", "min"), rho_max=("rho", "max"),
    ).reset_index()
    camps: list[str] = []
    if camp_of:
        camps = sorted({c for c in camp_of.values() if c})
        lab = res["t"].map(lambda t: camp_of.get(pd.Timestamp(t)))
        for c in camps:
            sub = res[(lab == c).to_numpy()].groupby(["signal", "h"])["rho"]
            agg = pd.DataFrame({f"rho_mean_{c}": sub.mean(), f"rho_pos_{c}": sub.apply(lambda x: int((x > 0).sum())),
                                f"dates_{c}": sub.size()}).reset_index()
            out = out.merge(agg, on=["signal", "h"], how="left")
            out[f"dates_{c}"] = out[f"dates_{c}"].fillna(0).astype(int)
            out[f"rho_pos_{c}"] = out[f"rho_pos_{c}"].fillna(0).astype(int)
    out["verdict"] = out.apply(lambda r: _verdict(r, camps), axis=1)
    return out


def by_dims(res: pd.DataFrame, dims: dict[str, dict]) -> pd.DataFrame:
    """나눠 보기(v0.16~): {묶음 이름: {기준 시점: 묶음 값}}마다 기준·기간·묶음 값별 상관 평균·양(+)인 시점 수·시점 수.

    반환: [dim, group, signal, h, rho_mean, rho_pos, dates]. 묶음 값이 없는 시점(None)은 뺀다.
    """
    rows = []
    for dim, by in dims.items():
        lab = res["t"].map(lambda t: by.get(pd.Timestamp(t)))
        d = res.assign(group=lab).dropna(subset=["group"])
        if d.empty:
            continue
        g = d.groupby(["group", "signal", "h"])["rho"]
        agg = pd.DataFrame({"rho_mean": g.mean(), "rho_pos": g.apply(lambda x: int((x > 0).sum())), "dates": g.size()}).reset_index()
        rows.append(agg.assign(dim=dim))
    cols = ["dim", "group", "signal", "h", "rho_mean", "rho_pos", "dates"]
    return pd.concat(rows, ignore_index=True)[cols] if rows else pd.DataFrame(columns=cols)


def robustness(panel: pd.DataFrame, signals: list[str], h: int = 1) -> dict[str, pd.DataFrame]:
    """표본을 바꿔도 방향이 같은지: 거래 많은 단위만, 하락기 한 시점 제외, 신축 제외."""
    worst = panel.groupby("t")[f"f{h}"].median().idxmin()  # 서울 이후 변화가 가장 나빴던 시점 (2021-12 → 2022~2023 하락)
    variants = {
        "기본": panel,
        "거래 10건 이상": panel[panel["n"] >= 10],
        f"{pd.Timestamp(worst).year} 시점 제외": panel[panel["t"] != worst],
        "준공 5년 미만 제외": panel[panel["age"] >= 5],
    }
    return {name: summarize(evaluate(p, signals, [h])) for name, p in variants.items()}


# 같은 방향으로 보는 시점 비율 (v0.15~: 20년 자료로 시점이 19개가 되어 "모든 시점"에서 "4분의 3 이상"으로 바꿈.
# 19개 시점이면 15개 이상, 18개면 14개 이상 — 방향이 반반인 기준이 우연히 이만큼 쏠릴 확률은 2~3%)
SAME_SHARE = 0.75


def _verdict(r, camps: list[str] | None = None) -> str:
    """방향 판정. 시점의 SAME_SHARE 이상에서 ρ의 부호가 같고 평균 |ρ| ≥ 0.05이며, camps를 주면 묶음(정부 계열)마다
    시점 과반의 부호도 같을 때 '높을수록' / '낮을수록', 아니면 '일정하지 않음'. 시점이 3개 미만이면 '판단 보류'."""
    n = r["dates"]
    if n < 3:
        return "판단 보류"
    need = math.ceil(SAME_SHARE * n - 1e-9)

    def camp_ok(up: bool) -> bool:
        for c in camps or []:
            d = int(r.get(f"dates_{c}", 0) or 0)
            if d == 0:
                continue
            pos = int(r.get(f"rho_pos_{c}", 0) or 0)
            if (pos if up else d - pos) * 2 <= d:
                return False
        return True

    if r["rho_pos"] >= need and r["rho_mean"] >= 0.05 and camp_ok(True):
        return "높을수록"
    if n - r["rho_pos"] >= need and r["rho_mean"] <= -0.05 and camp_ok(False):
        return "낮을수록"
    return "일정하지 않음"


def run(
    trades: pd.DataFrame, rents: pd.DataFrame | None, as_of: pd.Timestamp, cfg: dict, offsets: list[int], horizons: list[int],
    static: pd.DataFrame | None = None, value_static: pd.DataFrame | None = None, vcfg: dict | None = None,
    market: dict | None = None,
):
    """백테스트 전체. 반환: (panel 단위×시점 표, 시점별 결과, 요약).

    static: 시점에 따라 바뀌지 않는 단지 특성 [apt_id, 기준 열...] (예: 세대수 hh). 지금 값을 모든 시점에 붙인다.
    value_static·vcfg: 있으면 시점마다 조건 대비 가격(vr)을 계산한다 (signals_at).
    market: 있으면 시점마다 상승기 탄력·약세기 방어력을 계산한다 (signals_at, v0.16~).
    """
    trades_f = apply_filters(trades, cfg)
    hcfg = cfg.get("history", {})
    wins = hist_windows(as_of, cfg["window_months"], int(hcfg.get("max_years", 10)))
    unit_w = window_table(trades_f, wins, UNIT)
    gu_w = window_table(trades_f, wins, ["sgg_cd"])
    info = complex_info(trades)
    _, j_unit = jeonse_history(rents, trades, trades_f, wins, cfg.get("jeonse", {}), int(cfg["sample"]["min_jeonse_n"]))
    min_n = int(cfg["sample"]["min_cagr_n"])
    parts = []
    for off in offsets:
        sig = signals_at(off, as_of, unit_w, gu_w, j_unit, trades_f, info, cfg, value_static, vcfg, market)
        fwd = forward_changes(unit_w, off, horizons, min_n)
        parts.append(sig.merge(fwd.reset_index(), on=UNIT, how="inner"))
    panel = pd.concat(parts, ignore_index=True)
    if static is not None and not static.empty:
        panel = panel.merge(static.drop_duplicates("apt_id"), on="apt_id", how="left")
    res = evaluate(panel, list(SIGNALS), horizons)
    return panel, res, summarize(res)
