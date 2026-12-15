"""data/raw 원본 캐시 (수집 결과를 그대로 보관).

구조
  data/raw/{kind}/{lawd_cd}/{YYYYMM}.parquet   한 구·한 달 원본. API 필드를 모두 문자열로 저장(앞뒤 공백만 제거)
  data/raw/_manifest.jsonl                     수집 완료 기록. 한 줄 = 한 구·한 달 완료. 덧붙이기만 한다
  data/raw/_calls.json                         날짜(KST)·API별 호출 수. 일일 한도 관리용

- Parquet는 임시 파일에 쓴 뒤 이름을 바꿔(원자적 교체) 중간에 끊겨도 깨진 파일이 남지 않는다.
- 0건인 달은 파일을 만들지 않고 manifest에만 n_rows=0으로 남긴다.
- 원본 문자열을 그대로 두고, 형 변환·해제 거래 제외 등은 정제 단계에서 한다.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .settings import RAW_DIR, now_kst

MANIFEST_NAME = "_manifest.jsonl"
CALLS_NAME = "_calls.json"


def month_path(kind: str, lawd_cd: str, deal_ymd: str, root: Path = RAW_DIR) -> Path:
    return root / kind / lawd_cd / f"{deal_ymd}.parquet"


def write_month(
    kind: str, lawd_cd: str, deal_ymd: str, items: list[dict[str, str]], meta: dict, root: Path = RAW_DIR
) -> Path | None:
    """한 구·한 달 원본을 Parquet로 저장한다. 0건이면 파일을 지우고 None을 돌려준다."""
    path = month_path(kind, lawd_cd, deal_ymd, root)
    if not items:
        path.unlink(missing_ok=True)
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    columns: list[str] = []
    seen: set[str] = set()
    for item in items:
        for name in item:
            if name not in seen:
                seen.add(name)
                columns.append(name)
    table = pa.table({c: pa.array([it.get(c) for it in items], type=pa.string()) for c in columns})
    table = table.replace_schema_metadata({k: str(v) for k, v in meta.items()})
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)
    return path


def read_month(kind: str, lawd_cd: str, deal_ymd: str, root: Path = RAW_DIR) -> pa.Table | None:
    path = month_path(kind, lawd_cd, deal_ymd, root)
    return pq.read_table(path) if path.exists() else None


def read_jsonl(path: Path) -> Iterator[dict]:
    """JSON Lines 파일을 한 줄씩 읽는다. 강제 종료로 잘린 줄은 건너뛴다."""
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def append_jsonl(path: Path, entry: dict) -> None:
    """JSON Lines 파일에 한 줄을 덧붙이고 디스크에 바로 쓴다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = ""
    if path.exists() and path.stat().st_size > 0:
        with open(path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                prefix = "\n"  # 잘린 마지막 줄과 붙지 않게 줄을 바꾼다
    with open(path, "a", encoding="utf-8") as f:
        f.write(prefix + json.dumps(entry, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


class Manifest:
    """수집 완료 기록 (JSON Lines, 덧붙이기 전용). 같은 구·월의 기록이 여러 줄이면 마지막 줄이 유효하다."""

    def __init__(self, root: Path = RAW_DIR):
        self.path = root / MANIFEST_NAME

    def load(self) -> dict[tuple[str, str, str], dict]:
        return {(e["kind"], e["lawd_cd"], e["deal_ymd"]): e for e in read_jsonl(self.path)}

    def append(self, entry: dict) -> None:
        append_jsonl(self.path, entry)


class CallLedger:
    """날짜(KST)별·API별 호출 수. 실행을 여러 번 나눠도 하루 한도를 넘지 않게 한다."""

    def __init__(self, root: Path = RAW_DIR):
        self.path = root / CALLS_NAME
        self.data: dict[str, dict[str, int]] = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.data = {}

    @staticmethod
    def _today() -> str:
        return now_kst().strftime("%Y-%m-%d")

    def used_today(self, kind: str) -> int:
        return int(self.data.get(self._today(), {}).get(kind, 0))

    def add(self, kind: str, n: int) -> None:
        if n <= 0:
            return
        day = self.data.setdefault(self._today(), {})
        day[kind] = int(day.get(kind, 0)) + n
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)
