"""나홀로 아파트 판정 (v0.19, 2026-12-17 사용자 요청).

나홀로 아파트 = 동이 1개인 단지 중
  (가) 직선 radius_m(300m) 안에 동이 multi_dong(2)개 이상인 다른 아파트 단지가 없거나 (주변에 아파트 단지 없음)
  (나) 상업지역에 있는 단지 (용도지역 자료가 있을 때만)
기준값은 config/solo.yaml, 방법과 결과는 docs/solo.md.

동 수
- 공동주택 단지 정보(K-apt) 동수와 실거래 매매 신고의 동 이름(aptDong, 2023년부터) 종류 수 중 큰 값.
  K-apt에 1개 동으로 등록됐어도 실거래 신고에 101·102·103동처럼 동 이름이 여럿이면 여러 동이다(K-apt 1개 동 단지 570곳 중 20곳).
- K-apt에 없고 동 이름이 모두 비어 있으면 1개 동으로 본다(source "blank"). 1개 동 단지는 동 이름 없이 신고되는 경우가 많다
  (K-apt 1개 동 단지의 46%는 2023년 이후 신고가 모두 빈칸, 2개 동 이상 단지는 1% 안팎).
- 같은 단지를 실거래가 동마다 나눈 경우(예: "MID그린(7동)"): 괄호를 뗀 이름이 같고 같은 구에서 group_m 안이면 한 단지로 묶어
  동 수를 더한다(같은 K-apt 단지에 이어진 실거래 단지는 그 단지 동 수를 한 번만 센다).

주변 아파트 단지: 단지 좌표 표(data/ref/complex_coords.csv)의 다른 단지(같은 묶음 제외) 중 직선 radius_m 안이면서 동 수가
multi_dong 이상인 단지 수. 좌표 표는 v0.9 때 목록에 있던(최근 12개월 거래가 있던) 단지라 그 뒤 거래가 없던 작은 단지는 빠질 수 있다.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ
from .location import COORDS, REF_DIR
from .settings import load_config

SOLO = REF_DIR / "complex_solo.csv"

# 판정 비트 (앱 목록 단위의 so): 1개 동 / 주변에 동 2개 이상 아파트 단지 없음 / 상업지역
ONE, ALONE, COMM = 1, 2, 4


def solo_config() -> dict:
    return load_config("solo")


def norm_dong(name) -> str | None:
    """동 이름 비교용: 공백 제거, 끝의 '동' 제거, 숫자 앞 0 제거. 비어 있으면 None ('101동' == '101', '0101' == '101')."""
    if name is None or (isinstance(name, float) and math.isnan(name)):
        return None
    s = re.sub(r"\s+", "", str(name))
    s = re.sub(r"동$", "", s)
    if not s:
        return None
    if s.isdigit():
        s = s.lstrip("0") or "0"
    return s


def trade_dongs(trades: pd.DataFrame, since: str) -> pd.DataFrame:
    """단지별 [n_trade 신고 수, n_lab 동 이름이 있는 신고 수, n_name 동 이름 종류 수] (since 이후 계약, 해제 거래 포함)."""
    t = trades.loc[pd.to_datetime(trades["deal_date"]) >= pd.Timestamp(since), ["apt_id", "apt_dong"]].copy()
    t["d"] = t["apt_dong"].map(norm_dong)
    g = t.groupby("apt_id")
    out = pd.DataFrame({
        "n_trade": g.size(),
        "n_lab": g["d"].count(),
        "n_name": g["d"].nunique(),
    })
    return out.reset_index()


def base_name(name) -> str:
    """묶음용 단지 이름: 괄호와 그 안 글자, 공백을 뗀다 ('MID그린(7동)' → 'MID그린')."""
    s = re.sub(r"\([^)]*\)", "", str(name or ""))
    return re.sub(r"\s+", "", s)


def estimate_dongs(ids: pd.Series, kapt: pd.DataFrame, td: pd.DataFrame) -> pd.DataFrame:
    """단지별 동 수와 출처. kapt: [apt_id, kapt_code, dong_cnt], td: trade_dongs 결과.

    출처: kapt(K-apt 값이 신고 동 이름 수 이상) / trade(신고 동 이름 수) / blank(K-apt 없음, 신고 동 이름이 모두 빈칸 → 1개 동으로 봄)
    """
    df = pd.DataFrame({"apt_id": ids.astype(str).unique()})
    k = kapt[["apt_id", "kapt_code", "dong_cnt"]].drop_duplicates("apt_id")
    df = df.merge(k, on="apt_id", how="left").merge(td, on="apt_id", how="left")
    for c in ("n_trade", "n_lab", "n_name"):
        df[c] = df[c].fillna(0).astype(int)
    kd = pd.to_numeric(df["dong_cnt"], errors="coerce")
    nm = df["n_name"].astype(float)
    dn = np.where(kd.notna(), np.fmax(kd.fillna(0), nm), np.where(nm > 0, nm, np.where(df["n_trade"] > 0, 1, np.nan)))
    src = np.where(kd.notna() & (kd >= nm), "kapt", np.where(nm > 0, "trade", np.where(df["n_trade"] > 0, "blank", "")))
    df["dn"] = pd.Series(dn).where(pd.Series(dn) > 0)
    df["dsrc"] = src
    return df


def _xy(lat: pd.Series, lon: pd.Series) -> np.ndarray:
    m_lon = M_PER_DEG_LON_EQ * math.cos(math.radians(37.55))
    return np.c_[lon.to_numpy(float) * m_lon, lat.to_numpy(float) * M_PER_DEG_LAT]


def group_split(df: pd.DataFrame, group_m: float) -> pd.Series:
    """괄호를 뗀 이름이 같고 같은 구(apt_id 앞 5자리)에서 group_m 안인 단지끼리 묶은 번호 (df 순서, 좌표 없는 단지는 홀로)."""
    parent = list(range(len(df)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    key = df["apt_id"].str[:5] + "|" + df["name"].map(base_name)
    xy = _xy(df["lat"], df["lon"])
    for _, idx in df.groupby(key).indices.items():
        if len(idx) < 2:
            continue
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                i, j = idx[a], idx[b]
                if np.isfinite(xy[i]).all() and np.isfinite(xy[j]).all() and np.hypot(*(xy[i] - xy[j])) <= group_m:
                    parent[find(i)] = find(j)
    return pd.Series([find(i) for i in range(len(df))], index=df.index)


def group_dongs(df: pd.DataFrame) -> pd.Series:
    """묶음별 동 수: 같은 K-apt 단지는 한 번만(K-apt 동 수와 그 단지 실거래 신고 동 이름 수 중 큰 값), K-apt에 없는 단지는 각자 더한다."""
    out = {}
    for g, part in df.groupby("grp"):
        total, seen = 0.0, set()
        for r in part.itertuples(index=False):
            if pd.isna(r.dn):
                continue
            if isinstance(r.kapt_code, str) and r.kapt_code:
                if r.kapt_code in seen:
                    continue
                seen.add(r.kapt_code)
                total += max(float(r.dn), float(part.loc[part["kapt_code"] == r.kapt_code, "dn"].max()))
            else:
                total += float(r.dn)
        out[g] = total if total > 0 else np.nan
    return df["grp"].map(out)


def solo_table(coords: pd.DataFrame, names: pd.Series, kapt: pd.DataFrame, td: pd.DataFrame, cfg: dict,
               zones: pd.Series | None = None) -> pd.DataFrame:
    """단지별 나홀로 판정 표.

    coords: [id, lat, lon] (단지 좌표 표), names: apt_id → 단지 이름, kapt: [apt_id, kapt_code, dong_cnt], td: trade_dongs 결과,
    zones: apt_id → 용도지역 이름 (없으면 상업지역 판정을 하지 않는다).
    돌려주는 열: id, name, dn(묶음 동 수), dsrc, n_lab, n_trade, grp_n(묶음 단지 수), near(반경 안 다른 단지 수),
                 near_multi(그중 동 수 multi_dong 이상), zone, so(판정 비트)
    """
    radius, multi = float(cfg["radius_m"]), float(cfg["multi_dong"])
    c = coords[["id", "lat", "lon"]].dropna().drop_duplicates("id").copy()
    c["id"] = c["id"].astype(str)
    c["name"] = c["id"].map(names).fillna("")
    est = estimate_dongs(c["id"], kapt, td).rename(columns={"apt_id": "id"})
    df = c.merge(est, on="id", how="left").rename(columns={"id": "apt_id"}).reset_index(drop=True)
    df["grp"] = group_split(df, float(cfg["dong"]["group_m"]))
    df["gdn"] = group_dongs(df)
    df["grp_n"] = df.groupby("grp")["apt_id"].transform("size")

    xy = _xy(df["lat"], df["lon"])
    tree = cKDTree(xy)
    grp = df["grp"].to_numpy()
    gdn = df["gdn"].to_numpy(float)
    near, near_multi = [], []
    for i, nb in enumerate(tree.query_ball_point(xy, r=radius)):
        others = [j for j in nb if grp[j] != grp[i]]
        near.append(len(others))
        near_multi.append(int(np.sum(gdn[others] >= multi)) if others else 0)
    df["near"] = near
    df["near_multi"] = near_multi
    commercial = set(cfg.get("zone", {}).get("commercial", []))
    df["zone"] = df["apt_id"].map(zones) if zones is not None else None

    def bits(r) -> float:
        if pd.isna(r.gdn):
            return np.nan
        b = ONE if r.gdn == 1 else 0
        if r.near_multi == 0:
            b |= ALONE
        if zones is not None and isinstance(r.zone, str) and r.zone in commercial:
            b |= COMM
        return b

    df["so"] = [bits(r) for r in df.itertuples(index=False)]
    out = df.rename(columns={"apt_id": "id"})[
        ["id", "name", "gdn", "dsrc", "n_lab", "n_trade", "grp_n", "near", "near_multi", "zone", "so"]
    ].rename(columns={"gdn": "dn"})
    out["dsrc"] = np.where(out["grp_n"] > 1, "group", out["dsrc"])
    return out


def is_solo(so) -> bool:
    return pd.notna(so) and (int(so) & ONE) != 0 and (int(so) & (ALONE | COMM)) != 0


def summary(tab: pd.DataFrame) -> dict:
    """meta용 집계: 판정한 단지, 1개 동, 나홀로, 동 수 출처별 단지 수."""
    ok = tab[tab["so"].notna()]
    so = ok["so"].astype(int)
    return {
        "complexes": int(len(ok)),
        "one": int(((so & ONE) != 0).sum()),
        "solo": int(sum(is_solo(v) for v in so)),
        "alone": int((((so & ONE) != 0) & ((so & ALONE) != 0)).sum()),
        "commercial": int((((so & ONE) != 0) & ((so & COMM) != 0)).sum()),
        "by_source": {str(k): int(v) for k, v in ok["dsrc"].value_counts().items()},
    }


def load_solo(path: Path = SOLO) -> pd.DataFrame | None:
    """build_solo_v1.py가 만든 표. 없으면 None."""
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={"id": str})


def load_coords(path: Path = COORDS) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"id": str, "pnu": str})
