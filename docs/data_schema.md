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
| `gift` | 증여세 어림 기준값 (`config/gift.yaml` 그대로, v0.19~): `donors.items` 주는 분 `[{key, label, deduction 공제 한도, lineal 직계존속, skip 세대생략}]`, `marriage.amount` 혼인·출산 공제, `rates.brackets` 세율 구간(`up_to` 이하 → `rate`, 누진공제 `deduct`, `up_to`가 null이면 그 이상 전체), `skip_generation.rate` 할증, `filing_credit.rate` 신고세액공제, `min_base` 과세최저한, `aggregate` 10년 합산, `assumption`, `checked_at`, `notes`. 항목마다 `title`·`source`. 계산은 `docs/metrics.md` 5-3 |
| `area_groups` | 면적 그룹 (`config/area_groups.yaml` 그대로) |
| `area_pyeong` | 평형 어림 기준 (v0.7~, `config/area_groups.yaml` → `pyeong`): `supply_ratio` 전용률, `m2_per_pyeong` 1평(㎡). 평형 = 전용면적 ÷ `supply_ratio` ÷ `m2_per_pyeong` (`docs/metrics.md` 3장) |
| `regions` | `[{code, name, units}]` 구별 목록 단위 수 |
| `seoul`, `gu[code]` | 비교 지표. `n`·`ppm`: 최근 12개월 거래 수·㎡당 중위가(모든 면적). `n5`·`ppm5`, `n10`·`ppm10`: 5·10년 전 창의 같은 값(참고용).<br>`c1`·`c2`·`c3`(1·2·3년 누적 변화), `c5`·`c10`(연평균 상승률): **같은 단지끼리** 비교한 상승 배수의 중위값으로 계산 (`docs/metrics.md` 4-1)<br>`ix`: `[[k, g_k, 단위 수], ...]` 같은 단지 기준 상승 배수(k년 전 창 → 최근 창). 단위 수가 `history.min_index_units` 미만이면 `g_k`는 null |
| `history` | 과거 비교 기준 (`config/metrics.yaml` → `history`) |
| `score` | 내 기준 점수 기본값 (`config/score.yaml` 그대로, 자료가 없는 기준은 뺌): 기준별 `key`, `name`, 묶음 `group`(v0.15~), 기본 방향 `dir`(high/low), 기본 가중치 `weight`(0~3), 기간 `periods`·`period`, 근거 `basis`(backtest/convention), 검증 기준 key `signal`, 방향 이름 `labels`, 과거 검증 구간 `buckets`(v0.15~, `{edges}` 경계 또는 `{q5: true}` 구 안 5분위).<br>v0.15~: `groups` 묶음 `[{key, name, desc}]`(`price` 가격 판단, 나머지 `traffic`·`school`·`complex`는 내 조건), `balance` 가격 판단 비중 `{default, options}`, `presets` 내 조건 빠른 설정 `[{key, name, weights}]`(내 조건 기준의 가중치만 바꿈), `evidence` 과거 검증 반영 점수 기준 `{scale}`(이 값(이듬해 %p 차이)이면 0점 또는 100점), `qcuts` 구 안 5분위 경계 `{신호: {구코드: [20%, 40%, 60%, 80%]}}`(백테스트처럼 최근 12개월 3건 이상 단위로 계산) |
| `sources` | 데이터 출처 |
| `now_price` | 지금 기준 가격 계산 기준 (v0.8~, `config/metrics.yaml` → `now_price`): `last_trades`, `max_gap_months`, `index_months`, `min_month_n`, `target_min_n`, `stale_days`, `target` 기준 달("YYYY-MM"), `ch12` 기준 달까지 12개월 같은 단지 기준 가격 변화 `{seoul, gu: {구코드: 값}}` |
| `kapt` | 공동주택 단지 정보(있을 때만): `fetched` 수집일 `[처음, 마지막]`, `complexes` 실거래 단지 수, `matched` 단지 정보와 이은 단지 수, `methods` 이은 방법별 수(`road`·`jibun`·`bonbun`·`name`), `with_households` 세대수가 있는 단지 수, `area_conflicts` 전용면적별 세대수가 실거래 면적과 크게 어긋나 `cx.ab`를 비운 단지 수, `recent_complexes`·`recent_with_households` 최근 12개월 거래가 있는 단지 수와 그중 세대수가 있는 수, `recent_trade_share` 최근 12개월 거래 중 세대수가 있는 단지의 비율 |
| `location` | 단지 위치 지표(있을 때만, v0.9~, `docs/location.md`): `complexes` 앱 목록 단지 수, `with_coords` 그중 좌표가 있는 단지 수, `stations` 비교한 역 수(이름으로 묶음), `coords_source` 좌표 출처, `coords_by_source` 출처별 단지 수(`parcel` 필지 중심, `road_building` 도로명주소 건물 중심, v0.11~), `distance`·`height` 값의 뜻, `within_800m_share` 직선 800m 안 단지 비율, `st_m_median` 역까지 거리 중위값(m), `abs_hd_m_median` 높이 차 크기 중위값(m), `walk_m` 역세권 기준 직선거리(m), `walk_note` 그 설명, `dem_attribution` 표고 자료 출처 표기 |
| `school` | 학군 지표(있을 때만, v0.10~, `docs/school_zone.md`): `complexes` 값이 있는 단지 수, `elementary` 비교한 공립 초등학교 수, `elementary_source` 학교 위치 출처, `el_m_median` 초등학교까지 거리 중위값(m), `academy_radius_m` 학원 수를 세는 반경(m), `academy_source` 학원 자료 출처. 학원 건물 좌표를 받은 뒤에는 `academies_fetched_at` 학원 목록 수집 시각, `buildings`·`buildings_found` 학원 건물 수와 좌표를 찾은 수, `academies`·`academies_found` 학원·교습소 수와 그중 센 수, `ac_n_median` 반경 안 학원 수 중위값 |
| `commute` | 업무지구 접근성(있을 때만, v0.10~, `docs/commute.md`): `source` 지하철 시간 출처, `search_dt` 검색 일시, `stations`·`stations_with_times` 역 수와 네 업무지구 시간이 모두 있는 역 수, `complexes` 값이 있는 단지 수, `destinations` 업무지구 `[{key, name, stations, weight}]`, `walk_m_per_min`·`first_wait_min`·`search_m`·`full_min`·`zero_min` 계산 기준(`config/commute.yaml`), `median_min` 업무지구별 시간 중위값(분) |
| `market` | 서울 시장 흐름과 시장 흐름별 과거 기록 기준(v0.16~, `config/market.yaml`, `docs/market.md`): `max_years` 본 해 수, `min_units` 서울·구 변화를 낼 최소 단위 수, `clip` 해마다 차이를 자르는 크기, `min_years` 상승기 탄력·약세기 방어력을 낼 최소 해 수, `phase` 흐름 기준 `{strong, weak, labels: {up, mid, down}}`, `years` 해마다 `[k, 창 시작일, 창 끝일, 서울 같은 단지 기준 변화(창 k+1 → 창 k), 비교 단위 수, 흐름(up/mid/down/null)]`(k 오름차순), `gu` 구별 `{구코드: [[k, 같은 단지 기준 변화(단위가 적으면 null), 단위 수], ...]}`, `coverage` 목록 단위 수와 `mu`·`mw` 값이 있는 단위 수 |
| `macro` | 금리·주가(있을 때만, v0.16~, 한국은행 ECOS, `scripts/collect_macro_v1.py`): `source`, `fetched_at` 수집 시각, `series` 계열별 `{name, unit, table, stat, item, first, last, months}`, `min_months` 창 평균을 낼 최소 달 수, `dims` 나눠 보기 이름·묶음(`config/macro.yaml`), `years` 해마다 `{k, base_rate·mortgage_rate·ktb3·kospi: [창 평균, 앞 창 대비 변화(코스피는 비율, 금리는 %p)]}`, `hikes` 기준금리를 올리던 기간 `[[첫 인상 달, 마지막 인상 달], ...]`("YYYY-MM"), `base_steps` 기준금리 계단(v0.26~, 가격 추이 아래 띠) `{last: 마지막 달, steps: [["YYYY-MM", 연%], ...]}`(첫 달과 값이 바뀐 달만, 월말 값) |
| `lines` | 지하철 노선으로 찾기(있을 때만, v0.17~, `config/lines.yaml`, `docs/lines.md`): `radius` 역에서 직선거리 선택지 `{options, default}`(m), `max_m` 노선 파일에 실은 단지의 최대 직선거리(m), `transfer_max_m` 같은 이름 다른 노선 역을 환승역으로 보는 거리(m), `items` 고를 수 있는 노선(설정 순서) `[{id, name, color, ns 실린 역 수, nc max_m 안 단지 수, gus 그 단지가 있는 구 코드}]`, `other` 단지가 없어 고를 수 없는 노선 `[{id, name, color}]`(환승 표시용), `built_at`·`source` 역 순서 표를 만든 시각과 출처 |
| `value` | 조건 대비 가격(있을 때만, v0.15~, `docs/value.md`): `bandwidth_m`·`same_gu_only`·`gu_prior`·`weight_cap`·`comparables` 계산 기준(`config/value.yaml`), `same_group` 같은 평형(면적 그룹)끼리만 비교하는지·`group_prior` 같은 구·같은 평형 평균을 구 평균 쪽으로 당기는 무게(v0.20~, 없으면 모든 평형을 섞어 비교한 v0.19까지 자료), `comp_min_hh` 비교 단지 최소 세대수·`comparable_units` 비교에 쓸 수 있는 단위 수(v0.21~, 0이거나 없으면 제한 없음), `hide_unknown_hh` 세대수를 모르는 단지는 조건 대비 가격을 싣지 않는지·`hidden_units` 그래서 싣지 않은 단위 수(v0.23~), `label` 화면 표현 경계 `{low, high, very_low, very_high}`, `accuracy` 자기 단지를 빼고 맞힌 오차 `{median, by_n: [[거래 수 구간, 오차 중위, 단위 수], ...], units, by_hh: [[세대수 구간 이름, 오차 중위, 단위 수, 'big'·'small'·'unknown'], ...]}` (`by_hh`는 v0.21~: 최소 세대수 이상·미만·세대수 정보 없음. v0.23~ `median`·`by_n`·`units`는 싣는 단위로만, `by_hh`는 싣지 않는 단위도 비우기 전 값으로), `shares` 표현별 단위 비율(v0.23~ 싣는 단위로만), `effects` 같은 동네에서 조건 하나만 다를 때 ㎡당 가격 차이 `[[설명, 배수 − 1], ...]`, `units`·`dongs` 회귀에 쓴 단위·법정동 수 |
| `solo` | 나홀로 아파트 판정(있을 때만, v0.19~, `config/solo.yaml`, `docs/solo.md`): `radius_m` 주변 단지를 찾는 직선 반경(m), `multi_dong` 이 동 수 이상인 단지를 주변 아파트 단지로 셈, `trade_since` 실거래 신고 동 이름을 센 기간의 시작일, `zone` 상업지역 판정 자료 `{source, date}`(없으면 null), `built_at` 판정 표를 만든 시각, `counts` 앱 목록 단지 기준 `{complexes, judged 판정한 단지, one 1개 동, solo 나홀로, by_source 동 수 출처별 단지 수}` |
| `map` | 지도(있을 때만, v0.22~, `config/basemap.yaml`, `docs/map.md`): `release` Overture 배포본, `fetched` 바탕 자료를 받은 날 `[처음, 마지막]`, `built_at` 바탕 지도를 만든 시각, `attribution` 화면에 적는 출처, `v` 파일 형식 번호(앱이 아는 번호와 다르면 지도를 쓰지 않음), `points` 위치 점이 있는 단지 수, `bytes` 파일 크기 `{base, roads}`(바이트, 작은 길 파일이 없으면 `roads`는 null) |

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
| `dd` | 전고점 대비 = 지금 기준 가격 ÷ 전고점 − 1 (예: -0.12 = 12% 낮음, 양수면 전고점보다 높음. v0.8~) |
| `jr` | 전세가율 (같은 전용면적끼리 최근 12개월 신규 전세 보증금 중위 ÷ 매매 중위, 면적이 여러 개면 매매 거래 수로 가중평균. 짝지을 면적이 없으면 null) |
| `amin`, `amax` | 최근 12개월 거래의 전용면적 최소·최대 |
| `lo` | 표본 적음 (최근 12개월 거래 < 3) |
| `ld`, `lp` | 마지막 거래일, 금액 |
| `nw` | 지금 기준 가격(추정, 만원, v0.8~). 앱은 목록 가격·가격대·예산 비교에 이 값을 쓰고, 없으면(옛 자료) `med`를 쓴다 |
| `nwn` | 지금 기준 가격에 쓴 거래 수 (1~3) |
| `na` | 지금 기준 가격의 기준 전용면적(㎡): 최근 12개월 거래 전용면적의 중위값 |
| `st` | 마지막 거래가 `now_price.stale_days`일보다 오래됨 (화면에 "마지막 거래 N개월 전") |
| `hh` | 세대수 (공동주택 단지 정보, 같은 도로명주소로 따로 등록된 임대 단지 포함). 단지 정보와 잇지 못한 단지는 null |
| `sn` | 가장 가까운 지하철역 이름 (v0.9~, 좌표가 없는 단지는 없음) |
| `sd` | 그 역까지 직선거리(m) |
| `hd` | 높이 차 = 단지 지면 높이 − 역 지면 높이(m, 근사). 점수에는 절댓값을 쓴다 |
| `el` | 가장 가까운 공립 초등학교까지 직선거리(m) (v0.10~, 좌표가 없는 단지는 없음) |
| `ac` | 직선 `school.academy_radius_m` 안 학원·교습소 수 (학원 건물 좌표를 받은 뒤, 없으면 null) |
| `cm` | 업무지구 접근성 원값 0~3.5 (경로 시간표를 받은 뒤, 없으면 없음) |
| `vr` | 조건 대비 가격 = 지금 기준 ㎡당 가격 ÷ 예상 ㎡당 가격 − 1 (v0.15~, `docs/value.md`). −0.18 = 같은 구 주변 단지 시세를 이 단지 조건으로 고친 값보다 18% 낮음. v0.23~ 세대수(`hh`)를 모르는 단지는 null(`ve`도 null, 상세 `vc`는 빈 목록·`vp`는 null) |
| `ve` | 예상 가격(만원) = 예상 ㎡당 가격 × `na` |
| `mu` | 상승기 탄력(v0.16~, `docs/market.md`): 서울이 많이 오른 해(같은 단지 기준 +5% 이상)에 같은 구 가운데보다 더 오른 정도(해마다 ±30%p에서 자름)의 평균. 그런 해가 3번 미만이면 null |
| `mw` | 약세기 방어력(v0.16~): 서울이 약했던 해(+2% 미만, 내린 해 포함)에 같은 구 가운데보다 더 오른 정도의 평균. 그런 해가 3번 미만이면 null |
| `dn` | 동 수 (v0.19~, `docs/solo.md`): 공동주택 단지 정보 동수와 실거래 신고 동 이름 수 중 큰 값, 동마다 나뉜 단지는 묶어 더한 값. 모르면 null. 판정 표가 없으면 키가 없다 |
| `so` | 나홀로 판정 비트 (v0.19~): 1 = 1개 동, 2 = 직선 `solo.radius_m` 안에 동이 `solo.multi_dong`개 이상인 다른 아파트 단지 없음, 4 = 상업지역(용도지역 자료가 있을 때). 나홀로 = 1이면서 2 또는 4. 판정 못 하면 null |

