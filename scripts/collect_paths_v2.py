#!/usr/bin/env python3
"""역 → 업무지구 지하철 경로 수집 (서울교통공사_최단경로이동정보, 공공데이터포털 15143842) — CLAUDE.md 11-11.

버전 이력
- v2 (2026-12-16): v1에서 고친 것
  · 요청 변수를 새 이름(dptreStn·arvlStn·stationValueType)만 보낸다(옛 이름과 섞으면 오류 22, data_pipeline/subway_path.py).
  · 같은 쌍에서 서버 오류(코드 99)가 되풀이되면 그 쌍만 건너뛰고 계속한다(저장하지 않아 다음 실행 때 다시 묻는다).
  · 서버 오류가 config/subway.yaml max_errors_in_row(3)쌍 연달아 나면 멈춘다. 시작할 때 시청→강남을 한 번 물어
    서버가 응답하지 않으면 바로 멈춘다(v1은 2026-12-16 약 250쌍 뒤 모든 요청이 오류 99가 되자 쌍마다 1분씩 다시 물었다).
  · 호출 사이 대기 0.3초, 다시 묻기 3회(config/subway.yaml).
- v1 (2026-12-15): 최초 작성.
  · 도착역(업무지구: 강남·여의도·종각·광화문·판교, config/subway.yaml)의 API 이름을 먼저 맞추고,
    data/ref/stations.csv의 역 이름마다 각 도착역까지 최소 시간 경로를 받는다(약 400개 역 × 5 ≈ 2,000회).
  · 역 이름을 API가 모르면 다른 표기(이름+"역", 전체 이름, 괄호를 뗀 전체 이름)로 다시 묻고,
    맞춘 이름을 data/raw/paths/names.json에 적는다. 끝내 못 맞춘 역은 config/subway.yaml name_overrides에 적는다.
  · 원본 응답은 data/raw/paths/paths.jsonl (커밋하지 않음). 중단 후 다시 실행하면 받은 쌍은 건너뛴다.
  · 하루 호출 한도(개발계정 10,000회)는 data/raw/_calls.json 장부로 센다.

실행: python3 scripts/collect_paths_v2.py [--limit N]   (인증키 DATA_GO_KR_SERVICE_KEY, 활용신청 필요)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from data_pipeline.api_client import ApiAuthError, ApiQuotaError, ApiTransientError  # noqa: E402
from data_pipeline.raw_store import CallLedger  # noqa: E402
from data_pipeline.settings import DATA_DIR, get_service_key, load_config, setup_logging  # noqa: E402
from data_pipeline.subway_path import (Budget, PathStore, get_pair, make_client, name_candidates,  # noqa: E402
                                      request_params, resolve_name)

log = logging.getLogger("paths")
STATIONS = DATA_DIR / "ref" / "stations.csv"
PROBE_ORIGINS = ["시청", "서울역", "종로3가"]   # 도착역 이름을 맞출 때 쓰는 출발역 (API가 아는 역)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--limit", type=int, default=0, help="출발역 수 제한 (시험용, 0이면 전체)")
    args = ap.parse_args()
    setup_logging("paths")
    cfg = load_config("subway")
    acfg = cfg["api"]
    key = get_service_key()
    if not key:
        log.error("인증키가 없습니다. 환경변수 DATA_GO_KR_SERVICE_KEY를 설정하세요.")
        return 1
    client = make_client(key, acfg)
    store = PathStore()
    done = store.load()
    ledger = CallLedger()
    budget = Budget(ledger, acfg["kind"], acfg["daily_limit"], acfg["reserve"], acfg.get("max_errors_in_row", 3))
    log.info(f"받아 둔 쌍 {len(done):,}개 · 오늘 남은 호출 {budget.left:,}회")
    # 서버가 응답하는지 먼저 한 번 본다 (저장하지 않음)
    try:
        client.get("path", request_params(PROBE_ORIGINS[0], "강남", acfg), tag="[응답 확인]")
    except ApiTransientError as exc:
        budget.take(client)
        log.warning(f"경로 API가 지금 응답하지 않습니다: {exc} — 나중에 다시 실행하세요.")
        return 2
    except ApiAuthError as exc:
        log.error(f"인증 오류: {exc} — 공공데이터포털에서 최단경로이동정보(15143842) 활용신청과 승인 여부를 확인하세요.")
        return 1
    budget.take(client)
    t0 = time.time()
    overrides = cfg.get("name_overrides") or {}

    try:
        # 1) 도착역 이름 맞추기
        dest_names: dict[str, str] = {}
        for d in cfg["destinations"]:
            for st in d["stations"]:
                found = None
                for probe in PROBE_ORIGINS:
                    found, stopped = resolve_name(client, store, done, budget, name_candidates(st, None, overrides.get(st)),
                                                  probe, acfg, as_origin=False)
                    if found or stopped:
                        break
                if not found:
                    log.error(f"도착역 '{st}'의 API 이름을 찾지 못했습니다. config/subway.yaml name_overrides에 적어 주세요.")
                    return 1
                dest_names[st] = found
        log.info(f"도착역: {dest_names}")
        dest_list = list(dict.fromkeys(dest_names.values()))

        # 2) 출발역 이름 맞추기와 경로 받기
        s = pd.read_csv(STATIONS, dtype=str)
        s = s[s["status"] != "excluded"]
        origins = s.drop_duplicates("name")[["name", "full_name"]].itertuples(index=False)
        origins = list(origins)[: args.limit or None]
        names: dict[str, str | None] = {}
        stopped = False
        for i, (name, full) in enumerate(origins, 1):
            cands = name_candidates(name, full, overrides.get(name))
            api_name = None
            for probe in dest_list:
                if probe in cands:
                    continue
                api_name, stopped = resolve_name(client, store, done, budget, cands, probe, acfg, as_origin=True)
                break
            if stopped:
                break
            if api_name is None and any(c in dest_list for c in cands):
                api_name = next(c for c in cands if c in dest_list)   # 출발역이 곧 도착역(강남 등)
            names[name] = api_name
            if api_name is None:
                log.warning(f"'{name}'({full})의 API 이름을 찾지 못했습니다")
                continue
            for dst in dest_list:
                if dst == api_name:
                    continue
                if get_pair(client, store, done, budget, api_name, dst, acfg) is None:
                    stopped = True
                    break
            if stopped:
                break
            if i % 50 == 0:
                log.info(f"  {i}/{len(origins)}역 · 오늘 남은 호출 {budget.left:,}회 ({time.time() - t0:.0f}초)")
    except ApiAuthError as exc:
        log.error(f"인증 오류: {exc} — 공공데이터포털에서 최단경로이동정보(15143842) 활용신청과 승인 여부를 확인하세요.")
        return 1
    except ApiQuotaError as exc:
        log.warning(f"하루 호출 한도: {exc} — 내일 다시 실행하면 이어서 받습니다.")
        stopped = True
    finally:
        budget.take(client)
    if budget.halted:
        log.warning(budget.halted)

    names_path = store.path.parent / "names.json"
    old = json.loads(names_path.read_text(encoding="utf-8")) if names_path.exists() else {}
    old.update(names)
    names_path.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
    missing = sorted(k for k, v in old.items() if v is None)
    ok = sum(1 for e in done.values() if e.get("status") == "ok")
    log.info(f"끝: 받은 쌍 {ok:,}개(모름 {len(done) - ok:,}) · 이름 맞춤 {len(old) - len(missing)}/{len(old)}역"
             f"{' · 못 맞춤: ' + ', '.join(missing[:20]) if missing else ''} · {time.time() - t0:.0f}초"
             f"{' · 멈춤, 다시 실행하면 이어서' if stopped else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
