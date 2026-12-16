# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 건물 위치 찾기 프로그램 만들기: geo2.py(못 찾은 단지), geo3.py(학원 건물) (v1, 2026-12-16)

버전 이력
- v1 (2026-12-16): make_phone_roads_v2.py·make_phone_academies_v2.py를 합침. 틀은 scripts/phone_vworld_buildings_v1.py
  (구 범위 BOX를 함께 보내고, 시작할 때 찾는 방식을 시험함). 목록에 구별 범위(boxes)를 넣는다.
  · 구 범위: 좌표를 찾은 단지(data/ref/complex_coords.csv, 단지 ID 앞 5자리 = 구 코드)와 학교(data/ref/schools.csv,
    도로명주소의 구)를 모두 담는 사각형. 프로그램이 약 1km 여유를 더해 묻는다.
  · geo2.py: 위치를 못 찾은 단지마다 실거래 신고의 도로명주소 중 거래가 가장 많은 것 → road_coords.csv
  · geo3.py: 학군 지표에 세는 학원·교습소가 든 건물(data_pipeline/academies.py building_table) → academy_coords2.csv
    (v1 프로그램이 오류 줄을 남긴 academy_coords.csv와 섞이지 않게 이름을 바꿈. 올리면 머리줄로 학원 결과임을 알아본다)

실행: python3 scripts/make_phone_buildings_v1.py
"""
import base64, glob, json, sys, zlib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from data_pipeline.academies import building_table  # noqa: E402
from data_pipeline.settings import seoul_regions  # noqa: E402

OUT_DIR = ROOT / "build" / "phone_geo"
TEMPLATE = ROOT / "scripts" / "phone_vworld_buildings_v1.py"


def gu_boxes(gu_name: dict[str, str]) -> dict[str, list[float]]:
    c = pd.read_csv(ROOT / "data/ref/complex_coords.csv", dtype={"id": str})
    c = c[c["status"] == "ok"].assign(gu=lambda d: d["id"].str[:5].map(gu_name))
    s = pd.read_csv(ROOT / "data/ref/schools.csv", dtype=str)
    s["gu"] = s["road_address"].str.extract(r"서울특별시\s*(\S+구)")[0]
    s[["lat", "lon"]] = s[["lat", "lon"]].astype(float)
    pts = pd.concat([c[["gu", "lat", "lon"]], s[["gu", "lat", "lon"]]]).dropna()
    b = pts.groupby("gu").agg(x0=("lon", "min"), y0=("lat", "min"), x1=("lon", "max"), y1=("lat", "max"))
    return {g: [round(float(v), 5) for v in r] for g, r in b.iterrows()}


def road_items(gu_name: dict[str, str]) -> list[list]:
    co = pd.read_csv(ROOT / "data/ref/complex_coords.csv", dtype=str)
    miss = set(co.loc[co["status"] != "ok", "id"])
    listed = {u["id"] for f in glob.glob(str(ROOT / "app/public/data/list/*.json"))
              for u in json.loads(Path(f).read_text(encoding="utf-8"))["units"]}
    miss |= listed - set(co["id"])
    cols = ["aptSeq", "aptNm", "roadNmSggCd", "roadNm", "roadNmBonbun", "roadNmBubun"]
    df = pd.concat([pd.read_parquet(f, columns=cols) for f in glob.glob(str(ROOT / "data/raw/trade/*/*.parquet"))])
    df["roadNm"] = df["roadNm"].fillna("").str.strip()
    df = df[df["aptSeq"].isin(miss) & df["roadNm"].ne("") & df["roadNmSggCd"].isin(list(gu_name))]
    df = df[pd.to_numeric(df["roadNmBonbun"], errors="coerce").fillna(0) > 0]
    g = df.groupby(cols, dropna=False).size().reset_index(name="n").sort_values(["aptSeq", "n"], ascending=[True, False])
    return [[r.aptSeq, gu_name[r.roadNmSggCd], r.roadNm, int(r.roadNmBonbun), int(r.roadNmBubun or 0), r.aptNm]
            for r in g.drop_duplicates("aptSeq").itertuples(index=False)]


def academy_items(gu_name: dict[str, str]) -> list[list]:
    b = building_table()
    return [[r.bid, gu_name[r.sig_cd], r.road_name, int(r.bonbun), int(r.bubun), f"{r.dong or ''} 학원 {int(r.n)}곳".strip()]
            for r in b.itertuples(index=False)]


def write(name: str, title: str, out: str, header: str, items: list, boxes: dict) -> None:
    blob = base64.b64encode(zlib.compress(json.dumps({"items": items, "boxes": boxes}, ensure_ascii=False).encode("utf-8"), 9)).decode("ascii")
    src = TEMPLATE.read_text(encoding="utf-8")
    for k, v in {"__TITLE__": title, "__DATA__": blob, "__OUT__": out, "__HEADER__": header,
                 "__BUILT__": f"{date.today().isoformat()} 만듦, {len(items):,}곳"}.items():
        src = src.replace(f'"{k}"', json.dumps(v, ensure_ascii=False), 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(src, encoding="utf-8")
    print(f"{name}: {title} {len(items):,}곳 → {OUT_DIR / name} ({len(src) / 1024:.0f}KB)")


def main() -> None:
    gu_name = {str(r["code"]): r["name"] for r in seoul_regions()}
    boxes = gu_boxes(gu_name)
    assert len(boxes) == 25, boxes.keys()
    write("geo2.py", "못 찾은 단지 도로명주소로 다시 찾기 v3", "road_coords.csv", "id,status,method,lon,lat,area_m2,parts",
          road_items(gu_name), boxes)
    write("geo3.py", "학원 건물 위치 받기 v3", "academy_coords2.csv", "bid,status,method,lon,lat,area_m2,parts",
          academy_items(gu_name), boxes)


if __name__ == "__main__":
    main()
