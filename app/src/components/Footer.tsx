import type { Meta } from '../lib/types';

/** 모든 화면 하단 고지: 과거 수익률, 출처와 기준일, 신고 지연, 계산 가정 */
export function Footer({ meta }: { meta: Meta }) {
  const sources = meta.rent_available ? meta.sources : meta.sources.slice(0, 1);
  return (
    <footer className="band foot">
      <div className="wrap">
        <p>
          과거 가격 변화는 앞으로의 수익을 보장하지 않습니다. 이 화면은 공개된 실거래 자료를 정리한 정보이며, 특정 단지나
          매물의 매수를 권하지 않습니다. "내 기준 점수"는 내가 고른 기준과 가중치로 지금 후보 안에서 매긴 상대 순위이며 미래
          가격을 예측하지 않습니다.
        </p>
        <p>
          자료: {sources.map((s) => `${s.name}(${s.provider} ${s.id})`).join(', ')} · 계약 {meta.data_range.from}~
          {meta.data_range.to} · 데이터 기준일 {meta.as_of}
        </p>
        <p>
          실거래는 계약 후 30일 안에 신고하므로 최근 1~2개월 거래는 아직 덜 들어왔을 수 있습니다. 해제된 거래와 토지임대부
          주택은 빼고, 직거래는 중위가·지금 기준 가격 계산에서 뺍니다. 지금 기준 가격은 최근 거래를 같은 구 아파트값 흐름으로
          맞춘 추정치이며 매물 호가가 아닙니다.
        </p>
        {meta.location && (
          <p>
            단지 위치: {meta.location.coords_source}. 지하철역: 국가철도공단 도시광역철도 역사정보(철도데이터포털)를 서울교통공사
            역 좌표로 검증. 역까지 거리는 직선, 높이는 근사치입니다. 표고: {meta.location.dem_attribution}.
            {meta.school && ` 학교: ${meta.school.elementary_source}.`}
            {meta.school?.academies_found != null && ` 학원: ${meta.school.academy_source}.`}
            {meta.commute && ` 지하철 시간: ${meta.commute.source}.`}
          </p>
        )}
        <p>
          부대비용은 {meta.costs.assumption} 가정이며 세율·요율은 {meta.costs.checked_at}에 확인한 기준입니다. 중개보수는
          법정 상한, 등기·법무 비용은 추정치라 실제 금액과 다를 수 있습니다.
        </p>
      </div>
    </footer>
  );
}
