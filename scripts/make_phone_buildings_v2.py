# -*- coding: utf-8 -*-
"""휴대폰(a-Shell)용 건물 위치 찾기 프로그램 만들기: geo2.py(못 찾은 단지), geo3.py(학원 건물) (v2, 2026-12-16)

버전 이력
- v2 (2026-12-16): 묻는 범위를 10㎢보다 작은 칸으로 나눠 목록에 넣는다(틀은 scripts/phone_vworld_buildings_v2.py).
  · 까닭: v1 프로그램을 휴대폰에서 돌리자 브이월드가 "요청면적이 10km² 이내"여야 한다며 구 범위(중구 32.4km²)를
    거절했고, 범위 없이 글자 조건만 보내면 깨진 JSON을 줬다.
  · 동 칸: 법정동마다 좌표를 아는 단지(data/ref/complex_coords.csv, 동 이름은 매매 신고의 umdNm)와 학교
    (data/ref/schools.csv 지번주소의 동)를 담는 사각형에 600m 여유를 더하고, 한 변이 2km보다 짧으면 2km로 늘린다.
    8㎢를 넘으면 가장 적은 수의 칸(넓이 8㎢ 이하, 한 변 4.5km 이하)으로 고르게 나눈다.
  · 구 칸(동 칸에서 못 찾을 때): 구의 단지·학교 사각형(+약 500m)을 같은 방식으로 나눈다. 동을 알면 동 칸을 2km
    넓힌 범위에 닿는 칸만, 동 가운데에서 가까운 차례로 넣는다. 동을 모르거나 동 좌표가 없으면 구 칸 전부를 구 가운데에서
    가까운 차례로 넣는다.
  · 결과 파일 이름을 road_coords4.csv·academy_coords4.csv로 바꿨다(앞 버전이 남긴 줄과 섞이지 않게).
- v1 (2026-12-16): make_phone_roads_v2.py·make_phone_academies_v2.py를 합침. 구별 범위(boxes)를 넣음.

실행: python3 scripts/make_phone_buildings_v2.py
"""
import base64, glob, json, math, sys, zlib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from data_pipeline.academies import building_table  # noqa: E402
from data_pipeline.settings import seoul_regions  # noqa: E402

OUT_DIR = ROOT / "build" / "phone_geo"
TEMPLATE = ROOT / "scripts" / "phone_vworld_buildings_v2.py"
TILE_KM2 = 8.0       # 칸 넓이 목표(브이월드 계산 약 8.2㎢)
MAX_SIDE_KM = 4.5    # 칸 한 변 상한(너무 길쭉한 칸을 막음)
MAX_KM2 = 8.5        # 칸 넓이 상한(휴대폰 프로그램은 9.0을 넘으면 묻지 않음, 브이월드 한도 10)
DONG_PAD_KM = 0.6
DONG_MIN_KM = 2.0
GU_PAD_KM = 0.5
NEAR_KM = 2.0        # 동 칸 바깥 몇 km까지의 구 칸을 볼지
KX = 111.32 * math.cos(math.radians(37.55))   # 경도 1도 km
KY = 110.95                                     # 위도 1도 km


def km2(b) -> float:
    return (b[2] - b[0]) * 111.32 * math.cos(math.radians((b[1] + b[3]) / 2)) * (b[3] - b[1]) * 110.95


def pad(b, km: float):
    return (b[0] - km / KX, b[1] - km / KY, b[2] + km / KX, b[3] + km / KY)


def at_least(b, km: float):
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    hw, hh = max((b[2] - b[0]) / 2, km / KX / 2), max((b[3] - b[1]) / 2, km / KY / 2)
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def split(b) -> list[tuple]:
    """사각형을 넓이 TILE_KM2 이하, 한 변 MAX_SIDE_KM 이하의 칸으로 가장 적게 고르게 나눈다."""
    W, H = (b[2] - b[0]) * KX, (b[3] - b[1]) * KY
    best = None
    for n in range(1, 400):
        for nx in range(1, n + 1):
            if n % nx:
                continue
            ny = n // nx
            w, h = W / nx, H / ny
            if w * h <= TILE_KM2 and max(w, h) <= MAX_SIDE_KM:
                cand = (n, abs(math.log(max(w, 1e-9) / max(h, 1e-9))), nx, ny)
                best = min(best, cand) if best else cand
        if best:
            break
    _, _, nx, ny = best
    w, h = (b[2] - b[0]) / nx, (b[3] - b[1]) / ny
    return [(b[0] + i * w, b[1] + j * h, b[0] + (i + 1) * w, b[1] + (j + 1) * h) for i in range(nx) for j in range(ny)]


