"""학군(초등학교 거리·학원 수)과 업무지구 접근성 계산 (v0.10)."""
import json

import numpy as np
import pandas as pd

from data_pipeline.academies import building_table, dong_from_detail, is_study_academy, normalize, parse_neis
from data_pipeline.commute import build_commute, closeness, load_paths, ride_seconds, station_times
from data_pipeline.school_zone import build_school_zone

M_LAT = 1 / 110_900          # 위도 1m ≈ 1/110,900도 (대략)


def test_parse_neis_and_normalize():
    body = {"acaInsTiInfo": [{"head": [{"list_total_count": 1}, {"RESULT": {"CODE": "INFO-000"}}]},
                             {"row": [{"ACA_ASNUM": "1", "ACA_NM": "가", "ACA_INSTI_SC_NM": "학원", "REG_STTUS_NM": "개원",
                                       "REALM_SC_NM": "입시.검정 및 보습", "LE_CRSE_NM": "보습",
                                       "FA_RDNMA": "서울특별시 강남구 헌릉로590길11", "FA_RDNDA": "(대치동) 2층"}]}]}
    total, rows = parse_neis(body, "acaInsTiInfo")
    assert total == 1
    assert parse_neis({"RESULT": {"CODE": "INFO-200"}}, "acaInsTiInfo") == (0, [])
    df = normalize(rows)
    r = df.iloc[0]
    assert (r["gu"], r["road_name"], int(r["bonbun"]), int(r["bubun"]), r["dong"]) == ("강남구", "헌릉로590길", 11, 0, "대치동")


def test_dong_and_study_filter():
    assert dong_from_detail(", 3층 301호 (개포동, 삼성빌딩)") == "개포동"
    assert dong_from_detail("은마상가 302호 일부(대치동, 편의시설))") == "대치동"
    assert dong_from_detail("302호") is None
    keep = {"realms": ["입시.검정 및 보습"], "realms_minus_adult": ["국제화"], "adult_words": ["성인"]}
    assert is_study_academy("입시.검정 및 보습", "", keep)
    assert is_study_academy("국제화", "실용외국어(유아/초·중·고)", keep)
    assert not is_study_academy("국제화", "어학(성인)", keep)
    assert not is_study_academy("예능(대)", "음악", keep)


def test_building_table_groups_by_address():
    rows = [{"ACA_ASNUM": str(i), "ACA_NM": "x", "ACA_INSTI_SC_NM": "학원" if i else "교습소", "REALM_SC_NM": "입시.검정 및 보습",
             "LE_CRSE_NM": "보습", "FA_RDNMA": "서울특별시 노원구 동일로 1234" if i < 2 else "서울특별시 노원구 한글비석로 5-1",
             "FA_RDNDA": "(중계동)"} for i in range(3)]
    b = building_table(rows)
    assert list(b["bid"]) == ["11350|동일로|1234|0", "11350|한글비석로|5|1"]
    assert list(b["n"]) == [2, 1] and list(b["n_hakwon"]) == [1, 1]


def test_school_zone_distances_and_academy_counts():
    coords = pd.DataFrame({"id": ["a", "b", "c"], "status": ["ok", "ok", "notfound"],
                           "lat": [37.5, 37.5 + 2000 * M_LAT, None], "lon": [127.0, 127.0, None]})
    elem = pd.DataFrame({"name": ["가초", "나초"], "lat": [37.5 + 300 * M_LAT, 37.5 + 2500 * M_LAT], "lon": [127.0, 127.0]})
    aca = pd.DataFrame({"lat": [37.5 + 500 * M_LAT, 37.5 + 1500 * M_LAT], "lon": [127.0, 127.0], "n": [10, 3]})
    sz = build_school_zone(coords, elem, aca, radius_m=1000)
    assert list(sz["id"]) == ["a", "b"]
    assert list(sz["el_name"]) == ["가초", "나초"]
    assert abs(sz["el_m"].iloc[0] - 300) <= 3 and abs(sz["el_m"].iloc[1] - 500) <= 5
    assert list(sz["ac_n"]) == [10, 3] and list(sz["ac_b"]) == [1, 1]
    no_aca = build_school_zone(coords, elem, None, radius_m=1000)
    assert no_aca["ac_n"].isna().all()


