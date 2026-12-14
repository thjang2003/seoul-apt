# 실거래가 API 응답 필드 매핑

> 자동 생성: `python3 scripts/probe_api_v1.py` · 생성 시각 2026-12-14 22:11 KST · 이번 실행 호출 수 매매 4회, 전월세 6회
> 상세 페이지에 출력 명세가 없어 **의미는 실제 응답 값과 필드명으로 해석**했다. 사전 정의: `data_pipeline/fields.py`

## 공통 사항

- 요청 파라미터: `serviceKey`, `LAWD_CD`(법정동코드 앞 5자리), `DEAL_YMD`(계약년월 YYYYMM), `pageNo`, `numOfRows`
- 응답: XML(UTF-8). 정상이면 `response/header/resultCode`=`000`, `resultMsg`=`OK`, 거래는 `response/body/items/item`, 건수는 `body/totalCount`
- 오류 응답은 형태가 다르다: `OpenAPI_ServiceResponse/cmmMsgHeader/{errMsg, returnAuthMsg, returnReasonCode}`
  - 관측: 키 없음 → `SERVICE_KEY_IS_NULL` (HTTP 401, code 20) / 활용신청 안 된 키 → `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` (HTTP 403, code 30)
- 금액은 `335,000`처럼 **쉼표가 든 만원 단위 문자열**이다 → 쉼표를 지우고 정수(만원)로 바꾼다.
- 빈 값은 공백 한 칸(`" "`)으로 오는 필드가 있다 → 앞뒤 공백을 지워 빈 문자열로 다룬다(수집 단계에서 처리).
- 페이지 크기: `numOfRows=1000` 요청 시 노원구 2020-07 거래 972건을 한 번에 받음(2026-12-14). 수집은 1000건 단위로 넘긴다.
- 인증키: 새 형식(64자리 16진수) 키는 인코딩/디코딩 값이 같다. 코드는 키를 `params`로 넘겨 인코딩을 한 번만 한다.

## 매매: 국토교통부_아파트 매매 실거래가 상세 자료 (15126468)

- 호출 주소: `https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev`
- 상태: **정상** (resultCode `000`, resultMsg `OK`)
- 확인 호출: 강남구(11680) 202609, numOfRows=1 → 1건 수신, totalCount 130
- 페이지 동작: pageNo=2, numOfRows=1 → 다른 1건 수신 (**pageNo·numOfRows 동작함**)
- 채움률 조사: 202609 전체 130건, 201512 전체 279건 (강남구)
- 응답 원문(1건): `docs/samples/trade_sample.xml`

