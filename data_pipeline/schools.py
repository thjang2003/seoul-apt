"""학교 위치 정리 (학군 지표 준비): 전국초중등학교위치표준데이터에서 서울 학교만 남긴다. 설명은 docs/geo_ref.md"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

LEVEL_KEY = {"초등학교": "elementary", "중학교": "middle", "고등학교": "high"}


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def build_schools(rows: list[dict], keep: dict) -> pd.DataFrame:
    """keep: {region_prefix: [...], levels: [...]}. 운영 중인 학교만, 좌표가 있는 것만 남긴다."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    addr = df.get("rdnmadr", pd.Series("", index=df.index)).fillna("").astype(str)
    jibun = df.get("lnmadr", pd.Series("", index=df.index)).fillna("").astype(str)
    region = tuple(keep["region_prefix"])
    in_region = addr.str.startswith(region) | jibun.str.startswith(region)
    lat = pd.to_numeric(df.get("latitude"), errors="coerce")
    lon = pd.to_numeric(df.get("longitude"), errors="coerce")
    ok = (
        in_region
        & df["schoolSe"].isin(keep["levels"])
        & (df.get("operSttus", pd.Series("운영", index=df.index)).fillna("운영") == "운영")
        & lat.notna() & lon.notna()
    )
    out = pd.DataFrame({
        "school_id": df["schoolId"],
        "name": df["schoolNm"].str.strip(),
        "level": df["schoolSe"],
        "level_key": df["schoolSe"].map(LEVEL_KEY),
        "found_type": df.get("fondType"),
        "branch": df.get("bnhhSe"),
        "lat": lat.round(6),
        "lon": lon.round(6),
        "road_address": addr.str.strip(),
        "jibun_address": jibun.str.strip(),
        "office": df.get("edcSportNm"),
        "ref_date": df.get("referenceDate"),
        "provider": df.get("insttNm"),
    })[ok]
    order = {k: i for i, k in enumerate(keep["levels"])}
    return out.sort_values(["level", "name"], key=lambda s: s.map(order) if s.name == "level" else s).reset_index(drop=True)
