#!/usr/bin/env python3
"""2차 기획 2단계 준비: 위치 기준 표 만들기 — 지하철역 좌표·지면 높이, 서울 학교 위치.

버전 이력
- v1 (2026-12-15): 최초 작성.
  · 지하철역: 철도데이터포털 표준데이터를 서울교통공사 좌표와 견주어 정리(data_pipeline/stations.py)하고,
    Copernicus DEM으로 역마다 지면 높이를 추정(data_pipeline/dem.py)해 data/ref/stations.csv 로 쓴다.
  · 학교: 전국초중등학교위치표준데이터에서 서울의 운영 중인 초·중·고를 data/ref/schools.csv 로 쓴다.
  · 출처·받은 날짜·건수·방법을 data/ref/meta.json 에 적는다. 단지 좌표가 생기면 이 표들로 역세권·언덕·학군을 계산한다.

먼저 원본을 받는다: python3 scripts/collect_geo_v1.py
사용 예
  python3 scripts/build_geo_ref_v1.py
  python3 scripts/build_geo_ref_v1.py --report   # 확인 대상 역 목록도 출력
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from data_pipeline.dem import estimate, load_grid  # noqa: E402
from data_pipeline.geo_fetch import GEO_RAW, load_manifest  # noqa: E402
from data_pipeline.schools import build_schools, load_rows  # noqa: E402
from data_pipeline.settings import DATA_DIR, load_config, now_kst  # noqa: E402
from data_pipeline.stations import build_stations  # noqa: E402

REF_DIR = DATA_DIR / "ref"


def main() -> int:
    ap = argparse.ArgumentParser(description="위치 기준 표(지하철역·학교) 만들기")
    ap.add_argument("--report", action="store_true", help="확인 대상 역을 모두 출력")
    args = ap.parse_args()
    cfg = load_config("geo")
    sc, dc, kc = cfg["stations"], cfg["dem"], cfg["schools"]
    raw_st = GEO_RAW / "stations"
    need = [raw_st / s["file"] for s in sc["sources"].values()]
    tiles = [GEO_RAW / "dem" / u.rsplit("/", 1)[-1] for u in dc["tiles"]]
    schools_raw = GEO_RAW / "schools" / "schools.jsonl"
    missing = [str(p) for p in need + tiles + [schools_raw] if not p.exists()]
    if missing:
        print("원본이 없습니다. 먼저 python3 scripts/collect_geo_v1.py 를 실행하세요:\n  " + "\n  ".join(missing))
        return 1

    # 지하철역
    src = sc["sources"]
    st = build_stations(
        raw_st / src["kric"]["file"],
        [(raw_st / src["metro"]["file"], src["metro"]["encoding"]), (raw_st / src["metro9"]["file"], src["metro9"]["encoding"])],
        sc,
    )
    bb = sc["bbox"]
    grid = load_grid(tiles, (bb["lon_min"] - 0.01, bb["lat_min"] - 0.01, bb["lon_max"] + 0.01, bb["lat_max"] + 0.01))
    elev = [estimate(grid, la, lo, dc["ground"]) if pd.notna(la) else {} for la, lo in zip(st["lat"], st["lon"])]
    elev = pd.DataFrame(elev, index=st.index)
    for col in ("ground_m", "dsm_m"):
        st[col] = elev.get(col)
    cols = ["line", "name", "full_name", "code", "lat", "lon", "ground_m", "dsm_m", "src", "status", "in_seoul",
            "kric_line", "kric_lat", "kric_lon", "metro_gap_m", "address", "ref_date", "note"]
    st = st[cols]

    # 학교
    sch = build_schools(load_rows(schools_raw), kc["keep"])

    REF_DIR.mkdir(parents=True, exist_ok=True)
    st.to_csv(REF_DIR / "stations.csv", index=False, encoding="utf-8")
    sch.to_csv(REF_DIR / "schools.csv", index=False, encoding="utf-8")

    man = load_manifest()
    usable = st[st["status"] != "excluded"]
    meta = {
        "built_at": now_kst().isoformat(timespec="seconds"),
        "stations": {
            "rows": int(len(st)),
            "usable": int(len(usable)),
            "in_seoul": int(usable["in_seoul"].sum()),
            "lines": int(usable["line"].nunique()),
            "status": {k: int(v) for k, v in st["status"].value_counts().items()},
            "src": {k: int(v) for k, v in usable["src"].value_counts().items()},
            "kric_ref_date": sorted(x for x in st["ref_date"].dropna().unique() if x)[-1:],
            "sources": {k: {"title": s["title"], "data_go_kr_id": s["data_go_kr_id"], "license": s["license"],
                            "fetched_at": (man.get(f"stations/{s['file']}") or {}).get("fetched_at")}
                        for k, s in src.items()},
            "rules": {k: sc[k] for k in ("bbox", "agree_m", "min_gap_m", "dup_m", "detour", "transfer_far_m")},
        },
        "elevation": {
            "title": dc["title"],
            "tiles": [t.name for t in tiles],
            "fetched_at": [(man.get(f"dem/{t.name}") or {}).get("fetched_at") for t in tiles],
            "method": dc["ground"],
            "vertical_datum": "EGM2008",
            "attribution": dc["attribution"],
        },
        "schools": {
            "title": kc["title"],
            "data_go_kr_id": kc["data_go_kr_id"],
            "fetched_at": (man.get("schools/schools.jsonl") or {}).get("fetched_at"),
            "ref_date": sorted(sch["ref_date"].dropna().unique().tolist())[-1:] if len(sch) else [],
            "rows": int(len(sch)),
            "by_level": {k: int(v) for k, v in sch["level"].value_counts().items()},
        },
    }
    (REF_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"지하철역 {len(st)}줄 (쓸 수 있는 좌표 {len(usable)}, 서울 안 {int(usable['in_seoul'].sum())}, 노선 {usable['line'].nunique()}개)")
    print("  상태:", meta["stations"]["status"], "· 좌표 출처:", meta["stations"]["src"])
    print(f"  지면 높이: 중앙값 {usable['ground_m'].median():.1f}m, 범위 {usable['ground_m'].min():.1f}~{usable['ground_m'].max():.1f}m")
    print(f"학교 {len(sch)}곳:", meta["schools"]["by_level"])
    review = st[st["status"] != "ok"]
    if args.report or len(review) <= 20:
        print("확인 대상·고친 역:")
        for r in review.itertuples():
            print(f"  [{r.status}] {r.line} {r.name}({r.code}): {r.note}")
    print(f"→ {REF_DIR / 'stations.csv'}, {REF_DIR / 'schools.csv'}, {REF_DIR / 'meta.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
