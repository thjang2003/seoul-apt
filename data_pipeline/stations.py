"""지하철역 좌표 정리 (역세권·언덕 지표 준비). 규칙과 결과는 docs/geo_ref.md

자료
- 철도데이터포털 표준데이터(KRIC, 전 노선). 노선명은 선로 이름(경원선 등)이라 config/geo.yaml의 lines 규칙으로
  이용자가 아는 노선 이름(1호선, 경의중앙선 …)으로 바꾼다.
- 서울교통공사 1~8호선, 9호선 2~3단계 좌표: 같은 역의 좌표를 견주는 데 쓴다.

정리 순서
1. 주소가 서울이거나 서울 둘레 상자(bbox) 안에 있는 역만 남긴다. 같은 노선명·역번호가 두 줄이면(같은 역, 이름만 다름) 하나만 둔다.
2. 노선 이름을 바꾸고 역 이름을 짧게 만든다(괄호와 끝의 '역'을 뗌).
3. 서울교통공사 자료와 (노선, 역 이름)으로 짝짓는다. 두 좌표가 agree_m 안이면 KRIC 좌표를 쓴다.
4. 더 멀면 두 좌표를 후보로 두고, 역번호가 이어지는 같은 노선의 역들을 차례로 잇는 길이가 가장 짧은 조합을 고른다.
   이웃 역이 min_gap_m보다 가까우면 큰 벌점을 준다(두 역이 같은 좌표로 잘못 들어간 경우).
5. 확인 대상 표시: 주소는 서울인데 좌표가 상자 밖(좌표를 쓰지 않음), 같은 노선에서 이름이 다른 역이 dup_m 안,
   앞뒤 역을 잇는 길에서 크게 벗어남, 이름이 같은 다른 노선 역과 transfer_far_m보다 멂.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

EARTH_R = 6_371_000.0
PENALTY_M = 100_000.0   # 이웃 역이 너무 가까운 조합에 주는 벌점 (거리 m 단위)


# ---------------------------------------------------------------- 기본 함수

def haversine_m(lat1, lon1, lat2, lon2):
    """두 점 사이 거리(m). 배열도 된다."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(np.asarray(lon2) - np.asarray(lon1))
    h = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * EARTH_R * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def base_name(name: str) -> str:
    """역 이름을 짝짓기용으로 줄인다: '잠실(송파구청)' → '잠실', '청량리역' → '청량리', '서울역(경의선)' → '서울'."""
    s = re.sub(r"\(.*?\)", "", str(name or ""))
    s = re.sub(r"\s+", "", s)
    return s[:-1] if s.endswith("역") and len(s) > 1 else s


def full_name(name: str) -> str:
    """표시용 이름: 괄호 설명은 두고 이름 끝의 '역'만 뗀다. '서울역(경의선)' → '서울(경의선)'."""
    s = re.sub(r"\s+", "", str(name or ""))
    s = re.sub(r"(?<=.)역(?=\(|$)", "", s)
    return s


