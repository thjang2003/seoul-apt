"""위치 기준 자료(지하철역, 표고, 학교) 원본 내려받기.

- 파일 자료: 받은 파일을 data/raw/geo/ 아래에 두고, 출처·받은 시각·크기·sha256을 manifest.json에 적는다.
- 공공데이터포털 파일데이터: 상세 페이지의 "다운로드" 버튼과 같은 두 단계 요청(파일 정보 조회 → 내려받기)을 쓴다.
  인증키가 필요 없다.
- 학교 위치(표준데이터 오픈API): 인증키가 필요하다. 쪽마다 받아 jsonl로 저장한다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path

import requests

from .settings import RAW_DIR, mask_secret, now_kst

log = logging.getLogger(__name__)

GEO_RAW = RAW_DIR / "geo"
MANIFEST = GEO_RAW / "manifest.json"
USER_AGENT = "seoul-apt-pipeline/0.1"


def load_manifest(path: Path = MANIFEST) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_manifest(data: dict, path: Path = MANIFEST) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def record(rel: str, source: str, path: Path, extra: dict | None = None, manifest_path: Path = MANIFEST) -> dict:
    """받은 파일 하나를 manifest에 적는다."""
    data = load_manifest(manifest_path)
    entry = {
        "source": source,
        "fetched_at": now_kst().isoformat(timespec="seconds"),
        "bytes": path.stat().st_size,
        "sha256": sha256_of(path),
        **(extra or {}),
    }
    data[rel] = entry
    save_manifest(data, manifest_path)
    return entry


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def download(url: str, dest: Path, timeout: float = 300, session: requests.Session | None = None) -> Path:
    """URL을 dest에 받는다(임시 파일에 받은 뒤 바꿔치기). 실패하면 예외."""
    s = session or _session()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    with s.get(url, timeout=timeout, stream=True) as r:
        r.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
    os.replace(tmp, dest)
    return dest


def download_data_go_kr_file(public_data_pk: str, detail_pk: str, dest: Path, timeout: float = 120, tries: int = 4) -> dict:
    """공공데이터포털 파일데이터를 받는다. 파일 정보(이름, 수정일)를 돌려준다. 연결이 끊기면 몇 번 다시 시도한다."""
    for attempt in range(tries):
        try:
            return _download_data_go_kr_file(public_data_pk, detail_pk, dest, timeout)
        except requests.ConnectionError as exc:
            if attempt + 1 >= tries:
                raise
            wait = 3 * (attempt + 1)
            log.warning(f"공공데이터포털 연결 끊김 ({public_data_pk}), {wait}초 후 다시 시도: {exc}")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def _download_data_go_kr_file(public_data_pk: str, detail_pk: str, dest: Path, timeout: float) -> dict:
    s = _session()
    r = s.post(
        "https://www.data.go.kr/tcs/dss/selectFileDataDownload.do",
        timeout=timeout,
        data={"publicDataDetailPk": detail_pk, "publicDataPk": public_data_pk, "atchFileId": "",
              "fileDetailSn": "1", "publicDataTyCode": "PR0051"},
    )
    r.raise_for_status()
    info = json.loads(r.text)
    if not info.get("status"):
        raise RuntimeError(f"공공데이터포털 파일 정보 조회 실패 ({public_data_pk}): {str(info)[:200]}")
    meta = info.get("dataSetFileDetailInfo") or {}
    dest.parent.mkdir(parents=True, exist_ok=True)
    r2 = s.get(
        "https://www.data.go.kr/cmm/cmm/fileDownload.do",
        timeout=timeout,
        params={"atchFileId": info["atchFileId"], "fileDetailSn": info["fileDetailSn"], "dataNm": meta.get("dataNm", "")},
    )
    r2.raise_for_status()
    if r2.content.lstrip()[:1] == b"<" and b"<html" in r2.content[:500].lower():
        raise RuntimeError(f"공공데이터포털 파일 대신 웹 페이지를 받았습니다 ({public_data_pk})")
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(r2.content)
    os.replace(tmp, dest)
    return {"name": meta.get("dataNm"), "updated": meta.get("updtDt") or meta.get("lastUpdtDt")}


def fetch_school_pages(client, url_kind: str, num_of_rows: int, max_pages: int = 100) -> tuple[list[dict], int, int]:
    """학교 위치 표준데이터를 처음부터 끝까지 받는다. (행 목록, 전체 건수, 호출한 쪽 수)를 돌려준다.

    client는 JsonApiClient(urls={url_kind: 주소}). 표준데이터 API는 body.items가 행 목록이다.
    """
    rows: list[dict] = []
    total = 0
    pages = 0
    page = 1
    while page <= max_pages:
        body = client.get(url_kind, {"pageNo": page, "numOfRows": num_of_rows, "type": "json"}, tag=f"[학교 {page}쪽]")
        pages += 1
        items = body.get("items") or []
        if isinstance(items, dict):  # 혹시 {"item": [...]} 형태로 오면
            items = items.get("item") or []
            if isinstance(items, dict):
                items = [items]
        total = int(body.get("totalCount") or total or 0)
        rows.extend(items)
        log.info(mask_secret(f"학교 위치 {page}쪽: {len(items)}건 (누적 {len(rows)} / 전체 {total})"))
        if not items or len(rows) >= total:
            break
        page += 1
    return rows, total, pages
