"""표고(Copernicus DEM GLO-30)로 지면 높이 추정 (언덕 지표 준비). 방법과 한계는 docs/geo_ref.md

Copernicus DEM은 건물·나무·고가 구조물 높이가 섞인 지표면 모델(DSM)이다. 그래서 한 점의 값을 그대로 쓰지 않고,
반경 안 격자값에 기울어진 평면을 맞춘 뒤 평면보다 tol_m 넘게 높은 값(건물·나무·고가)을 빼고 다시 맞추기를 되풀이해
가운데 지점의 평면 값을 지면 높이로 쓴다. 높이는 EGM2008 지오이드 기준(m)이며 근사치다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

M_PER_DEG_LAT = 110_574.0      # 위도 1도 ≈ 110.574km (북위 37.5도 부근)
M_PER_DEG_LON_EQ = 111_320.0   # 적도에서 경도 1도
NODATA_BELOW = -100.0          # 이보다 낮은 값은 빈 값으로 본다


@dataclass
class Grid:
    """위도·경도 격자(북쪽이 0행). values[row, col]는 격자 칸 가운데의 높이."""

    values: np.ndarray
    lon0: float      # 0열 가운데 경도
    lat0: float      # 0행 가운데 위도
    dlon: float      # 열 간격(도)
    dlat: float      # 행 간격(도, 양수)

    def index(self, lat: float, lon: float) -> tuple[float, float]:
        """(행, 열) 실수 위치."""
        return (self.lat0 - lat) / self.dlat, (lon - self.lon0) / self.dlon

    def point(self, lat: float, lon: float) -> float | None:
        """가장 가까운 칸의 값 (지표면 모델 값 그대로)."""
        r, c = self.index(lat, lon)
        r, c = int(round(r)), int(round(c))
        if not (0 <= r < self.values.shape[0] and 0 <= c < self.values.shape[1]):
            return None
        v = float(self.values[r, c])
        return None if not math.isfinite(v) or v < NODATA_BELOW else v

    def cells(self, lat: float, lon: float, radius_m: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """반경 안 칸들의 (동쪽 m, 북쪽 m, 높이). 빈 값은 뺀다."""
        m_lon = M_PER_DEG_LON_EQ * math.cos(math.radians(lat))
        rr = int(math.ceil(radius_m / (self.dlat * M_PER_DEG_LAT))) + 1
        rc = int(math.ceil(radius_m / (self.dlon * m_lon))) + 1
        r0, c0 = self.index(lat, lon)
        r0, c0 = int(round(r0)), int(round(c0))
        rows = np.arange(max(r0 - rr, 0), min(r0 + rr + 1, self.values.shape[0]))
        cols = np.arange(max(c0 - rc, 0), min(c0 + rc + 1, self.values.shape[1]))
        if rows.size == 0 or cols.size == 0:
            return np.empty(0), np.empty(0), np.empty(0)
        R, C = np.meshgrid(rows, cols, indexing="ij")
        y = (self.lat0 - R * self.dlat - lat) * M_PER_DEG_LAT
        x = (self.lon0 + C * self.dlon - lon) * m_lon
        z = self.values[R, C].astype(float)
        keep = (x * x + y * y <= radius_m * radius_m) & np.isfinite(z) & (z >= NODATA_BELOW)
        return x[keep], y[keep], z[keep]


def ground_height(x: np.ndarray, y: np.ndarray, z: np.ndarray, tol_m: float = 1.0, iterations: int = 8,
                  min_cells: int = 12) -> tuple[float | None, int]:
    """기울어진 평면을 아래쪽 값에 맞춰 가운데(0, 0)의 지면 높이를 추정한다. (높이, 마지막에 쓴 칸 수)를 돌려준다.

    1) 모든 칸에 평면 z = a + b·x + c·y 를 맞춘다.
    2) 평면보다 tol_m 넘게 높은 칸(건물·나무·고가)을 빼고 다시 맞춘다. 남는 칸이 min_cells보다 적어지거나
       더 바뀌지 않거나 iterations번이면 멈춘다.
    """
    n = z.size
    if n < min_cells:
        return None, n
    A = np.column_stack([np.ones(n), x, y])
    mask = np.ones(n, dtype=bool)
    coef, *_ = np.linalg.lstsq(A, z, rcond=None)
    for _ in range(iterations):
        resid = z - A @ coef
        new_mask = resid <= tol_m
        if new_mask.sum() < min_cells or np.array_equal(new_mask, mask):
            break
        mask = new_mask
        coef, *_ = np.linalg.lstsq(A[mask], z[mask], rcond=None)
    return float(coef[0]), int(mask.sum())


def load_grid(paths: list[Path], bounds: tuple[float, float, float, float]) -> Grid:
    """타일들을 이어 붙여 bounds(경도 서, 위도 남, 경도 동, 위도 북) 범위의 격자를 만든다."""
    import rasterio
    from rasterio.merge import merge

    srcs = [rasterio.open(p) for p in paths]
    try:
        arr, tr = merge(srcs, bounds=bounds, nodata=-32768.0, dtype="float32")
    finally:
        for s in srcs:
            s.close()
    vals = arr[0].astype(np.float32)
    vals[vals <= -32767] = np.nan
    # rasterio 변환: x = c·a + 왼쪽 경도, y = r·e + 위쪽 위도 (e < 0). 칸 가운데로 반 칸 옮긴다
    return Grid(values=vals, lon0=tr.c + tr.a / 2, lat0=tr.f + tr.e / 2, dlon=tr.a, dlat=-tr.e)


def estimate(grid: Grid, lat: float, lon: float, cfg: dict) -> dict:
    """한 점의 지면 높이 추정값과 지표면 모델 값."""
    x, y, z = grid.cells(lat, lon, cfg["radius_m"])
    g, used = ground_height(x, y, z, cfg["tol_m"], cfg["iterations"], cfg["min_cells"])
    return {
        "ground_m": None if g is None else round(g, 1),
        "dsm_m": None if (v := grid.point(lat, lon)) is None else round(v, 1),
        "cells": int(z.size),
        "cells_used": used,
    }
