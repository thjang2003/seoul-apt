import { describe, expect, it } from 'vitest';
import meta from '../../public/data/meta.json';
import { acquisitionRate, brokerageFee, costBreakdown, maxAffordable, stampDuty, totalNeed } from './costs';
import type { Costs } from './types';

// config/costs.yaml(2026-12-14 확인)과 같은 값. 설정이 바뀌면 아래 기대값도 다시 확인해야 하므로
// meta.json과 같은지 먼저 검사한다.
const COSTS: Costs = {
  assumption: '무주택자의 1주택 매매 취득 · 생애최초 등 감면 미적용',
  checked_at: '2026-12-14',
  acquisition_tax: {
    title: '',
    source: '',
    checked_at: '2026-12-14',
    low_limit: 60000,
    high_limit: 90000,
    low_rate: 0.01,
    high_rate: 0.03,
    local_education_ratio: 0.1,
    rural_special_rate: 0.002,
    rural_special_area_over: 85,
  },
  brokerage: {
    title: '',
    source: '',
    checked_at: '2026-12-14',
    note: '',
    include_vat: true,
    vat_rate: 0.1,
    brackets: [
      { below: 5000, rate: 0.006, cap: 25 },
      { below: 20000, rate: 0.005, cap: 80 },
      { below: 90000, rate: 0.004 },
      { below: 120000, rate: 0.005 },
      { below: 150000, rate: 0.006 },
      { below: null, rate: 0.007 },
    ],
  },
  registration: {
    title: '',
    note: '',
    stamp_duty: {
      title: '',
      source: '',
      buyer_share: 0.5,
      brackets: [
        { up_to: 10000, tax: 0 },
        { up_to: 100000, tax: 15 },
        { up_to: null, tax: 35 },
      ],
    },
    bond_cost_rate: 0.0015,
    fixed_fees: 60,
  },
};

const close = (a: number, b: number) => expect(a).toBeCloseTo(b, 6);

describe('설정값', () => {
  it('meta.json의 계산 기준값이 테스트 기준과 같다', () => {
    const m = meta.costs as unknown as Costs;
    const pick = (c: Costs) => ({
      a: { ...c.acquisition_tax, title: '', source: '' },
      b: { ...c.brokerage, title: '', source: '', note: '' },
      r: { bond: c.registration.bond_cost_rate, fixed: c.registration.fixed_fees, s: c.registration.stamp_duty.brackets, share: c.registration.stamp_duty.buyer_share },
    });
    expect(pick(m)).toEqual(pick(COSTS));
  });
});

describe('취득세율', () => {
  const a = COSTS.acquisition_tax;
  it.each([
    [50000, 0.01],
    [60000, 0.01],
    [60001, 0.01],
    [70000, 0.0167],
    [75000, 0.02],
    [80000, 0.0233],
    [90000, 0.03],
    [90001, 0.03],
    [150000, 0.03],
  ])('%i만원 → %f', (price, rate) => {
    expect(acquisitionRate(price, a)).toBe(rate);
  });

  it('7.5억 84㎡: 취득세 2% + 지방교육세 0.2%, 농특세 없음', () => {
    const b = costBreakdown(75000, 84.9, COSTS);
    close(b.acquisition, 1500);
    close(b.education, 150);
    expect(b.rural).toBe(0);
    close(b.acqTotal, 1650);
  });

  it('85㎡ 초과는 농어촌특별세 0.2%가 붙는다 (85㎡ 정확히는 붙지 않음)', () => {
    close(costBreakdown(75000, 85.01, COSTS).rural, 150);
    expect(costBreakdown(75000, 85, COSTS).rural).toBe(0);
  });
});

describe('중개보수 (상한요율 + 부가세 10%)', () => {
  const b = COSTS.brokerage;
  it.each([
    [4000, 24 * 1.1],
    [4999, 25 * 1.1], // 한도 25만원
    [5000, 25 * 1.1],
    [19999, 80 * 1.1], // 한도 80만원
    [20000, 80 * 1.1],
    [80000, 320 * 1.1],
    [90000, 450 * 1.1], // 9억부터 0.5%
    [120000, 720 * 1.1],
    [150000, 1050 * 1.1],
  ])('%i만원 → %f만원', (price, fee) => {
    close(brokerageFee(price, b).fee, fee);
  });
});

describe('등기·법무 (추정)', () => {
  it('인지세는 1억 이하 0, 10억 이하 15만원, 초과 35만원의 절반', () => {
    const s = COSTS.registration.stamp_duty;
    expect(stampDuty(10000, s)).toBe(0);
    expect(stampDuty(10001, s)).toBe(7.5);
    expect(stampDuty(100000, s)).toBe(7.5);
    expect(stampDuty(100001, s)).toBe(17.5);
  });

  it('7.5억: 인지세 7.5 + 채권 112.5 + 고정 60 = 180만원', () => {
    close(costBreakdown(75000, 84, COSTS).registration, 180);
  });

  it('7.5억 84㎡ 부대비용 합계 = 1650 + 330 + 180', () => {
    close(costBreakdown(75000, 84, COSTS).total, 2160);
  });
});

describe('매수 가능 최대 가격', () => {
  it.each([84, 100])('전용 %i㎡: 가격 + 부대비용이 가격에 대해 늘기만 한다 (이분 탐색 전제)', (area) => {
    let prev = -Infinity;
    for (let p = 0; p <= 300000; p += 37) {
      const need = totalNeed(p, area, COSTS);
      expect(need).toBeGreaterThan(prev);
      prev = need;
    }
  });

  it.each([7000, 50000, 70000, 93600, 93650, 150000, 300000])('예산 %i만원: 경계값이 정확하다', (budget) => {
    for (const area of [84, 100]) {
      const p = maxAffordable(budget, area, COSTS)!;
      expect(totalNeed(p, area, COSTS)).toBeLessThanOrEqual(budget);
      expect(totalNeed(p + 1, area, COSTS)).toBeGreaterThan(budget);
    }
  });

  it('85㎡ 초과는 같은 예산에서 최대 가격이 조금 낮다', () => {
    expect(maxAffordable(70000, 100, COSTS)!).toBeLessThan(maxAffordable(70000, 84, COSTS)!);
  });

  it('9억 경계에서 중개보수가 뛰어 그 사이 예산은 9억 바로 아래에서 멈춘다', () => {
    // 8억 9,999만원: 필요 금액 약 93,567만원, 9억: 약 93,667만원
    expect(maxAffordable(93600, 84, COSTS)).toBe(89999);
  });

  it('예산이 없거나 고정 비용보다 작으면 null', () => {
    expect(maxAffordable(0, 84, COSTS)).toBeNull();
    expect(maxAffordable(50, 84, COSTS)).toBeNull();
  });
});
