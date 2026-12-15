# 앱 데이터 형식 (`app/public/data/`)

`scripts/build_app_data_v2.py`가 만든다. 금액은 만원, 면적은 ㎡, 비율은 소수(0.05 = 5%), 값이 없으면 `null`.
분기는 정수 `qi = 연도 × 4 + (분기 − 1)`로 적는다(예: 2026년 4분기 = 8107).

## meta.json

| 키 | 뜻 |
|---|---|
| `as_of` | 데이터 기준일 (마지막 수집일) |
| `data_range` | 계약월 범위 `{from, to}` |
| `windows` | 기간 `{recent, y5, y10}` 각각 `[시작일, 끝일]` (둘 다 포함) |
| `hwin` | 과거 비교 창 `[[k, 시작일, 끝일], ...]`. 창 k = 최근 12개월 창을 k년 앞으로 옮긴 기간 (k = 0~10) |
| `last_q` | 마지막 분기 `qi` |
| `rules` | 계산 기준 (`config/metrics.yaml`) |
| `counts` | 전체 거래 수, 집계에 쓴 거래 수, 해제·직거래·토지임대부·유형 미상 건수 |
| `rent_available` | 전월세 자료 수집 여부 (전세가율 표시 여부) |
| `costs` | 부대비용 기준값 (`config/costs.yaml` 그대로) |
| `loan` | 대출 한도 추정 기준값 (`config/loan.yaml` 그대로, v0.6~): `ltv`(`general`·`first_home`), `cap.brackets`(시가 `up_to` 이하 → 한도 `cap`, `up_to`가 null이면 그 이상 전체), `dsr`(`limit`, `max_years`, `repayment`, `stress.rate`(%p)·`stress.types`(`key`·`label`·`ratio`)), `rate`(`default` 연 %, `basis`), `assumption`, `checked_at`, `notes`. 항목마다 `title`·`source`. 계산은 `docs/metrics.md` 5-1 |
| `area_groups` | 면적 그룹 (`config/area_groups.yaml` 그대로) |
| `area_pyeong` | 평형 어림 기준 (v0.7~, `config/area_groups.yaml` → `pyeong`): `supply_ratio` 전용률, `m2_per_pyeong` 1평(㎡). 평형 = 전용면적 ÷ `supply_ratio` ÷ `m2_per_pyeong` (`docs/metrics.md` 3장) |
| `regions` | `[{code, name, units}]` 구별 목록 단위 수 |
| `seoul`, `gu[code]` | 비교 지표. `n`·`ppm`: 최근 12개월 거래 수·㎡당 중위가(모든 면적). `n5`·`ppm5`, `n10`·`ppm10`: 5·10년 전 창의 같은 값(참고용).<br>`c1`·`c2`·`c3`(1·2·3년 누적 변화), `c5`·`c10`(연평균 상승률): **같은 단지끼리** 비교한 상승 배수의 중위값으로 계산 (`docs/metrics.md` 4-1)<br>`ix`: `[[k, g_k, 단위 수], ...]` 같은 단지 기준 상승 배수(k년 전 창 → 최근 창). 단위 수가 `history.min_index_units` 미만이면 `g_k`는 null |
| `history` | 과거 비교 기준 (`config/metrics.yaml` → `history`) |
| `score` | 내 기준 점수 기본값 (`config/score.yaml` 그대로): 기준별 `key`, `name`, 기본 방향 `dir`(high/low), 기본 가중치 `weight`(0~3), 기간 `periods`·`period`, 근거 `basis`(backtest/convention), 검증 기준 key `signal`, 방향 이름 `labels` |
| `sources` | 데이터 출처 |
| `kapt` | 공동주택 단지 정보(있을 때만): `fetched` 수집일 `[처음, 마지막]`, `complexes` 실거래 단지 수, `matched` 단지 정보와 이은 단지 수, `methods` 이은 방법별 수(`road`·`jibun`·`bonbun`·`name`), `with_households` 세대수가 있는 단지 수, `area_conflicts` 전용면적별 세대수가 실거래 면적과 크게 어긋나 `cx.ab`를 비운 단지 수, `recent_complexes`·`recent_with_households` 최근 12개월 거래가 있는 단지 수와 그중 세대수가 있는 수, `recent_trade_share` 최근 12개월 거래 중 세대수가 있는 단지의 비율 |

## list/{구코드}.json — 목록

`{code, name, as_of, units: [...]}`. `units`의 항목 하나 = 단지 × 면적 그룹.

| 키 | 뜻 |
|---|---|
| `id`, `g` | 단지 ID(aptSeq), 면적 그룹 key |
| `nm`, `dong`, `b` | 단지명, 법정동, 건축년도(가장 흔한 값) |
| `n`, `med`, `ppm` | 최근 12개월 거래 수, 중위가, ㎡당 중위가 |
| `c5`, `c10` | 5년·10년 연평균 상승률 (㎡당 기준) |
| `c1`, `c2`, `c3` | 1·2·3년 누적 변화 = 최근 창 ㎡당 중위가 ÷ k년 전 창 ㎡당 중위가 − 1 (두 창 모두 3건 이상) |
| `rn`, `r5`, `r10` | 구 대비 상대 위치: 현재, 직전 5년(k=1~5)·10년(k=1~10) 평균. 1.2 = 구 기준값보다 ㎡당 20% 비쌈 |
| `j5`, `j10` | 전세가율 직전 5년·10년 평균 (창마다 같은 면적끼리 구한 값의 평균) |
| `dd` | 전고점 대비 현재 (예: -0.12 = 12% 낮음) |
| `jr` | 전세가율 (같은 전용면적끼리 최근 12개월 신규 전세 보증금 중위 ÷ 매매 중위, 면적이 여러 개면 매매 거래 수로 가중평균. 짝지을 면적이 없으면 null) |
| `amin`, `amax` | 최근 12개월 거래의 전용면적 최소·최대 |
| `lo` | 표본 적음 (최근 12개월 거래 < 3) |
| `ld`, `lp` | 마지막 거래일, 금액 |
| `hh` | 세대수 (공동주택 단지 정보, 같은 도로명주소로 따로 등록된 임대 단지 포함). 단지 정보와 잇지 못한 단지는 null |

