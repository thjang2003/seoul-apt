#!/usr/bin/env python3
"""휴대폰(a-Shell)으로 다시 받은 단지 좌표를 data/ref/complex_coords.csv에 합치기 (v1, 2026-12-16)

버전 이력
- v1 (2026-12-16): 최초 작성.
  · data/raw/phone/parcel_coords2.csv (geo1.py, scripts/phone_vworld_parcels_v2.py): 같은 필지(PNU)를 다시 받아
    중심 계산의 반올림 오차를 고친 좌표. PNU가 같은 단지만 경위도와 필지 면적을 바꾼다.
  · data/raw/phone/road_coords4.csv (geo2.py, scripts/phone_vworld_buildings_v2.py): 지번으로 못 찾은 단지를 실거래 신고의
    도로명주소 건물로 찾은 좌표(같은 주소 건물이 여럿이면 모두의 면적 가중 중심). PNU·필지 면적은 비워 둔다.
  · 두 파일은 안내 아티팩트 "아이폰으로 단지 좌표 받기"의 저장소(parcels2, roads)에서 내려받아 둔다(커밋하지 않음).
  · 다시 돌려도 결과가 같다. 서울 범위 밖 좌표가 있으면 멈춘다.

실행: python3 scripts/merge_phone_coords_v1.py  → 이어서 build_location_v1.py부터 11-8 순서로 다시 만든다
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COORDS = ROOT / "data/ref/complex_coords.csv"
PARCELS = ROOT / "data/raw/phone/parcel_coords2.csv"
ROADS = ROOT / "data/raw/phone/road_coords4.csv"
SEOUL = (126.76, 37.42, 127.19, 37.71)
SRC_PARCEL = "브이월드 연속지적도 필지 중심(2026-12-16, 휴대폰 수집, 중심 계산 고친 v2)"
SRC_ROAD = "브이월드 도로명주소 건물 중심(실거래 신고 도로명주소, 2026-12-16, 휴대폰 수집)"


def in_seoul(df: pd.DataFrame) -> pd.Series:
    return df["lon"].between(SEOUL[0], SEOUL[2]) & df["lat"].between(SEOUL[1], SEOUL[3])


def main() -> int:
    c = pd.read_csv(COORDS, dtype={"id": str, "pnu": str, "source": str})
    n0 = int((c["status"] == "ok").sum())
    changed = added = roads = 0
    if PARCELS.exists():
        p = pd.read_csv(PARCELS, dtype={"cid": str, "pnu": str})
        p = p[p["status"] == "ok"].drop_duplicates("cid", keep="last")
        if not in_seoul(p).all():
            print("필지 결과에 서울 범위 밖 좌표가 있습니다:", p.loc[~in_seoul(p), "cid"].tolist()[:10])
            return 1
        p = p.set_index("cid")
        hit = c["id"].isin(p.index) & (c["status"] == "ok")
        same = hit & (c["pnu"] == c["id"].map(p["pnu"]))
        if (hit & ~same).any():
            print(f"PNU가 다른 단지 {int((hit & ~same).sum())}곳은 바꾸지 않습니다:", c.loc[hit & ~same, "id"].tolist()[:10])
        c.loc[same, "lon"] = c.loc[same, "id"].map(p["lon"])
        c.loc[same, "lat"] = c.loc[same, "id"].map(p["lat"])
        c.loc[same, "parcel_m2"] = c.loc[same, "id"].map(p["area_m2"]).astype(float)
        c.loc[same, "source"] = SRC_PARCEL
        changed = int(same.sum())
    if ROADS.exists():
        r = pd.read_csv(ROADS, dtype={"id": str})
        r = r[r["status"] == "ok"].drop_duplicates("id", keep="last")
        if not in_seoul(r).all():
            print("도로명주소 결과에 서울 범위 밖 좌표가 있습니다:", r.loc[~in_seoul(r), "id"].tolist())
            return 1
        for row in r.itertuples(index=False):
            vals = {"status": "ok", "pnu": "", "lon": row.lon, "lat": row.lat, "parcel_m2": float("nan"),
                    "n_parcels": 0, "source": f"{SRC_ROAD}, 건물 {int(row.parts)}동"}
            m = c["id"] == row.id
            if m.any():
                if (c.loc[m, "status"] == "ok").all() and not str(c.loc[m, "source"].iloc[0]).startswith("브이월드 도로명주소"):
                    continue          # 필지로 찾은 단지는 그대로 둔다
                for k, v in vals.items():
                    c.loc[m, k] = v
            else:
                c = pd.concat([c, pd.DataFrame([{"id": row.id, **vals}])], ignore_index=True)
                added += 1
            roads += 1
    c = c.sort_values("id", kind="stable")
    c[["lon", "lat"]] = c[["lon", "lat"]].astype(float).round(6)
    c["n_parcels"] = c["n_parcels"].astype(int)
    c.to_csv(COORDS, index=False)
    ok = c["status"] == "ok"
    print(f"필지 중심 바꿈 {changed:,}곳 · 도로명주소 건물로 채움 {roads}곳(새 줄 {added}) · 좌표 있는 단지 {n0:,} → {int(ok.sum()):,}"
          f" / {len(c):,} → {COORDS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
