#!/usr/bin/env python3
"""학군 지표 표 만들기: 가까운 공립 초등학교까지 거리와 단지 둘레 학원·교습소 수 — 2차 기획 2단계.

버전 이력
- v1 (2026-12-16): 최초 작성.
  · 단지 좌표(data/ref/complex_coords.csv)마다 가장 가까운 공립 초등학교(data/ref/schools.csv)까지 직선거리와
    800m 안 공립 초등학교 수를 구한다.
  · 휴대폰으로 받은 학원 건물 좌표(data/raw/neis/academy_coords_phone.csv, 안내 아티팩트 저장소에서 내려받음)가 있으면
    나이스 학원 목록(data/raw/neis/academies_B10.jsonl.gz)의 건물별 학원 수와 합쳐 data/ref/academy_buildings.csv를
    만들고, 단지에서 직선 1km(config/geo.yaml school_zone.academy_radius_m) 안 학원·교습소 수를 센다.
  · 결과: data/ref/complex_school.csv (커밋), data/ref/meta.json 의 school 항목. 방법은 docs/school_zone.md

실행: python3 scripts/build_school_zone_v1.py   (몇 초)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from data_pipeline.academies import building_table, load_raw  # noqa: E402
from data_pipeline.settings import RAW_DIR, load_config, now_kst  # noqa: E402
from data_pipeline.school_zone import (ACADEMY_BUILDINGS, REF_DIR, SCHOOL_ZONE, build_school_zone,  # noqa: E402
                                       load_academy_buildings, load_elementary)

PHONE = RAW_DIR / "neis" / "academy_coords_phone.csv"


def merge_academy_buildings() -> dict | None:
    """휴대폰 결과 + 건물별 학원 수 → data/ref/academy_buildings.csv. 휴대폰 결과가 없으면 None(있던 파일을 그대로 씀)."""
    if not PHONE.exists():
        return None
    meta, rows = load_raw()
    b = building_table(rows)
    ph = pd.read_csv(PHONE, dtype={"bid": str}).drop_duplicates("bid", keep="last")
    out = b.merge(ph[["bid", "status", "method", "lon", "lat"]], on="bid", how="left")
    out["status"] = out["status"].fillna("missing")
    out.to_csv(ACADEMY_BUILDINGS, index=False)
    ok = out["status"] == "ok"
    return {"academies_fetched_at": meta.get("fetched_at"), "buildings": int(len(out)), "buildings_found": int(ok.sum()),
            "academies": int(out["n"].sum()), "academies_found": int(out.loc[ok, "n"].sum())}


def main() -> int:
    cfg = load_config("geo")["school_zone"]
    coords = pd.read_csv(REF_DIR / "complex_coords.csv", dtype={"id": str, "pnu": str})
    elem = load_elementary(found_types=tuple(cfg["elementary_found_types"]))
    aca_stats = merge_academy_buildings()
    aca = load_academy_buildings()
    sz = build_school_zone(coords, elem, aca, float(cfg["academy_radius_m"]))
    sz.to_csv(SCHOOL_ZONE, index=False)

    meta_path = REF_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    old = meta.get("school", {})
    meta["school"] = {
        "built_at": now_kst().isoformat(timespec="seconds"),
        "complexes": int(len(sz)),
        "elementary": int(len(elem)),
        "elementary_source": "전국초중등학교위치표준데이터 (교육부, 공공데이터포털 15021148), 공립 초등학교",
        "el_m_median": int(sz["el_m"].median()),
        "academy_radius_m": int(cfg["academy_radius_m"]),
        "academy_source": "학원교습소정보 (나이스 교육정보 개방포털), 입시·보습·어학(성인 과정 제외) 학원·교습소",
        **({k: old[k] for k in old if k.startswith("academ") or k.startswith("buildings")} if aca_stats is None else aca_stats),
    }
    if aca is not None:
        meta["school"]["ac_n_median"] = int(sz["ac_n"].median())
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"단지 {len(sz):,}곳 · 공립 초등학교 {len(elem)}곳 · 가까운 초등학교까지 직선거리 중위 {sz['el_m'].median():.0f}m"
          f" (400m 안 {(sz['el_m'] <= 400).mean():.1%}, 800m 안 {(sz['el_m'] <= 800).mean():.1%})")
    if aca is None:
        print("학원 건물 좌표가 아직 없어 학원 수는 비워 둡니다(휴대폰 결과를 data/raw/neis/academy_coords_phone.csv에 두고 다시 실행).")
    else:
        print(f"학원 건물 {len(aca):,}곳 · 단지 {cfg['academy_radius_m']}m 안 학원·교습소 수 중위 {sz['ac_n'].median():.0f}")
    print(f"→ {SCHOOL_ZONE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