## detail/{구코드}.json — 상세

`{code, name, as_of, units: {"{id}|{g}": {...}}, cx: {"{id}": {...}}}`

| 키 | 뜻 |
|---|---|
| `jibun`, `road` | 지번, 도로명 |
| `w` | 창 k별 `[k, 중위가, 거래 수, ㎡당 중위가]` (거래가 있는 창만). k=0이 최근 12개월, 5·10이 5·10년 전 같은 12개월 |
| `peak`, `now` | 전고점 `[qi, 4개 분기 이동 중위가]`, 마지막 분기 이동 중위가 |
| `jn` | 최근 12개월 신규 전세 거래 수 (이 단지·면적 그룹 전체, 갱신 계약 제외) |
| `jt` | 같은 전용면적끼리 짝지은 전세가율 표 `[전용면적(1㎡ 단위로 내림), 매매 수, 매매 중위, 신규 전세 수, 전세 보증금 중위, 전세가율]` |
| `jy` | 창 k별 전세가율 `[k, 전세가율, 짝지은 매매 수, 짝지은 전세 수]` (같은 면적끼리, 면적이 여러 개면 매매 수로 가중평균) |
| `q` | 분기별 `[qi, 중위가, 거래 수]` |
| `y` | 연도별 `[연도, 중위가, 거래 수]` |
| `tr` | 최근 거래 `[계약일, 층, 금액, 전용면적, 유형]`. 유형 `중`=중개거래, `직`=직거래, 빈 값=구분 없음(옛 자료) |

`cx` — 단지(id)별 공동주택 단지 정보. 국토교통부 공동주택관리정보시스템(K-apt)에 등록된 단지와 주소로 이은 단지만 있다(`docs/complexes.md`).

| 키 | 뜻 |
|---|---|
| `k`, `kn` | 단지코드(kaptCode), 단지 정보상 이름 |
| `m` | 이은 방법: `road` 도로명주소 / `jibun` 지번 / `bonbun` 지번 본번 + 이름 / `name` 법정동 + 이름 + 준공연도 |
| `hh`, `hr`, `ho` | 세대수(`ho` + `hr`), 같은 도로명주소로 따로 등록된 임대 단지의 세대수, 이 단지로 등록된 세대수 |
| `hf` | 세대수가 0으로 등록돼 호수(`hoCnt`)를 세대수로 쓴 단지 (주로 갓 준공한 단지) |
| `dc`, `tf`, `ud` | 동수, 최고층, 사용승인일 |
| `ab` | 전용면적별 세대수 `[60㎡ 이하, 60~85㎡, 85~135㎡, 135㎡ 초과]`. 85㎡ 초과 세대 비중이 실거래(거래 10건 이상) 85㎡ 초과 거래 비중과 50%p 넘게 어긋나면 `null` (`docs/complexes.md`) |
| `pk` | 주차대수 (지상 + 지하) |
| `st`, `ht`, `hl`, `at`, `bd` | 분양형태(분양/임대/혼합), 난방방식, 복도유형, 단지분류, 시공사 |
| `sl`, `ss`, `sw`, `bw` | 지하철 노선, 역, 역까지 도보 시간 구간, 버스정류장까지 도보 시간 구간 (관리사무소가 입력한 값) |

## backtest.json — 점수 기준 과거 검증

`scripts/backtest_signals_v2.py`가 만든다(설명은 `docs/backtest.md`). 앱은 "내 기준" 칸에서 기준마다 검증 결과 한 줄을 보여 준다.

`{as_of, dates: [기준 시점...], signals: {key: {name, desc, h1, h2}}}`

| 키 | 뜻 |
|---|---|
| `dates` | 기준 시점(해마다 12월 14일, 2019~2024) |
| `signals.{key}` | 기준(`c1`·`c2`·`c3`·`c5` 상승률, `dd` 전고점 대비, `rn` 구 대비 수준, `rg` 구 대비 수준 변화, `jr` 전세가율, `jg` 전세가율 변화, `age` 연식, `n` 거래량, `hh` 세대수) |
| `h1`, `h2` | 기준 시점 다음 1년·2년 변화로 본 결과. `dates` 비교한 시점 수, `rho` 같은 구 안 순위 상관의 평균, `pos` 상관이 양수였던 시점 수, `spread` 구 안 기준값 상위 20% 단위와 하위 20% 단위의 이후 변화 중위값 차이(시점 평균), `spos` 그 차이가 양수였던 시점 수, `verdict` 높을수록 / 낮을수록 / 일정하지 않음 / 판단 보류 |
