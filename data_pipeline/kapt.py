"""공동주택 단지 정보(K-apt) 수집과 정리 (2차 기획 2단계: 세대수 등).

자료 (공공데이터포털, 이용허락범위 제한 없음)
- 단지 목록: 시군구별 단지코드(kaptCode)·단지명·법정동코드 (AptListService4/getSigunguAptList4)
- 기본 정보: 법정동주소(지번 포함)·도로명주소·세대수·동수·사용승인일·전용면적대별 세대수 등 (getAphusBassInfoV6)
- 상세 정보: 주차대수·승강기·지하철역과 도보 시간(관리사무소가 입력한 구간) 등 (getAphusDtlInfoV6)
- 공동주택관리정보시스템(K-apt)에 가입한 단지만 있다. 의무관리 대상(300세대 이상, 승강기가 있거나 중앙·지역난방인
  150세대 이상 등)이 아닌 작은 단지는 대부분 빠진다.

저장 (data/raw/kapt/, 커밋하지 않음)
  list.jsonl    한 줄 = 한 구의 목록 {"sgg", "fetched_at", "total", "items"}
  basic.jsonl   한 줄 = 한 단지의 기본 정보 {"kaptCode", "fetched_at", "item"} (코드는 있는데 정보가 비면 item = null)
  detail.jsonl  한 줄 = 한 단지의 상세 정보 (형식 같음)
  덧붙이기만 하고, 같은 키가 여러 줄이면 마지막 줄이 유효하다. 호출 수는 data/raw/_calls.json에 서비스별로 센다.

재개: 받은 지 refresh.max_age_days(기본 90일)가 안 된 구·단지는 건너뛴다.
"""
from __future__ import annotations

import logging
import re
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from .api_client import ApiAuthError, ApiQuotaError, ApiRequestError, ApiTransientError, JsonApiClient
from .raw_store import CallLedger, append_jsonl, read_jsonl
from .settings import KST, RAW_DIR, now_kst

log = logging.getLogger(__name__)

INFO_KINDS = ("basic", "detail")


# ---------------------------------------------------------------- 저장소

@dataclass
class KaptStore:
    root: Path = RAW_DIR

    @property
    def dir(self) -> Path:
        return self.root / "kapt"

    def path(self, kind: str) -> Path:
        return self.dir / f"{kind}.jsonl"

    def load(self, kind: str) -> dict[str, dict]:
        """키(구 코드 또는 단지코드) → 마지막 기록."""
        key = "sgg" if kind == "list" else "kaptCode"
        return {e[key]: e for e in read_jsonl(self.path(kind)) if e.get(key)}

    def append(self, kind: str, entry: dict) -> None:
        append_jsonl(self.path(kind), entry)


def is_fresh(entry: dict | None, max_age_days: int, now: datetime | None = None) -> bool:
    if not entry or not entry.get("fetched_at"):
        return False
    fetched = datetime.fromisoformat(entry["fetched_at"])
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=KST)
    return (now or now_kst()) - fetched < timedelta(days=max_age_days)


# ---------------------------------------------------------------- 수집

def _as_list(items) -> list[dict]:
    """body.items 가 목록이거나 {"item": [...]} / {"item": {...}} 인 경우를 모두 목록으로."""
    if isinstance(items, dict):
        items = items.get("item") or []
    if isinstance(items, dict):
        items = [items]
    return [it for it in (items or []) if isinstance(it, dict)]


def fetch_list(client: JsonApiClient, sgg: str, num_of_rows: int = 1000) -> tuple[list[dict], int]:
    """한 구의 단지 목록 전체와 totalCount. 받은 건수가 totalCount와 다르면 일시 오류."""
    items: list[dict] = []
    page = 1
    while True:
        body = client.get("list", {"sigunguCode": sgg, "pageNo": page, "numOfRows": num_of_rows}, f"[list {sgg} p{page}]")
        got = _as_list(body.get("items"))
        total = int(body.get("totalCount") or 0)
        items.extend(got)
        if len(items) >= total or not got:
            break
        page += 1
    if len(items) != total:
        raise ApiTransientError(f"[list {sgg}] 건수 불일치: totalCount={total}, 받은 건수={len(items)}")
    return items, total


