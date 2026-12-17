#!/usr/bin/env python3
"""노선별 역 순서 표 만들기 (지하철 노선으로 찾기) — CLAUDE.md 11-13.

버전 이력
- v1 (2026-12-17): 최초 작성.
  · 받은 경로(data/raw/paths/paths.jsonl, scripts/collect_paths_v2.py)에 나온 공식 역 번호(stnNo)와 이웃한 역으로
    노선마다 역을 줄 세우고 구간(갈래·순환)을 나눠 data/ref/line_stations.csv에 적는다(커밋함).
  · 역은 data/ref/stations.csv에서 쓸 수 있는 역(status ok·fixed·review, 좌표 있음)만 남긴다.
    응답에 빠진 구간·번호는 config/lines.yaml의 extra_edges·number_overrides로 채운다.
  · 원본 경로가 없으면(새 세션에서 아직 안 받음) 있는 표를 그대로 두고 끝낸다. 앱 자료(build_app_data_v2.py)는
    커밋된 표만 읽는다. 방법은 docs/lines.md, data/ref/meta.json의 lines 항목을 고친다.

실행: python3 scripts/build_lines_v1.py   (몇 초)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_pipeline.commute import PATHS  # noqa: E402
from data_pipeline.lines import LINE_STATIONS, build_line_stations, lines_config, read_paths, usable_stations  # noqa: E402
from data_pipeline.location import REF_DIR  # noqa: E402
from data_pipeline.settings import now_kst  # noqa: E402


def main() -> int:
    if not PATHS.exists():
        msg = "있는 표를 그대로 씁니다" if LINE_STATIONS.exists() else "표가 없어 노선으로 찾기가 앱에 나오지 않습니다"
        print(f"받은 경로({PATHS})가 없습니다. {msg}. 새로 만들려면 python3 scripts/collect_paths_v2.py 를 먼저 실행하세요.")
        return 0
    cfg = lines_config()
    paths = read_paths(PATHS, cfg)
    st = usable_stations()
    df = build_line_stations(st, paths, cfg)
    df.to_csv(LINE_STATIONS, index=False)

    meta_path = REF_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    per_line = df.groupby("line", sort=False).agg(stations=("name", "size"), runs=("run", "nunique"))
    meta["lines"] = {
        "built_at": now_kst().isoformat(timespec="seconds"),
        "source": "역 번호·이웃 역: 서울교통공사_최단경로이동정보 (공공데이터포털 15143842) 응답, 역 좌표: data/ref/stations.csv",
        "lines": int(len(per_line)), "rows": int(len(df)),
        "no_number": int(df["no"].isna().sum()),
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"노선 {len(per_line)}개 · 역 {len(df)}줄 (번호 없는 역 {int(df['no'].isna().sum())}) → {LINE_STATIONS}")
    for line, r in per_line.iterrows():
        g = df[df["line"] == line]
        lab = [f"{h.run_from}에서 {'갈라짐' if h.run_kind == 'b' else '이어짐'}" for h in g[g["run_from"].notna()].itertuples()]
        lab += [f"{x.name} ↻ {x.loop_to}" for x in g[g["loop_to"].notna()].itertuples()]
        print(f"  {line}: 역 {r['stations']} · 구간 {r['runs']}{(' (' + ', '.join(lab) + ')') if lab else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
