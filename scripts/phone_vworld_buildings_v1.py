# -*- coding: utf-8 -*-
"""아이폰 a-Shell에서 돌리는 브이월드 도로명주소 건물 위치 찾기 (공통 틀 v1, 2026-12-16)

버전 이력
- v1 (2026-12-16): phone_vworld_roads_v2.py·phone_vworld_academies_v2.py를 하나로 합치고 찾는 방식을 바꿈.
  · 사용자 휴대폰에서 학원 건물 v1을 돌리니 도로명·건물번호 조회가 모두 오류였고(200/200), 실패마다 4번 다시 묻느라
    남은 시간이 491분으로 나왔다. 지도 범위(BOX)로 묻는 첫 확인은 됐으므로, 전국 건물 자료를 글자 조건만으로
    묻는 조회가 서버에서 실패하는 것으로 본다(오류 내용은 프로그램이 숨겨 알 수 없었다).
  · 시작할 때 시청 앞 건물 하나로 세 방식을 시험하고 되는 것을 고른다: 구 범위 BOX + 도로명·건물번호(box),
    글자 조건만(attr), 구 범위 BOX + 건물번호만(box_no, 도로명은 휴대폰에서 거름). 시험 결과를 화면에 보여 준다.
  · 구 범위는 단지·학교 좌표로 만든 구별 사각형에 약 1km 여유를 더한 것(scripts/make_phone_buildings_v1.py).
  · 오류가 나면 처음 몇 개의 오류 내용을 그대로 보여 주고, 처음 30곳이 모두 오류면 멈춘다(헛되이 오래 돌지 않게).
  · 받은 건물을 휴대폰에서 다시 확인하는 규칙은 v2와 같다(도로명·건물번호·구가 맞는 건물만).
- 이전: phone_vworld_roads_v1/v2.py, phone_vworld_academies_v1/v2.py.

이 파일은 scripts/make_phone_buildings_v1.py가 목록을 채워 geo2.py(못 찾은 단지)와 geo3.py(학원 건물)로 만든다.
실행(a-Shell): pbpaste > geo2.py → python3 geo2.py  (geo3.py도 같은 방식)
인증키는 첫 프로그램이 저장한 .vworld_key를 쓴다. 중간에 멈춰도 다시 실행하면 받은 곳은 건너뛴다.
"""
import base64, json, math, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request, zlib
from concurrent.futures import ThreadPoolExecutor

TITLE = "__TITLE__"        # 화면 제목
DATA = "__DATA__"          # base64(zlib(JSON {"items": [[ID, 구, 도로명, 본번, 부번, 이름], ...], "boxes": {구: [서, 남, 동, 북]}}))
BUILT = "__BUILT__"        # 만든 날짜와 개수
OUT = "__OUT__"            # 결과 파일
HEADER = "__HEADER__"      # 결과 파일 첫 줄
KEY_FILE = ".vworld_key"
API = "api.vworld.kr/req/data"
# 인증키 신청 때 서비스URL 칸에 넣었을 수 있는 값(기타 유형이면 보통 필요 없음)
DOMAINS = ["", "claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai/artifact/HKXMhPGugGPcc5drHmgGzK", "https://claude.ai"]
WORKERS = 4
TIMEOUT = 20
PROBE_BOX = (126.9765, 37.5650, 126.9800, 37.5680)   # 시청 앞


