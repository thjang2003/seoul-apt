"""서울 구 × 월 실거래가 수집 루프 (중단 후 재개 가능).

재개·재수집 규칙
- manifest에 완료 기록이 있고 그 기록이 "확정 후"에 받은 것이면 건너뛴다.
  확정 후 = 받은 시각 ≥ 해당 월 말일 + settle_days (기본 60일)
- 처음 받는 달, 확정 전에 받은 달은 (다시) 받는다 → 최근 2~3개월은 실행할 때마다 갱신된다.
- force=True 이면 범위 전체를 다시 받는다.

동시 실행
- 작은 스레드 풀(기본 4)이 구·월 단위 작업을 나눠 받는다. 작업마다 다른 파일에 쓰므로 충돌이 없고,
  manifest·호출 수 기록은 메인 스레드에서만 쓴다.

멈춤 조건
- 인증 오류(키 미등록 등) / 요청 파라미터 오류: 그 API의 남은 작업을 건너뛴다.
- 일일 한도 초과 또는 이번 실행 호출 예산 소진: 그 API를 멈춘다. 다음 실행 때 이어서 받는다.
- Ctrl+C / SIGTERM: 진행 중인 달만 마무리하고 멈춘다. 두 번 누르면 바로 멈춘다.
- 일시 오류(재시도 후에도 실패): 그 달만 실패로 남기고 계속한다. 다음 실행 때 다시 받는다.
"""
from __future__ import annotations

import calendar
import logging
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as dtime
from pathlib import Path

from .api_client import ApiAuthError, ApiQuotaError, ApiRequestError, ApiTransientError, RtmsClient
from .raw_store import CallLedger, Manifest, month_path, write_month
from .settings import KST, RAW_DIR, now_kst

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Task:
    kind: str
    lawd_cd: str
    gu_name: str
    deal_ymd: str


@dataclass
class KindStats:
    done: int = 0
    rows: int = 0
    failed: int = 0
    skipped_after_stop: int = 0
    stop_reason: str = ""
    failed_tasks: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    stats: dict[str, KindStats]
    interrupted: bool = False


def ym_add(ym: str, delta: int) -> str:
    idx = int(ym[:4]) * 12 + int(ym[4:]) - 1 + delta
    return f"{idx // 12:04d}{idx % 12 + 1:02d}"


def month_range(end_ym: str, months_back: int) -> list[str]:
    """end_ym을 포함해 거꾸로 months_back개월. 최신 달이 앞에 온다."""
    return [ym_add(end_ym, -i) for i in range(months_back)]


def month_end(ym: str) -> date:
    y, m = int(ym[:4]), int(ym[4:])
    return date(y, m, calendar.monthrange(y, m)[1])


def is_settled(entry: dict, deal_ymd: str, settle_days: int) -> bool:
    """이 기록이 해당 월이 확정된 뒤(월말 + settle_days 이후)에 받은 것인가."""
    fetched = datetime.fromisoformat(entry["fetched_at"])
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=KST)
    settle_at = datetime.combine(month_end(deal_ymd) + timedelta(days=settle_days), dtime.min, KST)
    return fetched >= settle_at


def is_done(entry: dict | None, task: Task, settle_days: int, raw_root: Path) -> bool:
    if not entry or entry.get("status") != "ok":
        return False
    if entry.get("n_rows", 0) > 0 and not month_path(task.kind, task.lawd_cd, task.deal_ymd, raw_root).exists():
        return False  # 기록은 있는데 파일이 지워진 경우
    return is_settled(entry, task.deal_ymd, settle_days)


def plan_tasks(
    kinds: list[str],
    regions: list[dict],
    months: list[str],
    entries: dict[tuple[str, str, str], dict],
    settle_days: int,
    force: bool = False,
    raw_root: Path = RAW_DIR,
) -> tuple[list[Task], int]:
    """받을 작업 목록과 건너뛸(이미 확정된) 작업 수. 최신 달부터, 같은 달 안에서는 API·구 순서."""
    todo: list[Task] = []
    skipped = 0
    for ym in months:
        for kind in kinds:
            for region in regions:
                task = Task(kind, region["code"], region["name"], ym)
                if not force and is_done(entries.get((kind, task.lawd_cd, ym)), task, settle_days, raw_root):
                    skipped += 1
                else:
                    todo.append(task)
    return todo, skipped


def _fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}초"
    if seconds < 3600:
        return f"{seconds // 60}분 {seconds % 60}초"
    return f"{seconds // 3600}시간 {seconds % 3600 // 60}분"


