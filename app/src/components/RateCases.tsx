// 금리가 1%p 바뀌면 (v0.16~, 사용자 요청 "거시 점수는 빼고 팩트 위주로"): 같은 조건에서 금리만 −1%p·지금·+1%p로 바꿔 계산한다.
// 연소득으로 계산할 때는 매수 가능 가격·대출 한도·월 상환액, 대출을 직접 넣었을 때는 그 대출의 월 상환액. 금리 전망이 아니라 계산 예시다.
import { eok, won } from '../lib/format';
import { paymentCases, RATE_STEP } from '../lib/loan';
import type { RateCase } from '../lib/recommend';

const dText = (d: number) => (d === 0 ? '지금' : `${d < 0 ? '−' : '+'}${Math.abs(d)}%p`);
const rText = (r: number) => `${r.toFixed(2).replace(/0$/, '').replace(/\.0$/, '')}%`;

/** 연소득으로 계산: 매수 가능 가격(85㎡ 이하)·대출 한도·필요한 대출의 월 상환액 */
export function RateCasesIncome({ cases, stress, years, repayment }: { cases: RateCase[]; stress: number; years: number; repayment: string }) {
  if (cases.length < 2) return null;
  const now = cases.find((c) => c.d === 0);
  const same = now != null && cases.every((c) => Math.round(c.loan) === Math.round(now.loan));
  return (
    <div className="rate-cases">
      <p className="lab">금리가 {RATE_STEP}%p 바뀌면 (계산 예시)</p>
      <div className="bk-scroll">
        <table className="rate-t">
          <thead>
            <tr>
              <th>금리</th>
              <th>매수 가능 가격</th>
              <th>대출 한도</th>
              <th>월 상환액</th>
            </tr>
          </thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.d} className={c.d === 0 ? 'sel' : undefined}>
                <td>
                  {rText(c.rate)}
                  <small>{dText(c.d)}</small>
                </td>
                <td>{eok(c.small)}</td>
                <td>{eok(c.loan)}</td>
                <td>{c.need > 0 ? won(c.monthly) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        현금·연소득·만기({years}년 {repayment})·금리 유형은 그대로 두고 금리만 바꿔 계산했습니다. DSR 한도에는 각 금리에 스트레스 금리{' '}
        {stress.toFixed(1)}%p를 더합니다.{' '}
        {same
          ? '지금은 LTV나 집값 구간 한도가 더 작아서 금리가 바뀌어도 대출 한도는 같고 월 상환액만 달라집니다.'
          : 'DSR 한도가 가장 작은 경우 금리가 오르면 대출 한도와 매수 가능 가격이 함께 줄어듭니다.'}{' '}
        월 상환액은 그 가격에 사는 데 필요한 대출 기준입니다. 금리 전망이 아니라 계산 예시입니다.
      </p>
    </div>
  );
}

/** 대출을 직접 넣었을 때: 그 대출의 월 상환액 */
export function RateCasesDirect({ loan, rate, years, rateNote, repayment }: { loan: number; rate: number; years: number; rateNote: string; repayment: string }) {
  if (!(loan > 0)) return null;
  const cases = paymentCases(loan, rate, years);
  return (
    <div className="rate-cases">
      <p className="lab">대출 {won(loan)}의 월 상환액 · 금리가 {RATE_STEP}%p 바뀌면 (계산 예시)</p>
      <div className="bk-scroll">
        <table className="rate-t">
          <thead>
            <tr>
              <th>금리</th>
              <th>월 상환액</th>
              <th>1년 동안</th>
            </tr>
          </thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.d} className={c.d === 0 ? 'sel' : undefined}>
                <td>
                  {rText(c.rate)}
                  <small>{dText(c.d)}</small>
                </td>
                <td>{won(c.monthly)}</td>
                <td>{won(c.monthly * 12)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        {years}년 {repayment}으로 갚는 경우입니다. 금리는 {rateNote}. 대출 가능 금액은 직접 넣은 값이라 금리에 따라 바뀌지 않습니다(실제 한도는
        DSR 때문에 금리가 오르면 줄 수 있습니다. &quot;연소득으로 계산&quot;을 고르면 함께 계산합니다). 금리 전망이 아니라 계산 예시입니다.
      </p>
    </div>
  );
}
