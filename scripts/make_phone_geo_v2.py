# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 단지 필지 좌표 다시 받기 프로그램 만들기 (v2, 2026-12-16)

버전 이력
- v2 (2026-12-16): v1 휴대폰 프로그램의 필지 중심 계산에 반올림 오차가 있어(작은 필지일수록 수십 m 어긋남)
  고친 틀(scripts/phone_vworld_parcels_v2.py)로 다시 받는다. 후보를 다시 만들지 않고 v1이 찾은 필지(PNU,
  data/ref/complex_coords.csv의 status ok 행)를 단지마다 하나씩 넣는다 → build/phone_geo/geo1.py
- v1 (2026-12-16): 앱 목록 단지마다 실거래·K-apt 지번으로 PNU 후보(최대 4개)를 만들어 geo.py를 만듦.

실행: python3 scripts/make_phone_geo_v2.py
"""
import base64, zlib
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "build" / "phone_geo"


def main() -> None:
    c = pd.read_csv(ROOT / "data/ref/complex_coords.csv", dtype=str)
    c = c[(c["status"] == "ok") & c["pnu"].str.fullmatch(r"\d{19}")]
    lines = [f"{r.id}\t{r.pnu}" for r in c.itertuples(index=False)]
    blob = base64.b64encode(zlib.compress("\n".join(lines).encode("utf-8"), 9)).decode("ascii")
    built = f"{date.today().isoformat()} 만듦, 단지 {len(lines):,}곳"
    src = (ROOT / "scripts/phone_vworld_parcels_v2.py").read_text(encoding="utf-8")
    src = src.replace('"__DATA__"', f'"{blob}"', 1).replace('"__BUILT__"', f'"{built}"', 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "geo1.py").write_text(src, encoding="utf-8")
    print(f"단지 {len(lines):,}곳 → {OUT_DIR / 'geo1.py'} ({len(src) / 1024:.0f}KB)")


if __name__ == "__main__":
    main()