def run_collection(
    tasks: list[Task],
    client: RtmsClient,
    *,
    workers: int = 4,
    num_of_rows: int = 1000,
    budget: dict[str, int] | None = None,
    raw_root: Path = RAW_DIR,
    progress_every_sec: float = 30.0,
) -> RunResult:
    """작업 목록을 받아 저장한다. API 종류별 통계와 중단 여부를 돌려준다."""
    manifest = Manifest(raw_root)
    ledger = CallLedger(raw_root)
    previous = manifest.load()
    kinds = sorted({t.kind for t in tasks})
    stats = {k: KindStats() for k in kinds}
    budget = budget or {}
    stopped: dict[str, str] = {}
    recorded_calls = {k: client.calls[k] for k in kinds}

    def fetch_and_store(task: Task) -> dict:
        res = client.fetch_month(task.kind, task.lawd_cd, task.deal_ymd, num_of_rows)
        prev = previous.get((task.kind, task.lawd_cd, task.deal_ymd))
        if res.total_count == 0 and prev and prev.get("n_rows", 0) > 0:
            raise ApiTransientError(f"이전에 {prev['n_rows']}건이던 달이 0건으로 응답 → 기존 파일을 덮어쓰지 않음")
        fetched_at = now_kst().isoformat(timespec="seconds")
        meta = {
            "kind": task.kind,
            "lawd_cd": task.lawd_cd,
            "deal_ymd": task.deal_ymd,
            "total_count": res.total_count,
            "fetched_at": fetched_at,
            "source_url": client.urls[task.kind],
        }
        write_month(task.kind, task.lawd_cd, task.deal_ymd, res.items, meta, raw_root)
        return {
            "kind": task.kind,
            "lawd_cd": task.lawd_cd,
            "gu": task.gu_name,
            "deal_ymd": task.deal_ymd,
            "status": "ok",
            "total_count": res.total_count,
            "n_rows": len(res.items),
            "calls": res.calls,
            "fetched_at": fetched_at,
        }

    def sync_ledger() -> None:
        for k in kinds:
            delta = client.calls[k] - recorded_calls[k]
            if delta:
                ledger.add(k, delta)
                recorded_calls[k] = client.calls[k]

    queue = iter(tasks)
    in_flight: dict[Future, Task] = {}
    stopping = False
    start = time.monotonic()
    last_progress = start
    finished = 0
    total = len(tasks)

    def submit_next(executor: ThreadPoolExecutor) -> None:
        for task in queue:
            if task.kind in stopped:
                stats[task.kind].skipped_after_stop += 1
                continue
            limit = budget.get(task.kind)
            if limit is not None and client.calls[task.kind] + workers * 2 >= limit:
                stopped[task.kind] = f"이번 실행 호출 예산({limit}회) 소진"
                log.warning(f"[{task.kind}] {stopped[task.kind]} → 남은 작업은 다음 실행에서")
                stats[task.kind].skipped_after_stop += 1
                continue
            in_flight[executor.submit(fetch_and_store, task)] = task
            return

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="collect") as executor:
        for _ in range(workers):
            submit_next(executor)
        while in_flight:
            try:
                done, _ = wait(list(in_flight), timeout=5, return_when=FIRST_COMPLETED)
            except KeyboardInterrupt:
                if stopping:
                    log.error("두 번째 중단 요청 → 바로 멈춥니다 (진행 중인 달은 다음 실행에서 다시 받음)")
                    executor.shutdown(wait=False, cancel_futures=True)
                    raise
                stopping = True
                log.warning("중단 요청: 진행 중인 달만 마무리하고 멈춥니다 (한 번 더 누르면 바로 멈춤)")
                continue
            for fut in done:
                task = in_flight.pop(fut)
                st = stats[task.kind]
                label = f"{task.kind} {task.gu_name}({task.lawd_cd}) {task.deal_ymd}"
                try:
                    entry = fut.result()
                    manifest.append(entry)
                    st.done += 1
                    st.rows += entry["n_rows"]
                    log.debug(f"완료 {label}: {entry['n_rows']}건, 호출 {entry['calls']}회")
                except ApiAuthError as exc:
                    st.failed += 1
                    st.failed_tasks.append(task.deal_ymd + ":" + task.lawd_cd)
                    if task.kind not in stopped:
                        stopped[task.kind] = f"인증 오류: {exc}"
                        log.error(f"[{task.kind}] 인증 오류로 이 API 수집을 멈춥니다: {exc}")
                except ApiQuotaError as exc:
                    st.failed += 1
                    st.failed_tasks.append(task.deal_ymd + ":" + task.lawd_cd)
                    if task.kind not in stopped:
                        stopped[task.kind] = f"일일 호출 한도 초과: {exc}"
                        log.error(f"[{task.kind}] 일일 한도 초과 → 내일 다시 실행하면 이어서 받습니다: {exc}")
                except ApiRequestError as exc:
                    st.failed += 1
                    st.failed_tasks.append(task.deal_ymd + ":" + task.lawd_cd)
                    if task.kind not in stopped:
                        stopped[task.kind] = f"요청 오류(코드 확인 필요): {exc}"
                        log.error(f"[{task.kind}] 요청 파라미터 오류로 멈춥니다: {exc}")
                except Exception as exc:  # 일시 오류 등: 이 달만 실패 처리하고 계속
                    st.failed += 1
                    st.failed_tasks.append(task.deal_ymd + ":" + task.lawd_cd)
                    log.error(f"실패 {label}: {exc}")
                finished += 1
                sync_ledger()
                if not stopping:
                    submit_next(executor)

            now = time.monotonic()
            if now - last_progress >= progress_every_sec or not in_flight:
                last_progress = now
                elapsed = now - start
                rate = finished / elapsed if elapsed > 0 else 0
                remaining = total - finished - sum(s.skipped_after_stop for s in stats.values())
                eta = _fmt_duration(remaining / rate) if rate > 0 and remaining > 0 else "-"
                parts = [
                    f"{k}: 완료 {s.done} · {s.rows:,}건 · 실패 {s.failed} · 호출 {client.calls[k]}"
                    for k, s in stats.items()
                ]
                log.info(
                    f"[진행] {finished}/{total} ({finished / max(total, 1):.1%}) · 경과 {_fmt_duration(elapsed)} · "
                    f"남은 예상 {eta} · " + " | ".join(parts)
                )

    for kind, reason in stopped.items():
        stats[kind].stop_reason = reason
    sync_ledger()
    return RunResult(stats=stats, interrupted=stopping)
