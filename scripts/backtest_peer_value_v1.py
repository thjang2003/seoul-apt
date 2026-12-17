#!/usr/bin/env python3
"""조건 대비 가격의 새 비교 방식 "가격대 동행 비교군" 실험 백테스트 (2026-12-17, 사용자의 다른 대화에서 온 요청).

요청 요약: 배포된 v0.24 자료에서 리센츠 84형 조건 대비 가격 −11%는 비교군에 1978년식 재건축 단지(주공5단지)가 큰 몫으로 들어간
영향이 컸다. 같은 구·가까운 단지 대신, 서울 전체에서 같은 평형대 단지 중 과거 몇 해 동안 ㎡당 가격 수준이 해마다 대상 단지와
비슷했던(±5% 안) 단지를 짝으로 고르고, 지금 가격이 그 짝들 대비 과거 평균 비율에서 얼마나 벗어났는지를 신호로 써서
기존 백테스트와 같은 방법(구 안 순위 상관, 1·2년 뒤)으로 "낮을수록 더 올랐나"를 보고 지금 vr과 나란히 비교한다.
앱 코드와 배포 데이터(app/public/data)는 바꾸지 않는다. 결과는 docs/peer_value.md에만 쓴다.

방법 (기본값, 바꾼 값은 문서의 "변형"에 함께 싣는다)
- 기준 시점 T: backtest_signals_v7과 같은 2006~(기준일 − 2년)년의 기준일과 같은 날. 짝을 고를 과거 자료가 있어야 하므로
  실제로 신호가 나오는 것은 2011년 시점부터다(2~5년 전 창 4개가 2006년 이후에 있어야 함).
- 짝 고르기 기간: T 기준 2~10년 전 12개월 창 9개(창마다 거래 3건 이상일 때 그 해 ㎡당 중위가). 지금(T가 든 12개월)과 1년 전 창은
  쓰지 않는다(지금 가격으로 짝을 고르면 순환이 되고, 1년 전 창은 지금 창과 거래 기간이 가까워 최근 벌어진 차이를 지운다).
- 짝 조건: 같은 면적 그룹(평형대)의 다른 단지 단위, 두 단위 모두 값이 있는 창이 4개 이상이고 그중 2·3년 전 창이 하나 이상,
  그 창들 모두에서 ㎡당 가격 차이가 ±5% 안(|log 차이| ≤ log 1.05). T 기준 지금 기준 가격이 있어야 한다(T 앞 12개월에 거래 1건 이상).
- 짝 수: 차이의 제곱평균(RMS)이 작은 순으로 최대 10곳, 2곳 이상일 때만 신호를 낸다.
- 신호(로그): 짝마다 [log(대상 지금 기준 ㎡당 가격 ÷ 짝 지금 기준 ㎡당 가격) − 함께 있는 창들의 log(대상 ÷ 짝) 평균]을 구해 평균.
  0보다 작으면 대상 단지가 과거 짝들과의 가격 관계보다 지금 싸다는 뜻. 지금 기준 가격은 vr과 같은 T 기준 값(data_pipeline/now_price).
- 비교: data_pipeline/backtest.evaluate·summarize와 같은 구 안 순위 상관(ρ), 상위−하위 20% 차이, 판정(시점의 4분의 3 이상 같은 부호 +
  |ρ 평균| ≥ 0.05 + 정부 계열마다 과반). vr은 backtest_signals_v7과 같은 계산(data_pipeline/backtest.run)을 그대로 쓴다.
  두 신호가 모두 있는 단위×시점만으로도 다시 비교한다. 구간 비교는 앱의 조건 대비 가격 표현 경계(−20%, −10%, +10%, +20%)로 나눠
  이듬해 변화가 같은 구 가운데보다 몇 %p 높았는지(구간 중위값)를 시점마다 내 평균한다.
- 변형(기본값에서 한두 개만 바꿈): 평형대 제한 없음, 준공연도 ±10년, 둘 다, ±10%, 짝 200세대 이상, 지금 값을 12개월 중위로,
  짝 기간 2~5년 전(함께 있는 창 3개 이상).
- 예시: 기준일(T = 기준일)의 리센츠 면적 그룹별 짝과 신호를 기본값·±10%·평형대 제한 없음·2~5년 전으로 내고, 앱의 지금 조건 대비 가격
  (app/public/data/list/11710.json, 읽기만 함)과 나란히 적는다.

버전 이력
- v1 (2026-12-17): 최초 작성.

실행: python3 scripts/backtest_peer_value_v1.py [--cache 파일.pkl]   (원본 data/raw 필요, 약 6~8분. --cache를 주면 패널을 저장·재사용)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import math
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from data_pipeline.backtest import evaluate, run, summarize  # noqa: E402
from data_pipeline.kapt_match import load_complexes  # noqa: E402
from data_pipeline.metrics import UNIT, apply_filters, complex_info, hist_windows, metric_config, window_table  # noqa: E402
from data_pipeline.normalize import load_rents, load_trades  # noqa: E402
from data_pipeline.now_price import month_effects, now_config, now_prices  # noqa: E402
from data_pipeline.raw_store import Manifest  # noqa: E402
from data_pipeline.settings import load_config, setup_logging  # noqa: E402
from data_pipeline.value import static_table, value_config  # noqa: E402

log = logging.getLogger("peer_value")
DOC = ROOT / "docs" / "peer_value.md"
FIRST_YEAR = 2006
HORIZONS = [1, 2]
# 앱의 조건 대비 가격 표현 경계 (config/value.yaml label: 많이 낮음 −20% 미만 / 낮은 편 −10% 미만 / 비슷함 / 높은 편 +10% 이상 / 많이 높음 +20% 이상)
EDGES = [-0.20, -0.10, 0.10, 0.20]
BUCKET_NAMES = ["−20% 미만", "−20~−10%", "−10~+10%", "+10~+20%", "+20% 이상"]

# 기본값과 변형. 모든 변형은 기본값에서 한두 개만 바꾼다
BASE = {
    "match_ks": list(range(2, 11)),   # T 기준 2~10년 전 창
    "recent_ks": [2, 3],              # 이 창 중 하나는 함께 있어야 (짝 관계가 최근까지 이어졌는지)
    "min_common": 4,                  # 함께 있는 창 수 하한
    "band": 0.05,                     # 창마다 ㎡당 가격 차이 ±5% 안
    "max_peers": 10,
    "min_peers": 2,
    "same_group": True,               # 같은 면적 그룹(평형대)만
    "age_years": None,                # 준공연도 차이 상한 (None이면 제한 없음)
    "min_hh": None,                   # 짝의 세대수 하한 (None이면 제한 없음)
    "recent": "now",                  # 지금 값: now = T 기준 지금 기준 가격, med = T 앞 12개월 중위(3건 이상)
}
VARIANTS: dict[str, tuple[str, dict]] = {
    "pv": ("기본: 같은 평형대, ±5%, 2~10년 전 창", {}),
    "pv_g": ("평형대 제한 없음", {"same_group": False}),
    "pv_a": ("같은 평형대 + 준공연도 ±10년", {"age_years": 10}),
    "pv_ga": ("평형대 제한 없음 + 준공연도 ±10년", {"same_group": False, "age_years": 10}),
    "pv10": ("같은 평형대, ±10%", {"band": 0.10}),
    "pv_h": ("같은 평형대, 짝은 200세대 이상", {"min_hh": 200}),
    "pv_m": ("같은 평형대, 지금 값 = 최근 12개월 중위(3건 이상)", {"recent": "med"}),
    "pv5": ("같은 평형대, 짝 기간 2~5년 전(함께 있는 창 3개 이상)", {"match_ks": [2, 3, 4, 5], "min_common": 3}),
}
SHORT = {"pv": "기본", "pv_g": "평형대 제한 없음", "pv_a": "준공연도 ±10년", "pv_ga": "평형대 제한 없음 + 준공연도 ±10년",
         "pv10": "±10%", "pv_h": "짝 200세대 이상", "pv_m": "지금 값 12개월 중위", "pv5": "짝 기간 2~5년 전"}   # 요약 문장용 짧은 이름
EXAMPLE_VARIANTS = ["pv", "pv10", "pv_g", "pv5"]   # 리센츠 예시에 싣는 변형
EXAMPLE_NAMES = {"pv": "기본(±5%)", "pv10": "±10%", "pv_g": "평형대 제한 없음", "pv5": "짝 기간 2~5년 전"}


def _v7():
    """backtest_signals_v7의 정부 계열 붙이기(regimes_for)를 그대로 쓴다."""
    spec = importlib.util.spec_from_file_location("bt7", ROOT / "scripts" / "backtest_signals_v7.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def unit_arrays(unit_w: pd.DataFrame, min_n: int) -> tuple[pd.MultiIndex, np.ndarray]:
    """단위 색인과 창별 log ㎡당 중위가 배열 L[단위, k] (거래 min_n건 미만 창은 NaN)."""
    w = unit_w[unit_w["n"] >= min_n].set_index(UNIT + ["k"])["ppm"].astype("float64").unstack("k")
    kmax = int(unit_w["k"].max())
    w = w.reindex(columns=range(kmax + 1))
    return w.index, np.log(w.to_numpy(dtype="float64"))


def now_ppm_at(trades_f: pd.DataFrame, t: pd.Timestamp, cfg: dict) -> pd.Series:
    """T 기준 지금 기준 ㎡당 가격 (signals_at과 같은 계산)."""
    known = trades_f[(trades_f["deal_date"] <= t).to_numpy()]
    ncfg = now_config(cfg)
    eff, target = month_effects(known, t, ncfg)
    now_u, _ = now_prices(known, t, (t - pd.DateOffset(months=int(cfg["window_months"])), t), eff, target, ncfg)
    return now_u["now_ppm"].astype("float64")


def peer_signal(M: np.ndarray, rec: np.ndarray, tgt: np.ndarray, cand: np.ndarray, grp: np.ndarray, apt: np.ndarray,
                built: np.ndarray, hh: np.ndarray, p: dict, ks: list[int], chunk: int = 96) -> dict[str, np.ndarray]:
    """대상 단위(tgt 번호)마다 짝을 골라 신호를 낸다.

    M: [단위, 창] log ㎡당 중위가 (창 순서는 ks), rec: [단위] log 지금 값, cand: 짝 후보 번호.
    반환: {"sig": 신호(로그, 짝 모자라면 NaN), "np": 짝 수, "rms": 고른 짝 차이의 RMS 평균, "peers": [[짝 번호...], ...]}
    """
    band = math.log1p(p["band"])
    rk = [i for i, k in enumerate(ks) if k in p["recent_ks"]]
    out_sig = np.full(len(tgt), np.nan)
    out_np = np.zeros(len(tgt), dtype=int)
    out_rms = np.full(len(tgt), np.nan)
    peers: list[list[int]] = [[] for _ in range(len(tgt))]
    groups = np.unique(grp[tgt]) if p["same_group"] else [None]
    for g in groups:
        ti = np.nonzero(grp[tgt] == g)[0] if g is not None else np.arange(len(tgt))
        cj = cand[grp[cand] == g] if g is not None else cand
        if p["min_hh"] is not None:
            cj = cj[np.nan_to_num(hh[cj], nan=-1) >= p["min_hh"]]
        if len(ti) == 0 or len(cj) == 0:
            continue
        Mc = M[cj].astype("float32")
        vc = np.isfinite(Mc)
        Mc0 = np.where(vc, Mc, 0).astype("float32")
        for s in range(0, len(ti), chunk):
            rows = ti[s:s + chunk]
            u = tgt[rows]
            Mu = M[u].astype("float32")
            vu = np.isfinite(Mu)
            Mu0 = np.where(vu, Mu, 0).astype("float32")
            both = vu[:, None, :] & vc[None, :, :]
            D = np.where(both, Mu0[:, None, :] - Mc0[None, :, :], 0)
            cnt = both.sum(2)
            ok = (cnt >= p["min_common"]) & both[:, :, rk].any(2) & (np.abs(D).max(2) <= band)
            ok &= apt[u][:, None] != apt[cj][None, :]
            if p["age_years"] is not None:
                bu, bc = built[u][:, None], built[cj][None, :]
                ok &= np.isfinite(bu) & np.isfinite(bc) & (np.abs(bu - bc) <= p["age_years"])
            with np.errstate(invalid="ignore", divide="ignore"):
                rms = np.sqrt((D ** 2).sum(2) / cnt)
                past = D.sum(2) / cnt
            rms = np.where(ok, rms, np.inf)
            kk = min(p["max_peers"], rms.shape[1])
            part = np.argpartition(rms, kk - 1, axis=1)[:, :kk] if kk < rms.shape[1] else np.tile(np.arange(rms.shape[1]), (len(rows), 1))
            for r_i, row in enumerate(rows):
                sel = part[r_i]
                sel = sel[np.isfinite(rms[r_i, sel])]
                sel = sel[np.argsort(rms[r_i, sel])][: p["max_peers"]]
                out_np[row] = len(sel)
                peers[row] = [int(x) for x in cj[sel]]
                if len(sel) < p["min_peers"]:
                    continue
                dev = (rec[u[r_i]] - rec[cj[sel]]) - past[r_i, sel]
                out_sig[row] = float(np.mean(dev))
                out_rms[row] = float(np.mean(rms[r_i, sel]))
    return {"sig": out_sig, "np": out_np, "rms": out_rms, "peers": peers}


def bucket_table(panel: pd.DataFrame, col: str, h: int = 1) -> pd.DataFrame:
    """앱의 표현 경계로 나눈 구간마다, 시점별로 (이후 변화 − 같은 구·같은 시점 가운데) 중위값 → 시점 평균·+시점·단위×시점 수."""
    f = f"f{h}"
    d = panel.dropna(subset=[f]).copy()
    d["ex"] = d[f] - d.groupby(["t", "sgg_cd"], observed=True)[f].transform("median")
    d = d.dropna(subset=[col])
    d["b"] = np.digitize(np.expm1(d[col].to_numpy()), EDGES)
    rows = []
    for b, name in enumerate(BUCKET_NAMES):
        s = d[d["b"] == b].groupby("t")["ex"].agg(["median", "size"])
        s = s[s["size"] >= 20]
        rows.append({"구간": name, "단위×시점": int(d[d["b"] == b].shape[0]), "시점": len(s),
                     "평균": s["median"].mean() if len(s) else np.nan, "+시점": int((s["median"] > 0).sum())})
    return pd.DataFrame(rows)


def excess_mean(panel: pd.DataFrame, col: str, h: int = 1) -> tuple[float, int, int]:
    """신호가 있는 단위 전체의 (이후 변화 − 같은 구·같은 시점 가운데) 중위값 → 시점 평균, +시점, 시점 (구간표와 같은 계산)."""
    f = f"f{h}"
    d = panel.dropna(subset=[f]).copy()
    d["ex"] = d[f] - d.groupby(["t", "sgg_cd"], observed=True)[f].transform("median")
    s = d.dropna(subset=[col]).groupby("t")["ex"].agg(["median", "size"])
    s = s[s["size"] >= 20]
    return (float(s["median"].mean()) if len(s) else float("nan")), int((s["median"] > 0).sum()), len(s)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", help="패널·창 자료를 저장·재사용할 파일 (pickle)")
    args = ap.parse_args()
    setup_logging("peer_value")
    t0 = time.time()
    entries = Manifest().load()
    trade_entries = [e for (kind, _, _), e in entries.items() if kind == "trade"]
    if not trade_entries:
        log.error("매매 원본이 없습니다. 먼저 scripts/collect_trades_v2.py 를 실행하세요.")
        return 1
    as_of = max(pd.Timestamp(e["fetched_at"]) for e in trade_entries).tz_localize(None).normalize()
    cache = Path(args.cache) if args.cache else None
    trades = load_trades()
    cfg = metric_config()
    first = max(FIRST_YEAR, int(pd.Timestamp(trades["deal_date"].min()).year))
    offsets = [as_of.year - y for y in range(first, as_of.year - 1)]
    cfg = {**cfg, "history": {**cfg.get("history", {}), "max_years": max(offsets) + 6}}
    complexes, _ = load_complexes(trades, as_of)
    vstatic = static_table(complexes)
    if cache and cache.exists():
        with cache.open("rb") as fh:
            panel = pickle.load(fh)
        log.info(f"패널을 {cache}에서 읽음 ({len(panel):,}행)")
    else:
        rents = load_rents()
        panel, _, _ = run(trades, None if rents.empty else rents, as_of, cfg, offsets, HORIZONS,
                          value_static=vstatic, vcfg=value_config())
        if cache:
            with cache.open("wb") as fh:
                pickle.dump(panel, fh)
        log.info(f"기존 방식 패널(vr 포함): {len(panel):,}행 ({time.time() - t0:.0f}초)")

    trades_f = apply_filters(trades, cfg)
    wins = hist_windows(as_of, cfg["window_months"], int(cfg["history"]["max_years"]))
    unit_w = window_table(trades_f, wins, UNIT)
    min_n = int(cfg["sample"]["min_cagr_n"])
    uidx, L = unit_arrays(unit_w, min_n)
    pos = pd.Series(np.arange(len(uidx)), index=uidx)
    info = complex_info(trades)
    apt = np.array([a for a, _ in uidx])
    grp = np.array([g for _, g in uidx])
    apt_codes, apt_num = np.unique(apt, return_inverse=True)
    built = pd.Series(apt).map(info["built"]).astype("float64").to_numpy()
    hh = pd.Series(apt).map(vstatic["hh"] if "hh" in vstatic else pd.Series(dtype=float)).astype("float64").to_numpy()

    panel = panel.copy()
    panel["uid"] = pd.MultiIndex.from_frame(panel[UNIT]).map(lambda x: pos.get(x, -1)).astype(int)
    for key in VARIANTS:
        panel[key] = np.nan
        panel[f"{key}_np"] = 0
    coverage = []
    t1 = time.time()
    now_cache: dict[int, pd.Series] = {}
    for off in offsets:
        t = pd.Timestamp(as_of) - pd.DateOffset(years=off)
        rows = np.nonzero((panel["t"] == t).to_numpy() & (panel["uid"] >= 0).to_numpy())[0]
        if len(rows) == 0:
            continue
        now_s = now_cache.setdefault(off, now_ppm_at(trades_f, t, cfg))
        rec_now = np.full(len(uidx), np.nan)
        hit = now_s.index.map(lambda x: pos.get(x, -1)).to_numpy()
        rec_now[hit[hit >= 0]] = np.log(now_s.to_numpy()[hit >= 0])
        rec_med = L[:, off] if off < L.shape[1] else np.full(len(uidx), np.nan)
        cover = {"t": t, "units": len(rows), "vr": int(panel.loc[panel.index[rows], "vr"].notna().sum())}
        for key, (_, change) in VARIANTS.items():
            p = {**BASE, **change}
            ks = [k for k in p["match_ks"] if off + k < L.shape[1]]
            if len(ks) < p["min_common"]:
                continue
            M = L[:, [off + k for k in ks]]
            rec = rec_now if p["recent"] == "now" else rec_med
            enough = (np.isfinite(M).sum(1) >= p["min_common"]) & np.isfinite(M[:, [i for i, k in enumerate(ks) if k in p["recent_ks"]]]).any(1)
            cand = np.nonzero(enough & np.isfinite(rec))[0]
            tgt = panel["uid"].to_numpy()[rows]
            res = peer_signal(M, rec, tgt, cand, grp, apt_num, built, hh, p, ks)
            panel.loc[panel.index[rows], key] = res["sig"]
            panel.loc[panel.index[rows], f"{key}_np"] = res["np"]
            cover[key] = int(np.isfinite(res["sig"]).sum())
            if key == "pv":
                panel.loc[panel.index[rows], "pv_rms"] = res["rms"]
        coverage.append(cover)
        log.info(f"  {t.date()} 단위 {len(rows):,} · vr {cover['vr']:,} · 짝 신호 " + ", ".join(f"{k} {cover.get(k, 0):,}" for k in VARIANTS))
    log.info(f"짝 고르기 ({time.time() - t1:.0f}초)")

    bt7 = _v7()
    dates = sorted(pd.Timestamp(t) for t in panel["t"].unique())
    reg = bt7.regimes_for(dates)
    sigs = ["vr"] + list(VARIANTS)
    res = evaluate(panel, sigs, HORIZONS)
    summ = summarize(res, reg["camp"])
    both = panel[panel["vr"].notna() & panel["pv"].notna()]
    res_b = evaluate(both, ["vr", "pv"], HORIZONS)
    summ_b = summarize(res_b, reg["camp"])
    corr = both.groupby("t").apply(lambda d: d["vr"].rank().corr(d["pv"].rank()), include_groups=False)

    # 지금(기준일) 리센츠 예시: 기준일 그대로(T = 기준일, 창 2~10년 전)로 짝과 신호
    example = example_now(as_of, trades_f, cfg, L, uidx, pos, grp, apt_num, built, hh, info)
    write_doc(as_of, dates, panel, res, summ, summ_b, res_b, corr, pd.DataFrame(coverage), reg, example)
    log.info(f"→ {DOC.relative_to(ROOT)} ({time.time() - t0:.0f}초)")
    for r in summ.itertuples(index=False):
        log.info(f"  {r.signal:<6} {r.h}년 뒤: ρ {r.rho_mean:+.3f} (+{r.rho_pos}/{r.dates}) 상위−하위 {r.spread_mean * 100:+.1f}%p → {r.verdict}")
    return 0


def app_vr_now(name: str = "리센츠", code: str = "11710") -> dict[str, float]:
    """앱 목록 자료(읽기만)의 지금 조건 대비 가격(vr, 비율) — 면적 그룹 → 값."""
    path = ROOT / "app" / "public" / "data" / "list" / f"{code}.json"
    if not path.exists():
        return {}
    units = json.loads(path.read_text(encoding="utf-8")).get("units", [])
    return {str(u["g"]): float(u["vr"]) for u in units if u.get("nm") == name and u.get("vr") is not None}


def example_now(as_of, trades_f, cfg, L, uidx, pos, grp, apt_num, built, hh, info) -> list[dict]:
    """기준일 기준 리센츠(송파구 잠실동) 면적 그룹별 짝과 신호 (기본값과 EXAMPLE_VARIANTS)."""
    rec = np.full(len(uidx), np.nan)
    now_s = now_ppm_at(trades_f, pd.Timestamp(as_of), cfg)
    hit = now_s.index.map(lambda x: pos.get(x, -1)).to_numpy()
    rec[hit[hit >= 0]] = np.log(now_s.to_numpy()[hit >= 0])
    vr_app = app_vr_now()
    ids = [i for i, (a, _) in enumerate(uidx) if info["name"].get(a) == "리센츠" and str(a).startswith("11710")]
    out = []
    for i in ids:
        if not np.isfinite(rec[i]):
            continue
        row = {"g": uidx[i][1], "vr": vr_app.get(str(uidx[i][1])), "windows": int(np.isfinite(L[i, BASE["match_ks"]]).sum()), "by": {}}
        for key in EXAMPLE_VARIANTS:
            p = {**BASE, **VARIANTS[key][1]}
            ks = p["match_ks"]
            M = L[:, ks]
            rk = [j for j, k in enumerate(ks) if k in p["recent_ks"]]
            enough = (np.isfinite(M).sum(1) >= p["min_common"]) & np.isfinite(M[:, rk]).any(1)
            cand = np.nonzero(enough & np.isfinite(rec))[0]
            r = peer_signal(M, rec, np.array([i]), cand, grp, apt_num, built, hh, p, ks)
            peers = []
            for j in r["peers"][0]:
                both = np.isfinite(M[i]) & np.isfinite(M[j])
                dev = float((rec[i] - rec[j]) - np.mean(M[i, both] - M[j, both]))
                a = uidx[j][0]
                by = f"{int(built[j])}년" if np.isfinite(built[j]) else "준공연도 모름"
                grp_note = "" if uidx[j][1] == uidx[i][1] else f", {uidx[j][1]}형"
                peers.append(f"{info['name'].get(a, a)}({info['gu'].get(a, '')} {info['dong'].get(a, '')}, {by}{grp_note}) "
                             f"{np.expm1(dev) * 100:+.1f}%")
            row["by"][key] = {"np": int(r["np"][0]), "sig": float(r["sig"][0]), "rms": float(r["rms"][0]), "peers": peers}
        out.append(row)
    return sorted(out, key=lambda x: float(x["g"]))


def glance(summ, summ_b, corr, cov, panel, names) -> list[str]:
    """문서 맨 앞 요약 (숫자는 모두 아래 표에서)."""
    def row(sm, key, h):
        r = sm[(sm["signal"] == key) & (sm["h"] == h)]
        return None if r.empty else r.iloc[0]

    def desc(sm, key, h):
        r = row(sm, key, h)
        if r is None:
            return "—"
        neg = int(r["dates"]) - int(r["rho_pos"])
        return f"ρ {r['rho_mean']:+.3f} ({int(r['dates'])}개 시점 중 {neg}번 음수, 상위−하위 {r['spread_mean'] * 100:+.1f}%p) → {r['verdict']}"

    out = []
    for h in HORIZONS:
        out.append(f"- {h}년 뒤: 기본 신호 {desc(summ, 'pv', h)} / 지금 vr {desc(summ, 'vr', h)}.")
    b = {(k, h): row(summ_b, k, h) for k in ["vr", "pv"] for h in HORIZONS}
    if all(v is not None for v in b.values()):
        out.append("- 두 신호가 모두 있는 단위×시점만: " + ", ".join(
            f"{h}년 뒤 ρ 기본 {b[('pv', h)]['rho_mean']:+.3f} · vr {b[('vr', h)]['rho_mean']:+.3f}" for h in HORIZONS)
            + f". 두 신호의 순위 상관은 시점 평균 {corr.mean():+.2f}로, 같은 것을 재지 않는다.")
    tot = cov[cov.get("pv", pd.Series(dtype=float)).fillna(0) > 0]
    if len(tot):
        y0, y1 = pd.Timestamp(tot["t"].min()).year, pd.Timestamp(tot["t"].max()).year
        out.append(f"- 짝이 나온 비율({y0}~{y1}년 시점, 비교 단위 중): " + ", ".join(
            f"{SHORT[k]} {tot[k].sum() / tot['units'].sum():.0%}" for k in VARIANTS if k in tot)
            + f" (vr {tot['vr'].sum() / tot['units'].sum():.0%}). 짝 신호는 짝을 고를 과거 자료 때문에 {y0}년 시점부터 나온다.")
    verd = {h: [SHORT[k] for k in VARIANTS if (r := row(summ, k, h)) is not None and r["verdict"] != "일정하지 않음"] for h in HORIZONS}
    base = row(summ, "pv", 1)
    stronger = [f"{SHORT[k]} {r['rho_mean']:+.3f}" for k in VARIANTS
                if k != "pv" and base is not None and (r := row(summ, k, 1)) is not None and r["rho_mean"] < base["rho_mean"] - 0.005]
    out.append("- 변형: 판정을 넘은 변형 " + ", ".join(f"{h}년 뒤 {', '.join(verd[h]) if verd[h] else '없음'}" for h in HORIZONS)
               + ". 1년 뒤 ρ가 기본보다 뚜렷이(0.005 넘게) 음수 쪽인 변형: " + (", ".join(stronger) if stronger else "없음") + ".")
    share = {k: (tot[k].sum() / tot["units"].sum() if len(tot) and k in tot else float("nan")) for k in VARIANTS}
    notes = []
    for k, what in [("pv_g", "평형대 제한을 풀면"), ("pv_a", "준공연도 ±10년으로 묶으면"), ("pv_h", "짝을 200세대 이상으로 묶으면"),
                    ("pv10", "±10%로 넓히면"), ("pv5", "짝 기간을 2~5년 전으로 줄이면")]:
        r = row(summ, k, 1)
        if r is None or base is None:
            continue
        way = "0에 가까워졌다" if abs(r["rho_mean"]) < abs(base["rho_mean"]) - 0.005 else ("더 음수 쪽이 됐다" if r["rho_mean"] < base["rho_mean"] - 0.005 else "비슷했다")
        notes.append(f"{what} 짝이 나온 비율 {share['pv']:.0%} → {share[k]:.0%}, 1년 뒤 ρ {base['rho_mean']:+.3f} → {r['rho_mean']:+.3f}로 {way}")
    if notes:
        out.append("- " + "; ".join(notes) + ".")
    return out


def write_doc(as_of, dates, panel, res, summ, summ_b, res_b, corr, cov, reg, example) -> None:
    d = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d")  # noqa: E731
    rho = lambda x: "—" if pd.isna(x) else f"{x:+.3f}"  # noqa: E731
    pp = lambda x: "—" if pd.isna(x) else f"{x * 100:+.1f}%p"  # noqa: E731
    camps = reg["cfg"]["camps"]
    names = {"vr": "지금 조건 대비 가격(vr)", **{k: v[0] for k, v in VARIANTS.items()}}
    have = sorted(set(res["t"]))
    lines = [
        "# 조건 대비 가격 새 비교 방식 실험: 가격대 동행 비교군 (2026-12-17)",
        "",
        f"> `scripts/backtest_peer_value_v1.py`가 만든 실험 기록이다. 데이터 기준일 {d(as_of)}. 앱 코드와 배포 자료는 바꾸지 않았다.",
        "",
        "## 한눈에",
        "",
        *glance(summ, summ_b, corr, cov, panel, names),
        "",
        "## 방법",
        "",
        "- 짝: 서울 전체에서 같은 면적 그룹(평형대)의 다른 단지 단위 중, 기준 시점 T의 2~10년 전 12개월 창들(거래 3건 이상)에서 ㎡당 중위가가 "
        "해마다 대상 단위와 ±5% 안이었던 단위. 함께 있는 창 4개 이상, 그중 2·3년 전 창 하나 이상. 지금(T) 가격은 짝 고르기에 쓰지 않는다.",
        "- 차이의 제곱평균이 작은 순으로 최대 10곳, 2곳 이상일 때만 신호를 낸다. 짝은 T 기준 지금 기준 가격이 있어야 한다(T 앞 12개월에 거래 1건 이상).",
        "- 신호 = 짝마다 [log(대상 지금 기준 ㎡당 가격 ÷ 짝 지금 기준 ㎡당 가격) − 함께 있던 창들의 log(대상 ÷ 짝) 평균]의 평균. "
        "음수면 과거 짝들과의 가격 관계보다 지금 싸다는 뜻이다.",
        "- 비교: 기존 점수 기준 검증(`docs/backtest.md`)과 같은 구 안 순위 상관 ρ(+면 신호가 높은 단지가 더 오름, \"낮을수록 더 올랐나\"는 ρ가 음수인지), "
        "상위−하위 20% 차이, 판정(시점의 4분의 3 이상 같은 부호 + |ρ 평균| ≥ 0.05 + 정부 계열마다 과반). 이후 변화는 T 다음 12개월 → 1·2년 뒤 12개월.",
        f"- 기준 시점은 기존과 같은 {d(dates[0])}~{d(dates[-1])}의 {len(dates)}개이지만, 짝을 고를 2~5년 전 창이 2006년 이후에 있어야 해서 "
        f"짝 신호는 {pd.Timestamp(min(t for t in cov.loc[cov.get('pv', pd.Series(dtype=float)).fillna(0) > 0, 't'])).year if 'pv' in cov and (cov['pv'].fillna(0) > 0).any() else '—'}년 시점부터 나온다. "
        "vr은 기존 검증과 같은 계산(같은 단위·시점 표)이다.",
        "",
        "## 요약 (구 안 순위 상관 ρ 평균, +시점/시점)",
        "",
        "| 신호 | 1년 뒤 ρ | 1년 뒤 상위−하위 | " + " | ".join(f"1년 뒤 ρ: {camps[c]}" for c in camps) + " | 2년 뒤 ρ | 2년 뒤 상위−하위 | 판정 (1년 / 2년) |",
        "|---|---|---|" + "---|" * len(camps) + "---|---|---|",
    ]
    for key in ["vr"] + list(VARIANTS):
        cells, verd = [], []
        for h in HORIZONS:
            r = summ[(summ["signal"] == key) & (summ["h"] == h)]
            if r.empty:
                cells += ["—", "—"] + (["—"] * len(camps) if h == 1 else [])
                verd.append("—")
                continue
            r = r.iloc[0]
            cells += [f"{rho(r['rho_mean'])} ({int(r['rho_pos'])}/{int(r['dates'])})", pp(r["spread_mean"])]
            if h == 1:
                for c in camps:
                    dc = int(r.get(f"dates_{c}", 0) or 0)
                    cells.append("—" if dc == 0 else f"{rho(r[f'rho_mean_{c}'])} ({int(r[f'rho_pos_{c}'])}/{dc})")
            verd.append(r["verdict"])
        lines.append(f"| {names[key]} | " + " | ".join(cells) + f" | {' / '.join(verd)} |")
    lines += ["", "### 두 신호가 모두 있는 단위×시점만 (vr vs 기본)", "",
              "| 신호 | 1년 뒤 ρ | 1년 뒤 상위−하위 | 2년 뒤 ρ | 2년 뒤 상위−하위 | 판정 (1년 / 2년) |", "|---|---|---|---|---|---|"]
    for key in ["vr", "pv"]:
        cells, verd = [], []
        for h in HORIZONS:
            r = summ_b[(summ_b["signal"] == key) & (summ_b["h"] == h)]
            if r.empty:
                cells += ["—", "—"]
                verd.append("—")
                continue
            r = r.iloc[0]
            cells += [f"{rho(r['rho_mean'])} ({int(r['rho_pos'])}/{int(r['dates'])})", pp(r["spread_mean"])]
            verd.append(r["verdict"])
        lines.append(f"| {names[key]} | " + " | ".join(cells) + f" | {' / '.join(verd)} |")
    lines += ["", f"같은 단위×시점에서 vr과 기본 신호의 서울 전체 순위 상관(시점 평균): {corr.mean():+.2f} (시점별 {corr.min():+.2f}~{corr.max():+.2f}).", ""]

    lines += ["## 시점별 (1년 뒤 ρ)", "", "| 신호 | " + " | ".join(str(pd.Timestamp(t).year) for t in have) + " |",
              "|---|" + "---|" * len(have)]
    lines.append("| (정부) | " + " | ".join(reg["pres"][pd.Timestamp(t)]["name"] if pd.Timestamp(t) in reg["pres"] else "—" for t in have) + " |")
    r1 = res[res["h"] == 1]
    for key in ["vr"] + list(VARIANTS):
        vals = []
        for t in have:
            x = r1[(r1["signal"] == key) & (r1["t"] == t)]
            vals.append(rho(x["rho"].iloc[0]) if len(x) else "—")
        lines.append(f"| {names[key]} | " + " | ".join(vals) + " |")
    lines += ["", "## 짝이 나온 비율 (비교 단위 중)", "",
              "| 기준 시점 | 비교 단위 | vr 있음 | " + " | ".join(VARIANTS) + " |", "|---|---|---|" + "---|" * len(VARIANTS)]
    for c in cov.itertuples(index=False):
        cd = c._asdict()
        lines.append(f"| {pd.Timestamp(cd['t']).year} | {cd['units']:,} | {cd['vr'] / cd['units']:.0%} | "
                     + " | ".join("—" if pd.isna(cd.get(k)) else f"{cd.get(k, 0) / cd['units']:.0%}" for k in VARIANTS) + " |")
    tot = cov[cov.get("pv", pd.Series(dtype=float)).fillna(0) > 0]
    if len(tot):
        lines += ["", f"짝 신호가 나오는 시점({pd.Timestamp(tot['t'].min()).year}~{pd.Timestamp(tot['t'].max()).year}) 전체: "
                  + ", ".join(f"{k} {tot[k].sum() / tot['units'].sum():.0%}" for k in VARIANTS if k in tot) + f" (vr {tot['vr'].sum() / tot['units'].sum():.0%})."]
    pv = panel.dropna(subset=["pv"])
    lines += ["", f"기본 신호의 분포: 중위 {np.expm1(pv['pv'].median()) * 100:+.1f}%, 가운데 80% {np.expm1(pv['pv'].quantile(0.1)) * 100:+.1f}%~"
              f"{np.expm1(pv['pv'].quantile(0.9)) * 100:+.1f}%, 짝 수 중위 {int(pv['pv_np'].median())}곳, 짝 차이 RMS 중위 {pv['pv_rms'].median() * 100:.1f}%.", ""]

    lines += ["## 구간별 (이듬해 변화 − 같은 구 가운데, 시점 평균)", "",
              "앱의 조건 대비 가격 표현 경계로 나눴다. 값은 구간에 든 단위들의 (1년 뒤 변화 − 같은 구·같은 시점 가운데) 중위값을 시점마다 내 평균한 것이다. "
              "구간 단위가 20개 미만인 시점은 뺐다.", ""]
    for key in ["vr", "pv"]:
        bt = bucket_table(panel, key)
        lines += [f"### {names[key]}", "", "| 구간 | 단위×시점 | 평균 (+시점/시점) |", "|---|---|---|"]
        for r in bt.itertuples(index=False):
            lines.append(f"| {r[0]} | {r[1]:,} | {pp(r[3])} ({r[4]}/{r[2]}) |")
        m, pos_, n_ = excess_mean(panel, key)
        lines.append(f"| (신호가 있는 단위 전체) | {int(panel[key].notna().sum()):,} | {pp(m)} ({pos_}/{n_}) |")
        lines.append("")
    lines += ["구간끼리의 차이를 본다. 짝 신호가 있는 단위는 2~10년 전에 해마다 거래가 있던 단지라, 신호가 있는 단위 전체가 "
              "같은 구 가운데와 다를 수 있다(마지막 줄).", ""]

    lines += ["## 예시: 리센츠 (기준일)", "",
              "기준일 그대로(T = 기준일) 짝을 골랐다(백테스트 시점 아님). 신호는 과거 짝들과의 가격 관계보다 지금 얼마나 싸거나(−) 비싼지(+)이고, "
              "짝이 2곳 이상일 때만 낸다. 앱 vr은 지금 앱의 조건 대비 가격(같은 구 주변 200세대 이상 같은 평형 단지 기준)이다.", "",
              "| 평형 | 2~10년 전 창 | 앱 vr | " + " | ".join(EXAMPLE_NAMES[k] for k in EXAMPLE_VARIANTS) + " |",
              "|---|---|---|" + "---|" * len(EXAMPLE_VARIANTS)]
    for e in example:
        cells = []
        for k in EXAMPLE_VARIANTS:
            b = e["by"][k]
            cells.append(f"짝 {b['np']}곳" + (f", {np.expm1(b['sig']) * 100:+.1f}%" if np.isfinite(b["sig"]) else ""))
        vr = "—" if e["vr"] is None else f"{e['vr'] * 100:+.1f}%"
        lines.append(f"| {e['g']}형 | {e['windows']}개 | {vr} | " + " | ".join(cells) + " |")
    lines += ["", "고른 짝(가까운 순 5곳까지, 뒤의 값은 그 짝 하나와 견준 지금 − 과거 가격 관계):", ""]
    for e in example:
        for k in EXAMPLE_VARIANTS:
            b = e["by"][k]
            if b["peers"]:
                more = f" 외 {len(b['peers']) - 5}곳" if len(b["peers"]) > 5 else ""
                lines.append(f"- {e['g']}형 · {EXAMPLE_NAMES[k]}: " + ", ".join(b["peers"][:5]) + more)
    lines += ["", "## 읽을 때 주의", "",
              "- 짝 조건은 과거 ㎡당 가격 수준이 비슷했다는 것뿐이라 연식·입지·재건축 기대가 다른 단지가 섞일 수 있다(연식 제한 변형 참고).",
              "- 짝을 고르려면 대상과 짝 모두 2~10년 전에 해마다 거래가 있어야 해서, 신축·거래가 드문 단지는 신호가 나오지 않는다.",
              "- 지금 목록에 없는 단지(재건축 등으로 없어짐)도 그 시점에는 짝이 될 수 있다(그 시점까지의 자료만 쓰므로 앞날 정보는 섞이지 않는다).",
              "- 상관계수가 작다. 과거 기록이며 앞으로도 그렇다는 보장은 없다."]
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
