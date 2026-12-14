#!/usr/bin/env python3
"""4단계: 수집한 원본(data/raw) → 정제 → 지표 → 앱용 JSON(app/public/data/).

버전 이력
- v1 (2026-12-14): 최초 작성.
  · 데이터 기준일 = 매매 수집 기록(_manifest.jsonl)의 마지막 수집일(KST)
  · 계산 기준은 config/metrics.yaml, 부대비용 기준값은 config/costs.yaml 을 그대로 meta.json에 싣는다
  · 정제 결과를 data/clean/trades.parquet 로도 남긴다(분석용, 커밋하지 않음)

실행: python3 scripts/build_app_data_v1.py
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.export import export_all  # noqa: E402
from data_pipeline.metrics import compute_units, metric_config  # noqa: E402
from data_pipeline.normalize import load_rents, load_trades  # noqa: E402
from data_pipeline.raw_store import Manifest  # noqa: E402
from data_pipeline.settings import APP_DATA_DIR, DATA_DIR, setup_logging  # noqa: E402

log = logging.getLogger("build")


def main() -> int:
    setup_logging("build")
    entries = Manifest().load()
    trade_entries = [e for (kind, _, _), e in entries.items() if kind == "trade"]
    if not trade_entries:
        log.error("매매 원본이 없습니다. 먼저 scripts/collect_trades_v1.py 를 실행하세요.")
        return 1
    as_of = max(pd.Timestamp(e["fetched_at"]) for e in trade_entries).tz_localize(None).normalize()
    months = sorted(e["deal_ymd"] for e in trade_entries)
    data_range = (f"{months[0][:4]}-{months[0][4:]}", f"{months[-1][:4]}-{months[-1][4:]}")

    t0 = time.time()
    trades = load_trades()
    rents = load_rents()
    log.info(f"정제: 매매 {len(trades):,}건, 전월세 {len(rents):,}건 ({time.time() - t0:.0f}초)")
    clean_dir = DATA_DIR / "clean"
    clean_dir.mkdir(parents=True, exist_ok=True)
    trades.to_parquet(clean_dir / "trades.parquet")
    if not rents.empty:
        rents.to_parquet(clean_dir / "rents.parquet")

    t0 = time.time()
    cfg = metric_config()
    res = compute_units(trades, None if rents.empty else rents, as_of, cfg)
    units = res["units"]
    log.info(
        f"지표: 단위(단지×면적) {len(units):,}개 · 단지 {units['apt_id'].nunique():,}곳 · "
        f"표본 적음 {int(units['low_sample'].sum()):,} · 5년 상승률 계산 가능 {int(units['cagr_y5'].notna().sum()):,} · "
        f"10년 {int(units['cagr_y10'].notna().sum()):,} ({time.time() - t0:.0f}초)"
    )
    sizes = export_all(res, cfg, data_range, rent_available=not rents.empty)
    total = sum(sizes.values())
    biggest = sorted(sizes.items(), key=lambda kv: -kv[1])[:3]
    log.info(
        f"내보내기: {len(sizes)}개 파일, 합계 {total / 1e6:.1f}MB → {APP_DATA_DIR} · 큰 파일: "
        + ", ".join(f"{k} {v / 1e6:.2f}MB" for k, v in biggest)
    )
    log.info(f"데이터 기준일 {as_of.date()} · 계약월 범위 {data_range[0]}~{data_range[1]} · 기준: {json.dumps(cfg['filters'], ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
