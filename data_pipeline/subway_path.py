"""역 사이 지하철 경로·시간 수집 (서울교통공사_최단경로이동정보, 공공데이터포털 15143842) — CLAUDE.md 11-11.

- 출발역·도착역 이름과 검색 일시를 넣으면 최소 시간 경로를 준다. schInclYn=N이면 열차 시간표 없이 경로만 준다.
- 응답 body: paths(구간 배열: 출발·도착 역의 이름·호선·역코드, 구간 거리(m), 소요시간(초), 환승 여부 …),
  totalReqHr(초), totalDstc(m), trsitNmtm(환승 횟수), trfstnNms(환승역), totalCardCrg(운임, 원).
- 원본 응답은 data/raw/paths/paths.jsonl에 출발역·도착역 한 쌍마다 한 줄로 쌓는다. 이미 받은 쌍은 건너뛴다(재개 가능).
  역 이름을 API가 모르면(오류 10) 그 결과도 적어 두고 다른 표기로 다시 묻는다.
- 인증키는 settings.get_service_key()로만 읽고 로그·파일에 남기지 않는다.
- 설정은 config/subway.yaml, 설명은 docs/commute.md.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from .api_client import ApiRequestError, ApiTransientError, JsonApiClient
from .raw_store import CallLedger, append_jsonl, read_jsonl
from .settings import RAW_DIR, now_kst

log = logging.getLogger(__name__)

UNKNOWN_NAME_CODE = 10   # 이 API의 "출발역명 또는 도착역명이 존재하지 않습니다"


def is_unknown_name(exc: ApiRequestError) -> bool:
    """역 이름을 모른다는 오류인가. 공공데이터포털 게이트웨이의 코드 10(요청 파라미터 오류)과는 메시지로 가른다."""
    try:
        code = int(str(exc.code).strip())
    except ValueError:
        return False
    return code == UNKNOWN_NAME_CODE and "역" in str(exc)


# ---------------------------------------------------------------- 저장소

@dataclass
class PathStore:
    root: Path = RAW_DIR

    @property
    def path(self) -> Path:
        return self.root / "paths" / "paths.jsonl"

    def load(self) -> dict[tuple[str, str], dict]:
        """(출발역 이름, 도착역 이름) → 마지막 기록. 경로가 빈 기록('empty', 경로가 빈 옛 'ok')은 읽지 않아 다시 묻는다.

        2026-12-16 20~21시 장애 때 '동대문역사문화공원→종각'처럼 경로가 있는 쌍도 오류 없이 빈 경로가 와서 210쌍이
        'empty'로 저장됐다. 받은 것으로 읽으면 장애가 끝나도 그 역들을 다시 묻지 않는다.
        """
        out = {}
        for e in read_jsonl(self.path):
            if e.get("o") and e.get("d"):
                if e.get("status") == "empty" or (e.get("status") == "ok" and not has_route(e.get("body"))):
                    out.pop((e["o"], e["d"]), None)
                    continue
                out[(e["o"], e["d"])] = e
        return out

    def append(self, entry: dict) -> None:
        append_jsonl(self.path, entry)


# ---------------------------------------------------------------- 요청과 응답

def request_params(origin: str, dest: str, acfg: dict) -> dict:
    """요청 변수. 새 이름(dptreStn·arvlStn + stationValueType=name)만 보낸다.

    2026-12-16 확인: 옛 이름(dptreStnNm·arvlStnNm)과 함께 보내면 "신규 파라미터와 구 파라미터는 함께 사용할 수
    없습니다"(오류 22), 옛 이름만 보내면 HTTP 에러(오류 04)가 난다.
    """
    return {
        "dataType": "JSON",
        "dptreStn": origin, "arvlStn": dest, "stationValueType": "name",
        "searchDt": acfg["search_dt"],
        "searchType": acfg.get("search_type", "duration"),
        "schInclYn": acfg.get("sch_incl_yn", "N"),
    }


def make_client(service_key: str, acfg: dict) -> JsonApiClient:
    return JsonApiClient(service_key=service_key, urls={"path": acfg["url"]}, delay=float(acfg.get("delay_sec", 0)),
                         max_retries=int(acfg.get("max_retries", 5)))


def has_route(body: dict | None) -> bool:
    """응답에 경로가 들어 있는가. 2026-12-16: '서울'처럼 여러 역에 걸린 이름은 오류 없이 빈 경로(구간 0개, 0초)를 준다."""
    return bool(body) and bool(body.get("paths")) and (_int(body.get("totalReqHr")) or 0) > 0


def fetch_entry(client: JsonApiClient, origin: str, dest: str, acfg: dict) -> dict:
    """한 쌍을 받아 저장할 항목을 만든다. API가 역 이름을 모르면 status 'unknown', 경로가 비었으면 'empty'
    (둘 다 예외를 던지지 않고, 역 이름 맞추기에서 다음 표기로 넘어간다)."""
    entry = {"o": origin, "d": dest, "fetched_at": now_kst().isoformat(timespec="seconds"),
             "search_dt": acfg["search_dt"], "search_type": acfg.get("search_type", "duration")}
    try:
        body = client.get("path", request_params(origin, dest, acfg), tag=f"[경로 {origin}→{dest}]")
    except ApiRequestError as exc:
        if is_unknown_name(exc):
            return {**entry, "status": "unknown", "msg": str(exc)}
        raise
    return {**entry, "status": "ok" if has_route(body) else "empty", "body": body}


def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _stn(s: dict | None) -> dict:
    s = s or {}
    return {"name": (s.get("stnNm") or "").strip(), "line": (s.get("lineNm") or "").strip(),
            "branch": (s.get("brlnNm") or "").strip(), "code": str(s.get("stnCd") or "").strip(),
            "no": str(s.get("stnNo") or "").strip()}


def parse_body(body: dict) -> dict:
    """응답 body → {total_sec, total_m, transfers, fare, segs: [...]}.

    segs: 구간마다 {f: 출발 역, t: 도착 역, sec: 소요시간(초), m: 거리(m), tr: 환승 구간 여부, wait: 대기(초)}
    """
    segs = []
    for p in body.get("paths") or []:
        f, t = _stn(p.get("dptreStn")), _stn(p.get("arvlStn"))
        segs.append({
            "f": f, "t": t,
            "sec": _int(p.get("reqHr")), "m": _int(p.get("stnSctnDstc")),
            "tr": str(p.get("trsitYn") or "").strip().upper() == "Y",
            "wait": _int(p.get("wtngHr")),
        })
    return {
        "total_sec": _int(body.get("totalReqHr")), "total_m": _int(body.get("totalDstc")),
        "transfers": _int(body.get("trsitNmtm")), "fare": _int(body.get("totalCardCrg")),
        "transfer_stations": [(x or {}).get("stnNm") for x in body.get("trfstnNms") or []],
        "segs": segs,
    }


# ---------------------------------------------------------------- 역 이름 맞추기

def name_candidates(name: str, full_name: str | None = None, override: str | None = None) -> list[str]:
    """API에 물어볼 역 이름 표기 순서: 정한 이름 → 이름 → 이름+"역" → 전체 이름 → 괄호를 뗀 전체 이름."""
    cands = [override] if override else []
    cands += [name, f"{name}역"]
    if full_name and full_name != name:
        cands += [full_name, re.sub(r"\(.*?\)", "", full_name).strip()]
    out: list[str] = []
    for c in cands:
        c = (c or "").strip()
        if c and c not in out:
            out.append(c)
    return out


# ---------------------------------------------------------------- 수집

class Budget:
    """오늘 남은 호출 수 (장부 기준). 다 쓰면 멈춘다."""

    def __init__(self, ledger: CallLedger, kind: str, daily_limit: int, reserve: int, max_errors_in_row: int = 0):
        self.ledger, self.kind = ledger, kind
        self.left = max(0, int(daily_limit) - int(reserve) - ledger.used_today(kind))
        # 서버 오류가 연달아 이 수만큼 나면 멈춘다(0이면 멈추지 않음). 멈춘 까닭은 halted에 적는다
        self.max_errors_in_row, self.errors_in_row, self.halted = int(max_errors_in_row), 0, None

    def take(self, client: JsonApiClient) -> None:
        """client가 센 호출 수를 장부에 옮기고 남은 수를 줄인다."""
        n = int(client.calls.get("path", 0))
        if n:
            self.ledger.add(self.kind, n)
            self.left -= n
            client.calls["path"] = 0


def get_pair(client: JsonApiClient, store: PathStore, done: dict, budget: Budget,
             origin: str, dest: str, acfg: dict) -> dict | None:
    """받은 적 있으면 그 기록, 없으면 받아서 저장한다. 오늘 호출 수를 다 썼으면 None."""
    key = (origin, dest)
    if key in done:
        return done[key]
    if budget.left <= 0 or budget.halted:
        return None
    try:
        entry = fetch_entry(client, origin, dest, acfg)
    except ApiTransientError as exc:
        # 같은 쌍에서 서버 오류(코드 99 등)가 되풀이되면 이번 실행에서는 건너뛴다. 저장하지 않으므로 다시 실행하면 또 묻는다
        log.warning(f"[경로 {origin}→{dest}] 건너뜀: {exc}")
        budget.take(client)
        budget.errors_in_row += 1
        if budget.max_errors_in_row and budget.errors_in_row >= budget.max_errors_in_row:
            budget.halted = f"서버 오류가 {budget.errors_in_row}쌍 연달아 나서 멈춥니다. 나중에 다시 실행하면 이어서 받습니다"
        entry = {"o": origin, "d": dest, "status": "error", "msg": str(exc)[:200]}
        done[key] = entry
        return entry
    budget.take(client)
    done[key] = entry
    if entry["status"] == "empty":
        # 빈 경로는 '서울'처럼 여러 역에 걸린 이름일 수도, 서버 장애일 수도 있다(2026-12-16 20~21시 장애 때 정상 쌍
        # 210개가 빈 경로로 왔다). 저장하지 않아 다음 실행에서 다시 묻고, 연속 오류로 세어 장애 중이면 멈춘다.
        # 이번 실행 안에서는 done에 두어 다음 표기로 넘어간다('서울' → '서울역'은 ok가 와서 연속 수가 되돌려진다)
        log.warning(f"[경로 {origin}→{dest}] 빈 경로(저장하지 않음, 다음 실행에서 다시 물음)")
        budget.errors_in_row += 1
        if budget.max_errors_in_row and budget.errors_in_row >= budget.max_errors_in_row:
            budget.halted = (f"빈 경로·서버 오류가 {budget.errors_in_row}쌍 연달아 나서 멈춥니다(서버 장애로 봄). "
                             "나중에 다시 실행하면 이어서 받습니다")
        return entry
    if entry["status"] == "ok":
        # 경로를 받은 응답일 때만 연속 오류 수를 되돌린다. 없는 이름(unknown)은 경로 계산 전에 바로 답하므로
        # 서버 장애 중에도 온다(2026-12-16 20시: 진짜 이름은 코드 99, '신당역' 같은 표기는 '없음' → 멈추지 않고 15분 동안 물음)
        budget.errors_in_row = 0
    store.append(entry)
    return entry


def resolve_name(client: JsonApiClient, store: PathStore, done: dict, budget: Budget,
                 cands: list[str], probe: str, acfg: dict, as_origin: bool = True) -> tuple[str | None, bool]:
    """후보 표기를 차례로 물어 API가 아는 이름을 찾는다. (찾은 이름, 오늘 한도·연속 서버 오류로 멈췄는지).
    서버 오류가 난 후보에서는 멈추고 (None, 멈춤 여부)를 돌려준다(그 역은 다음 실행에서 다시 맞춘다).

    probe는 API가 확실히 아는 상대 역(출발역을 맞출 때는 도착역, 도착역을 맞출 때는 출발역).
    """
    for c in cands:
        if c == probe:
            continue
        o, d = (c, probe) if as_origin else (probe, c)
        e = get_pair(client, store, done, budget, o, d, acfg)
        if e is None:
            return None, True
        if e.get("status") == "ok":
            return c, False
        if e.get("status") == "error":
            # 서버 오류면 이 이름이 맞는지 알 수 없다. 다음 표기로 넘어가지 않고 이번에는 미룬다(저장하지 않음)
            return None, bool(budget.halted)
    return None, False
