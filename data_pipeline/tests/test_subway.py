"""역 사이 지하철 경로 수집(서울교통공사_최단경로이동정보) 테스트. 실제 API는 부르지 않는다."""
from __future__ import annotations

from collections import Counter

import pytest

from data_pipeline.api_client import ApiRequestError
from data_pipeline.raw_store import CallLedger
from data_pipeline.subway_path import (
    Budget, PathStore, fetch_entry, get_pair, has_route, is_unknown_name, name_candidates, parse_body, request_params,
    resolve_name,
)
from data_pipeline.raw_store import append_jsonl

ACFG = {"url": "https://example.invalid/path", "search_dt": "2026-12-16 08:00:00", "search_type": "duration",
        "sch_incl_yn": "N", "kind": "subway_path", "daily_limit": 100, "reserve": 10}


def stn(name, line, code=""):
    return {"stnNm": name, "lineNm": line, "brlnNm": None, "stnCd": code, "stnNo": code}


BODY = {
    "paths": [
        {"dptreStn": stn("노원", "4호선", "0411"), "arvlStn": stn("창동", "4호선", "0410"), "stnSctnDstc": 1400,
         "reqHr": "120", "trsitYn": "N", "wtngHr": None},
        {"dptreStn": stn("창동", "4호선", "0410"), "arvlStn": stn("창동", "1호선", "0119"), "stnSctnDstc": 0,
         "reqHr": 180, "trsitYn": "Y", "wtngHr": 0},
    ],
    "totalDstc": "1400", "totalReqHr": 300, "trsitNmtm": 1, "totalCardCrg": 1550,
    "trfstnNms": [{"stnNm": "창동", "dptreLineNm": "4호선", "arvlLineNm": "1호선"}],
}


class FakeClient:
    """JsonApiClient 대신: 이름표에 있는 역만 안다. empty에 있는 이름은 오류 없이 빈 경로를 준다('서울'처럼)."""

    def __init__(self, known: set[str], empty: set[str] = frozenset()):
        self.known, self.empty = known, empty
        self.calls = Counter()
        self.seen: list[tuple[str, str]] = []

    def get(self, kind, params, tag=""):
        self.calls[kind] += 1
        o, d = params["dptreStn"], params["arvlStn"]
        self.seen.append((o, d))
        if o in self.empty or d in self.empty:
            return {"paths": [], "totalReqHr": 0, "trsitNmtm": 0}
        if o not in self.known or d not in self.known:
            raise ApiRequestError("출발역명 또는 도착역명이 존재하지 않습니다. (code=10, http=200)", "10", 200)
        return BODY


def test_parse_body_segments_and_totals():
    p = parse_body(BODY)
    assert p["total_sec"] == 300 and p["total_m"] == 1400 and p["transfers"] == 1 and p["fare"] == 1550
    assert p["transfer_stations"] == ["창동"]
    a, b = p["segs"]
    assert (a["f"]["name"], a["t"]["name"], a["sec"], a["m"], a["tr"]) == ("노원", "창동", 120, 1400, False)
    assert b["tr"] and b["f"]["line"] == "4호선" and b["t"]["line"] == "1호선" and b["wait"] == 0
    assert parse_body({}) == {"total_sec": None, "total_m": None, "transfers": None, "fare": None,
                              "transfer_stations": [], "segs": []}


def test_name_candidates_order_and_dedup():
    assert name_candidates("서울", "서울") == ["서울", "서울역"]
    assert name_candidates("서울대입구", "서울대입구(관악구청)") == ["서울대입구", "서울대입구역", "서울대입구(관악구청)"]
    assert name_candidates("총신대입구", "총신대입구(이수)", override="이수") == ["이수", "총신대입구", "총신대입구역", "총신대입구(이수)"]


