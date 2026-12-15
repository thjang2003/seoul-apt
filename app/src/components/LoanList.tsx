// 대출 한도 내역: LTV, 집값 구간 한도, DSR(스트레스 금리 반영) 중 가장 작은 값이 한도다.
import { eok, pct, won } from '../lib/format';
import { monthlyPayment, type Bind, type LoanLimits } from '../lib/loan';
import type { LoanConfig } from '../lib/types';

interface Props {
  l: LoanLimits;
  need: number;
  cfg: LoanConfig;
  rate: number;
  income: number;
  debt: number;
}

export function LoanList({ l, need, cfg, rate, income, debt }: Props) {
  const zone =
    l.capUpTo == null ? `${eok(l.capFrom)} 초과` : l.capFrom > 0 ? `${eok(l.capFrom)} 초과~${eok(l.capUpTo)} 이하` : `${eok(l.capUpTo)} 이하`;
  const rows: [Bind, string, string, number][] = [
    ['ltv', `LTV ${pct(l.ltvRate, 0, false)}`, `가격 ${eok(l.price)} 기준`, l.ltv],
    ['cap', '집값 구간 한도', `시가 ${zone}`, l.cap],
    ['dsr', `DSR ${pct(cfg.dsr.limit, 0, false)}`, dsrNote(), l.dsr],
  ];
  // DSR 한도가 0인 까닭을 적는다: 연소득을 아직 안 넣었거나, 기존 대출 원리금이 이미 DSR 한도를 채운 경우
  function dsrNote(): string {
    if (income <= 0) return '연소득을 넣으면 계산합니다';
    if (debt >= cfg.dsr.limit * income) return `기존 대출 원리금이 연소득의 ${pct(cfg.dsr.limit, 0, false)} 이상`;
    return `금리 ${rate}%에 ${l.stress.toFixed(1)}%p 더해 계산`;
  }
  const monthly = monthlyPayment(need, rate, l.years);
  return (
    <dl className="costs loan" aria-label="대출 한도 내역">
      {rows.map(([k, t, s, v]) => (
        <div key={k} className={k === l.bind ? 'bind' : undefined}>
          <dt>
            {t}
            {k === l.bind && <em> · 가장 작음</em>} <span>{s}</span>
          </dt>
          <dd>{won(v)}</dd>
        </div>
      ))}
      <div className="sum">
        <dt>
          대출 한도 <span>셋 중 가장 작은 값</span>
        </dt>
        <dd>{won(l.loan)}</dd>
      </div>
      <div>
        <dt>
          이 가격에 필요한 대출{' '}
          <span>{need > 0 ? `월 ${won(monthly)} · ${l.years}년 ${cfg.dsr.repayment}` : '대출 없이 현금으로 사는 가격'}</span>
        </dt>
        <dd>{won(need)}</dd>
      </div>
    </dl>
  );
}
