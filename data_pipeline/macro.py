"""거시 자료(금리·주가) 읽기와 12개월 창 요약 (v0.16~, CLAUDE.md 11-17, docs/macro.md).

사용자 결정(2026-12-17): 거시 점수는 만들지 않는다. 이 모듈이 만드는 값은 사실 기록뿐이다.
- 창 k(최근 12개월 창을 k년 앞으로 옮긴 창)마다 월값 평균과 창 k+1 → 창 k 변화: 서울 같은 단지 기준 해마다 변화(market.py)와
  나란히 보는 표. 코스피는 비율(−1), 금리는 차이(%p).
- 기준금리를 올리던 기간: 가격 차트 음영.
- 점수 기준 검증 나눠 보기 이름표(주가 흐름·금리 흐름).
자료는 scripts/collect_macro_v1.py가 한국은행 ECOS에서 받아 data/ref/macro_monthly.csv에 둔다(없으면 None, 앱에 나오지 않음).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .location import REF_DIR
from .settings import load_config

MACRO_CSV = REF_DIR / "macro_monthly.csv"
COLS = ["base_rate", "mortgage_rate", "ktb3", "kospi"]
RATIO = {"kospi"}   # 변화를 비율로 보는 계열 (나머지 금리는 %p 차이)


def macro_config() -> dict:
    return load_config("macro")


def load_macro(path: Path = MACRO_CSV) -> pd.DataFrame | None:
    """월별 표 [ym(YYYY-MM), base_rate, mortgage_rate, ktb3, kospi]. 파일이 없거나 비어 있으면 None."""
    if not path.exists():
        return None
    df = pd.read_csv(path, dtype={"ym": str})
    if df.empty:
        return None
    for c in COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce") if c in df.columns else np.nan
    return df.sort_values("ym").reset_index(drop=True)


def window_means(monthly: pd.DataFrame, wins, min_months: int) -> pd.DataFrame:
    """창 k마다 월값 평균 [k, 계열...]. 창에 드는 달 = 그달 15일이 창 (시작, 끝] 안에 드는 달.
    값이 있는 달이 min_months개 미만이면 그 계열은 비운다."""
    mid = pd.to_datetime(monthly["ym"] + "-15")
    rows = []
    for k, (start, end) in wins:
        m = ((mid > start) & (mid <= end)).to_numpy()
        rec = {"k": int(k)}
        for c in COLS:
            v = monthly.loc[m, c].dropna()
            rec[c] = float(v.mean()) if len(v) >= min_months else np.nan
        rows.append(rec)
    return pd.DataFrame(rows, columns=["k", *COLS])


def yearly_macro(means: pd.DataFrame) -> pd.DataFrame:
    """창 k+1 → 창 k 변화. [k, 계열(창 k 평균)..., 계열_ch...]: 코스피는 비율 − 1, 금리는 %p 차이."""
    m = means.set_index("k")
    rows = []
    for k in sorted(m.index):
        if k + 1 not in m.index:
            continue
        rec = {"k": int(k)}
        for c in COLS:
            a, b = m.at[k, c], m.at[k + 1, c]
            rec[c] = a
            rec[f"{c}_ch"] = (a / b - 1) if c in RATIO else (a - b)
        rows.append(rec)
    return pd.DataFrame(rows, columns=["k", *COLS, *[f"{c}_ch" for c in COLS]])


def hike_periods(monthly: pd.DataFrame) -> list[tuple[str, str]]:
    """기준금리를 올리던 기간 [(첫 인상 달, 마지막 인상 달)]. 내린 적 없이 이어진 인상(사이에 동결 포함)을 한 기간으로 묶는다."""
    s = monthly.set_index("ym")["base_rate"].dropna()
    d = s.diff().dropna()
    out: list[tuple[str, str]] = []
    cur: list[str] | None = None
    for ym, v in d[d != 0].items():
        if v > 0:
            cur = [ym, ym] if cur is None else [cur[0], ym]
        elif cur is not None:
            out.append((cur[0], cur[1]))
            cur = None
    if cur is not None:
        out.append((cur[0], cur[1]))
    return out


def rate_steps(monthly: pd.DataFrame, col: str = "base_rate") -> dict | None:
    """기준금리가 바뀐 달과 값 (가격 추이 아래 기준금리 띠 차트, v0.26~).
    {"last": 마지막 달, "steps": [[첫 달, 값], [바뀐 달, 바뀐 값], ...]}. 값이 없는 달은 건너뛴다(앞 값이 이어진 것으로 본다)."""
    s = monthly.set_index("ym")[col].dropna().sort_index()
    if s.empty:
        return None
    steps: list[list] = []
    for ym, v in s.items():
        if not steps or abs(float(v) - steps[-1][1]) > 1e-9:
            steps.append([str(ym), round(float(v), 4)])
    return {"last": str(s.index[-1]), "steps": steps}


def dim_labels(yearly: pd.DataFrame, mcfg: dict) -> dict[str, pd.Series]:
    """점수 기준 검증 나눠 보기 이름표 {계열: (k → 'up'/'flat'/'down', 값이 없으면 None)}.
    k는 비교하는 두 창 중 뒤 창 번호(창 k+1 → 창 k)."""
    dims = mcfg.get("dims", {})
    y = yearly.set_index("k")
    out: dict[str, pd.Series] = {}
    if "kospi" in dims and "kospi_ch" in y:
        out["kospi"] = pd.Series([None if pd.isna(v) else ("up" if v >= 0 else "down") for v in y["kospi_ch"]],
                                 index=y.index, dtype=object)
    if "base_rate" in dims and "base_rate_ch" in y:
        step = float(dims["base_rate"].get("step", 0.25))
        lab = [None if pd.isna(v) else "up" if v >= step - 1e-9 else "down" if v <= -step + 1e-9 else "flat" for v in y["base_rate_ch"]]
        out["base_rate"] = pd.Series(lab, index=y.index, dtype=object)
    return {k: v for k, v in out.items() if v.notna().any()}


def macro_corr(seoul: pd.Series, yearly: pd.DataFrame, cols=COLS) -> pd.DataFrame:
    """서울 같은 단지 기준 변화(인덱스 k = 창 k+1 → 창 k)와 금리·주가 변화의 피어슨 상관.

    same: 같은 해(같은 두 창)의 변화끼리, lag: 1년 전(창 k+2 → 창 k+1) 금리·주가 변화와 그해 서울 변화.
    짝이 3개 미만이거나 한쪽 값이 모두 같으면 NaN. 앱(app/src/lib/market.ts macroCorr)과 같은 계산이다.
    반환 [series, same, same_n, lag, lag_n]
    """
    y = yearly.set_index("k")
    seoul = seoul.astype(float)

    def r(a: pd.Series, b: pd.Series) -> tuple[float, int]:
        d = pd.DataFrame({"a": a, "b": b}).dropna()
        n = len(d)
        if n < 3 or d["a"].std() == 0 or d["b"].std() == 0:
            return np.nan, n
        return float(np.corrcoef(d["a"], d["b"])[0, 1]), n

    rows = []
    for c in cols:
        col = f"{c}_ch"
        if col not in y:
            continue
        x = y[col].astype(float)
        same, sn = r(seoul, x)
        lag, ln = r(seoul, x.rename(index=lambda k: k - 1))   # 창 k+1의 변화를 k에 맞춘다
        rows.append({"series": c, "same": same, "same_n": sn, "lag": lag, "lag_n": ln})
    return pd.DataFrame(rows, columns=["series", "same", "same_n", "lag", "lag_n"])
