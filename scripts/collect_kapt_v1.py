#!/usr/bin/env python3
"""2차 기획 2단계: 서울 공동주택 단지 정보(K-apt) 수집 — 세대수·동수·사용승인일·주차 등 (중단 후 이어받기 가능).

버전 이력
- v1 (2026-12-15): 최초 작성.
  · 25개 구의 단지 목록(구마다 1~2회 호출)을 받은 뒤, 단지마다 기본 정보와 상세 정보를 1회씩 받는다(약 3천 단지 × 2회).
  · 원본은 data/raw/kapt/{list,basic,detail}.jsonl 에 덧붙여 저장하고(커밋하지 않음),
    호출 수는 data/raw/_calls.json 에 서비스별(kapt_list, kapt_info)로 센다.
  · 받은 지 90일(config/kapt.yaml refresh.max_age_days)이 안 된 구·단지는 건너뛴다.
  · 기본·상세 정보는 한 서비스라 하루 한도(개발계정 10,000회)를 함께 센다(보수적).

사용 예
  python3 scripts/collect_kapt_v1.py                     # 25개 구 전체
  python3 scripts/collect_kapt_v1.py --gu 성북구 --kinds basic
  python3 scripts/collect_kapt_v1.py --dry-run           # 받을 작업 수만 확인 (목록은 받음)

종료 코드: 0 = 모두 완료, 2 = 실패·중단·남은 작업 있음(다시 실행하면 이어받음), 1 = 실행 불가(키 없음 등)
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.api_client import ApiAuthError, ApiError, ApiQuotaError, JsonApiClient  # noqa: E402
from data_pipeline.kapt import (  # noqa: E402
    INFO_KINDS, KaptStore, build_kapt_table, fetch_list, is_fresh, plan_info_tasks, run_info_collection,
)
from data_pipeline.raw_store import CallLedger  # noqa: E402
from data_pipeline.settings import get_service_key, load_config, now_kst, seoul_regions, setup_logging  # noqa: E402

log = logging.getLogger("collect_kapt")


def parse_args(cfg: dict) -> argparse.Namespace:
    req = cfg["request"]
    p = argparse.ArgumentParser(description="서울 공동주택 단지 정보(K-apt) 수집 (이어받기 가능)")
    p.add_argument("--gu", default="all", help="all 또는 구 이름/코드 쉼표 목록 (예: 성북구,11290)")
    p.add_argument("--kinds", default=",".join(INFO_KINDS), help="basic,detail 중 쉼표로 (기본: 둘 다)")
    p.add_argument("--workers", type=int, default=req["workers"])
    p.add_argument("--delay", type=float, default=req["delay_sec"], help="워커별 호출 간 대기(초)")
    p.add_argument("--max-age-days", type=int, default=cfg["refresh"]["max_age_days"])
    p.add_argument("--max-calls", type=int, default=None, help="이번 실행의 서비스별 최대 호출 수")
    p.add_argument("--force", action="store_true", help="최근에 받은 것도 다시 받기")
    p.add_argument("--dry-run", action="store_true", help="목록만 받고 받을 작업 수를 출력")
    p.add_argument("--verbose", action="store_true")
    return p.parse_args()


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
    cfg = load_config("kapt")
    args = parse_args(cfg)
    log_path = setup_logging("collect_kapt", args.verbose)
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    for k in kinds:
        if k not in INFO_KINDS:
            raise SystemExit(f"알 수 없는 종류: {k} (basic, detail 중 선택)")
    regions = select_regions(args.gu)

    key = get_service_key()
    if not key:
        log.error("DATA_GO_KR_SERVICE_KEY 환경변수가 없어 수집할 수 없습니다.")
        return 1
    req, quota = cfg["request"], cfg["quota"]
    service_of = quota["services"]
    try:
        client = JsonApiClient(
            key, {k: v["url"] for k, v in cfg["apis"].items()},
            timeout=req["timeout_sec"], max_retries=req["max_retries"],
            backoff_base=req["backoff_base_sec"], delay=args.delay,
        )
    except ApiError as exc:
        log.error(str(exc))
        return 1

    store = KaptStore()
    ledger = CallLedger()

    def remaining_today(service: str) -> int:
        left = quota["daily_limit_per_service"] - quota["reserve_calls"] - ledger.used_today(service)
        return min(left, args.max_calls) if args.max_calls else left

    def on_term(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)

    # 1) 구별 단지 목록 (구마다 1~2회)
    lists = store.load("list")
    list_failed = []
    for region in regions:
        sgg = region["code"]
        if not args.force and is_fresh(lists.get(sgg), args.max_age_days):
            continue
        if remaining_today(service_of["list"]) <= 0:
            log.error("단지 목록 서비스의 오늘 호출 한도에 닿아 멈춥니다.")
            return 2
        before = client.calls["list"]
        try:
            items, total = fetch_list(client, sgg, req["list_num_of_rows"])
        except (ApiAuthError, ApiQuotaError) as exc:
            ledger.add(service_of["list"], client.calls["list"] - before)
            log.error(f"[list] 멈춤: {exc}")
            return 1 if isinstance(exc, ApiAuthError) else 2
        except ApiError as exc:
            ledger.add(service_of["list"], client.calls["list"] - before)
            log.error(f"[list {region['name']}] 실패: {exc}")
            list_failed.append(region["name"])
            continue
        ledger.add(service_of["list"], client.calls["list"] - before)
        entry = {"sgg": sgg, "gu": region["name"], "fetched_at": now_kst().isoformat(timespec="seconds"),
                 "total": total, "items": items}
        store.append("list", entry)
        lists[sgg] = entry
        log.info(f"[목록] {region['name']}({sgg}) {total}개 단지")

    codes: list[str] = []
    seen: set[str] = set()
    for region in regions:
        for it in (lists.get(region["code"]) or {}).get("items") or []:
            code = it.get("kaptCode")
            if code and code not in seen:
                seen.add(code)
                codes.append(code)
    entries = {k: store.load(k) for k in kinds}
    tasks, skipped = plan_info_tasks(codes, kinds, entries, args.max_age_days, args.force)
    log.info(f"{len(regions)}개 구 · {len(codes)}개 단지 × {'/'.join(kinds)} → 받을 작업 {len(tasks)}개, 최근에 받아 건너뜀 {skipped}개")
    if args.dry_run:
        return 0

    # 2) 단지별 기본·상세 정보
    budget = {}
    for service in sorted({service_of[k] for k in kinds}):
        budget[service] = remaining_today(service)
        log.info(f"[{service}] 오늘 사용 {ledger.used_today(service)}회 → 이번 실행 최대 {budget[service]}회")
    stats, interrupted = run_info_collection(
        tasks, client, store, ledger, {k: service_of[k] for k in kinds}, workers=args.workers, budget=budget,
    )

    log.info("=" * 60)
    for k, st in stats.items():
        log.info(
            f"[{k}] 완료 {st.done} (정보 없음 {st.empty}) · 실패 {st.failed} · 멈춰서 못 받은 작업 {st.skipped_after_stop}"
            f" · 호출 {client.calls[k]}회" + (f" · 멈춘 이유: {st.stop_reason}" if st.stop_reason else "")
        )
        if st.failed_codes:
            log.info(f"[{k}] 실패한 단지 (앞 20개): {', '.join(st.failed_codes[:20])}")
    table = build_kapt_table(store, [r["code"] for r in regions])
    if not table.empty:
        hh = table["households"]
        log.info(
            f"정리된 단지 {len(table)}개 · 세대수 있음 {int(hh.notna().sum())} · 세대수 합계 {int(hh.sum()):,} · "
            f"상세 정보(지하철 도보 구간) 있음 {int(table['subway_walk'].notna().sum())}"
        )
    log.info(f"원본 위치 {store.dir} · 로그 {log_path}")
    left, _ = plan_info_tasks(codes, kinds, {k: store.load(k) for k in kinds}, args.max_age_days, False)
    if left:
        log.info(f"아직 못 받은 작업 {len(left)}개 (다시 실행하면 이어받음)")
    if interrupted:
        log.warning("중단 요청으로 멈췄습니다.")
    return 0 if not left and not list_failed and not interrupted else 2


if __name__ == "__main__":
    sys.exit(main())
