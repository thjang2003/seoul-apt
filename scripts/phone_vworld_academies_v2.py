# -*- coding: utf-8 -*-
"""아이폰 a-Shell에서 돌리는 '학원 건물 위치 받기' (v2, 2026-12-16)

버전 이력
- v2 (2026-12-16): 브이월드 도로명주소 건물(LT_C_SPBD)의 실제 속성에 맞춤 (phone_vworld_roads_v2.py와 같은 찾기).
  · 속성은 bd_mgt_sn, bul_eng_nm, buld_nm, buld_nm_dc, buld_no, gro_flo_co, gu, rd_nm, sido, sigungu 뿐이다
    (사용자 휴대폰에서 확인). v1은 구 코드·부번 속성이 없어 다른 구의 같은 도로명 건물이나 본번만 같은 건물이 섞일 수 있었다.
  · 도로명 글자(rd_nm)와 건물번호(buld_no: "본번" 또는 "본번-부번")로 찾는다. 순서: 본번-부번 → 본번 → buld_no like 본번.
  · 받은 건물을 휴대폰에서 다시 확인한다: 도로명이 같고, 건물번호가 맞고, 구(sigungu·gu)가 학원 주소의 구와 같은 것만 쓴다.
  · 못 찾은 까닭을 method 칸에 적는다(nomatch: 맞는 건물 없음, othergu: 다른 구에만 있음, apierror: 조회 오류).
  · 목록 형식: [건물ID, 구 이름, 도로명, 건물 본번, 부번] (scripts/make_phone_academies_v2.py가 채움).
- v1 (2026-12-16): 최초 작성 (속성 이름을 추측한 틀, 쓰지 않음).

나이스 학원교습소정보의 서울 학원·교습소(입시·보습·어학, 성인 과정 제외)가 든 건물의 도로명주소로
브이월드 2D 데이터 API 도로명주소 건물을 찾아, 맞는 건물의 면적 가중 중심을 academy_coords.csv에 적는다.
인증키는 첫 프로그램이 저장한 .vworld_key를 쓴다. 중간에 멈춰도 다시 실행하면 받은 건물은 건너뛴다.

실행(a-Shell): pbpaste > geo3.py  →  python3 geo3.py
"""
import base64, json, math, os, re, sys, threading, time, urllib.parse, urllib.request, zlib
from concurrent.futures import ThreadPoolExecutor

DATA = "__DATA__"          # base64(zlib(JSON [[건물ID, 구 이름, 도로명, 건물 본번, 부번], ...]))
BUILT = "__BUILT__"        # 만든 날짜와 건물 수
OUT = "academy_coords.csv"
HEADER = "bid,status,method,lon,lat,area_m2,parts"
KEY_FILE = ".vworld_key"
API = "api.vworld.kr/req/data"
# 인증키 신청 때 서비스URL 칸에 넣었을 수 있는 값(기타 유형이면 보통 필요 없음)
DOMAINS = ["", "claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai"]
WORKERS = 4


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



NEED = ("rd_nm", "buld_no")


def num_of(v):
    """건물번호 값 → (본번, 부번). '110', '110-1', 110, '지하 110' 모두 읽는다."""
    d = re.findall(r"\d+", "" if v is None else str(v))
    return (int(d[0]), int(d[1]) if len(d) > 1 else 0) if d else (None, None)


def same_road(a, b):
    return re.sub(r"\s+", "", str(a or "")) == re.sub(r"\s+", "", str(b or ""))


def in_gu(props, gu):
    """건물이 그 구에 있나. True / False / None(구 정보가 비어 가릴 수 없음)."""
    txt = " ".join(str(props.get(k) or "") for k in ("sigungu", "gu"))
    return (gu in txt) if txt.strip() else None


def lookup(caller, gu, road, bon, bu):
    """한 주소 → ('ok', 방법, 'lon,lat,면적,건물 수') / ('notfound', 까닭, ',,,0') / ('error', 방법, ',,,0') / ('STOP', 메시지)."""
    tries = []
    if bu:
        tries.append(("road", f"rd_nm:=:{road}|buld_no:=:{bon}-{bu}", (bon, bu)))
    tries.append(("road_main" if bu else "road", f"rd_nm:=:{road}|buld_no:=:{bon}", (bon, 0)))
    tries.append(("road_like", f"rd_nm:=:{road}|buld_no:like:{bon}", None))
    why = "nomatch"
    for method, flt, want in tries:
        st, j = caller.ask(flt, size="1000")
        if st == "ERROR":
            msg = err_text(j)
            if "LIMIT" in msg.upper() or "초과" in msg:
                return ("STOP", "오늘 호출 한도를 넘었습니다. 내일 다시 실행하면 이어서 받습니다. (" + msg + ")")
            why = "apierror"
            continue
        if st == "NET":
            return ("error", method, ",,,0")
        if st != "OK":
            continue
        feats = j["response"]["result"]["featureCollection"]["features"]
        feats = [f for f in feats if same_road((f.get("properties") or {}).get("rd_nm"), road)]
        if want is not None:
            feats = [f for f in feats if num_of((f.get("properties") or {}).get("buld_no")) == want]
        else:
            exact = [f for f in feats if num_of((f.get("properties") or {}).get("buld_no")) == (bon, bu)]
            feats = exact or [f for f in feats if num_of((f.get("properties") or {}).get("buld_no"))[0] == bon]
            method = "road_like" if exact else "road_like_main"
        if not feats:
            continue
        g = [in_gu(f.get("properties") or {}, gu) for f in feats]
        if any(x is True for x in g):
            feats = [f for f, x in zip(feats, g) if x is True]
        elif any(x is False for x in g):
            why = "othergu"          # 같은 도로명·번호가 다른 구에만 있다
            continue
        c = centroid(feats)
        if c:
            return ("ok", method, f"{c[0]:.6f},{c[1]:.6f},{c[2]:.0f},{len(feats)}")
    return ("notfound", why, ",,,0")


