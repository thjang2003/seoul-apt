// 증여세 어림 (v0.19, 2026-12-17 사용자 요청: "내 조건으로 찾기에서 증여금액이 있을 때 증여 금액에 대한 세금 계산").
// 기준값은 meta.json의 gift(= config/gift.yaml)에서 읽고, 여기에는 계산 방식만 둔다. 금액 단위는 만원.
// 순서(국세청 증여세 세액계산 흐름): 증여재산(10년 안 같은 사람 증여 합산) − 증여재산공제 − 혼인·출산 공제 = 과세표준
//   → 세율 적용 산출세액 → 세대생략 할증 → 이미 낸 증여세(납부세액공제) → 신고세액공제 3% → 낼 증여세.
import type { DonorKey, GiftConfig } from './types';

export interface GiftInput {
  /** 이번에 받을 증여액 */
  amount: number;
  donor: DonorKey;
  /** 혼인·출산 공제를 받을 수 있음 (부모·조부모 증여만) */
  marriage: boolean;
  /** 10년 안에 같은 분(부모는 두 분을 합쳐)에게 이미 받은 증여액 */
  prior: number;
}

export interface GiftTax {
  amount: number;
  prior: number;
  /** 증여재산공제 한도와 쓴 금액 (10년 안 증여를 합친 금액에서 뺀다) */
  dedLimit: number;
  ded: number;
  /** 혼인·출산 공제로 뺀 금액 */
  marriage: number;
  /** 과세표준 (10년 안 증여 포함) */
  base: number;
  /** 과세표준이 든 구간의 세율 (과세최저한 아래면 0) */
  rate: number;
  /** 산출세액 */
  calc: number;
  /** 세대생략 할증 */
  surcharge: number;
  /** 10년 안 증여에 이미 낸 증여세 (납부세액공제) */
  paid: number;
  /** 신고세액공제 */
  filing: number;
  /** 이번에 낼 증여세 */
  tax: number;
  /** 증여액 − 증여세: 집을 사는 데 보탤 수 있는 돈 */
  net: number;
}

/** 과세표준에 매기는 세액과 그 구간 세율 (누진공제 방식, 과세최저한 아래면 0) */
export function taxOnBase(base: number, cfg: GiftConfig): { tax: number; rate: number } {
  if (!(base >= cfg.min_base)) return { tax: 0, rate: 0 };
  const bs = cfg.rates.brackets;
  const br = bs.find((b) => b.up_to == null || base <= b.up_to) ?? bs[bs.length - 1];
  return { tax: Math.max(0, base * br.rate - br.deduct), rate: br.rate };
}

export const donorOf = (cfg: GiftConfig, key: DonorKey) => cfg.donors.items.find((d) => d.key === key) ?? cfg.donors.items[0];

const clean = (v: number) => (Number.isFinite(v) && v > 0 ? v : 0);

/** 증여세 어림. 10년 안 증여는 같은 공제를 먼저 썼다고 보고, 그 증여에 그때 매겼을 세액을 이미 낸 세금으로 뺀다 */
export function giftTax(inp: GiftInput, cfg: GiftConfig): GiftTax {
  const amount = clean(inp.amount);
  const prior = clean(inp.prior);
  const d = donorOf(cfg, inp.donor);
  const dedLimit = d.deduction;
  const marriage = d.lineal && inp.marriage ? Math.min(cfg.marriage.amount, amount) : 0;
  const total = prior + amount;
  const ded = Math.min(dedLimit, Math.max(0, total - marriage));
  const base = Math.max(0, total - marriage - ded);
  const sg = d.skip ? cfg.skip_generation.rate : 0;
  const { tax: calc, rate } = taxOnBase(base, cfg);
  const surcharge = calc * sg;
  // 이미 낸 세금: 그때의 과세표준(공제를 먼저 씀)에 매긴 세액. 법정 한도(산출세액 × 그때 과세표준 ÷ 지금 과세표준)를 넘지 않는다
  const priorBase = Math.max(0, prior - dedLimit);
  const priorTax = taxOnBase(priorBase, cfg).tax * (1 + sg);
  const paid = base > 0 ? Math.min(priorTax, ((calc + surcharge) * priorBase) / base) : 0;
  const filing = Math.max(0, calc + surcharge - paid) * cfg.filing_credit.rate;
  const tax = Math.max(0, calc + surcharge - paid - filing);
  return { amount, prior, dedLimit, ded, marriage, base, rate, calc, surcharge, paid, filing, tax, net: amount - tax };
}
