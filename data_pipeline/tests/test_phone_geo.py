# -*- coding: utf-8 -*-
"""휴대폰(a-Shell) 좌표 프로그램의 계산 확인: 도형 중심의 반올림 오차, 검색 칸 넓이 (2026-12-16)."""
import math
import sys
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load_centroid(name: str):
    src = (ROOT / "scripts" / name).read_text(encoding="utf-8")
    g = {"math": math}
    exec(src[src.index("def rings_of"):src.index("\n\n\n", src.index("def centroid"))], g)
    return g["centroid"]


def exact_centroid(ring):
    a = sx = sy = Fraction(0)
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        x1, y1, x2, y2 = map(Fraction, (x1, y1, x2, y2))
        cr = x1 * y2 - x2 * y1
        a += cr
        sx += (x1 + x2) * cr
        sy += (y1 + y2) * cr
    a /= 2
    return float(sx / (6 * a)), float(sy / (6 * a))


def small_ring(cx=127.0113541, cy=37.5779812, area=300.0, n=7):
    kx, ky = 111320 * math.cos(math.radians(cy)), 110540
    r = math.sqrt(area / math.pi)
    return [[cx + r * (0.8 + 0.05 * i) * math.cos(2 * math.pi * i / n) / kx,
             cy + r * (1.1 - 0.04 * i) * math.sin(2 * math.pi * i / n) / ky] for i in range(n)]


@pytest.mark.parametrize("name", ["phone_vworld_buildings_v2.py", "phone_vworld_parcels_v2.py"])
def test_centroid_of_small_polygon_is_exact(name):
    centroid = load_centroid(name)
    kx, ky = 111320 * math.cos(math.radians(37.58)), 110540
    for k in range(20):
        ring = small_ring(cx=126.9 + 0.01 * k, cy=37.5 + 0.007 * k)
        got = centroid([{"geometry": {"type": "MultiPolygon", "coordinates": [[ring + [ring[0]]]]}}])
        tx, ty = exact_centroid(ring)
        assert math.hypot((got[0] - tx) * kx, (got[1] - ty) * ky) < 0.01
        kx0 = 111320 * math.cos(math.radians(ring[0][1]))
        area = abs(sum((x1 - ring[0][0]) * kx0 * (y2 - ring[0][1]) * 110540 - (x2 - ring[0][0]) * kx0 * (y1 - ring[0][1]) * 110540
                       for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))) / 2
        assert got[2] == pytest.approx(area, rel=1e-6)


def test_old_centroid_had_rounding_error():
    """v1 계산(경위도 × m 환산값)은 300㎡ 도형에서 수 m 넘게 어긋났다(고친 까닭)."""
    centroid = load_centroid("phone_vworld_parcels_v1.py")
    kx, ky = 111320 * math.cos(math.radians(37.58)), 110540
    worst = 0.0
    for k in range(20):
        ring = small_ring(cx=126.9 + 0.01 * k, cy=37.5 + 0.007 * k)
        got = centroid([{"geometry": {"type": "Polygon", "coordinates": [ring + [ring[0]]]}}])
        tx, ty = exact_centroid(ring)
        worst = max(worst, math.hypot((got[0] - tx) * kx, (got[1] - ty) * ky))
    assert worst > 5


def test_tiles_stay_under_vworld_area_limit():
    import make_phone_buildings_v2 as m
    for box in [(126.95, 37.54, 127.04, 37.58), (126.9, 37.45, 127.2, 37.7), (127.0, 37.5, 127.001, 37.501)]:
        tiles = m.split(box)
        assert all(m.km2(t) <= m.TILE_KM2 + 1e-9 for t in tiles)
        assert sum(m.km2(t) for t in tiles) == pytest.approx(m.km2(box), rel=0.01)
    assert len(m.split((126.9528, 37.54004, 127.036, 37.57898))) == 4   # v3이 거절당한 중구 범위 31.7㎢
