"""지하철 노선으로 찾기 (v0.17, CLAUDE.md 11-13): 노선별 역 순서와 단지 ↔ 역 거리. 방법은 docs/lines.md

- 역 순서: 서울교통공사 최단경로 API 응답(data/raw/paths/paths.jsonl)에 나온 역 번호(stnNo, 예: 2호선 201~243,
  성수지선 211-1~211-4)와 이웃한 역. 역 번호 순서로 줄 세우고, 앞 역과 이웃하지 않거나 갈래 번호(211-1 같은 붙임 번호)로
  바뀌면 새 구간으로 나눈다. 구간마다 어느 역에서 갈라지거나 이어지는지 적는다.
  → scripts/build_lines_v1.py가 data/ref/line_stations.csv로 쓴다(커밋함. 원본 응답은 커밋하지 않음).
- 단지 ↔ 역: 노선마다 단지에서 가장 가까운 그 노선 역과 직선거리(최대 max_m, location.py와 같은 평면 근사).
  한 단지는 한 노선에서 가장 가까운 역 하나에만 붙는다. 앱은 사용자가 고른 반경 안 단지만 보여 준다.
- 역 좌표는 노선별 역 표(data/ref/stations.csv)의 그 노선 좌표를 쓴다(같은 이름이어도 노선마다 승강장이 다르다).
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from .dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ
from .location import REF_DIR, STATIONS, USABLE
from .settings import load_config

LINE_STATIONS = REF_DIR / "line_stations.csv"
COLS = ["line", "seq", "name", "no", "run", "run_from", "run_kind", "run_name", "loop_to"]

_PAREN = re.compile(r"\(.*?\)")
_NO = re.compile(r"^([A-Za-z]*)(\d+)(?:-(\d+))?$")


def lines_config() -> dict:
    return load_config("lines")


def norm_name(name: str, name_map: dict | None = None) -> str:
    """경로 응답의 역 이름을 역 표 이름으로: 괄호 안 부역명을 떼고 name_map으로 바꾼다."""
    n = _PAREN.sub("", str(name)).strip()
    return (name_map or {}).get(n, n)


def _num(digits: str) -> tuple[int, int]:
    """숫자 부분 → (번호, 끼움 번호). 0으로 시작하는 세 자리 이상은 앞 두 자리가 번호, 나머지가 끼움 번호다
    (공항철도 마곡나루 A042 = A04와 A05 사이). 그 밖에는 수 그대로(신분당선 D4 < D10)."""
    if len(digits) > 2 and digits.startswith("0"):
        return int(digits[:2]), int(digits[2:])
    return int(digits), 0


def no_key(no: str | None) -> tuple:
    """역 번호 정렬 열쇠: (앞 글자, 번호, 끼움 번호, 붙임 번호). 번호가 없거나 모양이 다르면 맨 뒤."""
    m = _NO.match(no or "")
    if not m:
        return ("~", 0, 0, 0, no or "")
    return (m[1].upper(), *_num(m[2]), int(m[3] or 0), "")


def _next_no(a: str | None, b: str | None) -> bool:
    """b가 a 바로 다음 번호인지 (같은 앞 글자, 붙임·끼움 번호 없이 1 차이). 경로 응답에 빠진 이웃 구간을 메우는 데 쓴다."""
    ma, mb = _NO.match(a or ""), _NO.match(b or "")
    if not ma or not mb or ma[3] or mb[3] or ma[1].upper() != mb[1].upper():
        return False
    (na, sa), (nb_, sb) = _num(ma[2]), _num(mb[2])
    return sa == 0 and sb == 0 and nb_ == na + 1


def _parts(no: str | None) -> tuple[str | None, bool]:
    """(앞 글자, 붙임 번호가 있는지). 붙임 번호(211-1, P144-1)는 공식 번호에서 갈래 역에 쓴다."""
    m = _NO.match(no or "")
    return (m[1].upper(), bool(m[3])) if m else (None, False)


def read_paths(path: Path, cfg: dict) -> dict:
    """경로 응답에서 노선별 역 번호·이웃한 역 쌍·갈래 이름(brlnNm) 횟수. 환승 구간은 빼고 같은 노선 안의 이웃만 센다."""
    lmap, nmap = cfg.get("path_line_names") or {}, cfg.get("name_map") or {}
    nos: dict[str, dict[str, str]] = defaultdict(dict)
    edges: dict[str, set[frozenset]] = defaultdict(set)
    brl: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    with open(path, encoding="utf-8") as f:
        for raw in f:
            r = json.loads(raw)
            if r.get("status") != "ok":
                continue
            for p in (r.get("body") or {}).get("paths") or []:
                a, b = p["dptreStn"], p["arvlStn"]
                for x in (a, b):
                    line = lmap.get(x["lineNm"], x["lineNm"])
                    n = norm_name(x["stnNm"], nmap)
                    if x.get("stnNo"):
                        nos[line].setdefault(n, str(x["stnNo"]))
                    brl[line][n][x.get("brlnNm") or ""] += 1
                if p.get("trsitYn") == "Y" or a["lineNm"] != b["lineNm"]:
                    continue
                line = lmap.get(a["lineNm"], a["lineNm"])
                x, y = norm_name(a["stnNm"], nmap), norm_name(b["stnNm"], nmap)
                if x != y:
                    edges[line].add(frozenset((x, y)))
    return {"nos": nos, "edges": edges, "brl": brl}


def branch_names(brl: dict[str, Counter]) -> dict[str, str]:
    """갈래에만 나오는 역의 갈래 이름 (예: 용답 → 성수지선). 본선 열차도 서는 갈림 역(성수)은 넣지 않는다."""
    out = {}
    for n, c in brl.items():
        keys = [k for k, v in c.items() if v > 0]
        if len(keys) == 1 and keys[0]:
            out[n] = keys[0]
    return out


def order_line(nodes: set[str], edges: set[frozenset], nos: dict[str, str], branch: dict[str, str] | None = None) -> list[dict]:
    """역 번호 순서로 줄 세우고 구간으로 나눈다.

    nodes: 노선의 역 이름, edges: 이웃한 역 쌍, nos: 역 번호(없는 역은 이웃한 번호 있는 역 뒤에 갈래로 붙인다),
    branch: 역 → 갈래 이름(없으면 None).
    새 구간: 앞 역과 이웃하지 않을 때, 붙임 번호 여부가 바뀔 때, 갈래 이름이 바뀔 때.
    구간 시작 역에는 run_from(앞에 놓인 이웃 역 중 가장 늦게 놓인 역)과 run_kind('b' 갈라짐: 붙임 번호이거나 앞 글자가
    바뀜(5호선 P549 둔촌동 ← 강동 548), 'c' 이어짐)를 적는다. 구간 마지막 역이 바로 앞 역이 아닌 먼저 놓인 역과
    이웃하면(순환선) loop_to에 그 역을 적는다.
    """
    branch = branch or {}
    nb: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        if len(e) != 2:
            continue
        a, b = tuple(e)
        if a in nodes and b in nodes:
            nb[a].add(b)
            nb[b].add(a)
    out: list[dict] = []
    pos: dict[str, int] = {}

    def start_run(n: str, frm: str | None, kind: str | None) -> None:
        run = out[-1]["run"] + 1 if out else 0
        add(n, run, frm, kind)

    def add(n: str, run: int, frm: str | None = None, kind: str | None = None) -> None:
        pos[n] = len(out)
        out.append({"name": n, "no": nos.get(n), "run": run, "run_from": frm, "run_kind": kind,
                    "run_name": branch.get(n), "loop_to": None})

    numbered = sorted((n for n in nodes if nos.get(n)), key=lambda n: (no_key(nos[n]), n))
    for n in numbered:
        if not out:
            start_run(n, None, None)
            continue
        prev = out[-1]["name"]
        pre, dash = _parts(nos.get(n))
        if n in nb[prev] and _parts(nos.get(prev))[1] == dash and branch.get(prev) == branch.get(n):
            add(n, out[-1]["run"])
            continue
        placed = [m for m in nb[n] if m in pos]
        if not placed and _next_no(nos.get(prev), nos.get(n)) and branch.get(prev) == branch.get(n):
            # 먼저 놓인 이웃이 하나도 없고 번호가 바로 다음이면 경로 응답에 그 구간이 빠진 것으로 보고 잇는다
            # (5호선 김포공항 512 → 송정 513은 업무지구 경로에 나오지 않았다)
            add(n, out[-1]["run"])
            continue
        frm = max(placed, key=lambda m: pos[m]) if placed else None
        kind = None
        if frm is not None:
            kind = "b" if dash or branch.get(n) or _parts(nos.get(frm))[0] != pre else "c"
        start_run(n, frm, kind)

    # 번호 없는 역: 먼저 놓인 이웃 역에서 갈라지는 구간으로 붙인다 (이웃을 따라 한 줄로)
    rest = sorted(n for n in nodes if n not in pos)

    def chain(n: str) -> None:
        for m in sorted(nb[n]):
            if m not in pos and m in rest:
                add(m, out[-1]["run"])
                chain(m)

    for j in [r["name"] for r in out]:
        for u in sorted(nb[j]):
            if u not in pos:
                start_run(u, j, "b")
                chain(u)
    for u in rest:
        if u not in pos:
            start_run(u, None, None)
            chain(u)

    # 순환: 구간 마지막 역이 바로 앞 역·구간 시작 역(run_from)이 아닌 먼저 놓인 역과 이웃하면
    for i, r in enumerate(out):
        last = i == len(out) - 1 or out[i + 1]["run"] != r["run"]
        if not last:
            continue
        pred = out[i - 1]["name"] if i > 0 and out[i - 1]["run"] == r["run"] else None
        first = next(x for x in out if x["run"] == r["run"])
        back = [m for m in nb[r["name"]] if m in pos and pos[m] < i and m not in (pred, first["run_from"])]
        if back:
            r["loop_to"] = min(back, key=lambda m: pos[m])
    return out


def usable_stations(path: Path = STATIONS) -> pd.DataFrame:
    """노선별 역 표에서 쓸 수 있는 줄 (location.load_stations와 같은 기준, 이름으로 묶지 않음)."""
    st = pd.read_csv(path, dtype={"code": str})
    return st[st["status"].isin(USABLE) & st["lat"].notna() & st["lon"].notna()].copy()


def build_line_stations(st: pd.DataFrame, paths: dict, cfg: dict) -> pd.DataFrame:
    """노선마다 역 표의 역(+extra_members)을 경로 응답의 순서로 줄 세운다. 순서는 경로 응답·추가 구간 전체로 정하고
    역 표에 있는 역만 남긴다(서울 밖 역이 빠져도 구간 표시는 원래 구간을 따른다)."""
    rows = []
    for item in cfg["lines"]:
        line = item["name"]
        members = set(st.loc[st["line"] == line, "name"]) | set((cfg.get("extra_members") or {}).get(line, []))
        if not members:
            continue
        nos = {**paths["nos"].get(line, {}), **((cfg.get("number_overrides") or {}).get(line) or {})}
        edges = set(paths["edges"].get(line, set()))
        edges |= {frozenset(e) for e in (cfg.get("extra_edges") or {}).get(line, [])}
        nodes = set(members) | set(nos) | {n for e in edges for n in e}
        br = branch_names(paths["brl"].get(line, {})) if line in (cfg.get("branch_names_from") or []) else None
        full = order_line(nodes, edges, nos, br)
        # 구간 표시(어디서 갈라지는지)는 원래 구간의 첫 역에 있다. 그 역이 빠져도 남은 첫 역에 옮겨 단다
        head = {}
        for r in full:
            head.setdefault(r["run"], {k: r[k] for k in ("run_from", "run_kind", "run_name")})
        order = [r for r in full if r["name"] in members]
        # 남긴 역 기준으로 구간 번호를 다시 매긴다 (빈 구간은 사라진다)
        ren: dict[int, int] = {}
        for i, r in enumerate(order):
            first = r["run"] not in ren
            ren.setdefault(r["run"], len(ren))
            lab = head[r["run"]] if first else {"run_from": None, "run_kind": None, "run_name": r["run_name"]}
            rows.append({"line": line, "seq": i, "name": r["name"], "no": r["no"], **lab,
                         "run": ren[r["run"]], "loop_to": r["loop_to"] if r["loop_to"] in members else None})
    return pd.DataFrame(rows, columns=COLS)


def load_line_stations(path: Path = LINE_STATIONS) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={"no": str}, keep_default_na=False, na_values=[""])


def _planar(lat: np.ndarray, lon: np.ndarray, slat: np.ndarray, slon: np.ndarray) -> np.ndarray:
    """점 × 역 직선거리(m). location.nearest와 같은 평면 근사."""
    m_lon = M_PER_DEG_LON_EQ * math.cos(math.radians(37.55))
    dx = (lon[:, None] - slon[None, :]) * m_lon
    dy = (lat[:, None] - slat[None, :]) * M_PER_DEG_LAT
    return np.hypot(dx, dy)


def station_points(order: pd.DataFrame, st: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """노선 순서 표에 좌표·서울 안 여부·환승 노선을 붙인다.

    좌표: 그 노선의 역 표 좌표(같은 노선에 같은 이름이 여러 줄이면 평균). extra_members는 같은 이름 다른 노선 역의 평균.
    환승: 이 표에서 같은 이름의 다른 노선 역이 transfer_max_m 안에 있으면 (설정 순서로). extra_members도 양쪽에 나온다
    (2호선 까치산 ↔ 5호선 까치산).
    """
    ids = {x["name"]: x["id"] for x in cfg["lines"]}
    rank = {x["name"]: i for i, x in enumerate(cfg["lines"])}
    by_line = st.groupby(["line", "name"]).agg(lat=("lat", "mean"), lon=("lon", "mean"), in_seoul=("in_seoul", "max"))
    by_name = st.groupby("name").agg(lat=("lat", "mean"), lon=("lon", "mean"), in_seoul=("in_seoul", "max"))
    out = order.copy()
    lat, lon, seoul = [], [], []
    for r in out.itertuples(index=False):
        src = by_line.loc[(r.line, r.name)] if (r.line, r.name) in by_line.index else by_name.loc[r.name] if r.name in by_name.index else None
        lat.append(np.nan if src is None else float(src["lat"]))
        lon.append(np.nan if src is None else float(src["lon"]))
        seoul.append(bool(src["in_seoul"]) if src is not None else False)
    out["lat"], out["lon"], out["in_seoul"] = lat, lon, seoul
    lim = float(cfg["transfer_max_m"])
    xs = []
    for r in out.itertuples(index=False):
        same = out[(out["name"] == r.name) & (out["line"] != r.line) & out["line"].isin(ids)].dropna(subset=["lat", "lon"])
        if same.empty or np.isnan(r.lat):
            xs.append([])
            continue
        d = _planar(np.array([r.lat]), np.array([r.lon]), same["lat"].to_numpy(float), same["lon"].to_numpy(float))[0]
        near = sorted({ln for ln, dd in zip(same["line"], d) if dd <= lim}, key=lambda ln: rank[ln])
        xs.append([ids[ln] for ln in near])
    out["x"] = xs
    return out


def complex_stations(pts: pd.DataFrame, cx: pd.DataFrame, max_m: float) -> pd.DataFrame:
    """노선마다 단지에서 가장 가까운 그 노선 역과 거리(m, max_m 이하만). cx: id·lat·lon."""
    rows = []
    lat, lon = cx["lat"].to_numpy(float), cx["lon"].to_numpy(float)
    for line, g in pts.dropna(subset=["lat", "lon"]).groupby("line", sort=False):
        d = _planar(lat, lon, g["lat"].to_numpy(float), g["lon"].to_numpy(float))
        i = d.argmin(axis=1)
        m = d[np.arange(len(i)), i]
        ok = m <= max_m
        names = g["name"].to_numpy()
        rows.append(pd.DataFrame({"line": line, "id": cx["id"].to_numpy()[ok], "name": names[i[ok]], "m": np.round(m[ok]).astype(int)}))
    if not rows:
        return pd.DataFrame(columns=["line", "id", "name", "m"])
    return pd.concat(rows, ignore_index=True)


def line_files(order: pd.DataFrame, st: pd.DataFrame, cx: pd.DataFrame, gu_of: dict[str, str], cfg: dict) -> tuple[dict, dict]:
    """앱 자료: 노선별 파일(lines/{id}.json 내용)과 meta.lines.

    cx: 앱 목록에 있는 단지의 id·lat·lon, gu_of: 단지 id → 구 코드.
    역은 서울 안이거나 max_m 안에 단지가 있을 때만 싣는다. 단지가 하나도 없는 노선은 싣지 않고 meta.lines.other에
    이름·색만 둔다(환승 표시용).
    """
    pts = station_points(order, st, cfg)
    pairs = complex_stations(pts, cx, float(cfg["max_m"]))
    files, items = {}, []
    for item in cfg["lines"]:
        line = item["name"]
        p = pts[pts["line"] == line].sort_values("seq")
        if p.empty:
            continue
        cp = pairs[pairs["line"] == line]
        if cp.empty:
            continue
        by_st = {n: g.sort_values(["m", "id"]) for n, g in cp.groupby("name")}
        shown = [r for r in p.itertuples(index=False) if r.in_seoul or r.name in by_st]
        names = {r.name for r in shown}
        out, labeled = [], set()
        for r in shown:
            s: dict = {"n": r.name, "no": r.no if isinstance(r.no, str) and r.no else None}
            if r.x:
                s["x"] = list(r.x)
            if r.run not in labeled:
                labeled.add(r.run)
                if isinstance(r.run_from, str) and r.run_from and out:
                    s["r"] = {"f": r.run_from, "k": r.run_kind if isinstance(r.run_kind, str) else "c",
                              **({"nm": r.run_name} if isinstance(r.run_name, str) and r.run_name else {})}
            if isinstance(r.loop_to, str) and r.loop_to in names:
                s["lp"] = r.loop_to
            g = by_st.get(r.name)
            s["c"] = [] if g is None else [[i, int(m)] for i, m in zip(g["id"], g["m"])]
            out.append(s)
        files[item["id"]] = {"id": item["id"], "name": line, "color": item["color"], "st": out}
        gus = sorted({gu_of[i] for i in cp["id"] if i in gu_of})
        items.append({"id": item["id"], "name": line, "color": item["color"], "ns": len(out),
                      "nc": int(cp["id"].nunique()), "gus": gus})
    # 단지가 없어 싣지 않은 노선도 환승 표시에 이름·색이 필요하다
    other = [{"id": x["id"], "name": x["name"], "color": x["color"]} for x in cfg["lines"] if x["id"] not in files]
    meta = {
        "radius": cfg["radius"], "max_m": cfg["max_m"], "transfer_max_m": cfg["transfer_max_m"],
        "items": items, "other": other,
    }
    return files, meta
