#!/usr/bin/env python3
"""업무지구 접근성 표 만들기: 단지 → 강남·여의도·종각/광화문·판교 대중교통 시간 근사 — CLAUDE.md 11-11.

버전 이력
- v1 (2026-12-16): 최초 작성.
  · 받은 경로(data/raw/paths/paths.jsonl, scripts/collect_paths_v2.py)로 역별 업무지구까지 지하철 시간 표
    data/ref/station_district.csv를 만들고(커밋), 단지 좌표마다 직선 1.5km 안의 역에서 출발하는 경우를 모두 보아
    도보 + 첫 대기 + 지하철 시간이 가장 짧은 값을 data/ref/complex_commute.csv에 적는다(커밋).
  · 기준값은 config/commute.yaml, 방법은 docs/commute.md. data/ref/meta.json 의 commute 항목을 고친다.

실행: python3 scripts/build_commute_v1.py   (몇 초)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from data_pipeline.commute import COMMUTE, NAMES, REF_DIR, STATION_TIMES, build_commute, load_paths, station_times  # noqa: E402
from data_pipeline.location import load_stations  # noqa: E402
from data_pipeline.settings import load_config, now_kst  # noqa: E402


def main() -> int:
    cfg = load_config("commute")
    scfg = load_config("subway")
    dests = [{**d, "weight": cfg["weights"][d["key"]]} for d in scfg["destinations"]]
    paths = load_paths()
    if paths.empty:
        print("받은 경로가 없습니다. 먼저 python3 scripts/collect_paths_v2.py 를 실행하세요.")
        return 1
    st = load_stations()
    names = json.loads(NAMES.read_text(encoding="utf-8")) if NAMES.exists() else {}
    origins = set(paths["o"])
    for n in st["name"]:                       # names.json에 없어도 우리 이름 그대로 받은 역은 쓴다
        if n not in names and n in origins:
            names[n] = n
    times = station_times(paths, names, dests)
    times.to_csv(STATION_TIMES, index=False)
    coords = pd.read_csv(REF_DIR / "complex_coords.csv", dtype={"id": str, "pnu": str})
    cm = build_commute(coords, st, times, {**cfg, "destinations": dests})
    cm.to_csv(COMMUTE, index=False)

    full = times.dropna(subset=[f"{d['key']}_min" for d in dests])
    meta_path = REF_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta["commute"] = {
        "built_at": now_kst().isoformat(timespec="seconds"),
        "source": "서울교통공사_최단경로이동정보 (공공데이터포털 15143842), 평일 오전 8시 최소 시간 경로",
        "search_dt": scfg["api"]["search_dt"],
        "stations": int(len(st)), "stations_with_times": int(len(full)),
        "complexes": int(len(cm)),
        "destinations": [{"key": d["key"], "name": d["name"], "stations": d["stations"], "weight": d["weight"]} for d in dests],
        **{k: cfg[k] for k in ("walk_m_per_min", "first_wait_min", "search_m", "full_min", "zero_min")},
        "median_min": {d["key"]: round(float(cm[f"{d['key']}_min"].median()), 1) for d in dests},
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"역 {len(st)}곳 중 네 업무지구 시간이 모두 있는 역 {len(full)}곳 · 단지 {len(cm):,}곳")
    for d in dests:
        k = d["key"]
        print(f"  {d['name']}: 중위 {cm[f'{k}_min'].median():.0f}분, 30분 안 {(cm[f'{k}_min'] <= 30).mean():.1%}, "
              f"60분 안 {(cm[f'{k}_min'] <= 60).mean():.1%}")
    print(f"원값 중위 {cm['raw'].median():.2f} (최대 {sum(d['weight'] for d in dests)}) → {COMMUTE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
