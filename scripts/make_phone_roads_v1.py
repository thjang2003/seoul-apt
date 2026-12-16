# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 '못 찾은 단지' 도로명주소 재조회 프로그램 만들기 (v1, 2026-12-16)

data/ref/complex_coords.csv에서 위치를 못 찾은 단지와 지번이 없어 후보를 못 만든 단지(앱 목록에는 있고
complex_coords.csv에는 없는 단지)마다 실거래 신고의 도로명주소
(도로명 시군구코드·도로명코드 7자리·지하 여부·건물 본번·부번, 거래 수가 많은 것)를 골라
scripts/phone_vworld_roads_v1.py 틀에 넣어 build/phone_geo/geo2.py로 쓴다.

실행: python3 scripts/make_phone_roads_v1.py
"""
import base64, glob, json, zlib
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "build" / "phone_geo"


def main() -> None:
    co = pd.read_csv(ROOT / "data/ref/complex_coords.csv", dtype=str)
    miss = set(co.loc[co["status"] != "ok", "id"])
    listed = {u["id"] for f in glob.glob(str(ROOT / "app/public/data/list/*.json"))
              for u in json.loads(Path(f).read_text(encoding="utf-8"))["units"]}
    miss |= listed - set(co["id"])
    cols = ["aptSeq", "aptNm", "roadNmSggCd", "roadNmCd", "roadNmbCd", "roadNmBonbun", "roadNmBubun"]
    df = pd.concat([pd.read_parquet(f, columns=cols) for f in glob.glob(str(ROOT / "data/raw/trade/*/*.parquet"))])
    df = df[df["aptSeq"].isin(miss) & df["roadNmCd"].fillna("").str.strip().ne("")]
    g = df.groupby(cols, dropna=False).size().reset_index(name="n").sort_values(["aptSeq", "n"], ascending=[True, False])
    items = [[r.aptSeq, r.roadNmSggCd, r.roadNmCd, (r.roadNmbCd or "0").strip() or "0", int(r.roadNmBonbun), int(r.roadNmBubun or 0), r.aptNm]
             for r in g.drop_duplicates("aptSeq").itertuples(index=False)]
    blob = base64.b64encode(zlib.compress(json.dumps(items, ensure_ascii=False).encode("utf-8"), 9)).decode("ascii")
    src = (ROOT / "scripts/phone_vworld_roads_v1.py").read_text(encoding="utf-8")
    src = src.replace('"__DATA__"', f'"{blob}"', 1).replace('"__BUILT__"', f'"{date.today().isoformat()} 만듦, 단지 {len(items)}곳"', 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "geo2.py").write_text(src, encoding="utf-8")
    print(f"못 찾은 단지 {len(miss)}곳 중 도로명주소가 있는 {len(items)}곳 → {OUT_DIR / 'geo2.py'}")


if __name__ == "__main__":
    main()
