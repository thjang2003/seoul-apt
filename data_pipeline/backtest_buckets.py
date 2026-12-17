"""구간별 점수 기준 검증 (v0.15, 2026-12-16 사용자 요청: "연식 0~5년, 5~10년처럼 구간마다 상승률 차이가 얼마나 나는지,
세대수·거래량 등 기준마다 백테스트하고 그에 따라 점수를 세분화(배수 조정)").

backtest.py의 패널(기준 시점 T × 단위, T까지 자료로 계산한 기준값과 이후 변화)을 그대로 쓴다.
- 이듬해 차이 x = 단위의 이듬해 ㎡당 중위가 변화 − 같은 구·같은 시점 단위들의 변화 중위값 (%p, 같은 구 안 비교)
- 단독 비교: 구간마다 x의 중위값을 시점별로 구하고 시점 평균과 양(+)인 시점 수를 본다. 다른 기준과 겹치는 효과가 섞인다
  (예: 신축은 대개 대단지이고 역에 가깝다).
- 함께 고려: 시점마다 모든 기준의 구간 표시를 한 회귀에 넣어(x를 ±50%에서 자름) 기준마다 다른 기준이 같을 때의 구간 차이를
  구하고, 구간 단위 수로 가중한 평균이 0이 되게 맞춘다.
- 점수에 쓸 값: 함께 고려한 값의 시점 평균을 시점 사이 흔들림만큼 0 쪽으로 줄인다(제임스-스타인 꼴:
  평균 × max(0, 1 − 표준오차² / 평균²), 표준오차 = 시점별 값의 표준편차 ÷ √시점 수). 시점마다 방향이 엇갈린 구간은 0에 가까워져
  점수에 거의 영향을 주지 않는다(검증이 약한 기준의 배수가 저절로 작아진다).
구간이 T에 단위 min_units개보다 적으면 그 시점 값은 비운다. 미래를 예측하지 않으며, 지난 6개 시점(2019~2024년)에서 있었던 일이다.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

MISSING = "자료 없음"
# 지금 단지 목록(좌표·단지 정보)에 없는 단지: 그 뒤 재건축 등으로 없어졌거나 최근 거래가 없어 지금 조건을 모르는 단지.
# 지금 조건으로 매기는 기준(세대수·역·학교·학원·업무지구·조건 대비 가격)에서 '자료 없음'과 섞이지 않게 따로 둔다(앱 단지는 여기 들지 않음)
GONE = "지금 목록에 없는 단지"


def excess(panel: pd.DataFrame, h: int = 1) -> pd.Series:
    """같은 구·같은 시점 가운데 대비 h년 뒤 변화."""
    f = panel[f"f{h}"]
    return f - f.groupby([panel["t"], panel["sgg_cd"]], observed=True).transform("median")


def assign(panel: pd.DataFrame, sig: str, spec: dict, gone: pd.Series | None = None) -> tuple[pd.Series, list[str]]:
    """단위마다 구간 번호(0부터)와 구간 이름. 값이 없으면 '자료 없음' 구간, gone(참인 행)은 그 뒤 'GONE' 구간.

    spec: {"edges": [아래 경계...] (첫 값이 None이면 −∞), "labels": [...]} 또는 {"q5": True} (구 안 5분위)
    """
    v = pd.to_numeric(panel[sig], errors="coerce") if sig in panel.columns else pd.Series(np.nan, index=panel.index)
    if spec.get("q5"):
        labels = list(spec.get("labels") or ["구 안 하위 20%", "20~40%", "40~60%", "60~80%", "구 안 상위 20%"])
        pct = v.groupby([panel["t"], panel["sgg_cd"]], observed=True).rank(pct=True)
        idx = np.ceil(pct * 5).clip(1, 5) - 1
    else:
        edges = [(-math.inf if e is None else float(e)) for e in spec["edges"]]
        labels = list(spec["labels"])
        idx = pd.Series(np.searchsorted(np.array(edges), v.to_numpy(float), side="right") - 1, index=panel.index, dtype=float)
        idx = idx.where(idx >= 0, 0)
    nb = len(labels)
    if gone is not None:
        v = v.where(~gone.reindex(panel.index, fill_value=False).astype(bool))
    out = idx.where(v.notna(), nb).astype(int)
    if (out == nb).any():
        labels = labels + [MISSING]
    if gone is not None:
        g = gone.reindex(panel.index, fill_value=False).astype(bool)
        if g.any():
            out = out.where(~g, len(labels))
            labels = labels + [GONE]
    return out, labels


def _by_t(x: pd.Series, idx: pd.Series, t: pd.Series, nb: int, min_units: int, fn) -> pd.DataFrame:
    """행 = 구간, 열 = 시점. 구간 단위가 min_units보다 적은 시점은 비운다."""
    d = pd.DataFrame({"x": x, "b": idx, "t": t}).dropna(subset=["x"])
    g = d.groupby(["b", "t"])["x"]
    val = g.agg(fn).unstack("t")
    cnt = g.size().unstack("t")
    val = val.where(cnt >= min_units)
    return val.reindex(range(nb))


def shrink(vals: np.ndarray, min_dates: int = 3) -> float:
    """시점별 값 → 시점 평균을 흔들림만큼 0 쪽으로 줄인 값."""
    v = vals[np.isfinite(vals)]
    if len(v) < min_dates:
        return 0.0
    m = float(v.mean())
    if m == 0:
        return 0.0
    se2 = float(v.std(ddof=1) ** 2 / len(v))
    return m * max(0.0, 1.0 - se2 / (m * m))


def univariate(panel: pd.DataFrame, x: pd.Series, idx: pd.Series, nb: int, min_units: int = 20) -> dict:
    tab = _by_t(x, idx, panel["t"], nb, min_units, "median")
    return {
        "n": [int(c) for c in idx.groupby(idx).size().reindex(range(nb), fill_value=0)],
        "by_t": tab,
        "mean": tab.mean(axis=1, skipna=True).to_numpy(),
        "pos": (tab > 0).sum(axis=1).to_numpy(),
        "dates": tab.notna().sum(axis=1).to_numpy(),
    }


def joint(panel: pd.DataFrame, x: pd.Series, specs: dict[str, tuple[pd.Series, int]], min_units: int = 20) -> dict:
    """기준을 함께 넣은 회귀로 구간 차이(구간 단위 수 가중 평균 0). {기준: {"by_t": 표, "mean", "pos", "dates", "used"}}"""
    ok = x.notna()
    xs = x.clip(-0.5, 0.5)
    times = sorted(panel.loc[ok, "t"].unique())
    est: dict[str, dict] = {s: {} for s in specs}
    for t in times:
        m = (ok & (panel["t"] == t)).to_numpy()
        cols, names = [np.ones(int(m.sum()))], []
        counts: dict[str, np.ndarray] = {}
        for s, (idx, nb) in specs.items():
            b = idx.to_numpy()[m]
            cnt = np.bincount(b, minlength=nb)
            counts[s] = cnt
            ref = int(cnt.argmax())
            for k in range(nb):
                if k != ref and cnt[k] > 0:
                    cols.append((b == k).astype(float))
                    names.append((s, k))
        a = np.column_stack(cols)
        coef = np.linalg.lstsq(a, xs.to_numpy()[m], rcond=None)[0]
        eff = {s: np.zeros(nb) for s, (_, nb) in specs.items()}
        for (s, k), c in zip(names, coef[1:]):
            eff[s][k] = c
        for s, (_, nb) in specs.items():
            cnt = counts[s]
            e = eff[s] - np.average(eff[s], weights=np.maximum(cnt, 0)) if cnt.sum() else eff[s]
            est[s][t] = np.where(cnt >= min_units, e, np.nan)
    out = {}
    for s, (_, nb) in specs.items():
        tab = pd.DataFrame(est[s], index=range(nb))
        out[s] = {
            "by_t": tab,
            "mean": tab.mean(axis=1, skipna=True).to_numpy(),
            "pos": (tab > 0).sum(axis=1).to_numpy(),
            "dates": tab.notna().sum(axis=1).to_numpy(),
            "used": np.array([shrink(tab.loc[k].to_numpy(float)) for k in range(nb)]),
        }
    return out


def bucket_backtest(panel: pd.DataFrame, specs: dict[str, dict], variants: dict[str, list[str]] | None = None,
                    h: int = 1, min_units: int = 20, gone: pd.Series | None = None, gone_sigs: set[str] | None = None) -> dict:
    """기준(백테스트 신호)별 구간 결과.

    specs: {신호: 구간 정의}. 함께 고려하는 회귀에는 variants의 각 묶음에서 첫 신호만 넣고(예: 상승률 c1·c2·c3 중 c3),
    나머지 신호는 그 자리에 바꿔 넣어 따로 돌린다.
    gone·gone_sigs: gone이 참인 행(지금 목록에 없는 단지)은 gone_sigs 신호에서 따로 'GONE' 구간에 넣는다.
    반환: {신호: {"spec", "labels", "n", "uni": {...}, "joint": {...}}}
    """
    variants = variants or {}
    x = excess(panel, h)
    gs = gone_sigs or set()
    assigned = {s: assign(panel, s, spec, gone if s in gs else None) for s, spec in specs.items() if s in panel.columns}
    alt = {s for vs in variants.values() for s in vs[1:]}
    base = {s: (idx, len(lab)) for s, (idx, lab) in assigned.items() if s not in alt}
    joint_res = joint(panel, x, base, min_units)
    for vs in variants.values():
        for s in vs[1:]:
            if s not in assigned:
                continue
            swap = {k: v for k, v in base.items() if k != vs[0]}
            swap[s] = (assigned[s][0], len(assigned[s][1]))
            joint_res[s] = joint(panel, x, swap, min_units)[s]
    out = {}
    for s, (idx, labels) in assigned.items():
        out[s] = {"spec": specs[s], "labels": labels, "uni": univariate(panel, x, idx, len(labels), min_units),
                  "joint": joint_res.get(s)}
        out[s]["n"] = out[s]["uni"]["n"]
    return out


def by_group(tab: pd.DataFrame, groups: dict) -> dict[str, dict[str, np.ndarray]]:
    """시점별 표(행 = 구간, 열 = 시점)를 시점 묶음(예: 정부 계열)마다 평균·양인 시점 수·시점 수로 줄인다."""
    out = {}
    labels = sorted({g for g in groups.values() if g})
    for g in labels:
        cols = [c for c in tab.columns if groups.get(pd.Timestamp(c)) == g]
        sub = tab[cols] if cols else pd.DataFrame(index=tab.index)
        out[g] = {
            "mean": sub.mean(axis=1, skipna=True).to_numpy() if cols else np.full(len(tab), np.nan),
            "pos": (sub > 0).sum(axis=1).to_numpy() if cols else np.zeros(len(tab), int),
            "dates": sub.notna().sum(axis=1).to_numpy() if cols else np.zeros(len(tab), int),
        }
    return out


def to_json(res: dict, scale_digits: int = 4, groups: dict | None = None, dims: dict[str, dict] | None = None) -> dict:
    """backtest.json에 싣는 요약: 구간 정의·이름·단위×시점 수, 단독 평균·양인 시점, 함께 고려 평균·양인 시점, 점수에 쓸 값.

    groups({시점: 묶음 이름})를 주면 묶음마다 단독·함께 고려 평균과 양인 시점·시점 수를 "byg"에 더한다.
    dims({나눠 보기 이름: {시점: 묶음 값}}, v0.16~)를 주면 같은 값을 나눠 보기마다 "byd"에 더한다(예: 정부 계열, 서울 시장 흐름).
    (함께 고려의 시점 수는 단독과 같다: 둘 다 구간 단위 min_units개 이상인 시점만 쓴다.)
    """
    r4 = lambda a: [None if not np.isfinite(v) else round(float(v), scale_digits) for v in a]  # noqa: E731
    ints = lambda a: [int(v) for v in a]  # noqa: E731
    out = {}
    for s, r in res.items():
        spec = r["spec"]
        j = r["joint"] or {}
        out[s] = {
            "kind": "q5" if spec.get("q5") else "edges",
            **({} if spec.get("q5") else {"edges": spec["edges"]}),
            "labels": r["labels"], "n": r["n"],
            "uni": r4(r["uni"]["mean"]), "upos": ints(r["uni"]["pos"]), "udates": ints(r["uni"]["dates"]),
            "joint": r4(j.get("mean", [])), "jpos": ints(j.get("pos", [])),
            "used": r4(j.get("used", [])),
        }
        def split(by: dict) -> dict:
            ug = by_group(r["uni"]["by_t"], by)
            jg = by_group(j["by_t"], by) if j else {}
            return {
                g: {"uni": r4(ug[g]["mean"]), "upos": ints(ug[g]["pos"]),
                    "joint": r4(jg[g]["mean"]) if g in jg else [], "jpos": ints(jg[g]["pos"]) if g in jg else [],
                    "dates": ints(ug[g]["dates"])}
                for g in ug
            }

        if groups:
            out[s]["byg"] = split(groups)
        if dims:
            out[s]["byd"] = {d: split(by) for d, by in dims.items() if any(v for v in by.values())}
    return out
