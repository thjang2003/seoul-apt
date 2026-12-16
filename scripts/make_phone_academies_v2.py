# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 '학원 건물 위치 받기' 프로그램 만들기 (v2, 2026-12-16)

버전 이력
- v2 (2026-12-16): 브이월드 도로명주소 건물에 도로명코드·시군구코드 속성이 없어(사용자 휴대폰에서 확인) 도로명코드를 빼고
  구 이름을 넣는다. 목록: [건물ID, 구 이름, 도로명, 건물 본번, 부번]. 틀: scripts/phone_vworld_academies_v2.py
- v1 (2026-12-16): 최초 작성 (실거래 신고의 도로명코드를 함께 넣은 틀).

data/raw/neis/academies_B10.jsonl.gz(scripts/collect_academies_v1.py)에서 학군 지표에 세는 학원·교습소
(config/geo.yaml academies.keep)가 든 건물을 도로명주소(구·도로명·건물 본번·부번)로 묶어 build/phone_geo/geo3.py로 쓴다.
건물 ID = "시군구코드|도로명|본번|부번" (결과를 합칠 때 그대로 쓴다).

실행: python3 scripts/make_phone_academies_v2.py
"""
import base64, json, sys, zlib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data_pipeline.academies import building_table  # noqa: E402
from data_pipeline.settings import seoul_regions  # noqa: E402

OUT_DIR = ROOT / "build" / "phone_geo"


def main() -> None:
    b = building_table()
    gu_name = {str(r["code"]): r["name"] for r in seoul_regions()}
    items = [[r.bid, gu_name[r.sig_cd], r.road_name, int(r.bonbun), int(r.bubun)] for r in b.itertuples(index=False)]
    blob = base64.b64encode(zlib.compress(json.dumps(items, ensure_ascii=False).encode("utf-8"), 9)).decode("ascii")
    src = (ROOT / "scripts/phone_vworld_academies_v2.py").read_text(encoding="utf-8")
    src = src.replace('"__DATA__"', f'"{blob}"', 1).replace('"__BUILT__"', f'"{date.today().isoformat()} 만듦, 건물 {len(items):,}곳"', 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "geo3.py").write_text(src, encoding="utf-8")
    print(f"학원 건물 {len(items):,}곳(학원·교습소 {int(b['n'].sum()):,}곳, 부번 있는 건물 {sum(1 for x in items if x[4]):,}곳)"
          f" → {OUT_DIR / 'geo3.py'} ({len(src) / 1024:.0f}KB)")


if __name__ == "__main__":
    main()
