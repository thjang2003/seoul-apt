import { describe, expect, it } from 'vitest';
import meta from '../../public/data/meta.json';
import { giftTax, taxOnBase, type GiftInput } from './gift';
import { affordability } from './recommend';
import type { Costs, GiftConfig } from './types';

// config/gift.yaml(2026-12-17 확인)과 같은 값. 설정이 바뀌면 아래 기대값도 다시 확인해야 하므로
// meta.json과 같은지 먼저 검사한다.
const GIFT: GiftConfig = {
  assumption: '',
  checked_at: '2026-12-17',
  donors: {
    title: '',
    source: '',
    items: [
      { key: 'parent', label: '부모', deduction: 5000, lineal: true },
      { key: 'grand', label: '조부모', deduction: 5000, lineal: true, skip: true },
      { key: 'spouse', label: '배우자', deduction: 60000 },
      { key: 'relative', label: '그 밖의 친족', deduction: 1000 },
      { key: 'none', label: '친족 아님', deduction: 0 },
    ],
    minor_lineal: 2000,
  },
  marriage: { title: '', source: '', amount: 10000, note: '' },
  rates: {
    title: '',
    source: '',
    brackets: [
      { up_to: 10000, rate: 0.1, deduct: 0 },
      { up_to: 50000, rate: 0.2, deduct: 1000 },
      { up_to: 100000, rate: 0.3, deduct: 6000 },
      { up_to: 300000, rate: 0.4, deduct: 16000 },
      { up_to: null, rate: 0.5, deduct: 46000 },
    ],
  },
  skip_generation: { title: '', source: '', rate: 0.3, note: '' },
  filing_credit: { title: '', source: '', rate: 0.03, note: '' },
  min_base: 50,
  aggregate: { title: '', source: '', note: '' },
  notes: [],
};

const g = (p: Partial<GiftInput>): GiftInput => ({ amount: 0, donor: 'parent', marriage: false, prior: 0, ...p });

describe('증여세 기준값', () => {
  it('meta.json의 gift가 시험 기준값과 같다', () => {
    const m = (meta as { gift?: GiftConfig }).gift;
    expect(m).toBeDefined();
    expect(m!.donors.items.map((d) => [d.key, d.deduction, !!d.lineal, !!d.skip])).toEqual(
      GIFT.donors.items.map((d) => [d.key, d.deduction, !!d.lineal, !!d.skip]),
    );
    expect(m!.rates.brackets).toEqual(GIFT.rates.brackets);
    expect([m!.marriage.amount, m!.skip_generation.rate, m!.filing_credit.rate, m!.min_base]).toEqual([10000, 0.3, 0.03, 50]);
  });
});

describe('taxOnBase: 누진공제 방식 세율', () => {
  it('구간 경계와 누진공제', () => {
    expect(taxOnBase(10000, GIFT)).toEqual({ tax: 1000, rate: 0.1 });
    expect(taxOnBase(30000, GIFT)).toEqual({ tax: 5000, rate: 0.2 });
    expect(taxOnBase(100000, GIFT)).toEqual({ tax: 24000, rate: 0.3 });
    expect(taxOnBase(300000, GIFT)).toEqual({ tax: 104000, rate: 0.4 });
    expect(taxOnBase(400000, GIFT).tax).toBeCloseTo(154000, 6);
  });
  it('과세최저한(50만원) 아래는 0', () => {
    expect(taxOnBase(49, GIFT)).toEqual({ tax: 0, rate: 0 });
    expect(taxOnBase(50, GIFT).tax).toBeCloseTo(5, 6);
  });
  it('구간 경계에서 세액이 이어진다 (누진공제가 맞음)', () => {
    for (const b of [10000, 50000, 100000, 300000]) {
      expect(taxOnBase(b + 1e-6, GIFT).tax).toBeCloseTo(taxOnBase(b, GIFT).tax, 3);
    }
  });
});

describe('giftTax', () => {
  it('부모에게 1억: 공제 5천만원, 과세표준 5천만원, 10% → 500만원, 신고세액공제 3% → 485만원', () => {
    const t = giftTax(g({ amount: 10000 }), GIFT);
    expect(t.base).toBe(5000);
    expect(t.calc).toBeCloseTo(500, 6);
    expect(t.filing).toBeCloseTo(15, 6);
    expect(t.tax).toBeCloseTo(485, 6);
    expect(t.net).toBeCloseTo(9515, 6);
  });
  it('부모에게 3억 → 3,880만원', () => {
    expect(giftTax(g({ amount: 30000 }), GIFT).tax).toBeCloseTo(3880, 6);
  });
  it('혼인·출산 공제 1억을 더하면 1억 5천만원까지 증여세 없음', () => {
    expect(giftTax(g({ amount: 15000, marriage: true }), GIFT).tax).toBe(0);
    const t = giftTax(g({ amount: 20000, marriage: true }), GIFT);
    expect(t.marriage).toBe(10000);
    expect(t.base).toBe(5000);
    expect(t.tax).toBeCloseTo(485, 6);
  });
  it('혼인·출산 공제는 부모·조부모 증여에만', () => {
    expect(giftTax(g({ amount: 20000, donor: 'relative', marriage: true }), GIFT).marriage).toBe(0);
    expect(giftTax(g({ amount: 20000, donor: 'grand', marriage: true }), GIFT).marriage).toBe(10000);
  });
  it('조부모에게 1억: 세대생략 할증 30%', () => {
    const t = giftTax(g({ amount: 10000, donor: 'grand' }), GIFT);
    expect(t.surcharge).toBeCloseTo(150, 6);
    expect(t.tax).toBeCloseTo(650 * 0.97, 6);
  });
  it('배우자 6억까지, 친족 아님은 공제 없음', () => {
    expect(giftTax(g({ amount: 60000, donor: 'spouse' }), GIFT).tax).toBe(0);
    expect(giftTax(g({ amount: 1000, donor: 'none' }), GIFT).tax).toBeCloseTo(97, 6);
  });
  it('10년 안에 같은 분에게 받은 증여는 합산하고 그때 세액을 뺀다', () => {
    // 5천만원을 먼저 받아 공제를 다 썼으면 이번 1억은 모두 과세
    const a = giftTax(g({ amount: 10000, prior: 5000 }), GIFT);
    expect(a.base).toBe(10000);
    expect(a.paid).toBe(0);
    expect(a.tax).toBeCloseTo(970, 6);
    // 2억(그때 세액 2천만원)을 먼저 받았으면 이번 1억은 20% 구간: 2천만원 × 0.97
    const b = giftTax(g({ amount: 10000, prior: 20000 }), GIFT);
    expect(b.paid).toBeCloseTo(2000, 6);
    expect(b.tax).toBeCloseTo(1940, 6);
  });
  it('과세최저한: 과세표준 50만원 미만이면 0', () => {
    expect(giftTax(g({ amount: 5040 }), GIFT).tax).toBe(0);
  });
  it('증여액이 없거나 잘못된 값이면 0', () => {
    const t = giftTax(g({ amount: Number.NaN, prior: -5 }), GIFT);
    expect([t.amount, t.prior, t.tax, t.net]).toEqual([0, 0, 0, 0]);
  });
  it('증여세를 뺀 돈만큼 예산이 는다', () => {
    const costs = (meta as { costs: Costs }).costs;
    const t = giftTax(g({ amount: 10000 }), GIFT);
    const a = affordability(30000 + 40000 + t.net, costs);
    const b = affordability(30000 + 40000, costs);
    expect(a.budget - b.budget).toBeCloseTo(9515, 6);
    expect(a.small!).toBeGreaterThan(b.small!);
  });
});
