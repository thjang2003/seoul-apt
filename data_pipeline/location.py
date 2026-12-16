"""단지 위치 지표: 가까운 지하철역까지 거리(역세권)와 역과 단지의 높이 차(언덕). 방법은 docs/location.md

- 단지 위치: data/ref/complex_coords.csv (브이월드 연속지적도 필지 중심, 2026-12-16 수집)
- 역 위치·지면 높이: data/ref/stations.csv (data_pipeline/stations.py, dem.py)
- 단지 지면 높이: Copernicus DEM에서 역과 같은 방법(dem.estimate)으로 추정

거리는 직선거리(m)다. 실제 걷는 길은 이보다 길다. 높이는 근사치(지표면 모델에서 건물 높이를 걸러 낸 값)다.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ, Grid, estimate
from .settings import DATA_DIR

REF_DIR = DATA_DIR / "ref"
COORDS = REF_DIR / "complex_coords.csv"
STATIONS = REF_DIR / "stations.csv"
LOCATION = REF_DIR / "complex_location.csv"
USABLE = ("ok", "fixed", "review")


def load_stations(path: Path = STATIONS) -> pd.DataFrame:
    """역 이름별 한 줄: 위치(노선별 좌표의 평균)·지면 높이(중위값)·노선 목록. 서울 밖 역도 쓴다(구 경계 단지)."""
    st = pd.read_csv(path, dtype={"code": str})
    st = st[st["status"].isin(USABLE) & st["lat"].notna() & st["lon"].notna()]
    g = st.groupby("name", sort=True)
    out = g.agg(lat=("lat", "mean"), lon=("lon", "mean"), ground_m=("ground_m", "median"),
                lines=("line", lambda s: "·".join(dict.fromkeys(s))))
    return out.reset_index()


def nearest(lat: np.ndarray, lon: np.ndarray, st: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """점마다 가장 가까운 역의 번호·거리(m)와 800m 안 역 수. 평면 근사(서울 범위에서 오차 0.1% 안팎)."""
    m_lon = M_PER_DEG_LON_EQ * math.cos(math.radians(37.55))
    dx = (lon[:, None] - st["lon"].to_numpy()[None, :]) * m_lon
    dy = (lat[:, None] - st["lat"].to_numpy()[None, :]) * M_PER_DEG_LAT
    d = np.hypot(dx, dy)
    i = d.argmin(axis=1)
    return i, d[np.arange(len(i)), i], (d <= 800).sum(axis=1)


def build_location(coords: pd.DataFrame, st: pd.DataFrame, grid: Grid, ground_cfg: dict) -> pd.DataFrame:
    """단지(id)별 위치 지표 표.

    열: id, lat, lon, st_name, st_lines, st_m(직선거리 m), st_n800(800m 안 역 수),
        ground_m(단지 지면 높이), st_ground_m(역 지면 높이), hd_m(단지 − 역, m. 양수면 단지가 높다), cells_used
    """
    ok = coords[coords["status"] == "ok"].dropna(subset=["lat", "lon"]).copy()
    lat, lon = ok["lat"].to_numpy(float), ok["lon"].to_numpy(float)
    i, d, n800 = nearest(lat, lon, st)
    near = st.iloc[i].reset_index(drop=True)
    elev = [estimate(grid, a, o, ground_cfg) for a, o in zip(lat, lon)]
    out = pd.DataFrame({
        "id": ok["id"].to_numpy(), "lat": lat, "lon": lon,
        "st_name": near["name"], "st_lines": near["lines"],
        "st_m": np.round(d).astype(int), "st_n800": n800,
        "ground_m": [e["ground_m"] for e in elev], "st_ground_m": near["ground_m"].round(1),
        "cells_used": [e["cells_used"] for e in elev],
    })
    out["hd_m"] = (out["ground_m"] - out["st_ground_m"]).round(1)
    return out


def load_location(path: Path = LOCATION) -> pd.DataFrame | None:
    """build_location_v1.py가 만든 표. 없으면 None."""
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={"id": str})
