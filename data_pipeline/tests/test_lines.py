"""지하철 노선으로 찾기: 역 순서·구간, 환승, 단지 ↔ 역 거리, 앱 노선 파일 (v0.17)."""
import json

import pandas as pd

from data_pipeline.dem import M_PER_DEG_LAT
from data_pipeline.lines import (
    _next_no,
    build_line_stations,
    complex_stations,
    line_files,
    no_key,
    norm_name,
    order_line,
    read_paths,
    station_points,
)


def E(*pairs):
    return {frozenset(p) for p in pairs}


def test_no_key_orders_numbers_as_numbers():
    nos = ["D10", "D4", "D9", "A05", "A042", "A04", "212", "211-4", "211", "211-1", "P549", "548", None]
    got = sorted(nos, key=no_key)
    assert got == ["211", "211-1", "211-4", "212", "548", "A04", "A042", "A05", "D4", "D9", "D10", "P549", None]


def test_next_no():
    assert _next_no("512", "513") and _next_no("D9", "D10") and _next_no("S15", "S16")
    assert not _next_no("211", "211-1")      # 붙임 번호는 갈래
    assert not _next_no("A04", "A042")       # 끼움 번호
    assert not _next_no("K121", "K123")      # 한 역 건너뜀
    assert not _next_no("548", "P549")       # 앞 글자가 다름
    assert not _next_no(None, "101")


def test_norm_name():
    assert norm_name("신촌(지하)") == "신촌"
    assert norm_name("서울역", {"서울역": "서울"}) == "서울"


def test_order_line_branch_and_loop():
    # A-B-C-D-E-A 순환, C에서 붙임 번호 갈래 C1-C2
    nodes = {"A", "B", "C", "C1", "C2", "D", "E"}
    nos = {"A": "101", "B": "102", "C": "103", "C1": "103-1", "C2": "103-2", "D": "104", "E": "105"}
    edges = E(("A", "B"), ("B", "C"), ("C", "C1"), ("C1", "C2"), ("C", "D"), ("D", "E"), ("E", "A"))
    out = order_line(nodes, edges, nos, {"C1": "지선", "C2": "지선"})
    assert [r["name"] for r in out] == ["A", "B", "C", "C1", "C2", "D", "E"]
    assert [r["run"] for r in out] == [0, 0, 0, 1, 1, 2, 2]
    by = {r["name"]: r for r in out}
    assert (by["C1"]["run_from"], by["C1"]["run_kind"], by["C1"]["run_name"]) == ("C", "b", "지선")
    assert (by["D"]["run_from"], by["D"]["run_kind"]) == ("C", "c")       # 갈래가 끝나고 본선이 이어짐
    assert by["E"]["loop_to"] == "A"
    assert by["C"]["loop_to"] is None and by["C2"]["loop_to"] is None


def test_order_line_prefix_branch_missing_edge_and_unnumbered():
    # s1-s2-s3 (s3-s4 구간은 응답에 없음), s2에서 앞 글자가 다른 번호 갈래 p1, 번호 없는 x-y
    nodes = {"s1", "s2", "s3", "s4", "p1", "x", "y"}
    nos = {"s1": "501", "s2": "502", "s3": "503", "s4": "504", "p1": "P503"}
    edges = E(("s1", "s2"), ("s2", "s3"), ("s2", "p1"), ("s2", "x"), ("x", "y"))
    out = order_line(nodes, edges, nos)
    assert [(r["name"], r["run"]) for r in out] == [("s1", 0), ("s2", 0), ("s3", 0), ("s4", 0), ("p1", 1), ("x", 2), ("y", 2)]
    by = {r["name"]: r for r in out}
    assert (by["p1"]["run_from"], by["p1"]["run_kind"]) == ("s2", "b")
    assert (by["x"]["run_from"], by["x"]["run_kind"]) == ("s2", "b")
    assert by["y"]["run_from"] is None and by["y"]["no"] is None


