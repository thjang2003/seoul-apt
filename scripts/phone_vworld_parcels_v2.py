# -*- coding: utf-8 -*-
"""아이폰 a-Shell에서 돌리는 단지 필지 좌표 수집 프로그램 (v2, 2026-12-16)

버전 이력
- v2 (2026-12-16): 필지 중심 계산의 반올림 오차를 고침. v1은 경위도에 m 환산값(약 1,100만)을 그대로 곱해
  면적 가중 중심을 구해, 작은 필지일수록 중심이 어긋났다(모의 계산: 300㎡ 중위 60m, 1,000㎡ 중위 20m,
  1만㎡ 중위 2m). 첫 꼭짓점을 원점으로 옮겨 계산한다. 목록은 v1이 찾은 필지(PNU) 하나씩이라 단지마다 한 번 묻는다.
  결과 파일 이름은 parcel_coords2.csv, 첫 줄은 cid로 시작한다(올릴 때 v1 결과와 구분).
- v1 (2026-12-16): 실거래·K-apt 지번으로 만든 PNU 후보를 차례로 물어 처음 찾은 필지의 중심을 씀.

왜 휴대폰에서 돌리나: 브이월드 서버가 해외(클라우드)에서 오는 접속을 끊어서,
한국 인터넷에 연결된 휴대폰에서 부른다. 표준 라이브러리만 쓴다(a-Shell 기본 파이썬).

하는 일
- 단지마다 실거래·K-apt 지번으로 만든 필지 고유번호(PNU) 후보를 차례로
  브이월드 2D 데이터 API 연속지적도(LP_PA_CBND_BUBUN)에 물어, 처음 찾은 필지의
  중심 좌표(경위도)와 면적을 parcel_coords.csv에 한 줄씩 적는다.
- 중간에 끊겨도 다시 실행하면 이미 받은 단지는 건너뛴다.
- 인증키는 처음 한 번 입력받아 이 앱 안의 .vworld_key 파일에만 둔다(지우기: rm .vworld_key).
  키는 화면·결과 파일에 찍지 않는다.

실행(a-Shell): pbpaste > geo1.py  →  python3 geo1.py
이 파일은 scripts/make_phone_geo_v2.py가 단지 목록(DATA)을 채워 만든다.
"""
import base64, json, math, os, sys, threading, time, urllib.parse, urllib.request, zlib
from concurrent.futures import ThreadPoolExecutor

DATA = "__DATA__"          # base64(zlib("단지ID\tPNU,PNU,...\n" 줄들))
BUILT = "__BUILT__"        # 만든 날짜와 단지 수
OUT = "parcel_coords2.csv"
KEY_FILE = ".vworld_key"
API = "api.vworld.kr/req/data"
# 인증키 신청 때 서비스URL 칸에 넣었을 수 있는 값(기타 유형이면 보통 필요 없음)
DOMAINS = ["", "claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai"]
WORKERS = 4
SEOUL = (126.70, 37.38, 127.25, 37.74)   # 경도·위도 범위(대략)


def load_items():
    text = zlib.decompress(base64.b64decode(DATA)).decode("utf-8")
    items = []
    for line in text.splitlines():
        if line:
            cid, pnus = line.split("\t")
            items.append((cid, pnus.split(",")))
    return items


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

    def ask(self, pnu, scheme=None, domain=None, tries=4):
        """연속지적도에서 PNU 하나를 찾는다 → (상태, 응답 JSON). 상태: OK / NOT_FOUND / ERROR / NET"""
        scheme = scheme or self.scheme
        domain = self.domain if domain is None else domain
        q = {"service": "data", "version": "2.0", "request": "GetFeature", "format": "json", "errorformat": "json",
             "size": "10", "page": "1", "data": "LP_PA_CBND_BUBUN", "attrFilter": f"pnu:=:{pnu}",
             "geometry": "true", "attribute": "true", "crs": "EPSG:4326", "key": self.key}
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
    """여러 다각형의 면적 가중 중심(경위도)과 면적(㎡, 근사).

    첫 꼭짓점을 원점으로 옮겨 계산한다. 경위도에 m 환산값(약 1,100만)을 그대로 곱하면 반올림 오차가 커져
    작은 도형(300㎡)은 중심이 수십 m 어긋난다(v1까지의 계산, 2026-12-16 발견).
    """
    sx = sy = sa = 0.0
    org = None
    for f in features:
        for poly in rings_of(f.get("geometry") or {}):
            for k, ring in enumerate(poly):
                if len(ring) < 3:
                    continue
                if org is None:
                    org = (float(ring[0][0]), float(ring[0][1]))
                kx = 111320.0 * math.cos(math.radians(org[1]))
                ky = 110540.0
                pts = [((float(x) - org[0]) * kx, (float(y) - org[1]) * ky) for x, y in ring]
                a = cx = cy = 0.0
                for (X1, Y1), (X2, Y2) in zip(pts, pts[1:] + pts[:1]):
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
                sx += cx * aa
                sy += cy * aa
                sa += aa
    if sa <= 0:
        return None
    kx = 111320.0 * math.cos(math.radians(org[1]))
    return org[0] + sx / sa / kx, org[1] + sy / sa / 110540.0, sa