| 필드 | 의미(해석) | 예시 값 | 채움률 202609 | 채움률 201512 | 정규화 컬럼 | 비고 |
|---|---|---|---|---|---|---|
| `sggCd` | 시군구코드 (법정동코드 앞 5자리, 요청한 LAWD_CD와 같음) | 11680 | 100% | 100% | `sgg_cd` |  |
| `umdCd` | 법정동 읍면동코드 (법정동코드 뒤 5자리) | 10600 | 100% | 100% | `umd_cd` |  |
| `umdNm` | 법정동 이름 | 대치동 | 100% | 100% | `umd_name` |  |
| `aptSeq` | 단지 일련번호 (시군구코드-번호) | 11680-205 | 100% | 100% | `apt_seq` | 단지 식별자로 사용 |
| `aptNm` | 단지명 | 대치삼성 | 100% | 100% | `apt_name` |  |
| `aptDong` | 아파트 동 | (빈 값) | 41% | 0% | `apt_dong` | 옛 자료는 빈 값 |
| `jibun` | 지번 (본번-부번) | 1014-3 | 100% | 100% | `jibun` |  |
| `landCd` | 지번 구분코드 (1: 일반 대지로 추정) | 1 | 100% | 100% | `land_cd` |  |
| `bonbun` | 지번 본번 (4자리, 0 채움) | 1014 | 100% | 100% | `bonbun` |  |
| `bubun` | 지번 부번 (4자리, 0 채움) | 0003 | 100% | 100% | `bubun` |  |
| `roadNm` | 도로명 | 도곡로78길 | 100% | 100% | `road_name` |  |
| `roadNmSggCd` | 도로명주소 시군구코드 | 11680 | 100% | 100% | `road_sgg_cd` |  |
| `roadNmCd` | 도로명코드 | 4166245 | 100% | 100% | `road_cd` |  |
| `roadNmSeq` | 도로명 일련번호 | 01 | 100% | 100% | `road_seq` |  |
| `roadNmbCd` | 도로명 지상/지하 구분 (0: 지상) | 0 | 91% | 97% | `road_basement_cd` |  |
| `roadNmBonbun` | 건물 본번 (5자리, 0 채움) | 00022 | 100% | 100% | `road_bonbun` |  |
| `roadNmBubun` | 건물 부번 (5자리, 0 채움) | 00000 | 100% | 100% | `road_bubun` |  |
| `buildYear` | 건축년도 (준공연도) | 2000 | 100% | 100% | `build_year` |  |
| `dealYear` | 계약 연도 | 2026 | 100% | 100% | `deal_year` |  |
| `dealMonth` | 계약 월 | 9 | 100% | 100% | `deal_month` |  |
| `dealDay` | 계약 일 | 30 | 100% | 100% | `deal_day` |  |
| `dealAmount` | 거래금액 (만원, 쉼표 포함 문자열) | 335,000 | 100% | 100% | `price` |  |
| `excluUseAr` | 전용면적 (㎡) | 97.35 | 100% | 100% | `area_m2` |  |
| `floor` | 층 (지하는 음수일 수 있음) | 5 | 100% | 100% | `floor` |  |
| `cdealType` | 해제 여부 (O: 해제된 거래) | (빈 값) | 1% | 0% | `cancel_flag` | 집계에서 제외 |
| `cdealDay` | 해제 사유 발생일 (yy.mm.dd) | (빈 값) | 1% | 0% | `cancel_date` |  |
| `dealingGbn` | 거래유형 (중개거래 / 직거래) | 중개거래 | 100% | 0% | `deal_method` | 옛 자료는 빈 값 |
| `estateAgentSggNm` | 중개사 소재지 (여러 곳이면 쉼표로 구분) | 서울 강남구, 서울 서초구 | 95% | 0% | `agent_sgg` | 옛 자료는 빈 값 |
| `rgstDate` | 등기 일자 (yy.mm.dd) | (빈 값) | 50% | 0% | `registration_date` | 등기 전이면 빈 값 |
| `slerGbn` | 매도자 구분 (개인 / 법인 / 공공기관 / 기타) | 개인 | 100% | 0% | `seller_type` | 옛 자료는 빈 값 |
| `buyerGbn` | 매수자 구분 (개인 / 법인 / 공공기관 / 기타) | 개인 | 100% | 0% | `buyer_type` | 옛 자료는 빈 값 |
| `landLeaseholdGbn` | 토지임대부 아파트 여부 (Y / N) | N | 100% | 100% | `land_leasehold` |  |

### 값 관찰 (강남구 202609 전체 기준)

- `sggCd`: `11680` 130건
- `landCd`: `1` 130건
- `roadNmSggCd`: `11680` 130건
- `roadNmSeq`: `01` 74건, `04` 17건, `00` 13건, `02` 10건, `03` 9건, `05` 4건, `08` 3건
- `roadNmbCd`: `0` 118건, `(빈 값)` 12건
- `roadNmBubun`: `00000` 130건
- `dealYear`: `2026` 130건
- `dealMonth`: `9` 130건
- `cdealType`: `(빈 값)` 129건, `O` 1건
- `cdealDay`: `(빈 값)` 129건, `26.09.21` 1건
- `dealingGbn`: `중개거래` 123건, `직거래` 7건
- `slerGbn`: `개인` 126건, `법인` 3건, `공공기관` 1건
- `buyerGbn`: `개인` 130건
- `landLeaseholdGbn`: `N` 130건

### 단지 식별

- 응답에 단지 일련번호 `aptSeq`가 있다 → **단지 ID로 `aptSeq`를 쓴다**.
- 표본 130건에서 단지 84곳, (법정동, 지번, 단지명) 조합이 2개 이상인 aptSeq: 0곳

## 전월세: 국토교통부_아파트 전월세 실거래가 자료 (15126474)

- 호출 주소: `https://apis.data.go.kr/1613000/RTMSDataSvcAptRent/getRTMSDataSvcAptRent`
- 상태: **정상** (resultCode `000`, resultMsg `OK`)
- 확인 호출: 강남구(11680) 202609, numOfRows=1 → 1건 수신, totalCount 1351
- 페이지 동작: pageNo=2, numOfRows=1 → 다른 1건 수신 (**pageNo·numOfRows 동작함**)
- 채움률 조사: 202609 전체 1351건, 201512 전체 1534건 (강남구)
- 응답 원문(1건): `docs/samples/rent_sample.xml`