def load_data():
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

    def ask(self, flt=None, geom=None, size="1000", tries=3, scheme=None, domain=None, timeout=TIMEOUT):
        """브이월드 2D 데이터 API 도로명주소 건물 조회 → (상태, 응답 JSON, 걸린 초). 상태: OK / NOT_FOUND / ERROR / NET"""
        scheme = scheme or self.scheme
        domain = self.domain if domain is None else domain
        q = {"service": "data", "version": "2.0", "request": "GetFeature", "format": "json", "errorformat": "json",
             "size": size, "page": "1", "data": "LT_C_SPBD",
             "geometry": "true", "attribute": "true", "crs": "EPSG:4326", "key": self.key}
        if flt:
            q["attrFilter"] = flt
        if geom:
            q["geomFilter"] = "BOX({:.5f},{:.5f},{:.5f},{:.5f})".format(*geom)
        if domain:
            q["domain"] = domain
        url = f"{scheme}://{API}?" + urllib.parse.urlencode(q)
        last, t0 = "", time.time()
        for i in range(tries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "seoul-apt-phone/1"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    j = json.loads(r.read().decode("utf-8"))
                return (j.get("response") or {}).get("status", "ERROR"), j, time.time() - t0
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
        return "NET", {"error": last.replace(self.key, "***")}, time.time() - t0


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


def feats_of(j):
    return ((j.get("response") or {}).get("result") or {}).get("featureCollection", {}).get("features") or []


def why_text(st, j):
    return err_text(j) if st == "ERROR" else (j.get("error") or st) if st == "NET" else st


def query(caller, mode, box, road, no, op="=", **kw):
    """mode: box(구 범위 + 도로명·건물번호) / attr(글자 조건만) / box_no(구 범위 + 건물번호, 도로명은 휴대폰에서 거름)."""
    flt = f"buld_no:{op}:{no}" if mode == "box_no" else f"rd_nm:=:{road}|buld_no:{op}:{no}"
    return caller.ask(flt, geom=None if mode == "attr" else box, **kw)


def pad(box, d=0.01):
    return (box[0] - d, box[1] - d * 0.8, box[2] + d, box[3] + d * 0.8)


def lookup(caller, mode, boxes, gu, road, bon, bu):
    """한 주소 → ('ok', 방법, 'lon,lat,면적,건물 수') / ('notfound', 까닭, ',,,0') / ('error', 오류 내용, ',,,0') / ('STOP', 메시지)."""
    box = pad(boxes[gu]) if gu in boxes else None
    if box is None and mode != "attr":
        return ("notfound", "nobox", ",,,0")
    tries = []
    if bu:
        tries.append(("road", "=", f"{bon}-{bu}", (bon, bu)))
    tries.append(("road_main" if bu else "road", "=", f"{bon}", (bon, 0)))
    tries.append(("road_like", "like", f"{bon}", None))
    why, errs = "nomatch", 0
    for method, op, no, want in tries:
        st, j, _ = query(caller, mode, box, road, no, op)
        if st in ("ERROR", "NET"):
            msg = why_text(st, j)
            if "LIMIT" in str(msg).upper() or "초과" in str(msg):
                return ("STOP", "오늘 호출 한도를 넘었습니다. 내일 다시 실행하면 이어서 받습니다. (" + str(msg) + ")")
            if st == "NET":         # 접속·HTTP 오류: 이 주소는 다음 실행 때 다시 묻는다(헛되이 오래 걸리지 않게)
                return ("error", str(msg), ",,,0")
            errs += 1
            why = str(msg)
            continue
        if st != "OK":
            continue
        feats = [f for f in feats_of(j) if same_road((f.get("properties") or {}).get("rd_nm"), road)]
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
    if errs == len(tries):
        return ("error", why, ",,,0")
    return ("notfound", why if why in ("nomatch", "othergu") else "nomatch", ",,,0")


def probe(caller):
    """시청 앞 건물 하나로 접속 방식과 속성을 확인한다. 건물 속성(dict) 또는 None."""
    tried = []
    for scheme in ("https", "http"):
        for dom in DOMAINS:
            st, j, _ = caller.ask(None, geom=PROBE_BOX, size="1", tries=2, scheme=scheme, domain=dom)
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


def choose_mode(caller, sample, boxes):
    """확인용 건물을 세 방식으로 찾아 보고, 맞는 건물이 빨리 나오는 첫 방식을 고른다."""
    road, (bon, bu) = sample.get("rd_nm"), num_of(sample.get("buld_no"))
    no = f"{bon}-{bu}" if bu else f"{bon}"
    gu = next((g for g in boxes if g in " ".join(str(sample.get(k) or "") for k in ("sigungu", "gu"))), None)
    box = pad(boxes[gu]) if gu else pad(PROBE_BOX, 0.02)
    print(f"찾는 방식 시험 ({gu or '구 모름'} {road} {no}):")
    for mode, label in (("box", "구 범위 + 도로명·건물번호"), ("attr", "도로명·건물번호만"), ("box_no", "구 범위 + 건물번호")):
        st, j, sec = query(caller, mode, box, road, no, tries=1, timeout=25)
        feats = feats_of(j) if st == "OK" else []
        hit = any(same_road((f.get("properties") or {}).get("rd_nm"), road)
                  and num_of((f.get("properties") or {}).get("buld_no")) == (bon, bu) for f in feats)
        print(f"  - {label}: {st} · {len(feats)}건 · {'맞는 건물 있음' if hit else '맞는 건물 없음'} · {sec:.1f}초"
              + ("" if st in ("OK", "NOT_FOUND") else f" · {why_text(st, j)}"))
        if hit and sec < 15:
            print(f"  → '{label}' 방식으로 찾습니다.")
            return mode
    print("세 방식 모두 확인용 건물을 찾지 못했습니다. 이 화면을 캡처해서 Claude에게 보내 주세요.")
    return None


def main():
    d = load_data()
    items, boxes = d["items"], d["boxes"]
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
    mode = choose_mode(caller, sample, boxes)
    if mode is None:
        return
    if len(todo) > 100:
        print("화면이 꺼지지 않게 해 주세요(설정 → 디스플레이 및 밝기 → 자동 잠금 → 안 함).")
    new = not os.path.exists(OUT)
    fout = open(OUT, "a", encoding="utf-8")
    if new:
        fout.write(HEADER + "\n")
    lock = threading.Lock()
    stop = {"msg": None}
    cnt = {"n": 0, "ok": 0, "nf": 0, "err": 0}
    shown = []
    t0 = time.time()

    def work(item):
        if stop["msg"]:
            return
        iid, gu, road, bon, bu, name = item
        r = lookup(caller, mode, boxes, gu, road, int(bon), int(bu))
        with lock:
            if stop["msg"]:
                return
            if r[0] == "STOP":
                stop["msg"] = r[1]
                return
            if r[0] == "error":
                cnt["err"] += 1
                if len(shown) < 5 and r[1] not in shown:
                    shown.append(r[1])
                    print(f"오류 예({name}): {r[1]}")
                if cnt["ok"] + cnt["nf"] == 0 and cnt["err"] >= 30:
                    stop["msg"] = "처음 30곳이 모두 오류라 멈춥니다. 위의 '오류 예'가 보이게 화면을 캡처해서 Claude에게 보내 주세요."
                return                  # 오류 줄은 적지 않는다(다시 실행하면 다시 묻는다)
            fout.write(f"{iid},{r[0]},{r[1]},{r[2]}\n")
            fout.flush()
            cnt["ok" if r[0] == "ok" else "nf"] += 1
            n = cnt["ok"] + cnt["nf"] + cnt["err"]
            if len(items) <= 50:
                print(f"{'찾음' if r[0] == 'ok' else '못 찾음'}: {name} ({gu} {road} {bon}{'-' + str(bu) if bu else ''})")
            elif n % 100 == 0:
                left = (time.time() - t0) / n * (len(todo) - n)
                print(f"{n:,}/{len(todo):,} — 찾음 {cnt['ok']:,}, 못 찾음 {cnt['nf']:,}, 오류 {cnt['err']:,}, 남은 시간 약 {left / 60:.0f}분")

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(work, todo))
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