## detail/{구코드}.json — 상세

`{code, name, as_of, units: {"{id}|{g}": {...}}, cx: {"{id}": {...}}, lc: {"{id}": {...}}, nm: {"{id}": 단지명}, sl: {"{id}": {...}}}` (`nm`은 v0.15~, `vc`에 나오는 비교 단지 이름. `sl`은 v0.19~, 판정 표가 있을 때만)

| 키 | 뜻 |
|---|---|
| `jibun`, `road` | 지번, 도로명 |
| `w` | 창 k별 `[k, 중위가, 거래 수, ㎡당 중위가]` (거래가 있는 창만). k=0이 최근 12개월, 5·10이 5·10년 전 같은 12개월 |
| `peak`, `now` | 전고점 `[qi, 4개 분기 이동 중위가]`, 마지막 분기 이동 중위가 (`now`는 지금 기준 가격이 아니다) |
| `jn` | 최근 12개월 신규 전세 거래 수 (이 단지·면적 그룹 전체, 갱신 계약 제외) |
| `jt` | 같은 전용면적끼리 짝지은 전세가율 표 `[전용면적(1㎡ 단위로 내림), 매매 수, 매매 중위, 신규 전세 수, 전세 보증금 중위, 전세가율]` |
| `jy` | 창 k별 전세가율 `[k, 전세가율, 짝지은 매매 수, 짝지은 전세 수]` (같은 면적끼리, 면적이 여러 개면 매매 수로 가중평균) |
| `q` | 분기별 `[qi, 중위가, 거래 수]` |
| `y` | 연도별 `[연도, 중위가, 거래 수]` |
| `tr` | 최근 거래 `[계약일, 층, 금액, 전용면적, 유형]`. 유형 `중`=중개거래, `직`=직거래, 빈 값=구분 없음(옛 자료) |
| `nt` | 지금 기준 가격에 쓴 거래 `[계약일, 층, 금액, 전용면적, 보정 배수]` (최근 것부터, v0.8~). 보정 배수 × 금액 = 기준 달 수준 |
| `vc` | 조건 대비 가격의 비교 단위 `[단지 ID, 면적 그룹, 거리 m, ㎡당 지금 기준 가격(만원), 조건 보정 배수, 몫]` (무게가 큰 순, v0.15~, v0.20~ 같은 면적 그룹만, v0.21~ 세대수 `comp_min_hh` 이상 단지만). ㎡당 가격 × 보정 배수 = 이 단지 조건으로 고친 값. 이름은 파일의 `nm` |
| `vp` | 예상 가격에서 구 평균(이 단지 빼고, v0.20~ 구의 같은 평형 평균, v0.21~ `comp_min_hh` 이상 단지만)이 차지한 몫 (주변 단지가 적을수록 큼) |
| `mh` | 해마다 `[k, 이 단위 변화(창 k+1 → 창 k ㎡당 중위가, 두 창 모두 3건 이상), 같은 구 가운데 대비 차이(±`market.clip`에서 자름, 구 값이 없으면 null)]` (v0.16~). 서울 흐름은 `meta.market.years`의 같은 k |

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

