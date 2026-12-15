"""원본(data/raw) → 정제 테이블.

원본은 API 문자열 그대로이고, 여기서 형 변환과 표시 컬럼을 붙인다. 행을 지우지는 않는다
(해제 거래 제외, 직거래 포함 여부 같은 집계 규칙은 metrics 단계에서 설정값으로 적용).

매매 정제 컬럼
- apt_id        단지 ID. aptSeq가 있으면 그 값, 없으면 "시군구코드|법정동|지번|단지명"
- gu_name       구 이름 (config/regions.yaml)
- deal_date     계약일 (dealYear·dealMonth·dealDay)
- price         거래금액 (만원, 정수)
- area_m2       전용면적 (㎡)
- price_per_m2  ㎡당 가격 (만원/㎡)
- area_group    면적 그룹 key (config/area_groups.yaml)
- is_cancelled  해제된 거래 (cdealType == "O")
- deal_method   중개거래 / 직거래 / 미상(옛 자료는 구분값 없음)
- is_direct     직거래
- is_land_lease 토지임대부 아파트
- bonbun, bubun, road_bonbun, road_bubun  지번 본번·부번, 도로명주소 건물 본번·부번 (정수, 단지 정보와 잇는 데 씀)

전월세 정제 컬럼 (필드: docs/api_fields.md, 2026-12-14 확인)
- apt_id        단지 ID (aptSeq, 매매와 같은 값)
- deposit       보증금 (만원), monthly_rent 월세 (만원, 없으면 0)
- is_jeonse     전세 (월세 0)
- contract_type 계약구분 신규 / 갱신 / 빈 값(2021년 무렵 이전 자료 등)
- is_renewal    갱신 계약
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .fields import RENT_FIELDS, TRADE_FIELDS
from .settings import RAW_DIR, load_config, seoul_regions

log = logging.getLogger(__name__)


def read_raw(kind: str, raw_root: Path = RAW_DIR) -> pd.DataFrame:
    """data/raw/{kind}/*/*.parquet 를 모두 읽어 하나의 DataFrame(문자열)으로 합친다."""
    paths = sorted((raw_root / kind).glob("*/*.parquet"))
    if not paths:
        return pd.DataFrame()
    tables = []
    for path in paths:
        table = pq.read_table(path)
        meta = table.schema.metadata or {}
        ymd = meta.get(b"deal_ymd", path.stem.encode()).decode()
        table = table.append_column("_file_ym", pa.array([ymd] * table.num_rows, type=pa.string()))
        tables.append(table.replace_schema_metadata(None))
    merged = pa.concat_tables(tables, promote_options="default")
    return merged.to_pandas()


def _num(series: pd.Series, kind: str) -> pd.Series:
    s = series.astype("string").str.strip()
    if kind == "amount":
        s = s.str.replace(",", "", regex=False)
    out = pd.to_numeric(s.replace("", pd.NA), errors="coerce")
    return out


def assign_area_group(area: pd.Series, groups: list[dict] | None = None) -> pd.Series:
    """전용면적 → 면적 그룹 key. 범위 밖이면 빈 값."""
    groups = groups or load_config("area_groups")["groups"]
    edges = [g["min"] for g in groups] + [groups[-1]["max"]]
    labels = [g["key"] for g in groups]
    cut = pd.cut(area.astype(float), bins=edges, labels=labels, right=False)
    return cut.astype("string")


def _rename(df: pd.DataFrame, spec: dict) -> pd.DataFrame:
    mapping = {tag: fs.column for tag, fs in spec.items() if tag in df.columns}
    unknown = [c for c in df.columns if c not in spec and not c.startswith("_")]
    if unknown:
        log.warning(f"사전에 없는 필드(정제 컬럼 없음, 그대로 둠): {unknown}")
    return df.rename(columns=mapping)


def _deal_date(df: pd.DataFrame) -> pd.Series:
    y = _num(df["deal_year"], "int")
    m = _num(df["deal_month"], "int")
    d = _num(df["deal_day"], "int")
    return pd.to_datetime(dict(year=y, month=m, day=d), errors="coerce")


def _apt_id(df: pd.DataFrame) -> pd.Series:
    composite = (
        df["sgg_cd"].astype("string") + "|" + df["umd_name"].astype("string") + "|"
        + df["jibun"].astype("string") + "|" + df["apt_name"].astype("string")
    )
    if "apt_seq" in df.columns:
        seq = df["apt_seq"].astype("string").replace("", pd.NA)
        return seq.fillna(composite)
    return composite