def fetch_info(client: JsonApiClient, kind: str, code: str) -> dict | None:
    """단지 한 곳의 기본/상세 정보. 없는 단지면(모든 값이 null) None."""
    body = client.get(kind, {"kaptCode": code}, f"[{kind} {code}]")
    item = body.get("item")
    if isinstance(item, list):
        item = item[0] if item else None
    if not isinstance(item, dict) or not item.get("kaptCode"):
        return None
    return item


@dataclass(frozen=True)
class InfoTask:
    kind: str   # basic | detail
    code: str


@dataclass
class InfoStats:
    done: int = 0
    empty: int = 0
    failed: int = 0
    skipped_after_stop: int = 0
    stop_reason: str = ""
    failed_codes: list[str] = field(default_factory=list)


def plan_info_tasks(
    codes: list[str], kinds: list[str], entries: dict[str, dict[str, dict]], max_age_days: int, force: bool = False,
    now: datetime | None = None,
) -> tuple[list[InfoTask], int]:
    """받을 작업과 건너뛸(최근에 받은) 작업 수. 단지마다 기본 → 상세 순서."""
    todo: list[InfoTask] = []
    skipped = 0
    for code in codes:
        for kind in kinds:
            if not force and is_fresh(entries.get(kind, {}).get(code), max_age_days, now):
                skipped += 1
            else:
                todo.append(InfoTask(kind, code))
    return todo, skipped


def run_info_collection(
    tasks: list[InfoTask],
    client: JsonApiClient,
    store: KaptStore,
    ledger: CallLedger,
    service_of: dict[str, str],
    *,
    workers: int = 4,
    budget: dict[str, int] | None = None,
    progress_every_sec: float = 30.0,
) -> tuple[dict[str, InfoStats], bool]:
    """기본·상세 정보를 받아 저장한다. (종류별 통계, 중단 여부)."""
    kinds = sorted({t.kind for t in tasks})
    stats = {k: InfoStats() for k in kinds}
    budget = budget or {}
    stopped: dict[str, str] = {}   # 서비스 → 멈춘 이유
    recorded = {k: client.calls[k] for k in kinds}

    def service_calls(service: str) -> int:
        return sum(client.calls[k] for k, s in service_of.items() if s == service)

    def sync_ledger() -> None:
        for k in kinds:
            delta = client.calls[k] - recorded[k]
            if delta:
                ledger.add(service_of[k], delta)
                recorded[k] = client.calls[k]

    def work(task: InfoTask) -> dict:
        item = fetch_info(client, task.kind, task.code)
        return {"kaptCode": task.code, "fetched_at": now_kst().isoformat(timespec="seconds"), "item": item}

    queue = iter(tasks)
    in_flight: dict[Future, InfoTask] = {}
    stopping = False
    start = last = time.monotonic()
    finished = 0

    def submit_next(executor: ThreadPoolExecutor) -> None:
        for task in queue:
            service = service_of[task.kind]
            if service in stopped:
                stats[task.kind].skipped_after_stop += 1
                continue
            limit = budget.get(service)
            if limit is not None and service_calls(service) + workers * 2 >= limit:
                stopped[service] = f"이번 실행 호출 예산({limit}회) 소진"
                log.warning(f"[{service}] {stopped[service]} → 남은 작업은 다음 실행에서")
                stats[task.kind].skipped_after_stop += 1
                continue
            in_flight[executor.submit(work, task)] = task
            return

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="kapt") as executor:
        for _ in range(workers):
            submit_next(executor)
        while in_flight:
            try:
                done, _ = wait(list(in_flight), timeout=5, return_when=FIRST_COMPLETED)
            except KeyboardInterrupt:
                if stopping:
                    log.error("두 번째 중단 요청 → 바로 멈춥니다")
                    executor.shutdown(wait=False, cancel_futures=True)
                    raise
                stopping = True
                log.warning("중단 요청: 진행 중인 호출만 마무리하고 멈춥니다 (한 번 더 누르면 바로 멈춤)")
                continue
            for fut in done:
                task = in_flight.pop(fut)
                st = stats[task.kind]
                service = service_of[task.kind]
                try:
                    entry = fut.result()
                    store.append(task.kind, entry)
                    st.done += 1
                    st.empty += entry["item"] is None
                except (ApiAuthError, ApiQuotaError, ApiRequestError) as exc:
                    st.failed += 1
                    st.failed_codes.append(task.code)
                    if service not in stopped:
                        stopped[service] = f"{type(exc).__name__}: {exc}"
                        log.error(f"[{service}] 멈춤 ({type(exc).__name__}): {exc}")
                except Exception as exc:  # 일시 오류: 이 단지만 실패로 두고 계속
                    st.failed += 1
                    st.failed_codes.append(task.code)
                    log.error(f"실패 {task.kind} {task.code}: {exc}")
                finished += 1
                sync_ledger()
                if not stopping:
                    submit_next(executor)
            now = time.monotonic()
            if now - last >= progress_every_sec or not in_flight:
                last = now
                parts = [f"{k}: 완료 {s.done} · 빈 정보 {s.empty} · 실패 {s.failed} · 호출 {client.calls[k]}" for k, s in stats.items()]
                log.info(f"[진행] {finished}/{len(tasks)} · 경과 {int(now - start)}초 · " + " | ".join(parts))

    for kind in kinds:
        stats[kind].stop_reason = stopped.get(service_of[kind], "")
    sync_ledger()
    return stats, stopping