`lc` — 단지(id)별 위치 지표 (v0.9~, `docs/location.md`). 좌표가 있는 단지만 있다.

| 키 | 뜻 |
|---|---|
| `lat`, `lon` | 단지 좌표 (대표 지번 필지 중심) |
| `sn`, `sl` | 가장 가까운 지하철역, 그 역의 노선("·"로 이음) |
| `sd` | 그 역까지 직선거리(m) |
| `n8` | 직선 800m 안 역 수 (역 이름 기준) |
| `g`, `sg` | 단지 지면 높이, 역 지면 높이(m, Copernicus DEM에서 추정한 근사치) |
| `hd` | 높이 차 `g − sg`(m). 양수면 역에서 단지로 오르막 |
| `en`, `ed`, `e8` | 가장 가까운 공립 초등학교 이름, 직선거리(m), 직선 800m 안 공립 초등학교 수 (v0.10~) |
| `an`, `ab` | 반경 안 학원·교습소 수, 그 학원이 든 건물 수 (학원 건물 좌표를 받은 뒤) |
| `cw` | 업무지구별 시간 `{key: [분, 출발역, 걷기 분, 환승 수]}` (경로 시간표를 받은 뒤) |
| `cr` | 업무지구 접근성 원값 (목록 `cm`과 같음) |

