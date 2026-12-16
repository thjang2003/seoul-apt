#!/usr/bin/env python3
"""3단계: 서울 25개 구 아파트 매매·전월세 실거래가 수집 (중단 후 이어받기 가능).

버전 이력
- v2 (2026-12-16): 기간을 종류별 "자료 첫 달 ~ 이번 달"로 (사용자 요청: 20년 자료로 점수 기준 백테스트).
  · 기본 기간: config/collect.yaml period.start (매매 2006-01, 전월세 2011-01)부터 이번 달까지. 매매 약 252개월 × 25개 구.
    하루 한도(API별 10,000회)를 넘으면 멈췄다가 다음 날 다시 실행하면 이어받는다.
  · --months-back을 주면 v1처럼 이번 달부터 거꾸로 그 개월 수만 받는다(자료 첫 달보다 앞 달은 빼고).
  · 받는 방식·저장 위치·이어받기·확정 규칙은 v1과 같다.
- v1 (2026-12-14): 최초 작성.
  · 구·월 단위로 받아 data/raw/{trade|rent}/{구코드}/{YYYYMM}.parquet 로 저장하고,
    완료 기록은 data/raw/_manifest.jsonl, 날짜별 호출 수는 data/raw/_calls.json 에 남긴다.
  · 다시 실행하면 확정된 달은 건너뛰고, 확정 전(월말 + 60일 이전)에 받은 달은 다시 받는다.
  · 일시 오류는 지수 백오프로 재시도하고, 인증 오류·일일 한도 초과 때는 해당 API만 멈춘다.
  · 기간 기본값 133개월(11년 + 이번 달): 10년 CAGR을 "최근 12개월 vs 10년 전 12개월"로 계산하기 위함.

사용 예
  python3 scripts/collect_trades_v2.py                          # 매매 2006-01~·전월세 2011-01~ 이번 달까지 전체
  python3 scripts/collect_trades_v2.py --kinds trade            # 매매만
  python3 scripts/collect_trades_v2.py --gu 강남구,11650 --months-back 12
  python3 scripts/collect_trades_v2.py --dry-run                # 받을 작업 수만 확인

종료 코드: 0 = 모두 완료, 2 = 실패·중단·남은 작업 있음(다시 실행하면 이어받음), 1 = 실행 불가(키 없음 등)
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.api_client import ApiError, RtmsClient  # noqa: E402
from data_pipeline.collect import month_range, plan_tasks, run_collection  # noqa: E402
from data_pipeline.collect import ym_add  # noqa: E402
from data_pipeline.raw_store import CallLedger, Manifest  # noqa: E402
from data_pipeline.settings import (  # noqa: E402
    RAW_DIR, get_service_key, load_config, now_kst, seoul_regions, setup_logging,
)

KIND_NAMES = {"trade": "매매", "rent": "전월세"}
log = logging.getLogger("collect")


def parse_args(cfg: dict) -> argparse.Namespace:
    req = cfg["request"]
    p = argparse.ArgumentParser(description="서울 아파트 매매·전월세 실거래가 수집 (이어받기 가능)")
    p.add_argument("--kinds", default="trade,rent", help="trade,rent 중 쉼표로 (기본: 둘 다)")
    p.add_argument("--gu", default="all", help="all 또는 구 이름/코드 쉼표 목록 (예: 강남구,11650)")
    p.add_argument("--months-back", type=int, default=None,
                   help="이번 달 포함 몇 개월 (기본: 종류별 자료 첫 달부터, config/collect.yaml period.start)")
    p.add_argument("--end", default=None, help="마지막 계약년월 YYYYMM (기본: 이번 달)")
    p.add_argument("--workers", type=int, default=req["workers"])
    p.add_argument("--delay", type=float, default=req["delay_sec"], help="워커별 호출 간 대기(초)")
    p.add_argument("--settle-days", type=int, default=cfg["refresh"]["settle_days"])
    p.add_argument("--max-calls", type=int, default=None, help="이번 실행의 API별 최대 호출 수")
    p.add_argument("--force", action="store_true", help="이미 받은 달도 모두 다시 받기")
    p.add_argument("--dry-run", action="store_true", help="받을 작업 수만 출력")
    p.add_argument("--verbose", action="store_true")
    return p.parse_args()


def kind_months(cfg: dict, kind: str, end_ym: str, months_back: int | None) -> list[str]:
    """종류별로 받을 달(최신 달이 앞). months_back이 없으면 자료 첫 달(period.start)부터 end_ym까지."""
    start = str(cfg["period"].get("start", {}).get(kind, "200601"))
    if months_back is None:
        n, ym = 0, end_ym
        while ym >= start:
            n += 1
            ym = ym_add(ym, -1)
        months_back = max(n, 1)
    return [m for m in month_range(end_ym, months_back) if m >= start]


def select_regions(spec: str) -> list[dict]:
    regions = seoul_regions()
    if spec == "all":
        return regions
    wanted = {s.strip() for s in spec.split(",") if s.strip()}
    picked = [r for r in regions if r["code"] in wanted or r["name"] in wanted]
    unknown = wanted - {r["code"] for r in picked} - {r["name"] for r in picked}
    if unknown:
        raise SystemExit(f"알 수 없는 구: {', '.join(sorted(unknown))}")
    return picked


def main() -> int:
    cfg = load_config("collect")
    args = parse_args(cfg)
    log_path = setup_logging("collect", args.verbose)
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    for k in kinds:
        if k not in cfg["apis"]:
            raise SystemExit(f"알 수 없는 종류: {k} (trade, rent 중 선택)")
    regions = select_regions(args.gu)
    end_ym = args.end or f"{now_kst():%Y%m}"
    months_of = {k: kind_months(cfg, k, end_ym, args.months_back) for k in kinds}

    tasks, skipped = [], 0
    entries0 = Manifest().load()
    for k in kinds:
        t_k, s_k = plan_tasks([k], regions, months_of[k], entries0, args.settle_days, args.force)
        tasks += t_k
        skipped += s_k
        ms = months_of[k]
        log.info(
            f"[{KIND_NAMES[k]}] 범위 {ms[-1]}~{ms[0]} ({len(ms)}개월) × {len(regions)}개 구"
            f" → 받을 작업 {len(t_k)}개, 이미 확정돼 건너뜀 {s_k}개"
        )
    if args.dry_run or not tasks:
        return 0

    key = get_service_key()
    if not key:
        log.error("DATA_GO_KR_SERVICE_KEY 환경변수가 없어 수집할 수 없습니다.")
        return 1
    req = cfg["request"]
    try:
        client = RtmsClient(
            key, {k: cfg["apis"][k]["url"] for k in kinds},
            timeout=req["timeout_sec"], max_retries=req["max_retries"],
            backoff_base=req["backoff_base_sec"], delay=args.delay,
        )
    except ApiError as exc:
        log.error(str(exc))
        return 1

    # 하루 한도: (API별 한도 - 여유분 - 오늘 이미 쓴 호출) 과 --max-calls 중 작은 값
    ledger = CallLedger()
    quota = cfg["quota"]
    budget = {}
    for k in kinds:
        remaining_today = quota["daily_limit_per_api"] - quota["reserve_calls"] - ledger.used_today(k)
        budget[k] = min(remaining_today, args.max_calls) if args.max_calls else remaining_today
        log.info(f"[{k}] 오늘 사용 {ledger.used_today(k)}회 → 이번 실행 최대 {budget[k]}회")

    # 백그라운드 실행을 종료(SIGTERM)할 때도 Ctrl+C처럼 진행 중인 달만 마무리하고 멈춘다
    def on_term(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)

    result = run_collection(
        tasks, client, workers=args.workers, num_of_rows=req["num_of_rows"], budget=budget,
    )

    entries = Manifest().load()
    remaining = [t for k in kinds for t in plan_tasks([k], regions, months_of[k], entries, args.settle_days, False)[0]]
    never = [t for t in remaining if (t.kind, t.lawd_cd, t.deal_ymd) not in entries]
    log.info("=" * 60)
    for k, st in result.stats.items():
        log.info(
            f"[{KIND_NAMES[k]}] 완료 {st.done}개 월 · {st.rows:,}건 · 실패 {st.failed} · 멈춰서 못 받은 작업 {st.skipped_after_stop}"
            f" · 호출 {client.calls[k]}회" + (f" · 멈춘 이유: {st.stop_reason}" if st.stop_reason else "")
        )
        if st.failed_tasks:
            log.info(f"[{KIND_NAMES[k]}] 실패한 월:구 (앞 20개): {', '.join(st.failed_tasks[:20])}")
    log.info(
        f"아직 못 받은 작업 {len(never)}개 (다시 실행하면 이어받음) · "
        f"확정 전이라 다음 실행 때 다시 받을 최근 달 {len(remaining) - len(never)}개"
    )
    log.info(f"원본 위치 {RAW_DIR} · 로그 {log_path}")
    if result.interrupted:
        log.warning("중단 요청으로 멈췄습니다.")
    return 0 if not never and not result.interrupted else 2


if __name__ == "__main__":
    sys.exit(main())