def test_build_line_stations_keeps_members_and_moves_labels():
    st = pd.DataFrame({"line": ["L"] * 4, "name": ["B", "C", "C2", "E"]})
    paths = {
        "nos": {"L": {"A": "101", "B": "102", "C": "103", "C1": "103-1", "C2": "103-2", "D": "104"}},
        "edges": {"L": E(("A", "B"), ("B", "C"), ("C", "C1"), ("C1", "C2"), ("C", "D"), ("D", "E"))},
        "brl": {},
    }
    cfg = {"lines": [{"name": "L", "id": "l", "color": "#000000"}],
           "number_overrides": {"L": {"E": "105"}}, "extra_edges": {"L": [["E", "A"]]}}
    df = build_line_stations(st, paths, cfg)
    assert list(df["name"]) == ["B", "C", "C2", "E"]
    assert list(df["run"]) == [0, 0, 1, 2]
    assert list(df["seq"]) == [0, 1, 2, 3]
    r = df.set_index("name")
    assert (r.loc["C2", "run_from"], r.loc["C2", "run_kind"]) == ("C", "b")   # 빠진 C1의 표시를 C2가 받음
    assert (r.loc["E", "run_from"], r.loc["E", "run_kind"]) == ("C", "c")     # 빠진 D의 표시를 E가 받음
    assert r.loc["E", "no"] == "105"
    assert pd.isna(r.loc["E", "loop_to"])                                     # 순환 상대 A가 역 표에 없음


def test_read_paths(tmp_path):
    def stn(line, name, no, brl=""):
        return {"lineNm": line, "stnNm": name, "stnNo": no, "brlnNm": brl}
    rec = {"status": "ok", "body": {"paths": [
        {"dptreStn": stn("2호선", "성수", "211"), "arvlStn": stn("2호선", "용답", "211-1", "성수지선"), "trsitYn": "N"},
        {"dptreStn": stn("2호선", "용답", "211-1", "성수지선"), "arvlStn": stn("경의선", "서울역", ""), "trsitYn": "Y"},
        {"dptreStn": stn("경의선", "서울역", ""), "arvlStn": stn("경의선", "신촌(경의중앙선)", ""), "trsitYn": "N"},
    ]}}
    p = tmp_path / "paths.jsonl"
    p.write_text(json.dumps(rec, ensure_ascii=False) + "\n" + json.dumps({"status": "error"}) + "\n", encoding="utf-8")
    got = read_paths(p, {"path_line_names": {"경의선": "경의중앙선"}, "name_map": {"서울역": "서울"}})
    assert got["nos"]["2호선"] == {"성수": "211", "용답": "211-1"}
    assert got["edges"]["2호선"] == E(("성수", "용답"))
    assert got["edges"]["경의중앙선"] == E(("서울", "신촌"))            # 환승 구간은 이웃으로 세지 않음
    assert dict(got["brl"]["2호선"]["용답"]) == {"성수지선": 2}


def _lat(y_m):
    return 37.5 + y_m / M_PER_DEG_LAT