def norm_line(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def map_line(kric_line: str, code: str, rules: list[dict]) -> str | None:
    """선로 이름 + 역번호 → 이용자가 아는 노선 이름. 맞는 규칙이 없으면 None."""
    kl = norm_line(kric_line)
    for r in rules:
        if norm_line(r["kric"]) != kl:
            continue
        if "codes" in r:
            lo, hi = r["codes"]
            if not (str(lo) <= str(code) <= str(hi)):
                continue
        return r["line"]
    return None


def code_key(code: str) -> tuple[str, int] | None:
    """역번호를 (앞 글자, 숫자)로 나눈다: 'D004' → ('D', 4), '0124' → ('', 124). 숫자가 없으면 None."""
    m = re.fullmatch(r"([A-Za-z]*)(\d+)", str(code or "").strip())
    if not m:
        return None
    return m.group(1).upper(), int(m.group(2))


def in_bbox(lat, lon, bb: dict):
    return (lat >= bb["lat_min"]) & (lat <= bb["lat_max"]) & (lon >= bb["lon_min"]) & (lon <= bb["lon_max"])


# ---------------------------------------------------------------- 읽기

def load_kric(path: Path, cfg: dict) -> pd.DataFrame:
    """철도데이터포털 표준데이터에서 서울 둘레의 역을 읽는다."""
    raw = pd.read_excel(path, dtype=str)
    df = pd.DataFrame({
        "code": raw["역번호"].str.strip(),
        "kric_name": raw["역사명"].str.strip(),
        "kric_line": raw["노선명"].map(norm_line),
        "lat": pd.to_numeric(raw["역위도"], errors="coerce"),
        "lon": pd.to_numeric(raw["역경도"], errors="coerce"),
        "operator": raw["운영기관명"].fillna("").str.strip(),
        "address": raw["역사도로명주소"].fillna("").str.strip(),
        "ref_date": raw["데이터기준일자"].fillna("").str[:10],
    })
    bb = cfg["bbox"]
    df["in_seoul"] = df["address"].str.startswith("서울")
    df["in_bbox"] = in_bbox(df["lat"], df["lon"], bb).fillna(False)
    df = df[df["in_seoul"] | df["in_bbox"]].copy()
    # 같은 노선명·역번호가 두 줄이면 같은 역이다(예: 7호선 '이수'와 '총신대입구(이수)'). 먼저 나온 줄을 둔다
    df = df.drop_duplicates(["kric_line", "code"], keep="first")
    df["line"] = [map_line(l, c, cfg["lines"]) for l, c in zip(df["kric_line"], df["code"])]
    df["name"] = df["kric_name"].map(base_name)
    df["full_name"] = df["kric_name"].map(full_name)
    return df.reset_index(drop=True)


def load_metro(path: Path, encoding: str = "cp949") -> pd.DataFrame:
    """서울교통공사 1~8호선(또는 9호선 2~3단계) 좌표 파일."""
    raw = pd.read_csv(path, encoding=encoding, dtype=str)
    code_col = next(c for c in raw.columns if "역번호" in c)
    return pd.DataFrame({
        "line": raw["호선"].str.strip() + "호선",
        "name": raw["역명"].map(base_name),
        "m_code": raw[code_col].str.strip(),
        "m_lat": pd.to_numeric(raw["위도"], errors="coerce"),
        "m_lon": pd.to_numeric(raw["경도"], errors="coerce"),
    })


# ---------------------------------------------------------------- 정리

def attach_alt(df: pd.DataFrame, alt: pd.DataFrame) -> pd.DataFrame:
    """KRIC 역에 서울교통공사 좌표를 (노선, 역 이름)으로 붙인다. 서울교통공사 쪽에 같은 이름이 둘이면 붙이지 않는다."""
    alt = alt.drop_duplicates(["line", "name"], keep=False)
    out = df.merge(alt, on=["line", "name"], how="left")
    out.index = df.index
    out["gap_m"] = haversine_m(out["lat"], out["lon"], out["m_lat"], out["m_lon"])
    return out


def chains(df: pd.DataFrame) -> list[list[int]]:
    """같은 선로 이름에서 역번호가 1씩 이어지는 역들의 줄(행 번호 목록)."""
    out = []
    for _, g in df.groupby("kric_line", sort=False):
        keyed = [(code_key(c), i) for c, i in zip(g["code"], g.index)]
        keyed = sorted((k, i) for k, i in keyed if k is not None)
        cur: list[int] = []
        prev = None
        for k, i in keyed:
            if prev is not None and k[0] == prev[0] and k[1] == prev[1] + 1:
                cur.append(i)
            else:
                if cur:
                    out.append(cur)
                cur = [i]
            prev = k
        if cur:
            out.append(cur)
    return out


def _best_path(cands: list[list[tuple[float, float]]], min_gap: float) -> list[int]:
    """역마다 후보 좌표가 있을 때, 이웃끼리 거리 합(너무 가까우면 벌점)이 가장 작은 선택(동적 계획법)."""
    n = len(cands)
    cost = [0.0] * len(cands[0])
    back: list[list[int]] = []
    for t in range(1, n):
        new_cost, b = [], []
        for c in cands[t]:
            best, arg = math.inf, 0
            for j, p in enumerate(cands[t - 1]):
                d = float(haversine_m(p[0], p[1], c[0], c[1]))
                step = PENALTY_M if not math.isfinite(d) else d + (PENALTY_M if d < min_gap else 0.0)
                if cost[j] + step < best:
                    best, arg = cost[j] + step, j
            new_cost.append(best)
            b.append(arg)
        cost = new_cost
        back.append(b)
    pick = [int(np.argmin(cost))]
    for b in reversed(back):
        pick.append(b[pick[-1]])
    return list(reversed(pick))


def choose_coords(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """두 자료가 agree_m보다 멀리 어긋난 역은 노선을 따라 더 자연스러운 쪽 좌표를 고른다."""
    df = df.copy()
    df["src"] = "kric"
    df["chosen_lat"], df["chosen_lon"] = df["lat"], df["lon"]
    conflict = df["gap_m"] > cfg["agree_m"]
    for chain in chains(df):
        if not conflict.loc[chain].any() or len(chain) < 2:
            continue
        cands = []
        for i in chain:
            c = [(df.at[i, "lat"], df.at[i, "lon"])]
            if conflict.at[i]:
                c.append((df.at[i, "m_lat"], df.at[i, "m_lon"]))
            cands.append(c)
        pick = _best_path(cands, cfg["min_gap_m"])
        for i, k in zip(chain, pick):
            if k == 1:
                df.at[i, "src"] = "seoul_metro"
                df.at[i, "chosen_lat"], df.at[i, "chosen_lon"] = df.at[i, "m_lat"], df.at[i, "m_lon"]
    return df


def flag_issues(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """확인 대상을 표시한다. status: ok / fixed(서울교통공사 좌표로 바꿈) / review(확인 대상) / excluded(좌표 안 씀)."""
    df = df.copy()
    notes: dict[int, list[str]] = {i: [] for i in df.index}
    status = pd.Series("ok", index=df.index, dtype=object)
    status[df["src"] == "seoul_metro"] = "fixed"
    for i in df.index[df["src"] == "seoul_metro"]:
        notes[i].append(f"철도데이터포털 좌표가 서울교통공사 좌표와 {df.at[i, 'gap_m']:.0f}m 어긋나 노선을 따라 맞는 쪽(서울교통공사)을 씀")
    for i in df.index[(df["src"] == "kric") & (df["gap_m"] > cfg["agree_m"])]:
        notes[i].append(f"서울교통공사 좌표와 {df.at[i, 'gap_m']:.0f}m 어긋나 노선을 따라 맞는 쪽(철도데이터포털)을 씀")

    bb = cfg["bbox"]
    lat, lon = df["chosen_lat"], df["chosen_lon"]
    outside = df["in_seoul"] & ~in_bbox(lat, lon, bb).fillna(False)
    for i in df.index[outside]:
        notes[i].append(f"주소는 서울인데 좌표({lat[i]:.4f}, {lon[i]:.4f})가 서울 밖이라 쓰지 않음")
        status[i] = "excluded"
    no_line = df["line"].isna()
    for i in df.index[no_line]:
        notes[i].append(f"노선 이름 규칙에 없는 선로({df.at[i, 'kric_line']})")
        status[i] = "excluded"

    ok = status != "excluded"
    # 같은 노선에서 이름이 다른 역이 dup_m 안
    for _, g in df[ok].groupby("line"):
        idx = list(g.index)
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                i, j = idx[a], idx[b]
                if df.at[i, "name"] == df.at[j, "name"]:
                    continue
                d = float(haversine_m(lat[i], lon[i], lat[j], lon[j]))
                if d < cfg["dup_m"]:
                    for x, y in ((i, j), (j, i)):
                        notes[x].append(f"같은 노선의 {df.at[y, 'name']}역과 {d:.0f}m")
                        if status[x] == "ok":
                            status[x] = "review"
    # 노선 앞뒤 역에서 크게 벗어남
    det = cfg["detour"]
    for chain in chains(df):
        for k in range(1, len(chain) - 1):
            p, s, n = chain[k - 1], chain[k], chain[k + 1]
            if not (ok[p] and ok[s] and ok[n]):
                continue
            a = float(haversine_m(lat[p], lon[p], lat[s], lon[s]))
            b = float(haversine_m(lat[s], lon[s], lat[n], lon[n]))
            c = float(haversine_m(lat[p], lon[p], lat[n], lon[n]))
            if a + b - c > det["excess_m"] and (a + b) > det["ratio"] * max(c, 1.0):
                notes[s].append(f"앞뒤 역({df.at[p, 'name']}·{df.at[n, 'name']})을 잇는 길에서 {a + b - c:.0f}m 벗어남")
                if status[s] == "ok":
                    status[s] = "review"
    # 이름이 같은 다른 노선 역과 멂 (환승역 좌표 점검. 이름만 같은 다른 역일 수도 있다)
    for _, g in df[ok].groupby("name"):
        if g["line"].nunique() < 2:
            continue
        for i in g.index:
            others = g[g["line"] != g.at[i, "line"]]
            d = haversine_m(lat[i], lon[i], lat[others.index], lon[others.index])
            if len(d) and float(np.min(d)) > cfg["transfer_far_m"]:
                notes[i].append(f"이름이 같은 다른 노선 역과 가장 가까워도 {float(np.min(d)):.0f}m")
                if status[i] == "ok":
                    status[i] = "review"
    df["status"] = status
    df["note"] = [" · ".join(notes[i]) for i in df.index]
    return df


def build_stations(kric_path: Path, metro_paths: list[tuple[Path, str]], cfg: dict) -> pd.DataFrame:
    """정리한 역 표. 한 줄 = 노선 하나의 역 하나."""
    df = load_kric(kric_path, cfg)
    alt = pd.concat([load_metro(p, enc) for p, enc in metro_paths], ignore_index=True)
    df = attach_alt(df, alt)
    df = choose_coords(df, cfg)
    df = flag_issues(df, cfg)
    # 같은 노선·같은 이름이 두 줄이면(선로 이름만 다른 같은 역: 경원선·경의중앙선의 청량리 등) 하나만 둔다
    df = df.sort_values(["line", "name", "status"], key=lambda s: s.map({"ok": 0, "fixed": 1, "review": 2, "excluded": 3}) if s.name == "status" else s)
    df = df.drop_duplicates(["line", "name"], keep="first")
    keep_coords = df["status"] != "excluded"
    out = pd.DataFrame({
        "line": df["line"],
        "name": df["name"],
        "full_name": df["full_name"],
        "code": df["code"],
        "kric_line": df["kric_line"],
        "lat": df["chosen_lat"].where(keep_coords).round(6),
        "lon": df["chosen_lon"].where(keep_coords).round(6),
        "src": df["src"],
        "status": df["status"],
        "kric_lat": df["lat"].round(6),
        "kric_lon": df["lon"].round(6),
        "metro_gap_m": df["gap_m"].round(0),
        "in_seoul": df["in_seoul"],
        "address": df["address"],
        "ref_date": df["ref_date"],
        "note": df["note"],
    })
    return out.sort_values(["line", "code", "name"]).reset_index(drop=True)