`sl` — 단지(id)별 나홀로 판정 근거 (v0.19~, `docs/solo.md`). 좌표와 동 수로 판정한 단지만 있다.

| 키 | 뜻 |
|---|---|
| `dn` | 동 수 (목록 `dn`과 같음) |
| `ds` | 동 수 출처: `kapt` 공동주택 단지 정보, `trade` 실거래 신고 동 이름(2023년~), `blank` 동 이름 없이 신고돼 1개 동으로 어림, `group` 동마다 나뉜 실거래 단지를 묶음 |
| `gn` | 묶은 실거래 단지 수 (묶지 않았으면 1) |
| `nr`, `mn` | 직선 `meta.solo.radius_m` 안 다른 단지 수, 그중 동이 `meta.solo.multi_dong`개 이상인 단지 수 |
| `z` | 용도지역 이름 (자료가 있을 때만, 없으면 null) |
| `so` | 판정 비트 (목록 `so`와 같음) |

## lines/{노선id}.json — 지하철 노선으로 찾기 (v0.17~)

`{id, name, color, st: [...]}`. `st`는 노선 역을 역 순서대로 적은 것이다(서울 안이거나 `max_m` 안에 단지가 있는 역만, 순서와 구간은 `data/ref/line_stations.csv`, 설명은 `docs/lines.md`).