def center(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def dist_km(p, q) -> float:
    return math.hypot((p[0] - q[0]) * KX, (p[1] - q[1]) * KY)


def touches(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def points(gu_name: dict[str, str]) -> pd.DataFrame:
    """좌표를 아는 단지·학교: 구, 동, 경도, 위도."""
    c = pd.read_csv(ROOT / "data/ref/complex_coords.csv", dtype={"id": str})
    c = c[c["status"] == "ok"]
    t = pd.concat([pd.read_parquet(f, columns=["aptSeq", "umdNm"]) for f in glob.glob(str(ROOT / "data/raw/trade/*/*.parquet"))])
    t["umdNm"] = t["umdNm"].fillna("").str.strip()
    dong = t[t["umdNm"] != ""].groupby("aptSeq")["umdNm"].agg(lambda s: s.value_counts().index[0])
    c = c.assign(gu=c["id"].str[:5].map(gu_name), dong=c["id"].map(dong))
    s = pd.read_csv(ROOT / "data/ref/schools.csv", dtype=str)
    s["gu"] = s["road_address"].str.extract(r"서울특별시\s*(\S+구)")[0]
    s["dong"] = s["jibun_address"].str.extract(r"서울특별시\s*\S+구\s+(\S+)")[0]
    s[["lat", "lon"]] = s[["lat", "lon"]].astype(float)
    return pd.concat([c[["gu", "dong", "lon", "lat"]], s[["gu", "dong", "lon", "lat"]]]).dropna(subset=["gu", "lon", "lat"])


def tile_sets(pts: pd.DataFrame, wanted: set[tuple[str, str]]) -> dict[str, dict]:
    """칸 열쇠('구|동' 또는 '구|') → {"t": [칸...], "n": 동 칸 수}."""
    gu_box = {g: pad((d["lon"].min(), d["lat"].min(), d["lon"].max(), d["lat"].max()), GU_PAD_KM) for g, d in pts.groupby("gu")}
    gu_tiles = {g: split(b) for g, b in gu_box.items()}
    dpts = pts.dropna(subset=["dong"])
    dong_box = {k: at_least(pad((d["lon"].min(), d["lat"].min(), d["lon"].max(), d["lat"].max()), DONG_PAD_KM), DONG_MIN_KM)
                for k, d in dpts.groupby(["gu", "dong"])}
    out = {}
    for gu, dong in sorted(wanted):
        if gu not in gu_tiles:
            raise SystemExit(f"{gu}의 범위를 만들 좌표가 없습니다")
        if dong and (gu, dong) in dong_box:
            db = dong_box[(gu, dong)]
            own = split(db)
            near = pad(db, NEAR_KM)
            rest = sorted((t for t in gu_tiles[gu] if touches(t, near)), key=lambda t: dist_km(center(t), center(db)))
            out[f"{gu}|{dong}"] = {"t": own + rest, "n": len(own)}
        else:
            c = center(gu_box[gu])
            out[f"{gu}|"] = {"t": sorted(gu_tiles[gu], key=lambda t: dist_km(center(t), c)), "n": 0}
    for v in out.values():
        v["t"] = [[round(x, 5) for x in t] for t in v["t"]]
        worst = max(km2(t) for t in v["t"])
        assert worst <= MAX_KM2 + 0.05, worst
    return out


def key_of(gu: str, dong, keys_with_pos: set) -> str:
    return f"{gu}|{dong}" if dong and (gu, dong) in keys_with_pos else f"{gu}|"


def road_items(gu_name: dict[str, str]) -> list[list]:
    co = pd.read_csv(ROOT / "data/ref/complex_coords.csv", dtype=str)
    miss = set(co.loc[co["status"] != "ok", "id"])
    listed = {u["id"] for f in glob.glob(str(ROOT / "app/public/data/list/*.json"))
              for u in json.loads(Path(f).read_text(encoding="utf-8"))["units"]}
    miss |= listed - set(co["id"])
    cols = ["aptSeq", "aptNm", "umdNm", "roadNmSggCd", "roadNm", "roadNmBonbun", "roadNmBubun"]
    df = pd.concat([pd.read_parquet(f, columns=cols) for f in glob.glob(str(ROOT / "data/raw/trade/*/*.parquet"))])
    df["roadNm"] = df["roadNm"].fillna("").str.strip()
    df["umdNm"] = df["umdNm"].fillna("").str.strip()
    df = df[df["aptSeq"].isin(miss) & df["roadNm"].ne("") & df["roadNmSggCd"].isin(list(gu_name))]
    df = df[pd.to_numeric(df["roadNmBonbun"], errors="coerce").fillna(0) > 0]
    g = df.groupby(cols, dropna=False).size().reset_index(name="n").sort_values(["aptSeq", "n"], ascending=[True, False])
    return [[r.aptSeq, gu_name[r.roadNmSggCd], r.roadNm, int(r.roadNmBonbun), int(r.roadNmBubun or 0), r.aptNm, r.umdNm or None]
            for r in g.drop_duplicates("aptSeq").itertuples(index=False)]


def academy_items(gu_name: dict[str, str]) -> list[list]:
    b = building_table()
    return [[r.bid, gu_name[r.sig_cd], r.road_name, int(r.bonbun), int(r.bubun),
             f"{r.dong or ''} 학원 {int(r.n)}곳".strip(), r.dong if isinstance(r.dong, str) and r.dong else None]
            for r in b.itertuples(index=False)]


def write(name: str, title: str, out: str, header: str, raw: list, pts: pd.DataFrame) -> None:
    with_pos = set(map(tuple, pts.dropna(subset=["dong"])[["gu", "dong"]].drop_duplicates().values.tolist()))
    keys = [key_of(it[1], it[6], with_pos) for it in raw]
    wanted = {tuple(k.split("|")) for k in keys}
    tiles = tile_sets(pts, wanted)
    items = [it[:6] + [k] for it, k in zip(raw, keys)]
    groups = {(k, it[2]) for it, k in zip(raw, keys)}
    blob = base64.b64encode(zlib.compress(json.dumps({"items": items, "tiles": tiles}, ensure_ascii=False).encode("utf-8"), 9)).decode("ascii")
    src = TEMPLATE.read_text(encoding="utf-8")
    for k, v in {"__TITLE__": title, "__DATA__": blob, "__OUT__": out, "__HEADER__": header,
                 "__BUILT__": f"{date.today().isoformat()} 만듦, {len(items):,}곳"}.items():
        src = src.replace(f'"{k}"', json.dumps(v, ensure_ascii=False), 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(src, encoding="utf-8")
    nd = sum(1 for k in keys if not k.endswith("|"))
    first = sum(tiles[k]["n"] or 1 for k, _ in groups)
    print(f"{name}: {title} {len(items):,}곳(동 칸 {nd:,}곳, 구 칸만 {len(items) - nd:,}곳), 묶음 {len(groups):,}개, "
          f"첫 칸 호출 약 {first:,}회, 칸 열쇠 {len(tiles):,}개 → {OUT_DIR / name} ({len(src) / 1024:.0f}KB)")


def main() -> None:
    gu_name = {str(r["code"]): r["name"] for r in seoul_regions()}
    pts = points(gu_name)
    assert pts["gu"].nunique() == 25
    write("geo2.py", "못 찾은 단지 도로명주소로 다시 찾기 v4", "road_coords4.csv", "id,status,method,lon,lat,area_m2,parts",
          road_items(gu_name), pts)
    write("geo3.py", "학원 건물 위치 받기 v4", "academy_coords4.csv", "bid,status,method,lon,lat,area_m2,parts",
          academy_items(gu_name), pts)


if __name__ == "__main__":
    main()
