"""조건 대비 가격 (v0.15, 2026-12-16 사용자 요청: "다 감안했을 때 지금 가격이 합리적인가, 싼 거야 비싼 거야").

질문: 비슷한 위치·조건의 단지들 시세로 보면 이 단지의 지금 기준 가격은 낮은 편인가 높은 편인가?

방법 (기준값은 config/value.yaml, 설명은 docs/value.md)
1. 조건 계수 β: 지금 기준 ㎡당 가격의 로그를 조건(연식 꺾은선, 세대수 로그, 평형, 역까지 거리, 역과 높이 차, 초등학교 거리,
   학원 수, 업무지구 접근성)과 법정동 고정효과로 회귀한다(거래 수 무게). 같은 동 안 단지끼리의 차이로 조건 값을 잰다.
2. 위치 몫: 단위마다 (로그 ㎡당 가격 − 조건 몫)을 같은 구 주변 단지끼리 가까울수록 큰 무게로 평균한다. 이 단지 자신(다른 평형
   포함)은 빼고, 주변 단지가 적으면 구 평균(이 단지 빼고) 쪽으로 당긴다.
3. 예상 ㎡당 가격 = exp(위치 몫 + 이 단지 조건 몫). 조건 대비 가격 vr = 로그(지금 기준 ㎡당 가격 ÷ 예상) (화면에는 exp(vr) − 1).

같은 평형끼리 비교 (v0.20, 2026-12-17 사용자 요청: "조건 대비 가격을 비교할 때 같은 평형대로 비교해 주세요. 요즘은 59랑 84도
평당가 차이가 꽤 나기 때문에 똑같은 평형으로 비교해야 정확할 것 같습니다", 설정 same_group):
- 1의 조건 계수는 같은 법정동·같은 면적 그룹 안 단지끼리 비교해 잰다(동 × 면적 그룹 고정효과). 면적 그룹 차이는 따로
  동 고정효과 회귀로 재어 3의 구 평균 대체값에만 쓴다.
- 2의 주변 단지는 같은 면적 그룹 단위만 쓰고, 주변에 같은 그룹이 적으면 같은 구·같은 그룹 평균(이 단지 빼고) 쪽으로 당긴다.
  같은 구에 같은 그룹이 거의 없으면 구 평균에 서울 전체에서 잰 면적 그룹 차이를 더한 값으로 당긴다.

비교 단지는 200세대 이상만 (v0.21, 2026-12-17 사용자 요청: "최소 200세대는 넘는 아파트로 해 주세요. 50세대도 안 되는 아파트
같지도 않은 비교군은 비교군으로서 의미가 없어 보입니다", 설정 comp_min_hh):
- 2의 주변 단지와 구 평균·구의 같은 그룹 평균은 세대수가 comp_min_hh 이상인 단지만 쓴다(세대수 정보가 없는 단지도 뺀다).
- 1의 조건 계수는 모든 단지로 잰다: 작은 단지의 예상 가격은 큰 단지 시세를 세대수 차이만큼 고친 값이라 작은 단지까지 넣어
  세대수 효과를 재야 한다. 이 단지 자신이 작아도 조건 대비 가격은 계산한다(오차가 커서 화면에 세대수별 오차를 함께 적는다).

세대수를 모르는 단지는 싣지 않는다 (v0.23, 2026-12-17 사용자 결정 "세대수 모르면 숨기기", 설정 hide_unknown_hh):
- 세대수 정보가 없는 단지는 vr을 비운다(NaN). 계산한 값은 vr_all에 남겨 정확도 표(세대수 정보 없음 줄)에만 쓴다.
  비교 단지와 규모를 알 수 없어 오차가 표현 경계보다 크기 때문이다. 앱은 값을 보여 주지 않고 점수는 50점(가운데),
  과거 검증(backtest.py)도 같은 vr을 쓰므로 이런 단지를 뺀다.

주변 단지 j가 예상 가격에 들어가는 몫은 "j의 ㎡당 가격 × exp((이 단지 조건 − j 조건)·β)"이다. 상세 화면에 무게가 큰 비교 단위를
그대로 보여 준다. 자기 단지를 빼고 맞히므로 vr은 정직한 예측 오차이며, 자료에 없는 차이(동·향·조망·브랜드·관리·재건축 진행 등)가
모두 여기에 들어간다.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ
from .settings import load_config

UNIT = ["apt_id", "area_group"]
LAT0 = 37.55


def value_config() -> dict:
    return load_config("value")


def static_table(complexes: pd.DataFrame | None = None) -> pd.DataFrame:
    """단지별 시점에 따라 바뀌지 않는 조건(색인 apt_id): 세대수 hh, 역까지 거리 sd(m), 역과 높이 차 크기 hl(m),
    초등학교 거리 el(m), 학원 수 ac, 업무지구 원값 cm, 좌표 lat·lon. 표가 없으면 그 열은 비운다."""
    from .commute import load_commute
    from .location import load_location
    from .school_zone import load_school_zone

    parts: list[pd.DataFrame] = []
    loc = load_location()
    if loc is not None:
        parts.append(pd.DataFrame({"sd": loc["st_m"].astype(float), "hl": loc["hd_m"].astype(float).abs(),
                                   "lat": loc["lat"].astype(float), "lon": loc["lon"].astype(float)}).set_index(loc["id"]))
    sz = load_school_zone()
    if sz is not None:
        parts.append(pd.DataFrame({"el": pd.to_numeric(sz["el_m"], errors="coerce"),
                                   "ac": pd.to_numeric(sz["ac_n"], errors="coerce")}).set_index(sz["id"]))
    cm = load_commute()
    if cm is not None:
        parts.append(pd.DataFrame({"cm": pd.to_numeric(cm["raw"], errors="coerce")}).set_index(cm["id"]))
    if complexes is not None and not complexes.empty:
        hh = complexes[["apt_id", "hh"]].dropna().drop_duplicates("apt_id").set_index("apt_id")["hh"].astype(float)
        parts.append(hh.to_frame())
    out = pd.concat(parts, axis=1) if parts else pd.DataFrame()
    for c in ("hh", "sd", "hl", "el", "ac", "cm", "lat", "lon"):
        if c not in out.columns:
            out[c] = np.nan
    out.index.name = "apt_id"
    return out[["hh", "sd", "hl", "el", "ac", "cm", "lat", "lon"]]


def build_input(now_u: pd.DataFrame, n12: pd.Series, info: pd.DataFrame, static: pd.DataFrame) -> pd.DataFrame:
    """조건 대비 가격 계산 입력 표.

    now_u: 색인 UNIT, 열 now_ppm(지금 기준 ㎡당 가격)
    n12: 색인 UNIT, 최근 12개월 거래 수
    info: 색인 apt_id, 열 sgg_cd·dong·built (metrics.complex_info)
    static: static_table()
    """
    u = now_u[["now_ppm"]].rename(columns={"now_ppm": "ppm"}).join(n12.rename("n"), how="left").reset_index()
    u["n"] = u["n"].fillna(1)
    u = u.join(info[["sgg_cd", "dong", "built"]], on="apt_id").join(static, on="apt_id")
    u["area_group"] = u["area_group"].astype(str)
    u["sgg_cd"] = u["sgg_cd"].astype(str)
    return u[np.isfinite(u["ppm"].astype(float)) & (u["ppm"].astype(float) > 0)].reset_index(drop=True)


def _hinge(x: np.ndarray, knots: list[float]) -> np.ndarray:
    return np.column_stack([x] + [np.maximum(0.0, x - k) for k in knots])


def _fill(v: pd.Series, default: float) -> np.ndarray:
    a = pd.to_numeric(v, errors="coerce").to_numpy(float)
    ok = np.isfinite(a)
    fill = float(np.median(a[ok])) if ok.any() else default
    return np.where(ok, a, fill)


def design(u: pd.DataFrame, year: int, cfg: dict, groups: list[str] | None = None) -> tuple[np.ndarray, list[str]]:
    """조건 행렬과 열 이름. 값이 없으면 중위값으로 채우고, 세대수는 없음 표시를 더한다(단지 정보에 없는 작은 단지)."""
    cols: list[np.ndarray] = []
    names: list[str] = []
    ak = list(cfg["age_knots"])
    age = np.clip(year - _fill(u["built"], year - 20), 0, 60)
    cols.append(_hinge(age, ak))
    names += ["age"] + [f"age>{k}" for k in ak]
    hh = pd.to_numeric(u["hh"], errors="coerce").to_numpy(float)
    miss = ~(np.isfinite(hh) & (hh > 0))
    lh = np.log(np.where(miss, np.nan, hh))
    lh = np.where(miss, np.nanmedian(lh) if (~miss).any() else math.log(500), lh)
    cols.append(np.column_stack([lh, miss.astype(float)]))
    names += ["log_hh", "hh_missing"]
    base = str(cfg.get("baseline_group", "59"))
    groups = groups if groups is not None else sorted({str(g) for g in u["area_group"]} - {base}, key=lambda s: float(s))
    g = u["area_group"].astype(str).to_numpy()
    for k in groups:
        cols.append((g == k).astype(float)[:, None])
        names.append(f"g{k}")
    sk = [math.log(k) for k in cfg["sd_knots_m"]]
    sd = np.log(np.clip(_fill(u["sd"], 500.0), 50, 3000))
    cols.append(_hinge(sd, sk))
    names += ["log_sd"] + [f"sd>{k}" for k in cfg["sd_knots_m"]]
    hl = np.minimum(np.abs(_fill(u["hl"], 0.0)), 60)
    cols.append(_hinge(hl, list(cfg["hill_knots_m"])))
    names += ["hill"] + [f"hill>{k}" for k in cfg["hill_knots_m"]]
    el = np.clip(_fill(u["el"], 350.0), 0, 1500) / 100
    cols.append(_hinge(el, [k / 100 for k in cfg["el_knots_m"]]))
    names += ["el100"] + [f"el>{k}" for k in cfg["el_knots_m"]]
    cols.append(np.log1p(np.maximum(_fill(u["ac"], 100.0), 0))[:, None])
    names.append("log_ac")
    cols.append(_fill(u["cm"], 2.0)[:, None])
    names.append("cm")
    return np.column_stack(cols), names


def _onehot(keys: np.ndarray) -> np.ndarray:
    codes, uniq = pd.factorize(keys)
    fe = np.zeros((len(keys), len(uniq)))
    fe[np.arange(len(keys)), codes] = 1.0
    return fe


def _wls(x: np.ndarray, y: np.ndarray, w: np.ndarray, ridge: float = 1e-3) -> np.ndarray:
    sw = np.sqrt(w)
    a = x * sw[:, None]
    return np.linalg.solve(a.T @ a + ridge * np.eye(a.shape[1]), a.T @ (y * sw))


def _xy(u: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    lat = pd.to_numeric(u["lat"], errors="coerce").to_numpy(float)
    lon = pd.to_numeric(u["lon"], errors="coerce").to_numpy(float)
    return (lon - 127.0) * M_PER_DEG_LON_EQ * math.cos(math.radians(LAT0)), (lat - LAT0) * M_PER_DEG_LAT


def comparable_mask(u: pd.DataFrame, cfg: dict) -> np.ndarray:
    """예상 가격의 비교 단지로 쓸 수 있는 단위: 세대수가 comp_min_hh 이상 (v0.21~, 세대수 정보가 없으면 뺀다).
    설정이 없거나 0이면 모두 쓴다."""
    m = cfg.get("comp_min_hh")
    if not m:
        return np.ones(len(u), dtype=bool)
    hh = pd.to_numeric(u["hh"], errors="coerce").to_numpy(float)
    return np.isfinite(hh) & (hh >= float(m))


def condition_value(u: pd.DataFrame, year: int, cfg: dict | None = None, top: int = 0, chunk: int = 600):
    """조건 대비 가격.

    u: build_input() 표 (apt_id, area_group, ppm, n, sgg_cd, dong, built, hh, sd, hl, el, ac, cm, lat, lon)
    반환: (out, comps, fit)
      out: 색인 UNIT, 열 vr(로그), exp_ppm(예상 ㎡당 가격), ws(주변 무게 합), prior(구 평균 몫 0~1)
      comps: top > 0이면 {(apt_id, area_group): [[apt_id, area_group, 거리 m, ㎡당 가격, 조건 보정 배수, 몫], ...]}
      fit: {"beta": {이름: 계수}, "groups": [...], "units": 수, "dongs": 수}
    """
    cfg = cfg or value_config()
    u = u.reset_index(drop=True)
    n = len(u)
    if n == 0:
        return pd.DataFrame(columns=["vr", "exp_ppm", "ws", "prior"]), {}, {"beta": {}, "groups": [], "units": 0, "dongs": 0}
    y = np.log(u["ppm"].to_numpy(float))
    w = np.minimum(u["n"].to_numpy(float), float(cfg["weight_cap"]))
    x, names = design(u, year, cfg)
    groups = [s[1:] for s in names if s.startswith("g")]
    grp = u["area_group"].astype(str).to_numpy()
    same_group = bool(cfg.get("same_group", False))
    dong = (u["sgg_cd"].astype(str) + "|" + u["dong"].fillna("?").astype(str)).to_numpy()
    ym = float(np.average(y, weights=w))
    elig = comparable_mask(u, cfg)
    if same_group:
        # 조건 계수: 같은 동·같은 면적 그룹 안에서 비교 (면적 그룹 열은 고정효과에 흡수되므로 뺀다)
        isg = np.array([s.startswith("g") for s in names])
        xc = x[:, ~isg]
        fe = _onehot(np.char.add(np.char.add(dong.astype(str), "|"), grp.astype(str)))
        bc = _wls(np.column_stack([fe, xc]), y - ym, w)[fe.shape[1]:]
        # 면적 그룹 차이: 조건 몫을 뺀 값을 동 고정효과 + 그룹으로 회귀 (구 평균 대체값에만 쓰임)
        r = y - xc @ bc
        fe = _onehot(dong)
        bg = _wls(np.column_stack([fe, x[:, isg]]), r - float(np.average(r, weights=w)), w)[fe.shape[1]:]
        beta = np.zeros(len(names))
        beta[~isg], beta[isg] = bc, bg
        n_fe = len(set(dong.tolist()))
    else:
        fe = _onehot(dong)
        beta = _wls(np.column_stack([fe, x]), y - ym, w)[fe.shape[1]:]
        n_fe = fe.shape[1]
    xb = x @ beta
    adj = y - xb  # 위치 몫(조건을 뺀 값)

    gu = u["sgg_cd"].astype(str).to_numpy()
    cid, _ = pd.factorize(u["apt_id"])
    # 구 평균은 비교할 수 있는 단지(세대수 기준)만으로, 이 단지(모든 평형)를 빼고 낸다
    we = w * elig
    s_gu = pd.Series(adj * we).groupby(gu).transform("sum").to_numpy()
    w_gu = pd.Series(we).groupby(gu).transform("sum").to_numpy()
    s_c = pd.Series(adj * we).groupby(cid).transform("sum").to_numpy()
    w_c = pd.Series(we).groupby(cid).transform("sum").to_numpy()
    rest = w_gu - w_c
    glob = float(np.average(adj, weights=we)) if we.sum() > 0 else float(np.average(adj, weights=w))
    gm = np.where(rest > 1e-9, (s_gu - s_c) / np.where(rest > 1e-9, rest, 1), glob)
    if same_group:
        # 같은 구·같은 면적 그룹 평균(이 단위 빼고, 한 단지에 같은 그룹 단위는 하나뿐)을 구 평균 쪽으로 group_prior건어치 당긴다
        key = np.char.add(np.char.add(gu.astype(str), "|"), grp.astype(str))
        s_g = pd.Series(adj * we).groupby(key).transform("sum").to_numpy()
        w_g = pd.Series(we).groupby(key).transform("sum").to_numpy()
        gp = float(cfg.get("group_prior", 3))
        gm = (s_g - adj * we + gp * gm) / (w_g - we + gp)

    lam = float(cfg["gu_prior"])
    h = float(cfg["bandwidth_m"])
    px, py = _xy(u)
    has = np.isfinite(px) & np.isfinite(py)
    f = gm.copy()
    ws = np.zeros(n)
    comps: dict = {}
    idx = np.where(has)[0]
    same_gu = bool(cfg.get("same_gu_only", True))
    for s in range(0, len(idx), chunk):
        ii = idx[s:s + chunk]
        d = np.hypot(px[ii, None] - px[None, idx], py[ii, None] - py[None, idx])
        k = np.exp(-0.5 * (d / h) ** 2)
        k[d > 4 * h] = 0.0
        if same_gu:
            k *= gu[ii, None] == gu[None, idx]
        k *= cid[ii, None] != cid[None, idx]
        if same_group:
            k *= grp[ii, None] == grp[None, idx]
        k *= elig[None, idx]
        kw = k * w[None, idx]
        sw = kw.sum(axis=1)
        f[ii] = (kw @ adj[idx] + lam * gm[ii]) / (sw + lam)
        ws[ii] = sw
        if top > 0:
            m = min(top, len(idx))
            best = np.argpartition(-kw, m - 1, axis=1)[:, :m]
            for r, i in enumerate(ii):
                js = best[r][np.argsort(-kw[r, best[r]])]
                rows = []
                for jj in js:
                    if kw[r, jj] <= 0:
                        continue
                    j = idx[jj]
                    rows.append([str(u.at[j, "apt_id"]), str(u.at[j, "area_group"]), int(round(d[r, jj])),
                                 float(math.exp(y[j])), float(math.exp(xb[i] - xb[j])), float(kw[r, jj] / (sw[r] + lam))])
                comps[(str(u.at[i, "apt_id"]), str(u.at[i, "area_group"]))] = rows
    exp_log = f + xb
    vr_all = y - exp_log
    # 세대수를 모르는 단지는 vr을 비운다 (v0.23~, 설정 hide_unknown_hh). 계산값은 vr_all에 남긴다
    hide = np.zeros(len(u), dtype=bool)
    if cfg.get("hide_unknown_hh"):
        hh = pd.to_numeric(u["hh"], errors="coerce").to_numpy(float)
        hide = ~(np.isfinite(hh) & (hh > 0))
    out = pd.DataFrame({
        "apt_id": u["apt_id"], "area_group": u["area_group"].astype(str),
        "vr": np.where(hide, np.nan, vr_all), "vr_all": vr_all,
        "exp_ppm": np.exp(exp_log), "ws": ws, "prior": lam / (ws + lam),
    }).set_index(UNIT)
    fit = {"beta": dict(zip(names, map(float, beta))), "groups": groups, "units": int(n), "dongs": int(n_fe),
           "same_group": same_group, "comparable_units": int(elig.sum()),
           "hidden_units": int((hide & np.isfinite(vr_all)).sum())}
    return out, comps, fit


def accuracy(vr: pd.Series, n: pd.Series, hh: pd.Series | None = None, min_hh: float | None = None,
             vr_all: pd.Series | None = None) -> dict:
    """자기 단지를 빼고 맞힌 오차: |지금 기준 ÷ 예상 − 1|의 중위값(전체, 최근 12개월 거래 수별, 세대수별).
    전체·거래 수별은 화면에 싣는 값(vr, 비운 단위는 뺌)으로 낸다.
    hh(색인 UNIT, 세대수)와 min_hh를 주면 by_hh에 [이름, 오차 중위, 단위 수, 키]를 [min_hh 이상, 미만, 정보 없음] 순으로 넣는다.
    vr_all(비우기 전 값, v0.23~)을 주면 by_hh는 그 값으로 내서 싣지 않는 세대수 정보 없음 단위의 오차도 남긴다."""
    vr = vr.astype(float).dropna()
    e = (np.exp(vr) - 1).abs()
    nn = n.reindex(vr.index).astype(float)
    bins = [(1, 1, "1건"), (2, 2, "2건"), (3, 4, "3~4건"), (5, 9, "5~9건"), (10, 10**9, "10건 이상")]
    by = []
    for lo, hi, lab in bins:
        m = (nn >= lo) & (nn <= hi)
        if m.any():
            by.append([lab, round(float(e[m].median()), 4), int(m.sum())])
    out = {"median": round(float(e.median()), 4), "by_n": by, "units": int(len(e))}
    if hh is not None and min_hh:
        va = vr if vr_all is None else vr_all.astype(float).dropna()
        ea = (np.exp(va) - 1).abs()
        h = pd.to_numeric(hh.reindex(va.index), errors="coerce")
        mh = int(min_hh)
        rows = []
        for key, lab, m in (("big", f"{mh:,}세대 이상", h >= mh), ("small", f"{mh:,}세대 미만", (h > 0) & (h < mh)),
                            ("unknown", "세대수 정보 없음", h.isna() | (h <= 0))):
            if m.any():
                rows.append([lab, round(float(ea[m].median()), 4), int(m.sum()), key])
        out["by_hh"] = rows
    return out


def label_shares(vr: pd.Series, lab: dict) -> dict:
    """화면 표현 구간별 단위 비율 (많이 낮음·낮은 편·비슷함·높은 편·많이 높음). 비운 단위(NaN)는 뺀다."""
    p = np.exp(vr.astype(float).dropna()) - 1
    cuts = [-np.inf, lab["very_low"], lab["low"], lab["high"], lab["very_high"], np.inf]
    names = ["많이 낮음", "낮은 편", "비슷함", "높은 편", "많이 높음"]
    c = pd.cut(p, cuts, right=False, labels=names).value_counts(normalize=True)
    return {k: round(float(c.get(k, 0.0)), 4) for k in names}


def effects(fit: dict, cfg: dict, year: int) -> list[list]:
    """사람이 읽는 조건 효과: 같은 동네에서 조건 하나만 다를 때 ㎡당 가격 차이(배수 − 1)."""
    beta = fit.get("beta") or {}
    if not beta:
        return []
    names = list(beta)
    b = np.array([beta[k] for k in names])
    base = {"apt_id": "x", "area_group": str(cfg.get("baseline_group", "59")), "built": year - 15, "hh": 500.0,
            "sd": 500.0, "hl": 3.0, "el": 300.0, "ac": 100.0, "cm": 2.0}
    rows = [
        ("연식 5년 → 15년", {"built": year - 5}, {"built": year - 15}),
        ("연식 15년 → 25년", {"built": year - 15}, {"built": year - 25}),
        ("연식 25년 → 35년", {"built": year - 25}, {"built": year - 35}),
        ("세대수 300 → 1,000세대", {"hh": 300.0}, {"hh": 1000.0}),
        ("전용 59형 → 84형(㎡당)", {"area_group": "59"}, {"area_group": "84"}),
        ("역까지 300m → 800m", {"sd": 300.0}, {"sd": 800.0}),
        ("역과 높이 차 0 → 15m", {"hl": 0.0}, {"hl": 15.0}),
        ("초등학교까지 200m → 600m", {"el": 200.0}, {"el": 600.0}),
        ("학원 50 → 200곳", {"ac": 50.0}, {"ac": 200.0}),
        ("업무지구 접근성 1.5 → 2.5", {"cm": 1.5}, {"cm": 2.5}),
    ]
    out = []
    for label, a, c in rows:
        fr = pd.DataFrame([{**base, **a}, {**base, **c}])
        x, nm = design(fr, year, cfg, groups=fit.get("groups"))
        if nm != names:
            continue
        out.append([label, round(float(math.exp((x[1] - x[0]) @ b) - 1), 4)])
    return out