# ---------------------------------------------------------------- 정리 (원본 → 단지 표)

_ADDR_JIBUN = re.compile(r"(?:^|\s)(산\s*)?(\d+)(?:-(\d*))?(?=\s|$)")   # "138-"처럼 부번 없이 끝나는 주소도 있다
_ROAD = re.compile(r"(\S+?(?:로|길))\s*(지하\s*)?(\d+)(?:-(\d+))?(?=\s|,|\(|$)")


def parse_jibun_addr(addr: str | None, umd_name: str | None = None) -> tuple[int | None, int | None, bool]:
    """법정동주소 '서울특별시 성북구 보문동3가 229 이편한세상보문' → (본번 229, 부번 0, 산 여부).

    동 이름 바로 뒤의 숫자(본번[-부번])를 쓴다. 동 이름을 모르면 주소에서 처음 나오는 숫자 토큰을 쓴다.
    '외 3필지' 같은 꼬리는 무시한다.
    """
    if not addr:
        return None, None, False
    text = str(addr)
    if umd_name and umd_name in text:
        text = text[text.index(umd_name) + len(umd_name):]
    else:
        # 시·구 이름에 숫자가 없으므로 '…구 ' 뒤부터 찾는다
        m = re.search(r"\S+구\s", text)
        if m:
            text = text[m.end():]
    m = _ADDR_JIBUN.search(" " + text.strip())
    if not m:
        return None, None, False
    return int(m.group(2)), int(m.group(3) or 0), bool(m.group(1))


def parse_road_addr(addr: str | None) -> tuple[str | None, int | None, int | None]:
    """도로명주소 '서울특별시 성북구 보문동3가 낙산길 255' → ('낙산길', 255, 0).

    'OO로', 'OO길', 'OO로12길', '동소문로20나길' 뒤의 건물번호(본번[-부번])를 찾는다. 여러 개면 마지막 것.
    """
    if not addr:
        return None, None, None
    matches = list(_ROAD.finditer(str(addr)))
    if not matches:
        return None, None, None
    m = matches[-1]
    return m.group(1), int(m.group(3)), int(m.group(4) or 0)


def _to_num(value) -> float | None:
    if value is None:
        return None
    try:
        text = str(value).strip().replace(",", "")
        return float(text) if text else None
    except ValueError:
        return None


def _to_int(value) -> int | None:
    num = _to_num(value)
    return int(round(num)) if num is not None else None


