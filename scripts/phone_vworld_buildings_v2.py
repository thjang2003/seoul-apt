# -*- coding: utf-8 -*-
"""아이폰 a-Shell에서 돌리는 브이월드 도로명주소 건물 위치 찾기 (공통 틀 v2, 2026-12-16)

버전 이력
- v2 (2026-12-16): 묻는 범위를 10㎢ 아래 작은 칸으로 나눔.
  · v1을 휴대폰에서 돌린 결과(사용자 캡처): 범위(BOX)는 "요청면적이 10km² 이내"여야 한다(중구 범위 32.4km²로 거절).
    범위 없이 글자 조건만 보내면 서버가 깨진 JSON을 준다(쓸 수 없음). 이 자료에서 sigungu는 구, gu는 법정동이다.
  · 칸: 건물의 법정동을 아는 경우 그 동의 단지·학교 좌표를 담는 사각형(+약 500m)을 먼저 보고, 없으면 구 전체를
    8㎢ 이하 칸으로 나눠 동 가운데에서 가까운 칸부터 본다. 칸 목록은 scripts/make_phone_buildings_v2.py가 만든다.
  · 같은 (동, 도로명)의 건물을 묶어 칸마다 도로명으로 한 번 묻고(rd_nm), 받은 건물 중 건물번호가 맞는 것을 고른다.
    모두 찾으면 그 묶음을 끝낸다. 본번-부번이 맞는 건물이 없으면 같은 본번(부번 0) 건물을 쓴다.
  · 받은 건물의 구(sigungu)가 다르면 쓰지 않는다. 결과가 1,000건을 넘으면 다음 쪽을 받는다(최대 10쪽).
  · 도형 중심을 첫 꼭짓점 기준으로 계산한다(v1까지는 반올림 오차로 작은 건물 중심이 수십 m 어긋났다).
  · 시작할 때 시청 앞 건물로 도로명 조회를 시험하고, 안 되면 건물번호 조회를 시험한다. 응답이 깨진 JSON이면 앞부분을 보여 준다.
- v1 (2026-12-16): 구 범위 BOX + 방식 시험 (구 범위가 10㎢를 넘어 거절됨).

이 파일은 scripts/make_phone_buildings_v2.py가 목록을 채워 geo2.py(못 찾은 단지)와 geo3.py(학원 건물)로 만든다.
실행(a-Shell): pbpaste > geo2.py → python3 geo2.py  (geo3.py도 같은 방식)
인증키는 첫 프로그램이 저장한 .vworld_key를 쓴다. 중간에 멈춰도 다시 실행하면 받은 곳은 건너뛴다.
"""
import base64, json, math, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request, zlib
from concurrent.futures import ThreadPoolExecutor

TITLE = "__TITLE__"        # 화면 제목
DATA = "__DATA__"          # base64(zlib(JSON {"items": [[ID, 구, 도로명, 본번, 부번, 이름, 칸 열쇠], ...], "tiles": {칸 열쇠: [[서, 남, 동, 북], ...]}}))
BUILT = "__BUILT__"        # 만든 날짜와 개수
OUT = "__OUT__"            # 결과 파일
HEADER = "__HEADER__"      # 결과 파일 첫 줄
KEY_FILE = ".vworld_key"
API = "api.vworld.kr/req/data"
# 인증키 신청 때 서비스URL 칸에 넣었을 수 있는 값(기타 유형이면 보통 필요 없음)
DOMAINS = ["", "claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai"]
WORKERS = 4
TIMEOUT = 20
MAX_KM2 = 9.0              # 브이월드 범위 한도 10㎢보다 작게(브이월드 넓이는 아래 km2()보다 약 2% 크게 나옴: 32.4 대 31.7)
MAX_PAGES = 10             # 한 쪽 1,000건 × 10쪽
PROBE_BOX = (126.9765, 37.5650, 126.9800, 37.5680)   # 시청 앞


def load_data():
    return json.loads(zlib.decompress(base64.b64decode(DATA)).decode("utf-8"))


