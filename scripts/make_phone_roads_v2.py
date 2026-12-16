# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 '못 찾은 단지' 도로명주소 재조회 프로그램 만들기 (v2, 2026-12-16)

버전 이력
- v2 (2026-12-16): 브이월드 도로명주소 건물에 도로명코드 속성이 없어(사용자 휴대폰에서 확인) 도로명 글자와 구 이름을 넣는다.
  · 목록: [단지ID, 구 이름(도로명 시군구코드 → config/regions.yaml), 도로명(roadNm), 건물 본번, 부번, 단지 이름]
  · 틀: scripts/phone_vworld_roads_v2.py (도로명 + 건물번호로 찾고 휴대폰에서 도로명·번호·구를 다시 확인)
- v1 (2026-12-16): 최초 작성 (도로명코드 7자리로 찾는 틀).

data/ref/complex_coords.csv에서 위치를 못 찾은 단지와 지번이 없어 후보를 못 만든 단지(앱 목록에는 있고
complex_coords.csv에는 없는 단지)마다 실거래 신고의 도로명주소 중 거래 수가 가장 많은 것을 골라
build/phone_geo/geo2.py로 쓴다.

실행: python3 scripts/make_phone_roads_v2.py
"""
import base64, glob, json, sys, zlib
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from data_pipeline.settings import seoul_regions  # noqa: E402

OUT_DIR = ROOT / "build" / "phone_geo"


def main() -> None:
    co = pd.read_csv(ROOT / "data/ref/complex_coords.csv", dtype=str)
    miss = set(co.loc[co["status"] != "ok", "id"])
    listed = {u["id"] for f in glob.glob(str(ROOT / "app/public/data/list/*.json"))
              for u in json.loads(Path(f).read_text(encoding="utf-8"))["units"]}
    miss |= listed - set(co["id"])
    gu_name = {str(r["code"]): r["name"] for r in seoul_regions()}
    cols = ["aptSeq", "aptNm", "roadNmSggCd", "roadNm", "roadNmBonbun", "roadNmBubun"]
    df = pd.concat([pd.read_parquet(f, columns=cols) for f in glob.glob(str(ROOT / "data/raw/trade/*/*.parquet"))])
    df["roadNm"] = df["roadNm"].fillna("").str.strip()
    df = df[df["aptSeq"].isin(miss) & df["roadNm"].ne("") & df["roadNmSggCd"].isin(list(gu_name))]
    df = df[pd.to_numeric(df["roadNmBonbun"], errors="coerce").fillna(0) > 0]
    g = df.groupby(cols, dropna=False).size().reset_index(name="n").sort_values(["aptSeq", "n"], ascending=[True, False])
    items = [[r.aptSeq, gu_name[r.roadNmSggCd], r.roadNm, int(r.roadNmBonbun), int(r.roadNmBubun or 0), r.aptNm]
             for r in g.drop_duplicates("aptSeq").itertuples(index=False)]
    blob = base64.b64encode(zlib.compress(json.dumps(items, ensure_ascii=False).encode("utf-8"), 9)).decode("ascii")
    src = (ROOT / "scripts/phone_vworld_roads_v2.py").read_text(encoding="utf-8")
    src = src.replace('"__DATA__"', f'"{blob}"', 1).replace('"__BUILT__"', f'"{date.today().isoformat()} 만듦, 단지 {len(items)}곳"', 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "geo2.py").write_text(src, encoding="utf-8")
    print(f"못 찾은 단지 {len(miss)}곳 중 도로명주소가 있는 {len(items)}곳 → {OUT_DIR / 'geo2.py'}")
    for it in items:
        print("  ", it[0], it[1], it[2], f"{it[3]}{'-' + str(it[4]) if it[4] else ''}", it[5])


if __name__ == "__main__":
    main()
