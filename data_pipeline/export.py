"""지표 → 앱이 읽는 정적 JSON (app/public/data/).

파일 구성 (형식 설명: docs/data_schema.md)
- meta.json            데이터 기준일, 계산 기준, 부대비용 기준값, 면적 그룹, 구·서울 비교 지표, 출처
- list/{구코드}.json    목록 화면용 단위 요약 (구를 고를 때마다 그 구 파일만 읽는다)
- detail/{구코드}.json  상세 화면용 분기·연 시계열, 기간별 중위가, 전고점, 최근 거래 내역

키 이름은 파일 크기를 줄이려고 짧게 썼고, 뜻은 docs/data_schema.md에 적어 두었다.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd

from .settings import APP_DATA_DIR, load_config, now_kst, seoul_regions

SOURCES = [
    {"name": "국토교통부_아파트 매매 실거래가 상세 자료", "provider": "공공데이터포털(data.go.kr)", "id": "15126468"},
    {"name": "국토교통부_아파트 전월세 실거래가 자료", "provider": "공공데이터포털(data.go.kr)", "id": "15126474"},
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


def _dump(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def export_all(res: dict, cfg: dict, data_range: tuple[str, str], rent_available: bool, out_dir: Path = APP_DATA_DIR) -> dict:
    """JSON 파일을 쓰고 파일별 크기(바이트)를 돌려준다."""
    units: pd.DataFrame = res["units"]
    regions = seoul_regions()
    sizes: dict[str, int] = {}

    for sub in ("list", "detail"):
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

    unit_counts: dict[str, int] = {}
    for region in regions:
        code = region["code"]
        part = units[units["sgg_cd"] == code].sort_values(["name", "area_group"])
        unit_counts[code] = len(part)
        list_rows, details = [], {}
        for r in part.to_dict("records"):
            key = (r["apt_id"], r["area_group"])
            list_rows.append({
                "id": r["apt_id"], "g": r["area_group"], "nm": r["name"], "dong": r["dong"], "b": _i(r["built"]),
                "n": _i(r["n_recent"]), "med": _i(r["med_recent"]), "ppm": _f(r["ppm_recent"]),
                "c5": _f(r["cagr_y5"], 4), "c10": _f(r["cagr_y10"], 4), "dd": _f(r["dd"], 4),
                "jr": _f(r.get("jr"), 4), "amin": _f(r["amin"], 2), "amax": _f(r["amax"], 2),
                "c1": _f(r.get("ch1"), 4), "c2": _f(r.get("ch2"), 4), "c3": _f(r.get("ch3"), 4),
                "rn": _f(r.get("rel_now"), 3), "r5": _f(r.get("rel_avg5"), 3), "r10": _f(r.get("rel_avg10"), 3),
                "j5": _f(r.get("jr_avg5"), 4), "j10": _f(r.get("jr_avg10"), 4),
                "lo": bool(r["low_sample"]), "ld": _date(r["last_date"]), "lp": _i(r["last_price"]),
            })
            details[f"{r['apt_id']}|{r['area_group']}"] = {
                "jibun": r["jibun"], "road": r["road"],
                "w": wtab.get(key, []),
                "peak": [_i(r["peak_qi"]), _i(r["peak"])] if pd.notna(r.get("peak")) else None,
                "now": _i(r.get("roll_now")),
                "jn": _i(r.get("jn")), "jt": jt.get(key, []), "jy": jy.get(key, []),
                "q": q.get(key, []), "y": y.get(key, []), "tr": trades.get(key, []),
            }
        base = {"code": code, "name": region["name"], "as_of": _date(res["as_of"])}
        sizes[f"list/{code}.json"] = _dump(out_dir / "list" / f"{code}.json", {**base, "units": list_rows})
        sizes[f"detail/{code}.json"] = _dump(out_dir / "detail" / f"{code}.json", {**base, "units": details})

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
        "area_groups": load_config("area_groups")["groups"],
        "score": load_config("score"),  # 내 기준 점수 기본 가중치·방향 (config/score.yaml)
        "regions": [{**r, "units": unit_counts.get(r["code"], 0)} for r in regions],
        "seoul": _area_block(res["seoul"], res["seoul_ix"], res["short_years"]),
        "gu": {
            code: _area_block(gu.loc[code], res["gu_ix"][res["gu_ix"]["sgg_cd"].astype(str) == str(code)], res["short_years"])
            for code in gu.index
        },
        "history": {k: v for k, v in cfg.get("history", {}).items()},
        "sources": SOURCES,
    }
    sizes["meta.json"] = _dump(out_dir / "meta.json", meta)
    return sizes
