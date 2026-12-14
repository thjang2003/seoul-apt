"""collect / raw_store 단위 테스트: 재개·재수집 규칙, 저장, 오류 시 멈춤.

네트워크를 쓰지 않는다. 가짜 클라이언트가 구·월별 고정 건수를 돌려준다 (로직 검증용).
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime

import pytest

from data_pipeline.api_client import ApiAuthError, ApiQuotaError, ApiTransientError, MonthResult
from data_pipeline.collect import (
    Task, is_settled, month_end, month_range, plan_tasks, run_collection, ym_add,
)
from data_pipeline.raw_store import CallLedger, Manifest, month_path, read_month, write_month
from data_pipeline.settings import KST

REGIONS = [{"code": "11680", "name": "강남구"}, {"code": "11650", "name": "서초구"}]


def test_month_helpers():
    assert ym_add("202601", -1) == "202512"
    assert ym_add("202512", 1) == "202601"
    assert month_range("202612", 3) == ["202612", "202611", "202610"]
    assert len(month_range("202612", 133)) == 133 and month_range("202612", 133)[-1] == "201512"
    assert month_end("202402").day == 29


def test_is_settled_rule():
    entry = {"fetched_at": "2026-12-14T12:00:00+09:00"}
    assert is_settled(entry, "202609", 60)        # 9/30 + 60일 = 11/29 이전 → 확정
    assert not is_settled(entry, "202610", 60)    # 10/31 + 60일 = 12/30 → 아직
    assert not is_settled(entry, "202611", 60)
    assert not is_settled(entry, "202612", 60)


class FakeClient:
    """구·월별로 정해진 건수를 돌려주는 가짜 클라이언트."""

    def __init__(self, counts=None, fail=None):
        self.urls = {"trade": "http://fake/trade", "rent": "http://fake/rent"}
        self.calls = Counter()
        self.counts = counts or {}
        self.fail = fail or {}

    def fetch_month(self, kind, lawd_cd, deal_ymd, num_of_rows=1000):
        self.calls[kind] += 1
        err = self.fail.get((kind, lawd_cd, deal_ymd)) or self.fail.get(kind)
        if err:
            raise err
        n = self.counts.get((kind, lawd_cd, deal_ymd), 3)
        items = [{"aptSeq": f"{lawd_cd}-1", "dealAmount": "10,000", "n": str(i)} for i in range(n)]
        return MonthResult(items=items, total_count=n, calls=1, num_of_rows=num_of_rows)


def test_collect_then_resume_skips_settled(tmp_path):
    months = ["202609", "202608"]
    tasks, skipped = plan_tasks(["trade"], REGIONS, months, {}, 60, raw_root=tmp_path)
    assert len(tasks) == 4 and skipped == 0
    client = FakeClient(counts={("trade", "11680", "202608"): 0})
    result = run_collection(tasks, client, workers=2, raw_root=tmp_path)
    st = result.stats["trade"]
    assert st.done == 4 and st.failed == 0 and st.rows == 9
    # 0건인 달은 파일 없이 기록만
    assert not month_path("trade", "11680", "202608", tmp_path).exists()
    table = read_month("trade", "11650", "202609", tmp_path)
    assert table.num_rows == 3 and table.schema.metadata[b"deal_ymd"] == b"202609"
    assert CallLedger(tmp_path).used_today("trade") == 4

    # 확정된 날짜에 받은 것으로 기록을 바꿔 다시 계획 → 모두 건너뜀
    entries = Manifest(tmp_path).load()
    for e in entries.values():
        e["fetched_at"] = "2027-03-01T00:00:00+09:00"
    tasks2, skipped2 = plan_tasks(["trade"], REGIONS, months, entries, 60, raw_root=tmp_path)
    assert tasks2 == [] and skipped2 == 4
    # force면 다시 받음
    tasks3, _ = plan_tasks(["trade"], REGIONS, months, entries, 60, force=True, raw_root=tmp_path)
    assert len(tasks3) == 4


def test_recent_months_are_refetched(tmp_path):
    """확정 전에 받은 달은 다음 실행에서 다시 받는다 (최근 2~3개월 재수집)."""
    entries = {
        ("trade", "11680", ym): {"status": "ok", "n_rows": 0, "fetched_at": "2026-12-14T12:00:00+09:00"}
        for ym in ["202612", "202611", "202610", "202609"]
    }
    tasks, skipped = plan_tasks(["trade"], REGIONS[:1], ["202612", "202611", "202610", "202609"], entries, 60, raw_root=tmp_path)
    assert [t.deal_ymd for t in tasks] == ["202612", "202611", "202610"] and skipped == 1


def test_missing_file_is_refetched(tmp_path):
    entries = {("trade", "11680", "202001"): {"status": "ok", "n_rows": 5, "fetched_at": "2026-12-14T12:00:00+09:00"}}
    tasks, _ = plan_tasks(["trade"], REGIONS[:1], ["202001"], entries, 60, raw_root=tmp_path)
    assert len(tasks) == 1  # 기록은 있지만 파일이 없음


def test_transient_failure_is_retried_next_run(tmp_path):
    tasks, _ = plan_tasks(["trade"], REGIONS, ["202001"], {}, 60, raw_root=tmp_path)
    client = FakeClient(fail={("trade", "11650", "202001"): ApiTransientError("boom")})
    result = run_collection(tasks, client, workers=2, raw_root=tmp_path)
    assert result.stats["trade"].done == 1 and result.stats["trade"].failed == 1
    entries = Manifest(tmp_path).load()
    for e in entries.values():
        e["fetched_at"] = "2027-03-01T00:00:00+09:00"
    again, _ = plan_tasks(["trade"], REGIONS, ["202001"], entries, 60, raw_root=tmp_path)
    assert [(t.lawd_cd, t.deal_ymd) for t in again] == [("11650", "202001")]


def test_auth_error_stops_only_that_kind(tmp_path):
    months = ["202003", "202002", "202001"]
    tasks, _ = plan_tasks(["trade", "rent"], REGIONS, months, {}, 60, raw_root=tmp_path)
    client = FakeClient(fail={"rent": ApiAuthError("SERVICE_KEY_IS_NOT_REGISTERED_ERROR")})
    result = run_collection(tasks, client, workers=1, raw_root=tmp_path)
    assert result.stats["trade"].done == 6
    rent = result.stats["rent"]
    assert rent.done == 0 and "인증" in rent.stop_reason
    assert rent.failed + rent.skipped_after_stop == 6
    assert client.calls["rent"] == 1  # 첫 인증 오류 뒤로는 호출하지 않음


def test_quota_error_stops(tmp_path):
    tasks, _ = plan_tasks(["trade"], REGIONS, ["202002", "202001"], {}, 60, raw_root=tmp_path)
    client = FakeClient(fail={("trade", "11680", "202002"): ApiQuotaError("LIMITED")})
    result = run_collection(tasks, client, workers=1, raw_root=tmp_path)
    assert "한도" in result.stats["trade"].stop_reason
    assert result.stats["trade"].done == 0


def test_budget_limits_calls(tmp_path):
    tasks, _ = plan_tasks(["trade"], REGIONS, month_range("202012", 12), {}, 60, raw_root=tmp_path)
    client = FakeClient()
    result = run_collection(tasks, client, workers=1, budget={"trade": 5}, raw_root=tmp_path)
    st = result.stats["trade"]
    assert client.calls["trade"] <= 5 and "예산" in st.stop_reason
    assert st.done + st.skipped_after_stop == 24


def test_zero_response_does_not_overwrite_existing(tmp_path):
    write_month("trade", "11680", "202001", [{"a": "1"}], {"fetched_at": "x"}, tmp_path)
    Manifest(tmp_path).append(
        {"kind": "trade", "lawd_cd": "11680", "deal_ymd": "202001", "status": "ok", "n_rows": 1,
         "fetched_at": "2020-01-15T00:00:00+09:00"}
    )
    tasks = [Task("trade", "11680", "강남구", "202001")]
    result = run_collection(tasks, FakeClient(counts={("trade", "11680", "202001"): 0}), workers=1, raw_root=tmp_path)
    assert result.stats["trade"].failed == 1
    assert read_month("trade", "11680", "202001", tmp_path).num_rows == 1


def test_manifest_survives_truncated_last_line(tmp_path):
    m = Manifest(tmp_path)
    m.append({"kind": "trade", "lawd_cd": "1", "deal_ymd": "202001", "status": "ok", "n_rows": 0,
              "fetched_at": datetime(2026, 1, 1, tzinfo=KST).isoformat()})
    with open(m.path, "a", encoding="utf-8") as f:
        f.write('{"kind": "trade", "lawd_cd": "1", "deal_')  # 강제 종료로 잘린 줄
    m.append({"kind": "trade", "lawd_cd": "2", "deal_ymd": "202001", "status": "ok", "n_rows": 0,
              "fetched_at": datetime(2026, 1, 1, tzinfo=KST).isoformat()})
    entries = m.load()
    assert set(entries) == {("trade", "1", "202001"), ("trade", "2", "202001")}


@pytest.mark.parametrize("workers", [1, 4])
def test_parallel_collection_is_complete(tmp_path, workers):
    tasks, _ = plan_tasks(["trade"], REGIONS, month_range("202012", 24), {}, 60, raw_root=tmp_path)
    result = run_collection(tasks, FakeClient(), workers=workers, raw_root=tmp_path)
    assert result.stats["trade"].done == 48
    assert len(Manifest(tmp_path).load()) == 48
