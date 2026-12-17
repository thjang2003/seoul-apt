#!/usr/bin/env python3
"""거시 자료(금리·주가) 수집: 한국은행 ECOS Open API → data/ref/macro_monthly.csv (v0.16~, CLAUDE.md 11-17).

버전 이력
- v1 (2026-12-17): 최초 작성.
  · 기준금리, 예금은행 주택담보대출 금리(신규취급액), 국고채 3년, 코스피 월평균을 2005-01부터 이번 달까지 월별로 받는다
    (통계표·항목 코드와 출처는 config/macro.yaml). 계열마다 1~2회 호출, 실패하면 4번까지 다시 시도한다.
  · 인증키는 환경변수 ECOS_API_KEY로만 읽는다. 키가 URL 경로에 들어가므로 주소를 로그에 남기지 않고, 오류 문구의 키도 가린다.
    키가 없으면 아무 파일도 바꾸지 않고 안내만 남긴다.
  · data/ref/meta.json의 macro 항목(받은 날, 계열별 첫·끝 달과 달 수, 출처)을 고친다. 결과 표(작은 CSV)는 커밋한다.
  · 공공데이터포털 산업통상부_일일 경제 지표(15156408)는 코스피 열에 다른 값이 섞인 날이 있어 쓰지 않는다(config/macro.yaml).
  · --sample: 공개 sample 키로 계열마다 첫 10행만 받아 형식을 확인한다(파일을 바꾸지 않음, 코드 점검용).

실행: python3 scripts/collect_macro_v1.py   (몇 초)
다음: python3 scripts/build_app_data_v2.py → python3 scripts/backtest_signals_v7.py
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.location import REF_DIR  # noqa: E402
from data_pipeline.macro import COLS, MACRO_CSV  # noqa: E402
from data_pipeline.settings import load_config, now_kst, setup_logging  # noqa: E402

log = logging.getLogger("macro")
KEY_ENV = "ECOS_API_KEY"
PAGE = 1000


class EcosError(Exception):
    pass


def _mask(text: str, key: str) -> str:
    return str(text).replace(key, "***") if key else str(text)


def fetch_series(sess: requests.Session, base: str, key: str, stat: str, item: str, start: str, end: str,
                 rows: int | None = None, tries: int = 4) -> list[dict]:
    """한 계열의 월별 행 [{TIME, DATA_VALUE, ...}]. rows를 주면 그만큼만(sample 키 점검용)."""
    out: list[dict] = []
    first = 1
    while True:
        last = first + (rows or PAGE) - 1
        url = f"{base}/{key}/json/kr/{first}/{last}/{stat}/M/{start}/{end}/{item}"
        for attempt in range(1, tries + 1):
            try:
                r = sess.get(url, timeout=30)
                r.raise_for_status()
                data = r.json()
                break
            except (requests.RequestException, ValueError) as e:
                if attempt == tries:
                    raise EcosError(f"{stat}/{item} 호출 실패: {_mask(e, key)}") from None
                time.sleep(2 ** attempt)
        if "RESULT" in data:   # 오류·자료 없음: {"RESULT": {"CODE": "INFO-200", "MESSAGE": ...}}
            res = data["RESULT"]
            if res.get("CODE") == "INFO-200" and out:
                break
            raise EcosError(f"{stat}/{item}: {res.get('CODE')} {_mask(res.get('MESSAGE', ''), key)}")
        body = data.get("StatisticSearch", {})
        got = body.get("row", [])
        out += got
        total = int(body.get("list_total_count", len(out)))
        if rows is not None or len(out) >= total or not got:
            break
        first = last + 1
    return out


def to_frame(rows_by_series: dict[str, list[dict]]) -> pd.DataFrame:
    """계열별 행 → 월별 표 [ym, base_rate, mortgage_rate, ktb3, kospi]."""
    cols = {}
    for key, rows in rows_by_series.items():
        s = {}
        for r in rows:
            t = str(r.get("TIME", ""))
            v = pd.to_numeric(str(r.get("DATA_VALUE", "")).replace(",", ""), errors="coerce")
            if len(t) == 6 and t.isdigit():
                s[f"{t[:4]}-{t[4:]}"] = v
        cols[key] = pd.Series(s, dtype="float64")
    df = pd.DataFrame(cols).sort_index()
    df.index.name = "ym"
    for c in COLS:
        if c not in df.columns:
            df[c] = float("nan")
    return df[COLS].reset_index()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sample", action="store_true", help="공개 sample 키로 계열마다 10행만 받아 형식 확인(파일을 바꾸지 않음)")
    args = ap.parse_args()
    setup_logging("macro")
    mcfg = load_config("macro")["ecos"]
    key = "sample" if args.sample else os.environ.get(KEY_ENV, "").strip()
    if not key:
        log.warning(f"환경변수 {KEY_ENV}가 없어 거시 자료를 받지 않았습니다(파일은 그대로). "
                    "한국은행 ECOS(ecos.bok.or.kr)에서 인증키를 받아 클라우드 환경 변수에 넣은 뒤 새 세션에서 다시 실행하세요.")
        return 0
    end = now_kst().strftime("%Y%m")
    sess = requests.Session()
    got: dict[str, list[dict]] = {}
    for name, s in mcfg["series"].items():
        rows = fetch_series(sess, mcfg["url"], key, str(s["stat"]), str(s["item"]), str(mcfg["start"]), end,
                            rows=10 if args.sample else None)
        names = {r.get("ITEM_NAME1") for r in rows}
        log.info(f"{name}: {len(rows)}행 {rows[0]['TIME'] if rows else '-'}~{rows[-1]['TIME'] if rows else '-'} (항목 {', '.join(sorted(map(str, names)))})")
        got[name] = rows
    df = to_frame(got)
    if args.sample:
        log.info("sample 키 점검: 파일을 바꾸지 않았습니다.\n" + df.head(12).to_string(index=False))
        return 0
    MACRO_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(MACRO_CSV, index=False, float_format="%.4f")
    meta_path = REF_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    series = {}
    for name, s in mcfg["series"].items():
        v = df.dropna(subset=[name])
        series[name] = {**{k: s[k] for k in ("name", "unit", "table")}, "stat": str(s["stat"]), "item": str(s["item"]),
                        "first": v["ym"].min() if len(v) else None, "last": v["ym"].max() if len(v) else None,
                        "months": int(len(v))}
    meta["macro"] = {
        "fetched_at": now_kst().isoformat(timespec="seconds"),
        "source": "한국은행 경제통계시스템(ECOS) Open API",
        "series": series,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log.info(f"→ {MACRO_CSV.relative_to(MACRO_CSV.parents[2])} ({len(df)}개월), data/ref/meta.json macro")
    return 0


if __name__ == "__main__":
    sys.exit(main())
