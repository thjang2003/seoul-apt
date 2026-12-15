"""역 사이 지하철 경로·시간 수집 (서울교통공사_최단경로이동정보, 공공데이터포털 15143842) — CLAUDE.md 11-11.

- 출발역·도착역 이름과 검색 일시를 넣으면 최소 시간 경로를 준다. schInclYn=N이면 열차 시간표 없이 경로만 준다.
- 응답 body: paths(구간 배열: 출발·도착 역의 이름·호선·역코드, 구간 거리(m), 소요시간(초), 환승 여부 …),
  totalReqHr(초), totalDstc(m), trsitNmtm(환승 횟수), trfstnNms(환승역), totalCardCrg(운임, 원).
- 원본 응답은 data/raw/paths/paths.jsonl에 출발역·도착역 한 쌍마다 한 줄로 쌓는다. 이미 받은 쌍은 건너뛴다(재개 가능).
  역 이름을 API가 모르면(오류 10) 그 결과도 적어 두고 다른 표기로 다시 묻는다.
- 인증키는 settings.get_service_key()로만 읽고 로그·파일에 남기지 않는다.
- 설정은 config/subway.yaml, 설명은 docs/subway.md.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from .api_client import ApiRequestError, JsonApiClient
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
        """(출발역 이름, 도착역 이름) → 마지막 기록."""
        return {(e["o"], e["d"]): e for e in read_jsonl(self.path) if e.get("o") and e.get("d")}

    def append(self, entry: dict) -> None:
        append_jsonl(self.path, entry)


# ---------------------------------------------------------------- 요청과 응답

def request_params(origin: str, dest: str, acfg: dict) -> dict:
    """요청 변수. 공공데이터포털 명세(dptreStnNm·arvlStnNm)와 swagger(dptreStn·arvlStn) 이름이 달라 둘 다 보낸다."""
    return {
        "dataType": "JSON",
        "dptreStnNm": origin, "arvlStnNm": dest,
        "dptreStn": origin, "arvlStn": dest, "stationValueType": "name",
        "searchDt": acfg["search_dt"],
        "searchType": acfg.get("search_type", "duration"),
        "schInclYn": acfg.get("sch_incl_yn", "N"),
    }


def make_client(service_key: str, acfg: dict) -> JsonApiClient:
    return JsonApiClient(service_key=service_key, urls={"path": acfg["url"]}, delay=float(acfg.get("delay_sec", 0)))


def fetch_entry(client: JsonApiClient, origin: str, dest: str, acfg: dict) -> dict:
    """한 쌍을 받아 저장할 항목을 만든다. API가 역 이름을 모르면 status 'unknown'(예외를 던지지 않음)."""
    entry = {"o": origin, "d": dest, "fetched_at": now_kst().isoformat(timespec="seconds"),
             "search_dt": acfg["search_dt"], "search_type": acfg.get("search_type", "duration")}
    try:
        body = client.get("path", request_params(origin, dest, acfg), tag=f"[경로 {origin}→{dest}]")
    except ApiRequestError as exc:
        if is_unknown_name(exc):
            return {**entry, "status": "unknown", "msg": str(exc)}
        raise
    return {**entry, "status": "ok", "body": body}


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

    def __init__(self, ledger: CallLedger, kind: str, daily_limit: int, reserve: int):
        self.ledger, self.kind = ledger, kind
        self.left = max(0, int(daily_limit) - int(reserve) - ledger.used_today(kind))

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
    if budget.left <= 0:
        return None
    entry = fetch_entry(client, origin, dest, acfg)
    budget.take(client)
    store.append(entry)
    done[key] = entry
    return entry


def resolve_name(client: JsonApiClient, store: PathStore, done: dict, budget: Budget,
                 cands: list[str], probe: str, acfg: dict, as_origin: bool = True) -> tuple[str | None, bool]:
    """후보 표기를 차례로 물어 API가 아는 이름을 찾는다. (찾은 이름, 오늘 한도로 멈췄는지).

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
    return None, False
