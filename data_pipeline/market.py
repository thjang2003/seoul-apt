"""서울 시장 흐름과 단지별 시장 흐름별 과거 기록 (v0.16~, CLAUDE.md 11-17, docs/market.md).

사용자 결정(2026-12-17): 금리·주가로 "거시 점수"를 만들지 않고 팩트 위주로 보여 준다. 이 모듈은 그중 A(단지의 시장 민감도)다.

- 해마다 변화: 최근 12개월 창(metrics.hist_windows)을 k년 앞으로 옮긴 창 k와 그 1년 전 창 k+1의 ㎡당 중위가 비교.
  두 창 모두 거래가 min_n건(config/metrics.yaml sample.min_cagr_n) 이상인 단위(단지 × 면적 그룹)만.
  "k년의 변화"는 창 k+1 → 창 k (예: 데이터 기준일 2026-12-16이면 k=0은 2025-12-17~2026-12-16 창의 앞 창 대비 변화).
- 서울·구의 해마다 변화 = 같은 단지 기준: 그해 단위 변화의 중위값("가운데 단지"). 단위가 min_units개 미만이면 비운다.
  전체 거래 중위가끼리 비교하지 않는 이유는 metrics.same_complex_index와 같다(거래 구성이 바뀌면 흔들림).
- 시장 흐름: 서울 변화가 phase.strong 이상이면 많이 오른 해(up), phase.weak 미만이면 약했던 해(down), 그 사이 보통(mid).
- 단지 기록: 해마다 x = 단위 변화 − 같은 구 가운데 변화 (±clip에서 자름).
  상승기 탄력 mu = 많이 오른 해 x의 평균, 약세기 방어력 mw = 약했던 해 x의 평균 (그런 해가 min_years개 미만이면 비움).
  미래를 예측하지 않는다: 과거에 서울이 오르거나 약할 때 이 단지가 같은 구 가운데보다 어땠는지의 기록이다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .metrics import UNIT, hist_windows, window_table
from .settings import load_config

PHASES = ("up", "mid", "down")


def market_config() -> dict:
    return load_config("market")


def year_windows(as_of: pd.Timestamp, months: int, mcfg: dict, first_date: pd.Timestamp | None = None):
    """해마다 변화에 쓰는 창 [(k, (시작, 끝))]. 자료 첫날보다 max_missing_days일 넘게 앞서 시작하는 창은 뺀다."""
    wins = hist_windows(as_of, months, int(mcfg["max_years"]))
    if first_date is None:
        return wins
    limit = pd.Timestamp(first_date) - pd.Timedelta(days=int(mcfg.get("max_missing_days", 31)))
    return [(k, w) for k, w in wins if w[0] >= limit]


def unit_yearly(unit_w: pd.DataFrame, min_n: int) -> pd.DataFrame:
    """단위 해마다 변화 [apt_id, area_group, k, ch]: 창 k ㎡당 중위가 ÷ 창 k+1 ㎡당 중위가 − 1 (두 창 모두 min_n건 이상)."""
    w = unit_w[unit_w["n"] >= min_n][UNIT + ["k", "ppm"]]
    prev = w.assign(k=w["k"] - 1).rename(columns={"ppm": "ppm_prev"})
    out = w.merge(prev, on=UNIT + ["k"])
    out["ch"] = out["ppm"].astype("float64") / out["ppm_prev"].astype("float64") - 1
    return out[UNIT + ["k", "ch"]].dropna(subset=["ch"]).reset_index(drop=True)


def scope_yearly(uy: pd.DataFrame, unit_gu: pd.Series, min_units: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """서울·구의 같은 단지 기준 해마다 변화: (서울 [k, ch, units], 구 [sgg_cd, k, ch, units]). 단위 min_units개 미만이면 ch 비움."""
    seoul = uy.groupby("k")["ch"].agg(ch="median", units="size").reset_index()
    seoul.loc[seoul["units"] < min_units, "ch"] = np.nan
    g = uy.assign(sgg_cd=uy["apt_id"].map(unit_gu).astype("string"))
    gu = g.groupby(["sgg_cd", "k"], observed=True)["ch"].agg(ch="median", units="size").reset_index()
    gu.loc[gu["units"] < min_units, "ch"] = np.nan
    return seoul, gu


def phases(seoul: pd.DataFrame, mcfg: dict) -> pd.Series:
    """창 번호 k → 'up'(많이 오른 해) / 'mid'(보통) / 'down'(약했던 해). 서울 변화가 없으면 None."""
    p = mcfg["phase"]
    strong, weak = float(p["strong"]), float(p["weak"])
    ch = seoul.set_index("k")["ch"]
    vals = [None if pd.isna(v) else "up" if v >= strong else "down" if v < weak else "mid" for v in ch]
    return pd.Series(vals, index=ch.index, dtype=object)


def unit_excess(uy: pd.DataFrame, gu: pd.DataFrame, unit_gu: pd.Series, clip: float) -> pd.DataFrame:
    """해마다 단위 변화와 같은 구 가운데 대비 차이 x(±clip에서 자름). [apt_id, area_group, k, ch, gch, x]"""
    d = uy.assign(sgg_cd=uy["apt_id"].map(unit_gu).astype("string"))
    g = gu[["sgg_cd", "k", "ch"]].rename(columns={"ch": "gch"}).assign(sgg_cd=lambda x: x["sgg_cd"].astype("string"))
    d = d.merge(g, on=["sgg_cd", "k"], how="left")
    d["x"] = (d["ch"] - d["gch"]).clip(-clip, clip)
    return d[UNIT + ["k", "ch", "gch", "x"]]


def sensitivity(ux: pd.DataFrame, phase: pd.Series, min_years: int, ks=None) -> pd.DataFrame:
    """단위별 상승기 탄력·약세기 방어력 (인덱스 UNIT).

    mu·mw: 많이 오른 해·약했던 해 x의 평균 (그런 해가 min_years개 미만이면 NaN)
    mun·mwn: 그런 해의 수, mup·mwp: 그중 같은 구 가운데보다 더 오른(x > 0) 해의 수
    ks: 주면 그 창 번호(해)만 쓴다 — 백테스트에서 기준 시점 T까지의 해만 쓰려고.
    """
    d = ux if ks is None else ux[ux["k"].isin(list(ks))]
    d = d.assign(ph=d["k"].map(phase)).dropna(subset=["x", "ph"])
    idx = pd.MultiIndex.from_frame(ux[UNIT].drop_duplicates()) if ks is None else pd.MultiIndex.from_frame(d[UNIT].drop_duplicates())
    out = pd.DataFrame(index=idx)
    for ph, col in (("up", "mu"), ("down", "mw")):
        sub = d[d["ph"] == ph]
        g = sub.groupby(UNIT, observed=True)
        agg = pd.DataFrame({
            col: g["x"].mean(),
            f"{col}n": g["x"].size(),
            f"{col}p": (sub["x"] > 0).groupby([sub[c] for c in UNIT], observed=True).sum(),
        })
        agg.loc[agg[f"{col}n"] < min_years, col] = np.nan
        out = out.join(agg)
    for c in ("mun", "mup", "mwn", "mwp"):
        out[c] = out[c].fillna(0).astype(int)
    return out


def market_facts(trades_f: pd.DataFrame, as_of: pd.Timestamp, cfg: dict, mcfg: dict, unit_gu: pd.Series) -> dict:
    """앱에 싣는 시장 흐름 자료 전체.

    반환: windows [(k, (시작, 끝))], seoul [k, ch, units], gu [sgg_cd, k, ch, units], phase (k → up/mid/down),
          unit [apt_id, area_group, k, ch, gch, x], sens (인덱스 UNIT: mu, mun, mup, mw, mwn, mwp)
    """
    first = trades_f["deal_date"].min() if len(trades_f) else None
    wins = year_windows(as_of, int(cfg["window_months"]), mcfg, first)
    min_n = int(cfg["sample"]["min_cagr_n"])
    if len(wins) < 2:   # 비교할 두 창이 없다 (자료가 1년보다 짧음)
        unit_w = pd.DataFrame(columns=UNIT + ["k", "n", "med", "ppm"])
    else:
        unit_w = window_table(trades_f, wins, UNIT)
    uy = unit_yearly(unit_w, min_n)
    seoul, gu = scope_yearly(uy, unit_gu, int(mcfg["min_units"]))
    ph = phases(seoul, mcfg)
    ux = unit_excess(uy, gu, unit_gu, float(mcfg["clip"]))
    sens = sensitivity(ux, ph, int(mcfg["min_years"]))
    return {"windows": wins, "seoul": seoul, "gu": gu, "phase": ph, "unit": ux, "sens": sens}
