#!/usr/bin/env python3
"""1단계: 매매·전월세 API를 1건씩 호출해 응답 필드를 확인하고 docs/api_fields.md 를 만든다.

버전 이력
- v1 (2026-12-14): 최초 작성.
  · 강남구(11680) 최근 확정 월을 numOfRows=1 로 1건 호출 → 응답 원문을 docs/samples/ 에 저장
  · pageNo=2, numOfRows=1 로 페이지 동작 확인 (전월세 API는 상세 페이지에 페이지 파라미터 설명이 없음)
  · 같은 달 전체와 수집 시작 월(11년 전) 전체를 받아 필드별 채움률·값 분포를 조사

실행: python3 scripts/probe_api_v1.py
인증키: 환경변수 DATA_GO_KR_SERVICE_KEY (없으면 프로젝트 루트 .env)
호출 수: API별 약 4~6회
"""
from __future__ import annotations

import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.api_client import ApiError, RtmsClient, parse_response  # noqa: E402
from data_pipeline.fields import FIELDS_BY_KIND  # noqa: E402
from data_pipeline.settings import (  # noqa: E402
    DOCS_DIR, ROOT, get_service_key, load_config, mask_secret, now_kst,
)

PROBE_LAWD = "11680"          # 강남구
PROBE_LAWD_NAME = "강남구"
KIND_TITLES = {"trade": "매매", "rent": "전월세"}
CATEGORICAL_LIMIT = 8         # 값 종류가 이 이하이면 값 분포를 문서에 적는다


def shift_month(ym: str, delta: int) -> str:
    y, m = int(ym[:4]), int(ym[4:])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}{idx % 12 + 1:02d}"


def raw_call(url: str, key: str, lawd: str, ymd: str, page_no: int, rows: int, tries: int = 4) -> tuple[int, bytes]:
    """응답 원문이 필요해 requests로 직접 호출한다. 연결 끊김은 몇 번 다시 시도한다."""
    params = {"serviceKey": key, "LAWD_CD": lawd, "DEAL_YMD": ymd, "pageNo": page_no, "numOfRows": rows}
    for attempt in range(tries):
        try:
            resp = requests.get(url, params=params, timeout=60)
            return resp.status_code, resp.content
        except requests.RequestException as exc:
            if attempt == tries - 1:
                raise RuntimeError(mask_secret(f"호출 실패({tries}회 시도): {exc}")) from None
            wait = 2 * (2 ** attempt)
            print(mask_secret(f"  연결 오류, {wait}초 후 재시도: {exc}"))
            time.sleep(wait)
    raise AssertionError("unreachable")


def profile(items: list[dict[str, str]]) -> dict[str, dict]:
    """필드별 채움률, 값 종류 수, 상위 값."""
    counters: dict[str, Counter] = defaultdict(Counter)
    for it in items:
        for k, v in it.items():
            counters[k][v] += 1
    out = {}
    n = len(items) or 1
    for k, c in counters.items():
        filled = sum(cnt for v, cnt in c.items() if v != "")
        out[k] = {
            "fill": filled / n,
            "distinct": len([v for v in c if v != ""]),
            "top": [(v, cnt) for v, cnt in c.most_common(CATEGORICAL_LIMIT + 1)],
        }
    return out


def probe_kind(kind: str, url: str, key: str, client: RtmsClient, recent_ym: str, old_ym: str) -> dict:
    res: dict = {"kind": kind, "url": url, "recent_ym": recent_ym, "old_ym": old_ym, "ok": False}
    samples_dir = DOCS_DIR / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)

    # 1) 1건 호출 + 원문 저장
    status, body = raw_call(url, key, PROBE_LAWD, recent_ym, 1, 1)
    res["raw_calls"] = 1
    res["http_status"] = status
    sample_path = samples_dir / f"{kind}_sample.xml"
    sample_path.write_text(mask_secret(body.decode("utf-8", "replace")), encoding="utf-8")
    res["sample_path"] = sample_path.relative_to(ROOT).as_posix()
    try:
        first = parse_response(body, status)
    except ApiError as exc:
        res["error_type"] = type(exc).__name__
        res["error"] = str(exc)
        return res
    if not first.items:
        res["error_type"] = "NoData"
        res["error"] = f"{recent_ym} 자료가 0건이라 필드를 확인할 수 없음"
        return res
    res["ok"] = True
    res["result_code"], res["result_msg"] = first.result_code, first.result_msg
    res["total_count"] = first.total_count
    res["field_order"] = list(first.items[0].keys())
    res["sample"] = first.items[0]

    # 2) 페이지 동작 확인
    _, body2 = raw_call(url, key, PROBE_LAWD, recent_ym, 2, 1)
    res["raw_calls"] += 1
    try:
        second = parse_response(body2, 200)
        res["page2_differs"] = bool(second.items) and second.items[0] != first.items[0]
        res["page2_count"] = len(second.items)
    except ApiError as exc:
        res["page2_error"] = str(exc)

    # 3) 같은 달 전체 / 4) 수집 시작 월 전체 → 채움률
    for label, ym in (("recent", recent_ym), ("old", old_ym)):
        try:
            month = client.fetch_month(kind, PROBE_LAWD, ym, 1000)
            res[f"{label}_n"] = month.total_count
            res[f"{label}_calls"] = month.calls
            res[f"{label}_profile"] = profile(month.items)
            if label == "recent":
                res["recent_items"] = month.items
        except ApiError as exc:
            res[f"{label}_error"] = str(exc)
    return res


