"""좌표 준비 모듈 단위 테스트: 지하철역 정리(stations), 지면 높이 추정(dem), 학교 위치(schools), 표준데이터 응답.

네트워크와 원본 파일을 쓰지 않는다. 좌표·높이는 로직 검증용으로 만든 값이다.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from data_pipeline.api_client import ApiAuthError, parse_json_response
from data_pipeline.dem import M_PER_DEG_LAT, M_PER_DEG_LON_EQ, Grid, estimate, ground_height
from data_pipeline.geo_fetch import fetch_school_pages, load_manifest, record
from data_pipeline.schools import build_schools
from data_pipeline.settings import load_config
from data_pipeline.stations import (
    attach_alt, base_name, chains, choose_coords, code_key, flag_issues, full_name, haversine_m, map_line,
)

CFG = load_config("geo")["stations"]
STEP = 0.01  # 경도 0.01도 ≈ 883m (북위 37.5도)


# ---------------------------------------------------------------- 이름·노선·역번호

@pytest.mark.parametrize(
    "raw,base,full",
    [
        ("잠실(송파구청)", "잠실", "잠실(송파구청)"),
        ("청량리역", "청량리", "청량리"),
        ("서울역(경의선)", "서울", "서울(경의선)"),
        ("역삼역", "역삼", "역삼"),
        (" 총신대입구 (이수) ", "총신대입구", "총신대입구(이수)"),
    ],
)
def test_station_names(raw, base, full):
    assert base_name(raw) == base
    assert full_name(raw) == full


def test_map_line_with_real_rules():
    rules = CFG["lines"]
    # 경원선은 역번호 범위로 경의중앙선과 1호선을 가른다 (앞 규칙이 먼저)
    assert map_line("경원선", "1010", rules) == "경의중앙선"
    assert map_line("경원선", "1003", rules) == "경의중앙선"
    assert map_line("경원선", "1015", rules) == "1호선"
    assert map_line("일산선", "1950", rules) == "3호선"
    assert map_line("분당선", "K210", rules) == "수인분당선"
    assert map_line("수도권  광역철도 8호선", "2828", rules) == "8호선"  # 공백 정리
    assert map_line("없는선", "0001", rules) is None


def test_code_key():
    assert code_key("D004") == ("D", 4)
    assert code_key("0124") == ("", 124)
    assert code_key("k210") == ("K", 210)
    assert code_key("K-1") is None
    assert code_key("") is None


def test_chains_split_on_gap_and_prefix():
    df = pd.DataFrame({
        "kric_line": ["A", "A", "A", "A", "A", "B", "B"],
        "code": ["0153", "0151", "0152", "0155", "D001", "0151", "0152"],
    })
    got = sorted(chains(df))
    assert got == sorted([[1, 2, 0], [3], [4], [5, 6]])


# ---------------------------------------------------------------- 좌표 고르기

def line_df(kric: list[tuple[float, float]], metro: list[tuple[float, float]]) -> pd.DataFrame:
    """동서로 이어진 한 노선(역번호 0101부터)에 두 자료의 좌표를 붙인다."""
    names = [f"역{i}" for i in range(len(kric))]
    df = pd.DataFrame({
        "line": "9호선",
        "name": names,
        "kric_line": "9호선",
        "code": [f"{101 + i:04d}" for i in range(len(kric))],
        "lat": [p[0] for p in kric],
        "lon": [p[1] for p in kric],
    })
    alt = pd.DataFrame({
        "line": "9호선",
        "name": names,
        "m_code": df["code"],
        "m_lat": [p[0] for p in metro],
        "m_lon": [p[1] for p in metro],
    })
    return attach_alt(df, alt)


def straight(n: int) -> list[tuple[float, float]]:
    return [(37.5, 127.0 + STEP * i) for i in range(n)]


def test_choose_metro_when_kric_copies_neighbor():
    # 철도데이터포털에서 3번째 역 좌표가 4번째 역 좌표로 잘못 들어간 경우 (5호선 마곡 사례와 같은 꼴)
    true = straight(5)
    kric = list(true)
    kric[2] = true[3]
    out = choose_coords(line_df(kric, true), CFG)
    assert out.at[2, "src"] == "seoul_metro"
    assert out.at[2, "chosen_lon"] == pytest.approx(true[2][1])
    assert (out.drop(index=2)["src"] == "kric").all()


def test_keep_kric_when_metro_is_wrong():
    # 서울교통공사 좌표가 엉뚱한 곳(용답·신답 사례와 같은 꼴)이면 철도데이터포털 좌표를 그대로 둔다
    true = straight(5)
    metro = list(true)
    metro[1] = (37.53, 127.05)
    out = choose_coords(line_df(true, metro), CFG)
    assert out.at[1, "gap_m"] > CFG["agree_m"]
    assert (out["src"] == "kric").all()
    assert out.at[1, "chosen_lat"] == pytest.approx(37.5)


def test_attach_alt_skips_ambiguous_names():
    df = line_df(straight(2), straight(2))
    alt = pd.DataFrame({
        "line": ["9호선", "9호선"], "name": ["역0", "역0"], "m_code": ["x", "y"],
        "m_lat": [37.5, 37.6], "m_lon": [127.0, 127.1],
    })
    out = attach_alt(df[["line", "name", "kric_line", "code", "lat", "lon"]], alt)
    assert out["m_lat"].isna().all() and out["gap_m"].isna().all()


# ---------------------------------------------------------------- 확인 대상 표시

def flag_df(rows: list[dict]) -> pd.DataFrame:
    base = {"src": "kric", "gap_m": 0.0, "in_seoul": True, "kric_line": "X"}
    df = pd.DataFrame([{**base, **r} for r in rows])
    df["chosen_lat"], df["chosen_lon"] = df["lat"], df["lon"]
    return df


def test_flag_outside_bbox_and_unknown_line_are_excluded():
    df = flag_df([
        # 양원역 사례: 주소는 서울인데 좌표가 경북 봉화
        {"line": "경의중앙선", "name": "양원", "code": "1201", "lat": 36.9637, "lon": 129.0913},
        {"line": None, "name": "모르는역", "code": "9001", "lat": 37.5, "lon": 127.0, "kric_line": "없는선"},
        {"line": "2호선", "name": "보통", "code": "0201", "lat": 37.55, "lon": 126.95, "kric_line": "2호선"},
    ])
    out = flag_issues(df, CFG)
    assert list(out["status"]) == ["excluded", "excluded", "ok"]
    assert "서울 밖" in out.at[0, "note"]
    assert "없는선" in out.at[1, "note"]


def test_flag_duplicates_detour_transfer_and_fixed():
    p = straight(3)
    df = flag_df([
        # 같은 노선, 다른 이름, 30m 안 → 둘 다 확인 대상
        {"line": "2호선", "name": "가", "code": "0301", "lat": 37.6, "lon": 127.0, "kric_line": "2호선"},
        {"line": "2호선", "name": "나", "code": "0310", "lat": 37.6, "lon": 127.0003, "kric_line": "2호선"},
        # 노선 앞뒤 역을 잇는 길에서 크게 벗어난 가운데 역
        {"line": "3호선", "name": "앞", "code": "0401", "lat": p[0][0], "lon": p[0][1], "kric_line": "3호선"},
        {"line": "3호선", "name": "샘", "code": "0402", "lat": 37.55, "lon": p[1][1], "kric_line": "3호선"},
        {"line": "3호선", "name": "뒤", "code": "0403", "lat": p[2][0], "lon": p[2][1], "kric_line": "3호선"},
        # 이름이 같은 다른 노선 역이 1km 넘게 떨어짐
        {"line": "5호선", "name": "환승", "code": "0501", "lat": 37.45, "lon": 126.9, "kric_line": "5호선"},
        {"line": "6호선", "name": "환승", "code": "0601", "lat": 37.45, "lon": 126.915, "kric_line": "6호선"},
        # 서울교통공사 좌표로 바꾼 역
        {"line": "7호선", "name": "바꿈", "code": "0701", "lat": 37.65, "lon": 127.1, "kric_line": "7호선",
         "src": "seoul_metro", "gap_m": 820.0},
    ])
    out = flag_issues(df, CFG).set_index("name")
    assert out.at["가", "status"] == "review" and out.at["나", "status"] == "review"
    assert "같은 노선의 나역과" in out.at["가", "note"]
    assert out.at["샘", "status"] == "review" and "벗어남" in out.at["샘", "note"]
    assert out.at["앞", "status"] == "ok" and out.at["뒤", "status"] == "ok"
    assert (out.loc["환승", "status"] == "review").all()
    assert out.at["바꿈", "status"] == "fixed" and "820m" in out.at["바꿈", "note"]


def test_haversine_scale():
    d = float(haversine_m(37.5, 127.0, 37.5, 127.0 + STEP))
    assert d == pytest.approx(883, abs=3)


# ---------------------------------------------------------------- 지면 높이

def test_ground_height_ignores_buildings():
    rng = np.random.default_rng(0)
    x, y = np.meshgrid(np.arange(-150, 151, 25.0), np.arange(-150, 151, 25.0))
    x, y = x.ravel(), y.ravel()
    keep = x * x + y * y <= 150 ** 2
    x, y = x[keep], y[keep]
    ground = 20 + 0.05 * x - 0.03 * y
    z = ground.copy()
    roofs = rng.random(z.size) < 0.4
    z[roofs] += rng.uniform(8, 40, roofs.sum())  # 건물·나무
    g, used = ground_height(x, y, z, tol_m=1.0, iterations=8, min_cells=12)
    assert g == pytest.approx(20.0, abs=0.05)
    assert used == (~roofs).sum()


def test_ground_height_needs_enough_cells():
    x = y = z = np.zeros(5)
    assert ground_height(x, y, z, min_cells=12) == (None, 5)


def plane_grid(center=(37.5, 127.0), size=80, step=1 / 3600) -> Grid:
    lat0 = center[0] + step * size / 2
    lon0 = center[1] - step * size / 2
    rows, cols = np.meshgrid(np.arange(size), np.arange(size), indexing="ij")
    lat = lat0 - rows * step
    lon = lon0 + cols * step
    north = (lat - center[0]) * M_PER_DEG_LAT
    east = (lon - center[1]) * M_PER_DEG_LON_EQ * math.cos(math.radians(center[0]))
    vals = (15 + 0.04 * north + 0.02 * east).astype(np.float32)
    vals[::3, ::2] += 25  # 건물
    vals[0, 0] = np.nan
    vals[1, 1] = -32768
    return Grid(values=vals, lon0=lon0, lat0=lat0, dlon=step, dlat=step)


def test_grid_point_cells_and_estimate():
    grid = plane_grid()
    cfg = load_config("geo")["dem"]["ground"]
    got = estimate(grid, 37.5, 127.0, cfg)
    assert got["ground_m"] == pytest.approx(15.0, abs=0.1)
    assert got["cells"] > got["cells_used"] >= cfg["min_cells"]
    r, c = (int(round(v)) for v in grid.index(37.5, 127.0))
    assert got["dsm_m"] == pytest.approx(float(grid.values[r, c]), abs=0.05)
    # 빈 값(NaN, -32768)은 칸에서 빠지고, 격자 밖은 None
    corner = (grid.lat0 - grid.dlat, grid.lon0 + grid.dlon)
    assert grid.point(*corner) is None
    _, _, z = grid.cells(grid.lat0, grid.lon0, 60)
    assert np.isfinite(z).all() and (z > -100).all()
    assert grid.point(36.0, 127.0) is None


# ---------------------------------------------------------------- 학교 위치·표준데이터 응답

def school(**kw) -> dict:
    row = {
        "schoolId": "B000001", "schoolNm": "가나초등학교", "schoolSe": "초등학교", "fondType": "공립", "bnhhSe": "본교",
        "operSttus": "운영", "rdnmadr": "서울특별시 성북구 가나로 1", "lnmadr": "서울특별시 성북구 가동 1",
        "latitude": "37.6", "longitude": "127.02", "edcSportNm": "서울특별시성북강북교육지원청",
        "referenceDate": "2026-10-01", "insttNm": "한국교육시설안전원",
    }
    row.update(kw)
    return row


def test_build_schools_filters_and_sorts():
    rows = [
        school(schoolId="H1", schoolNm="다고등학교", schoolSe="고등학교"),
        school(schoolId="E2", schoolNm="나초등학교"),
        school(schoolId="E1", schoolNm="가초등학교", rdnmadr="", lnmadr="서울특별시 노원구 상계동 1"),
        school(schoolId="M1", schoolNm="라중학교", schoolSe="중학교"),
        school(schoolId="X1", rdnmadr="경기도 성남시 1", lnmadr="경기도 성남시 1"),   # 서울 아님
        school(schoolId="X2", schoolSe="특수학교"),                                   # 고르지 않은 학교급
        school(schoolId="X3", operSttus="폐(원)교"),                                   # 운영 안 함
        school(schoolId="X4", latitude="", longitude=""),                              # 좌표 없음
    ]
    keep = load_config("geo")["schools"]["keep"]
    out = build_schools(rows, keep)
    assert list(out["school_id"]) == ["E1", "E2", "M1", "H1"]
    assert list(out["level_key"]) == ["elementary", "elementary", "middle", "high"]
    assert out.at[0, "jibun_address"].startswith("서울특별시 노원구")
    assert out["lat"].dtype.kind == "f"


def test_parse_json_standard_data_without_response_wrapper():
    body = {"items": [{"schoolId": "B1"}], "totalCount": 1, "pageNo": "1", "numOfRows": "1000"}
    ok = json.dumps({"header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"}, "body": body}).encode()
    assert parse_json_response(ok, 200) == body
    nodata = json.dumps({"header": {"resultCode": "03", "resultMsg": "NODATA_ERROR"}}).encode()
    assert parse_json_response(nodata, 200) == {}
    bad_key = json.dumps({"header": {"resultCode": "30", "resultMsg": "SERVICE_KEY_IS_NOT_REGISTERED_ERROR"}}).encode()
    with pytest.raises(ApiAuthError):
        parse_json_response(bad_key, 200)


class FakeClient:
    def __init__(self, pages: list[dict]):
        self.pages = pages
        self.calls: list[dict] = []

    def get(self, kind, params, tag=""):
        self.calls.append(params)
        return self.pages[params["pageNo"] - 1]


def test_fetch_school_pages_handles_item_wrapper_and_stops_at_total():
    client = FakeClient([
        {"items": [{"id": 1}, {"id": 2}], "totalCount": "5"},
        {"items": {"item": [{"id": 3}, {"id": 4}]}, "totalCount": "5"},
        {"items": {"item": {"id": 5}}, "totalCount": "5"},
        {"items": [{"id": 99}], "totalCount": "5"},  # 부르면 안 되는 쪽
    ])
    rows, total, pages = fetch_school_pages(client, "school_std", 2)
    assert [r["id"] for r in rows] == [1, 2, 3, 4, 5]
    assert (total, pages) == (5, 3)
    assert client.calls[0] == {"pageNo": 1, "numOfRows": 2, "type": "json"}


def test_manifest_record(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    man = tmp_path / "manifest.json"
    entry = record("x/a.bin", "https://example.invalid/a", f, {"note": "t"}, manifest_path=man)
    assert entry["bytes"] == 3
    assert entry["sha256"] == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert load_manifest(man)["x/a.bin"]["note"] == "t"