def test_closeness_is_linear_between_30_and_60():
    np.testing.assert_allclose(closeness(np.array([20, 30, 45, 60, 90, np.nan]), 30, 60), [1, 1, 0.5, 0, 0, 0])


def _entry(o, d, sec, tr, lines):
    paths = [{"dptreStn": {"stnNm": o, "lineNm": ln}, "arvlStn": {"stnNm": d, "lineNm": ln}, "trsitYn": "N"} for ln in lines]
    return {"o": o, "d": d, "status": "ok", "body": {"totalReqHr": sec, "trsitNmtm": tr, "paths": paths}}


def test_station_times_and_commute(tmp_path):
    p = tmp_path / "paths.jsonl"
    entries = [_entry("갑", "강남", 1200, 0, ["2호선"]), _entry("갑", "종각", 2400, 1, ["2호선", "1호선"]),
               _entry("갑", "광화문", 1800, 1, ["2호선", "5호선"]), _entry("을", "강남", 3000, 1, ["7호선", "2호선"]),
               {"o": "을", "d": "종각", "status": "unknown"},
               {"o": "서울", "d": "강남", "status": "ok", "body": {"totalReqHr": 0, "paths": []}}]   # 빈 경로는 뺀다
    p.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
    paths = load_paths(p)
    assert len(paths) == 4
    dests = [{"key": "gangnam", "name": "강남", "stations": ["강남"], "weight": 1},
             {"key": "cbd", "name": "종각·광화문", "stations": ["종각", "광화문"], "weight": 1}]
    t = station_times(paths, {"갑": "갑", "을": "을", "강남": "강남", "모름": None}, dests).set_index("name")
    assert t.loc["갑", "gangnam_min"] == 20.0 and t.loc["갑", "cbd_min"] == 30.0 and t.loc["갑", "cbd_to"] == "광화문"
    assert t.loc["강남", "gangnam_min"] == 0.0 and np.isnan(t.loc["을", "cbd_min"])
    assert "모름" not in t.index
    stations = pd.DataFrame({"name": ["갑", "을", "강남"], "lat": [37.5, 37.5 + 1000 * M_LAT, 37.6], "lon": [127.0, 127.0, 127.0]})
    coords = pd.DataFrame({"id": ["x"], "status": ["ok"], "lat": [37.5 + 800 * M_LAT], "lon": [127.0]})
    cfg = {"destinations": dests, "walk_m_per_min": 80, "first_wait_min": 3, "search_m": 1500, "full_min": 30, "zero_min": 60}
    cm = build_commute(coords, stations, t.reset_index(), cfg).iloc[0]
    # 갑역(800m, 걷기 10분) + 대기 3분 + 20분 = 33분 < 을역(200m, 2.5분) + 3분 + 50분
    assert cm["gangnam_from"] == "갑" and abs(cm["gangnam_min"] - 33.0) < 0.2
    assert cm["cbd_from"] == "갑" and abs(cm["cbd_min"] - 43.0) < 0.2
    assert abs(cm["raw"] - ((60 - cm["gangnam_min"]) / 30 + (60 - cm["cbd_min"]) / 30)) < 0.01


def test_ride_seconds_uses_timetable_span_with_fallbacks():
    seg = lambda dep, arr, tr="N": {"trsitYn": tr, "trainDptreTm": dep, "trainArvlTm": arr}
    # 첫 열차 08:03:00 출발 → 마지막 열차 08:30:30 도착 = 1,650초 (운행 시간 합 1,230초보다 김: 정차 시간 포함)
    body = {"totalReqHr": 1230, "paths": [seg("08:03:00", "08:05:30"), seg(None, None, "Y"), seg("08:29:00", "08:30:30")]}
    assert ride_seconds(body) == (1650, "timetable")
    # 열차 시각이 없거나, 운행 시간보다 짧거나, 3배 넘게 길면 운행 시간
    assert ride_seconds({"totalReqHr": 600, "paths": [seg(None, None)]}) == (600, "run")
    assert ride_seconds({"totalReqHr": 600, "paths": [seg("08:00:00", "08:05:00")]}) == (600, "run")
    assert ride_seconds({"totalReqHr": 600, "paths": [seg("08:00:00", "08:40:00")]}) == (600, "run")
    # 자정을 넘김
    assert ride_seconds({"totalReqHr": 500, "paths": [seg("23:58:00", "00:08:00")]}) == (600, "timetable")
