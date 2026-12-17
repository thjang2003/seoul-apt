import { describe, expect, it } from 'vitest';
import meta from '../../public/data/meta.json';
import { totalNeed } from './costs';
import {
  annualFactor,
  capFor,
  dsrLimit,
  loanLimits,
  maxAffordableWithLoan,
  monthlyPayment,
  paymentCases,
  rateSteps,
  stressAdd,
  termYears,
  type LoanInput,
} from './loan';
import { affordabilityWithLoan, rateCases } from './recommend';
import type { Costs, LoanConfig } from './types';

// config/loan.yaml(2026-12-15 확인)과 같은 값. 설정이 바뀌면 아래 기대값도 다시 확인해야 하므로
// meta.json과 같은지 먼저 검사한다.
const LOAN: LoanConfig = {
  assumption: '',
  checked_at: '2026-12-15',
  ltv: { title: '', source: '', general: 0.4, first_home: 0.7 },
  cap: {
    title: '',
    source: '',
    brackets: [
      { up_to: 150000, cap: 60000 },
      { up_to: 250000, cap: 40000 },
      { up_to: null, cap: 20000 },
    ],
  },
  dsr: {
    title: '',
    source: '',
    limit: 0.4,
    max_years: 30,
    repayment: '원리금균등',
    stress: {
      title: '',
      source: '',
      rate: 3.0,
      types: [
        { key: 'variable', label: '변동형', ratio: 1.0 },
        { key: 'mixed', label: '5년 혼합형', ratio: 0.8 },
        { key: 'periodic', label: '5년 주기형', ratio: 0.4 },
      ],
    },
  },
  rate: { title: '', source: '', basis: '', default: 4.98 },
  notes: [],
};
const COSTS = meta.costs as unknown as Costs;

const base: LoanInput = { income: 10000, debt: 0, rate: 4.98, rtype: 'variable', years: 30, first: false };
const rich: LoanInput = { ...base, income: 1_000_000 };

describe('대출 한도 기준값', () => {
  it('meta.json의 대출 기준값이 테스트 기준과 같다', () => {
    const m = (meta as unknown as { loan: LoanConfig }).loan;
    expect(m.checked_at).toBe(LOAN.checked_at);
    expect(m.ltv.general).toBe(LOAN.ltv.general);
    expect(m.ltv.first_home).toBe(LOAN.ltv.first_home);
    expect(m.cap.brackets).toEqual(LOAN.cap.brackets);
    expect(m.dsr.limit).toBe(LOAN.dsr.limit);
    expect(m.dsr.max_years).toBe(LOAN.dsr.max_years);
    expect(m.dsr.stress.rate).toBe(LOAN.dsr.stress.rate);
    expect(m.dsr.stress.types.map((t) => [t.key, t.ratio])).toEqual(LOAN.dsr.stress.types.map((t) => [t.key, t.ratio]));
    expect(m.rate.default).toBe(LOAN.rate.default);
  });
});

describe('원리금균등 상환', () => {
  it('1억을 연 4%, 30년에 빌리면 월 약 47만 7,415원', () => {
    expect(monthlyPayment(10000, 4, 30)).toBeCloseTo(47.7415, 3);
  });
  it('금리가 0이면 원금을 기간으로 나눈다', () => {
    expect(annualFactor(0, 30)).toBeCloseTo(1 / 30, 10);
  });
  it('빌린 돈이 없으면 상환액도 없다', () => {
    expect(monthlyPayment(0, 5, 30)).toBe(0);
  });
});

describe('스트레스 금리와 만기', () => {
  it('금리 유형별 반영 비율: 변동 100%, 5년 혼합 80%, 5년 주기 40%', () => {
    expect(stressAdd(LOAN, 'variable')).toBeCloseTo(3.0, 10);
    expect(stressAdd(LOAN, 'mixed')).toBeCloseTo(2.4, 10);
    expect(stressAdd(LOAN, 'periodic')).toBeCloseTo(1.2, 10);
  });
  it('만기는 최장 30년으로 줄이고 0이면 최장 만기로 본다', () => {
    expect(termYears(40, LOAN)).toBe(30);
    expect(termYears(20, LOAN)).toBe(20);
    expect(termYears(0, LOAN)).toBe(30);
  });
});