def _clean(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def build_kapt_table(store: KaptStore | None = None, sgg_codes: list[str] | None = None) -> pd.DataFrame:
    """목록 + 기본 + 상세 정보를 단지(kaptCode) 한 줄로 합친다. 기본 정보가 없는 단지는 뺀다."""
    store = store or KaptStore()
    lists = store.load("list")
    basic = store.load("basic")
    detail = store.load("detail")
    rows = []
    for sgg, entry in sorted(lists.items()):
        if sgg_codes and sgg not in sgg_codes:
            continue
        for it in entry.get("items") or []:
            code = it.get("kaptCode")
            b = (basic.get(code) or {}).get("item")
            if not code or not b:
                continue
            d = (detail.get(code) or {}).get("item") or {}
            bjd = _clean(b.get("bjdCode")) or _clean(it.get("bjdCode")) or ""
            umd_name = _clean(it.get("as3"))
            bonbun, bubun, san = parse_jibun_addr(b.get("kaptAddr"), umd_name)
            road, road_bon, road_bu = parse_road_addr(b.get("doroJuso"))
            p_ground, p_under = _to_int(d.get("kaptdPcnt")), _to_int(d.get("kaptdPcntu"))
            # 세대수가 0으로 등록된 단지(주로 갓 준공한 단지)가 있어, 그때는 호수(hoCnt)를 쓴다
            da_cnt, ho_cnt = _to_int(b.get("kaptdaCnt")), _to_int(b.get("hoCnt"))
            households = da_cnt if da_cnt else (ho_cnt if ho_cnt else None)
            rows.append({
                "kapt_code": code,
                "kapt_name": _clean(b.get("kaptName")) or _clean(it.get("kaptName")),
                "sgg_cd": bjd[:5] or sgg,
                "umd_cd": bjd[5:10] or None,
                "umd_name": umd_name,
                "addr": _clean(b.get("kaptAddr")),
                "bonbun": bonbun,
                "bubun": bubun,
                "is_san": san,
                "road_addr": _clean(b.get("doroJuso")),
                "road_name": road,
                "road_bonbun": road_bon,
                "road_bubun": road_bu,
                "households": households,
                "households_from_ho": bool(households and not da_cnt),
                "kaptda_cnt": da_cnt,
                "ho_cnt": ho_cnt,
                "dong_cnt": _to_int(b.get("kaptDongCnt")),
                "use_date": _clean(b.get("kaptUsedate")),
                "top_floor": _to_int(b.get("kaptTopFloor")),
                "hh_le60": _to_int(b.get("kaptMparea60")),
                "hh_60_85": _to_int(b.get("kaptMparea85")),
                "hh_85_135": _to_int(b.get("kaptMparea135")),
                "hh_gt135": _to_int(b.get("kaptMparea136")),
                "sale_type": _clean(b.get("codeSaleNm")),
                "heat_type": _clean(b.get("codeHeatNm")),
                "hall_type": _clean(b.get("codeHallNm")),
                "apt_type": _clean(b.get("codeAptNm")),
                "builder": _clean(b.get("kaptBcompany")),
                "parking": (p_ground or 0) + (p_under or 0) if (p_ground is not None or p_under is not None) else None,
                "elevators": _to_int(d.get("kaptdEcnt")),
                "subway_line": _clean(d.get("subwayLine")),
                "subway_station": _clean(d.get("subwayStation")),
                "subway_walk": _clean(d.get("kaptdWtimesub")),
                "bus_walk": _clean(d.get("kaptdWtimebus")),
                "fetched_at": (basic.get(code) or {}).get("fetched_at"),
            })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    for col in ("bonbun", "bubun", "road_bonbun", "road_bubun", "households", "kaptda_cnt", "ho_cnt", "dong_cnt", "top_floor",
                "hh_le60", "hh_60_85", "hh_85_135", "hh_gt135", "parking", "elevators"):
        df[col] = df[col].astype("Int64")
    return df.drop_duplicates("kapt_code", keep="last").reset_index(drop=True)
