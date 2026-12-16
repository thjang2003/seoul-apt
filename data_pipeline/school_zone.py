"""학군 지표: 가까운 공립 초등학교까지 거리와 단지 둘레 학원·교습소 수. 방법은 docs/school_zone.md

- 단지 위치: data/ref/complex_coords.csv (location.py와 같은 좌표)
- 학교 위치: data/ref/schools.csv (전국초중등학교위치표준데이터, data_pipeline/schools.py). 집 주소로 배정되는
  공립 초등학교만 쓴다(사립·국립은 추첨·선발이라 뺀다). 가장 가까운 학교가 배정 학교라는 뜻은 아니다.
- 학원 위치: data/ref/academy_buildings.csv (나이스 학원교습소정보의 도로명주소를 사용자 휴대폰에서 브이월드
  도로명주소 건물로 찾은 건물 중심). 없으면 학원 수는 비워 둔다.

거리는 직선거리(m)다.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ
from .settings import DATA_DIR

REF_DIR = DATA_DIR / "ref"
SCHOOLS = REF_DIR / "schools.csv"
ACADEMY_BUILDINGS = REF_DIR / "academy_buildings.csv"
SCHOOL_ZONE = REF_DIR / "complex_school.csv"
M_LON = M_PER_DEG_LON_EQ * math.cos(math.radians(37.55))


def distances(lat: np.ndarray, lon: np.ndarray, plat: np.ndarray, plon: np.ndarray) -> np.ndarray:
    """점 × 대상 직선거리(m) 행렬. 평면 근사(서울 범위에서 오차 0.1% 안팎)."""
    dx = (lon[:, None] - plon[None, :]) * M_LON
    dy = (lat[:, None] - plat[None, :]) * M_PER_DEG_LAT
    return np.hypot(dx, dy).astype(np.float32)


def load_elementary(path: Path = SCHOOLS, found_types: tuple[str, ...] = ("공립",)) -> pd.DataFrame:
    s = pd.read_csv(path, dtype={"school_id": str})
    return s[(s["level_key"] == "elementary") & s["found_type"].isin(found_types)].reset_index(drop=True)


def load_academy_buildings(path: Path = ACADEMY_BUILDINGS) -> pd.DataFrame | None:
    """좌표를 찾은 학원 건물(bid, lat, lon, n). 파일이 없으면 None."""
    if not path.exists():
        return None
    a = pd.read_csv(path, dtype={"bid": str, "sig_cd": str})
    return a[(a["status"] == "ok") & a["lat"].notna() & a["lon"].notna()].reset_index(drop=True)


def build_school_zone(coords: pd.DataFrame, elem: pd.DataFrame, aca: pd.DataFrame | None,
                      radius_m: float, chunk: int = 500) -> pd.DataFrame:
    """단지(id)별 학군 지표 표.

    열: id, el_name(가장 가까운 공립 초등학교), el_m(직선거리 m), el_n800(800m 안 공립 초등학교 수),
        ac_n(반경 안 학원·교습소 수), ac_b(반경 안 학원 건물 수). 학원 자료가 없으면 ac_n·ac_b는 빈 값.
    """
    ok = coords[coords["status"] == "ok"].dropna(subset=["lat", "lon"]).reset_index(drop=True)
    lat, lon = ok["lat"].to_numpy(float), ok["lon"].to_numpy(float)
    el_i = np.empty(len(ok), dtype=int)
    el_d = np.empty(len(ok), dtype=float)
    el_n = np.empty(len(ok), dtype=int)
    ac_n = np.full(len(ok), np.nan)
    ac_b = np.full(len(ok), np.nan)
    for s in range(0, len(ok), chunk):
        sl = slice(s, s + chunk)
        d = distances(lat[sl], lon[sl], elem["lat"].to_numpy(float), elem["lon"].to_numpy(float))
        el_i[sl] = d.argmin(axis=1)
        el_d[sl] = d.min(axis=1)
        el_n[sl] = (d <= 800).sum(axis=1)
        if aca is not None and len(aca):
            da = distances(lat[sl], lon[sl], aca["lat"].to_numpy(float), aca["lon"].to_numpy(float)) <= radius_m
            ac_n[sl] = da.astype(np.int32) @ aca["n"].to_numpy(np.int32)
            ac_b[sl] = da.sum(axis=1)
    out = pd.DataFrame({
        "id": ok["id"].to_numpy(),
        "el_name": elem["name"].to_numpy()[el_i], "el_m": np.round(el_d).astype(int), "el_n800": el_n,
        "ac_n": ac_n, "ac_b": ac_b,
    })
    for c in ("ac_n", "ac_b"):
        out[c] = out[c].astype("Int64") if out[c].notna().any() else out[c]
    return out


def load_school_zone(path: Path = SCHOOL_ZONE) -> pd.DataFrame | None:
    """build_school_zone_v1.py가 만든 표. 없으면 None."""
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={"id": str})
