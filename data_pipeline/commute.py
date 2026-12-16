"""업무지구 접근성: 단지에서 강남·여의도·종각/광화문·판교까지 대중교통(도보 + 지하철) 시간 근사. 방법은 docs/commute.md

- 역 → 업무지구 역: data/raw/paths/paths.jsonl (서울교통공사 최단경로이동정보, scripts/collect_paths_v2.py).
  지하철 시간은 응답 구간의 열차 시각으로 첫 열차 출발 → 마지막 열차 도착(정차·환승 걷기·환승 대기 포함)을 쓴다.
  totalReqHr(초)는 구간 운행 시간과 환승 이동 시간만 더한 값이라 역마다 서는 시간이 빠져 짧다(중위 25% 짧음,
  docs/commute.md 2장). 열차 시각이 없으면 totalReqHr를 쓴다. 첫 열차를 기다리는 시간은 어느 쪽에도 없어
  config/commute.yaml의 first_wait_min을 더한다.
- 단지 → 역: 직선거리 ÷ 걷는 속도(80m/분, 역세권 기준 "800m = 10분"과 같은 가정).
- 단지마다 직선 search_m 안의 역(없으면 가장 가까운 역)에서 출발하는 경우를 모두 보고 가장 짧은 시간을 쓴다.
- 가까움 c = 1(full_min 이하) → 0(zero_min 이상) 직선. 원값 = Σ 무게 × c (강남·여의도·종각/광화문 1, 판교 0.5).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ
from .settings import DATA_DIR, RAW_DIR

REF_DIR = DATA_DIR / "ref"
STATION_TIMES = REF_DIR / "station_district.csv"
COMMUTE = REF_DIR / "complex_commute.csv"
PATHS = RAW_DIR / "paths" / "paths.jsonl"
NAMES = RAW_DIR / "paths" / "names.json"
M_LON = M_PER_DEG_LON_EQ * math.cos(math.radians(37.55))


def _clock_sec(v) -> int | None:
    """'HH:MM:SS' → 초. 없거나 형식이 다르면 None."""
    try:
        h, m, x = (int(t) for t in str(v).split(":"))
    except (TypeError, ValueError):
        return None
    return h * 3600 + m * 60 + x


def ride_seconds(body: dict) -> tuple[int, str]:
    """(지하철 시간 초, 근거). 근거: 'timetable'(첫 열차 출발 → 마지막 열차 도착) 또는 'run'(totalReqHr)."""
    run = int(float(body.get("totalReqHr") or 0))
    segs = [p for p in body.get("paths") or [] if str(p.get("trsitYn") or "").upper() != "Y"]
    dep = _clock_sec(segs[0].get("trainDptreTm")) if segs else None
    arr = _clock_sec(segs[-1].get("trainArvlTm")) if segs else None
    if dep is None or arr is None:
        return run, "run"
    span = arr - dep + (86400 if arr < dep else 0)   # 자정을 넘기면
    # 열차 시각이 어긋난 응답(운행 시간보다 짧거나 3배 넘게 긴 경우)은 운행 시간을 쓴다
    if span < run or span > 3 * max(run, 60):
        return run, "run"
    return span, "timetable"


def load_paths(path: Path = PATHS) -> pd.DataFrame:
    """받은 경로 → 한 쌍 한 줄: o(API 출발역 이름), d(도착역), sec(지하철 시간 초), run_sec(totalReqHr),
    basis(timetable/run), transfers, lines(탄 노선 순서). 경로가 빈 응답은 뺀다."""
    cols = ["o", "d", "sec", "run_sec", "basis", "transfers", "lines"]
    rows = {}
    if not path.exists():
        return pd.DataFrame(columns=cols)
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        b = e.get("body") or {}
        if e.get("status") != "ok" or not b.get("paths") or float(b.get("totalReqHr") or 0) <= 0:
            continue
        lines = []
        for p in b["paths"]:
            ln = ((p.get("dptreStn") or {}).get("lineNm") or "").strip()
            if str(p.get("trsitYn") or "").upper() != "Y" and ln and (not lines or lines[-1] != ln):
                lines.append(ln)
        sec, basis = ride_seconds(b)
        rows[(e["o"], e["d"])] = {"o": e["o"], "d": e["d"], "sec": sec, "run_sec": int(float(b["totalReqHr"])),
                                  "basis": basis, "transfers": int(float(b.get("trsitNmtm") or 0)),
                                  "lines": "→".join(lines)}
    return pd.DataFrame(list(rows.values()), columns=cols)


def station_times(paths: pd.DataFrame, names: dict[str, str | None], dests: list[dict]) -> pd.DataFrame:
    """우리 역 이름(stations.csv의 name)별 업무지구까지 지하철 시간(분)·환승 수·탄 노선.

    업무지구에 역이 여러 개면(종각·광화문) 빠른 쪽. 출발역이 곧 업무지구 역이면 0분.
    열: name, {key}_min, {key}_tr, {key}_via, {key}_to(내린 역)
    """
    by = {(r.o, r.d): r for r in paths.itertuples(index=False)}
    out = []
    for name, api in names.items():
        if not api:
            continue
        row = {"name": name}
        for d in dests:
            best = None
            for st in d["stations"]:
                if api == st:
                    best = (0.0, 0, "", st)
                    break
                r = by.get((api, st))
                if r is not None and (best is None or r.sec / 60 < best[0]):
                    best = (r.sec / 60, r.transfers, r.lines, st)
            k = d["key"]
            row[f"{k}_min"], row[f"{k}_tr"], row[f"{k}_via"], row[f"{k}_to"] = best if best else (np.nan, np.nan, "", "")
        out.append(row)
    df = pd.DataFrame(out)
    for d in dests:
        df[f"{d['key']}_min"] = df[f"{d['key']}_min"].round(1)
    return df


def closeness(minutes: np.ndarray, full_min: float, zero_min: float) -> np.ndarray:
    """가까움 c: full_min 이하 1, zero_min 이상 0, 사이는 직선. 값이 없으면 0."""
    c = (zero_min - np.asarray(minutes, dtype=float)) / (zero_min - full_min)
    return np.nan_to_num(np.clip(c, 0.0, 1.0), nan=0.0)


def build_commute(coords: pd.DataFrame, stations: pd.DataFrame, times: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """단지(id)별 업무지구까지 시간(분)과 원값.

    stations: 역 이름별 위치(location.load_stations). times: station_times 결과.
    열: id, {key}_min(도보 + 첫 대기 + 지하철, 분), {key}_from(출발역), {key}_walk(도보 분), {key}_tr, raw
    """
    dests = cfg["destinations"]
    ok = coords[coords["status"] == "ok"].dropna(subset=["lat", "lon"]).reset_index(drop=True)
    st = stations.merge(times, on="name", how="inner").reset_index(drop=True)
    lat, lon = ok["lat"].to_numpy(float), ok["lon"].to_numpy(float)
    d = np.hypot((lon[:, None] - st["lon"].to_numpy()[None, :]) * M_LON,
                 (lat[:, None] - st["lat"].to_numpy()[None, :]) * M_PER_DEG_LAT)
    near = d <= float(cfg["search_m"])
    near[np.arange(len(ok)), d.argmin(axis=1)] = True        # 반경 안에 역이 없으면 가장 가까운 역
    walk = d / float(cfg["walk_m_per_min"])
    out = pd.DataFrame({"id": ok["id"].to_numpy()})
    raw = np.zeros(len(ok))
    for dest in dests:
        k = dest["key"]
        ride = st[f"{k}_min"].to_numpy(float)
        wait = np.where(ride > 0, float(cfg["first_wait_min"]), 0.0)    # 업무지구 역이 곧 가까운 역이면 기다릴 일 없음
        total = np.where(near, walk + (wait + ride)[None, :], np.inf)
        total = np.where(np.isnan(total), np.inf, total)
        j = total.argmin(axis=1)
        best = total[np.arange(len(ok)), j]
        has = np.isfinite(best)
        out[f"{k}_min"] = np.where(has, np.round(best, 1), np.nan)
        out[f"{k}_from"] = np.where(has, st["name"].to_numpy()[j], "")
        out[f"{k}_walk"] = np.where(has, np.round(walk[np.arange(len(ok)), j], 1), np.nan)
        out[f"{k}_tr"] = np.where(has, st[f"{k}_tr"].to_numpy()[j], np.nan)
        raw += float(dest["weight"]) * closeness(out[f"{k}_min"].to_numpy(), cfg["full_min"], cfg["zero_min"])
    out["raw"] = np.round(raw, 3)
    return out


def load_commute(path: Path = COMMUTE) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={"id": str})
