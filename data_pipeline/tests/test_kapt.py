"""공동주택 단지 정보(K-apt) 수집·정리·실거래 단지 연결 테스트.

네트워크를 쓰지 않는다. 응답 모양은 2026-12-15 실제 응답(성북구)을 줄여 만든 고정 값이다.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pandas as pd
import pytest

from data_pipeline.api_client import (
    ApiAuthError, ApiQuotaError, ApiTransientError, JsonApiClient, parse_json_response,
)
from data_pipeline.kapt import (
    KaptStore, build_kapt_table, fetch_info, fetch_list, is_fresh, parse_jibun_addr, parse_road_addr, plan_info_tasks,
)
from data_pipeline.kapt_match import (
    area_band_conflict, match_kapt, name_sim, norm_name, phase_numbers, same_base, strip_area, trade_directory,
)
from data_pipeline.settings import now_kst


def ok_json(body: dict) -> bytes:
    return json.dumps({"response": {"header": {"resultCode": "00", "resultMsg": "NORMAL SERVICE."}, "body": body}}).encode()


# ---------------------------------------------------------------- 응답 파싱

def test_parse_json_ok_and_nodata():
    assert parse_json_response(ok_json({"items": [], "totalCount": 0}), 200) == {"items": [], "totalCount": 0}
    nodata = json.dumps({"response": {"header": {"resultCode": "03", "resultMsg": "NODATA_ERROR"}}}).encode()
    assert parse_json_response(nodata, 200) == {}


@pytest.mark.parametrize(
    "msg,code,exc",
    [
        ("SERVICE_KEY_IS_NOT_REGISTERED_ERROR", "30", ApiAuthError),
        ("LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR", "22", ApiQuotaError),
        ("HTTP_ERROR", "04", ApiTransientError),
    ],
)
def test_gateway_errors_in_xml_and_json(msg, code, exc):
    xml = (
        f"<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>{msg}</errMsg><returnAuthMsg>x</returnAuthMsg>"
        f"<returnReasonCode>{code}</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>"
    ).encode()
    as_json = json.dumps({"OpenAPI_ServiceResponse": {"cmmMsgHeader": {
        "errMsg": msg, "returnAuthMsg": "x", "returnReasonCode": code}}}).encode()
    with pytest.raises(exc):
        parse_json_response(xml, 401)
    with pytest.raises(exc):
        parse_json_response(as_json, 200)


def test_parse_json_garbage_is_transient():
    with pytest.raises(ApiTransientError):
        parse_json_response(b"Bad Gateway", 502)
    with pytest.raises(ApiTransientError):
        parse_json_response(b'{"foo": 1}', 200)


# ---------------------------------------------------------------- 클라이언트·수집

class FakeResponse:
    def __init__(self, content: bytes, status: int = 200):
        self.content = content
        self.status_code = status


class FakeSession:
    def __init__(self, handler):
        self.handler = handler
        self.requests = []

    def get(self, url, params=None, timeout=None):
        self.requests.append((url, dict(params)))
        return self.handler(url, params)


def make_client(handler) -> tuple[JsonApiClient, FakeSession]:
    client = JsonApiClient("k" * 64, {"list": "L", "basic": "B", "detail": "D"}, backoff_base=0)
    sess = FakeSession(handler)
    client._local.session = sess
    return client, sess


def test_fetch_list_pages_until_total():
    data = [{"kaptCode": f"A{i:08d}", "kaptName": f"단지{i}", "bjdCode": "1129010300"} for i in range(5)]

    def handler(url, params):
        rows, page = int(params["numOfRows"]), int(params["pageNo"])
        return FakeResponse(ok_json({"items": data[(page - 1) * rows: page * rows], "numOfRows": rows,
                                     "pageNo": page, "totalCount": len(data)}))

    client, sess = make_client(handler)
    items, total = fetch_list(client, "11290", num_of_rows=2)
    assert total == 5 and [it["kaptCode"] for it in items] == [d["kaptCode"] for d in data]
    assert len(sess.requests) == 3 and sess.requests[0][1]["sigunguCode"] == "11290"
    assert client.calls["list"] == 3


def test_fetch_info_retries_then_returns_none_for_empty_item():
    state = {"n": 0}

    def handler(url, params):
        state["n"] += 1
        if state["n"] == 1:
            return FakeResponse(b"<html>gateway</html", 502)
        return FakeResponse(ok_json({"item": {"kaptCode": None, "kaptName": None}}))

    client, _ = make_client(handler)
    assert fetch_info(client, "basic", "A99999999") is None
    assert client.calls["basic"] == 2


def test_plan_info_tasks_skips_fresh():
    now = now_kst()
    fresh = {"kaptCode": "A1", "fetched_at": (now - timedelta(days=10)).isoformat()}
    old = {"kaptCode": "A2", "fetched_at": (now - timedelta(days=100)).isoformat()}
    entries = {"basic": {"A1": fresh, "A2": old}, "detail": {"A1": fresh}}
    todo, skipped = plan_info_tasks(["A1", "A2"], ["basic", "detail"], entries, 90, now=now)
    assert [(t.kind, t.code) for t in todo] == [("basic", "A2"), ("detail", "A2")]
    assert skipped == 2
    assert is_fresh(fresh, 90, now) and not is_fresh(old, 90, now) and not is_fresh(None, 90, now)


# ---------------------------------------------------------------- 주소 파싱

@pytest.mark.parametrize(
    "addr,umd,expected",
    [
        ("서울특별시 성북구 보문동3가 229 이편한세상보문", "보문동3가", (229, 0, False)),
        ("서울특별시 성북구 돈암동 609-1 돈암한신한진아파트", "돈암동", (609, 1, False)),
        ("서울특별시 성북구 안암동3가 138- 해링턴플레이스안암", "안암동3가", (138, 0, False)),
        ("서울특별시 강남구 개포동 산 12-3 어딘가", "개포동", (12, 3, True)),
        ("서울특별시 성북구 보문동3가 229 이편한세상보문", None, (229, 0, False)),
        ("서울특별시 노원구 상계동 1234 상계주공1단지", "상계동", (1234, 0, False)),
        (None, None, (None, None, False)),
    ],
)
def test_parse_jibun_addr(addr, umd, expected):
    assert parse_jibun_addr(addr, umd) == expected


@pytest.mark.parametrize(
    "addr,expected",
    [
        ("서울특별시 성북구 보문동3가 낙산길 255", ("낙산길", 255, 0)),
        ("서울특별시 성북구 아리랑로5길 50-8", ("아리랑로5길", 50, 8)),
        ("서울특별시 성북구 동소문로20나길 47", ("동소문로20나길", 47, 0)),
        ("서울특별시 강남구 테헤란로 지하 101", ("테헤란로", 101, 0)),
        ("", (None, None, None)),
    ],
)
def test_parse_road_addr(addr, expected):
    assert parse_road_addr(addr) == expected


# ---------------------------------------------------------------- 단지 표

def test_build_kapt_table(tmp_path):
    store = KaptStore(tmp_path)
    t = now_kst().isoformat(timespec="seconds")
    store.append("list", {"sgg": "11290", "fetched_at": t, "total": 2, "items": [
        {"kaptCode": "A1", "kaptName": "이편한세상보문", "bjdCode": "1129013200", "as3": "보문동3가"},
        {"kaptCode": "A2", "kaptName": "빈단지", "bjdCode": "1129013200", "as3": "보문동3가"},
    ]})
    store.append("basic", {"kaptCode": "A1", "fetched_at": t, "item": {
        "kaptCode": "A1", "kaptName": "이편한세상보문", "kaptAddr": "서울특별시 성북구 보문동3가 229 이편한세상보문",
        "doroJuso": "서울특별시 성북구 보문동3가 낙산길 255", "kaptdaCnt": 440.0, "hoCnt": 440, "kaptDongCnt": "7",
        "kaptUsedate": "20131224", "kaptMparea60": 93.0, "kaptMparea85": 259.0, "kaptMparea135": 88.0,
        "kaptMparea136": 0.0, "codeSaleNm": "혼합", "bjdCode": "1129013200", "kaptTopFloor": 15}})
    store.append("basic", {"kaptCode": "A2", "fetched_at": t, "item": None})
    store.append("list", {"sgg": "11290", "fetched_at": t, "total": 3, "items": [
        {"kaptCode": "A1", "kaptName": "이편한세상보문", "bjdCode": "1129013200", "as3": "보문동3가"},
        {"kaptCode": "A2", "kaptName": "빈단지", "bjdCode": "1129013200", "as3": "보문동3가"},
        {"kaptCode": "A3", "kaptName": "장위자이레디언트", "bjdCode": "1129013800", "as3": "장위동"},
    ]})
    store.append("basic", {"kaptCode": "A3", "fetched_at": t, "item": {
        "kaptCode": "A3", "kaptName": "장위자이레디언트", "kaptAddr": "서울특별시 성북구 장위동 1 장위자이레디언트",
        "kaptdaCnt": 0.0, "hoCnt": 2840, "bjdCode": "1129013800"}})
    store.append("detail", {"kaptCode": "A1", "fetched_at": t, "item": {
        "kaptCode": "A1", "kaptdPcnt": 0, "kaptdPcntu": 564, "subwayLine": "6호선", "subwayStation": "보문",
        "kaptdWtimesub": "5~10분이내"}})
    df = build_kapt_table(store)
    assert list(df["kapt_code"]) == ["A1", "A3"]  # 정보가 빈 A2는 빠지고, 목록은 마지막 기록을 쓴다
    # 세대수가 0으로 등록된 단지는 호수를 쓴다
    a3 = df.set_index("kapt_code").loc["A3"]
    assert (a3["households"], a3["households_from_ho"], a3["kaptda_cnt"]) == (2840, True, 0)
    row = df.iloc[0]
    assert (row["sgg_cd"], row["umd_cd"], row["bonbun"], row["bubun"]) == ("11290", "13200", 229, 0)
    assert (row["road_name"], row["road_bonbun"], row["households"], row["dong_cnt"]) == ("낙산길", 255, 440, 7)
    assert (row["parking"], row["subway_walk"], row["hh_60_85"]) == (564, "5~10분이내", 259)


# ---------------------------------------------------------------- 실거래 단지 연결

def test_norm_name_and_similarity():
    assert norm_name("e편한세상 길음뉴타운4단지 아파트") == norm_name("이편한세상길음뉴타운4단지")
    assert name_sim("종암SK", "종암에스케이") == 1.0
    assert name_sim("길음뉴타운8단지(래미안)", "길음뉴타운8단지") >= 0.9
    assert name_sim("라온유", "길음뉴타운10단지") < 0.3


def trades_frame(rows: list[dict]) -> pd.DataFrame:
    base = {"sgg_cd": "11290", "road_bubun": 0, "bubun": 0}
    df = pd.DataFrame([{**base, **r} for r in rows])
    for col in ("bonbun", "bubun", "road_bonbun", "road_bubun"):
        df[col] = df[col].astype("Int32")
    df["build_year"] = df["build_year"].astype("Int16")
    return df


def kapt_frame(rows: list[dict]) -> pd.DataFrame:
    base = {"sgg_cd": "11290", "bubun": 0, "road_bubun": 0, "sale_type": "분양"}
    df = pd.DataFrame([{**base, **r} for r in rows])
    for col in ("bonbun", "bubun", "road_bonbun", "road_bubun", "households"):
        df[col] = df[col].astype("Int64")
    return df


def test_match_kapt_methods_and_rental_merge():
    trades = trades_frame([
        # 1) 도로명주소로 (지번은 K-apt와 다름: 230 vs 229)
        {"apt_id": "T1", "umd_cd": "13200", "apt_name": "이편한세상보문", "bonbun": 230, "road_name": "낙산길", "road_bonbun": 255, "build_year": 2013},
        # 동마다 도로명주소가 다른 단지: 두 번째 주소가 K-apt 대표 주소
        {"apt_id": "T2", "umd_cd": "10300", "apt_name": "한신", "bonbun": 609, "bubun": 1, "road_name": "성북로4길", "road_bonbun": 50, "build_year": 1998},
        {"apt_id": "T2", "umd_cd": "10300", "apt_name": "한신", "bonbun": 609, "bubun": 1, "road_name": "성북로4길", "road_bonbun": 52, "build_year": 1998},
        # 2) 지번으로 (도로명 없음)
        {"apt_id": "T3", "umd_cd": "13400", "apt_name": "길음동부", "bonbun": 1278, "road_name": None, "road_bonbun": None, "build_year": 2003},
        # 3) 본번 + 이름 (부번이 다름)
        {"apt_id": "T4", "umd_cd": "11600", "apt_name": "코아루센타시아", "bonbun": 121, "bubun": 6, "road_name": "가길", "road_bonbun": 1, "build_year": 2010},
        # 4) 이름 + 준공연도 (주소가 모두 다름)
        {"apt_id": "T5", "umd_cd": "13300", "apt_name": "정릉풍림아이원", "bonbun": 239, "road_name": "나길", "road_bonbun": 2, "build_year": 2005},
        # 연결 안 됨: 같은 지번이지만 재건축 전후(준공연도 30년 차이, 이름 다름)
        {"apt_id": "T6", "umd_cd": "13800", "apt_name": "장위주공", "bonbun": 320, "road_name": "다길", "road_bonbun": 3, "build_year": 1985},
        # 연결 안 됨: K-apt에 없는 작은 단지
        {"apt_id": "T7", "umd_cd": "10300", "apt_name": "구현대", "bonbun": 624, "road_name": "정릉로44길", "road_bonbun": 7, "build_year": 1981},
        # 연결 안 됨: 같은 도로명주소의 재건축 단지 (이름이 포함 관계여도 준공연도가 42년 차이)
        {"apt_id": "T8", "umd_cd": "10500", "apt_name": "자양", "bonbun": 680, "road_name": "자양로", "road_bonbun": 50, "build_year": 1981},
        # 준공연도가 5년 차이 나도 이름이 같으면 잇는다 (실거래 건축년도 오기 등)
        {"apt_id": "T9", "umd_cd": "10200", "apt_name": "불광롯데캐슬", "bonbun": 281, "road_name": "통일로", "road_bonbun": 700, "build_year": 2018},
    ])
    kapt = kapt_frame([
        {"kapt_code": "K1", "kapt_name": "이편한세상보문", "umd_cd": "13200", "bonbun": 229, "road_name": "낙산길", "road_bonbun": 255, "households": 440, "use_date": "20131224"},
        {"kapt_code": "K2", "kapt_name": "돈암한신한진아파트", "umd_cd": "10300", "bonbun": 609, "bubun": 1, "road_name": "성북로4길", "road_bonbun": 52, "households": 3929, "use_date": "19980701"},
        {"kapt_code": "K2R", "kapt_name": "동소문한진임대", "umd_cd": "10300", "bonbun": 609, "bubun": 1, "road_name": "성북로4길", "road_bonbun": 52, "households": 580, "use_date": "19980701", "sale_type": "임대"},
        {"kapt_code": "K3", "kapt_name": "길음동부센트레빌", "umd_cd": "13400", "bonbun": 1278, "road_name": "숭인로", "road_bonbun": 9, "households": 1377, "use_date": "20031101"},
        {"kapt_code": "K4", "kapt_name": "코아루 센타시아", "umd_cd": "11600", "bonbun": 121, "bubun": 1, "road_name": "라길", "road_bonbun": 4, "households": 120, "use_date": "20100101"},
        {"kapt_code": "K5", "kapt_name": "정릉풍림아이원아파트", "umd_cd": "13300", "bonbun": 240, "road_name": "마길", "road_bonbun": 5, "households": 1110, "use_date": "20050601"},
        {"kapt_code": "K6", "kapt_name": "래미안장위퍼스트하이", "umd_cd": "13800", "bonbun": 320, "road_name": "한천로", "road_bonbun": 713, "households": 939, "use_date": "20200101"},
        {"kapt_code": "K8", "kapt_name": "자양하늘채베르", "umd_cd": "10500", "bonbun": 680, "road_name": "자양로", "road_bonbun": 50, "households": 165, "use_date": "20230227"},
        {"kapt_code": "K9", "kapt_name": "불광롯데캐슬", "umd_cd": "10200", "bonbun": 281, "road_name": "통일로", "road_bonbun": 700, "households": 488, "use_date": "20130926"},
    ])
    m = match_kapt(trade_directory(trades), kapt).set_index("apt_id")
    assert m.loc["T1", ["kapt_code", "method"]].tolist() == ["K1", "road"]
    # 분양 단지를 임대 단지보다 먼저 고르고, 같은 도로명주소의 임대 세대수를 더한다
    assert m.loc["T2", ["kapt_code", "method", "households", "rental_added"]].tolist() == ["K2", "road", 4509, 580]
    assert m.loc["T3", ["kapt_code", "method"]].tolist() == ["K3", "jibun"]
    assert m.loc["T4", ["kapt_code", "method"]].tolist() == ["K4", "bonbun"]
    assert m.loc["T5", ["kapt_code", "method"]].tolist() == ["K5", "name"]
    assert "T6" not in m.index and "T7" not in m.index and "T8" not in m.index
    assert m.loc["T9", ["kapt_code", "year_diff"]].tolist() == ["K9", 5]
    assert m.loc["T1", "households"] == 440 and m.loc["T1", "rental_added"] == 0


@pytest.mark.parametrize("name, expected", [
    ("래미안서초3차", {3}),
    ("은평뉴타운박석고개제12단지아파트", {12}),
    ("현대(1,2차)", {1, 2}),
    ("청광플러스원(큐브1차)", {1}),
    ("대림(169-8)", set()),                                  # 괄호 안 지번
    ("동부(101동~103동)", set()),                             # 괄호 안 동 범위
    ("상림마을7단지아이파크(730~742동)BL1-14", {7}),           # 블록 번호는 뺀다
    ("e편한세상", set()),
])
def test_phase_numbers(name, expected):
    assert phase_numbers(name) == expected


def test_phase_conflict_blocks_sibling_complexes_only_in_loose_methods():
    trades = trades_frame([
        # 이름 단계: 같은 동의 다른 차수(3차 ↔ 7차)는 이름이 비슷해도 잇지 않는다
        {"apt_id": "S3", "umd_cd": "10100", "apt_name": "래미안서초3차", "bonbun": 1500, "road_name": "가로", "road_bonbun": 10, "build_year": 2005},
        # 본번 단계: 같은 본번이어도 22 ↔ 7은 다른 단지
        {"apt_id": "S22", "umd_cd": "10200", "apt_name": "신반포22", "bonbun": 60, "bubun": 9, "road_name": "나로", "road_bonbun": 20, "build_year": 1983},
        # 번호가 같으면 이름 단계에서 잇는다
        {"apt_id": "S7", "umd_cd": "10100", "apt_name": "래미안서초7차", "bonbun": 1600, "road_name": "다로", "road_bonbun": 30, "build_year": 2006},
        # 도로명 단계는 번호 체계가 달라도 주소가 같으면 잇는다 (은평뉴타운: 실거래 마을 단지 번호 ↔ K-apt 블록 번호)
        {"apt_id": "E1", "umd_cd": "11400", "apt_name": "상림마을7단지아이파크(730~742동)BL1-14", "bonbun": 10, "road_name": "라로", "road_bonbun": 40,
         "build_year": 2008},
    ])
    kapt = kapt_frame([
        {"kapt_code": "K7", "kapt_name": "래미안서초7차아파트", "umd_cd": "10100", "bonbun": 1700, "road_name": "마로", "road_bonbun": 50, "households": 79,
         "use_date": "20060127"},
        {"kapt_code": "K22", "kapt_name": "신반포7차", "umd_cd": "10200", "bonbun": 60, "bubun": 1, "road_name": "바로", "road_bonbun": 60, "households": 320,
         "use_date": "19800430"},
        {"kapt_code": "KE", "kapt_name": "은평뉴타운상림마을14단지", "umd_cd": "11400", "bonbun": 10, "road_name": "라로", "road_bonbun": 40, "households": 300,
         "use_date": "20080614"},
    ])
    m = match_kapt(trade_directory(trades), kapt).set_index("apt_id")
    assert "S3" not in m.index and "S22" not in m.index
    assert m.loc["S7", ["kapt_code", "method"]].tolist() == ["K7", "name"]
    assert m.loc["E1", ["kapt_code", "method"]].tolist() == ["KE", "road"]


def test_loose_methods_respect_complexes_already_linked_by_address():
    trades = trades_frame([
        # 도로명주소로 먼저 이어지는 단지
        {"apt_id": "A", "umd_cd": "10100", "apt_name": "목동효성", "bonbun": 900, "bubun": 1, "road_name": "가로", "road_bonbun": 1, "build_year": 2003},
        # 같은 본번의 이웃 단지: 이름이 다르면(유사도 0.5) 이미 이어진 K-apt 단지에 붙이지 않는다
        {"apt_id": "B", "umd_cd": "10100", "apt_name": "목동진흥", "bonbun": 900, "bubun": 7, "road_name": "나로", "road_bonbun": 2, "build_year": 2004},
        # 지번별로 나뉘어 신고된 같은 단지: 먼저 이어진 실거래 단지와 기본 이름이 같으면 잇는다
        {"apt_id": "C0", "umd_cd": "10200", "apt_name": "롯데캐슬(1057-0)", "bonbun": 1057, "road_name": "다로", "road_bonbun": 3, "build_year": 2010},
        {"apt_id": "C1", "umd_cd": "10200", "apt_name": "롯데캐슬(1057-1)", "bonbun": 1057, "bubun": 1, "road_name": "라로", "road_bonbun": 4,
         "build_year": 2010},
    ])
    kapt = kapt_frame([
        {"kapt_code": "KA", "kapt_name": "목동효성아파트", "umd_cd": "10100", "bonbun": 900, "bubun": 1, "road_name": "가로", "road_bonbun": 1,
         "households": 121, "use_date": "20030101"},
        {"kapt_code": "KC", "kapt_name": "양천롯데캐슬", "umd_cd": "10200", "bonbun": 1057, "road_name": "다로", "road_bonbun": 3, "households": 317,
         "use_date": "20100101"},
    ])
    m = match_kapt(trade_directory(trades), kapt).set_index("apt_id")
    assert m.loc["A", ["kapt_code", "method"]].tolist() == ["KA", "road"]
    assert "B" not in m.index
    assert m.loc["C1", ["kapt_code", "method"]].tolist() == ["KC", "bonbun"]
    assert same_base("풍림아이원2차201동", "풍림아이원2차202동") and same_base("주공2", "주공1")
    assert not same_base("삼성보라매옴니타워", "보라매아카데미타워")


def test_area_band_conflict_flags_supply_area_entries():
    # 실거래는 모두 전용 76·84㎡인데 K-apt는 85~135㎡로 등록 (은마), 다른 단지는 맞게 등록, 거래가 적은 단지는 판단하지 않음
    trades = pd.DataFrame({
        "apt_id": ["E"] * 12 + ["G"] * 12 + ["S"] * 3,
        "area_m2": [76.8] * 6 + [84.4] * 6 + [59.9] * 6 + [84.9] * 6 + [76.0] * 3,
    })
    table = pd.DataFrame({
        "apt_id": ["E", "G", "S", "X"],
        "hh_le60": [0, 300, 0, None], "hh_60_85": [24, 300, 0, None], "hh_85_135": [4400, 0, 100, None], "hh_gt135": [0, 0, 0, None],
    })
    assert area_band_conflict(trades, table).tolist() == [True, False, False, False]


def test_name_step_needs_more_than_a_short_contained_name():
    trades = trades_frame([
        # 이름 단계: '하이'(2자)가 '신당약수하이츠'에 들어 있을 뿐이라 잇지 않는다
        {"apt_id": "H", "umd_cd": "16200", "apt_name": "하이", "bonbun": 300, "road_name": "가로", "road_bonbun": 1, "build_year": 2001},
        # 4자 이상이 통째로 들어 있으면 잇는다
        {"apt_id": "P", "umd_cd": "16200", "apt_name": "풍림아이원", "bonbun": 400, "road_name": "나로", "road_bonbun": 2, "build_year": 2005},
    ])
    kapt = kapt_frame([
        {"kapt_code": "KH", "kapt_name": "신당약수하이츠", "umd_cd": "16200", "bonbun": 500, "road_name": "다로", "road_bonbun": 3, "households": 2282,
         "use_date": "19990729"},
        {"kapt_code": "KP", "kapt_name": "신당풍림아이원아파트", "umd_cd": "16200", "bonbun": 600, "road_name": "라로", "road_bonbun": 4, "households": 300,
         "use_date": "20050101"},
    ])
    m = match_kapt(trade_directory(trades), kapt).set_index("apt_id")
    assert "H" not in m.index
    assert m.loc["P", ["kapt_code", "method"]].tolist() == ["KP", "name"]
    # 법정동 이름을 떼면 다른 이름: 등촌동+성원 ↔ 등촌+동성
    trades = trades_frame([
        {"apt_id": "D", "umd_cd": "10700", "apt_name": "등촌동성원", "bonbun": 670, "bubun": 2, "road_name": "가로", "road_bonbun": 80, "build_year": 1997},
        {"apt_id": "S", "umd_cd": "10700", "apt_name": "신정숲속마을", "bonbun": 700, "road_name": "나로", "road_bonbun": 9, "build_year": 2016},
    ])
    kapt = kapt_frame([
        {"kapt_code": "KD", "kapt_name": "등촌동성", "umd_cd": "10700", "umd_name": "등촌동", "bonbun": 691, "bubun": 1, "road_name": "다로",
         "road_bonbun": 108, "households": 457, "use_date": "19951127"},
        {"kapt_code": "KS", "kapt_name": "신정숲속마을아파트", "umd_cd": "10700", "umd_name": "등촌동", "bonbun": 701, "road_name": "라로",
         "road_bonbun": 1, "households": 560, "use_date": "20160810"},
    ])
    m = match_kapt(trade_directory(trades), kapt).set_index("apt_id")
    assert "D" not in m.index and m.loc["S", "kapt_code"] == "KS"
    assert strip_area("등촌동성원", "등촌동") == "성원" and strip_area("등촌동성", "등촌동") == "성"
    assert strip_area("보문삼성", "보문동3가") == "삼성" and strip_area("등촌동", "등촌동") == "등촌동"
    assert name_sim("하이", "신당약수하이츠") == 0.9 and name_sim("하이", "신당약수하이츠", min_contain=4) < 0.5


def test_rental_only_candidate_is_used_when_nothing_else():
    trades = trades_frame([
        {"apt_id": "T1", "umd_cd": "13300", "apt_name": "정릉하늘마루", "bonbun": 10, "road_name": "가로", "road_bonbun": 1, "build_year": 2019},
    ])
    kapt = kapt_frame([
        {"kapt_code": "R1", "kapt_name": "청신호 행복주택 정릉하늘마루", "umd_cd": "13300", "bonbun": 10, "road_name": "가로", "road_bonbun": 1,
         "households": 50, "use_date": "20190101", "sale_type": "임대"},
    ])
    m = match_kapt(trade_directory(trades), kapt)
    assert m["kapt_code"].tolist() == ["R1"] and m["rental_added"].tolist() == [0]
