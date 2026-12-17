"""지표 → 앱이 읽는 정적 JSON (app/public/data/).

파일 구성 (형식 설명: docs/data_schema.md)
- meta.json            데이터 기준일, 계산 기준, 부대비용 기준값, 면적 그룹, 구·서울 비교 지표, 출처
- list/{구코드}.json    목록 화면용 단위 요약 (구를 고를 때마다 그 구 파일만 읽는다)
- detail/{구코드}.json  상세 화면용 분기·연 시계열, 기간별 중위가, 전고점, 최근 거래 내역,
                       단지 정보(cx: 공동주택 단지 정보와 연결된 단지만 — 세대수·동수·사용승인일·주차 등)
- lines/{노선id}.json   지하철 노선으로 찾기: 역 순서·구간·환승과 역마다 가까운 단지·직선거리 (v0.17~)
- map/points.json      지도: 앱 목록 단지의 위치(바탕 지도 map/base.json과 같은 평면 좌표, base.json이 있을 때만, v0.22~)
- 나홀로 아파트 판정(v0.19~): 목록 dn·so, 상세 sl, meta.solo (data/ref/complex_solo.csv, scripts/build_solo_v1.py)

키 이름은 파일 크기를 줄이려고 짧게 썼고, 뜻은 docs/data_schema.md에 적어 두었다.
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from .basemap import Proj, points_obj
from .commute import load_commute
from .lines import line_files, lines_config, load_line_stations, usable_stations
from .location import REF_DIR, load_location
from .macro import COLS as MACRO_COLS, hike_periods, load_macro, macro_config, rate_steps, window_means, yearly_macro
from .school_zone import load_school_zone
from .settings import APP_DATA_DIR, load_config, now_kst, seoul_regions
from .solo import ONE, is_solo, load_solo
from .value import UNIT, accuracy, build_input, condition_value, effects, label_shares, static_table, value_config

SOURCES = [
    {"name": "국토교통부_아파트 매매 실거래가 상세 자료", "provider": "공공데이터포털(data.go.kr)", "id": "15126468"},
    {"name": "국토교통부_아파트 전월세 실거래가 자료", "provider": "공공데이터포털(data.go.kr)", "id": "15126474"},
]
KAPT_SOURCES = [
    {"name": "국토교통부_공동주택 단지 목록제공 서비스", "provider": "공공데이터포털(data.go.kr)", "id": "15057332"},
    {"name": "국토교통부_공동주택 기본 정보제공 서비스", "provider": "공공데이터포털(data.go.kr)", "id": "15058453"},
]


def _f(x, nd: int = 1):
    return None if x is None or pd.isna(x) else round(float(x), nd)


def _i(x):
    return None if x is None or pd.isna(x) else int(round(float(x)))


def _date(x):
    return None if x is None or pd.isna(x) else pd.Timestamp(x).strftime("%Y-%m-%d")


def _window_dates(win) -> list[str]:
    start, end = win
    return [(start + pd.Timedelta(days=1)).strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")]


def _area_block(row, ix: pd.DataFrame | None = None, years: list[int] | None = None) -> dict:
    out = {
        "n": _i(row["n_recent"]), "ppm": _f(row["ppm_recent"]),
        "n5": _i(row["n_y5"]), "ppm5": _f(row["ppm_y5"]),
        "n10": _i(row["n_y10"]), "ppm10": _f(row["ppm_y10"]),
        "c5": _f(row["cagr_y5"], 4), "c10": _f(row["cagr_y10"], 4),
    }
    for y in years or []:
        out[f"c{y}"] = _f(row.get(f"ch{y}"), 4)
    if ix is not None:
        # 같은 단지 기준 상승 배수 [k, g_k(k년 전 → 최근), 비교한 단위 수] — 앱에서 구 대비 상대 위치의 과거 기준값을 만들 때 쓴다
        out["ix"] = [[int(r.k), _f(r.g, 4), int(r.units)] for r in ix.sort_values("k").itertuples(index=False)]
    return out


def _s(x):
    return None if x is None or (not isinstance(x, str) and pd.isna(x)) or str(x).strip() == "" else str(x).strip()


def _ymd(x):
    """'20131224' → '2013-12-24' (형식이 다르면 None)."""
    t = _s(x)
    return f"{t[:4]}-{t[4:6]}-{t[6:8]}" if t and len(t) == 8 and t.isdigit() else None


def complex_block(r: dict) -> dict:
    """공동주택 단지 정보 한 단지 (상세 파일 cx). 키 뜻은 docs/data_schema.md."""
    return {
        "k": r["kapt_code"], "kn": _s(r.get("kapt_name")), "m": r["method"],
        "hh": _i(r.get("hh")), "hr": _i(r.get("hh_rental")) or 0, "ho": _i(r.get("hh_own")),
        "hf": bool(r.get("households_from_ho")) if not pd.isna(r.get("households_from_ho")) else False,
        "dc": _i(r.get("dong_cnt")), "tf": _i(r.get("top_floor")), "ud": _ymd(r.get("use_date")),
        # 전용면적별 세대수가 실거래 면적과 크게 어긋나는 단지는 싣지 않는다 (kapt_match.area_band_conflict)
        "ab": None if bool(r.get("ab_conflict", False)) else [_i(r.get(c)) for c in ("hh_le60", "hh_60_85", "hh_85_135", "hh_gt135")],
        "pk": _i(r.get("parking")),
        "st": _s(r.get("sale_type")), "ht": _s(r.get("heat_type")), "hl": _s(r.get("hall_type")),
        "at": _s(r.get("apt_type")), "bd": _s(r.get("builder")),
        "sl": _s(r.get("subway_line")), "ss": _s(r.get("subway_station")), "sw": _s(r.get("subway_walk")),
        "bw": _s(r.get("bus_walk")),
    }


def _dump(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def _now_block(now_res: dict) -> dict | None:
    """지금 기준 가격의 기준: 기준 달, 계산 기준값, 기준 달까지 12개월 같은 단지 기준 가격 변화(서울·구)."""
    if not now_res or now_res.get("target") is None:
        return None
    t = int(now_res["target"])
    ch = now_res.get("change") or {}
    return {
        **{k: now_res["cfg"][k] for k in ("last_trades", "max_gap_months", "index_months", "min_month_n", "target_min_n", "stale_days")},
        "target": f"{t // 12}-{t % 12 + 1:02d}",
        "ch12": {"seoul": _f(ch.get("seoul"), 4), "gu": {k: _f(v, 4) for k, v in (ch.get("gu") or {}).items()}},
    }


LOCATION_RULES = {"walk_m": 800, "walk_note": "역세권은 도보 10분(약 800m) 기준(CLAUDE.md 11-3). 거리는 직선이라 실제 걷는 길은 더 길다"}


def _loc_list(r: dict | None, sz: dict | None = None, cm: dict | None = None) -> dict:
    """목록 위치 값: 가까운 역·거리·높이 차(v0.9~), 초등학교 거리·학원 수, 업무지구 원값(v0.10~)."""
    out = {"sn": None, "sd": None, "hd": None} if r is None else {
        "sn": _s(r.get("st_name")), "sd": _i(r.get("st_m")), "hd": _f(r.get("hd_m"), 1)}
    if sz is not None:
        out.update({"el": _i(sz.get("el_m")), "ac": _i(sz.get("ac_n"))})
    if cm is not None:
        out["cm"] = _f(cm.get("raw"), 3)
    return out


def _loc_detail(r: dict) -> dict:
    """상세 위치 블록: 좌표, 가까운 역(이름·노선·직선거리), 800m 안 역 수, 단지·역 지면 높이(m)."""
    return {"lat": _f(r.get("lat"), 6), "lon": _f(r.get("lon"), 6), "sn": _s(r.get("st_name")), "sl": _s(r.get("st_lines")),
            "sd": _i(r.get("st_m")), "n8": _i(r.get("st_n800")), "g": _f(r.get("ground_m"), 1),
            "sg": _f(r.get("st_ground_m"), 1), "hd": _f(r.get("hd_m"), 1)}


def _school_detail(sz: dict) -> dict:
    """상세 학군 값: 가까운 공립 초등학교 이름·직선거리, 800m 안 수, 반경 안 학원·교습소 수와 건물 수."""
    return {"en": _s(sz.get("el_name")), "ed": _i(sz.get("el_m")), "e8": _i(sz.get("el_n800")),
            "an": _i(sz.get("ac_n")), "ab": _i(sz.get("ac_b"))}


def _commute_detail(cm: dict, keys: list[str]) -> dict:
    """상세 업무지구 시간: {key: [분, 출발역, 도보 분, 환승 수]}와 원값."""
    out = {k: [_f(cm.get(f"{k}_min"), 1), _s(cm.get(f"{k}_from")), _f(cm.get(f"{k}_walk"), 1), _i(cm.get(f"{k}_tr"))]
           for k in keys}
    return {"cw": out, "cr": _f(cm.get("raw"), 3)}


def _solo_detail(r: dict) -> dict:
    """상세 나홀로 판정 근거: 동 수와 출처, 묶은 실거래 단지 수, 반경 안 다른 단지 수와 그중 동 2개 이상, 용도지역, 판정 비트."""
    return {"dn": _i(r.get("dn")), "ds": _s(r.get("dsrc")), "gn": _i(r.get("grp_n")), "nr": _i(r.get("near")),
            "mn": _i(r.get("near_multi")), "z": _s(r.get("zone")), "so": _i(r.get("so"))}


def _solo_meta(ref: dict, rows: dict, listed: set) -> dict:
    """meta.solo: 판정 기준(config/solo.yaml을 쓴 build_solo_v1.py 결과)과 앱 목록 단지 기준 집계."""
    so = [rows[a]["so"] for a in listed if a in rows and pd.notna(rows[a].get("so"))]
    src: dict[str, int] = {}
    for a in listed:
        if a in rows and pd.notna(rows[a].get("so")):
            k = str(rows[a].get("dsrc") or "")
            src[k] = src.get(k, 0) + 1
    return {
        "radius_m": ref.get("radius_m"), "multi_dong": ref.get("multi_dong"), "trade_since": ref.get("trade_since"),
        "zone": ref.get("zone"), "built_at": ref.get("built_at"),
        "counts": {"complexes": len(listed), "judged": len(so), "one": sum(1 for v in so if int(v) & ONE),
                   "solo": sum(1 for v in so if is_solo(v)), "by_source": src},
    }


def export_all(
    res: dict, cfg: dict, data_range: tuple[str, str], rent_available: bool, out_dir: Path = APP_DATA_DIR,
    complexes: pd.DataFrame | None = None, kapt_stats: dict | None = None,
) -> dict:
    """JSON 파일을 쓰고 파일별 크기(바이트)를 돌려준다.

    complexes: 실거래 단지별 공동주택 단지 정보(kapt_match.complex_table). 없으면 세대수 등을 비워 둔다.
    """
    units: pd.DataFrame = res["units"]
    regions = seoul_regions()
    sizes: dict[str, int] = {}
    cx_rows = {} if complexes is None or complexes.empty else {r["apt_id"]: r for r in complexes.to_dict("records")}
    # 단지 위치 지표 (data/ref/complex_location.csv, scripts/build_location_v1.py, v0.9~). 없으면 싣지 않는다
    loc_df = load_location()
    loc_rows = {} if loc_df is None else {r["id"]: r for r in loc_df.to_dict("records")}
    # 학군(초등학교 거리·학원 수)과 업무지구 접근성 (scripts/build_school_zone_v1.py, build_commute_v1.py, v0.10~)
    sz_df, cm_df = load_school_zone(), load_commute()
    sz_rows = {} if sz_df is None else {r["id"]: r for r in sz_df.to_dict("records")}
    cm_rows = {} if cm_df is None else {r["id"]: r for r in cm_df.to_dict("records")}
    cm_keys = [d["key"] for d in load_config("subway")["destinations"]] if cm_rows else []
    # 나홀로 아파트 판정 (data/ref/complex_solo.csv, scripts/build_solo_v1.py, v0.19~). 표가 없으면 싣지 않는다
    solo_df = load_solo()
    so_rows = {} if solo_df is None else {r["id"]: r for r in solo_df.to_dict("records")}

    # 조건 대비 가격 (data_pipeline/value.py, v0.15~): 주변 같은 구 단지 시세를 이 단지 조건으로 고친 예상 가격과 비교
    vcfg = value_config()
    ux = units.set_index(UNIT)
    vin = build_input(ux[["now_ppm"]].dropna(), ux["n_recent"], units.drop_duplicates("apt_id").set_index("apt_id"),
                      static_table(complexes))
    vout, vcomps, vfit = condition_value(vin, int(pd.Timestamp(res["as_of"]).year), vcfg, top=int(vcfg["comparables"]))
    vrows = vout.to_dict("index")

    for sub in ("list", "detail", "lines"):
        shutil.rmtree(out_dir / sub, ignore_errors=True)

    # 시계열·거래 내역을 단위별 리스트로 모은다
    def collect(df: pd.DataFrame, cols: list[str], conv) -> dict:
        out: dict = {}
        for row in df[["apt_id", "area_group", *cols]].itertuples(index=False):
            out.setdefault((row[0], row[1]), []).append(conv(row[2:]))
        return out

    q = collect(res["q"], ["p", "med", "n"], lambda r: [int(r[0]), _i(r[1]), int(r[2])])
    y = collect(res["y"], ["p", "med", "n"], lambda r: [int(r[0]), _i(r[1]), int(r[2])])
    method_code = {"중개거래": "중", "직거래": "직"}
    trades = collect(
        res["recent_trades"], ["deal_date", "floor", "price", "area_m2", "deal_method"],
        lambda r: [_date(r[0]), _i(r[1]), _i(r[2]), _f(r[3], 2), method_code.get(r[4], "")],
    )
    # 지금 기준 가격에 쓴 거래 [계약일, 층, 거래가, 전용면적, 보정 배수] (가장 최근부터)
    now_res = res.get("now") or {}
    used = now_res.get("used")
    nt = {} if used is None or used.empty else collect(
        used.sort_values(["apt_id", "area_group", "deal_date"], ascending=[True, True, False]),
        ["deal_date", "floor", "price", "area_m2", "factor"],
        lambda r: [_date(r[0]), _i(r[1]), _i(r[2]), _f(r[3], 2), _f(r[4], 4)],
    )
    # 창 k별 [k, 중위가, 거래 수, ㎡당 중위가] (k=0 최근 12개월, k년 전 같은 12개월)
    wtab = collect(
        res["unit_w"].sort_values(["apt_id", "area_group", "k"]), ["k", "med", "n", "ppm"],
        lambda r: [int(r[0]), _i(r[1]), int(r[2]), _f(r[3])],
    )
    # 창 k별 같은 면적 전세가율 [k, 전세가율, 짝지은 매매 수, 짝지은 전세 수]
    jy = collect(
        res["jeonse_hist"].sort_values(["apt_id", "area_group", "k"]), ["k", "jr", "n_m", "jn_m"],
        lambda r: [int(r[0]), _f(r[1], 4), _i(r[2]), _i(r[3])],
    ) if not res["jeonse_hist"].empty else {}
    # 같은 면적끼리 짝지은 전세가율 표: [전용면적(내림), 매매 수, 매매 중위, 신규 전세 수, 전세 중위, 전세가율]
    ja = res.get("jeonse_area")
    jt = {} if ja is None or ja.empty else collect(
        ja.sort_values(["apt_id", "area_group", "ab"]), ["ab", "n", "smed", "jn", "jmed", "jr"],
        lambda r: [_f(r[0], 2), _i(r[1]), _i(r[2]), _i(r[3]), _i(r[4]), _f(r[5], 4)],
    )

    # 시장 흐름별 과거 기록 (v0.16~): 해마다 [k, 이 단위 변화, 같은 구 가운데 대비 차이(±clip에서 자름)] (k 오름차순)
    mk = res.get("market")
    mh = {} if not mk or mk["unit"].empty else collect(
        mk["unit"].sort_values(["apt_id", "area_group", "k"]), ["k", "ch", "x"],
        lambda r: [int(r[0]), _f(r[1], 3), _f(r[2], 3)],
    )

    unit_counts: dict[str, int] = {}
    for region in regions:
        code = region["code"]
        part = units[units["sgg_cd"] == code].sort_values(["name", "area_group"])
        unit_counts[code] = len(part)
        list_rows, details, cx, lc, sl = [], {}, {}, {}, {}
        # 비교 단위 이름표 (조건 대비 가격의 주변 단지는 같은 구 안이라 이 구 단지 이름만 있으면 된다)
        names = {str(k): v for k, v in part.drop_duplicates("apt_id").set_index("apt_id")["name"].items()}
        for r in part.to_dict("records"):
            c = cx_rows.get(r["apt_id"])
            if c is not None and r["apt_id"] not in cx:
                cx[r["apt_id"]] = complex_block(c)
            lr = loc_rows.get(r["apt_id"])
            if lr is not None and r["apt_id"] not in lc:
                lc[r["apt_id"]] = _loc_detail(lr)
                if r["apt_id"] in sz_rows:
                    lc[r["apt_id"]].update(_school_detail(sz_rows[r["apt_id"]]))
                if r["apt_id"] in cm_rows:
                    lc[r["apt_id"]].update(_commute_detail(cm_rows[r["apt_id"]], cm_keys))
            so = so_rows.get(r["apt_id"])
            if so is not None and r["apt_id"] not in sl:
                sl[r["apt_id"]] = _solo_detail(so)
            key = (r["apt_id"], r["area_group"])
            vv = vrows.get((r["apt_id"], str(r["area_group"])))
            # 세대수를 모르는 단지는 조건 대비 가격·예상 가격·비교표를 싣지 않는다 (v0.23~, vr이 비어 있음)
            if vv is not None and not np.isfinite(vv["vr"]):
                vv = None
            list_rows.append({
                "id": r["apt_id"], "g": r["area_group"], "nm": r["name"], "dong": r["dong"], "b": _i(r["built"]),
                "n": _i(r["n_recent"]), "med": _i(r["med_recent"]), "ppm": _f(r["ppm_recent"]),
                "c5": _f(r["cagr_y5"], 4), "c10": _f(r["cagr_y10"], 4), "dd": _f(r["dd"], 4),
                "jr": _f(r.get("jr"), 4), "amin": _f(r["amin"], 2), "amax": _f(r["amax"], 2),
                "c1": _f(r.get("ch1"), 4), "c2": _f(r.get("ch2"), 4), "c3": _f(r.get("ch3"), 4),
                "rn": _f(r.get("rel_now"), 3), "r5": _f(r.get("rel_avg5"), 3), "r10": _f(r.get("rel_avg10"), 3),
                "j5": _f(r.get("jr_avg5"), 4), "j10": _f(r.get("jr_avg10"), 4),
                "lo": bool(r["low_sample"]), "ld": _date(r["last_date"]), "lp": _i(r["last_price"]),
                # 지금 기준 가격(추정)·쓴 거래 수·기준 면적·가장 최근 거래가 오래됨 (data_pipeline/now_price.py)
                "nw": _i(r.get("now")), "nwn": _i(r.get("now_n")), "na": _f(r.get("ref_area"), 2),
                "st": bool(r.get("stale")) if pd.notna(r.get("stale")) else False,
                "hh": _i(c.get("hh")) if c is not None else None,
                # 조건 대비 가격(지금 기준 ÷ 예상 − 1)과 예상 가격(만원, 기준 면적) (v0.15~)
                "vr": _f(math.expm1(vv["vr"]), 3) if vv else None,
                # 상승기 탄력·약세기 방어력: 서울이 많이 오른 해·약했던 해에 같은 구 가운데보다 더 오른 정도의 평균 (v0.16~)
                "mu": _f(r.get("mu"), 3), "mw": _f(r.get("mw"), 3),
                "ve": _i(vv["exp_ppm"] * r["ref_area"]) if vv and pd.notna(r.get("ref_area")) else None,
                # 가까운 역 이름·직선거리(m)·역과 높이 차(m, 단지 − 역) (v0.9~)
                **_loc_list(loc_rows.get(r["apt_id"]), sz_rows.get(r["apt_id"]) if sz_rows else None,
                            cm_rows.get(r["apt_id"]) if cm_rows else None),
                # 동 수와 나홀로 판정 비트(1 = 1개 동, 2 = 반경 안에 동 2개 이상 단지 없음, 4 = 상업지역) (v0.19~)
                **({"dn": _i(so.get("dn")), "so": _i(so.get("so"))} if so is not None
                   else {"dn": None, "so": None} if so_rows else {}),
            })
            details[f"{r['apt_id']}|{r['area_group']}"] = {
                "jibun": r["jibun"], "road": r["road"],
                "w": wtab.get(key, []),
                "peak": [_i(r["peak_qi"]), _i(r["peak"])] if pd.notna(r.get("peak")) else None,
                "now": _i(r.get("roll_now")),
                "jn": _i(r.get("jn")), "jt": jt.get(key, []), "jy": jy.get(key, []),
                "q": q.get(key, []), "y": y.get(key, []), "tr": trades.get(key, []),
                "nt": nt.get(key, []),
                "mh": mh.get(key, []),
                # 조건 대비 가격의 비교 단위 [단지, 면적 그룹, 거리 m, ㎡당 지금 기준, 조건 보정 배수, 몫]과 구 평균 몫
                "vc": [[a, g, dm, _f(pp, 1), _f(fa, 3), _f(sh, 3)]
                       for a, g, dm, pp, fa, sh in (vcomps.get((r["apt_id"], str(r["area_group"])), []) if vv else [])],
                "vp": _f(vv["prior"], 3) if vv else None,
            }
        base = {"code": code, "name": region["name"], "as_of": _date(res["as_of"])}
        sizes[f"list/{code}.json"] = _dump(out_dir / "list" / f"{code}.json", {**base, "units": list_rows})
        sizes[f"detail/{code}.json"] = _dump(out_dir / "detail" / f"{code}.json",
                                             {**base, "units": details, "cx": cx, "lc": lc, "nm": names,
                                              **({"sl": sl} if so_rows else {})})

    gu = res["gu"]
    meta = {
        "generated_at": now_kst().isoformat(timespec="seconds"),
        "as_of": _date(res["as_of"]),
        "data_range": {"from": data_range[0], "to": data_range[1]},
        "windows": {k: _window_dates(v) for k, v in res["windows"].items()},
        # 과거 비교 창 [k, 시작일, 끝일] — 최근 12개월 창을 k년 앞으로 옮긴 기간 (상세 w·jy, 목록 c1~c3·r5·r10·j5·j10)
        "hwin": [[int(k), *_window_dates(v)] for k, v in res["hist_windows"]],
        "last_q": res["last_qi"],
        "rules": {
            "window_months": cfg["window_months"], **cfg["filters"], **cfg["sample"],
            "jeonse_exclude_renewal": bool(cfg.get("jeonse", {}).get("exclude_renewal", False)),
            "jeonse_area_step_m2": float(cfg.get("jeonse", {}).get("area_step_m2", 1)),
            "recent_trades_limit": cfg["recent_trades_limit"],
        },
        "counts": res["counts"],
        "rent_available": rent_available,
        "costs": load_config("costs"),
        "loan": load_config("loan"),  # 대출 한도 추정 기준값 (config/loan.yaml, 내 조건으로 찾기 → 연소득으로 계산)
        "gift": load_config("gift"),  # 증여세 추정 기준값 (config/gift.yaml, 내 조건으로 찾기 → 증여받을 돈, v0.19~)
        "area_groups": load_config("area_groups")["groups"],
        "area_pyeong": load_config("area_groups").get("pyeong"),  # 평형(공급면적) 어림 기준 (전용률 가정)
        # 내 기준 점수 기본값 (config/score.yaml)과 과거 검증 반영 점수에 쓰는 구 안 5분위 경계
        "score": {**_score_config(load_config("score"), sz_rows, cm_rows, vrows),
                  "qcuts": _qcuts(units, int(cfg["sample"]["min_cagr_n"]))},
        "regions": [{**r, "units": unit_counts.get(r["code"], 0)} for r in regions],
        "seoul": _area_block(res["seoul"], res["seoul_ix"], res["short_years"]),
        "gu": {
            code: _area_block(gu.loc[code], res["gu_ix"][res["gu_ix"]["sgg_cd"].astype(str) == str(code)], res["short_years"])
            for code in gu.index
        },
        "history": {k: v for k, v in cfg.get("history", {}).items()},
        "now_price": _now_block(now_res),
        "sources": SOURCES + (KAPT_SOURCES if cx_rows else []),
    }
    if cx_rows:
        fetched = sorted(str(r["fetched_at"])[:10] for r in cx_rows.values() if _s(r.get("fetched_at")))
        # 공동주택 단지 정보: 수집일 범위와 연결 통계 (kapt_match.complex_table)
        meta["kapt"] = {"fetched": [fetched[0], fetched[-1]] if fetched else None, **(kapt_stats or {})}
    if loc_rows:
        ref_meta = json.loads((REF_DIR / "meta.json").read_text(encoding="utf-8")) if (REF_DIR / "meta.json").exists() else {}
        # 단지 수는 앱 목록 기준으로 센다(좌표 표에 없는 단지도 "위치 없음"으로 셈)
        listed = set(units["apt_id"])
        meta["location"] = {**ref_meta.get("location", {}), **LOCATION_RULES,
                            "complexes": len(listed), "with_coords": len(listed & set(loc_rows)),
                            "dem_attribution": load_config("geo")["dem"]["attribution"]}
    ref_meta = json.loads((REF_DIR / "meta.json").read_text(encoding="utf-8")) if (REF_DIR / "meta.json").exists() else {}
    if sz_rows:
        meta["school"] = ref_meta.get("school", {})
    if so_rows:
        meta["solo"] = _solo_meta(ref_meta.get("solo", {}), so_rows, set(units["apt_id"]))
    if cm_rows:
        meta["commute"] = ref_meta.get("commute", {})
    if vrows:
        vr = vout["vr"]
        meta["value"] = {
            **{k: vcfg[k] for k in ("bandwidth_m", "same_gu_only", "gu_prior", "weight_cap", "comparables")},
            # 같은 평형끼리 비교 (v0.20~): 앱 설명 문구가 이 값으로 바뀐다
            "same_group": bool(vcfg.get("same_group", False)), "group_prior": vcfg.get("group_prior"),
            # 비교 단지 최소 세대수 (v0.21~, 없거나 0이면 제한 없음)와 비교에 쓸 수 있는 단위 수
            "comp_min_hh": int(vcfg.get("comp_min_hh") or 0), "comparable_units": vfit.get("comparable_units"),
            # 세대수를 모르는 단지는 싣지 않음 (v0.23~): 싣지 않은 단위 수. 정확도·비율은 싣는 값으로 내고
            # 세대수별 오차(by_hh)는 비우기 전 값으로 내서 싣지 않는 까닭(세대수 정보 없음 줄)을 남긴다
            "hide_unknown_hh": bool(vcfg.get("hide_unknown_hh", False)), "hidden_units": vfit.get("hidden_units", 0),
            "label": vcfg["label"],
            "accuracy": accuracy(vr, ux["n_recent"], vin.set_index(UNIT)["hh"], vcfg.get("comp_min_hh"),
                                 vr_all=vout["vr_all"]),
            "shares": label_shares(vr, vcfg["label"]),
            "effects": effects(vfit, vcfg, int(pd.Timestamp(res["as_of"]).year)),
            "units": vfit["units"], "dongs": vfit["dongs"],
        }
    if mk:
        meta["market"] = _market_meta(mk, units)
        macro = _macro_meta(mk, ref_meta)
        if macro:
            meta["macro"] = macro
    # 지하철 노선으로 찾기 (data/ref/line_stations.csv, scripts/build_lines_v1.py, v0.17~): 노선마다 역 순서와
    # 역마다 가장 가까운 단지(그 노선에서 가장 가까운 역에만 붙임, 직선 max_m 안). 표나 단지 좌표가 없으면 싣지 않는다
    order = load_line_stations()
    if order is not None and loc_rows:
        lcfg = lines_config()
        listed = set(units["apt_id"])
        cxy = loc_df[loc_df["id"].isin(listed)].dropna(subset=["lat", "lon"])[["id", "lat", "lon"]]
        gu_of = {str(k): str(v) for k, v in units.drop_duplicates("apt_id").set_index("apt_id")["sgg_cd"].items()}
        lfiles, lmeta = line_files(order, usable_stations(), cxy, gu_of, lcfg)
        for lid, obj in lfiles.items():
            sizes[f"lines/{lid}.json"] = _dump(out_dir / "lines" / f"{lid}.json", obj)
        if lfiles:
            meta["lines"] = {**lmeta, "built_at": ref_meta.get("lines", {}).get("built_at"),
                             "source": ref_meta.get("lines", {}).get("source")}
    # 지도 (v0.22~): 바탕 지도(map/base.json, scripts/build_basemap_v1.py)가 있으면 앱 목록 단지의 위치 점(map/points.json,
    # 같은 평면 좌표)을 쓰고 meta.map을 단다. 바탕 지도가 없으면 앱은 지도 보기를 숨긴다
    base_path = out_dir / "map" / "base.json"
    if base_path.exists() and loc_rows:
        bm = json.loads(base_path.read_text(encoding="utf-8"))
        listed = set(units["apt_id"])
        pts = points_obj(loc_df[loc_df["id"].isin(listed)][["id", "lat", "lon"]], Proj(**bm["proj"]))
        sizes["map/points.json"] = _dump(out_dir / "map" / "points.json", pts)
        meta["map"] = {**bm.get("info", {}), "v": bm.get("v"), "points": len(pts["id"]),
                       "bytes": {"base": base_path.stat().st_size,
                                 "roads": (out_dir / "map" / "roads.json").stat().st_size
                                 if (out_dir / "map" / "roads.json").exists() else None}}
    sizes["meta.json"] = _dump(out_dir / "meta.json", meta)
    return sizes


def _market_meta(mk: dict, units: pd.DataFrame) -> dict:
    """서울 시장 흐름: 기준값, 해마다 [k, 창 시작, 창 끝, 서울 같은 단지 기준 변화, 단위 수, 흐름], 구별 [k, 변화, 단위 수]."""
    from .market import market_config

    mcfg = market_config()
    wins = dict(mk["windows"])
    ph = mk["phase"]
    years = []
    for r in mk["seoul"].sort_values("k").itertuples(index=False):
        if r.k in wins:
            # 소수 다섯째 자리까지: 넷째 자리에서 자르면 −0.45%처럼 반올림 경계 값이 문서(−0.5%)와 앱(−0.4%)에서 달라진다
            years.append([int(r.k), *_window_dates(wins[r.k]), _f(r.ch, 5), int(r.units), ph.get(r.k)])
    gu = {}
    for code, g in mk["gu"].groupby("sgg_cd", observed=True):
        gu[str(code)] = [[int(r.k), _f(r.ch, 5), int(r.units)] for r in g.sort_values("k").itertuples(index=False)]
    return {
        **{k: mcfg[k] for k in ("max_years", "min_units", "clip", "min_years")},
        "phase": mcfg["phase"],
        "years": years,
        "gu": gu,
        # 목록 단위 중 상승기 탄력·약세기 방어력이 있는 단위 수
        "coverage": {"units": int(len(units)), "mu": int(units["mu"].notna().sum()) if "mu" in units else 0,
                     "mw": int(units["mw"].notna().sum()) if "mw" in units else 0},
    }


def _macro_meta(mk: dict, ref_meta: dict) -> dict | None:
    """금리·주가 (data/ref/macro_monthly.csv, scripts/collect_macro_v1.py). 없으면 None.
    해마다 {k, 계열: [창 평균, 앞 창 대비 변화(코스피 비율, 금리 %p)]}, 기준금리를 올리던 기간 [[첫 인상 달, 마지막 인상 달]],
    기준금리가 바뀐 달과 값 base_steps {last, steps: [[달, 값]]} (가격 추이 아래 띠 차트, v0.26~)."""
    monthly = load_macro()
    if monthly is None:
        return None
    mcfg = macro_config()
    ym = yearly_macro(window_means(monthly, mk["windows"], int(mcfg["window"]["min_months"])))
    years = []
    for r in ym.sort_values("k").to_dict("records"):
        row = {"k": int(r["k"])}
        for c in MACRO_COLS:
            row[c] = [_f(r[c], 4 if c != "kospi" else 2), _f(r[f"{c}_ch"], 4)]
        years.append(row)
    info = ref_meta.get("macro", {})
    return {
        "source": info.get("source"), "fetched_at": info.get("fetched_at"),
        "series": info.get("series", {}),
        "min_months": int(mcfg["window"]["min_months"]),
        "dims": mcfg.get("dims", {}),
        "years": years,
        "hikes": [list(p) for p in hike_periods(monthly)] if monthly["base_rate"].notna().any() else [],
        "base_steps": rate_steps(monthly),
    }


# 기준이 쓰는 자료: 자료 표가 없거나 값이 하나도 없으면 그 기준은 meta.score에서 뺀다(앱에 보이지 않음)
CRIT_NEEDS = {"el": ("school", "el_m"), "ac": ("school", "ac_n"), "cm": ("commute", "raw"), "vr": ("value", "vr")}

# 과거 검증 반영 점수에서 구 안 5분위로 나누는 기준: 백테스트 신호 이름 → 목록 값 계산
Q5_SIGNALS = {
    "c1": lambda d: d["ch1"], "c2": lambda d: d["ch2"], "c3": lambda d: d["ch3"],
    "rg": lambda d: d["rel_now"] / d["rel_avg5"] - 1, "jg": lambda d: d["jr"] - d["jr_avg5"],
    "dd": lambda d: d["dd"], "jr": lambda d: d["jr"],
    "mu": lambda d: d["mu"], "mw": lambda d: d["mw"],
}


def _qcuts(units: pd.DataFrame, min_n: int) -> dict:
    """구마다 20·40·60·80% 경계 (백테스트처럼 최근 12개월 거래 min_n건 이상인 단위로). {신호: {구: [4개]}}"""
    d = units[units["n_recent"] >= min_n]
    out: dict = {}
    for sig, fn in Q5_SIGNALS.items():
        try:
            v = pd.to_numeric(fn(d), errors="coerce")
        except KeyError:
            continue
        cuts = {}
        for code, s in v.groupby(d["sgg_cd"].astype(str)):
            s = s[np.isfinite(s)]
            if len(s) >= 5:
                cuts[code] = [_f(x, 4) for x in s.quantile([0.2, 0.4, 0.6, 0.8]).to_list()]
        out[sig] = cuts
    return out


def _score_config(cfg: dict, sz_rows: dict, cm_rows: dict, v_rows: dict | None = None) -> dict:
    tables = {"school": sz_rows, "commute": cm_rows, "value": v_rows or {}}
    keep = []
    for c in cfg["criteria"]:
        need = CRIT_NEEDS.get(c["key"])
        if need:
            rows = tables[need[0]]
            if not rows or not any(_f(r.get(need[1]), 3) is not None for r in rows.values()):
                continue
        keep.append(c)
    return {**cfg, "criteria": keep}
