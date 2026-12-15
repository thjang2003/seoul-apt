#!/usr/bin/env python3
"""2차 기획 2단계 준비: 위치 기준 자료(지하철역 좌표, 표고, 학교 위치) 원본 내려받기.

버전 이력
- v1 (2026-12-15): 최초 작성.
  · 지하철역: 철도데이터포털 표준데이터(전 노선 XLSX), 서울교통공사 1~8호선·9호선 2~3단계 좌표(CSV, 공공데이터포털 파일)
  · 표고: Copernicus DEM GLO-30 서울 타일 2개(약 80MB, AWS 공개 저장소)
  · 학교 위치: 전국초중등학교위치표준데이터 오픈API(인증키 필요, 1,000건씩 약 13회 호출)
  · 원본은 data/raw/geo/ 에 저장하고(커밋하지 않음), 출처·받은 시각·크기·sha256을 data/raw/geo/manifest.json 에 적는다.
  · 이미 받은 파일은 건너뛴다(--refresh 로 다시 받기). 호출 수는 data/raw/_calls.json 에 센다(학교 API).

사용 예
  python3 scripts/collect_geo_v1.py                    # 셋 다 (없는 것만)
  python3 scripts/collect_geo_v1.py --only stations dem
  python3 scripts/collect_geo_v1.py --only schools --refresh

종료 코드: 0 = 모두 받음, 2 = 일부 실패(다시 실행하면 남은 것만 받음), 1 = 실행 불가(키 없음 등)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.api_client import ApiAuthError, ApiError, JsonApiClient  # noqa: E402
from data_pipeline.geo_fetch import (  # noqa: E402
    GEO_RAW, download, download_data_go_kr_file, fetch_school_pages, record,
)
from data_pipeline.raw_store import CallLedger  # noqa: E402
from data_pipeline.settings import get_service_key, load_config, mask_secret, now_kst, setup_logging  # noqa: E402

log = logging.getLogger("collect_geo")
PARTS = ("stations", "dem", "schools")


def collect_stations(cfg: dict, refresh: bool) -> int:
    src = cfg["stations"]["sources"]
    out = GEO_RAW / "stations"
    fails = 0
    for key, s in src.items():
        dest = out / s["file"]
        if dest.exists() and not refresh:
            log.info(f"지하철역 {key}: 이미 있음 ({dest.name}), 건너뜀")
            continue
        try:
            if "url" in s:
                download(s["url"], dest)
                record(f"stations/{s['file']}", s["url"], dest, {"title": s["title"]})
            else:
                info = download_data_go_kr_file(s["data_go_kr_id"], s["detail_pk"], dest)
                record(f"stations/{s['file']}", f"data.go.kr {s['data_go_kr_id']}", dest,
                       {"title": s["title"], "file_name": info.get("name"), "portal_updated": info.get("updated")})
            log.info(f"지하철역 {key}: {dest.name} {dest.stat().st_size:,} bytes")
        except Exception as exc:  # 한 자료가 실패해도 나머지는 받는다
            fails += 1
            log.error(f"지하철역 {key} 내려받기 실패: {exc}")
    return fails


def collect_dem(cfg: dict, refresh: bool) -> int:
    out = GEO_RAW / "dem"
    fails = 0
    for url in cfg["dem"]["tiles"]:
        dest = out / url.rsplit("/", 1)[-1]
        if dest.exists() and not refresh:
            log.info(f"표고 타일: 이미 있음 ({dest.name}), 건너뜀")
            continue
        try:
            download(url, dest, timeout=600)
            record(f"dem/{dest.name}", url, dest, {"title": cfg["dem"]["title"]})
            log.info(f"표고 타일: {dest.name} {dest.stat().st_size:,} bytes")
        except Exception as exc:
            fails += 1
            log.error(f"표고 타일 내려받기 실패 ({dest.name}): {exc}")
    return fails


def collect_schools(cfg: dict, refresh: bool) -> int:
    sc = cfg["schools"]
    dest = GEO_RAW / "schools" / "schools.jsonl"
    if dest.exists() and not refresh:
        log.info("학교 위치: 이미 있음, 건너뜀")
        return 0
    key = get_service_key()
    if not key:
        log.error("인증키가 없습니다. 환경변수 DATA_GO_KR_SERVICE_KEY를 설정하세요 (학교 위치만 건너뜀).")
        return 1
    ledger = CallLedger()
    used = ledger.used_today(sc["quota_kind"])
    need = 20  # 전국 약 1만 2천 건 ÷ 1,000건 + 여유
    if used + need > sc["daily_limit"]:
        log.error(f"학교 위치 API 오늘 호출 {used}회: 하루 한도({sc['daily_limit']}회)에 가까워 내일 다시 실행하세요.")
        return 1
    client = JsonApiClient(service_key=key, urls={"school": sc["url"]}, timeout=60, delay=0.2)
    try:
        rows, total, _ = fetch_school_pages(client, "school", sc["num_of_rows"])
    except ApiAuthError as exc:
        log.error(f"학교 위치: 인증 오류 — 활용신청 승인 여부를 확인하세요 ({exc})")
        return 1
    except ApiError as exc:
        log.error(f"학교 위치 내려받기 실패: {exc}")
        return 1
    finally:
        ledger.add(sc["quota_kind"], int(client.calls.get("school", 0)))
    if total and len(rows) < total:
        log.error(f"학교 위치: {len(rows)}건만 받음 (전체 {total}건). 저장하지 않습니다.")
        return 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    with tmp.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(dest)
    record("schools/schools.jsonl", f"data.go.kr {sc['data_go_kr_id']} (오픈API)", dest,
           {"title": sc["title"], "rows": len(rows), "total_count": total})
    log.info(f"학교 위치: {len(rows):,}건 저장 (호출 {client.calls.get('school', 0)}회)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="위치 기준 자료 원본 내려받기 (지하철역, 표고, 학교)")
    ap.add_argument("--only", nargs="+", choices=PARTS, default=list(PARTS))
    ap.add_argument("--refresh", action="store_true", help="이미 받은 파일도 다시 받는다")
    args = ap.parse_args()
    setup_logging("collect_geo")
    cfg = load_config("geo")
    log.info(f"시작 {now_kst():%Y-%m-%d %H:%M} · 대상 {', '.join(args.only)}")
    fails = 0
    if "stations" in args.only:
        fails += collect_stations(cfg, args.refresh)
    if "dem" in args.only:
        fails += collect_dem(cfg, args.refresh)
    if "schools" in args.only:
        fails += collect_schools(cfg, args.refresh)
    log.info(mask_secret("끝: " + ("모두 받음" if not fails else f"실패 {fails}건 (다시 실행하면 남은 것만 받음)")))
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
