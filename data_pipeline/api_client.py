"""공공데이터포털 API 호출 클라이언트 (실거래가: XML, 공동주택 단지 정보: JSON).

- 인증키는 호출하는 쪽에서 settings.get_service_key()로 받아 넘긴다 (환경변수 전용).
- 키는 requests의 params로 넘겨 URL 인코딩을 한 번만 하게 한다.
  이미 인코딩된 키(%2B, %2F, %3D 포함)를 넣으면 이중 인코딩되므로 생성 시 막는다.
- 응답 XML은 두 형태가 있다.
  1) 정상:   <response><header><resultCode>000</resultCode>... <body><items><item>...
  2) 게이트웨이 오류: <OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>... (HTTP 401/403 등)
- 오류는 성격별 예외로 나눈다: 인증/권한(재시도 무의미), 일일 한도 초과, 요청 오류, 일시 오류(재시도).
- JSON API도 게이트웨이 오류(키 미등록, 한도 초과 등)는 XML로 오므로 같은 분류를 쓴다.
"""
from __future__ import annotations

import json
import logging
import math
import random
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field

import requests

from .settings import mask_secret

log = logging.getLogger(__name__)

SUCCESS_CODES = {"000", "00", "0"}

# 공공데이터포털 공통 오류 코드 (returnReasonCode / resultCode)
AUTH_CODES = {12, 20, 21, 30, 31, 32, 33}   # 서비스 없음, 접근 거부, 키 미등록·만료·IP 미등록 등
QUOTA_CODES = {22}                           # 일일 호출 한도 초과
REQUEST_CODES = {10, 11}                     # 잘못된 / 빠진 요청 파라미터
NODATA_CODES = {3}                           # 데이터 없음
AUTH_MESSAGES = {
    "SERVICE_KEY_IS_NULL",
    "SERVICE_KEY_IS_NOT_REGISTERED_ERROR",
    "SERVICE_ACCESS_DENIED_ERROR",
    "TEMPORARILY_DISABLE_THE_SERVICEKEY_ERROR",
    "DEADLINE_HAS_EXPIRED_ERROR",
    "UNREGISTERED_IP_ERROR",
    "UNSIGNED_CALL_ERROR",
    "NO_OPENAPI_SERVICE_ERROR",
}
QUOTA_MESSAGES = {"LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR"}


class ApiError(Exception):
    """API 오류 공통 부모."""

    def __init__(self, message: str, code: str = "", http_status: int | None = None):
        super().__init__(mask_secret(message))
        self.code = code
        self.http_status = http_status


class ApiAuthError(ApiError):
    """키 미설정·미등록(활용신청 안 됨)·권한 없음. 재시도해도 소용없다."""


class ApiQuotaError(ApiError):
    """일일 호출 한도 초과. 다음 날 이어서 받는다."""


class ApiRequestError(ApiError):
    """요청 파라미터 오류. 코드를 고쳐야 한다."""


class ApiTransientError(ApiError):
    """일시 오류(네트워크, 서버 오류, 초당 한도 등). 재시도 대상."""


@dataclass
class Page:
    items: list[dict[str, str]]
    total_count: int
    page_no: int
    num_of_rows: int
    result_code: str
    result_msg: str


@dataclass
class MonthResult:
    items: list[dict[str, str]]
    total_count: int
    calls: int
    num_of_rows: int


def _to_int(text: str | None, default: int = 0) -> int:
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return default


def _classify(code: str, message: str, http_status: int | None) -> ApiError:
    """오류 코드/메시지를 예외 종류로 바꾼다."""
    num = _to_int(code, -1)
    text = f"{message} (code={code}, http={http_status})"
    if message in AUTH_MESSAGES or num in AUTH_CODES:
        return ApiAuthError(text, code, http_status)
    if message in QUOTA_MESSAGES or num in QUOTA_CODES:
        return ApiQuotaError(text, code, http_status)
    if num in REQUEST_CODES:
        return ApiRequestError(text, code, http_status)
    return ApiTransientError(text, code, http_status)


