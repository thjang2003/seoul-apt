#!/usr/bin/env python3
"""나홀로 아파트 판정 표 만들기 (v0.19, 2026-12-17 사용자 요청 "나홀로아파트를 빼는 옵션 … 기준을 정해보고 알려주세요").

버전 이력
- v1 (2026-12-17): 최초 작성.
  · 동 수 = 공동주택 단지 정보(K-apt) 동수와 실거래 매매 신고의 동 이름(2023년~) 종류 수 중 큰 값. 실거래가 동마다 나눈
    단지(이름 괄호의 동 번호)는 묶어 더한다. 주변(직선 300m) 동 2개 이상 아파트 단지 수와 용도지역(자료가 있을 때)으로
    나홀로 여부를 정한다(data_pipeline/solo.py, config/solo.yaml).
  · 용도지역은 data/ref/complex_zone.csv(id, zone)가 있을 때만 쓴다. 없으면 상업지역 판정 없이 만든다.
  · 결과: data/ref/complex_solo.csv (커밋), data/ref/meta.json 의 solo 항목. 방법은 docs/solo.md

먼저 매매 원본(scripts/collect_trades_v2.py)과 단지 정보 원본(scripts/collect_kapt_v1.py), 단지 좌표(data/ref/complex_coords.csv)가 있어야 한다.
실행: python3 scripts/build_solo_v1.py   (실거래 원본을 읽느라 1~2분)
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from data_pipeline.kapt_match import load_complexes  # noqa: E402
from data_pipeline.location import REF_DIR  # noqa: E402
from data_pipeline.normalize import load_trades  # noqa: E402
from data_pipeline.raw_store import Manifest  # noqa: E402
from data_pipeline.settings import now_kst, setup_logging  # noqa: E402
from data_pipeline.solo import SOLO, load_coords, solo_config, solo_table, summary, trade_dongs  # noqa: E402

log = logging.getLogger("solo")
ZONE = REF_DIR / "complex_zone.csv"


def main() -> int:
    setup_logging("solo")
    cfg = solo_config()
    entries = Manifest().load()
    trade_entries = [e for (kind, _, _), e in entries.items() if kind == "trade"]
    if not trade_entries:
        log.error("매매 원본이 없습니다. 먼저 scripts/collect_trades_v2.py 를 실행하세요.")
        return 1
    as_of = max(pd.Timestamp(e["fetched_at"]) for e in trade_entries).tz_localize(None).normalize()

    t0 = time.time()
    trades = load_trades()
    log.info(f"매매 {len(trades):,}건 ({time.time() - t0:.0f}초)")
    complexes, _ = load_complexes(trades, as_of)
    kapt = (complexes[["apt_id", "kapt_code", "dong_cnt"]] if complexes is not None and not complexes.empty
            else pd.DataFrame(columns=["apt_id", "kapt_code", "dong_cnt"]))
    names = trades.sort_values("deal_date").groupby("apt_id")["apt_name"].last()
    td = trade_dongs(trades, cfg["dong"]["trade_since"])

    zones, zone_meta = None, None
    if ZONE.exists():
        z = pd.read_csv(ZONE, dtype={"id": str})
        zones = z.set_index("id")["zone"]
        ref = json.loads((REF_DIR / "meta.json").read_text(encoding="utf-8")).get("zone") if (REF_DIR / "meta.json").exists() else None
        zone_meta = {"source": (ref or {}).get("source") or "용도지역", "date": (ref or {}).get("date")}
        log.info(f"용도지역: {zones.notna().sum():,}곳")
    else:
        log.info("용도지역 자료(data/ref/complex_zone.csv)가 없어 상업지역 판정 없이 만듭니다.")

    tab = solo_table(load_coords(), names, kapt, td, cfg, zones)
    tab["dn"] = tab["dn"].round().astype("Int64")
    tab["so"] = tab["so"].astype("Int64")
    tab.to_csv(SOLO, index=False)
    s = summary(tab)
    log.info(f"단지 {s['complexes']:,}곳: 1개 동 {s['one']:,}곳, 나홀로 {s['solo']:,}곳 "
             f"(주변 아파트 단지 없음 {s['alone']:,}, 상업지역 {s['commercial']:,}) · 동 수 출처 {s['by_source']}")

    meta_path = REF_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta["solo"] = {
        "built_at": now_kst().isoformat(timespec="seconds"),
        "as_of": str(as_of.date()),
        "radius_m": cfg["radius_m"],
        "multi_dong": cfg["multi_dong"],
        "trade_since": cfg["dong"]["trade_since"],
        "zone": zone_meta,
        "counts": s,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    log.info(f"저장: {SOLO.relative_to(REF_DIR.parent.parent)}, data/ref/meta.json(solo)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
