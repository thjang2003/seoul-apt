// 부대비용과 매수 가능 가격 계산. 기준값은 meta.json의 costs(= config/costs.yaml)에서 읽고,
// 여기에는 계산 방식만 둔다. 금액 단위는 만원.
import type { Costs } from './types';

/**
 * 주택 유상거래 취득세율 (지방세법 제11조 제1항 제8호).
 * 6억 이하 1%, 9억 초과 3%, 그 사이는 (가격(억) × 2/3 − 3) × 1/100을
 * 소수점 다섯째 자리에서 반올림해 넷째 자리까지 쓴다.
 */
export function acquisitionRate(price: number, c: Costs['acquisition_tax']): number {
  if (price <= c.low_limit) return c.low_rate;
  if (price > c.high_limit) return c.high_rate;
  const rate = ((price / 10000) * 2) / 3 / 100 - 0.03;
  return Math.round(rate * 10000) / 10000;
}

/** 중개보수 (법정 상한요율, 구간은 "미만"). 부가세 포함 여부는 설정을 따른다 */
export function brokerageFee(price: number, b: Costs['brokerage']): { fee: number; rate: number } {
  const br = b.brackets.find((x) => x.below === null || price < x.below) ?? b.brackets[b.brackets.length - 1];
  let fee = price * br.rate;
  if (br.cap != null) fee = Math.min(fee, br.cap);
  if (b.include_vat) fee *= 1 + b.vat_rate;
  return { fee, rate: br.rate };
}

/** 인지세 중 매수인 몫 (구간은 "이하") */
export function stampDuty(price: number, s: Costs['registration']['stamp_duty']): number {
  const br = s.brackets.find((x) => x.up_to === null || price <= x.up_to) ?? s.brackets[s.brackets.length - 1];
  return br.tax * s.buyer_share;
}

export interface CostBreakdown {
  price: number;
  /** 취득세율 */
  acqRate: number;
  acquisition: number;
  education: number;
  rural: number;
  /** 취득세 + 지방교육세 + 농어촌특별세 */
  acqTotal: number;
  brokerage: number;
  brokerageRate: number;
  stamp: number;
  bond: number;
  fixed: number;
  /** 인지세 + 국민주택채권 손실 + 법무사 보수 등 */
  registration: number;
  total: number;
}

/** 가격과 전용면적으로 부대비용을 항목별로 계산한다 */
export function costBreakdown(price: number, areaM2: number, costs: Costs): CostBreakdown {
  const a = costs.acquisition_tax;
  const acqRate = acquisitionRate(price, a);
  const acquisition = price * acqRate;
  const education = acquisition * a.local_education_ratio;
  const rural = areaM2 > a.rural_special_area_over ? price * a.rural_special_rate : 0;
  const acqTotal = acquisition + education + rural;
  const { fee: brokerage, rate: brokerageRate } = brokerageFee(price, costs.brokerage);
  const r = costs.registration;
  const stamp = stampDuty(price, r.stamp_duty);
  const bond = price * r.bond_cost_rate;
  const fixed = r.fixed_fees;
  const registration = stamp + bond + fixed;
  return {
    price,
    acqRate,
    acquisition,
    education,
    rural,
    acqTotal,
    brokerage,
    brokerageRate,
    stamp,
    bond,
    fixed,
    registration,
    total: acqTotal + brokerage + registration,
  };
}

/** 가격 + 부대비용 */
export const totalNeed = (price: number, areaM2: number, costs: Costs) =>
  price + costBreakdown(price, areaM2, costs).total;

/**
 * 가격 + 부대비용 ≤ 예산을 만족하는 최대 가격(만원, 정수).
 * 부대비용은 가격이 오르면 같이 오르고 구간 경계에서도 위로만 뛰므로 이분 탐색이 성립한다.
 * 예산이 고정 비용보다 작으면 null.
 */
export function maxAffordable(budget: number, areaM2: number, costs: Costs): number | null {
  if (!(budget > 0) || totalNeed(0, areaM2, costs) > budget) return null;
  let lo = 0;
  let hi = Math.floor(budget);
  while (lo < hi) {
    const mid = Math.floor((lo + hi + 1) / 2);
    if (totalNeed(mid, areaM2, costs) <= budget) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}