def lookup(caller, pnus):
    """후보 PNU를 차례로 물어 처음 찾은 필지를 쓴다 → 결과 줄(dict) 또는 ('STOP', 메시지)."""
    for idx, pnu in enumerate(pnus):
        st, j = caller.ask(pnu)
        if st == "OK":
            feats = ((j["response"].get("result") or {}).get("featureCollection") or {}).get("features") or []
            c = centroid(feats)
            if c:
                return {"status": "ok", "pnu": pnu, "lon": round(c[0], 6), "lat": round(c[1], 6),
                        "area": round(c[2]), "parts": len(feats), "cand": idx}
        elif st == "ERROR":
            msg = err_text(j)
            if "LIMIT" in msg.upper() or "초과" in msg:
                return ("STOP", "오늘 호출 한도를 넘었습니다. 내일 다시 실행하면 이어서 받습니다. (" + msg + ")")
            return {"status": "error", "pnu": pnu, "lon": "", "lat": "", "area": "", "parts": 0, "cand": idx, "msg": msg}
        elif st == "NET":
            return {"status": "net", "pnu": pnu, "lon": "", "lat": "", "area": "", "parts": 0, "cand": idx}
    return {"status": "notfound", "pnu": "", "lon": "", "lat": "", "area": "", "parts": 0, "cand": -1}


def probe(caller, items):
    """첫 단지 몇 곳으로 접속 방식(https/http, domain)을 고른다."""
    tests = [pnus[0] for _, pnus in items[:30]][:6]
    tried = []
    for scheme in ("https", "http"):
        for dom in DOMAINS:
            ok = 0
            msg = ""
            for pnu in tests[:3]:
                st, j = caller.ask(pnu, scheme=scheme, domain=dom, tries=2)
                if st == "OK":
                    ok += 1
                elif st == "NOT_FOUND":
                    msg = "NOT_FOUND"
                else:
                    msg = err_text(j) if st == "ERROR" else j.get("error", "")
            label = f"{scheme} / domain {'없음' if not dom else '있음'}"
            tried.append(f"  - {label}: 찾음 {ok}/3 {msg}")
            if ok:
                caller.scheme, caller.domain = scheme, dom
                print(f"접속 확인: {label} (시험 3곳 중 {ok}곳 찾음)")
                return True
    print("브이월드에서 필지를 받지 못했습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
    print("\n".join(tried))
    return False


def main():
    items = load_items()
    print(f"단지 필지 좌표 다시 받기 v2 — 단지 {len(items):,}곳 ({BUILT})")
    done = set()
    if os.path.exists(OUT):
        for line in open(OUT, encoding="utf-8").read().splitlines()[1:]:
            parts = line.split(",")
            if len(parts) > 1 and parts[1] in ("ok", "notfound"):
                done.add(parts[0])
    todo = [(c, p) for c, p in items if c not in done]
    if done:
        print(f"이미 받은 단지 {len(done):,}곳은 건너뜁니다. 남은 단지 {len(todo):,}곳")
    if not todo:
        return finish(items)
    caller = Caller(get_key())
    if not probe(caller, todo):
        return
    print("화면이 꺼지지 않게 해 주세요(설정 → 디스플레이 및 밝기 → 자동 잠금 → 안 함). 20~30분 걸립니다.")
    new = not os.path.exists(OUT)
    fout = open(OUT, "a", encoding="utf-8")
    if new:
        fout.write("cid,status,pnu,lon,lat,area_m2,parts,cand\n")
    lock = threading.Lock()
    stop = {"msg": None}
    cnt = {"n": 0, "ok": 0, "nf": 0, "err": 0}
    t0 = time.time()

    def work(item):
        if stop["msg"]:
            return
        cid, pnus = item
        r = lookup(caller, pnus)
        with lock:
            if isinstance(r, tuple):
                stop["msg"] = r[1]
                return
            fout.write(f"{cid},{r['status']},{r['pnu']},{r['lon']},{r['lat']},{r['area']},{r['parts']},{r['cand']}\n")
            fout.flush()
            cnt["n"] += 1
            key = {"ok": "ok", "notfound": "nf"}.get(r["status"], "err")
            cnt[key] += 1
            if cnt["n"] % 100 == 0 or cnt["n"] == len(todo):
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
    rows = open(OUT, encoding="utf-8").read().splitlines()[1:]
    last = {}
    for line in rows:
        p = line.split(",")
        last[p[0]] = p[1]
    ok = sum(1 for v in last.values() if v == "ok")
    nf = sum(1 for v in last.values() if v == "notfound")
    other = len(items) - ok - nf
    print(f"\n끝났습니다. 찾음 {ok:,}, 못 찾음 {nf:,}, 아직 못 받음(오류) {other:,} / 전체 {len(items):,}")
    if other > 0:
        print("오류가 난 단지는 python3 geo1.py 를 한 번 더 실행하면 다시 받습니다.")
    print(f"결과 파일: {os.path.abspath(OUT)}")
    print("Claude가 준 페이지의 '결과 파일 올리기'에서 이 파일을 골라 주세요.")
    print("(파일 고르기 → 나의 iPhone → a-Shell → parcel_coords2.csv)")


if __name__ == "__main__":
    main()