| 필드 | 의미(해석) | 예시 값 | 채움률 202609 | 채움률 201512 | 정규화 컬럼 | 비고 |
|---|---|---|---|---|---|---|
| `sggCd` | 시군구코드 | 11680 | 100% | 100% | `sgg_cd` |  |
| `umdNm` | 법정동 이름 | 개포동 | 100% | 100% | `umd_name` |  |
| `aptNm` | 단지명 | 성원대치2단지아파트 | 100% | 100% | `apt_name` |  |
| `aptSeq` | 단지 일련번호 | 11680-280 | 100% | 100% | `apt_seq` |  |
| `jibun` | 지번 | 12 | 100% | 100% | `jibun` |  |
| `buildYear` | 건축년도 | 1992 | 100% | 100% | `build_year` |  |
| `dealYear` | 계약 연도 | 2026 | 100% | 100% | `deal_year` |  |
| `dealMonth` | 계약 월 | 9 | 100% | 100% | `deal_month` |  |
| `dealDay` | 계약 일 | 5 | 100% | 100% | `deal_day` |  |
| `deposit` | 보증금 (만원, 쉼표 포함 문자열) | 55,000 | 100% | 100% | `deposit` |  |
| `monthlyRent` | 월세 (만원, 0이면 전세) | 0 | 100% | 100% | `monthly_rent` |  |
| `excluUseAr` | 전용면적 (㎡) | 39 | 100% | 100% | `area_m2` |  |
| `floor` | 층 | 7 | 100% | 100% | `floor` |  |
| `contractTerm` | 계약기간 | (빈 값) | 99% | 3% | `contract_term` |  |
| `contractType` | 계약구분 (신규 / 갱신) | (빈 값) | 99% | 3% | `contract_type` |  |
| `useRRRight` | 갱신요구권 사용 여부 | (빈 값) | 19% | 0% | `renewal_right_used` |  |
| `preDeposit` | 종전 계약 보증금 (만원) | (빈 값) | 51% | 1% | `prev_deposit` |  |
| `preMonthlyRent` | 종전 계약 월세 (만원) | (빈 값) | 26% | 0% | `prev_monthly_rent` |  |
| `roadnm` | **사전에 없는 필드 — 의미 확인 필요** | 개포로109길 9 | 100% | 100% | - |  |
| `roadnmbcd` | **사전에 없는 필드 — 의미 확인 필요** | 0 | 87% | 98% | - |  |
| `roadnmbonbun` | **사전에 없는 필드 — 의미 확인 필요** | 00009 | 100% | 100% | - |  |
| `roadnmbubun` | **사전에 없는 필드 — 의미 확인 필요** | 00000 | 100% | 100% | - |  |
| `roadnmcd` | **사전에 없는 필드 — 의미 확인 필요** | 4166040 | 100% | 100% | - |  |
| `roadnmseq` | **사전에 없는 필드 — 의미 확인 필요** | 1 | 100% | 100% | - |  |
| `roadnmsggcd` | **사전에 없는 필드 — 의미 확인 필요** | 11680 | 100% | 100% | - |  |

### 값 관찰 (강남구 202609 전체 기준)

- `sggCd`: `11680` 1351건
- `dealYear`: `2026` 1351건
- `dealMonth`: `9` 1351건
- `contractType`: `갱신` 690건, `신규` 646건, `(빈 값)` 15건
- `useRRRight`: `(빈 값)` 1089건, `사용` 262건
- `roadnmbcd`: `0` 1175건, `(빈 값)` 176건
- `roadnmbubun`: `00000` 1328건, `00001` 9건, `00007` 4건, `00014` 3건, `00003` 2건, `00008` 2건, `00004` 2건, `00005` 1건
- `roadnmseq`: `1` 729건, `0` 269건, `5` 103건, `2` 90건, `3` 78건, `4` 51건, `8` 31건
- `roadnmsggcd`: `11680` 1351건

### 단지 식별

- 응답에 단지 일련번호 `aptSeq`가 있다 → **단지 ID로 `aptSeq`를 쓴다**.
- 표본 1351건에서 단지 290곳, (법정동, 지번, 단지명) 조합이 2개 이상인 aptSeq: 0곳

## 정제 규칙 (수집 → 정제 단계에서 적용)

- 해제 거래: 매매 `cdealType`=`O` 인 행은 집계에서 뺀다 (원본에는 남겨 둔다).
- 직거래: `dealingGbn`=`직거래`로 표시해 두고, 기본 집계 포함 여부는 설정(config)으로 둔다. 옛 자료는 이 값이 비어 있어 중개/직거래를 구분할 수 없다.
- 토지임대부: `landLeaseholdGbn`=`Y` 인 단지는 토지 가격이 빠진 가격이라 일반 단지와 따로 다룬다.
- 계약일: `dealYear`·`dealMonth`·`dealDay`를 합쳐 날짜로 만든다.
- 단지 ID: 매매는 `aptSeq`. 전월세에 `aptSeq`가 없으면 시군구코드 + 법정동 + 지번 + 단지명 조합으로 매매 단지와 맞춘다.
