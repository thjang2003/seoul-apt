#!/usr/bin/env python3
"""점수 기준 검증(과거 자료 백테스트): 기준값이 높았던 단지가 그 뒤 더 올랐나 — 2차 기획 1단계 (CLAUDE.md 11-4).

버전 이력
- v7 (2026-12-17): 시장 흐름별 과거 기록과 나눠 보기 추가 (v0.16, 사용자 결정 "거시점수는 제외하고 팩트 위주로 a, b 둘 다").
  · 새 기준 상승기 탄력(mu)·약세기 방어력(mw)을 기준 시점마다 그 시점까지 끝난 해만으로 계산해 검증한다
    (서울이 많이 오른 해·약했던 해에 같은 구 가운데보다 더 오른 정도의 평균, data_pipeline/market.py, config/market.yaml).
  · 나눠 보기: 정부 계열에 더해 서울 시장 흐름(비교하는 해의 서울 같은 단지 기준 변화: 많이 오른 해·보통·약했던 해)으로
    요약·구간별 결과를 나눈다. data/ref/macro_monthly.csv(scripts/collect_macro_v1.py, 한국은행 ECOS)가 있으면 주가 흐름(코스피
    12개월 평균이 오른 해·내린 해)과 금리 흐름(기준금리 12개월 평균 차이 ±0.25%p)으로도 나눈다(config/macro.yaml). 같은 기간의
    변화로 나눈 사실 기록이며 예측에 쓰지 않는다. 판정 규칙(정부 계열 포함)은 v6과 같다.
  · 상승기 탄력·약세기 방어력이 이어졌는지: 서울이 많이 오른 해만 / 약했던 해만 따로 본 상관을 문서에 싣는다.
  · 문서의 "정부 기간" 표에 시장 흐름(같은 단지 기준 서울 변화)을, 금리·주가 자료가 있으면 그 변화도 붙인다.
    서울 변화는 시장 흐름을 정한 값(두 창 모두 거래 3건 이상인 모든 단위의 중위)으로 쓴다(v6은 검증 패널 단위의 중위).
  · backtest.json: 나눠 보기 정의(dims: 이름·묶음 이름·기준 시점별 값), 기준별 묶음 ρ(h1.dims), 구간별 묶음 값(buckets.*.byd).
    정부 계열은 byd.gov로 옮기고 byg는 싣지 않는다(앱도 v0.16부터 byd를 읽는다).
- v6 (2026-12-16): 조건 대비 가격 기준과 구간별 비교 추가 (v0.15).
  · 조건 대비 가격(vr, data_pipeline/value.py)을 기준 시점마다 그 시점까지의 거래로 다시 계산해 검증한다(조건은 지금 값).
  · 구간별 비교(data_pipeline/backtest_buckets.py, 사용자 요청 "연식 0~5년·5~10년처럼 구간마다 상승률 차이, 세대수·거래량 등
    기준마다"): config/score.yaml의 기준별 구간(buckets)마다 이듬해 상승률이 같은 구 가운데보다 얼마나 높았는지를 시점별로 낸다.
    단독 비교(구간 중위값)와 함께 고려(모든 기준을 한 회귀에 넣은 값), 점수에 쓸 값(시점 사이 흔들림만큼 줄인 값)을
    docs/backtest.md와 backtest.json의 buckets에 싣는다. 앱의 "과거 검증 반영" 점수가 이 값을 쓴다.
  · "앱 기본 방향" 표에 기준 묶음·기본 가중치를 함께 적는다(v0.15부터 가중치가 모두 보통은 아니다).
  · 20년 자료 (사용자 요청 "정권이 바뀌니까 최소 20년 자료로 민주당 정권 때, 보수 정권 때를 다 봐야"): 실거래 자료가 있는
    2006년(매매 2006-01~, 전월세 2011-01~)부터 매년 기준 시점을 두어 2006~(기준일 − 2년)년 19개 시점을 본다(v5까지 2019~ 6개).
    과거 비교 창을 시점 수 + 6년까지 넓혀 옛 시점에서도 1·2·3년 상승률·직전 5년 평균을 계산한다(자료가 없는 창은 비어 그 기준만 빠짐).
  · 정부 기간별 결과: config/regimes.yaml의 대통령 임기로 기준 시점마다 정부(비교 기간 가운데 가장 오래 재임)를 붙이고, 요약·시점별·
    구간별 결과를 민주당 계열 정부 / 보수 정당 계열 정부로 나눠 함께 싣는다.
  · 판정 규칙(data_pipeline/backtest.py): "모든 시점 같은 방향" → "시점의 4분의 3 이상이 같은 방향이고 정부 계열마다 과반도 같은 방향".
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

실행: python3 scripts/backtest_signals_v7.py   (원본 data/raw 필요, 약 5분)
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

from data_pipeline.backtest import SIGNALS, by_dims, robustness, run, summarize  # noqa: E402
from data_pipeline.macro import dim_labels, load_macro, macro_config, macro_corr, window_means, yearly_macro  # noqa: E402
from data_pipeline.market import market_config, market_facts  # noqa: E402
from data_pipeline.backtest_buckets import bucket_backtest, to_json  # noqa: E402
from data_pipeline.value import static_table, value_config  # noqa: E402
from data_pipeline.kapt_match import load_complexes  # noqa: E402
from data_pipeline.commute import load_commute  # noqa: E402
from data_pipeline.location import load_location  # noqa: E402
from data_pipeline.school_zone import load_school_zone  # noqa: E402
from data_pipeline.metrics import apply_filters, complex_info, metric_config  # noqa: E402
from data_pipeline.normalize import load_rents, load_trades  # noqa: E402
from data_pipeline.raw_store import Manifest  # noqa: E402
from data_pipeline.settings import APP_DATA_DIR, load_config, setup_logging  # noqa: E402

log = logging.getLogger("backtest")

# 첫 기준 시점 연도: 실거래 매매 자료가 2006-01부터 있다(실거래가 신고제 시작). 자료가 더 늦게 시작하면 그 해부터
FIRST_YEAR = 2006
HORIZONS = [1, 2]
DOC = ROOT / "docs" / "backtest.md"


def pct(x: float, digits: int = 1) -> str:
    return "—" if pd.isna(x) else f"{x * 100:+.{digits}f}%p"


def rho(x: float) -> str:
    return "—" if pd.isna(x) else f"{x:+.3f}"


def regimes_for(dates: list[pd.Timestamp]) -> dict:
    """기준 시점마다 정부: 비교하는 두 12개월(T~T+1년, T+1~T+2년)의 가운데 사이(T+6개월 ~ T+18개월)에 가장 오래 재임한 대통령.

    반환: {"cfg": config/regimes.yaml, "pres": {T: 대통령 항목}, "camp": {T: 계열}}
    """
    cfg = load_config("regimes")
    pres, camp = {}, {}
    for t in dates:
        a, b = t + pd.DateOffset(months=6), t + pd.DateOffset(months=18)
        best, days = None, 0
        for p in cfg["presidents"]:
            s0 = pd.Timestamp(p["start"])
            e0 = pd.Timestamp(p["end"]) + pd.Timedelta(days=1) if p.get("end") else b
            d = (min(b, e0) - max(a, s0)).days
            if d > days:
                best, days = p, d
        if best is not None:
            pres[t], camp[t] = best, best["camp"]
    return {"cfg": cfg, "pres": pres, "camp": camp}


DIM_ORDER = ("gov", "market", "kospi", "base_rate")


def dims_for(dates: list[pd.Timestamp], as_of: pd.Timestamp, reg: dict, mk: dict, mcfg: dict,
             macro_lab: dict[str, pd.Series] | None, xcfg: dict | None) -> dict[str, dict]:
    """나눠 보기 {키: {"name", "labels": {묶음: 이름}, "by": {기준 시점: 묶음}}} (v7~).

    기준 시점 T(= 기준일 − o년)의 비교는 T 다음 12개월(창 o−1) → 그다음 12개월(창 o−2)이므로, 해마다 값은 창 번호 o−2의 것을 쓴다.
    - gov: 정부 계열 (regimes_for)
    - market: 그해 서울 같은 단지 기준 변화로 나눈 시장 흐름 (config/market.yaml phase)
    - kospi·base_rate: 금리·주가 자료가 있을 때만 (config/macro.yaml dims)
    """
    def at(series: pd.Series) -> dict:
        out = {}
        for t in dates:
            k = as_of.year - pd.Timestamp(t).year - 2
            v = series.get(k) if k in series.index else None
            out[t] = None if v is None or (isinstance(v, float) and pd.isna(v)) else v
        return out

    dims: dict[str, dict] = {}
    if reg.get("camp"):
        dims["gov"] = {"name": "정부 계열", "labels": dict(reg["cfg"]["camps"]), "by": dict(reg["camp"])}
    dims["market"] = {"name": "서울 시장 흐름", "labels": dict(mcfg["phase"]["labels"]), "by": at(mk["phase"])}
    for key, lab in (macro_lab or {}).items():
        d = (xcfg or {}).get("dims", {}).get(key, {})
        dims[key] = {"name": d.get("name", key), "labels": dict(d.get("labels", {})), "by": at(lab)}
    return {k: dims[k] for k in DIM_ORDER if k in dims and any(v for v in dims[k]["by"].values())}


def group_order(dim: dict) -> list[str]:
    """묶음 순서: 설정에 적힌 순서(이름표 순서), 그 밖의 값은 뒤에."""
    seen = [g for g in dim["labels"] if g in set(dim["by"].values())]
    return seen + sorted({g for g in dim["by"].values() if g and g not in seen})


def bucket_specs() -> tuple[dict, dict, dict]:
    """config/score.yaml의 기준별 구간 → (백테스트 신호별 구간, 상승률 기간 묶음, 신호 → 기준)."""
    specs, variants, owner = {}, {}, {}
    for c in load_config("score")["criteria"]:
        b = c.get("buckets")
        if not b:
            continue
        if "{p}" in c["signal"]:
            sigs = [c["signal"].replace("{p}", str(p)) for p in [c["period"]] + [p for p in c["periods"] if p != c["period"]]]
            variants[c["key"]] = sigs
        else:
            sigs = [c["signal"]]
        for sig in sigs:
            specs[sig] = b
            owner[sig] = c
    return specs, variants, owner


def score_of(v: float, scale: float) -> int:
    """과거 검증 반영 점수: 50 + 50 × (값 ÷ scale), 0~100."""
    return int(round(50 + 50 * max(-1.0, min(1.0, v / scale))))


def bucket_section(bres: dict, owner: dict, dates: list[pd.Timestamp], scale: float, reg: dict | None = None,
                   dims: dict | None = None) -> list[str]:
    years = [pd.Timestamp(t).year for t in dates]
    camps = list((reg or {}).get("cfg", {}).get("camps", {}))
    camp_of = (reg or {}).get("camp", {})
    cn = {c: sum(1 for t in dates if camp_of.get(t) == c) for c in camps}
    lines = [
        "",
        "## 구간별 비교 (이듬해 상승률, 같은 구 가운데 대비)",
        "",
        "기준마다 값을 구간으로 나눠, 구간에 든 단위의 이듬해 ㎡당 중위가 변화가 **같은 구·같은 시점 단위들의 가운데보다 몇 %p 높았는지**를 "
        "시점마다 구했다(2026-12-16 사용자 요청). 상승률·구 대비 수준 변화·전세가율·전세가율 변화·전고점 대비는 시장 국면마다 값의 "
        "크기가 달라 구 안 5분위로 나눴다.",
        "",
        "- **단독**: 구간 단위들의 중위값. 다른 기준과 겹친 효과가 섞인다(예: 신축은 대개 대단지이고 거래가 많다).",
        "- **함께 고려**: 시점마다 모든 기준의 구간을 한 회귀에 넣어, 다른 기준이 같을 때의 구간 차이를 구했다(구간 단위 수로 가중한 평균이 0).",
        "- **점수에 쓴 값**: 함께 고려한 값의 시점 평균을 시점 사이 흔들림만큼 0 쪽으로 줄였다(평균 × max(0, 1 − 표준오차²/평균²)). "
        "시점마다 방향이 엇갈린 구간은 0에 가깝다. 앱에서 \"과거 검증 반영\"을 고르면 이 값으로 점수를 매긴다"
        f"(50 + 50 × 값 ÷ {scale * 100:.0f}%p, 0~100).",
        "- \"지금 목록에 없는 단지\": 그 뒤 재건축 등으로 없어졌거나 최근 12개월 거래가 없어 지금 조건(위치·세대수)을 모르는 단지. "
        "세대수·역·언덕·학교·학원·업무지구·조건 대비 가격에서 \"자료 없음\"과 섞이지 않게 따로 뒀다(앱의 단지는 여기 들지 않는다).",
        "- 구간에 단위가 20개보다 적은 시점은 비웠다(자료가 늦게 시작하는 기준은 옛 시점이 \"자료 없음\" 구간에만 든다). "
        "\"+시점\"은 값이 +였던 시점 수 / 값이 있는 시점 수다.",
    ]
    if camps:
        lines.append("- 정부 계열별 값은 함께 고려한 값의 그 계열 시점 평균이다("
                     + ", ".join(f"{(reg or {})['cfg']['camps'][c]} {cn[c]}개 시점" for c in camps) + ").")
    extra = [d for d in (dims or {}) if d != "gov"]
    if extra:
        lines.append("- " + "·".join(dims[d]["name"] for d in extra) + "별 값은 기준마다 접어 둔 표에 있다. 비교하는 해의 흐름으로 나눈 "
                     "같은 기간의 기록이라 \"그런 해에 어떤 단지가 더 올랐나\"를 볼 뿐 앞날을 점치는 데 쓸 수 없다(2026-12-17 사용자 결정: "
                     "거시 점수는 만들지 않음).")
    lines.append("")
    for sig, r in bres.items():
        c = owner[sig]
        title = c["name"] if "{p}" not in c["signal"] else f"{sig[1:]}년 {c['name']}"
        uni, j = r["uni"], r["joint"] or {}
        jt = j.get("by_t")
        head = "| 구간 | 단위×시점 | 단독 평균 (+시점) | 함께 고려 평균 (+시점) | " + "".join(
            f"{(reg or {})['cfg']['camps'][cp]} | " for cp in camps) + "점수에 쓴 값 | 점수 |"
        lines += [f"### {title}", "", head, "|---|---|---|---|" + "---|" * len(camps) + "---|---|"]
        for k, lab in enumerate(r["labels"]):
            um, up, ud = uni["mean"][k], uni["pos"][k], uni["dates"][k]
            jm = j["mean"][k] if j else float("nan")
            jp = j["pos"][k] if j else 0
            used = j["used"][k] if j else 0.0
            ucell = "—" if pd.isna(um) else f"{um * 100:+.1f}%p ({int(up)}/{int(ud)})"
            jcell = "—" if pd.isna(jm) else f"{jm * 100:+.1f}%p ({int(jp)}/{int(ud)})"
            ccells = ""
            for cp in camps:
                if jt is None:
                    ccells += "— | "
                    continue
                cols = [t for t in jt.columns if camp_of.get(pd.Timestamp(t)) == cp]
                v = jt.loc[k, cols].astype(float) if cols else pd.Series(dtype=float)
                v = v[v.notna()]
                ccells += ("— | " if v.empty else f"{v.mean() * 100:+.1f}%p ({int((v > 0).sum())}/{len(v)}) | ")
            lines.append(f"| {lab} | {r['n'][k]:,} | {ucell} | {jcell} | {ccells}{used * 100:+.2f}%p | {score_of(used, scale)} |")
        # 나눠 보기(서울 시장 흐름·금리·주가)별 함께 고려 평균: 접어 둔다 (v7~)
        if jt is not None:
            for dk in extra:
                dim = dims[dk]
                groups = group_order(dim)
                cnt = {g: sum(1 for t in dates if dim["by"].get(t) == g) for g in groups}
                lines += ["", f"<details><summary>{dim['name']}별 (함께 고려 평균, %p, +시점/시점)</summary>", "",
                          "| 구간 | " + " | ".join(f"{dim['labels'].get(g, g)} ({cnt[g]}개 시점)" for g in groups) + " |",
                          "|---|" + "---|" * len(groups)]
                for k, lab in enumerate(r["labels"]):
                    cells = []
                    for g in groups:
                        cols = [t for t in jt.columns if dim["by"].get(pd.Timestamp(t)) == g]
                        v = jt.loc[k, cols].astype(float) if cols else pd.Series(dtype=float)
                        v = v[v.notna()]
                        cells.append("—" if v.empty else f"{v.mean() * 100:+.1f} ({int((v > 0).sum())}/{len(v)})")
                    lines.append(f"| {lab} | " + " | ".join(cells) + " |")
                lines += ["", "</details>"]
        # 시점별 값 (함께 고려): 표가 넓어 접어 둔다
        if jt is not None:
            lines += ["", "<details><summary>시점별 값 (함께 고려, %p)</summary>", "",
                      "| 구간 | " + " | ".join(str(y) for y in years) + " |",
                      "|---|" + "---|" * len(years)]
            if camps:
                lines.append("| (정부) | " + " | ".join((reg or {})["pres"][t]["name"] if t in (reg or {}).get("pres", {}) else "—"
                                                          for t in dates) + " |")
            if "market" in (dims or {}):
                mlab = dims["market"]["labels"]
                lines.append("| (서울 시장 흐름) | " + " | ".join(mlab.get(dims["market"]["by"].get(t), "—") for t in dates) + " |")
            for k, lab in enumerate(r["labels"]):
                cells = []
                for t in dates:
                    v = jt.loc[k, t] if (t in jt.columns and k in jt.index) else float("nan")
                    cells.append("—" if pd.isna(v) else f"{v * 100:+.1f}")
                lines.append(f"| {lab} | " + " | ".join(cells) + " |")
            lines += ["", "</details>"]
        lines.append("")
    return lines


def checked(summ: pd.DataFrame) -> dict[str, tuple[str, str]]:
    """검증 결과가 있는 기준만 (SIGNALS 순서 그대로)."""
    have = set(summ["signal"])
    return {k: v for k, v in SIGNALS.items() if k in have}


def _dcell(dsum: pd.DataFrame, dim: str, group: str, sig: str, h: int = 1) -> str:
    r = dsum[(dsum["dim"] == dim) & (dsum["group"] == group) & (dsum["signal"] == sig) & (dsum["h"] == h)]
    if r.empty:
        return "—"
    r = r.iloc[0]
    return f"{rho(r['rho_mean'])} ({int(r['rho_pos'])}/{int(r['dates'])})"


def dims_section(summ: pd.DataFrame, dims: dict, dsum: pd.DataFrame | None) -> list[str]:
    """나눠 보기(정부 계열 밖)별 ρ 평균 표와 상승기 탄력·약세기 방어력이 이어졌는지 (v7~)."""
    if dsum is None or dsum.empty:
        return []
    lines: list[str] = []
    extra = [k for k in dims if k != "gov"]
    if extra:
        lines += [
            "", "## 나눠 보기 (1년 뒤 ρ 평균)", "",
            "비교하는 해의 흐름마다 기준 시점을 나눠 구 안 순위 상관(ρ)의 평균을 봤다(괄호는 +였던 시점 수 / 시점 수). 같은 기간의 흐름으로 "
            "나눈 사실 기록이며, 그해 흐름은 지나야 알 수 있으므로 미리 고르는 데 쓸 수 없다. 정부 계열별 값은 위 요약 표에 있다.", "",
        ]
        for k in extra:
            dim = dims[k]
            groups = group_order(dim)
            cnt = {g: sum(1 for v in dim["by"].values() if v == g) for g in groups}
            lines += [f"### {dim['name']}", "",
                      "| 기준 | " + " | ".join(f"{dim['labels'].get(g, g)} ({cnt[g]}개 시점)" for g in groups) + " |",
                      "|---|" + "---|" * len(groups)]
            for key, (name, _) in checked(summ).items():
                lines.append(f"| {name} | " + " | ".join(_dcell(dsum, k, g, key) for g in groups) + " |")
            lines.append("")
    have = set(summ["signal"])
    if {"mu", "mw"} & have and "market" in dims:
        lab = dims["market"]["labels"]
        lines += [
            "", "## 상승기 탄력·약세기 방어력은 이어졌나 (1년 뒤)", "",
            f"기준 시점까지 서울이 {lab.get('up', 'up')}(또는 {lab.get('down', 'down')})에 같은 구 가운데보다 더 올랐던 단지가 그다음 해에도 "
            "같은 구 안에서 더 올랐는지 봤다(구 안 순위 상관 ρ). 다음 해가 같은 흐름이었던 시점만 따로 본 값이 \"그런 해마다 그랬나\"에 가깝다. "
            "+면 이어졌다는 뜻이다.", "",
            f"| 기준 | 모든 시점 | 다음 해가 {lab.get('up', 'up')} | 다음 해가 {lab.get('mid', 'mid')} | 다음 해가 {lab.get('down', 'down')} | 판정 (1년) |",
            "|---|---|---|---|---|---|",
        ]
        for key in ("mu", "mw"):
            r = summ[(summ["signal"] == key) & (summ["h"] == 1)]
            if r.empty:
                continue
            r = r.iloc[0]
            lines.append(f"| {SIGNALS[key][0]} | {rho(r['rho_mean'])} ({int(r['rho_pos'])}/{int(r['dates'])}) | "
                         + " | ".join(_dcell(dsum, "market", g, key) for g in ("up", "mid", "down")) + f" | {r['verdict']} |")
        lines.append("")
    return lines


MACRO_NAMES = {"kospi": "코스피", "base_rate": "기준금리", "mortgage_rate": "주담대 금리(신규취급액)", "ktb3": "국고채 3년"}


def macro_section(macro: dict | None) -> list[str]:
    """서울 전체와 금리·주가 (사실 기록, v7~): 같은 해·1년 전 상관과, 서울 시장 흐름별 기준금리 흐름 해 수. 자료가 없으면 빈 목록."""
    if not macro:
        return []
    corr, phase, rate, mlab, rlab = macro["corr"], macro["phase"], macro.get("rate"), macro["mlab"], macro["rlab"]
    n = int(phase.notna().sum())
    out = [
        "### 서울 전체와 금리·주가 (사실 기록)",
        "",
        f"해마다 같은 12개월 창으로 서울 같은 단지 기준 변화와 금리·주가 12개월 평균의 변화(코스피는 %, 금리는 %p)를 맞춰 피어슨 상관을 냈다"
        f"(해 {n}개 안팎). \"1년 전\"은 그 앞 해의 금리·주가 변화와 그해 서울 변화의 상관이다. 해 수가 적어 우연의 영향이 크고, "
        "원인과 결과를 뜻하지 않는다(대출 규제·공급·경기와 섞여 있다). 앱 상세의 \"서울 전체와 금리·주가\"와 같은 계산이다.",
        "",
        "| 계열 | 같은 해 상관 (해 수) | 1년 전 상관 (해 수) |",
        "|---|---|---|",
    ]
    f = lambda v, k: "—" if pd.isna(v) else f"{v:+.2f} ({int(k)})"  # noqa: E731
    for r in corr.itertuples(index=False):
        out.append(f"| {MACRO_NAMES.get(r.series, r.series)} | {f(r.same, r.same_n)} | {f(r.lag, r.lag_n)} |")
    out.append("")
    if rate is not None and rate.notna().any():
        out += [
            "서울 시장 흐름별로 그해 기준금리 흐름(앞 12개월 평균 대비 ±0.25%p)을 센 해 수:",
            "",
            "| 서울 시장 흐름 | " + " | ".join(rlab[g] for g in ("down", "flat", "up")) + " |",
            "|---|---|---|---|",
        ]
        for ph in ("up", "mid", "down"):
            ks = [k for k, v in phase.items() if v == ph]
            cnt = {g: sum(1 for k in ks if rate.get(k) == g) for g in ("down", "flat", "up")}
            out.append(f"| {mlab[ph]} ({len(ks)}해) | {cnt['down']} | {cnt['flat']} | {cnt['up']} |")
        out.append("")
    return out


def write_doc(as_of: pd.Timestamp, dates: list[pd.Timestamp], res: pd.DataFrame, summ: pd.DataFrame, panel: pd.DataFrame,
              bres: dict | None = None, owner: dict | None = None, reg: dict | None = None,
              dims: dict | None = None, dsum: pd.DataFrame | None = None, yearly: dict | None = None,
              macro: dict | None = None) -> str:
    """yearly: {기준 시점: {"seoul": 서울 같은 단지 기준 변화, "kospi_ch", "base_rate_ch"}} (비교하는 해의 값, v7~)
    macro: 서울 전체와 금리·주가 사실 기록 (macro_section, 금리·주가 자료가 있을 때만)"""
    dims = dims or {}
    yearly = yearly or {}
    d = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d")  # noqa: E731
    lines = [
        "# 점수 기준 검증 (과거 자료 백테스트)",
        "",
        f"> `scripts/backtest_signals_v7.py`가 만든 문서다. 데이터 기준일 {d(as_of)}. 직접 고치지 말고 스크립트를 다시 실행한다.",
        "",
        "## 무엇을 봤나",
        "",
        "과거 어느 시점에 각 기준값이 높았던 단지가 **그 뒤에 더 올랐는지, 덜 올랐는지**를 봤다. "
        "앱의 \"내 기준 점수\"에서 기준마다 기본 방향(높을수록 좋게 볼지, 낮을수록 좋게 볼지)을 정하는 참고 자료다. "
        "**미래 가격을 예측하는 자료가 아니다.**",
        "",
        f"- 기준 시점: {d(dates[0])}부터 {d(dates[-1])}까지 매년 같은 날 ({len(dates)}개). 실거래 매매 자료가 2006년 1월부터 있어"
        " 그 뒤 시점만 본다(전월세는 2011년 1월부터라 전세가율 기준은 2011년 시점부터).",
        "- 기준값은 그 시점까지의 거래만으로 계산했다(그 뒤 자료를 보지 않음). 계산 방법은 `docs/metrics.md`와 같다.",
        "- 이후 변화: 기준 시점 다음 12개월 ㎡당 중위가에서 그다음 12개월(1년 뒤)·그다음다음 12개월(2년 뒤)까지의 변화.",
        "  기준 시점이 든 12개월을 출발점으로 쓰지 않는 것은, 같은 거래가 기준값과 출발점에 함께 들어가 생기는 가짜 되돌림"
        "(우연히 높게 찍힌 중위가가 다음 해 내려 보이는 것)을 막기 위해서다.",
        "- 대상: 기준 시점까지 12개월 거래 3건 이상, 이후 두 12개월 모두 3건 이상인 단지 × 면적 그룹. 비교 단위가 10개 이상인 구만.",
        "- **같은 구 안에서** 비교했다: 구마다 기준값과 이후 변화를 백분위 순위로 바꾼 뒤 모아서 상관계수(ρ)를 구했다. "
        "+면 기준값이 높은 단지가 더 올랐다는 뜻이다. \"상위−하위\"는 구 안 기준값 상위 20% 단지와 하위 20% 단지의 이후 변화 중위값 차이다.",
        "- 판정: 시점의 4분의 3 이상에서 ρ의 부호가 같고 평균 |ρ| ≥ 0.05이며, 민주당 계열 정부 시점과 보수 정당 계열 정부 시점 "
        "각각에서도 과반의 부호가 같으면 \"높을수록\" 또는 \"낮을수록\", 아니면 \"일정하지 않음\". (v5까지는 2019년부터 6개 시점에서 "
        "\"모든 시점이 같은 방향\"이었다.)",
        "",
    ]
    camps = list((reg or {}).get("cfg", {}).get("camps", {}))
    camp_names = (reg or {}).get("cfg", {}).get("camps", {})
    if reg and reg.get("pres"):
        mk_lab = dims.get("market", {}).get("labels", {})
        mk_by = dims.get("market", {}).get("by", {})
        xcols = [(k, dims[k]["name"]) for k in ("kospi", "base_rate") if k in dims]
        lines += [
            "## 정부 기간과 시장 흐름",
            "",
            "부동산 시장은 정부의 대출·세제·공급 정책에 따라 크게 달라지므로(2026-12-16 사용자 요청), 기준 시점마다 비교 기간의 정부를 붙여 "
            "정부 계열별로도 나눠 봤다. 비교는 T 다음 12개월과 그다음 12개월이므로, 두 기간의 가운데(T + 6개월 ~ T + 18개월)에 가장 오래 "
            "재임한 대통령의 정부로 본다(임기와 출처는 `config/regimes.yaml`). 정부 계열은 대통령이 속한 정당 계열로 나눈 이름표이며, "
            "같은 시기의 금리·경기·공급 같은 다른 요인과 섞여 있어 정부 정책만의 효과로 읽을 수 없다.",
            "",
            "시장 흐름(v7, 2026-12-17)은 비교하는 해(T 다음 12개월 → 그다음 12개월)의 서울 같은 단지 기준 변화(두 창 모두 거래 3건 이상인 "
            "단위 변화의 중위값)로 나눴다: +5% 이상 많이 오른 해, +2% 미만 약했던 해(내린 해 포함), 그 사이 보통(`config/market.yaml`)."
            + (" 금리·주가 흐름은 같은 두 12개월의 기준금리 평균 차이(±0.25%p)와 코스피 평균 변화(한국은행 ECOS, `config/macro.yaml`)로 나눴다."
               if xcols else " 금리·주가 자료(한국은행 ECOS, `scripts/collect_macro_v1.py`)는 아직 받지 않아 그 흐름으로는 나눠 보지 않았다."),
            "",
            ("| 기준 시점 | 비교 기간 (가운데) | 정부 | 계열 | 서울 같은 단지 기준 변화 | 시장 흐름 | "
             + "".join(f"{n} | " for _, n in xcols)).rstrip(),
            "|---|---|---|---|---|---|" + "---|" * len(xcols),
        ]
        for t in dates:
            p = reg["pres"].get(t)
            y = yearly.get(t, {})
            mid = f"{(t + pd.DateOffset(months=6)).strftime('%Y-%m')} ~ {(t + pd.DateOffset(months=18)).strftime('%Y-%m')}"
            ch = y.get("seoul")
            xc = ""
            for key, _ in xcols:
                v = y.get(f"{key}_ch")
                lab = dims[key]["labels"].get(dims[key]["by"].get(t), "—")
                txt = "—" if v is None or pd.isna(v) else (f"{v * 100:+.1f}%" if key == "kospi" else f"{v:+.2f}%p")
                xc += f"{txt} ({lab}) | "
            lines.append((f"| {d(t)} | {mid} | {p['name'] if p else '—'} | {camp_names.get(p['camp'], '') if p else '—'} | "
                          f"{'—' if ch is None or pd.isna(ch) else f'{ch * 100:+.1f}%'} | {mk_lab.get(mk_by.get(t), '—')} | {xc}").rstrip())
        lines.append("")
        lines += macro_section(macro)
    hcols = "".join(f"1년 뒤 ρ: {camp_names[c]} (+시점/전체) | " for c in camps)
    lines += [
        "## 요약",
        "",
        "| 기준 | 정의 | 1년 뒤 ρ 평균 (+시점/전체) | 1년 뒤 상위−하위 | " + hcols + "2년 뒤 ρ 평균 (+시점/전체) | 2년 뒤 상위−하위 | 판정 (1년 / 2년) |",
        "|---|---|---|---|" + "---|" * len(camps) + "---|---|---|",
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
            if h == 1:
                for c in camps:
                    dc = int(r.get(f"dates_{c}", 0) or 0)
                    cells.append("—" if dc == 0 else f"{rho(r[f'rho_mean_{c}'])} ({int(r[f'rho_pos_{c}'])}/{dc})")
            verdicts.append(r["verdict"])
        if len(cells) < 4 + len(camps):
            cells = cells[:2] + ["—"] * len(camps) + cells[2:]
        lines.append(f"| {name} | {desc} | {' | '.join(cells)} | {' / '.join(verdicts)} |")
    s1 = summ[summ["h"] == 1]
    same = [f"{SIGNALS[r.signal][0]}({r.verdict})" for r in s1.itertuples() if r.verdict in ("높을수록", "낮을수록")]
    mixed = [SIGNALS[r.signal][0] for r in s1.itertuples() if r.verdict == "일정하지 않음"]
    lines += [
        "",
        f"**한눈에 (1년 뒤)**: 대부분의 시점·두 정부 계열에서 같은 방향 — {', '.join(same) if same else '없음'}. "
        f"시점이나 정부 계열에 따라 방향이 달랐던 기준 — {', '.join(mixed) if mixed else '없음'}. "
        "\"낮을수록\"은 기준값이 낮았던 단지가 이듬해 같은 구 안에서 더 오른 쪽이었다는 뜻이다.",
    ]
    lines += dims_section(summ, dims, dsum)
    lines += [
        "",
        "## 시점별 결과 (1년 뒤, 구 안 순위 상관 ρ)",
        "",
        "| 기준 | " + " | ".join(d(t)[:4] for t in dates) + " |",
        "|---|" + "---|" * len(dates),
    ]
    if reg and reg.get("pres"):
        lines.append("| (정부) | " + " | ".join(reg["pres"][t]["name"] if t in reg["pres"] else "—" for t in dates) + " |")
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
        "서울 같은 단지 기준 해마다 변화와 시장 흐름은 위 \"정부 기간과 시장 흐름\" 표에 있다.",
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
    scfg = load_config("score")
    if bres:
        lines += bucket_section(bres, owner or {}, dates, float(scfg["evidence"]["scale"]), reg, dims)
    groups = {g["key"]: g["name"] for g in scfg.get("groups", [])}
    lines += [
        "",
        "## 앱 기본값 (`config/score.yaml`)",
        "",
        "\"내 기준 점수\"는 가격 판단 묶음과 내 조건(교통·학군·단지) 묶음을 따로 평균한 뒤 가격 판단 비중"
        f"(기본 {scfg['balance']['default']:.0%})으로 섞는다. 방향은 위 검증에서 대부분의 시점·두 정부 계열에서 같은 방향이었던 기준은 그 방향을, "
        "일정하지 않았던 기준은 흔히 쓰는 방향을 따른다. 사용자가 앱에서 기준마다 방향·가중치를 바꾸고, 내 조건 빠른 설정"
        "(출퇴근·학군·초품아·신축·대단지)과 점수 매기는 방법(후보 안 순위 / 과거 검증 반영)을 고를 수 있다.",
        "",
        "| 묶음 | 기준 | 기본 가중치 | 기본 방향 | 근거 |",
        "|---|---|---|---|---|",
    ]
    for c in scfg["criteria"]:
        sig = c.get("signal", c["key"]).replace("{p}", str(c.get("period", "")))
        if sig not in checked(summ) and c["basis"] != "backtest":
            continue   # 자료가 없어 검증하지 않은 기준(앱에도 나오지 않음)
        v1 = summ[(summ["signal"] == sig) & (summ["h"] == 1)]
        vtxt = v1["verdict"].iloc[0] if len(v1) else "—"
        basis = (f"과거 자료 검증 (1년 뒤 판정: {vtxt})" if c["basis"] == "backtest"
                 else f"흔히 쓰는 방향 (1년 뒤 판정: {vtxt})")
        period = f" (기본 {c['period']}년)" if "period" in c else ""
        lines.append(f"| {groups.get(c.get('group'), '')} | {c['name']}{period} | {scfg['weight_labels'][c['weight']]} | "
                     f"{c['labels'][c['dir']]} | {basis} |")
    held = [c for c in scfg["criteria"] if c.get("hold")]
    if held:
        lines += [""] + [
            f"- 판단 보류: \"{c['name']}\"은 \"후보 안 순위\"에서 고른 방향 쪽으로 많이 벗어난 값(낮을수록이면 "
            f"{c['hold']['low']:+.0%} 미만, 높을수록이면 {c['hold']['high']:+.0%} 이상)을 순위에서 빼고 가운데 점수"
            f"({scfg.get('missing_percentile', 50)})를 준다. 자료에 없는 약점·장점일 가능성이 크고, 위 구간별 비교에서 그 구간의 "
            "\"점수에 쓴 값\"이 0에 가깝거나 반대였기 때문이다."
            for c in held
        ]
    lines += [
        "",
        "## 읽을 때 주의",
        "",
        "- 시장 국면(2006~2008 급등, 2008~2013 침체, 2014~2021 상승, 2022 급락, 2023~2024 회복, 2025~2026 핵심지 상승)과 정부에 따라 "
        "결과가 달라진다. 정부 계열별 값은 같은 시기의 금리·경기·공급과 섞여 있다.",
        "- 시장 흐름(그리고 금리·주가 흐름)별 값은 비교하는 해의 흐름으로 나눈 같은 기간의 기록이다. 그해 흐름은 그해가 지나야 알 수 있으므로 "
        "\"앞으로 오를 해라면 이런 단지\"처럼 미리 고르는 데 쓸 수 없다. 묶음마다 시점이 2~12개라 우연의 몫도 크다.",
        "- 상승기 탄력·약세기 방어력은 기준 시점까지 끝난 해만으로 다시 계산했다. 많이 오른 해가 2008년 뒤 2015년에야 다시 와서 "
        "상승기 탄력은 2015년 시점부터, 약세기 방어력은 2011년 시점부터 값이 있다.",
        "- 상관계수가 작다. 기준값 하나로 단지 사이 이후 변화의 차이를 설명하는 정도는 매우 낮다.",
        "- 과거에 그랬다고 앞으로도 그렇다는 보장은 없다. 앱의 점수는 상대 비교이며 미래 가격을 예측하지 않는다.",
        f"- 구간별 비교의 \"점수에 쓴 값\"은 {len(dates)}개 시점의 평균을 흔들림만큼 줄인 것이라, 한 국면이나 한 정부 계열에서만 크게 나타난 "
        "차이는 작게 남는다.",
        "- 옛 시점일수록 지금 조건을 과거에 쓴 차이가 커진다: 2006년 이후 새로 연 노선(9호선 2009~, 신분당선 2011~, 우이신설선 2017, "
        "신림선 2022 등)과 학교·학원, 재건축으로 바뀐 세대수가 옛 시점의 역세권·업무지구 접근성·학군·세대수 비교에 섞인다.",
        "- 조건 대비 가격은 기준 시점마다 그 시점까지의 거래로 다시 계산했지만 조건(세대수·역·학교·학원·업무지구)은 지금 값을 썼다.",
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


def write_json(as_of: pd.Timestamp, dates: list[pd.Timestamp], summ: pd.DataFrame, bres: dict | None = None,
               reg: dict | None = None, dims: dict | None = None, dsum: pd.DataFrame | None = None) -> None:
    dims = dims or {}
    out = {
        "as_of": as_of.strftime("%Y-%m-%d"),
        "dates": [pd.Timestamp(t).strftime("%Y-%m-%d") for t in dates],
        "signals": {},
        # 구간별 비교 (v0.15~): 신호별 구간 정의·단독·함께 고려·점수에 쓸 값, 나눠 보기별 값(byd: 정부 계열·서울 시장 흐름·금리·주가, v7~)
        "buckets": to_json(bres, dims={k: v["by"] for k, v in dims.items()}) if bres else {},
        # 나눠 보기 정의 (v7~): 이름, 묶음 이름, 기준 시점(dates)마다 묶음
        "dims": {k: {"name": v["name"], "labels": v["labels"], "by_date": [v["by"].get(t) for t in dates]} for k, v in dims.items()},
    }
    if reg and reg.get("pres"):
        # 정부 기간 (config/regimes.yaml): 계열 이름, 기준 시점마다 [대통령, 계열]
        out["regimes"] = {
            "camps": reg["cfg"]["camps"],
            "presidents": [{k: p.get(k) for k in ("name", "party", "camp", "start", "end")} for p in reg["cfg"]["presidents"]],
            "by_date": [[reg["pres"][t]["name"], reg["pres"][t]["camp"]] if t in reg["pres"] else [None, None] for t in dates],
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
            camps = list((reg or {}).get("cfg", {}).get("camps", {}))
            if camps:
                # 정부 계열별 [ρ 평균, +시점, 시점 수]
                item[f"h{h}"]["camps"] = {
                    c: [None if pd.isna(r.get(f"rho_mean_{c}")) else round(float(r[f"rho_mean_{c}"]), 4),
                        int(r.get(f"rho_pos_{c}", 0) or 0), int(r.get(f"dates_{c}", 0) or 0)] for c in camps
                }
            if dsum is not None and not dsum.empty and h == 1:
                # 나눠 보기별 [ρ 평균, +시점, 시점 수] (v7~)
                sub = dsum[(dsum["signal"] == key) & (dsum["h"] == h)]
                item[f"h{h}"]["dims"] = {
                    dk: {str(x.group): [round(float(x.rho_mean), 4), int(x.rho_pos), int(x.dates)]
                         for x in sub[sub["dim"] == dk].itertuples(index=False)}
                    for dk in dims if (sub["dim"] == dk).any()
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
    t0 = time.time()
    trades, rents = load_trades(), load_rents()
    # 첫 기준 시점: 자료 첫해 (FIRST_YEAR보다 늦게 시작하면 그 해). 마지막: 1·2년 뒤 변화가 있는 (기준일 − 2년)년
    first = max(FIRST_YEAR, int(pd.Timestamp(trades["deal_date"].min()).year))
    offsets = [as_of.year - y for y in range(first, as_of.year - 1)]
    cfg = metric_config()
    # 옛 시점에서도 1·2·3년 상승률·직전 5년 평균을 계산하도록 과거 비교 창을 넓힌다(자료가 없는 창은 비어 그 기준만 빠진다)
    cfg = {**cfg, "history": {**cfg.get("history", {}), "max_years": max(offsets) + 6}}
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
    vstatic = static_table(complexes)
    if vstatic[["lat", "lon"]].notna().all(axis=1).sum() == 0:
        log.warning("단지 좌표가 없어 조건 대비 가격 기준은 건너뜁니다.")
        vstatic = None
    # 시장 흐름별 과거 기록 (v7~): 해마다 서울·구 같은 단지 기준 변화와 단위의 구 가운데 대비 차이 → 기준 시점마다 상승기 탄력·약세기 방어력
    mcfg = market_config()
    mk = market_facts(apply_filters(trades, cfg), as_of, cfg, mcfg, complex_info(trades)["sgg_cd"])
    market = {"unit": mk["unit"], "phase": mk["phase"], "min_years": int(mcfg["min_years"])}
    panel, res, summ = run(trades, None if rents.empty else rents, as_of, cfg, offsets, HORIZONS, static=static,
                           value_static=vstatic, vcfg=value_config() if vstatic is not None else None, market=market)
    dates = sorted(pd.Timestamp(t) for t in panel["t"].unique())
    reg = regimes_for(dates)
    summ = summarize(res, reg["camp"])   # 정부 계열별 열과 판정 (data_pipeline/backtest.summarize)
    # 금리·주가 (data/ref/macro_monthly.csv가 있을 때만): 같은 12개월 창 평균의 변화로 나눠 보기 이름표
    monthly, xcfg, ym, macro_lab = load_macro(), None, None, None
    if monthly is not None:
        xcfg = macro_config()
        ym = yearly_macro(window_means(monthly, mk["windows"], int(xcfg["window"]["min_months"])))
        macro_lab = dim_labels(ym, xcfg)
    else:
        log.info("금리·주가 자료(data/ref/macro_monthly.csv)가 없어 그 나눠 보기는 건너뜁니다 "
                 "(scripts/collect_macro_v1.py, 환경변수 ECOS_API_KEY 필요).")
    dims = dims_for(dates, as_of, reg, mk, mcfg, macro_lab, xcfg)
    dsum = by_dims(res, {k: v["by"] for k, v in dims.items()})
    seoul = mk["seoul"].set_index("k")["ch"]
    yi = ym.set_index("k") if ym is not None else None
    yearly = {}
    for t in dates:
        k = as_of.year - t.year - 2
        rec = {"seoul": seoul.get(k)}
        if yi is not None and k in yi.index:
            rec.update({"kospi_ch": yi.at[k, "kospi_ch"], "base_rate_ch": yi.at[k, "base_rate_ch"]})
        yearly[t] = rec
    specs, variants, owner = bucket_specs()
    t1 = time.time()
    # 지금 목록(좌표가 있는 단지)에 없는 단지는 지금 조건으로 매기는 기준에서 따로 둔다 (그 뒤 재건축 등으로 없어진 단지)
    listed = set(vstatic.index[vstatic[["lat", "lon"]].notna().all(axis=1)]) if vstatic is not None else set()
    gone = ~panel["apt_id"].isin(listed) if listed else None
    if gone is not None:
        log.info(f"지금 목록에 없는 단지의 단위×시점: {int(gone.sum()):,}행 ({gone.mean():.1%})")
    bres = bucket_backtest(panel, specs, variants, gone=gone, gone_sigs={"hh", "sd", "hl", "el", "ac", "cm", "vr"})
    log.info(f"구간별 비교: 기준(신호) {len(bres)}개 ({time.time() - t1:.0f}초)")
    macro = None
    if ym is not None:
        # 서울 전체와 금리·주가 (사실 기록): 시장 흐름 해 전체(k = 0..max_years−1)로 상관과 흐름별 해 수
        macro = {"corr": macro_corr(seoul, ym), "phase": mk["phase"], "rate": macro_lab.get("base_rate"),
                 "mlab": mcfg["phase"]["labels"], "rlab": xcfg["dims"]["base_rate"]["labels"]}
    write_doc(as_of, dates, res, summ, panel, bres, owner, reg, dims, dsum, yearly, macro)
    write_json(as_of, dates, summ, bres, reg, dims, dsum)
    log.info("나눠 보기: " + ", ".join(f"{v['name']} {sum(1 for x in v['by'].values() if x)}개 시점" for v in dims.values()))
    log.info(f"검증: 기준 시점 {len(dates)}개 ({dates[0].date()}~{dates[-1].date()}) · 단위×시점 {len(panel):,}행 ({time.time() - t0:.0f}초)")
    for r in summ.itertuples(index=False):
        log.info(f"  {SIGNALS[r.signal][0]:<12} {r.h}년 뒤: ρ 평균 {r.rho_mean:+.3f} (+{r.rho_pos}/{r.dates}) · 상위−하위 {r.spread_mean * 100:+.1f}%p → {r.verdict}")
    log.info(f"→ {DOC.relative_to(ROOT)}, {(APP_DATA_DIR / 'backtest.json').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
