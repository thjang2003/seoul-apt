# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 '학원 건물 위치 받기' 프로그램 만들기 (v1, 2026-12-16)

data/raw/neis/academies_B10.jsonl.gz(scripts/collect_academies_v1.py)에서 학군 지표에 세는 학원·교습소
(config/geo.yaml academies.keep)가 든 건물을 도로명주소(구·도로명·건물 본번·부번)로 묶어
scripts/phone_vworld_academies_v1.py 틀에 넣고 build/phone_geo/geo3.py로 쓴다.
건물 ID = "시군구코드|도로명|본번|부번" (결과를 합칠 때 그대로 쓴다).
브이월드 건물 자료에 도로명 글자 속성이 없을 때를 대비해, 아파트 실거래·전월세 신고에 나온 같은 구·도로명의
도로명코드(7자리)를 함께 넣는다(건물의 약 77%).

실행: python3 scripts/make_phone_academies_v1.py
"""
import base64, glob, json, sys, zlib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from data_pipeline.academies import building_table  # noqa: E402

OUT_DIR = ROOT / "build" / "phone_geo"


def road_codes() -> dict[tuple[str, str], str]:
    """(시군구코드, 도로명) → 도로명코드 7자리. 실거래(매매·전월세) 신고에서 가장 많이 나온 값."""
    parts = []
    for f in glob.glob(str(ROOT / "data/raw/trade/*/*.parquet")):
        parts.append(pd.read_parquet(f, columns=["roadNmSggCd", "roadNm", "roadNmCd"]))
    for f in glob.glob(str(ROOT / "data/raw/rent/*/*.parquet")):
        d = pd.read_parquet(f, columns=["roadnmsggcd", "roadnm", "roadnmcd"])
        d.columns = ["roadNmSggCd", "roadNm", "roadNmCd"]
        parts.append(d)
    df = pd.concat(parts).dropna()
    df["roadNm"], df["roadNmCd"] = df["roadNm"].str.strip(), df["roadNmCd"].str.strip()
    df = df[(df["roadNmCd"] != "") & (df["roadNm"] != "")]
    g = df.groupby(["roadNmSggCd", "roadNm"])["roadNmCd"].agg(lambda s: s.mode().iat[0])
    return {k: v for k, v in g.items()}


def main() -> None:
    b = building_table()
    codes = road_codes()
    items = [[r.bid, r.sig_cd, r.road_name, codes.get((r.sig_cd, r.road_name), ""), int(r.bonbun), int(r.bubun)]
             for r in b.itertuples(index=False)]
    print(f"도로명코드를 붙인 건물 {sum(1 for x in items if x[3]):,}/{len(items):,}")
    blob = base64.b64encode(zlib.compress(json.dumps(items, ensure_ascii=False).encode("utf-8"), 9)).decode("ascii")
    src = (ROOT / "scripts/phone_vworld_academies_v1.py").read_text(encoding="utf-8")
    src = src.replace('"__DATA__"', f'"{blob}"', 1).replace('"__BUILT__"', f'"{date.today().isoformat()} 만듦, 건물 {len(items):,}곳"', 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "geo3.py").write_text(src, encoding="utf-8")
    print(f"학원 건물 {len(items):,}곳(학원·교습소 {int(b['n'].sum()):,}곳) → {OUT_DIR / 'geo3.py'} ({len(src) / 1024:.0f}KB)")


if __name__ == "__main__":
    main()
