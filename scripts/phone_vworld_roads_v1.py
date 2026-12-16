# -*- coding: utf-8 -*-
"""아이폰 a-Shell에서 돌리는 '못 찾은 단지' 좌표 다시 찾기 (v1, 2026-12-16)

phone_vworld_parcels_v1.py로 지번(연속지적도)에서 못 찾은 단지(재개발 뒤 새 지번 등)를
실거래 신고의 도로명주소(시군구·도로명코드·건물 본번·부번)로 브이월드 2D 데이터 API
도로명주소 건물(LT_C_SPBD)에서 찾아, 맞는 건물들의 면적 가중 중심을 road_coords.csv에 적는다.
속성 이름은 처음에 시청 앞 건물 하나를 받아 확인한다. 인증키는 첫 프로그램이 저장한 .vworld_key를 쓴다.

실행(a-Shell): pbpaste > geo2.py  →  python3 geo2.py
이 파일은 scripts/make_phone_geo_v1.py가 단지 목록(DATA)을 채워 만든다.
"""
import base64, json, math, os, sys, threading, time, urllib.parse, urllib.request, zlib
from concurrent.futures import ThreadPoolExecutor

DATA = "__DATA__"          # base64(zlib(JSON [[단지ID, 시군구, 도로명코드7, 지하 여부, 건물 본번, 부번, 이름], ...]))
BUILT = "__BUILT__"        # 만든 날짜와 단지 수
OUT = "road_coords.csv"
KEY_FILE = ".vworld_key"
API = "api.vworld.kr/req/data"
# 인증키 신청 때 서비스URL 칸에 넣었을 수 있는 값(기타 유형이면 보통 필요 없음)
DOMAINS = ["", "claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai"]
WORKERS = 4
SEOUL = (126.70, 37.38, 127.25, 37.74)   # 경도·위도 범위(대략)


def load_items():
    return json.loads(zlib.decompress(base64.b64decode(DATA)).decode("utf-8"))


def get_key():
    if os.path.exists(KEY_FILE):
        k = open(KEY_FILE).read().strip()
        if k:
            return k
    print("브이월드 인증키를 붙여 넣고 Enter를 누르세요 (이 앱 안에만 저장됩니다).")
    k = input("> ").strip()
    if not k:
        sys.exit("인증키가 비어 있습니다. 다시 실행해 주세요.")
    with open(KEY_FILE, "w") as f:
        f.write(k)
    try:
        os.chmod(KEY_FILE, 0o600)
    except OSError:
        pass
    return k


