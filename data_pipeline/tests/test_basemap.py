"""지도 바탕 자료: 좌표 바꾸기, 정수 차이 부호화, 칸 나누기, 행정 경계 선망, 지하철 선, 단지 점 (v0.22)."""
import math

import numpy as np
import pandas as pd
import shapely

from data_pipeline.basemap import (
    Proj,
    _split_gaps,
    admin_layer,
    dec,
    enc_line,
    enc_poly,
    enc_ring,
    grid_lines,
    grid_polys,
    points_obj,
    subway_layer,
)

CFG = {"projection": {"lon0": 126.73, "lat0": 37.745, "lat_ref": 37.565}}


def test_proj_round_trip_and_scale():
    p = Proj.from_config(CFG)
    x, y = p.xy(126.73, 37.745)
    assert abs(x) < 1e-9 and abs(y) < 1e-9
    # 동쪽 0.01도 ≈ 882m(위도 37.565도), 남쪽 0.01도 ≈ 1,106m. y는 남쪽이 +
    x, y = p.xy(126.74, 37.735)
    assert 880 < x < 884 and 1104 < y < 1107
    lon, lat = p.lonlat(x, y)
    assert abs(lon - 126.74) < 1e-12 and abs(lat - 37.735) < 1e-12
    g = p.geom(shapely.Point(126.74, 37.735))
    assert abs(g.x - x) < 1e-9 and abs(g.y - y) < 1e-9


def test_enc_line_rounds_and_drops_repeated_points():
    e = enc_line([(0.2, 0.4), (0.4, 0.1), (10.6, 0), (10.6, 5.2)])
    # (0.2, 0.4)와 (0.4, 0.1)은 반올림하면 같은 점 → 하나만
    assert e == [0, 0, 11, 0, 0, 5]
    assert dec(e).tolist() == [[0, 0], [11, 0], [11, 5]]
    assert enc_line([(0, 0), (0.3, 0.2)]) == []


def test_enc_ring_drops_closing_point_and_needs_three_points():
    e = enc_ring([(0, 0), (10, 0), (10, 10), (0, 0)])
    assert dec(e).tolist() == [[0, 0], [10, 0], [10, 10]]
    assert enc_ring([(0, 0), (10, 0), (0, 0)]) == []
    poly = shapely.Polygon([(0, 0), (100, 0), (100, 100), (0, 100)], [[(40, 40), (60, 40), (60, 60), (40, 60)]])
    rings = enc_poly(poly)
    assert len(rings) == 2 and dec(rings[1]).tolist() == [[40, 40], [60, 40], [60, 60], [40, 60]]


def test_grid_lines_cut_at_cell_borders_and_keep_length():
    ln = shapely.LineString([(100, 100), (5900, 100)])
    out = grid_lines([ln], 2500)
    assert len(out) == 3
    total = 0.0
    for x0, y0, x1, y1, paths in out:
        for p in paths:
            pts = dec(p)
            assert pts[:, 0].min() >= x0 and pts[:, 0].max() <= x1
            assert x1 - x0 <= 2500
            total += float(np.hypot(*np.diff(pts, axis=0).T).sum())
    assert abs(total - ln.length) < 1e-6


def test_grid_polys_keep_whole_polygons_in_representative_cell():
    big = shapely.box(100, 100, 6000, 900)       # 칸 3개에 걸친 면 → 자르지 않고 한 칸에
    small = shapely.box(5100, 5100, 5300, 5300)
    out = grid_polys([big, small], 2500)
    assert len(out) == 2
    b = next(o for o in out if o[0] == 100)
    assert b[:4] == [100, 100, 6000, 900] and len(b[4]) == 1
    assert sorted(map(tuple, dec(b[4][0][0]).tolist())) == [(100, 100), (100, 900), (6000, 100), (6000, 900)]


def _div():
    # 서울 구 둘(맞닿음) + 이웃 시 하나. 평면 좌표
    a = shapely.box(1000, 1000, 3000, 3000)
    b = shapely.box(3000, 1000, 5000, 3000)
    n = shapely.box(1000, 3000, 5000, 6000)
    return pd.DataFrame({
        "subtype": ["county", "county", "county", "region"],
        "region": ["KR-11", "KR-11", "KR-41", "KR-11"],
        "name": ["가구", "나구", "다시", "서울특별시"],
        "geom": [a, b, n, shapely.union_all([a, b])],
    })


