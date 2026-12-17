#!/usr/bin/env python3
"""앱 지도 자료 만들기 — CLAUDE.md 11-21.

버전 이력
- v1 (2026-12-17): 최초 작성.
  · data/raw/basemap/*.parquet(scripts/collect_basemap_v1.py)과 역 표(data/ref/stations.csv, line_stations.csv)로
    app/public/data/map/base.json(구 경계·물·녹지·큰길·지하철 노선·역)과 map/roads.json(작은 길, 확대하면 앱이 받음)을 쓴다.
    계산은 data_pipeline/basemap.py, 기준값은 config/basemap.yaml.
  · data/ref/meta.json의 "map"에 배포본·만든 때·파일 크기·점 수를 적는다.
  · 단지 위치 점(map/points.json)은 앱 목록 단지가 정해지는 build_app_data_v2.py가 쓴다(base.json이 있을 때).

실행: python3 scripts/build_basemap_v1.py   (1~2분)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.basemap import MAP_DIR, RAW_BASEMAP, Proj, basemap_config, build, count_points, read_layer  # noqa: E402
from data_pipeline.lines import lines_config, load_line_stations, usable_stations  # noqa: E402
from data_pipeline.location import REF_DIR  # noqa: E402
from data_pipeline.settings import now_kst, seoul_regions  # noqa: E402

LAYERS = ("division", "water", "land", "land_use", "road")


def _dump(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def main() -> int:
    cfg = basemap_config()
    man_path = RAW_BASEMAP / "manifest.json"
    if not man_path.exists() or any(not (RAW_BASEMAP / f"{n}.parquet").exists() for n in LAYERS):
        print("지도 원본이 없습니다. 먼저 python3 scripts/collect_basemap_v1.py 를 실행하세요.")
        return 1
    man = json.loads(man_path.read_text(encoding="utf-8"))
    t0 = time.time()
    proj = Proj.from_config(cfg)
    raw = {n: read_layer(n, proj) for n in LAYERS}
    order = load_line_stations()
    st = usable_stations()
    codes = {r["name"]: str(r["code"]) for r in seoul_regions()}
    base, roads = build(raw, order, st, cfg, lines_config(), codes, proj)
    missing = [g["n"] for g in base["gu"] if not g["c"]]
    if len(base["gu"]) != 25 or missing:
        print(f"경고: 서울 구 {len(base['gu'])}개, 코드를 못 붙인 구 {missing}")
    built = now_kst().isoformat(timespec="seconds")
    releases = sorted({m["release"] for m in man.values()})
    fetched = sorted(m["fetched_at"][:10] for m in man.values())
    info = {"release": releases[-1] if len(releases) == 1 else releases, "fetched": [fetched[0], fetched[-1]],
            "built_at": built, "attribution": cfg["attribution"]}
    base["info"] = info
    sizes = {"map/base.json": _dump(MAP_DIR / "base.json", base), "map/roads.json": _dump(MAP_DIR / "roads.json", roads)}
    pts = {
        "water": count_points(base["water"]), "stream": count_points(base["stream"]), "green": count_points(base["green"]),
        "road_m": count_points(base["road"]["m"]), "road_p": count_points(base["road"]["p"]),
        "road_s": count_points(roads["road"]["s"]), "road_t": count_points(roads["road"]["t"]),
        "adm": sum(len(p) // 2 for k in base["adm"] for p in base["adm"][k]),
    }
    ref_meta_path = REF_DIR / "meta.json"
    ref_meta = json.loads(ref_meta_path.read_text(encoding="utf-8")) if ref_meta_path.exists() else {}
    ref_meta["map"] = {**info, "sizes": sizes, "points": pts, "lines": len(base["lines"]), "stations": len(base["st"]),
                       "gu": len(base["gu"]), "neighbors": len(base["nb"])}
    ref_meta_path.write_text(json.dumps(ref_meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"구 {len(base['gu'])}개 · 이웃 {len(base['nb'])}곳 · 노선 {len(base['lines'])}개 · 역 이름 {len(base['st'])}곳")
    for k, v in pts.items():
        print(f"  {k}: 점 {v:,}")
    for k, v in sizes.items():
        print(f"  {k}: {v / 1024:.0f}KB")
    print(f"완료 ({time.time() - t0:.0f}초). 다음: python3 scripts/build_app_data_v2.py (map/points.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
