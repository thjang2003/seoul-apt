"""공동주택 단지 정보(K-apt, kaptCode)와 실거래 단지(aptSeq) 연결.

두 자료에 함께 쓰이는 단지 번호가 없어 주소로 잇는다.
- 실거래: 법정동코드·지번(본번·부번)·도로명주소(동마다 건물번호가 다를 수 있어 단지별로 모두 모음)·단지명·건축년도
- K-apt: 법정동코드·법정동주소(지번)·대표 도로명주소·단지명·사용승인일

순서 (앞 단계에서 정해진 단지는 다시 보지 않는다)
1. 도로명: 같은 구 + 도로명 + 건물 본번·부번이 실거래 단지의 도로명주소 중 하나와 같음
2. 지번: 같은 법정동 + 본번·부번
3. 본번: 같은 법정동 + 본번이 같고 이름이 비슷함 (부번이 다른 필지에 걸친 단지)
4. 이름: 같은 법정동 + 이름이 매우 비슷하고(0.8 이상, 짧은 쪽 이름이 4자 미만이면 포함 관계 가산 없이, 앞에 붙은 법정동 이름을
   뗀 뒤에도 0.8 이상) 준공연도 차이 2년 이하
후보가 여럿이면 임대 단지보다 분양·혼합 단지를, 이름이 더 비슷한 단지를, 준공연도가 가까운 단지를 고른다.
검증: 어느 단계든 준공연도가 3년 넘게 차이 나면 이름이 (표기를 맞춘 뒤) 똑같을 때만 잇는다.
      재건축 전 단지가 같은 주소의 새 단지와 이어지는 것을 막는다(예: 자양 1981년 ↔ 자양하늘채베르 2023년).
      본번·이름 단계에서는 두 이름의 차수·단지 번호가 서로 다르면 잇지 않는다(예: 래미안서초3차 ↔ 래미안서초7차).
      같은 동의 이웃한 차수 단지는 이름이 거의 같아 유사도만으로는 구분되지 않는다. 도로명·지번 단계는 주소가 같으므로
      번호가 달라도 잇는다(은평뉴타운처럼 실거래와 K-apt의 단지 번호 체계가 다르거나, 여러 차수를 한 관리 단위로 묶은 경우).
      본번·이름 단계는 모든 단지의 도로명·지번 단계가 끝난 뒤에 한다. 이때 이미 주소로 다른 실거래 단지와 이어진 K-apt 단지에는
      그 실거래 단지와 기본 이름(지번·동·차수를 뺀 이름)이 같거나 K-apt 이름과 매우 비슷할 때(0.85 이상)만 더 잇는다
      (예: 롯데캐슬(1057-1) → 양천롯데캐슬은 롯데캐슬(1057-0)과 기본 이름이 같아 잇고, 목동진흥 → 목동효성아파트는 잇지 않음).

세대수: 고른 단지에, 같은 도로명주소로 따로 등록된 임대 단지(예: 돈암한신한진 + 동소문한진임대)의 세대수를 더한다.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

import pandas as pd

from .kapt import KaptStore, build_kapt_table

METHOD_ORDER = ("road", "jibun", "bonbun", "name")

# 같은 브랜드를 다르게 적는 경우 (표기만 맞춘다)
_NAME_SUBS = [
    (r"e[-\s]?편한세상", "이편한세상"),
    (r"이-편한세상", "이편한세상"),
    ("레미안", "래미안"),
    ("e-", "이"),
    ("sk뷰", "에스케이뷰"),
    ("sk", "에스케이"),
    ("lg", "엘지"),
    ("gs", "지에스"),
    ("hdc", "에이치디씨"),
    ("dmc", "디엠씨"),
]


def norm_name(name) -> str:
    """비교용 단지명: 소문자, 공백·기호·'아파트' 제거, 브랜드 표기 통일."""
    if name is None or (isinstance(name, float) and pd.isna(name)):
        return ""
    s = str(name).lower()
    for pat, rep in _NAME_SUBS:
        s = re.sub(pat, rep, s)
    s = s.replace("아파트", "")
    return re.sub(r"[\s\-·.,()\[\]{}'\"&~_/]", "", s)


def name_sim(a, b, min_contain: int = 2) -> float:
    """단지명 유사도 0~1. 한쪽(min_contain자 이상)이 다른 쪽에 통째로 들어 있으면 0.9 이상."""
    x, y = norm_name(a), norm_name(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    ratio = SequenceMatcher(None, x, y).ratio()
    if min(len(x), len(y)) >= min_contain and (x in y or y in x):
        ratio = max(ratio, 0.9)
    return ratio


def strip_area(name, umd_name) -> str:
    """비교용 단지명에서 앞에 붙은 법정동 이름을 뗀다 (예: '등촌동성원' → '성원', '신정숲속마을' → '숲속마을').

    법정동 이름은 '보문동3가' → '보문동3가', '보문동', '보문' 순으로 맞춰 본다. 떼고 남는 글자가 없거나 '동'·'3가'뿐이면 그대로 둔다.
    """
    s = norm_name(name)
    u = norm_name(umd_name)
    if not s or not u:
        return s
    variants = [u, re.sub(r"\d*가$", "", u)]
    variants.append(re.sub(r"동$", "", variants[-1]))
    for v in variants:
        rest = s[len(v):] if len(v) >= 2 and s.startswith(v) else ""
        if rest and not re.fullmatch(r"동|\d*가", rest):
            return rest
    return s


# 이름 단계(주소가 맞지 않을 때)에서 포함 관계를 인정하는 짧은 쪽 이름의 최소 글자 수.
# '하이' ⊂ '신당약수하이츠', '봉천동' ⊂ '봉천동아제2'처럼 짧은 이름은 우연히 들어 있는 경우가 많다
NAME_STEP_MIN_CONTAIN = 4


def phase_numbers(name) -> frozenset[int]:
    """단지명 속 차수·단지 번호 (예: '래미안서초3차' → {3}, '현대(1,2차)' → {1, 2}).

    괄호 안이 차수·단지가 아니면(지번 '(343)', 동 범위 '(101동~103동)') 지우고, 블록 번호(BL1-14)·동 번호와
    100 이상의 수(지번 등)는 뺀다.
    """
    if name is None or (isinstance(name, float) and pd.isna(name)):
        return frozenset()
    s = str(name)
    s = re.sub(r"\(([^)]*)\)", lambda m: m.group(0) if re.search(r"차|단지", m.group(1)) else " ", s)
    s = re.sub(r"BL\s*[\d-]+", " ", s, flags=re.I)
    s = re.sub(r"\d+\s*동", " ", s)
    return frozenset(int(x) for x in re.findall(r"\d+", s) if int(x) < 100)


def phase_conflict(a, b) -> bool:
    """두 이름에 모두 차수·단지 번호가 있고 겹치는 번호가 없으면 True."""
    x, y = phase_numbers(a), phase_numbers(b)
    return bool(x) and bool(y) and not (x & y)


# 주소로 이미 다른 실거래 단지와 이어진 K-apt 단지에 본번·이름 단계로 더 이을 때 필요한 이름 유사도
CLAIMED_MIN_SIM = 0.85


def base_name(name) -> str:
    """지번·동·차수·단지 번호를 뺀 단지명 (예: '롯데캐슬(1057-1)' → '롯데캐슬', '풍림아이원2차201동' → '풍림아이원')."""
    if name is None or (isinstance(name, float) and pd.isna(name)):
        return ""
    s = re.sub(r"\([^)]*\)", " ", str(name))
    s = re.sub(r"BL\s*[\d-]+", " ", s, flags=re.I)
    s = re.sub(r"제?\s*\d+\s*(차|단지|동)?", " ", s)
    return norm_name(s)


def same_base(a, b) -> bool:
    """두 실거래 단지명이 지번·동·차수만 다른 같은 이름인가 (한 단지가 지번별로 나뉘어 신고된 경우)."""
    x, y = base_name(a), base_name(b)
    if not x or not y:
        return False
    return x == y or (len(x) >= 2 and len(y) >= 2 and (x in y or y in x))


def _mode(s: pd.Series):
    s = s.dropna()
    if s.empty:
        return pd.NA
    return s.mode().iloc[0]


def trade_directory(trades: pd.DataFrame) -> pd.DataFrame:
    """정제된 매매 거래 → 단지(apt_id)별 대표값(최빈값)과 도로명주소·지번 집합."""
    cols = ["apt_id", "sgg_cd", "umd_cd", "apt_name", "bonbun", "bubun", "road_name", "road_bonbun", "road_bubun", "build_year"]
    df = trades[[c for c in cols if c in trades.columns]].copy()
    g = df.groupby("apt_id", sort=False)
    out = g.agg(
        sgg_cd=("sgg_cd", _mode), umd_cd=("umd_cd", _mode), apt_name=("apt_name", _mode),
        bonbun=("bonbun", _mode), bubun=("bubun", _mode), build_year=("build_year", _mode),
        n_trades=("apt_id", "size"),
    )
    road = df.dropna(subset=["road_name", "road_bonbun"])
    road = road[road["road_name"].astype(str).str.strip() != ""]
    out["roads"] = road.groupby("apt_id").apply(
        lambda x: sorted({(str(r), int(b), int(0 if pd.isna(u) else u)) for r, b, u in zip(x["road_name"], x["road_bonbun"], x["road_bubun"])}),
        include_groups=False,
    )
    lots = df.dropna(subset=["bonbun"])
    out["lots"] = lots.groupby("apt_id").apply(
        lambda x: sorted({(int(b), int(0 if pd.isna(u) else u)) for b, u in zip(x["bonbun"], x["bubun"])}),
        include_groups=False,
    )
    for col in ("roads", "lots"):
        out[col] = out[col].apply(lambda v: v if isinstance(v, list) else [])
    return out.reset_index()


def _year(use_date) -> int | None:
    if use_date is None or (isinstance(use_date, float) and pd.isna(use_date)):
        return None
    text = str(use_date).strip()
    return int(text[:4]) if len(text) >= 4 and text[:4].isdigit() else None


def match_kapt(directory: pd.DataFrame, kapt: pd.DataFrame) -> pd.DataFrame:
    """실거래 단지마다 K-apt 단지 하나를 고른다. 못 찾은 단지는 결과에 없다.

    결과 컬럼: apt_id, kapt_code, method(road/jibun/bonbun/name), name_sim, year_diff,
              households(고른 단지 + 같은 도로명주소의 임대 단지), rental_added(더한 임대 세대수)
    """
    if directory.empty or kapt.empty:
        return pd.DataFrame(columns=["apt_id", "kapt_code", "method", "name_sim", "year_diff", "households", "rental_added"])
    k = kapt.copy()
    k["year"] = k["use_date"].map(_year)
    k["is_rental"] = k["sale_type"].eq("임대")
    recs = k.to_dict("records")

    by_road: dict[tuple, list[dict]] = {}
    by_lot: dict[tuple, list[dict]] = {}
    by_bon: dict[tuple, list[dict]] = {}
    by_umd: dict[tuple, list[dict]] = {}
    for r in recs:
        sgg, umd = r["sgg_cd"], r["umd_cd"]
        if r.get("road_name") and not pd.isna(r.get("road_bonbun")):
            by_road.setdefault((sgg, r["road_name"], int(r["road_bonbun"]), int(r["road_bubun"] or 0)), []).append(r)
        if umd and not pd.isna(r.get("bonbun")):
            by_lot.setdefault((sgg, umd, int(r["bonbun"]), int(r["bubun"] or 0)), []).append(r)
            by_bon.setdefault((sgg, umd, int(r["bonbun"])), []).append(r)
        if umd:
            by_umd.setdefault((sgg, umd), []).append(r)

    def rank(cands: list[dict], name, year) -> list[tuple]:
        scored = []
        for c in cands:
            sim = name_sim(name, c["kapt_name"])
            ydiff = abs(year - c["year"]) if year is not None and c["year"] is not None else None
            scored.append((c["is_rental"], -sim, ydiff if ydiff is not None else 99, c["kapt_code"], c, sim, ydiff))
        scored.sort(key=lambda t: t[:4])
        return scored

    def candidates(d: dict, method: str) -> list[dict]:
        sgg, umd = d["sgg_cd"], d["umd_cd"]
        if method == "road":
            cands = [c for road in d["roads"] for c in by_road.get((sgg, *road), [])]
        elif method == "jibun":
            cands = [c for lot in d["lots"] for c in by_lot.get((sgg, umd, *lot), [])]
        elif method == "bonbun":
            cands = [c for lot in d["lots"] for c in by_bon.get((sgg, umd, lot[0]), [])]
        else:
            cands = by_umd.get((sgg, umd), [])
        return list({id(c): c for c in cands}.values())

    def pick(d: dict, methods: tuple[str, ...], claimed: dict[str, list[str]]):
        name = d["apt_name"]
        year = None if pd.isna(d["build_year"]) else int(d["build_year"])
        for method in methods:
            cands = candidates(d, method)
            if not cands:
                continue
            for is_rental, _, _, _, c, sim, ydiff in rank(cands, name, year):
                if ydiff is not None and ydiff > 3 and sim < 1.0:
                    continue  # 재건축 전후 등 다른 단지일 가능성이 크다
                if method in ("road", "jibun"):
                    return method, c, sim, ydiff
                if phase_conflict(name, c["kapt_name"]):
                    continue  # 같은 동의 다른 차수 단지 (예: 래미안서초3차 ↔ 래미안서초7차)
                if method == "bonbun":
                    ok = sim >= 0.6 or (sim >= 0.4 and ydiff is not None and ydiff <= 1)
                else:
                    strict = name_sim(name, c["kapt_name"], min_contain=NAME_STEP_MIN_CONTAIN)
                    # 법정동 이름을 뗀 뒤에도 비슷해야 한다 ('등촌동+성원' ↔ '등촌+동성'처럼 동 이름이 겹친 우연을 거른다)
                    bare = name_sim(strip_area(name, c.get("umd_name")), strip_area(c["kapt_name"], c.get("umd_name")),
                                    min_contain=NAME_STEP_MIN_CONTAIN)
                    ok = strict >= 0.8 and bare >= 0.8 and ydiff is not None and ydiff <= 2
                others = claimed.get(c["kapt_code"])
                if ok and others and sim < CLAIMED_MIN_SIM and not any(same_base(name, o) for o in others):
                    ok = False  # 주소로 이미 다른 실거래 단지와 이어진 K-apt 단지: 이웃한 다른 단지일 가능성이 크다
                if ok:
                    return method, c, sim, ydiff
        return None

    # 1차: 주소(도로명·지번)로 잇는다. 2차: 남은 단지를 본번·이름으로 잇는다(1차에서 이어진 K-apt 단지는 더 엄격하게)
    records = directory.to_dict("records")
    picked: dict[int, tuple] = {}
    for i, d in enumerate(records):
        got = pick(d, ("road", "jibun"), {})
        if got:
            picked[i] = got
    claimed: dict[str, list[str]] = {}
    for i, (_, c, _, _) in picked.items():
        claimed.setdefault(c["kapt_code"], []).append(records[i]["apt_name"])
    for i, d in enumerate(records):
        if i not in picked:
            got = pick(d, ("bonbun", "name"), claimed)
            if got:
                picked[i] = got

    rows = []
    for i, d in enumerate(records):
        chosen = picked.get(i)
        if not chosen:
            continue
        method, c, sim, ydiff = chosen
        hh = c["households"] if not pd.isna(c["households"]) and c["households"] > 0 else None
        rental = 0
        if not c["is_rental"] and c.get("road_name") and not pd.isna(c.get("road_bonbun")):
            key = (c["sgg_cd"], c["road_name"], int(c["road_bonbun"]), int(c["road_bubun"] or 0))
            for o in by_road.get(key, []):
                if o["kapt_code"] != c["kapt_code"] and o["is_rental"] and not pd.isna(o["households"]):
                    rental += int(o["households"])
        rows.append({
            "apt_id": d["apt_id"], "kapt_code": c["kapt_code"], "method": method,
            "name_sim": round(sim, 3), "year_diff": ydiff,
            "households": (hh + rental) if hh is not None else None, "rental_added": rental,
        })
    out = pd.DataFrame(rows)
    out["households"] = out["households"].astype("Int64")
    out["year_diff"] = out["year_diff"].astype("Int64")
    return out


# 전용면적별 세대수 점검: 실거래가 이만큼 있고, 85㎡ 초과 비중이 이만큼 넘게 어긋나면 그 단지의 면적대 값을 쓰지 않는다
AREA_CHECK_MIN_TRADES = 10
AREA_CHECK_MAX_GAP = 0.5


def area_band_conflict(trades: pd.DataFrame, table: pd.DataFrame) -> pd.Series:
    """K-apt 전용면적별 세대수가 실거래 면적과 크게 어긋나는 단지 (True).

    K-apt의 85㎡ 초과 세대 비중과 실거래(수집 기간 전체) 85㎡ 초과 거래 비중의 차이가 AREA_CHECK_MAX_GAP을 넘을 때.
    예: 은마(전용 76·84㎡)가 K-apt에 85~135㎡ 4,400세대로 등록돼 있다. 공급면적으로 입력한 것으로 보인다.
    """
    cols = ["hh_le60", "hh_60_85", "hh_85_135", "hh_gt135"]
    if table.empty or "area_m2" not in trades.columns or not set(cols) <= set(table.columns):
        return pd.Series(False, index=table.index)
    area = trades.dropna(subset=["area_m2"]).groupby("apt_id")["area_m2"]
    t = pd.DataFrame({"n": area.size(), "big": area.apply(lambda s: float((s > 85).mean()))})
    bands = table[cols].astype("float64")
    total = bands.sum(axis=1, min_count=1)
    k_big = (bands["hh_85_135"].fillna(0) + bands["hh_gt135"].fillna(0)) / total.where(total > 0)
    j = table[["apt_id"]].join(t, on="apt_id")
    gap = (k_big - j["big"]).abs()
    return ((j["n"] >= AREA_CHECK_MIN_TRADES) & (gap > AREA_CHECK_MAX_GAP)).fillna(False).astype(bool)


def complex_table(trades: pd.DataFrame, kapt: pd.DataFrame, as_of: pd.Timestamp | None = None) -> tuple[pd.DataFrame, dict]:
    """실거래 단지(apt_id)별 공동주택 단지 정보와 연결 통계.

    반환 표 컬럼: apt_id, kapt_code, kapt_name, method, name_sim, year_diff,
      hh(세대수, 같은 도로명주소 임대 포함), hh_rental(더한 임대 세대수), hh_own(고른 단지 세대수),
      households_from_ho(세대수가 0으로 등록돼 호수를 쓴 단지), ab_conflict(전용면적별 세대수가 실거래 면적과 크게 어긋남),
      dong_cnt, top_floor, use_date, hh_le60·hh_60_85·hh_85_135·hh_gt135, parking, sale_type, heat_type,
      hall_type, apt_type, builder, subway_line, subway_station, subway_walk, bus_walk, fetched_at
    통계: 실거래 단지 수, 연결 수, 방법별 수, 최근 12개월 거래가 있는 단지 중 연결 비율과 거래 수 기준 비율
    """
    directory = trade_directory(trades)
    m = match_kapt(directory, kapt)
    k = kapt.rename(columns={"households": "hh_own"})
    keep = ["kapt_code", "kapt_name", "hh_own", "households_from_ho", "dong_cnt", "top_floor", "use_date", "hh_le60", "hh_60_85",
            "hh_85_135", "hh_gt135", "parking", "sale_type", "heat_type", "hall_type", "apt_type", "builder",
            "subway_line", "subway_station", "subway_walk", "bus_walk", "fetched_at"]
    out = m.rename(columns={"households": "hh", "rental_added": "hh_rental"}).merge(
        k[[c for c in keep if c in k.columns]], on="kapt_code", how="left")
    out["ab_conflict"] = area_band_conflict(trades, out)
    stats = {
        "complexes": int(len(directory)),
        "matched": int(len(out)),
        "methods": {meth: int((out["method"] == meth).sum()) for meth in METHOD_ORDER},
        "with_households": int(out["hh"].notna().sum()),
        "area_conflicts": int(out["ab_conflict"].sum()),
    }
    if as_of is not None and "deal_date" in trades.columns:
        start = pd.Timestamp(as_of) - pd.DateOffset(months=12)
        recent = trades[(trades["deal_date"] > start) & (trades["deal_date"] <= pd.Timestamp(as_of))]
        per = recent.groupby("apt_id").size()
        hit = per.index.isin(out.loc[out["hh"].notna(), "apt_id"])
        stats["recent_complexes"] = int(len(per))
        stats["recent_with_households"] = int(hit.sum())
        stats["recent_trade_share"] = round(float(per[hit].sum() / per.sum()), 4) if per.sum() else None
    return out, stats


def load_complexes(trades: pd.DataFrame, as_of: pd.Timestamp | None = None, store: KaptStore | None = None):
    """data/raw/kapt 원본으로 complex_table을 만든다. 원본이 없으면 (None, None)."""
    kapt = build_kapt_table(store or KaptStore())
    if kapt.empty:
        return None, None
    return complex_table(trades, kapt, as_of)