class Caller:
    def __init__(self, key):
        self.key, self.scheme, self.domain = key, "https", ""

    def ask(self, flt, scheme=None, domain=None, tries=4, data="LT_C_SPBD", geom=None, size="100"):
        """브이월드 2D 데이터 API 조회 → (상태, 응답 JSON). 상태: OK / NOT_FOUND / ERROR / NET"""
        scheme = scheme or self.scheme
        domain = self.domain if domain is None else domain
        q = {"service": "data", "version": "2.0", "request": "GetFeature", "format": "json", "errorformat": "json",
             "size": size, "page": "1", "data": data,
             "geometry": "true", "attribute": "true", "crs": "EPSG:4326", "key": self.key}
        if flt:
            q["attrFilter"] = flt
        if geom:
            q["geomFilter"] = geom
        if domain:
            q["domain"] = domain
        url = f"{scheme}://{API}?" + urllib.parse.urlencode(q)
        last = None
        for i in range(tries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "seoul-apt-phone/1"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    j = json.loads(r.read().decode("utf-8"))
                st = (j.get("response") or {}).get("status", "ERROR")
                return st, j
            except Exception as e:  # 네트워크·일시 오류는 잠깐 쉬고 다시
                last = e
                time.sleep(1.5 * (i + 1))
        return "NET", {"error": type(last).__name__ + ": " + str(last)[:150].replace(self.key, "***")}


def err_text(j):
    e = (j.get("response") or {}).get("error") or j.get("error") or {}
    if isinstance(e, dict):
        return f"{e.get('code', '')} {e.get('text', '')}".strip()
    return str(e)[:200]


def rings_of(geom):
    t, c = geom.get("type"), geom.get("coordinates") or []
    if t == "Polygon":
        return [c]
    if t == "MultiPolygon":
        return c
    return []


def centroid(features):
    """여러 다각형의 면적 가중 중심(경위도)과 면적(㎡, 근사)."""
    sx = sy = sa = 0.0
    lat0 = None
    for f in features:
        for poly in rings_of(f.get("geometry") or {}):
            for k, ring in enumerate(poly):
                if len(ring) < 3:
                    continue
                if lat0 is None:
                    lat0 = ring[0][1]
                kx = 111320.0 * math.cos(math.radians(lat0))
                ky = 110540.0
                a = cx = cy = 0.0
                for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
                    X1, Y1, X2, Y2 = x1 * kx, y1 * ky, x2 * kx, y2 * ky
                    cr = X1 * Y2 - X2 * Y1
                    a += cr
                    cx += (X1 + X2) * cr
                    cy += (Y1 + Y2) * cr
                a /= 2.0
                if abs(a) < 1e-9:
                    continue
                cx, cy = cx / (6.0 * a), cy / (6.0 * a)
                sign = 1.0 if k == 0 else -1.0     # 구멍(안쪽 고리)은 뺀다
                aa = abs(a) * sign
                sx += cx / kx * aa
                sy += cy / ky * aa
                sa += aa
    if sa <= 0:
        return None
    return sx / sa, sy / sa, sa



def pick(keys, names):
    for n in names:
        if n in keys:
            return n
    return None


def probe(caller):
    """시청 앞 도로명주소 건물 하나로 접속 방식과 속성 이름을 확인한다."""
    box = "BOX(126.9765,37.5650,126.9800,37.5680)"
    tried = []
    for scheme in ("https", "http"):
        for dom in DOMAINS:
            st, j = caller.ask(None, scheme=scheme, domain=dom, tries=2, geom=box, size="1")
            if st == "OK":
                caller.scheme, caller.domain = scheme, dom
                f = j["response"]["result"]["featureCollection"]["features"][0]
                keys = sorted((f.get("properties") or {}).keys())
                return keys
            tried.append(f"  - {scheme} / domain {'없음' if not dom else '있음'}: {err_text(j) if st == 'ERROR' else st}")
    print("브이월드 도로명주소 건물을 받지 못했습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
    print("\n".join(tried))
    return None


def main():
    items = load_items()
    print(f"못 찾은 단지 도로명주소로 다시 찾기 v1 — 단지 {len(items)}곳 ({BUILT})")
    caller = Caller(get_key())
    keys = probe(caller)
    if keys is None:
        return
    k_sig = pick(keys, ["sig_cd", "sgg_cd", "sigungu_cd"])
    k_rn = pick(keys, ["rn_cd", "rd_cd", "road_cd", "rncd"])
    k_mn = pick(keys, ["buld_mnnm", "bd_mnnm", "mnnm", "buld_no"])
    k_sl = pick(keys, ["buld_slno", "bd_slno", "slno"])
    k_ug = pick(keys, ["buld_se_cd", "undgrnd_yn", "udrt_yn"])
    print("속성 이름:", ", ".join(keys)[:400])
    if not (k_rn and k_mn):
        print("도로명코드·건물번호 속성을 찾지 못했습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
        return
    out = open(OUT, "w", encoding="utf-8")
    out.write("id,status,method,lon,lat,area_m2,parts\n")
    found = 0
    for cid, sig, rn, ug, bon, bu, name in items:
        base = [f"{k_rn}:=:{rn}", f"{k_mn}:=:{int(bon)}"]
        if k_sig:
            base.insert(0, f"{k_sig}:=:{sig}")
        tries = [("road", base + ([f"{k_sl}:=:{int(bu)}"] if k_sl else [])), ("road_main", base)]
        row = None
        for method, conds in tries:
            st, j = caller.ask("|".join(conds))
            if st == "OK":
                feats = j["response"]["result"]["featureCollection"]["features"]
                c = centroid(feats)
                if c:
                    row = f"{cid},ok,{method},{c[0]:.6f},{c[1]:.6f},{c[2]:.0f},{len(feats)}"
                    break
            elif st == "ERROR":
                print(f"{name}: {err_text(j)}")
        if row is None:
            row = f"{cid},notfound,,,,,0"
        else:
            found += 1
        out.write(row + "\n")
        out.flush()
        print(f"{'찾음' if 'ok' in row.split(',')[1] else '못 찾음'}: {name}")
    out.close()
    print(f"\n끝났습니다. {len(items)}곳 중 {found}곳 찾음. 결과 파일: {os.path.abspath(OUT)}")
    print("Claude가 준 페이지의 '결과 파일 올리기'에서 road_coords.csv를 골라 주세요.")


if __name__ == "__main__":
    main()
