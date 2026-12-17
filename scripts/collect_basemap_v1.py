#!/usr/bin/env python3
"""지도 바탕 자료 받기 (Overture Maps 배포본, 서울 범위) — CLAUDE.md 11-21.

버전 이력
- v1 (2026-12-17): 최초 작성.
  · config/basemap.yaml의 release·bbox로 아마존 S3 공개 버킷(overturemaps-us-west-2, 인증키 없음)에서 레이어마다
    범위 안 줄만 받아 data/raw/basemap/{layer}.parquet(커밋 안 함)에 쓴다. 이미 같은 배포본을 받은 레이어는 건너뛴다(--force로 다시).
  · 레이어: division(구·시 경계), water(물), land(숲 등), land_use(공원 등), road(도로: 설정의 major·minor 종류)
  · 열: id, name(대표 이름), subtype, class, src(출처 데이터셋|라이선스, 여러 개면 ;), geometry(WKB)
  · HTTPS_PROXY가 있으면 그 프록시를 쓰고, 클라우드 세션의 인증서 묶음(/root/.ccr/ca-bundle.crt)이 있으면 쓴다.
  · 다 받으면 python3 scripts/build_basemap_v1.py 로 앱 자료(app/public/data/map/)를 만든다.

실행: python3 scripts/collect_basemap_v1.py [--force]   (레이어마다 몇 초~30초, 합계 약 20MB)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pyarrow as pa  # noqa: E402
import pyarrow.compute as pc  # noqa: E402
import pyarrow.dataset as ds  # noqa: E402
import pyarrow.fs as pafs  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from data_pipeline.basemap import RAW_BASEMAP, basemap_config  # noqa: E402
from data_pipeline.settings import now_kst  # noqa: E402

CA = Path("/root/.ccr/ca-bundle.crt")


def _fs(region: str) -> pafs.S3FileSystem:
    kw: dict = {"anonymous": True, "region": region}
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy:
        kw["proxy_options"] = proxy
    if CA.exists():
        kw["tls_ca_file_path"] = str(CA)
    return pafs.S3FileSystem(**kw)


def _bbox_filter(b: list[float]):
    x0, y0, x1, y1 = b
    return ((pc.field("bbox", "xmin") < x1) & (pc.field("bbox", "xmax") > x0)
            & (pc.field("bbox", "ymin") < y1) & (pc.field("bbox", "ymax") > y0))


def _flat(t: pa.Table) -> pa.Table:
    """names·sources 구조 열을 대표 이름·출처 문자열로 줄인다."""
    rows = t.to_pylist()
    name, src = [], []
    for r in rows:
        n = r.get("names") or {}
        name.append(n.get("primary") if isinstance(n, dict) else None)
        ss = r.get("sources") or []
        src.append(";".join(sorted({f"{s.get('dataset')}|{s.get('license')}" for s in ss if s})))
    cols = {"id": t["id"], "name": pa.array(name, pa.string())}
    for c in ("subtype", "class", "region"):
        if c in t.column_names:
            cols[c] = t[c]
    cols["src"] = pa.array(src, pa.string())
    cols["geometry"] = t["geometry"]
    return pa.table(cols)


def jobs(cfg: dict) -> dict:
    """레이어 이름 → (경로, 필터, 열)."""
    lay = cfg["layers"]
    road_classes = list(lay["roads"]["major"]["classes"]) + list(lay["roads"]["minor"]["classes"])
    base = ["id", "names", "subtype", "class", "sources", "geometry"]
    return {
        "division": ("theme=divisions/type=division_area/",
                     (pc.field("country") == "KR") & pc.field("subtype").isin(["county", "region", "locality"]),
                     ["id", "names", "subtype", "class", "region", "sources", "geometry"]),
        "water": ("theme=base/type=water/", None, base),
        "land": ("theme=base/type=land/", pc.field("subtype").isin(list(lay["green"]["land_subtypes"])), base),
        "land_use": ("theme=base/type=land_use/", pc.field("subtype").isin(list(lay["green"]["land_use_subtypes"])), base),
        "road": ("theme=transportation/type=segment/",
                 (pc.field("subtype") == "road") & pc.field("class").isin(road_classes),
                 ["id", "names", "subtype", "class", "sources", "geometry"]),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="이미 받은 레이어도 다시 받기")
    args = ap.parse_args()
    cfg = basemap_config()
    RAW_BASEMAP.mkdir(parents=True, exist_ok=True)
    man_path = RAW_BASEMAP / "manifest.json"
    man = json.loads(man_path.read_text(encoding="utf-8")) if man_path.exists() else {}
    fs = _fs(cfg["region"])
    root = f"{cfg['bucket']}/release/{cfg['release']}/"
    bf = _bbox_filter(cfg["bbox"])
    for name, (sub, flt, cols) in jobs(cfg).items():
        out = RAW_BASEMAP / f"{name}.parquet"
        if not args.force and out.exists() and man.get(name, {}).get("release") == cfg["release"]:
            print(f"{name}: 이미 받음 ({man[name]['rows']:,}줄, {man[name]['fetched_at']}) — 건너뜀")
            continue
        t0 = time.time()
        d = ds.dataset(root + sub, filesystem=fs, format="parquet")
        t = d.to_table(filter=bf if flt is None else bf & flt, columns=cols)
        t = _flat(t)
        pq.write_table(t, out, compression="zstd")
        man[name] = {"release": cfg["release"], "rows": t.num_rows, "fetched_at": now_kst().isoformat(timespec="seconds"),
                     "bbox": cfg["bbox"]}
        man_path.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{name}: {t.num_rows:,}줄, {out.stat().st_size / 1e6:.1f}MB ({time.time() - t0:.0f}초)")
    print("다음: python3 scripts/build_basemap_v1.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
