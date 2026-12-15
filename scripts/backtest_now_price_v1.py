#!/usr/bin/env python3
"""지금 기준 가격 검증: 시점 t까지의 거래로 추정한 가격이 t 뒤 2개월 실제 거래와 얼마나 맞았나 (사용자 요청 2026-12-15).

버전 이력
- v1 (2026-12-15): 최초 작성.
  · 기준 시점: 데이터 기준일에서 3개월 전부터 6개월 간격 9개 시점(약 4년, 2022년 하락기 포함)
  · 비교 방식: 최근 12개월 중위가(지난 방식), 최근 3개월 중위가(없으면 12개월), 가장 최근 1건, 지금 기준 가격(채택),
    최근 5건 보정. 오차 = log(추정 ÷ t 뒤 2개월 실제 거래 단위별 중위가). 방법은 data_pipeline/now_price.py
  · 결과: docs/now_price.md (사람이 읽는 표), app/public/data/now_check.json (앱이 가격 설명에 보여 주는 요약,
    가장 최근 거래 시기별·쓴 거래 수별 오차 포함)

실행: python3 scripts/backtest_now_price_v1.py   (원본 data/raw 필요, 약 1분)
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from data_pipeline.metrics import apply_filters, metric_config  # noqa: E402
from data_pipeline.normalize import load_trades  # noqa: E402
from data_pipeline.now_price import evaluate, month_label, now_config  # noqa: E402
from data_pipeline.raw_store import Manifest  # noqa: E402
from data_pipeline.settings import APP_DATA_DIR, now_kst, setup_logging  # noqa: E402

log = logging.getLogger("now_check")
DOC = ROOT / "docs" / "now_price.md"
OFFSETS = [3 + 6 * i for i in range(9)]   # 기준일에서 3, 9, …, 51개월 전
HOLD_MONTHS = 2
METHODS = [
    ("med12", "최근 12개월 중위가 (지난 방식)"),
    ("med3", "최근 3개월 중위가 (없으면 12개월)"),
    ("last1", "가장 최근 거래 1건"),
    ("now", "지금 기준 가격 (채택)"),
    ("now5", "최근 5건 보정"),
]
# 가장 최근 거래가 얼마나 전이었나(일, (lo, hi]): 문서 표와 앱 설명(now_check.json by_age)이 같이 쓴다
AGE_BINS = [(-1, 30, "1개월 안"), (30, 91, "1~3개월 전"), (91, 182, "3~6개월 전"), (182, 400, "6~12개월 전")]


def pct(x: float | None, nd: int = 1, sign: bool = False) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    if sign and round(x * 100, nd) == 0:
        return f"{0:.{nd}f}%"
    return f"{x * 100:+.{nd}f}%" if sign else f"{x * 100:.{nd}f}%"


def write_doc(as_of: pd.Timestamp, results: list[dict], ncfg: dict, pooled: pd.DataFrame) -> None:
    d = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d")
    L = [
        "# 지금 기준 가격(추정): 과거 검증",
        "",
        f"> `scripts/backtest_now_price_v1.py`가 만든 문서다. 데이터 기준일 {d(as_of)}. 직접 고치지 말고 스크립트를 다시 실행한다.",
        "> 계산 방법은 `docs/metrics.md` 4-3과 `data_pipeline/now_price.py`, 기준값은 `config/metrics.yaml`의 `now_price`.",
        "",
        "## 무엇을 검증했나",
        "",
        f"- 시점 t({len(results)}개: {d(results[-1]['t'])} ~ {d(results[0]['t'])}, 6개월 간격)마다 **t까지 계약된 거래만으로** "
        "단위(단지 × 면적 그룹) 가격을 여러 방식으로 추정했다.",
        f"- 그 값을 t 뒤 {HOLD_MONTHS}개월 동안 실제로 거래된 가격(단위별 중위가)과 견줬다. 오차 = log(추정 ÷ 실제). "
        "t 뒤에 거래가 있는 단위만 비교한다.",
        "- 오차 중위: 단위별 오차 크기의 가운데 값. 치우침: 오차(부호 포함)의 가운데 값(음수면 낮게 추정). "
        "5% 안: 오차가 ±5% 안인 단위 비율. 90%: 단위 10곳 중 9곳의 오차가 이 값 안.",
        "- 한계: 신고 지연을 흉내 내지 않았다(t 직전 30일 거래도 모두 안다고 봄). 2026-09-14 시점에서 t 직전 30일 거래를 빼고 "
        "다시 계산해도 방식 사이 순서는 같았다(분석 메모, 2026-12-15).",
        "",
        "## 방식별 오차 중위 (치우침)",
        "",
        "| 시점 | 기준 달 | 비교 단위 | " + " | ".join(name for _, name in METHODS) + " |",
        "|---|---|---|" + "---|" * len(METHODS),
    ]
    for r in results:
        cells = [f"{pct(r['methods'][k]['mdape'])} ({pct(r['methods'][k]['bias'], sign=True)})" for k, _ in METHODS]
        L.append(f"| {d(r['t'])} | {month_label(r['target'])} | {r['methods']['now']['units']:,} | " + " | ".join(cells) + " |")
    med = lambda k, f: float(np.median([r["methods"][k][f] for r in results]))
    L += [
        "| **시점 가운데 값** | | | " + " | ".join(f"**{pct(med(k, 'mdape'))}** ({pct(med(k, 'bias'), sign=True)})" for k, _ in METHODS) + " |",
        "",
        "## 오차가 ±5% 안인 단위 비율과 큰 오차(90%)",
        "",
        "| 시점 | " + " | ".join(name for _, name in METHODS) + " |",
        "|---|" + "---|" * len(METHODS),
    ]
    for r in results:
        L.append(f"| {d(r['t'])} | " + " | ".join(
            f"{pct(r['methods'][k]['within5'], 0)} · 90% {pct(r['methods'][k]['p90'])}" for k, _ in METHODS) + " |")
    L += [
        "",
        "## 지금 기준 가격의 오차: 가장 최근 거래가 얼마나 전이었나, 몇 건을 썼나 (모든 시점을 합침)",
        "",
        "| 구분 | 단위×시점 | 오차 중위 | 90% |",
        "|---|---|---|---|",
    ]
    for lo, hi, name in AGE_BINS:
        sub = pooled[(pooled["age_days"] > lo) & (pooled["age_days"] <= hi)]["err"]
        L.append(f"| 가장 최근 거래 {name} | {len(sub):,} | {pct(sub.median())} | {pct(sub.quantile(0.9))} |")
    for k in (1, 2, 3):
        sub = pooled[pooled["now_n"] == k]["err"]
        L.append(f"| 쓴 거래 {k}건 | {len(sub):,} | {pct(sub.median())} | {pct(sub.quantile(0.9))} |")
    L += [
        "",
        "## 정한 것",
        "",
        f"- 최근 12개월 거래 중 가장 최근 {ncfg['last_trades']}건(가장 최근 거래에서 {ncfg['max_gap_months']}개월 안)을 같은 구의 "
        "달별 가격 흐름(같은 단지끼리 비교)으로 기준 달에 맞추고, ㎡당 가격의 가운데 값에 최근 12개월 가운데 전용면적을 곱한다.",
        "- 1건·5건, 최근 3개월 중위가, 마지막 거래에서 멀리 떨어진 거래까지 쓰는 방식, 최근일수록 무게를 주는 평균도 견줬다. "
        "오차 중위 차이는 0.1%p 안팎이었고, 마지막 거래와 3개월 넘게 떨어진 옛 거래를 빼는 쪽이 조금 나았다(분석 메모, 2026-12-15).",
        f"- 가장 최근 거래가 {ncfg['stale_days']}일보다 오래됐거나 쓴 거래가 적으면 오차가 커져 화면에 표시한다.",
        "- 이 값은 실거래로 만든 추정치이며 호가(매도 희망 가격)가 아니다. 호가는 공공데이터가 없고 매물 사이트 자동 수집은 금지돼 있다.",
        "",
    ]
    DOC.write_text("\n".join(L), encoding="utf-8")


def _stat(err: pd.Series) -> list:
    if err.empty:
        return [0, None, None]
    return [int(len(err)), round(float(err.median()), 4), round(float(err.quantile(0.9)), 4)]


def write_json(as_of: pd.Timestamp, results: list[dict], pooled: pd.DataFrame) -> None:
    pick = lambda k, f: [round(r["methods"][k][f], 4) for r in results]
    out = {
        "generated_at": now_kst().isoformat(timespec="seconds"),
        "as_of": as_of.strftime("%Y-%m-%d"),
        "hold_months": HOLD_MONTHS,
        "dates": [pd.Timestamp(r["t"]).strftime("%Y-%m-%d") for r in results],
        "units": [r["methods"]["now"]["units"] for r in results],
        **{k: {f: pick(k, f) for f in ("mdape", "bias", "within5", "p90")} for k in ("now", "med12")},
        "pooled": {"mdape": round(float(pooled["err"].median()), 4), "p90": round(float(pooled["err"].quantile(0.9)), 4)},
        # [하한일, 상한일, 단위×시점 수, 오차 중위, 90%]: 가장 최근 거래가 (하한, 상한]일 전인 경우
        "by_age": [[lo, hi, *_stat(pooled[(pooled["age_days"] > lo) & (pooled["age_days"] <= hi)]["err"])]
                   for lo, hi, _ in AGE_BINS],
        # [쓴 거래 수, 단위×시점 수, 오차 중위, 90%]
        "by_n": [[k, *_stat(pooled[pooled["now_n"] == k]["err"])] for k in (1, 2, 3)],
    }
    (APP_DATA_DIR / "now_check.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> int:
    setup_logging("now_check")
    entries = Manifest().load()
    trade_entries = [e for (kind, _, _), e in entries.items() if kind == "trade"]
    if not trade_entries:
        log.error("매매 원본이 없습니다. 먼저 scripts/collect_trades_v1.py 를 실행하세요.")
        return 1
    as_of = max(pd.Timestamp(e["fetched_at"]) for e in trade_entries).tz_localize(None).normalize()
    t0 = time.time()
    cfg = metric_config()
    ncfg = now_config(cfg)
    trades_f = apply_filters(load_trades(), cfg)
    results, pooled = [], []
    for k in OFFSETS:
        t = as_of - pd.DateOffset(months=k)
        r = evaluate(trades_f, t, ncfg, int(cfg["window_months"]), HOLD_MONTHS)
        results.append(r)
        pooled.append(r["detail"])
        m = r["methods"]
        log.info(f"{t.date()} 기준 달 {month_label(r['target'])}: 단위 {m['now']['units']:,} · 오차 중위 지금 기준 "
                 f"{m['now']['mdape'] * 100:.1f}% / 12개월 중위 {m['med12']['mdape'] * 100:.1f}%")
    pooled_df = pd.concat(pooled, ignore_index=True)
    write_doc(as_of, results, ncfg, pooled_df)
    write_json(as_of, results, pooled_df)
    log.info(f"→ {DOC.relative_to(ROOT)}, {(APP_DATA_DIR / 'now_check.json').relative_to(ROOT)} ({time.time() - t0:.0f}초)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