describe('DSR 한도', () => {
  it('연소득 1억, 기존 대출 없음, 금리 4.98%: 변동형은 7.98%로 계산해 약 4억 5,514만원', () => {
    expect(dsrLimit(base, LOAN)).toBeCloseTo(45514.284, 2);
    expect(dsrLimit({ ...base, rtype: 'mixed' }, LOAN)).toBeCloseTo(48238.153, 2);
    expect(dsrLimit({ ...base, rtype: 'periodic' }, LOAN)).toBeCloseTo(54540.042, 2);
  });
  it('기존 대출 상환액이 DSR 여유를 넘으면 0', () => {
    expect(dsrLimit({ ...base, debt: 4000 }, LOAN)).toBe(0);
    expect(dsrLimit({ ...base, income: 0 }, LOAN)).toBe(0);
  });
  it('기존 대출 상환액만큼 여유가 줄어든다', () => {
    const half = dsrLimit({ ...base, debt: 2000 }, LOAN);
    expect(half).toBeCloseTo(dsrLimit(base, LOAN) / 2, 6);
  });
});

describe('집값 구간 한도', () => {
  it('15억 이하 6억, 15억 초과~25억 이하 4억, 25억 초과 2억 (경계는 이하)', () => {
    expect(capFor(150000, LOAN)).toEqual({ cap: 60000, from: 0, upTo: 150000 });
    expect(capFor(150001, LOAN)).toEqual({ cap: 40000, from: 150000, upTo: 250000 });
    expect(capFor(250000, LOAN).cap).toBe(40000);
    expect(capFor(250001, LOAN)).toEqual({ cap: 20000, from: 250000, upTo: null });
  });
});

describe('대출 한도 = LTV·구간 한도·DSR 중 가장 작은 값', () => {
  it('소득이 넉넉하면 10억 집은 LTV 40%인 4억', () => {
    const l = loanLimits(100000, rich, LOAN);
    expect(l.loan).toBe(40000);
    expect(l.bind).toBe('ltv');
  });
  it('생애최초 70%라도 15억 집은 구간 한도 6억', () => {
    const l = loanLimits(150000, { ...rich, first: true }, LOAN);
    expect(l.ltv).toBeCloseTo(105000, 6);
    expect(l.loan).toBe(60000);
    expect(l.bind).toBe('cap');
  });
  it('소득이 적으면 DSR이 한도를 정한다', () => {
    const l = loanLimits(100000, { ...base, income: 4000 }, LOAN);
    expect(l.loan).toBeCloseTo(18205.714, 2);
    expect(l.bind).toBe('dsr');
  });
});

