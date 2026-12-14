"""api_client 단위 테스트: 응답 파싱, 오류 분류, 페이지 넘김, 재시도.

네트워크를 쓰지 않는다. 가짜 세션이 XML을 돌려준다 (로직 검증용 고정 값).
"""
from __future__ import annotations

from pathlib import Path

import pytest
import requests

from data_pipeline.api_client import (
    ApiAuthError, ApiQuotaError, ApiTransientError, RtmsClient, parse_response,
)
from data_pipeline.settings import mask_secret

ROOT = Path(__file__).resolve().parents[2]


def ok_xml(items: list[dict], total: int, page: int = 1, rows: int = 10) -> bytes:
    body = "".join("<item>" + "".join(f"<{k}>{v}</{k}>" for k, v in it.items()) + "</item>" for it in items)
    return (
        '<?xml version="1.0" encoding="utf-8"?><response><header><resultCode>000</resultCode>'
        f"<resultMsg>OK</resultMsg></header><body><items>{body}</items><numOfRows>{rows}</numOfRows>"
        f"<pageNo>{page}</pageNo><totalCount>{total}</totalCount></body></response>"
    ).encode()


def gw_error(msg: str, code: int) -> bytes:
    return (
        "<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>"
        f"{msg}</errMsg><returnAuthMsg>x</returnAuthMsg><returnReasonCode>{code}</returnReasonCode>"
        "</cmmMsgHeader></OpenAPI_ServiceResponse>"
    ).encode()


def test_parse_real_trade_sample():
    page = parse_response((ROOT / "docs/samples/trade_sample.xml").read_bytes(), 200)
    assert page.result_code == "000"
    assert page.total_count > 0 and len(page.items) == 1
    item = page.items[0]
    assert item["dealAmount"].replace(",", "").isdigit()
    assert item["cdealType"] == ""  # 공백 한 칸 → 빈 문자열
    assert item["aptSeq"].startswith(item["sggCd"] + "-")


@pytest.mark.parametrize(
    "msg,code,exc",
    [
        ("SERVICE_KEY_IS_NULL", 20, ApiAuthError),
        ("SERVICE_KEY_IS_NOT_REGISTERED_ERROR", 30, ApiAuthError),
        ("LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR", 22, ApiQuotaError),
        ("LIMITED_NUMBER_OF_SERVICE_REQUESTS_PER_SECOND_EXCEEDS_ERROR", 23, ApiTransientError),
        ("APPLICATION_ERROR", 1, ApiTransientError),
    ],
)
def test_gateway_errors_are_classified(msg, code, exc):
    with pytest.raises(exc):
        parse_response(gw_error(msg, code), 403)


def test_non_xml_is_transient():
    with pytest.raises(ApiTransientError):
        parse_response(b"<html>Bad Gateway</html", 502)


def test_nodata_result_code_returns_empty_page():
    xml = b"<response><header><resultCode>03</resultCode><resultMsg>NODATA_ERROR</resultMsg></header></response>"
    page = parse_response(xml, 200)
    assert page.items == [] and page.total_count == 0


def test_mask_secret(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "abc+/=123")
    text = "url?serviceKey=abc%2B%2F%3D123&LAWD_CD=1 raw abc+/=123"
    masked = mask_secret(text)
    assert "abc" not in masked and "123&" not in masked


def test_encoded_key_is_rejected():
    with pytest.raises(ApiAuthError):
        RtmsClient("abc%2Bdef", {"trade": "http://x"})


class FakeResponse:
    def __init__(self, content: bytes, status: int = 200):
        self.content = content
        self.status_code = status


class FakeSession:
    """요청 파라미터에 따라 응답을 돌려주는 가짜 세션."""

    def __init__(self, handler):
        self.handler = handler
        self.requests = []

    def get(self, url, params=None, timeout=None):
        self.requests.append(dict(params))
        return self.handler(params)


def make_client(handler, **kw) -> tuple[RtmsClient, FakeSession]:
    client = RtmsClient("k" * 64, {"trade": "http://fake"}, backoff_base=0, **kw)
    sess = FakeSession(handler)
    client._local.session = sess
    return client, sess


def dataset(n: int) -> list[dict]:
    return [{"aptSeq": "11680-1", "dealAmount": f"{i:,}", "seq": str(i)} for i in range(n)]


def paged_handler(data: list[dict], cap: int | None = None):
    def handler(params):
        rows = int(params["numOfRows"])
        if cap:
            rows = min(rows, cap)
        page = int(params["pageNo"])
        chunk = data[(page - 1) * rows : page * rows]
        return FakeResponse(ok_xml(chunk, len(data), page, rows))
    return handler


def test_fetch_month_paginates():
    data = dataset(2350)
    client, sess = make_client(paged_handler(data))
    res = client.fetch_month("trade", "11680", "202001", num_of_rows=1000)
    assert res.total_count == 2350 and len(res.items) == 2350
    assert [it["seq"] for it in res.items] == [str(i) for i in range(2350)]
    assert res.calls == 3 and client.calls["trade"] == 3


def test_fetch_month_adapts_to_server_page_cap():
    data = dataset(250)
    client, sess = make_client(paged_handler(data, cap=100))
    res = client.fetch_month("trade", "11680", "202001", num_of_rows=1000)
    assert len(res.items) == 250 and res.num_of_rows == 100
    assert len({it["seq"] for it in res.items}) == 250


def test_fetch_month_count_mismatch_is_transient():
    def handler(params):
        return FakeResponse(ok_xml(dataset(5), total=7))
    client, _ = make_client(handler, max_retries=0)
    with pytest.raises(ApiTransientError):
        client.fetch_month("trade", "11680", "202001", num_of_rows=1000)


def test_transient_errors_are_retried_then_succeed():
    calls = {"n": 0}

    def handler(params):
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.ConnectionError("reset serviceKey=" + "k" * 64)
        if calls["n"] == 2:
            return FakeResponse(b"<html>busy</html>", 503)
        return FakeResponse(ok_xml(dataset(3), 3))
    client, _ = make_client(handler, max_retries=3)
    page = client.fetch_page("trade", "11680", "202001")
    assert len(page.items) == 3 and calls["n"] == 3


def test_auth_error_is_not_retried():
    calls = {"n": 0}

    def handler(params):
        calls["n"] += 1
        return FakeResponse(gw_error("SERVICE_KEY_IS_NOT_REGISTERED_ERROR", 30), 403)
    client, _ = make_client(handler, max_retries=5)
    with pytest.raises(ApiAuthError):
        client.fetch_page("trade", "11680", "202001")
    assert calls["n"] == 1


def test_exhausted_retries_message_has_no_key():
    def handler(params):
        raise requests.ConnectionError("https://x/?serviceKey=" + "k" * 64 + "&LAWD_CD=1")
    client, _ = make_client(handler, max_retries=1)
    with pytest.raises(ApiTransientError) as info:
        client.fetch_page("trade", "11680", "202001")
    assert "k" * 64 not in str(info.value)
