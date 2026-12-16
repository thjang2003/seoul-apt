# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 단지 필지 좌표 수집 프로그램 만들기 (v1, 2026-12-16)

왜: 브이월드가 클라우드(해외) 접속을 끊어, 한국 인터넷인 사용자 휴대폰에서 부른다(docs/phase2_sources.md).

하는 일
1. 앱 목록(app/public/data/list/*.json)의 단지 ID(aptSeq)를 모은다.
2. 단지마다 필지 고유번호(PNU = 법정동코드 10 + 산 구분 1 + 본번 4 + 부번 4) 후보를 만든다.
   - 실거래 원본의 지번을 거래 수가 많은 순, 같으면 최근 순으로 (지번 구분코드 1 일반 → 1, 2 산 → 2, 나머지는 쓰지 않음)
   - 공동주택 단지 정보(K-apt)와 이어진 단지는 K-apt 지번을 뒤에 더한다
   - 단지당 최대 4개
3. scripts/phone_vworld_parcels_v1.py 틀에 목록을 압축해 넣어 build/phone_geo/geo.py로 쓰고,
   결과를 받을 페이지(build/phone_geo/index.html)에 넣을 수 있게 한다.

실행: python3 scripts/make_phone_geo_v1.py
"""
import base64, glob, json, sys, zlib
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from data_pipeline.kapt import build_kapt_table, KaptStore  # noqa: E402
from data_pipeline.kapt_match import load_complexes  # noqa: E402
from data_pipeline.normalize import load_trades  # noqa: E402

OUT_DIR = ROOT / "build" / "phone_geo"
MAX_CANDS = 4


def app_ids() -> list[str]:
    ids = []
    for f in sorted(glob.glob(str(ROOT / "app/public/data/list/*.json"))):
        for u in json.load(open(f, encoding="utf-8"))["units"]:
            if u["id"] not in ids:
                ids.append(u["id"])
    return ids


def trade_lots(ids: set[str]) -> dict[str, list[str]]:
    cols = ["aptSeq", "sggCd", "umdCd", "landCd", "bonbun", "bubun", "dealYear", "dealMonth"]
    frames = [pd.read_parquet(f, columns=cols) for f in glob.glob(str(ROOT / "data/raw/trade/*/*.parquet"))]
    df = pd.concat(frames, ignore_index=True)
    df = df[df["aptSeq"].isin(ids)].copy()
    df["san"] = df["landCd"].astype(str).map({"1": "1", "2": "2"})
    df = df.dropna(subset=["san"])
    for c in ("bonbun", "bubun"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df["bonbun"] > 0)]
    df["pnu"] = (df["sggCd"].astype(str).str.zfill(5) + df["umdCd"].astype(str).str.zfill(5) + df["san"]
                 + df["bonbun"].astype(int).astype(str).str.zfill(4) + df["bubun"].fillna(0).astype(int).astype(str).str.zfill(4))
    df["ym"] = pd.to_numeric(df["dealYear"]) * 100 + pd.to_numeric(df["dealMonth"])
    g = df.groupby(["aptSeq", "pnu"]).agg(n=("pnu", "size"), last=("ym", "max")).reset_index()
    g = g.sort_values(["aptSeq", "n", "last"], ascending=[True, False, False])
    return {k: list(v["pnu"]) for k, v in g.groupby("aptSeq")}


def kapt_lots() -> dict[str, str]:
    complexes, _ = load_complexes(load_trades())
    if complexes is None:
        return {}
    k = build_kapt_table(KaptStore())
    k = k.dropna(subset=["umd_cd", "bonbun"])
    k = k[k["bonbun"].astype(int) > 0]
    k["pnu"] = (k["sgg_cd"].astype(str).str.zfill(5) + k["umd_cd"].astype(str).str.zfill(5)
                + k["is_san"].map(lambda s: "2" if s else "1")
                + k["bonbun"].astype(int).astype(str).str.zfill(4) + k["bubun"].fillna(0).astype(int).astype(str).str.zfill(4))
    pnu = dict(zip(k["kapt_code"], k["pnu"]))
    return {a: pnu[c] for a, c in zip(complexes["apt_id"], complexes["kapt_code"]) if c in pnu}


def main() -> None:
    ids = app_ids()
    lots = trade_lots(set(ids))
    kl = kapt_lots()
    lines, n_kapt, empty = [], 0, []
    for cid in ids:
        c = list(lots.get(cid, []))
        if cid in kl and kl[cid] not in c:
            c.append(kl[cid])
            n_kapt += 1
        c = c[:MAX_CANDS]
        if not c:
            empty.append(cid)
            continue
        lines.append(f"{cid}\t{','.join(c)}")
    blob = base64.b64encode(zlib.compress("\n".join(lines).encode("utf-8"), 9)).decode("ascii")
    built = f"{date.today().isoformat()} 만듦, 단지 {len(lines):,}곳"
    src = (ROOT / "scripts/phone_vworld_parcels_v1.py").read_text(encoding="utf-8")
    src = src.replace('"__DATA__"', f'"{blob}"', 1).replace('"__BUILT__"', f'"{built}"', 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "geo.py").write_text(src, encoding="utf-8")
    multi = sum(1 for l in lines if "," in l)
    print(f"단지 {len(ids):,}곳 → 후보가 있는 단지 {len(lines):,}곳 (후보 2개 이상 {multi:,}, K-apt 지번 더함 {n_kapt:,}), 후보 없음 {len(empty)}")
    print(f"geo.py {len(src) / 1024:.0f}KB → {OUT_DIR / 'geo.py'}")


if __name__ == "__main__":
    main()