def probe(caller):
    """시청 앞 도로명주소 건물 하나로 접속 방식과 속성을 확인한다. 속성이 맞으면 True."""
    box = "BOX(126.9765,37.5650,126.9800,37.5680)"
    tried = []
    for scheme in ("https", "http"):
        for dom in DOMAINS:
            st, j = caller.ask(None, scheme=scheme, domain=dom, tries=2, geom=box, size="1")
            if st == "OK":
                caller.scheme, caller.domain = scheme, dom
                p = j["response"]["result"]["featureCollection"]["features"][0].get("properties") or {}
                print("확인용 건물:", ", ".join(f"{k}={p.get(k)}" for k in ("rd_nm", "buld_no", "sigungu", "gu")))
                if all(k in p for k in NEED):
                    return True
                print("속성 이름:", ", ".join(sorted(p))[:400])
                print("도로명(rd_nm)·건물번호(buld_no) 속성이 없습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
                return False
            tried.append(f"  - {scheme} / domain {'없음' if not dom else '있음'}: {err_text(j) if st == 'ERROR' else st}")
    print("브이월드 도로명주소 건물을 받지 못했습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
    print("\n".join(tried))
    return False


def main():
    items = load_items()
    print(f"학원 건물 위치 받기 v2 — 건물 {len(items):,}곳 ({BUILT})")
    done = set()
    if os.path.exists(OUT):
        for line in open(OUT, encoding="utf-8").read().splitlines()[1:]:
            p = line.split(",")
            if len(p) > 1 and p[1] in ("ok", "notfound"):
                done.add(p[0])
    todo = [it for it in items if it[0] not in done]
    if done:
        print(f"이미 받은 건물 {len(done):,}곳은 건너뜁니다. 남은 건물 {len(todo):,}곳")
    if not todo:
        return finish(items)
    caller = Caller(get_key())
    if not probe(caller):
        return
    print("화면이 꺼지지 않게 해 주세요(설정 → 디스플레이 및 밝기 → 자동 잠금 → 안 함). 20~40분 걸립니다.")
    new = not os.path.exists(OUT)
    fout = open(OUT, "a", encoding="utf-8")
    if new:
        fout.write(HEADER + "\n")
    lock = threading.Lock()
    stop = {"msg": None}
    cnt = {"n": 0, "ok": 0, "nf": 0, "err": 0}
    t0 = time.time()

    def work(item):
        if stop["msg"]:
            return
        bid, gu, road, bon, bu = item
        r = lookup(caller, gu, road, int(bon), int(bu))
        with lock:
            if r[0] == "STOP":
                stop["msg"] = r[1]
                return
            fout.write(f"{item[0]},{r[0]},{r[1]},{r[2]}\n")
            fout.flush()
            cnt["n"] += 1
            cnt[{"ok": "ok", "notfound": "nf"}.get(r[0], "err")] += 1
            if cnt["n"] % 200 == 0 or cnt["n"] == len(todo):
                el = time.time() - t0
                left = el / cnt["n"] * (len(todo) - cnt["n"])
                print(f"{cnt['n']:,}/{len(todo):,} — 찾음 {cnt['ok']:,}, 못 찾음 {cnt['nf']:,}, 오류 {cnt['err']:,}, 남은 시간 약 {left / 60:.0f}분")

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, todo))
    fout.close()
    if stop["msg"]:
        print(stop["msg"])
        return
    finish(items)


def finish(items):
    last = {}
    for line in open(OUT, encoding="utf-8").read().splitlines()[1:]:
        p = line.split(",")
        last[p[0]] = p[1]
    ok = sum(1 for v in last.values() if v == "ok")
    nf = sum(1 for v in last.values() if v == "notfound")
    other = len(items) - ok - nf
    print(f"\n끝났습니다. 찾음 {ok:,}, 못 찾음 {nf:,}, 아직 못 받음(오류) {other:,} / 전체 {len(items):,}")
    if other > 0:
        print("오류가 난 건물은 python3 geo3.py 를 한 번 더 실행하면 다시 받습니다.")
    print(f"결과 파일: {os.path.abspath(OUT)}")
    print("Claude가 준 페이지의 '결과 파일 올리기'에서 academy_coords.csv를 골라 주세요.")


if __name__ == "__main__":
    main()