def parse_response(content: bytes, http_status: int | None = None) -> Page:
    """응답 본문(XML)을 Page로 바꾼다. 오류 응답이면 알맞은 예외를 던진다."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        snippet = content[:200].decode("utf-8", "replace")
        raise ApiTransientError(f"XML 파싱 실패: {exc}; 본문 앞부분: {snippet!r}", http_status=http_status)

    if root.tag == "OpenAPI_ServiceResponse":
        header = root.find("cmmMsgHeader")
        msg = (header.findtext("errMsg") if header is not None else "") or ""
        auth_msg = (header.findtext("returnAuthMsg") if header is not None else "") or ""
        code = (header.findtext("returnReasonCode") if header is not None else "") or ""
        err = _classify(code.strip(), msg.strip(), http_status)
        err.args = (mask_secret(f"{msg.strip()} / {auth_msg.strip()} (code={code.strip()}, http={http_status})"),)
        raise err

    if root.tag != "response":
        raise ApiTransientError(f"알 수 없는 응답 루트 태그: {root.tag}", http_status=http_status)

    code = (root.findtext("header/resultCode") or "").strip()
    msg = (root.findtext("header/resultMsg") or "").strip()
    if code not in SUCCESS_CODES:
        if _to_int(code, -1) in NODATA_CODES:
            return Page([], 0, 1, 0, code, msg)
        raise _classify(code, msg, http_status)

    items = []
    for item in root.findall("body/items/item"):
        # 빈 값이 공백 한 칸(" ")으로 오는 필드가 있어 앞뒤 공백을 지운다
        items.append({child.tag: (child.text or "").strip() for child in item})
    return Page(
        items=items,
        total_count=_to_int(root.findtext("body/totalCount")),
        page_no=_to_int(root.findtext("body/pageNo"), 1),
        num_of_rows=_to_int(root.findtext("body/numOfRows")),
        result_code=code,
        result_msg=msg,
    )


def parse_json_response(content: bytes, http_status: int | None = None) -> dict:
    """JSON 응답의 response.body를 돌려준다. 오류 응답이면 알맞은 예외를 던진다.

    - 정상: {"response": {"header": {"resultCode": "00", ...}, "body": {...}}}
    - 표준데이터 오픈API(학교 위치 등): {"header": {...}, "body": {...}} (response 없이)
    - 데이터 없음(resultCode 03)은 빈 dict
    - 게이트웨이 오류(OpenAPI_ServiceResponse)는 XML로도, JSON으로도 온다. 둘 다 같은 기준으로 분류한다.
    """
    if content.lstrip().startswith(b"<"):
        parse_response(content, http_status)  # 오류 XML이면 여기서 성격별 예외
        raise ApiTransientError("JSON 대신 XML 응답을 받았습니다", http_status=http_status)
    try:
        data = json.loads(content)
    except ValueError as exc:
        snippet = content[:200].decode("utf-8", "replace")
        raise ApiTransientError(f"JSON 파싱 실패: {exc}; 본문 앞부분: {snippet!r}", http_status=http_status)
    if isinstance(data, dict) and isinstance(data.get("OpenAPI_ServiceResponse"), dict):
        # 게이트웨이 오류가 JSON으로 오는 경우 (예: HTTP_ERROR, 코드 04)
        header = data["OpenAPI_ServiceResponse"].get("cmmMsgHeader") or {}
        msg = str(header.get("errMsg") or "").strip()
        code = str(header.get("returnReasonCode") or "").strip()
        err = _classify(code, msg, http_status)
        err.args = (mask_secret(f"{msg} / {str(header.get('returnAuthMsg') or '').strip()} (code={code}, http={http_status})"),)
        raise err
    resp = data.get("response") if isinstance(data, dict) else None
    if resp is None and isinstance(data, dict) and ("header" in data or "body" in data):
        # 표준데이터 오픈API(api.data.go.kr)는 response 없이 header·body가 맨 위에 온다
        resp = data
    if not isinstance(resp, dict):
        raise ApiTransientError(f"알 수 없는 JSON 응답 형태: {str(data)[:200]}", http_status=http_status)
    header = resp.get("header")
    if isinstance(header, dict):
        code = str(header.get("resultCode") or "").strip()
        msg = str(header.get("resultMsg") or "").strip()
        if code not in SUCCESS_CODES:
            if _to_int(code, -1) in NODATA_CODES:
                return {}
            raise _classify(code, msg, http_status)
    elif "body" not in resp:
        raise ApiTransientError(f"header·body가 없는 JSON 응답: {str(data)[:200]}", http_status=http_status)
    body = resp.get("body")
    return body if isinstance(body, dict) else {}


@dataclass
class _ClientBase:
    """공통: 인증키 확인, 스레드별 세션, 호출 수 세기, 일시 오류 재시도."""

    service_key: str
    urls: dict[str, str]                 # 종류 → 호출 주소
    timeout: float = 60
    max_retries: int = 5
    backoff_base: float = 2.0
    delay: float = 0.0
    calls: Counter = field(default_factory=Counter)   # 종류별 실제 HTTP 호출 수 (재시도 포함)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _local: threading.local = field(default_factory=threading.local, repr=False)

    def __post_init__(self) -> None:
        if not self.service_key:
            raise ApiAuthError("인증키가 없습니다. 환경변수 DATA_GO_KR_SERVICE_KEY를 설정하세요.")
        if any(token in self.service_key for token in ("%2B", "%2F", "%3D", "%2b", "%2f", "%3d")):
            raise ApiAuthError(
                "인증키가 이미 URL 인코딩된(Encoding) 형태로 보입니다. "
                "이중 인코딩을 막기 위해 일반 인증키(Decoding)를 넣어 주세요."
            )

    def _session(self) -> requests.Session:
        sess = getattr(self._local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers["User-Agent"] = "seoul-apt-pipeline/0.1"
            self._local.session = sess
        return sess

    def _count(self, kind: str) -> None:
        with self._lock:
            self.calls[kind] += 1

    def _request(self, kind: str, params: dict, parse, tag: str):
        """한 번 요청하고 parse(본문, HTTP 상태)의 결과를 돌려준다. 일시 오류는 지수 백오프로 재시도한다."""
        url = self.urls[kind]
        params = {"serviceKey": self.service_key, **params}
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            if self.delay:
                time.sleep(self.delay)
            self._count(kind)
            try:
                resp = self._session().get(url, params=params, timeout=self.timeout)
                # 오류 응답이면 parse가 성격별 예외를 던진다 (HTTP 401/403/429/5xx 포함)
                result = parse(resp.content, resp.status_code)
                if resp.status_code != 200:
                    raise ApiTransientError(f"HTTP {resp.status_code}", http_status=resp.status_code)
                return result
            except (ApiAuthError, ApiQuotaError, ApiRequestError):
                raise
            except (requests.RequestException, ApiTransientError) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                wait = self.backoff_base * (2 ** attempt) + random.uniform(0, 1)
                log.warning(mask_secret(f"{tag} 일시 오류, {wait:.0f}초 후 재시도 ({attempt + 1}/{self.max_retries}): {exc}"))
                time.sleep(wait)
        raise ApiTransientError(f"{tag} 재시도 {self.max_retries}회 후에도 실패: {last_error}")


@dataclass
class JsonApiClient(_ClientBase):
    """JSON으로 응답하는 API(공동주택 단지 목록·기본·상세 정보) 클라이언트. 여러 스레드에서 같이 써도 된다."""

    def get(self, kind: str, params: dict, tag: str = "") -> dict:
        """한 번 호출해 response.body를 돌려준다."""
        return self._request(kind, params, parse_json_response, tag or f"[{kind}]")


@dataclass
class RtmsClient(_ClientBase):
    """실거래가 API 클라이언트 (XML). 여러 스레드에서 같이 써도 된다(requests.Session은 스레드별로 만든다)."""

    def fetch_page(self, kind: str, lawd_cd: str, deal_ymd: str, page_no: int = 1, num_of_rows: int = 1000) -> Page:
        """한 페이지를 받는다. 일시 오류는 지수 백오프로 재시도한다."""
        params = {"LAWD_CD": lawd_cd, "DEAL_YMD": deal_ymd, "pageNo": page_no, "numOfRows": num_of_rows}
        return self._request(kind, params, parse_response, f"[{kind} {lawd_cd} {deal_ymd} p{page_no}]")

    def fetch_month(self, kind: str, lawd_cd: str, deal_ymd: str, num_of_rows: int = 1000) -> MonthResult:
        """한 구·한 달의 전체 거래를 페이지를 넘겨 가며 받는다. 받은 건수가 totalCount와 다르면 일시 오류로 본다."""
        calls = 0
        first = self.fetch_page(kind, lawd_cd, deal_ymd, 1, num_of_rows)
        calls += 1
        total = first.total_count
        items = list(first.items)
        page_size = num_of_rows

        # 서버가 요청한 numOfRows보다 적게 돌려주면(상한이 있으면) 실제 크기로 처음부터 다시 나눈다
        if total > len(items) and 0 < len(items) < num_of_rows:
            page_size = len(items)
            log.warning(f"[{kind} {lawd_cd} {deal_ymd}] 페이지당 최대 {page_size}건으로 보임 → 페이지 크기 조정")
            first = self.fetch_page(kind, lawd_cd, deal_ymd, 1, page_size)
            calls += 1
            items = list(first.items)

        pages = max(1, math.ceil(total / page_size)) if total else 1
        for page_no in range(2, pages + 1):
            page = self.fetch_page(kind, lawd_cd, deal_ymd, page_no, page_size)
            calls += 1
            items.extend(page.items)

        if len(items) != total:
            raise ApiTransientError(
                f"[{kind} {lawd_cd} {deal_ymd}] 건수 불일치: totalCount={total}, 받은 건수={len(items)}"
            )
        return MonthResult(items=items, total_count=total, calls=calls, num_of_rows=page_size)