| 키 | 뜻 |
|---|---|
| `n` | 역 이름 |
| `no` | 공식 역 번호 (경로 자료에 없으면 null) |
| `x` | 갈아탈 수 있는 노선 id (같은 이름 다른 노선 역이 `transfer_max_m` 안, 설정 순서). 없으면 키 없음 |
| `r` | 이 역부터 새 구간: `{f: 갈라지거나 이어지는 역, k: 'b' 갈라짐 / 'c' 이어짐, nm: 갈래 이름(있을 때)}`. 실린 첫 역에는 달지 않는다 |
| `lp` | 순환: 이 역 다음은 `lp` 역으로 이어진다 |
| `c` | `[[단지 ID, 직선거리 m], ...]` 이 노선에서 이 역이 가장 가까운 단지(`max_m` 안, 가까운 순). 단지 ID는 목록의 `id` |

## map/ — 지도 (v0.22~)

바탕 지도 `base.json`·`roads.json`은 `scripts/build_basemap_v1.py`가, 단지 위치 `points.json`은 `scripts/build_app_data_v2.py`가 만든다(설명은 `docs/map.md`).
좌표는 모두 같은 **평면 좌표**(m, 정수): x = (경도 − `proj.lon0`) × `proj.kx`, y = (`proj.lat0` − 위도) × `proj.ky`(y는 아래쪽이 +).
선·고리 `Enc`는 `[x0, y0, dx1, dy1, …]`(첫 점 + 앞 점과의 차이)이고 고리는 닫는 점을 빼고 적는다. 칸 `[x0, y0, x1, y1, 도형들]`은 2.5km 칸으로, 선은 칸 경계로 자르고 면은 대표점이 든 칸에 통째로 넣는다.