def test_admin_layer_shared_border_once_and_faces_match_gu():
    box = shapely.box(0, 0, 8000, 8000)
    adm, seoul = admin_layer(_div(), box, 1.0, {"가구": "11001", "나구": "11002"}, label_inset=100)
    assert abs(seoul.area - 8e6) < 1
    lines = {k: [dec(p) for p in v] for k, v in adm["adm"].items()}
    length = {k: sum(float(np.hypot(*np.diff(p, axis=0).T).sum()) for p in v) for k, v in lines.items()}
    # 구 사이 경계(x = 3000, 길이 2000)는 한 번만, 서울 바깥 경계는 둘레 12,000, 이웃 시만의 경계는 3,000 + 4,000 + 3,000
    assert abs(length["g"] - 2000) < 1e-6
    assert abs(length["o"] - 12000) < 1e-6
    assert abs(length["n"] - 10000) < 1e-6
    gus = {g["c"]: g for g in adm["gu"]}
    assert set(gus) == {"11001", "11002"}
    for c, x0 in (("11001", 1000), ("11002", 3000)):
        (ring,) = gus[c]["f"][0]
        pts = dec(ring)
        assert pts[:, 0].min() == x0 and pts[:, 0].max() == x0 + 2000
        lx, ly = gus[c]["l"]
        assert x0 < lx < x0 + 2000 and 1000 < ly < 3000
    assert [n["n"] for n in adm["nb"]] == ["다시"]


def test_split_gaps():
    seq = [(0, 0), (1000, 0), (2000, 0), (40000, 0), (41000, 0)]
    assert _split_gaps(seq, 10000) == [[(0, 0), (1000, 0), (2000, 0)], [(40000, 0), (41000, 0)]]
    assert _split_gaps([(0, 0), (50000, 0)], 10000) == []
    assert _split_gaps(seq, math.inf) == [seq]


def test_subway_layer_runs_branch_and_loop():
    p = Proj.from_config(CFG)
    # 가 → 나 → 다(본선), 나에서 갈라지는 라, 다 다음 순환으로 가에 이어짐
    order = pd.DataFrame([
        {"line": "가선", "seq": 0, "name": "가", "no": "1", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "가선", "seq": 1, "name": "나", "no": "2", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "가선", "seq": 2, "name": "다", "no": "3", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": "가"},
        {"line": "가선", "seq": 3, "name": "라", "no": "2-1", "run": 1, "run_from": "나", "run_kind": "b", "run_name": None, "loop_to": None},
        {"line": "나선", "seq": 0, "name": "나", "no": "9", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "나선", "seq": 1, "name": "마", "no": "10", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
    ])
    st = pd.DataFrame([
        {"line": "가선", "name": "가", "lat": 37.70, "lon": 126.80, "in_seoul": True},
        {"line": "가선", "name": "나", "lat": 37.70, "lon": 126.81, "in_seoul": True},
        {"line": "가선", "name": "다", "lat": 37.69, "lon": 126.81, "in_seoul": True},
        {"line": "가선", "name": "라", "lat": 37.71, "lon": 126.81, "in_seoul": True},
        {"line": "나선", "name": "나", "lat": 37.7001, "lon": 126.8101, "in_seoul": True},
        {"line": "나선", "name": "마", "lat": 37.70, "lon": 126.83, "in_seoul": True},
    ])
    lcfg = {"lines": [{"name": "가선", "id": "a", "color": "#111111"}, {"name": "나선", "id": "b", "color": "#222222"}],
            "transfer_max_m": 500}
    out = subway_layer(order, st, lcfg, p)
    a = next(x for x in out["lines"] if x["id"] == "a")
    xy = {n: tuple(int(v) for v in np.rint(p.xy(lo, la))) for n, la, lo in
          zip(st["name"][:4], st["lat"][:4], st["lon"][:4])}
    main, branch = (dec(e).tolist() for e in a["p"])
    assert main == [list(xy["가"]), list(xy["나"]), list(xy["다"]), list(xy["가"])]
    assert branch == [list(xy["나"]), list(xy["라"])]
    na = next(s for s in out["st"] if s["n"] == "나")
    # 환승역: 노선마다 자기 좌표, 설정 순서로
    assert [m[0] for m in na["m"]] == ["a", "b"] and na["m"][0][1:] != na["m"][1][1:]


def test_points_obj():
    p = Proj.from_config(CFG)
    df = pd.DataFrame({"id": ["11110-2", "11110-1", "11110-3"], "lat": [37.70, 37.745, np.nan], "lon": [126.80, 126.73, 126.8]})
    o = points_obj(df, p)
    assert o["id"] == ["11110-1", "11110-2"]
    assert o["xy"][:2] == [0, 0] and len(o["xy"]) == 4
