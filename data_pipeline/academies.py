"""학원·교습소 위치 정리 (학군 지표): 나이스 교육정보 개방포털 학원교습소정보(acaInsTiInfo). 설명은 docs/school_zone.md

- 인증키는 환경 변수 NEIS_API_KEY로만 읽고 로그·파일에 남기지 않는다.
- 응답 형태: {"acaInsTiInfo": [{"head": [{"list_total_count": N}, {"RESULT": {...}}]}, {"row": [...]}]}
  자료가 없으면 {"RESULT": {"CODE": "INFO-200", ...}}가 맨 위에 온다.
- 좌표가 없다. 도로명주소(FA_RDNMA)와 상세주소 괄호 안의 법정동(FA_RDNDA "(대치동, 은마상가)")만 있다.
"""
from __future__ import annotations

import logging
import os
import re
import time

import pandas as pd
import requests

from .settings import load_dotenv

log = logging.getLogger(__name__)

KEY_ENV = "NEIS_API_KEY"


def get_neis_key() -> str | None:
    load_dotenv()
    key = os.environ.get(KEY_ENV, "").strip()
    return key or None


class NeisError(RuntimeError):
    pass


def parse_neis(body: dict, service: str) -> tuple[int, list[dict]]:
    """응답 → (전체 건수, 행). 자료 없음(INFO-200)은 (0, [])."""
    if service not in body:
        res = body.get("RESULT") or {}
        if res.get("CODE") == "INFO-200":
            return 0, []
        raise NeisError(f"{res.get('CODE')}: {res.get('MESSAGE')}")
    head, rows = body[service][0]["head"], body[service][1]["row"]
    total = int(head[0]["list_total_count"])
    res = head[1]["RESULT"]
    if res.get("CODE") != "INFO-000":
        raise NeisError(f"{res.get('CODE')}: {res.get('MESSAGE')}")
    return total, rows


def fetch_all(url: str, service: str, key: str, params: dict, page_size: int = 1000,
              delay: float = 0.2, tries: int = 4) -> list[dict]:
    """모든 페이지를 받는다. 일시 오류는 몇 번 다시 묻는다."""
    out: list[dict] = []
    page, total = 1, None
    sess = requests.Session()
    while total is None or len(out) < total:
        q = {"KEY": key, "Type": "json", "pIndex": page, "pSize": page_size, **params}
        for t in range(tries):
            try:
                r = sess.get(url, params=q, timeout=60)
                r.raise_for_status()
                total_now, rows = parse_neis(r.json(), service)
                break
            except (requests.RequestException, ValueError) as exc:
                if t == tries - 1:
                    raise NeisError(f"{page}쪽 실패: {type(exc).__name__}") from None
                time.sleep(2 ** t)
        total = total_now if total is None else total
        if not rows:
            break
        out.extend(rows)
        log.info(f"  {page}쪽 · {len(out):,}/{total:,}건")
        page += 1
        time.sleep(delay)
    return out


PAREN_RE = re.compile(r"\(([^()]*)\)")


def dong_from_detail(detail: str | None) -> str | None:
    """상세주소 괄호의 첫 항목이 '…동'·'…가'면 법정동으로 본다.

    예: ', 3층 (개포동, 삼성빌딩)' → '개포동', '(대치동) 2층 217호' → '대치동'. 여러 괄호면 앞에서부터 처음 맞는 것.
    """
    if not detail:
        return None
    for g in PAREN_RE.findall(detail):
        first = g.split(",")[0].strip()
        if re.fullmatch(r"[가-힣0-9·]+(동|가)", first):
            return first
    return None


# 학군 지표에 세는 학원: 입시·검정·보습 전체와 국제화(외국어) 중 성인 과정이 아닌 것 (config/geo.yaml academies.keep)
def is_study_academy(realm: str, course: str, keep: dict) -> bool:
    if realm in keep["realms"]:
        return True
    return realm in keep.get("realms_minus_adult", []) and not any(w in (course or "") for w in keep.get("adult_words", []))