def normalize_trades(raw: pd.DataFrame) -> pd.DataFrame:
    """매매 원본 → 정제 테이블."""
    if raw.empty:
        return raw
    df = _rename(raw.copy(), TRADE_FIELDS)
    gu = {r["code"]: r["name"] for r in seoul_regions()}
    out = pd.DataFrame(index=df.index)
    out["apt_id"] = _apt_id(df)
    out["sgg_cd"] = df["sgg_cd"].astype("string")
    out["gu_name"] = out["sgg_cd"].map(gu).astype("string")
    for col in ("umd_cd", "umd_name", "apt_name", "jibun", "road_name", "apt_dong"):
        if col in df.columns:
            out[col] = df[col].astype("string")
    # 공동주택 단지 정보(K-apt)와 주소로 잇기 위한 지번·건물번호 (0 채움 문자열 → 정수)
    for col in ("bonbun", "bubun", "road_bonbun", "road_bubun"):
        if col in df.columns:
            out[col] = _num(df[col], "int").astype("Int32")
    out["build_year"] = _num(df["build_year"], "int").astype("Int16")
    out["deal_date"] = _deal_date(df)
    out["deal_ym"] = (out["deal_date"].dt.year * 100 + out["deal_date"].dt.month).astype("Int32")
    out["price"] = _num(df["price"], "amount").astype("Int64")
    out["area_m2"] = _num(df["area_m2"], "float").astype("float64")
    out["price_per_m2"] = (out["price"].astype("float64") / out["area_m2"]).round(2)
    out["area_group"] = assign_area_group(out["area_m2"])
    out["floor"] = _num(df["floor"], "int").astype("Int16")
    out["is_cancelled"] = df.get("cancel_flag", pd.Series("", index=df.index)).astype("string").str.upper().eq("O")
    out["cancel_date"] = df.get("cancel_date", pd.Series("", index=df.index)).astype("string")
    method = df.get("deal_method", pd.Series("", index=df.index)).astype("string").str.strip()
    out["deal_method"] = method.where(method.isin(["중개거래", "직거래"]), "미상").astype("string")
    out["is_direct"] = out["deal_method"].eq("직거래")
    out["is_land_lease"] = df.get("land_leasehold", pd.Series("", index=df.index)).astype("string").str.upper().eq("Y")
    for col in ("seller_type", "buyer_type", "registration_date"):
        if col in df.columns:
            out[col] = df[col].astype("string")
    out["file_ym"] = df["_file_ym"].astype("string")

    bad = out["price"].isna() | out["area_m2"].isna() | out["deal_date"].isna()
    if bad.any():
        log.warning(f"가격·면적·계약일을 읽지 못한 행 {int(bad.sum())}건 제외")
        out = out[~bad]
    return out.reset_index(drop=True)


def normalize_rents(raw: pd.DataFrame) -> pd.DataFrame:
    """전월세 원본 → 정제 테이블."""
    if raw.empty:
        return raw
    df = _rename(raw.copy(), RENT_FIELDS)
    gu = {r["code"]: r["name"] for r in seoul_regions()}
    out = pd.DataFrame(index=df.index)
    out["sgg_cd"] = df["sgg_cd"].astype("string")
    out["gu_name"] = out["sgg_cd"].map(gu).astype("string")
    for col in ("umd_name", "apt_name", "jibun", "apt_seq", "road_name", "contract_type", "contract_term", "renewal_right_used"):
        if col in df.columns:
            out[col] = df[col].astype("string")
    ct = out["contract_type"] if "contract_type" in out.columns else pd.Series("", index=out.index, dtype="string")
    out["is_renewal"] = ct.fillna("").str.strip().eq("갱신").astype(bool)
    out["apt_id"] = _apt_id(df)
    out["build_year"] = _num(df["build_year"], "int").astype("Int16")
    out["deal_date"] = _deal_date(df)
    out["deal_ym"] = (out["deal_date"].dt.year * 100 + out["deal_date"].dt.month).astype("Int32")
    out["deposit"] = _num(df["deposit"], "amount").astype("Int64")
    out["monthly_rent"] = _num(df["monthly_rent"], "amount").fillna(0).astype("Int64")
    out["is_jeonse"] = out["monthly_rent"].eq(0)
    out["area_m2"] = _num(df["area_m2"], "float").astype("float64")
    out["area_group"] = assign_area_group(out["area_m2"])
    out["floor"] = _num(df["floor"], "int").astype("Int16")
    bad = out["deposit"].isna() | out["area_m2"].isna() | out["deal_date"].isna()
    if bad.any():
        log.warning(f"보증금·면적·계약일을 읽지 못한 행 {int(bad.sum())}건 제외")
        out = out[~bad]
    return out.reset_index(drop=True)


def load_trades(raw_root: Path = RAW_DIR) -> pd.DataFrame:
    return normalize_trades(read_raw("trade", raw_root))


def load_rents(raw_root: Path = RAW_DIR) -> pd.DataFrame:
    return normalize_rents(read_raw("rent", raw_root))
