#!/usr/bin/env python3
"""점수 기준 검증(과거 자료 백테스트): 기준값이 높았던 단지가 그 뒤 더 올랐나 — 2차 기획 1단계 (CLAUDE.md 11-4).

버전 이력
- v5 (2026-12-16): 문서 끝 "읽을 때 주의"의 학군·업무지구 문장을 검증한 기준에 맞춰 쓴다. v4는 "학원 수와 업무지구 접근성은
  자료를 다 받은 뒤 검증한다"를 늘 적어, 학원 건물 좌표를 받아 학원 수를 검증한 뒤에도 그 문장이 남았다. 계산은 v4와 같다.
- v4 (2026-12-16): 학군·업무지구 기준 추가 — 2차 기획 2단계 (v0.10).
  · data/ref/complex_school.csv(scripts/build_school_zone_v1.py)의 가까운 공립 초등학교까지 직선거리(el)와 1km 안 학원·교습소 수(ac),
    data/ref/complex_commute.csv(scripts/build_commute_v1.py)의 업무지구 접근성 원값(cm)을 역세권처럼 모든 기준 시점에 붙인다.
    지금 학교·학원·지하철을 과거에도 쓰므로 그 사이 바뀐 것(새 노선, 학원 개·폐원)이 섞인다. 표가 없으면 그 기준은 건너뛴다.
  · 자료가 없어 검증하지 못한 기준(학원 건물 좌표·경로 시간표를 받기 전의 ac·cm)은 문서와 backtest.json에 싣지 않는다
    (v3까지는 빈 줄과 "흔히 쓰는 방향 (검증 결과 일정하지 않음)"이 함께 나와 검증한 것처럼 읽혔다).
- v3 (2026-12-16): 역세권·언덕 기준 추가 — 2차 기획 2단계 (v0.9).
  · data/ref/complex_location.csv(scripts/build_location_v1.py)의 가까운 역까지 직선거리(sd)와 역과 높이 차 크기(hl = |단지 − 역|)를
    세대수처럼 모든 기준 시점에 붙여 비교한다. 지금 역·단지 위치를 과거에도 쓰므로 그 뒤 새로 연 역(신림선 2022 등)이 섞인다.
  · 위치 표가 없으면 v2와 같은 결과를 만든다.
- v2 (2026-12-15): 세대수 기준 추가 — 2차 기획 2단계.
  · 공동주택 단지 정보(data/raw/kapt, scripts/collect_kapt_v1.py)와 이은 단지의 세대수를 모든 기준 시점에 붙여 같은 방법으로 비교한다.
    세대수는 지금 값을 과거 시점에도 쓴다(재건축 등으로 바뀐 단지는 맞지 않을 수 있음). 단지 정보가 없는 단지는 이 기준 비교에서 빠진다.
  · 단지 정보 원본이 없으면 세대수 없이 v1과 같은 결과를 만든다.
- v1 (2026-12-14): 최초 작성.
  · 기준 시점: 2019~(기준일 − 2년)년의 기준일과 같은 날(월·일). 2019년부터인 이유: 3년 상승률과 직전 5년 평균(최소 3개 창)에
    T 이전 3개 창이 필요하고, 자료는 2015-12부터 있다
  · 이후 변화: T 다음 12개월 → 1년 뒤·2년 뒤 12개월 ㎡당 중위가 변화 (자세한 방법은 data_pipeline/backtest.py)
  · 결과: docs/backtest.md (사람이 읽는 표), app/public/data/backtest.json (앱이 기준 옆에 보여 주는 요약)

실행: python3 scripts/backtest_signals_v5.py   (원본 data/raw 필요, 약 2분)
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from data_pipeline.backtest import SIGNALS, robustness, run  # noqa: E402
from data_pipeline.kapt_match import load_complexes  # noqa: E402
from data_pipeline.commute import load_commute  # noqa: E402
from data_pipeline.location import load_location  # noqa: E402
from data_pipeline.school_zone import load_school_zone  # noqa: E402
from data_pipeline.metrics import metric_config  # noqa: E402
from data_pipeline.normalize import load_rents, load_trades  # noqa: E402
from data_pipeline.raw_store import Manifest  # noqa: E402
from data_pipeline.settings import APP_DATA_DIR, load_config, setup_logging  # noqa: E402

log = logging.getLogger("backtest")

FIRST_YEAR = 2019
HORIZONS = [1, 2]
DOC = ROOT / "docs" / "backtest.md"


def pct(x: float, digits: int = 1) -> str:
    return "—" if pd.isna(x) else f"{x * 100:+.{digits}f}%p"


def rho(x: float) -> str:
    return "—" if pd.isna(x) else f"{x:+.3f}"


def checked(summ: pd.DataFrame) -> dict[str, tuple[str, str]]:
    """검증 결과가 있는 기준만 (SIGNALS 순서 그대로)."""
    have = set(summ["signal"])
    return {k: v for k, v in SIGNALS.items() if k in have}


def write_doc(as_of: pd.Timestamp, dates: list[pd.Timestamp], res: pd.DataFrame, summ: pd.DataFrame, panel: pd.DataFrame) -> str:
    d = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d")  # noqa: E731
    lines = [
        "# 점수 기준 검증 (과거 자료 백테스트)",
        "",
        f"> `scripts/backtest_signals_v5.py`가 만든 문서다. 데이터 기준일 {d(as_of)}. 직접 고치지 말고 스크립트를 다시 실행한다.",
        "",
        "## 무엇을 봤나",
        "",
        "과거 어느 시점에 각 기준값이 높았던 단지가 **그 뒤에 더 올랐는지, 덜 올랐는지**를 봤다. "
        "앱의 \"내 기준 점수\"에서 기준마다 기본 방향(높을수록 좋게 볼지, 낮을수록 좋게 볼지)을 정하는 참고 자료다. "
        "**미래 가격을 예측하는 자료가 아니다.**",
        "",
        f"- 기준 시점: {', '.join(d(t) for t in dates)} ({len(dates)}개)",
        "- 기준값은 그 시점까지의 거래만으로 계산했다(그 뒤 자료를 보지 않음). 계산 방법은 `docs/metrics.md`와 같다.",
        "- 이후 변화: 기준 시점 다음 12개월 ㎡당 중위가에서 그다음 12개월(1년 뒤)·그다음다음 12개월(2년 뒤)까지의 변화.",
        "  기준 시점이 든 12개월을 출발점으로 쓰지 않는 것은, 같은 거래가 기준값과 출발점에 함께 들어가 생기는 가짜 되돌림"
        "(우연히 높게 찍힌 중위가가 다음 해 내려 보이는 것)을 막기 위해서다.",
        "- 대상: 기준 시점까지 12개월 거래 3건 이상, 이후 두 12개월 모두 3건 이상인 단지 × 면적 그룹. 비교 단위가 10개 이상인 구만.",
        "- **같은 구 안에서** 비교했다: 구마다 기준값과 이후 변화를 백분위 순위로 바꾼 뒤 모아서 상관계수(ρ)를 구했다. "
        "+면 기준값이 높은 단지가 더 올랐다는 뜻이다. \"상위−하위\"는 구 안 기준값 상위 20% 단지와 하위 20% 단지의 이후 변화 중위값 차이다.",
        "- 판정: 모든 시점에서 ρ의 부호가 같고 평균 |ρ| ≥ 0.05면 \"높을수록\" 또는 \"낮을수록\", 아니면 \"일정하지 않음\".",
        "",
        "## 요약",
        "",
        "| 기준 | 정의 | 1년 뒤 ρ 평균 (+시점/전체) | 1년 뒤 상위−하위 | 2년 뒤 ρ 평균 (+시점/전체) | 2년 뒤 상위−하위 | 판정 (1년 / 2년) |",
        "|---|---|---|---|---|---|---|",
    ]
    for key, (name, desc) in checked(summ).items():
        cells = []
        verdicts = []
        for h in HORIZONS:
            r = summ[(summ["signal"] == key) & (summ["h"] == h)]
            if r.empty:
                cells += ["—", "—"]
                verdicts.append("—")
                continue
            r = r.iloc[0]
            cells += [f"{rho(r['rho_mean'])} ({int(r['rho_pos'])}/{int(r['dates'])})", pct(r["spread_mean"])]
            verdicts.append(r["verdict"])
        lines.append(f"| {name} | {desc} | {' | '.join(cells)} | {' / '.join(verdicts)} |")
    s1 = summ[summ["h"] == 1]
    same = [f"{SIGNALS[r.signal][0]}({r.verdict})" for r in s1.itertuples() if r.verdict in ("높을수록", "낮을수록")]
    mixed = [SIGNALS[r.signal][0] for r in s1.itertuples() if r.verdict == "일정하지 않음"]
    lines += [
        "",
        f"**한눈에 (1년 뒤)**: 모든 시점에서 같은 방향 — {', '.join(same) if same else '없음'}. "
        f"시점마다 방향이 달랐던 기준 — {', '.join(mixed) if mixed else '없음'}. "
        "\"낮을수록\"은 기준값이 낮았던 단지가 이듬해 같은 구 안에서 더 오른 쪽이었다는 뜻이다.",
    ]
    lines += [
        "",
        "## 시점별 결과 (1년 뒤, 구 안 순위 상관 ρ)",
        "",
        "| 기준 | " + " | ".join(d(t)[:4] for t in dates) + " |",
        "|---|" + "---|" * len(dates),
    ]
    r1 = res[res["h"] == 1]
    for key, (name, _) in checked(summ).items():
        vals = []
        for t in dates:
            x = r1[(r1["signal"] == key) & (r1["t"] == t)]
            vals.append(rho(x["rho"].iloc[0]) if len(x) else "—")
        lines.append(f"| {name} | " + " | ".join(vals) + " |")
    n1 = r1.groupby("t")["n"].max()
    lines += [
        "| (비교 단위 수, 최대) | " + " | ".join(f"{int(n1.get(t, 0)):,}" for t in dates) + " |",
        "",
        "서울 전체 같은 단위의 이후 1년 변화 중위값(참고): "
        + ", ".join(f"{d(t)[:4]} {panel.loc[panel['t'] == t, 'f1'].median() * 100:+.1f}%" for t in dates if panel.loc[panel['t'] == t, 'f1'].notna().any()),
        "",
        "## 표본을 바꿔도 같은가 (1년 뒤)",
        "",
    ]
    rob = robustness(panel, list(checked(summ)), 1)
    names = list(rob)
    lines += [
        "| 기준 | " + " | ".join(names) + " |",
        "|---|" + "---|" * len(names),
    ]
    for key, (name, _) in checked(summ).items():
        cells = []
        for v in names:
            r = rob[v][rob[v]["signal"] == key]
            cells.append("—" if r.empty else f"{rho(r['rho_mean'].iloc[0])} ({int(r['rho_pos'].iloc[0])}/{int(r['dates'].iloc[0])}) {r['verdict'].iloc[0]}")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## 앱 기본 방향 (`config/score.yaml`)",
        "",
        "\"내 기준 점수\"의 기본 가중치는 모두 \"보통\"이다. 방향은 위 검증에서 모든 시점이 같은 방향이었던 기준은 그 방향을, "
        "일정하지 않았던 기준은 흔히 쓰는 방향을 따른다. 사용자가 앱에서 기준마다 방향과 가중치를 바꿀 수 있다.",
        "",
        "| 기준 | 기본 방향 | 근거 |",
        "|---|---|---|",
    ]
    for c in load_config("score")["criteria"]:
        if c.get("signal", c["key"]) not in checked(summ) and c["basis"] != "backtest":
            continue   # 자료가 없어 검증하지 않은 기준(앱에도 나오지 않음)
        basis = "과거 자료 검증 (모든 시점 같은 방향)" if c["basis"] == "backtest" else "흔히 쓰는 방향 (검증 결과 일정하지 않음)"
        period = f" (기본 {c['period']}년)" if "period" in c else ""
        lines.append(f"| {c['name']}{period} | {c['labels'][c['dir']]} | {basis} |")
    lines += [
        "",
        "## 읽을 때 주의",
        "",
        "- 시점이 몇 개 되지 않고, 시장 국면(2019~2021 급등, 2022 급락, 2023~2024 회복, 2025~2026 핵심지 상승)에 따라 결과가 달라진다.",
        "- 상관계수가 작다. 기준값 하나로 단지 사이 이후 변화의 차이를 설명하는 정도는 매우 낮다.",
        "- 과거에 그랬다고 앞으로도 그렇다는 보장은 없다. 앱의 점수는 후보 안의 상대 순위이며 미래 가격을 예측하지 않는다.",
        "- 세대수는 공동주택 단지 정보(K-apt)와 이은 단지만 비교했고, 지금 세대수를 과거 시점에도 썼다. "
        "K-apt에 없는 작은 단지(의무관리 대상이 아닌 단지)는 이 기준 비교에서 빠진다.",
        "- 역세권·언덕·초등학교 거리는 지금 역·학교 위치를 과거 시점에도 썼다(그 뒤 새로 연 역·학교가 섞인다).",
    ]
    have = set(checked(summ))
    if "ac" in have:
        lines.append("- 학원 수는 지금(자료 수집 시점) 학원 목록을 과거 시점에도 썼다(그 사이 문 닫거나 새로 연 학원이 섞인다).")
    if "cm" in have:
        lines.append("- 업무지구 접근성은 지금 지하철 경로를 과거 시점에도 썼다(그 뒤 연 노선이 섞인다).")
    wait = [name for key, name in (("ac", "학원 수(학원 건물 좌표)"), ("cm", "업무지구 접근성(역 사이 지하철 시간)")) if key not in have]
    if wait:
        lines.append(f"- 아직 검증하지 않은 기준: {', '.join(wait)}. 자료를 다 받은 뒤 검증한다.")
    text = "\n".join(lines) + "\n"
    DOC.write_text(text, encoding="utf-8")
    return text


def write_json(as_of: pd.Timestamp, dates: list[pd.Timestamp], summ: pd.DataFrame) -> None:
    out = {
        "as_of": as_of.strftime("%Y-%m-%d"),
        "dates": [pd.Timestamp(t).strftime("%Y-%m-%d") for t in dates],
        "signals": {},
    }
    for key, (name, desc) in checked(summ).items():
        item = {"name": name, "desc": desc}
        for h in HORIZONS:
            r = summ[(summ["signal"] == key) & (summ["h"] == h)]
            if r.empty:
                continue
            r = r.iloc[0]
            item[f"h{h}"] = {
                "dates": int(r["dates"]), "rho": round(float(r["rho_mean"]), 4), "pos": int(r["rho_pos"]),
                "spread": round(float(r["spread_mean"]), 4), "spos": int(r["spread_pos"]), "verdict": r["verdict"],
            }
        out["signals"][key] = item
    (APP_DATA_DIR / "backtest.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> int:
    setup_logging("backtest")
    entries = Manifest().load()
    trade_entries = [e for (kind, _, _), e in entries.items() if kind == "trade"]
    if not trade_entries:
        log.error("매매 원본이 없습니다. 먼저 scripts/collect_trades_v1.py 를 실행하세요.")
        return 1
    as_of = max(pd.Timestamp(e["fetched_at"]) for e in trade_entries).tz_localize(None).normalize()
    offsets = [as_of.year - y for y in range(FIRST_YEAR, as_of.year - 1)]  # 1년 뒤 변화가 있는 시점까지
    t0 = time.time()
    trades, rents = load_trades(), load_rents()
    cfg = metric_config()
    complexes, _ = load_complexes(trades, as_of)
    static = None if complexes is None else complexes[["apt_id", "hh"]].dropna()
    if static is None:
        log.warning("공동주택 단지 정보 원본(data/raw/kapt)이 없어 세대수 기준은 건너뜁니다.")
    loc = load_location()
    if loc is None:
        log.warning("단지 위치 표(data/ref/complex_location.csv)가 없어 역세권·언덕 기준은 건너뜁니다.")
    else:
        lt = pd.DataFrame({"apt_id": loc["id"], "sd": loc["st_m"].astype(float), "hl": loc["hd_m"].abs()})
        static = lt if static is None else static.merge(lt, on="apt_id", how="outer")
    sz, cmt = load_school_zone(), load_commute()
    if sz is not None:
        st2 = pd.DataFrame({"apt_id": sz["id"], "el": sz["el_m"].astype(float), "ac": pd.to_numeric(sz["ac_n"], errors="coerce")})
        st2 = st2.dropna(axis=1, how="all")
        static = st2 if static is None else static.merge(st2, on="apt_id", how="outer")
    if cmt is not None:
        st3 = pd.DataFrame({"apt_id": cmt["id"], "cm": cmt["raw"].astype(float)})
        static = st3 if static is None else static.merge(st3, on="apt_id", how="outer")
    panel, res, summ = run(trades, None if rents.empty else rents, as_of, cfg, offsets, HORIZONS, static=static)
    dates = sorted(pd.Timestamp(t) for t in panel["t"].unique())
    write_doc(as_of, dates, res, summ, panel)
    write_json(as_of, dates, summ)
    log.info(f"검증: 기준 시점 {len(dates)}개 ({dates[0].date()}~{dates[-1].date()}) · 단위×시점 {len(panel):,}행 ({time.time() - t0:.0f}초)")
    for r in summ.itertuples(index=False):
        log.info(f"  {SIGNALS[r.signal][0]:<12} {r.h}년 뒤: ρ 평균 {r.rho_mean:+.3f} (+{r.rho_pos}/{r.dates}) · 상위−하위 {r.spread_mean * 100:+.1f}%p → {r.verdict}")
    log.info(f"→ {DOC.relative_to(ROOT)}, {(APP_DATA_DIR / 'backtest.json').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