def normalize(rows: list[dict]) -> pd.DataFrame:
    """학원·교습소 표. 도로명주소에서 구·도로명·건물번호를 떼어 둔다."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    s = lambda c: df.get(c, pd.Series("", index=df.index)).fillna("").astype(str).str.strip()  # noqa: E731
    road = s("FA_RDNMA")
    # 예: "서울특별시 강남구 개포로82길 7", "… 헌릉로590길11"(띄어쓰기 빠짐), "… 남부순환로 지하 2748"
    m = road.str.extract(r"^서울(?:특별시)?\s*(?P<gu>[가-힣]+?구)\s+(?P<rn>[가-힣0-9.]+(?:로|길))\s*(?P<under>지하\s*)?(?P<mn>\d+)(?:-(?P<sl>\d+))?")
    out = pd.DataFrame({
        "aca_id": s("ACA_ASNUM"),
        "name": s("ACA_NM"),
        "kind": s("ACA_INSTI_SC_NM"),            # 학원 / 교습소
        "status": s("REG_STTUS_NM"),             # 개원 / 휴원 / 폐원 …
        "realm": s("REALM_SC_NM"),               # 입시.검정 및 보습, 예능, 외국어 …
        "course": s("LE_CRSE_NM"),               # 보습, 입시, 진학지도 …
        "capacity": pd.to_numeric(df.get("TOFOR_SMTOT"), errors="coerce"),
        "gu": m["gu"], "road_name": m["rn"], "underground": m["under"].notna(),
        "bonbun": pd.to_numeric(m["mn"], errors="coerce").astype("Int64"),
        "bubun": pd.to_numeric(m["sl"], errors="coerce").fillna(0).astype("Int64"),
        "dong": s("FA_RDNDA").map(dong_from_detail),
        "road_address": road, "detail": s("FA_RDNDA"), "zipcode": s("FA_RDNZC"),
        "established": s("ESTBL_YMD"), "loaded": s("LOAD_DTM"),
    })
    return out


def load_raw(path=None) -> tuple[dict, list[dict]]:
    """data/raw/neis/academies_B10.jsonl.gz → (메타, 행)."""
    import gzip
    import json
    from .settings import RAW_DIR, load_config
    path = path or RAW_DIR / load_config("geo")["academies"]["raw"]
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        lines = [json.loads(x) for x in fh if x.strip()]
    meta = lines[0].get("_meta", {}) if lines and "_meta" in lines[0] else {}
    return meta, [x for x in lines if "_meta" not in x]


def study_academies(df: pd.DataFrame, keep: dict) -> pd.DataFrame:
    """학군 지표에 세는 학원·교습소만, 건물 주소를 읽은 것만."""
    mask = [is_study_academy(r, c, keep) for r, c in zip(df["realm"], df["course"])]
    return df[pd.Series(mask, index=df.index) & df["bonbun"].notna() & df["gu"].notna()].copy()


def building_table(rows: list[dict] | None = None) -> pd.DataFrame:
    """건물(시군구코드|도로명|본번|부번)별 학원·교습소 수. 휴대폰 좌표 받기와 결과 합치기에 쓴다."""
    from .settings import load_config, seoul_regions
    if rows is None:
        _, rows = load_raw()
    keep = load_config("geo")["academies"]["keep"]
    df = study_academies(normalize(rows), keep)
    code = {r["name"]: str(r["code"]) for r in seoul_regions()}
    df["sig_cd"] = df["gu"].map(code)
    df = df[df["sig_cd"].notna()]
    df["bid"] = df["sig_cd"] + "|" + df["road_name"] + "|" + df["bonbun"].astype(str) + "|" + df["bubun"].astype(str)
    g = df.groupby(["bid", "sig_cd", "road_name", "bonbun", "bubun"], as_index=False).agg(
        n=("aca_id", "size"), n_hakwon=("kind", lambda s: int((s == "학원").sum())), dong=("dong", "first"))
    return g.sort_values("bid").reset_index(drop=True)