| 파일 · 키 | 뜻 |
|---|---|
| `base.json` `v`, `proj`, `size`, `seoul`, `cell` | 형식 번호, 평면 좌표 기준 `{lon0, lat0, kx, ky}`, 받은 범위 크기 `[가로, 세로]`(m, 범위는 (0, 0)~`size`), 서울 범위 `[x0, y0, x1, y1]`, 칸 크기(m) |
| `base.json` `adm` | 행정 경계선 `{o: 서울 바깥 경계, g: 구 사이, n: 이웃 시·군·구끼리}` 각각 `Enc` 목록 (같은 경계는 한 번만) |
| `base.json` `gu` | 서울 구 `[{c 구코드, n 이름, l 이름 자리 [x, y], f 면 [[바깥 고리, 구멍…], …]}]` |
| `base.json` `nb` | 이웃 시·군·구 이름과 자리 `[{n, l}]` (범위 안 2㎢ 이상 보이는 곳만) |
| `base.json` `water`, `green` | 물·녹지 면 칸 목록 (칸의 도형 = `[바깥 고리, 구멍…]`) |
| `base.json` `stream` | 이름 있는 하천 선 칸 목록 |
| `base.json` `road` | 큰길 선 칸 목록 `{m: 고속·도시고속도로, p: 주간선}` (같은 이름끼리 이어 붙임) |
| `base.json` `lines` | 지하철 노선 `[{id, name, color, p: 구간별 Enc}]` (역 사이를 곧게 이은 선, `config/lines.yaml` 순서) |
| `base.json` `st` | 역 `[{n 이름, m: [[노선 id, x, y], …]}]` (이름으로 묶은 405곳, 환승역은 노선마다 점) |
| `base.json` `info` | `{release, fetched, built_at, attribution}` (meta `map`과 같음) |
| `roads.json` | `{v, road: {s: 보조간선, t: 집산도로}}` 선 칸 목록. 앱은 확대했을 때만 받는다 |
| `points.json` | `{id: [단지 ID…](정렬), xy: [x0, y0, x1, y1, …]}` 앱 목록 단지 중 좌표가 있는 단지(목록의 `id`와 같음) |

## now_check.json — 지금 기준 가격 과거 검증 (v0.8~)

`scripts/backtest_now_price_v1.py`가 만든다(설명은 `docs/now_price.md`). 앱은 상세 "지금 기준 가격은 이렇게 구했습니다"에서 쓴다.

| 키 | 뜻 |
|---|---|
| `as_of`, `hold_months` | 데이터 기준일, 견준 기간(시점 뒤 몇 개월의 실제 거래) |
| `dates`, `units` | 검증 시점(최근 것부터)과 시점별 비교 단위 수 |
| `now`, `med12` | 지금 기준 가격, 최근 12개월 중위가의 시점별 `mdape`(차이 중위값), `bias`(치우침), `within5`(±5% 안 비율), `p90`(90% 지점) |
| `pooled` | 모든 시점을 합친 지금 기준 가격의 `mdape`, `p90` |
| `by_age` | `[하한일, 상한일, 단위×시점 수, 차이 중위값, 90% 지점]`: 가장 최근 거래가 (하한, 상한]일 전인 경우 |
| `by_n` | `[쓴 거래 수, 단위×시점 수, 차이 중위값, 90% 지점]` |