def km2(b):
    return (b[2] - b[0]) * 111.32 * math.cos(math.radians((b[1] + b[3]) / 2)) * (b[3] - b[1]) * 110.95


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

    def ask(self, flt=None, geom=None, size="1000", page=1, tries=3, scheme=None, domain=None, timeout=TIMEOUT):
        """브이월드 2D 데이터 API 도로명주소 건물 조회 → (상태, 응답 JSON). 상태: OK / NOT_FOUND / ERROR / NET"""
        scheme = scheme or self.scheme
        domain = self.domain if domain is None else domain
        q = {"service": "data", "version": "2.0", "request": "GetFeature", "format": "json", "errorformat": "json",
             "size": size, "page": str(page), "data": "LT_C_SPBD",
             "geometry": "true", "attribute": "true", "crs": "EPSG:4326", "key": self.key}
        if flt:
            q["attrFilter"] = flt
        if geom:
            if km2(geom) > MAX_KM2:
                return "ERROR", {"error": {"code": "LOCAL", "text": f"범위가 너무 넓음 {km2(geom):.1f}km²"}}
            q["geomFilter"] = "BOX({:.6f},{:.6f},{:.6f},{:.6f})".format(*geom)
        if domain:
            q["domain"] = domain
        url = f"{scheme}://{API}?" + urllib.parse.urlencode(q)
        last = ""
        for i in range(tries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "seoul-apt-phone/2"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    raw = r.read().decode("utf-8", "replace")
                try:
                    j = json.loads(raw)
                except ValueError:
                    return "ERROR", {"error": {"code": "BADJSON", "text": "깨진 응답: " + raw[:160].replace(self.key, "***")}}
                return (j.get("response") or {}).get("status", "ERROR"), j
            except urllib.error.HTTPError as e:
                try:
                    body = e.read().decode("utf-8", "replace")[:120]
                except Exception:
                    body = ""
                last = f"HTTP {e.code} {body}"
            except Exception as e:  # 시간 초과·연결 끊김
                last = f"{type(e).__name__}: {str(e)[:100]}"
            if i + 1 < tries:
                time.sleep(1.0 * (i + 1))
        return "NET", {"error": last.replace(self.key, "***")}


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


def num_of(v):
    """건물번호 값 → (본번, 부번). '110', '110-1', 110, '지하 110' 모두 읽는다."""
    d = re.findall(r"\d+", "" if v is None else str(v))
    return (int(d[0]), int(d[1]) if len(d) > 1 else 0) if d else (None, None)


def same_road(a, b):
    return re.sub(r"\s+", "", str(a or "")) == re.sub(r"\s+", "", str(b or ""))


def in_gu(props, gu):
    """건물이 그 구에 있나. True / False / None(구 정보가 비어 가릴 수 없음). 이 자료의 gu 칸은 법정동이라 sigungu만 본다."""
    txt = str(props.get("sigungu") or "")
    return (gu in txt) if txt.strip() else None


def feats_of(j):
    return ((j.get("response") or {}).get("result") or {}).get("featureCollection", {}).get("features") or []


def pages_of(j):
    try:
        return int(((j.get("response") or {}).get("page") or {}).get("total") or 1)
    except (TypeError, ValueError):
        return 1


def why_text(st, j):
    if st == "NET":
        return str(j.get("error") or st)
    return err_text(j) or st


def fetch(caller, flt, box):
    """한 칸에서 조건에 맞는 건물 전부(최대 MAX_PAGES쪽) → (상태, 건물 목록, 오류 글)."""
    out = []
    for page in range(1, MAX_PAGES + 1):
        st, j = caller.ask(flt, geom=box, page=page)
        if st == "NOT_FOUND":
            return ("OK" if out else "NOT_FOUND"), out, ""
        if st != "OK":
            return st, out, why_text(st, j)
        out += feats_of(j)
        if page >= pages_of(j):
            break
    return "OK", out, ""


def sweep(caller, mode, tiles, n_dong, gu, road, targets):
    """같은 (칸 목록, 도로명)의 건물들을 칸마다 찾는다.

    targets: {ID: (본번, 부번)} → {ID: (상태, 방법, 뒷부분)}. 상태 'STOP'이면 그만 둔다.
    mode: rd(도로명으로 묻기) / no(건물번호로 묻기, 도로명은 여기서 거름)
    """
    exact, main, errs = {}, {}, []
    left = dict(targets)
    for k, box in enumerate(tiles):
        if not left:
            break
        where = "dong" if k < n_dong else "gu"
        if mode == "rd":
            asks = [f"rd_nm:=:{road}"]
        else:
            asks = sorted({f"buld_no:=:{b}" for b, _ in left.values()} | {f"buld_no:=:{b}-{s}" for b, s in left.values() if s})
        for flt in asks:
            st, feats, why = fetch(caller, flt, box)
            if st in ("ERROR", "NET"):
                if "LIMIT" in why.upper() or "초과" in why:
                    return {i: ("STOP", "오늘 호출 한도를 넘었습니다. 내일 다시 실행하면 이어서 받습니다. (" + why + ")", "") for i in targets}
                errs.append(why)
                continue
            for f in feats:
                p = f.get("properties") or {}
                if not same_road(p.get("rd_nm"), road) or in_gu(p, gu) is False:
                    continue
                no = num_of(p.get("buld_no"))
                for i, (b, s) in list(left.items()):
                    if no == (b, s):
                        exact.setdefault(i, (where, []))[1].append(f)
                    elif s and no == (b, 0) and i not in exact:
                        main.setdefault(i, (where, []))[1].append(f)
        for i in list(left):          # 한 칸의 물음을 모두 본 뒤에 정한다(본번-부번이 본번보다 먼저)
            if i in exact or (i in main and k + 1 >= n_dong):   # 본번만 맞으면 남은 동 칸까지는 더 본다
                left.pop(i)
    res = {}
    for i in targets:
        hit = exact.get(i) or main.get(i)
        c = centroid(hit[1]) if hit else None
        if c:
            res[i] = ("ok", hit[0] + ("_exact" if i in exact else "_main"), f"{c[0]:.6f},{c[1]:.6f},{c[2]:.0f},{len(hit[1])}")
        elif errs:      # 오류 난 칸에 있었을 수 있으니 '못 찾음'으로 적지 않는다(다시 실행하면 다시 묻는다)
            res[i] = ("error", errs[0], ",,,0")
        else:
            res[i] = ("notfound", "nomatch", ",,,0")
    return res


def probe(caller):
    """시청 앞 건물 하나로 접속 방식과 속성을 확인한다. 건물 속성(dict) 또는 None."""
    tried = []
    for scheme in ("https", "http"):
        for dom in DOMAINS:
            st, j = caller.ask(None, geom=PROBE_BOX, size="1", tries=2, scheme=scheme, domain=dom)
            if st == "OK" and feats_of(j):
                caller.scheme, caller.domain = scheme, dom
                p = feats_of(j)[0].get("properties") or {}
                print("확인용 건물:", ", ".join(f"{k}={p.get(k)}" for k in ("rd_nm", "buld_no", "sigungu", "gu")))
                if all(k in p for k in ("rd_nm", "buld_no")):
                    return p
                print("속성 이름:", ", ".join(sorted(p))[:400])
                print("도로명(rd_nm)·건물번호(buld_no) 속성이 없습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
                return None
            tried.append(f"  - {scheme} / domain {'없음' if not dom else '있음'}: {why_text(st, j)}")
    print("브이월드 도로명주소 건물을 받지 못했습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
    print("\n".join(tried))
    return None


def choose_mode(caller, sample):
    """확인용 건물을 시청 둘레 작은 칸에서 도로명으로, 안 되면 건물번호로 찾아 본다."""
    road, (bon, bu) = sample.get("rd_nm"), num_of(sample.get("buld_no"))
    gu = str(sample.get("sigungu") or "")
    box = (126.968, 37.558, 126.988, 37.574)   # 시청 둘레 약 1.8km × 1.8km
    print(f"찾는 방식 시험 ({gu} {road} {bon}{'-' + str(bu) if bu else ''}, 작은 칸):")
    for mode, label in (("rd", "칸 + 도로명"), ("no", "칸 + 건물번호")):
        t0 = time.time()
        r = sweep(caller, mode, [box], 1, gu, road, {"x": (bon, bu)})["x"]
        print(f"  - {label}: {r[0]} · {r[1]} · {time.time() - t0:.1f}초")
        if r[0] == "ok":
            print(f"  → '{label}' 방식으로 찾습니다.")
            return mode
    print("두 방식 모두 확인용 건물을 찾지 못했습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
    return None


def main():
    d = load_data()
    items, tiles = d["items"], d["tiles"]
    print(f"{TITLE} — {len(items):,}곳 ({BUILT})")
    done = set()
    if os.path.exists(OUT):
        for line in open(OUT, encoding="utf-8").read().splitlines()[1:]:
            p = line.split(",")
            if len(p) > 1 and p[1] in ("ok", "notfound"):
                done.add(p[0])
    todo = [it for it in items if it[0] not in done]
    if done:
        print(f"이미 받은 {len(done):,}곳은 건너뜁니다. 남은 {len(todo):,}곳")
    if not todo:
        return finish(items)
    caller = Caller(get_key())
    sample = probe(caller)
    if sample is None:
        return
    mode = choose_mode(caller, sample)
    if mode is None:
        return
    groups = {}
    for it in todo:
        groups.setdefault((it[6], it[2]), []).append(it)
    print(f"묶음 {len(groups):,}개(같은 동·도로명)를 차례로 찾습니다.")
    if len(todo) > 100:
        print("화면이 꺼지지 않게 해 주세요(설정 → 디스플레이 및 밝기 → 자동 잠금 → 안 함).")
    new = not os.path.exists(OUT)
    fout = open(OUT, "a", encoding="utf-8")
    if new:
        fout.write(HEADER + "\n")
    lock = threading.Lock()
    stop = {"msg": None}
    cnt = {"g": 0, "ok": 0, "nf": 0, "err": 0}
    shown = []
    t0 = time.time()

    def work(key):
        if stop["msg"]:
            return
        tkey, road = key
        its = groups[key]
        tl = tiles[tkey]
        res = sweep(caller, mode, tl["t"], tl["n"], its[0][1], road, {it[0]: (int(it[3]), int(it[4])) for it in its})
        with lock:
            if stop["msg"]:
                return
            cnt["g"] += 1
            for it in its:
                r = res[it[0]]
                if r[0] == "STOP":
                    stop["msg"] = r[1]
                    return
                if r[0] == "error":
                    cnt["err"] += 1
                    if len(shown) < 5 and r[1] not in shown:
                        shown.append(r[1])
                        print(f"오류 예({it[5]}): {r[1]}")
                    continue          # 오류 줄은 적지 않는다(다시 실행하면 다시 묻는다)
                fout.write(f"{it[0]},{r[0]},{r[1]},{r[2]}\n")
                cnt["ok" if r[0] == "ok" else "nf"] += 1
                if len(items) <= 50:
                    print(f"{'찾음' if r[0] == 'ok' else '못 찾음'}: {it[5]} ({it[1]} {road} {it[3]}{'-' + str(it[4]) if it[4] else ''})")
            fout.flush()
            if cnt["ok"] + cnt["nf"] == 0 and cnt["err"] >= 30:
                stop["msg"] = "처음 30곳이 모두 오류라 멈춥니다. 위의 '오류 예'가 보이게 화면을 캡처해서 Claude에게 보내 주세요."
            if len(items) > 50 and cnt["g"] % 100 == 0:
                left = (time.time() - t0) / cnt["g"] * (len(groups) - cnt["g"])
                print(f"묶음 {cnt['g']:,}/{len(groups):,} — 찾음 {cnt['ok']:,}, 못 찾음 {cnt['nf']:,}, 오류 {cnt['err']:,}, 남은 시간 약 {left / 60:.0f}분")

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, list(groups)))
    fout.close()
    if stop["msg"]:
        print(stop["msg"])
        return
    finish(items)


def finish(items):
    last = {}
    if os.path.exists(OUT):
        for line in open(OUT, encoding="utf-8").read().splitlines()[1:]:
            p = line.split(",")
            last[p[0]] = p[1]
    ok = sum(1 for v in last.values() if v == "ok")
    nf = sum(1 for v in last.values() if v == "notfound")
    other = len(items) - ok - nf
    print(f"\n끝났습니다. 찾음 {ok:,}, 못 찾음 {nf:,}, 아직 못 받음(오류) {other:,} / 전체 {len(items):,}")
    if other > 0:
        print("오류가 난 곳은 같은 실행 명령을 한 번 더 입력하면 다시 받습니다.")
    print(f"결과 파일: {os.path.abspath(OUT)}")
    print(f"Claude가 준 페이지의 '결과 파일 올리기'에서 {OUT} 파일을 골라 주세요.")


if __name__ == "__main__":
    main()
