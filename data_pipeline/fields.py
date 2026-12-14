"""실거래가 API 응답 필드 사전.

docs/api_fields.md 생성(scripts/probe_api_v1.py)과 정제 단계가 같은 사전을 쓴다.
공식 출력 명세가 공개 페이지에 없어서, "설명"은 실제 응답 값과 필드명을 보고 해석한 것이다.
확인 근거와 값 관찰 결과는 docs/api_fields.md에 남긴다.

자료형(kind)
- str    : 문자열 그대로
- int    : 정수 (예: 층, 연도)
- float  : 실수 (예: 전용면적)
- amount : 쉼표가 들어간 만원 단위 금액 문자열 → 정수(만원)
- date   : "yy.mm.dd" 형태의 날짜 문자열
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldSpec:
    column: str        # 정제 후 컬럼명
    label: str         # 한국어 설명
    kind: str = "str"  # 자료형 (위 설명 참고)
    note: str = ""     # 비고


# 국토교통부_아파트 매매 실거래가 상세 자료 (15126468)
# 2026-12-14 실제 응답에서 32개 필드 모두 확인
TRADE_FIELDS: dict[str, FieldSpec] = {
    # 위치·단지
    "sggCd": FieldSpec("sgg_cd", "시군구코드 (법정동코드 앞 5자리, 요청한 LAWD_CD와 같음)"),
    "umdCd": FieldSpec("umd_cd", "법정동 읍면동코드 (법정동코드 뒤 5자리)"),
    "umdNm": FieldSpec("umd_name", "법정동 이름"),
    "aptSeq": FieldSpec("apt_seq", "단지 일련번호 (시군구코드-번호)", note="단지 식별자로 사용"),
    "aptNm": FieldSpec("apt_name", "단지명"),
    "aptDong": FieldSpec("apt_dong", "아파트 동", note="옛 자료는 빈 값"),
    "jibun": FieldSpec("jibun", "지번 (본번-부번)"),
    "landCd": FieldSpec("land_cd", "지번 구분코드 (1: 일반 대지로 추정)"),
    "bonbun": FieldSpec("bonbun", "지번 본번 (4자리, 0 채움)"),
    "bubun": FieldSpec("bubun", "지번 부번 (4자리, 0 채움)"),
    "roadNm": FieldSpec("road_name", "도로명"),
    "roadNmSggCd": FieldSpec("road_sgg_cd", "도로명주소 시군구코드"),
    "roadNmCd": FieldSpec("road_cd", "도로명코드"),
    "roadNmSeq": FieldSpec("road_seq", "도로명 일련번호"),
    "roadNmbCd": FieldSpec("road_basement_cd", "도로명 지상/지하 구분 (0: 지상)"),
    "roadNmBonbun": FieldSpec("road_bonbun", "건물 본번 (5자리, 0 채움)"),
    "roadNmBubun": FieldSpec("road_bubun", "건물 부번 (5자리, 0 채움)"),
    "buildYear": FieldSpec("build_year", "건축년도 (준공연도)", "int"),
    # 거래 내용
    "dealYear": FieldSpec("deal_year", "계약 연도", "int"),
    "dealMonth": FieldSpec("deal_month", "계약 월", "int"),
    "dealDay": FieldSpec("deal_day", "계약 일", "int"),
    "dealAmount": FieldSpec("price", "거래금액 (만원, 쉼표 포함 문자열)", "amount"),
    "excluUseAr": FieldSpec("area_m2", "전용면적 (㎡)", "float"),
    "floor": FieldSpec("floor", "층 (지하는 음수일 수 있음)", "int"),
    # 거래 상태·당사자
    "cdealType": FieldSpec("cancel_flag", "해제 여부 (O: 해제된 거래)", note="집계에서 제외"),
    "cdealDay": FieldSpec("cancel_date", "해제 사유 발생일 (yy.mm.dd)", "date"),
    "dealingGbn": FieldSpec("deal_method", "거래유형 (중개거래 / 직거래)", note="옛 자료는 빈 값"),
    "estateAgentSggNm": FieldSpec("agent_sgg", "중개사 소재지 (여러 곳이면 쉼표로 구분)", note="옛 자료는 빈 값"),
    "rgstDate": FieldSpec("registration_date", "등기 일자 (yy.mm.dd)", "date", note="등기 전이면 빈 값"),
    "slerGbn": FieldSpec("seller_type", "매도자 구분 (개인 / 법인 / 공공기관 / 기타)", note="옛 자료는 빈 값"),
    "buyerGbn": FieldSpec("buyer_type", "매수자 구분 (개인 / 법인 / 공공기관 / 기타)", note="옛 자료는 빈 값"),
    "landLeaseholdGbn": FieldSpec("land_leasehold", "토지임대부 아파트 여부 (Y / N)"),
}

# 국토교통부_아파트 전월세 실거래가 자료 (15126474)
# 2026-12-14 실제 응답으로 확인한 25개 필드 (docs/api_fields.md). 계약구분·종전 계약 값은 2021년 무렵부터 채워진다.
RENT_FIELDS: dict[str, FieldSpec] = {
    "sggCd": FieldSpec("sgg_cd", "시군구코드"),
    "umdNm": FieldSpec("umd_name", "법정동 이름"),
    "aptNm": FieldSpec("apt_name", "단지명"),
    "aptSeq": FieldSpec("apt_seq", "단지 일련번호"),
    "jibun": FieldSpec("jibun", "지번"),
    "buildYear": FieldSpec("build_year", "건축년도", "int"),
    "dealYear": FieldSpec("deal_year", "계약 연도", "int"),
    "dealMonth": FieldSpec("deal_month", "계약 월", "int"),
    "dealDay": FieldSpec("deal_day", "계약 일", "int"),
    "deposit": FieldSpec("deposit", "보증금 (만원, 쉼표 포함 문자열)", "amount"),
    "monthlyRent": FieldSpec("monthly_rent", "월세 (만원, 0이면 전세)", "amount"),
    "excluUseAr": FieldSpec("area_m2", "전용면적 (㎡)", "float"),
    "floor": FieldSpec("floor", "층", "int"),
    "contractTerm": FieldSpec("contract_term", "계약기간"),
    "contractType": FieldSpec("contract_type", "계약구분 (신규 / 갱신)"),
    "useRRRight": FieldSpec("renewal_right_used", "갱신요구권 사용 여부"),
    "preDeposit": FieldSpec("prev_deposit", "종전 계약 보증금 (만원)", "amount"),
    "preMonthlyRent": FieldSpec("prev_monthly_rent", "종전 계약 월세 (만원)", "amount"),
    # 도로명 필드는 매매 API와 달리 전부 소문자 이름으로 온다 (2026-12-14 실제 응답 확인)
    "roadnm": FieldSpec("road_name", "도로명주소 (건물번호 포함)"),
    "roadnmsggcd": FieldSpec("road_sgg_cd", "도로명주소 시군구코드"),
    "roadnmcd": FieldSpec("road_cd", "도로명코드"),
    "roadnmseq": FieldSpec("road_seq", "도로명 일련번호"),
    "roadnmbcd": FieldSpec("road_basement_cd", "도로명 지상/지하 구분 (0: 지상)"),
    "roadnmbonbun": FieldSpec("road_bonbun", "건물 본번 (5자리, 0 채움)"),
    "roadnmbubun": FieldSpec("road_bubun", "건물 부번 (5자리, 0 채움)"),
}

FIELDS_BY_KIND = {"trade": TRADE_FIELDS, "rent": RENT_FIELDS}
