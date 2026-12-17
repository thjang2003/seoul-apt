// 주택담보대출 한도 추정: LTV, 집값 구간별 한도, DSR(스트레스 금리 반영) 중 가장 작은 값.
// 기준값은 meta.loan(= config/loan.yaml)에서 읽고 여기에는 계산 방식만 둔다. 금액은 만원, 금리는 연 %.
// 은행 심사(신용, 소득 인정 방식, 상품)는 반영하지 않는 추정치이며 특정 대출상품을 안내하지 않는다.
import { totalNeed } from './costs';
import type { Costs, LoanConfig, RateType } from './types';

export interface LoanInput {
  /** 연소득(만원) */
  income: number;
  /** 기존 대출의 연간 원리금 상환액(만원) */
  debt: number;
  /** 금리(연 %) */
  rate: number;
  rtype: RateType;
  /** 만기(년). 설정의 최장 만기를 넘으면 최장 만기로 계산한다 */
  years: number;
  /** 생애최초 주택 구입 */
  first: boolean;
}

/** 원리금균등 상환에서 원금 1에 대한 연간 상환액 (월 상환액 × 12) */
export function annualFactor(ratePct: number, years: number): number {
  const n = Math.round(years * 12);
  if (!(n > 0)) return Infinity;
  const m = ratePct / 100 / 12;
  if (!(m > 0)) return 12 / n;
  const g = Math.pow(1 + m, n);
  return (12 * m * g) / (g - 1);
}

/** 원리금균등 월 상환액(만원) */
export const monthlyPayment = (principal: number, ratePct: number, years: number) =>
  principal > 0 ? (principal * annualFactor(ratePct, years)) / 12 : 0;

/** 금리 유형별로 DSR 계산에만 더하는 스트레스 금리(%p) */
export function stressAdd(cfg: LoanConfig, rtype: RateType): number {
  const types = cfg.dsr.stress.types;
  const t = types.find((x) => x.key === rtype) ?? types[0];
  return cfg.dsr.stress.rate * (t ? t.ratio : 1);
}

/** 계산에 쓰는 만기(년): 1년 이상, 설정의 최장 만기 이하 */
export const termYears = (years: number, cfg: LoanConfig) =>
  Math.max(1, Math.min(Math.round(years) || cfg.dsr.max_years, cfg.dsr.max_years));

/** DSR로 빌릴 수 있는 최대 금액: (연소득 × DSR 한도 − 기존 대출 연 원리금) ÷ (스트레스 금리를 더한 연간 상환 비율) */
export function dsrLimit(inp: LoanInput, cfg: LoanConfig): number {
  const room = cfg.dsr.limit * Math.max(0, inp.income) - Math.max(0, inp.debt);
  if (!(room > 0)) return 0;
  return room / annualFactor(inp.rate + stressAdd(cfg, inp.rtype), termYears(inp.years, cfg));
}

/** 시가 구간별 주담대 한도. 구간은 "from 초과 ~ upTo 이하" */
export function capFor(price: number, cfg: LoanConfig): { cap: number; from: number; upTo: number | null } {
  const bs = cfg.cap.brackets;
  let from = 0;
  for (const b of bs) {
    if (b.up_to === null || price <= b.up_to) return { cap: b.cap, from, upTo: b.up_to };
    from = b.up_to;
  }
  const last = bs[bs.length - 1];
  return { cap: last.cap, from, upTo: last.up_to };
}

export type Bind = 'ltv' | 'cap' | 'dsr';

export interface LoanLimits {
  price: number;
  ltvRate: number;
  /** LTV × 가격 */
  ltv: number;
  /** 집값 구간 한도와 그 구간 */
  cap: number;
  capFrom: number;
  capUpTo: number | null;
  /** DSR 한도 (스트레스 금리 반영) */
  dsr: number;
  /** DSR 계산에 더한 스트레스 금리(%p) */
  stress: number;
  /** 계산에 쓴 만기(년) */
  years: number;
  /** 대출 한도 = 셋 중 가장 작은 값 */
  loan: number;
  /** 한도를 정한 기준 (같으면 DSR → 구간 한도 → LTV 순으로 표시) */
  bind: Bind;
}

export function loanLimits(price: number, inp: LoanInput, cfg: LoanConfig): LoanLimits {
  const ltvRate = inp.first ? cfg.ltv.first_home : cfg.ltv.general;
  const ltv = Math.max(0, price) * ltvRate;
  const c = capFor(price, cfg);
  const dsr = dsrLimit(inp, cfg);
  const loan = Math.max(0, Math.min(ltv, c.cap, dsr));
  const bind: Bind = dsr <= Math.min(ltv, c.cap) ? 'dsr' : c.cap <= ltv ? 'cap' : 'ltv';
  return {
    price,
    ltvRate,
    ltv,
    cap: c.cap,
    capFrom: c.from,
    capUpTo: c.upTo,
    dsr,
    stress: stressAdd(cfg, inp.rtype),
    years: termYears(inp.years, cfg),
    loan,
    bind,
  };
}

/**
 * 가격 + 부대비용 ≤ 보유 현금 + 대출 한도(가격)를 만족하는 최대 가격(만원, 정수). 없으면 null.
 * 대출 한도는 집값 구간 경계(예: 15억, 25억)를 넘으면 줄어들어 전체로는 단조가 아니므로 구간마다 따로 찾아
 * 가장 큰 값을 쓴다. 한 구간 안에서는 한도가 가격보다 느리게 늘고(기울기 ≤ LTV < 1) 부대비용은 위로만 뛰므로
 * 이분 탐색이 성립한다.
 */
export function maxAffordableWithLoan(
  cash: number,
  areaM2: number,
  inp: LoanInput,
  cfg: LoanConfig,
  costs: Costs,
): number | null {
  const own = Math.max(0, cash);
  const ok = (p: number) => totalNeed(p, areaM2, costs) <= own + loanLimits(p, inp, cfg).loan;
  if (!ok(0)) return null;
  let best: number | null = null;
  let from = 0;
  for (const b of cfg.cap.brackets) {
    const lo = from === 0 ? 0 : Math.floor(from) + 1;
    const hi = Math.floor(Math.min(b.up_to ?? Infinity, own + b.cap));
    if (hi >= lo && ok(lo)) {
      let l = lo;
      let h = hi;
      while (l < h) {
        const mid = Math.floor((l + h + 1) / 2);
        if (ok(mid)) l = mid;
        else h = mid - 1;
      }
      best = best === null ? l : Math.max(best, l);
    }
    if (b.up_to === null) break;
    from = b.up_to;
  }
  return best;
}

/** 금리를 바꿔 볼 폭(%p): 지금 금리 −1%p·지금·+1%p로 계산한다 (v0.16~, 금리 전망이 아니라 계산 예시) */
export const RATE_STEP = 1;

/** 지금 금리에서 −step·0·+step %p (0 이하는 뺀다, 소수 둘째 자리로 맞춤) */
export const rateSteps = (rate: number, step = RATE_STEP): { rate: number; d: number }[] =>
  [-step, 0, step].map((d) => ({ d, rate: Math.round((rate + d) * 100) / 100 })).filter((x) => x.rate > 0);

/** 대출 금액을 정해 두고 금리만 바꿔 본 월 상환액 (원리금균등) */
export function paymentCases(principal: number, rate: number, years: number, step = RATE_STEP): { rate: number; d: number; monthly: number }[] {
  return rateSteps(rate, step).map((x) => ({ ...x, monthly: monthlyPayment(principal, x.rate, years) }));
}