def test_unknown_name_is_told_apart_from_gateway_parameter_error():
    assert is_unknown_name(ApiRequestError("출발역명 또는 도착역명이 존재하지 않습니다. (code=10)", "10"))
    assert not is_unknown_name(ApiRequestError("INVALID_REQUEST_PARAMETER_ERROR (code=10)", "10"))
    assert not is_unknown_name(ApiRequestError("검색일시 형식이 올바르지 않습니다 (code=11)", "11"))


def test_request_params_send_only_new_parameter_names():
    p = request_params("노원", "강남", ACFG)
    assert p["dptreStn"] == "노원" and p["arvlStn"] == "강남" and p["stationValueType"] == "name"
    assert "dptreStnNm" not in p and "arvlStnNm" not in p


def test_fetch_entry_marks_unknown_names(tmp_path):
    c = FakeClient({"강남", "노원"})
    assert fetch_entry(c, "노원", "강남", ACFG)["status"] == "ok"
    e = fetch_entry(c, "없는역", "강남", ACFG)
    assert e["status"] == "unknown" and "body" not in e


def test_empty_route_is_not_ok_and_name_moves_on(tmp_path):
    # 2026-12-16: '서울'은 오류 없이 구간 0개·0초를 줬다. 'ok'로 두면 서울역이 모든 업무지구까지 0분이 된다
    assert has_route(BODY) and not has_route({"paths": [], "totalReqHr": 0}) and not has_route(None)
    c = FakeClient({"강남", "서울역"}, empty={"서울"})
    assert fetch_entry(c, "서울", "강남", ACFG)["status"] == "empty"
    store = PathStore(root=tmp_path)
    # 옛 수집분(경로가 빈데 'ok')과 'empty' 기록은 받은 것으로 읽지 않는다(다시 묻는다)
    append_jsonl(store.path, {"o": "서울", "d": "강남", "status": "ok", "body": {"paths": [], "totalReqHr": 0}})
    append_jsonl(store.path, {"o": "중화", "d": "강남", "status": "empty", "body": {"paths": []}})
    done = store.load()
    assert done == {}
    budget = Budget(CallLedger(root=tmp_path), "subway_path", daily_limit=100, reserve=0, max_errors_in_row=3)
    name, stopped = resolve_name(c, store, done, budget, name_candidates("서울", "서울"), "강남", ACFG)
    assert (name, stopped) == ("서울역", False) and c.seen[-2:] == [("서울", "강남"), ("서울역", "강남")]
    # 빈 경로는 저장하지 않고, 뒤이은 ok가 연속 오류 수를 되돌린다
    assert budget.errors_in_row == 0 and not budget.halted
    assert set(PathStore(root=tmp_path).load()) == {("서울역", "강남")}


def test_store_resume_and_budget(tmp_path):
    store = PathStore(root=tmp_path)
    ledger = CallLedger(root=tmp_path)
    budget = Budget(ledger, "subway_path", daily_limit=13, reserve=10)   # 오늘 3회만
    c = FakeClient({"강남", "노원", "서울역"})
    done = store.load()
    assert get_pair(c, store, done, budget, "노원", "강남", ACFG)["status"] == "ok"
    # 이미 받은 쌍은 다시 부르지 않는다 (다시 읽어도 같다)
    done2 = PathStore(root=tmp_path).load()
    assert get_pair(c, store, done2, budget, "노원", "강남", ACFG)["status"] == "ok" and c.calls["path"] == 0
    # 이름 맞추기: "서울" → "서울역"
    name, stopped = resolve_name(c, store, done2, budget, name_candidates("서울", "서울"), "강남", ACFG)
    assert (name, stopped) == ("서울역", False)
    assert c.seen[-2:] == [("서울", "강남"), ("서울역", "강남")]
    assert budget.left == 0 and ledger.used_today("subway_path") == 3
    # 한도를 다 쓰면 멈춘다
    assert get_pair(c, store, done2, budget, "노원", "서울역", ACFG) is None
    assert resolve_name(c, store, done2, budget, ["창동"], "강남", ACFG) == (None, True)