def fmt_pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f}%"


def esc(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_kind(res: dict, title: str, data_id: str) -> list[str]:
    kind = res["kind"]
    spec = FIELDS_BY_KIND[kind]
    name = KIND_TITLES[kind]
    lines = [f"## {name}: {title} ({data_id})", "", f"- 호출 주소: `{res['url']}`"]
    if not res["ok"]:
        lines += [
            f"- **상태: 확인 실패** — HTTP {res.get('http_status')} / `{res.get('error_type')}`",
            f"- 응답: `{esc(res.get('error', ''))}`",
            f"- 응답 원문: `{res['sample_path']}`",
            "",
        ]
        if "NOT_REGISTERED" in res.get("error", ""):
            lines += [
                "> 이 인증키로 이 API의 **활용신청이 되어 있지 않거나, 승인 후 반영 전**이다.",
                f"> 공공데이터포털에서 \"{title}\"({data_id}) 활용신청 → 승인 후 `python3 scripts/probe_api_v1.py`를 다시 실행하면 이 절이 채워진다.",
                "",
            ]
        lines += ["### 예상 필드 (미확인)", "", "| 필드 | 예상 의미 | 정규화 컬럼 |", "|---|---|---|"]
        for tag, fs in spec.items():
            lines.append(f"| `{tag}` | {esc(fs.label)} | `{fs.column}` |")
        return lines + [""]

    rp, op = res.get("recent_profile", {}), res.get("old_profile", {})
    lines += [
        f"- 상태: **정상** (resultCode `{res['result_code']}`, resultMsg `{res['result_msg']}`)",
        f"- 확인 호출: {PROBE_LAWD_NAME}({PROBE_LAWD}) {res['recent_ym']}, numOfRows=1 → 1건 수신, totalCount {res['total_count']}",
        f"- 페이지 동작: pageNo=2, numOfRows=1 → "
        + ("다른 1건 수신 (**pageNo·numOfRows 동작함**)" if res.get("page2_differs") else f"확인 필요 ({res.get('page2_error', res.get('page2_count'))})"),
        f"- 채움률 조사: {res['recent_ym']} 전체 {res.get('recent_n', '-')}건, "
        f"{res['old_ym']} 전체 {res.get('old_n', res.get('old_error', '-'))}건 ({PROBE_LAWD_NAME})",
        f"- 응답 원문(1건): `{res['sample_path']}`",
        "",
        f"| 필드 | 의미(해석) | 예시 값 | 채움률 {res['recent_ym']} | 채움률 {res['old_ym']} | 정규화 컬럼 | 비고 |",
        "|---|---|---|---|---|---|---|",
    ]
    order = [t for t in spec if t in res["field_order"]] + [t for t in res["field_order"] if t not in spec]
    for tag in order:
        fs = spec.get(tag)
        label = fs.label if fs else "**사전에 없는 필드 — 의미 확인 필요**"
        col = f"`{fs.column}`" if fs else "-"
        note = fs.note if fs else ""
        sample = res["sample"].get(tag, "")
        lines.append(
            f"| `{tag}` | {esc(label)} | {esc(sample) if sample else '(빈 값)'} | "
            f"{fmt_pct(rp.get(tag, {}).get('fill'))} | {fmt_pct(op.get(tag, {}).get('fill') if op else None)} | {col} | {esc(note)} |"
        )
    missing = [t for t in spec if t not in res["field_order"]]
    if missing:
        lines += ["", "응답에 없던 예상 필드: " + ", ".join(f"`{t}`" for t in missing)]

    # 범주형 값 분포
    lines += ["", f"### 값 관찰 ({PROBE_LAWD_NAME} {res['recent_ym']} 전체 기준)", ""]
    for tag in order:
        p = rp.get(tag)
        if not p or p["distinct"] == 0 or p["distinct"] > CATEGORICAL_LIMIT:
            continue
        dist = ", ".join(f"`{v or '(빈 값)'}` {c}건" for v, c in p["top"])
        lines.append(f"- `{tag}`: {dist}")

    # 단지 식별자 점검
    items = res.get("recent_items") or []
    if items and "aptSeq" in res["field_order"]:
        combos = defaultdict(set)
        for it in items:
            combos[it.get("aptSeq", "")].add((it.get("umdNm"), it.get("jibun"), it.get("aptNm")))
        multi = sum(1 for v in combos.values() if len(v) > 1)
        lines += [
            "",
            "### 단지 식별",
            "",
            f"- 응답에 단지 일련번호 `aptSeq`가 있다 → **단지 ID로 `aptSeq`를 쓴다**.",
            f"- 표본 {len(items)}건에서 단지 {len(combos)}곳, (법정동, 지번, 단지명) 조합이 2개 이상인 aptSeq: {multi}곳",
        ]
    return lines + [""]


def main() -> int:
    key = get_service_key()
    if not key:
        print("DATA_GO_KR_SERVICE_KEY 환경변수가 없어 1단계를 건너뜁니다.")
        return 1
    cfg = load_config("collect")
    now = now_kst()
    this_ym = f"{now:%Y%m}"
    recent_ym = shift_month(this_ym, -3)                        # 신고 지연을 피한 최근 확정 월
    old_ym = shift_month(this_ym, -(cfg["period"]["months_back"] - 1))  # 수집 시작 월
    client = RtmsClient(key, {k: v["url"] for k, v in cfg["apis"].items()}, delay=0.2, max_retries=2)

    results = {}
    for kind in ("trade", "rent"):
        print(f"[{kind}] 확인 중...")
        results[kind] = probe_kind(kind, cfg["apis"][kind]["url"], key, client, recent_ym, old_ym)
        r = results[kind]
        print(f"[{kind}] {'정상' if r['ok'] else '실패: ' + r.get('error', '')}")

    lines = [
        "# 실거래가 API 응답 필드 매핑",
        "",
        f"> 자동 생성: `python3 scripts/probe_api_v1.py` · 생성 시각 {now:%Y-%m-%d %H:%M} KST · 이번 실행 호출 수 "
        + ", ".join(f"{KIND_TITLES[k]} {client.calls[k] + results[k]['raw_calls']}회" for k in results),
        "> 상세 페이지에 출력 명세가 없어 **의미는 실제 응답 값과 필드명으로 해석**했다. 사전 정의: `data_pipeline/fields.py`",
        "",
        "## 공통 사항",
        "",
        "- 요청 파라미터: `serviceKey`, `LAWD_CD`(법정동코드 앞 5자리), `DEAL_YMD`(계약년월 YYYYMM), `pageNo`, `numOfRows`",
        "- 응답: XML(UTF-8). 정상이면 `response/header/resultCode`=`000`, `resultMsg`=`OK`, 거래는 `response/body/items/item`, 건수는 `body/totalCount`",
        "- 오류 응답은 형태가 다르다: `OpenAPI_ServiceResponse/cmmMsgHeader/{errMsg, returnAuthMsg, returnReasonCode}`",
        "  - 관측: 키 없음 → `SERVICE_KEY_IS_NULL` (HTTP 401, code 20) / 활용신청 안 된 키 → `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` (HTTP 403, code 30)",
        "- 금액은 `335,000`처럼 **쉼표가 든 만원 단위 문자열**이다 → 쉼표를 지우고 정수(만원)로 바꾼다.",
        "- 빈 값은 공백 한 칸(`\" \"`)으로 오는 필드가 있다 → 앞뒤 공백을 지워 빈 문자열로 다룬다(수집 단계에서 처리).",
        "- 페이지 크기: `numOfRows=1000` 요청 시 노원구 2020-07 거래 972건을 한 번에 받음(2026-12-14). 수집은 1000건 단위로 넘긴다.",
        "- 인증키: 새 형식(64자리 16진수) 키는 인코딩/디코딩 값이 같다. 코드는 키를 `params`로 넘겨 인코딩을 한 번만 한다.",
        "",
    ]
    for kind in ("trade", "rent"):
        api = cfg["apis"][kind]
        lines += render_kind(results[kind], api["title"], api["data_go_kr_id"])

    lines += [
        "## 정제 규칙 (수집 → 정제 단계에서 적용)",
        "",
        "- 해제 거래: 매매 `cdealType`=`O` 인 행은 집계에서 뺀다 (원본에는 남겨 둔다).",
        "- 직거래: `dealingGbn`=`직거래`로 표시해 두고, 기본 집계 포함 여부는 설정(config)으로 둔다. "
        "옛 자료는 이 값이 비어 있어 중개/직거래를 구분할 수 없다.",
        "- 토지임대부: `landLeaseholdGbn`=`Y` 인 단지는 토지 가격이 빠진 가격이라 일반 단지와 따로 다룬다.",
        "- 계약일: `dealYear`·`dealMonth`·`dealDay`를 합쳐 날짜로 만든다.",
        "- 단지 ID: 매매는 `aptSeq`. 전월세에 `aptSeq`가 없으면 시군구코드 + 법정동 + 지번 + 단지명 조합으로 매매 단지와 맞춘다.",
        "",
    ]
    out = DOCS_DIR / "api_fields.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"작성: {out.relative_to(ROOT)}")
    return 0 if all(r["ok"] for r in results.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