## backtest.json — 점수 기준 과거 검증

`scripts/backtest_signals_v7.py`가 만든다(설명은 `docs/backtest.md`, v0.15~ 20년, v0.16~ 나눠 보기). 앱은 "내 기준" 칸에서 기준마다 검증 결과 한 줄과 구간별 표를 보여 주고, "과거 검증 반영" 점수에 `buckets`의 `used`를 쓴다.

`{as_of, dates: [기준 시점...], signals: {key: {name, desc, h1, h2}}, buckets: {key: {...}}, dims: {...}, regimes: {...}}`

| 키 | 뜻 |
|---|---|
| `dates` | 기준 시점(해마다 데이터 기준일과 같은 월·일, 2006~2024. v0.14까지는 2019~2024) |
| `signals.{key}` | 기준(`c1`·`c2`·`c3`·`c5` 상승률, `dd` 전고점 대비, `rn` 구 대비 수준, `rg` 구 대비 수준 변화, `jr` 전세가율, `jg` 전세가율 변화, `age` 연식, `n` 거래량, `hh` 세대수, `sd` 역까지 거리, `hl` 높이 차, `el` 초등학교 거리, `ac` 학원 수, `cm` 업무지구 접근성, `vr` 조건 대비 가격, v0.16~ `mu` 상승기 탄력, `mw` 약세기 방어력) |
| `h1`, `h2` | 기준 시점 다음 1년·2년 변화로 본 결과. `dates` 비교한 시점 수, `rho` 같은 구 안 순위 상관의 평균, `pos` 상관이 양수였던 시점 수, `spread` 구 안 기준값 상위 20% 단위와 하위 20% 단위의 이후 변화 중위값 차이(시점 평균), `spos` 그 차이가 양수였던 시점 수, `verdict` 높을수록 / 낮을수록 / 일정하지 않음 / 판단 보류 (판정 규칙은 `docs/backtest.md`).<br>`camps` 정부 계열별 `{계열: [ρ 평균, 양수 시점, 시점 수]}` (v0.15~).<br>`dims` 나눠 보기별 `{나눠 보기: {묶음: [ρ 평균, 양수 시점, 시점 수]}}` (v0.16~, `h1`만) |
| `buckets.{key}` | 구간별 비교(v0.15~). `kind` edges(경계) / q5(구 안 5분위), `edges` 구간 아래 경계(null = −∞), `labels` 구간 이름(마지막에 "자료 없음"·"지금 목록에 없는 단지"가 붙을 수 있음), `n` 구간별 단위×시점 수.<br>`uni`·`upos`·`udates` 이 기준만으로 나눈 구간의 이듬해 변화 − 같은 구·시점 가운데(시점 평균), 양수였던 시점 수, 시점 수.<br>`joint`·`jpos` 다른 기준을 함께 고려한 값(시점마다 모든 기준 구간을 한 회귀에 넣음)과 양수 시점 수, `used` 시점마다 엇갈린 만큼 0 쪽으로 줄인 값(과거 검증 반영 점수에 씀).<br>`byd` 나눠 보기별 `{나눠 보기: {묶음: {uni, upos, joint, jpos, dates}}}` (v0.16~, 정부 계열은 `byd.gov`). v0.15의 `byg`(정부 계열만)는 v0.16부터 싣지 않는다(앱은 둘 다 읽는다) |
| `dims` | 나눠 보기 정의(v0.16~): `{gov 정부 계열, market 서울 시장 흐름, kospi 주가 흐름, base_rate 금리 흐름: {name, labels: {묶음: 이름}, by_date: [기준 시점마다 묶음(없으면 null)]}}`. 비교한 해(기준 시점 다음 12개월 → 그다음 12개월)의 흐름으로 나눈다. 주가·금리는 금리·주가 자료가 있을 때만 |
| `regimes` | 정부 기간(`config/regimes.yaml`, v0.15~): `camps` 계열 이름 `{민주, 보수}`, `presidents` `[{name, party, camp, start, end}]`, `by_date` 기준 시점마다 `[대통령, 계열]`(비교 기간(기준 시점 뒤 6~18개월)에 가장 오래 재임한 대통령) |
