#!/usr/bin/env python3
"""서울 학원·교습소 목록 받기 (나이스 교육정보 개방포털 학원교습소정보) — 학군 지표, CLAUDE.md 11-3.

버전 이력
- v1 (2026-12-16): 최초 작성. 서울특별시교육청(B10)의 학원·교습소를 1,000건씩 모두 받아
  data/raw/neis/academies_B10.jsonl.gz에 덮어쓴다(첫 줄은 받은 시각과 건수). 30번 안팎 호출, 1분 안팎.
  인증키는 환경 변수 NEIS_API_KEY로만 읽는다.

실행: python3 scripts/collect_academies_v1.py
"""
from __future__ import annotations

import gzip
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from data_pipeline.academies import NeisError, fetch_all, get_neis_key, normalize  # noqa: E402
from data_pipeline.settings import RAW_DIR, load_config, now_kst, setup_logging  # noqa: E402

log = logging.getLogger("academies")


def main() -> int:
    setup_logging("academies")
    cfg = load_config("geo")["academies"]
    key = get_neis_key()
    if not key:
        log.error("나이스 인증키가 없습니다. 환경 변수 NEIS_API_KEY를 설정하세요.")
        return 1
    try:
        rows = fetch_all(cfg["url"], cfg["service"], key, {"ATPT_OFCDC_SC_CODE": cfg["office_code"]},
                         page_size=int(cfg["page_size"]))
    except NeisError as exc:
        log.error(f"받지 못했습니다: {exc}")
        return 1
    out = RAW_DIR / cfg["raw"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        fh.write(json.dumps({"_meta": {"fetched_at": now_kst().isoformat(timespec="seconds"), "rows": len(rows),
                                       "office_code": cfg["office_code"]}}, ensure_ascii=False) + "\n")
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    df = normalize(rows)
    log.info(f"끝: {len(df):,}건 (학원 {int((df['kind'] == '학원').sum()):,}, 교습소 {int((df['kind'] == '교습소').sum()):,}) → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