@pytest.mark.parametrize("cands,expected", [(["없는역", "또없는역"], None), (["강남"], None)])
def test_resolve_name_gives_up_or_skips_probe(tmp_path, cands, expected):
    store = PathStore(root=tmp_path)
    budget = Budget(CallLedger(root=tmp_path), "subway_path", daily_limit=100, reserve=0)
    c = FakeClient({"강남"})
    name, stopped = resolve_name(c, store, store.load(), budget, cands, "강남", ACFG)
    assert name is expected and not stopped


class OutageClient(FakeClient):
    """2026-12-16 20시 장애: 아는 이름끼리는 서버 오류(코드 99), 모르는 이름은 바로 '없음'."""

    def get(self, kind, params, tag=""):
        from data_pipeline.api_client import ApiTransientError
        o, d = params["dptreStn"], params["arvlStn"]
        if o in self.known and d in self.known:
            self.calls[kind] += 1
            self.seen.append((o, d))
            raise ApiTransientError("서버 내부 오류입니다. (code=99, http=200)")
        return super().get(kind, params, tag)


def test_outage_halts_even_when_unknown_names_answer(tmp_path):
    store = PathStore(root=tmp_path)
    budget = Budget(CallLedger(root=tmp_path), "subway_path", daily_limit=1000, reserve=0, max_errors_in_row=3)
    c = OutageClient({"강남", "신당", "상왕십리", "왕십리", "한양대"})
    done = store.load()
    asked = []
    for st in ["신당", "상왕십리", "왕십리", "한양대"]:
        name, stopped = resolve_name(c, store, done, budget, name_candidates(st, st), "강남", ACFG)
        asked.append(st)
        assert name is None
        if stopped:
            break
    # 서버 오류가 난 이름에서 다음 표기('신당역')로 넘어가지 않고, 세 역째에서 멈춘다
    assert asked == ["신당", "상왕십리", "왕십리"] and budget.halted
    assert all(not o.endswith("역") for o, _ in c.seen)
    # 오류는 저장하지 않으므로 다음 실행에서 다시 묻는다
    assert PathStore(root=tmp_path).load() == {}


class EmptyOutageClient(FakeClient):
    """2026-12-16 20~21시 장애: 아는 이름끼리도 오류 없이 빈 경로, 모르는 이름('중화역')은 바로 '없음'."""

    def get(self, kind, params, tag=""):
        o, d = params["dptreStn"], params["arvlStn"]
        if o in self.known and d in self.known:
            self.calls[kind] += 1
            self.seen.append((o, d))
            return {"paths": [], "totalReqHr": 0, "trsitNmtm": 0}
        return super().get(kind, params, tag)


def test_empty_routes_during_outage_halt_and_are_asked_again(tmp_path):
    store = PathStore(root=tmp_path)
    budget = Budget(CallLedger(root=tmp_path), "subway_path", daily_limit=1000, reserve=0, max_errors_in_row=3)
    c = EmptyOutageClient({"강남", "중화", "상봉", "망우", "양원"})
    done = store.load()
    asked = []
    for st in ["중화", "상봉", "망우", "양원"]:
        name, stopped = resolve_name(c, store, done, budget, name_candidates(st, st), "강남", ACFG)
        asked.append(st)
        assert name is None
        if stopped:
            break
    # 빈 경로 세 쌍째에서 멈춘다
    assert asked == ["중화", "상봉", "망우"] and budget.halted and "빈 경로" in budget.halted
    # 빈 경로는 저장하지 않으므로 장애가 끝나면 진짜 이름부터 다시 묻는다('중화역' 같은 표기의 '없음'만 남는다)
    again = PathStore(root=tmp_path).load()
    assert all(e["status"] == "unknown" and e["o"].endswith("역") for e in again.values())
    c2 = FakeClient({"강남", "중화"})
    b2 = Budget(CallLedger(root=tmp_path / "b2"), "subway_path", daily_limit=1000, reserve=0, max_errors_in_row=3)
    assert resolve_name(c2, store, again, b2, name_candidates("중화", "중화"), "강남", ACFG) == ("중화", False)
