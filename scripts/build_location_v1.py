#!/usr/bin/env python3
"""단지 위치 지표 표 만들기: 가까운 지하철역까지 거리(역세권)와 역과 단지의 높이 차(언덕) — 2차 기획 2단계 (v0.9).

버전 이력
- v1 (2026-12-16): 최초 작성.
  · 단지 좌표(data/ref/complex_coords.csv, 브이월드 연속지적도 필지 중심)마다 가장 가까운 역(data/ref/stations.csv, 이름별 한 곳)을
    찾아 직선거리를 재고, Copernicus DEM으로 단지 지면 높이를 역과 같은 방법(data_pipeline/dem.py)으로 추정해 높이 차를 구한다.
  · 결과: data/ref/complex_location.csv (커밋), data/ref/meta.json 의 location 항목. 방법은 docs/location.md

먼저 표고 원본이 있어야 한다: python3 scripts/collect_geo_v1.py
실행: python3 scripts/build_location_v1.py   (약 10초)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from data_pipeline.dem import load_grid  # noqa: E402
from data_pipeline.geo_fetch import GEO_RAW  # noqa: E402
from data_pipeline.location import COORDS, LOCATION, REF_DIR, build_location, load_stations  # noqa: E402
from data_pipeline.settings import load_config, now_kst  # noqa: E402


def main() -> int:
    dc = load_config("geo")["dem"]
    tiles = [GEO_RAW / "dem" / u.rsplit("/", 1)[-1] for u in dc["tiles"]]
    if any(not p.exists() for p in tiles):
        print("표고 원본이 없습니다. 먼저 python3 scripts/collect_geo_v1.py 를 실행하세요.")
        return 1
    coords = pd.read_csv(COORDS, dtype={"id": str, "pnu": str})
    st = load_stations()
    grid = load_grid(tiles, (126.70, 37.38, 127.25, 37.74))
    loc = build_location(coords, st, grid, dc["ground"])
    loc.to_csv(LOCATION, index=False)

    meta_path = REF_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    hd = loc["hd_m"].abs()
    meta["location"] = {
        "built_at": now_kst().isoformat(timespec="seconds"),
        "complexes": int(len(coords)),
        "with_coords": int((coords["status"] == "ok").sum()),
        "stations": int(len(st)),
        "coords_source": "브이월드 2D 데이터 API 연속지적도(LP_PA_CBND_BUBUN) 필지 중심, 2026-12-16 수집 (국토교통부)",
        "distance": "가장 가까운 역까지 직선거리(m)",
        "height": "단지 지면 높이 − 가장 가까운 역 지면 높이(m), Copernicus DEM에서 추정한 근사치",
        "within_800m_share": round(float((loc["st_m"] <= 800).mean()), 4),
        "st_m_median": int(loc["st_m"].median()),
        "abs_hd_m_median": round(float(hd.median()), 1),
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"단지 {len(loc):,}곳 (좌표 없는 단지 {len(coords) - len(loc)}곳 제외) · 역 {len(st)}곳")
    print(f"가까운 역까지 직선거리 중위 {loc['st_m'].median():.0f}m, 800m 안 {(loc['st_m'] <= 800).mean():.1%}")
    print(f"역과 높이 차 크기 중위 {hd.median():.1f}m, 상위 10% {hd.quantile(.9):.1f}m 넘음 → {LOCATION}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
