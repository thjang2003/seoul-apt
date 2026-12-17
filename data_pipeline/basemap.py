"""지도 바탕 자료 (v0.22, CLAUDE.md 11-21): Overture Maps 배포본(OpenStreetMap 기반)과 이 프로젝트의 역 표로
앱이 직접 그리는 정적 지도 JSON(app/public/data/map/)을 만든다.

앱(claude.ai 아티팩트)은 바깥 지도 타일·지도 API를 부를 수 없어(Content-Security-Policy) 바탕 지도를 앱 안에서 그린다.

- 평면 좌표(Proj): config/basemap.yaml projection. m 단위 정수, x는 동쪽 +, y는 남쪽 +
- 선·면 고리는 [x0, y0, dx1, dy1, …] 정수 배열(첫 점 + 차이)로 싣는다. 면 고리는 닫는 점을 빼고 싣는다(앱이 닫는다)
- 행정 경계: 서울 구와 이웃 시·군·구 경계선을 한 번씩만(맞닿은 경계를 두 번 싣지 않게) 이은 선망을 단순화하고,
  그 선망으로 구 면을 다시 만든다(구 사이 틈·겹침 없음). 선은 서울 바깥 경계(o)·구 사이(g)·이웃끼리(n)로 나눈다
- 물·녹지: 서울 + clip_buffer_m 안만 자르고 합친 뒤 작은 덩어리를 빼고 단순화한다. 면은 자르지 않고 대표점이 든
  grid_m 칸에 묶는다(앱은 보이는 칸만 그린다. 면을 칸 경계로 자르면 칸마다 따로 칠할 때 이음매가 보인다)
- 도로·하천 선: 같은 종류·이름끼리 이어 붙이고 자른 뒤 단순화하고 grid_m 칸 경계로 나눈다
- 지하철: 노선 순서 표(data/ref/line_stations.csv)의 구간마다 역 좌표를 곧게 이은 선(실제 선로 모양이 아님).
  역 점은 노선마다 그 노선 역 좌표(환승역은 노선마다 점이 따로 있다)
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from shapely.ops import polylabel

from .dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ
from .lines import station_points
from .settings import APP_DATA_DIR, RAW_DIR, load_config

RAW_BASEMAP = RAW_DIR / "basemap"
MAP_DIR = APP_DATA_DIR / "map"
# 앱 자료 형식 버전 (바꾸면 앱 map.ts의 FORMAT도 바꾼다)
FORMAT = 1


def basemap_config() -> dict:
    return load_config("basemap")


@dataclass(frozen=True)
class Proj:
    """경위도 ↔ 평면(m). x = (경도 − lon0) × kx, y = (lat0 − 위도) × ky."""

    lon0: float
    lat0: float
    kx: float
    ky: float

    @classmethod
    def from_config(cls, cfg: dict) -> "Proj":
        p = cfg["projection"]
        kx = M_PER_DEG_LON_EQ * math.cos(math.radians(float(p["lat_ref"])))
        return cls(float(p["lon0"]), float(p["lat0"]), round(kx, 3), M_PER_DEG_LAT)

    def xy(self, lon, lat) -> tuple[np.ndarray, np.ndarray]:
        lon, lat = np.asarray(lon, float), np.asarray(lat, float)
        return (lon - self.lon0) * self.kx, (self.lat0 - lat) * self.ky

    def lonlat(self, x, y) -> tuple[np.ndarray, np.ndarray]:
        x, y = np.asarray(x, float), np.asarray(y, float)
        return self.lon0 + x / self.kx, self.lat0 - y / self.ky

    def geom(self, g):
        """shapely 도형(경위도)을 평면 좌표로."""
        return shapely.transform(g, lambda c: np.column_stack([(c[:, 0] - self.lon0) * self.kx, (self.lat0 - c[:, 1]) * self.ky]))

    def to_json(self) -> dict:
        return {"lon0": self.lon0, "lat0": self.lat0, "kx": self.kx, "ky": self.ky}


# ---------- 부호화 ----------

def _rounded(coords) -> np.ndarray:
    """정수(m)로 반올림하고 바로 앞 점과 같은 점을 뺀다."""
    c = np.rint(np.asarray(coords, float)[:, :2]).astype(np.int64)
    if len(c) < 2:
        return c
    keep = np.ones(len(c), bool)
    keep[1:] = np.any(np.diff(c, axis=0) != 0, axis=1)
    return c[keep]


def _delta(c: np.ndarray) -> list[int]:
    d = np.diff(c, axis=0)
    return [int(c[0, 0]), int(c[0, 1]), *d.ravel().tolist()]


def enc_line(coords) -> list[int]:
    """선: [x0, y0, dx1, dy1, …]. 반올림 뒤 점이 2개 미만이면 []."""
    c = _rounded(coords)
    return _delta(c) if len(c) >= 2 else []


def enc_ring(coords) -> list[int]:
    """면 고리: 닫는 점(첫 점과 같은 끝점)을 빼고 싣는다. 반올림 뒤 점이 3개 미만이면 []."""
    c = _rounded(coords)
    if len(c) >= 2 and (c[0] == c[-1]).all():
        c = c[:-1]
    return _delta(c) if len(c) >= 3 else []


def dec(arr: list[int]) -> np.ndarray:
    """enc_line·enc_ring을 되돌린다 (n × 2 정수)."""
    a = np.asarray(arr, np.int64).reshape(-1, 2)
    return np.cumsum(a, axis=0)


def parts(g, kind: str) -> list:
    """도형을 kind("line" | "poly")의 홑 도형 목록으로 푼다 (다른 종류는 버린다)."""
    if g is None or g.is_empty:
        return []
    t = g.geom_type
    if t in ("MultiLineString", "MultiPolygon", "GeometryCollection"):
        return [p for sub in g.geoms for p in parts(sub, kind)]
    if kind == "line" and t in ("LineString", "LinearRing"):
        return [shapely.LineString(g.coords)] if t == "LinearRing" else [g]
    if kind == "poly" and t == "Polygon":
        return [g]
    return []


def enc_lines(g) -> list[list[int]]:
    return [e for p in parts(g, "line") if (e := enc_line(p.coords))]


def enc_poly(p) -> list[list[int]]:
    """홑 면 → [바깥 고리, 구멍…]. 바깥 고리가 비면 []."""
    ext = enc_ring(p.exterior.coords)
    if not ext:
        return []
    return [ext, *[e for r in p.interiors if (e := enc_ring(r.coords))]]


def _bbox(boxes: list[tuple]) -> list[int]:
    a = np.array(boxes, float)
    return [int(math.floor(a[:, 0].min())), int(math.floor(a[:, 1].min())), int(math.ceil(a[:, 2].max())), int(math.ceil(a[:, 3].max()))]


# ---------- 칸 나누기 ----------

def grid_lines(geoms: list, cell: float) -> list[list]:
    """선을 cell(m) 칸 경계로 잘라 칸마다 묶는다 → [[x0, y0, x1, y1, [선…]], …] (상자는 칸 안 선의 범위)."""
    by: dict[tuple[int, int], list] = defaultdict(list)
    for g in geoms:
        for ln in parts(g, "line"):
            x0, y0, x1, y1 = ln.bounds
            for i in range(int(x0 // cell), int(x1 // cell) + 1):
                for j in range(int(y0 // cell), int(y1 // cell) + 1):
                    piece = shapely.clip_by_rect(ln, i * cell, j * cell, (i + 1) * cell, (j + 1) * cell)
                    by[(i, j)].extend(parts(piece, "line"))
    out = []
    for key in sorted(by):
        enc = [(e, p.bounds) for p in by[key] if (e := enc_line(p.coords))]
        if enc:
            out.append([*_bbox([b for _, b in enc]), [e for e, _ in enc]])
    return out


def grid_polys(geoms: list, cell: float) -> list[list]:
    """면은 자르지 않고 대표점이 든 칸에 묶는다 → [[x0, y0, x1, y1, [면…]], …] (상자는 묶인 면 전체의 범위)."""
    by: dict[tuple[int, int], list] = defaultdict(list)
    for g in geoms:
        for p in parts(g, "poly"):
            rp = p.representative_point()
            by[(int(rp.x // cell), int(rp.y // cell))].append(p)
    out = []
    for key in sorted(by):
        enc = [(e, p.bounds) for p in by[key] if (e := enc_poly(p))]
        if enc:
            out.append([*_bbox([b for _, b in enc]), [e for e, _ in enc]])
    return out


# ---------- 원본 읽기 ----------

def read_layer(name: str, proj: Proj, raw_dir: Path = RAW_BASEMAP) -> pd.DataFrame:
    """data/raw/basemap/{name}.parquet → 평면 좌표 도형 열(geom)을 붙인 표."""
    df = pd.read_parquet(raw_dir / f"{name}.parquet")
    g = shapely.from_wkb(df["geometry"].to_numpy())
    df = df.drop(columns=["geometry"])
    df["geom"] = proj.geom(g)
    return df


def _valid(gs) -> list:
    return [shapely.make_valid(g) for g in gs if g is not None and not g.is_empty]


def _simplify_lines(lines: list, tol: float) -> list:
    return [s for ln in lines if not (s := shapely.simplify(ln, tol)).is_empty]


# ---------- 행정 경계 ----------

def admin_layer(div: pd.DataFrame, box, tol: float, codes: dict[str, str], label_inset: float = 800.0) -> tuple[dict, object]:
    """구 경계선망·구 면·이름 자리와 서울 면(단순화 전, 자르기에 씀)을 돌려준다.

    div: subtype·region·name·geom(평면) 열. 서울 구 = county & region KR-11, 이웃 = 그 밖의 county.
    codes: 구 이름 → 구 코드 (config/regions.yaml).
    """
    county = div[div["subtype"] == "county"]
    gu = county[county["region"] == "KR-11"]
    nb = county[county["region"] != "KR-11"]
    gu_geom = _valid(gu["geom"])
    seoul = shapely.union_all(gu_geom)
    # 경계선망: 모든 경계를 합치면 맞닿은 경계는 한 번만 남고 교차점에서 끊긴다 → 교차점 사이를 하나로 잇는다
    net = shapely.union_all([g.boundary for g in [*gu_geom, *_valid(nb["geom"])]])
    net = shapely.line_merge(shapely.clip_by_rect(net, *box.bounds))
    lines = parts(net, "line")
    outer_zone = seoul.boundary.buffer(1.0)
    seoul_zone = seoul.buffer(1.0)
    cls = []
    for ln in lines:
        if outer_zone.covers(ln):
            cls.append("o")
        elif seoul_zone.covers(ln):
            cls.append("g")
        else:
            cls.append("n")
    simp = [shapely.simplify(ln, tol) for ln in lines]
    adm = {k: [e for c, s in zip(cls, simp) if c == k and (e := enc_line(s.coords))] for k in ("o", "g", "n")}
    # 구 면: 단순화한 서울 쪽 선(o·g)으로 다시 만든 면을 원래 구에 붙인다 (틈·겹침 없음)
    faces = parts(shapely.polygonize([s for c, s in zip(cls, simp) if c in ("o", "g")]), "poly")
    names = gu["name"].tolist()
    tree = shapely.STRtree(gu_geom)
    by_gu: dict[int, list] = defaultdict(list)
    for f in faces:
        rp = f.representative_point()
        hit = [int(i) for i in tree.query(rp, predicate="within")]
        if hit:
            by_gu[hit[0]].append(f)
    gus = []
    for i, (nm, g) in enumerate(zip(names, gu_geom)):
        big = max(parts(g, "poly"), key=lambda p: p.area)
        lab = polylabel(big, 10.0)
        gus.append({"c": codes.get(nm), "n": nm, "l": [round(lab.x), round(lab.y)],
                    "f": [e for f in by_gu.get(i, []) if (e := enc_poly(f))]})
    gus.sort(key=lambda r: (r["c"] is None, r["c"] or r["n"]))
    inner = shapely.box(*(np.array(box.bounds) + [label_inset, label_inset, -label_inset, -label_inset]))
    nbs = []
    for nm, g in zip(nb["name"], _valid(nb["geom"])):
        cut = shapely.intersection(g, inner)
        ps = parts(cut, "poly")
        if not ps or sum(p.area for p in ps) < 2e6:
            continue
        lab = polylabel(max(ps, key=lambda p: p.area), 10.0)
        nbs.append({"n": nm, "l": [round(lab.x), round(lab.y)]})
    return {"adm": adm, "gu": gus, "nb": nbs}, seoul


# ---------- 물·녹지·도로 ----------

def water_layer(w: pd.DataFrame, clip, lay: dict, cell: float) -> dict:
    """물 면(합쳐서 min_area_m2 이상)과 이름 있는 하천 선(이름마다 이어 line_min_m 이상)."""
    is_poly = w["geom"].map(lambda g: g.geom_type in ("Polygon", "MultiPolygon"))
    is_line = w["geom"].map(lambda g: g.geom_type in ("LineString", "MultiLineString"))
    polys = w[is_poly & w["class"].isin(lay["classes"])]
    u = shapely.intersection(shapely.union_all(_valid(polys["geom"])), clip)
    keep = [p for p in parts(u, "poly") if p.area >= float(lay["min_area_m2"])]
    keep = [s for p in keep if not (s := shapely.simplify(p, float(lay["simplify_m"]), preserve_topology=True)).is_empty]
    lines = w[is_line & w["class"].isin(lay["line_classes"]) & w["name"].notna()]
    streams = []
    for _, g in lines.groupby("name"):
        m = shapely.intersection(shapely.line_merge(shapely.union_all(list(g["geom"]))), clip)
        if m.length >= float(lay["line_min_m"]):
            streams.extend(parts(m, "line"))
    return {"poly": grid_polys(keep, cell),
            "line": grid_lines(_simplify_lines(streams, float(lay["line_simplify_m"])), cell)}


def green_layer(land: pd.DataFrame, land_use: pd.DataFrame, clip, lay: dict, cell: float) -> list:
    """숲(land)과 공원·보호구역·묘지(land_use)를 합쳐 min_area_m2 이상인 덩어리."""
    gs = [*land.loc[land["subtype"].isin(lay["land_subtypes"]), "geom"],
          *land_use.loc[land_use["subtype"].isin(lay["land_use_subtypes"]), "geom"]]
    gs = [g for g in _valid(gs) if g.geom_type in ("Polygon", "MultiPolygon", "GeometryCollection")]
    u = shapely.intersection(shapely.union_all([shapely.buffer(g, 0) for g in gs]), clip)
    keep = [p for p in parts(u, "poly") if p.area >= float(lay["min_area_m2"])]
    keep = [s for p in keep if not (s := shapely.simplify(p, float(lay["simplify_m"]), preserve_topology=True)).is_empty]
    return grid_polys(keep, cell)


def road_layer(r: pd.DataFrame, clip, classes: list[str], tol: float, cell: float) -> list:
    """도로 선: 같은 이름끼리 이어 붙여(이름 없는 길은 한데) 자르고 단순화한 뒤 칸으로 나눈다."""
    sub = r[r["class"].isin(classes)]
    out = []
    for _, g in sub.groupby(sub["name"].fillna("")):
        m = shapely.intersection(shapely.line_merge(shapely.union_all(list(g["geom"]))), clip)
        out.extend(parts(m, "line"))
    return grid_lines(_simplify_lines(out, tol), cell)


# ---------- 지하철 ----------

def _split_gaps(seq: list[tuple[int, int]], max_gap: float) -> list[list[tuple[int, int]]]:
    """이웃한 두 점 사이가 max_gap(m)보다 먼 곳에서 끊는다 (그 사이 역이 역 표에 없어 곧은 선이 엉뚱하게 그어지는 곳)."""
    out, cur = [], []
    for p in seq:
        if cur and math.dist(cur[-1], p) > max_gap:
            out.append(cur)
            cur = []
        cur.append(p)
    out.append(cur)
    return [c for c in out if len(c) >= 2]


def subway_layer(order: pd.DataFrame, st: pd.DataFrame, lcfg: dict, proj: Proj, max_gap: float = math.inf) -> dict:
    """노선 선(구간마다 [갈라지는 역] + 구간 역들 + [순환으로 이어지는 역])과 역 점(이름마다 노선별 좌표).

    이웃한 역이 max_gap(m)보다 멀면 선을 끊는다(역 표에 없는 서울 밖 역을 건너뛴 곳)."""
    pts = station_points(order, st, lcfg).dropna(subset=["lat", "lon"])
    x, y = proj.xy(pts["lon"], pts["lat"])
    pts = pts.assign(x=np.rint(x).astype(int), y=np.rint(y).astype(int))
    lines = []
    for item in lcfg["lines"]:
        p = pts[pts["line"] == item["name"]].sort_values("seq")
        if p.empty:
            continue
        xy = {n: (int(a), int(b)) for n, a, b in zip(p["name"], p["x"], p["y"])}
        paths = []
        for _, run in p.groupby("run", sort=True):
            seq = []
            frm = run.iloc[0]["run_from"]
            if isinstance(frm, str) and frm in xy:
                seq.append(xy[frm])
            seq.extend(zip(run["x"], run["y"]))
            lp = run.iloc[-1]["loop_to"]
            if isinstance(lp, str) and lp in xy:
                seq.append(xy[lp])
            paths.extend(e for part in _split_gaps(seq, max_gap) if (e := enc_line(part)))
        lines.append({"id": item["id"], "name": item["name"], "color": item["color"], "p": paths})
    ids = {x["name"]: x["id"] for x in lcfg["lines"]}
    rank = {x["name"]: i for i, x in enumerate(lcfg["lines"])}
    sts = []
    for nm, g in pts[pts["line"].isin(ids)].groupby("name", sort=True):
        g = g.assign(_r=g["line"].map(rank)).sort_values("_r")
        sts.append({"n": nm, "m": [[ids[ln], int(a), int(b)] for ln, a, b in zip(g["line"], g["x"], g["y"])]})
    return {"lines": lines, "st": sts}


# ---------- 단지 점 ----------

def points_obj(df: pd.DataFrame, proj: Proj) -> dict:
    """단지 id·위경도 → {"id": [...], "xy": [x0, y0, x1, y1, …]} (평면 정수, id 순)."""
    d = df.dropna(subset=["lat", "lon"]).sort_values("id")
    x, y = proj.xy(d["lon"], d["lat"])
    xy = np.column_stack([np.rint(x), np.rint(y)]).astype(int).ravel().tolist()
    return {"id": d["id"].astype(str).tolist(), "xy": xy}


# ---------- 전체 ----------

def build(raw: dict[str, pd.DataFrame], order: pd.DataFrame | None, st: pd.DataFrame | None, cfg: dict, lcfg: dict,
          codes: dict[str, str], proj: Proj) -> tuple[dict, dict]:
    """원본 표(평면 좌표 geom 열) → (base.json 내용, roads.json 내용)."""
    lay = cfg["layers"]
    cell = float(cfg["grid_m"])
    x0, y0 = proj.xy(cfg["bbox"][0], cfg["bbox"][3])
    x1, y1 = proj.xy(cfg["bbox"][2], cfg["bbox"][1])
    box = shapely.box(float(x0), float(y0), float(x1), float(y1))
    adm, seoul = admin_layer(raw["division"], box, float(lay["gu"]["simplify_m"]), codes)
    clip = shapely.simplify(seoul.buffer(float(cfg["clip_buffer_m"]), quad_segs=4), 20.0)
    water = water_layer(raw["water"], clip, lay["water"], cell)
    green = green_layer(raw["land"], raw["land_use"], clip, lay["green"], cell)
    rd = lay["roads"]
    road_m = road_layer(raw["road"], clip, ["motorway", "trunk"], float(rd["major"]["simplify_m"]), cell)
    major_rest = [c for c in rd["major"]["classes"] if c not in ("motorway", "trunk")]
    road_p = road_layer(raw["road"], clip, major_rest, float(rd["major"]["simplify_m"]), cell)
    minor = rd["minor"]["classes"]
    road_s = road_layer(raw["road"], clip, minor[:1], float(rd["minor"]["simplify_m"]), cell)
    road_t = road_layer(raw["road"], clip, minor[1:], float(rd["minor"]["simplify_m"]), cell)
    sb = seoul.bounds
    base = {
        "v": FORMAT,
        "proj": proj.to_json(),
        "size": [round(float(x1)), round(float(y1))],
        "seoul": [math.floor(sb[0]), math.floor(sb[1]), math.ceil(sb[2]), math.ceil(sb[3])],
        "cell": cell,
        **adm,
        "water": water["poly"],
        "stream": water["line"],
        "green": green,
        "road": {"m": road_m, "p": road_p},
        **(subway_layer(order, st, lcfg, proj, float(cfg["subway_max_gap_m"])) if order is not None and st is not None
           else {"lines": [], "st": []}),
    }
    roads = {"v": FORMAT, "road": {"s": road_s, "t": road_t}}
    return base, roads


def count_points(layer) -> int:
    """칸 묶음(선·면) 안 점 수 (크기 기록용)."""
    n = 0
    for b in layer:
        for item in b[4]:
            if item and isinstance(item[0], list):
                n += sum(len(r) // 2 for r in item)
            else:
                n += len(item) // 2
    return n