describe('연소득으로 계산한 매수 가능 최대 가격', () => {
  it('현금 10억, 소득 넉넉: 15억을 넘으면 한도가 4억으로 줄어 최대 가격은 정확히 15억', () => {
    const p = maxAffordableWithLoan(100000, 85, rich, LOAN, COSTS);
    expect(p).toBe(150000);
    expect(totalNeed(150000, 85, COSTS)).toBeLessThanOrEqual(100000 + 60000);
  });
  it('현금 22억, 소득 넉넉: 15억~25억 구간(한도 4억)에서 가장 비싼 가격', () => {
    const p = maxAffordableWithLoan(220000, 85, rich, LOAN, COSTS) as number;
    expect(p).toBeGreaterThan(240000);
    expect(p).toBeLessThanOrEqual(250000);
    expect(totalNeed(p, 85, COSTS)).toBeLessThanOrEqual(220000 + 40000);
    expect(totalNeed(p + 1, 85, COSTS)).toBeGreaterThan(220000 + 40000);
  });
  it('현금 6억, 연소득 4천만: DSR 한도로 정해지고 1만원 더 비싸면 예산을 넘는다', () => {
    const inp = { ...base, income: 4000 };
    const p = maxAffordableWithLoan(60000, 85, inp, LOAN, COSTS) as number;
    const l = loanLimits(p, inp, LOAN);
    expect(l.bind).toBe('dsr');
    expect(totalNeed(p, 85, COSTS)).toBeLessThanOrEqual(60000 + l.loan);
    expect(totalNeed(p + 1, 85, COSTS)).toBeGreaterThan(60000 + loanLimits(p + 1, inp, LOAN).loan);
  });
  it('소득이 늘면 최대 가격이 줄지 않는다', () => {
    let prev = 0;
    for (const income of [0, 3000, 5000, 8000, 12000, 20000, 50000]) {
      const p = maxAffordableWithLoan(50000, 85, { ...base, income }, LOAN, COSTS) as number;
      expect(p).toBeGreaterThanOrEqual(prev);
      prev = p;
    }
  });
  it('현금이 고정 비용보다 적으면 null', () => {
    expect(maxAffordableWithLoan(0, 85, rich, LOAN, COSTS)).toBeNull();
  });
  it('85㎡ 초과는 농어촌특별세만큼 조금 낮다', () => {
    const a = affordabilityWithLoan(50000, { ...base, income: 8000 }, LOAN, COSTS);
    expect(a.small).not.toBeNull();
    expect(a.large as number).toBeLessThanOrEqual(a.small as number);
  });
  it('예산 = 현금 + 대출 한도, 필요한 대출은 한도 이하', () => {
    const a = affordabilityWithLoan(100000, rich, LOAN, COSTS);
    expect(a.small).toBe(150000);
    expect(a.budget).toBe(160000);
    expect(a.need as number).toBeCloseTo(totalNeed(150000, 85, COSTS) - 100000, 6);
    expect(a.need as number).toBeLessThanOrEqual(a.loan?.loan as number);
  });
});

describe('금리가 1%p 바뀌면 (v0.16)', () => {
  it('금리 단계: −1·0·+1%p, 0 이하는 뺀다', () => {
    expect(rateSteps(4.98)).toEqual([
      { d: -1, rate: 3.98 },
      { d: 0, rate: 4.98 },
      { d: 1, rate: 5.98 },
    ]);
    expect(rateSteps(0.8).map((x) => x.d)).toEqual([0, 1]);
  });
  it('직접 넣은 대출: 금리가 오르면 월 상환액이 늘고, 지금 금리는 monthlyPayment와 같다', () => {
    const c = paymentCases(40000, 4.98, 30);
    expect(c.map((x) => x.d)).toEqual([-1, 0, 1]);
    expect(c[1].monthly).toBeCloseTo(monthlyPayment(40000, 4.98, 30), 9);
    expect(c[0].monthly).toBeLessThan(c[1].monthly);
    expect(c[2].monthly).toBeGreaterThan(c[1].monthly);
  });
  it('DSR이 한도를 정하면 금리가 오를수록 한도·매수 가능 가격이 줄고, 지금 금리 줄은 affordabilityWithLoan과 같다', () => {
    const inp: LoanInput = { ...base, income: 3000, rate: 4.98 };
    const cs = rateCases(30000, inp, LOAN, COSTS);
    const now = affordabilityWithLoan(30000, inp, LOAN, COSTS);
    expect(cs[1].small).toBe(now.small);
    expect(cs[1].loan).toBeCloseTo(now.loan?.loan as number, 6);
    expect(cs[1].bind).toBe('dsr');
    expect(cs[0].loan).toBeGreaterThan(cs[1].loan);
    expect(cs[2].loan).toBeLessThan(cs[1].loan);
    expect(cs[2].small as number).toBeLessThan(cs[1].small as number);
    expect(cs[1].monthly).toBeCloseTo(monthlyPayment(cs[1].need, 4.98, 30), 6);
  });
  it('LTV·구간 한도가 정하면 금리가 바뀌어도 한도는 같고 월 상환액만 바뀐다', () => {
    const cs = rateCases(100000, rich, LOAN, COSTS);
    expect(new Set(cs.map((c) => Math.round(c.loan))).size).toBe(1);
    expect(new Set(cs.map((c) => c.small)).size).toBe(1);
    expect(cs[0].monthly).toBeLessThan(cs[2].monthly);
  });
});