def test_station_points_complex_stations_and_line_files():
    # 남북으로 놓인 역 (y: 미터). 1호선 a·b·c·e, 2호선 a(1호선 a와 700m)·b(1호선 b와 300m)·d, 3호선 z·w, 4호선 q
    rows = [("1호선", "a", 0, True), ("1호선", "b", 2000, True), ("1호선", "c", 4000, False), ("1호선", "e", 9000, False),
            ("2호선", "a", 700, True), ("2호선", "b", 2300, True), ("2호선", "d", 6000, True),
            ("3호선", "z", -9000, False), ("3호선", "w", -5000, True), ("4호선", "q", 20000, True)]
    st = pd.DataFrame([{"line": ln, "name": n, "lat": _lat(y), "lon": 127.0, "in_seoul": s} for ln, n, y, s in rows])
    order = pd.DataFrame([
        {"line": "1호선", "seq": 0, "name": "a", "no": "101", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "1호선", "seq": 1, "name": "b", "no": "102", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "1호선", "seq": 2, "name": "c", "no": "P102", "run": 1, "run_from": "b", "run_kind": "b", "run_name": None, "loop_to": None},
        {"line": "1호선", "seq": 3, "name": "e", "no": "P103", "run": 1, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "2호선", "seq": 0, "name": "a", "no": "201", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "2호선", "seq": 1, "name": "b", "no": "202", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "2호선", "seq": 2, "name": "d", "no": "203", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": "a"},
        # 역 표의 2호선에는 없고 extra_members로 넣은 역: 1호선 c의 좌표를 빌린다 (2호선 까치산 같은 경우)
        {"line": "2호선", "seq": 3, "name": "c", "no": None, "run": 1, "run_from": "d", "run_kind": "b", "run_name": None, "loop_to": None},
        {"line": "3호선", "seq": 0, "name": "z", "no": "301", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
        {"line": "3호선", "seq": 1, "name": "w", "no": None, "run": 1, "run_from": "z", "run_kind": "b", "run_name": None, "loop_to": None},
        {"line": "4호선", "seq": 0, "name": "q", "no": "401", "run": 0, "run_from": None, "run_kind": None, "run_name": None, "loop_to": None},
    ])
    cfg = {"lines": [{"name": f"{i}호선", "id": str(i), "color": "#000000"} for i in (1, 2, 3, 4)],
           "radius": {"options": [500, 800, 1000], "default": 800}, "max_m": 1000, "transfer_max_m": 500}

    pts = station_points(order, st, cfg)
    x = {(r.line, r.name): r.x for r in pts.itertuples()}
    assert x[("1호선", "a")] == [] and x[("1호선", "b")] == ["2"] and x[("2호선", "b")] == ["1"]
    assert x[("1호선", "c")] == ["2"] and x[("2호선", "c")] == ["1"]        # 빌린 좌표의 역도 양쪽 환승

    cx = pd.DataFrame({"id": ["k1", "k2", "k3", "k4", "k5"], "lat": [_lat(y) for y in (100, 6900, 4050, 2100, -4800)], "lon": 127.0})
    pairs = complex_stations(pts, cx, 1000)
    got = {(r.line, r.id): (r.name, r.m) for r in pairs.itertuples()}
    assert got == {("1호선", "k1"): ("a", 100), ("1호선", "k3"): ("c", 50), ("1호선", "k4"): ("b", 100),
                   ("2호선", "k1"): ("a", 600), ("2호선", "k2"): ("d", 900), ("2호선", "k4"): ("b", 200), ("2호선", "k3"): ("c", 50),
                   ("3호선", "k5"): ("w", 200)}

    files, meta = line_files(order, st, cx, {"k1": "11110", "k2": "11140", "k3": "11110", "k4": "11170", "k5": "11200"}, cfg)
    assert set(files) == {"1", "2", "3"}                                       # 4호선은 단지가 없어 빠짐
    one = files["1"]["st"]
    assert [s["n"] for s in one] == ["a", "b", "c"]                            # e는 서울 밖이고 단지 없음
    assert one[1]["x"] == ["2"] and one[2]["r"] == {"f": "b", "k": "b"} and "r" not in one[0]
    assert one[0]["c"] == [["k1", 100]] and one[2]["c"] == [["k3", 50]]
    two = files["2"]["st"]
    assert two[2]["lp"] == "a" and two[2]["c"] == [["k2", 900]]
    assert two[3]["r"] == {"f": "d", "k": "b"} and two[3]["x"] == ["1"]
    three = files["3"]["st"]
    assert [s["n"] for s in three] == ["w"] and "r" not in three[0]          # 첫 역에는 구간 표시를 달지 않음
    assert three[0]["no"] is None
    items = {i["id"]: i for i in meta["items"]}
    assert (items["1"]["ns"], items["1"]["nc"], items["1"]["gus"]) == (3, 3, ["11110", "11170"])
    assert (items["2"]["ns"], items["2"]["nc"], items["2"]["gus"]) == (4, 4, ["11110", "11140", "11170"])
    assert meta["max_m"] == 1000 and meta["radius"]["default"] == 800
    assert meta["other"] == [{"id": "4", "name": "4호선", "color": "#000000"}]
