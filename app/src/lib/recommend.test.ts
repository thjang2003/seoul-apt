import { describe, expect, it } from 'vitest';
import meta from '../../public/data/meta.json';
import { affordability, filterUnits, matchRange, matchUnits, priceOf, sortMatches, withScores, type Filters } from './recommend';
import type { Costs, Unit } from './types';

const costs = meta.costs as unknown as Costs;

const unit = (p: Partial<Unit>): Unit => ({
  id: '11110-1',
  g: '84',
  nm: '가',
  dong: '동',
  b: 2000,
  n: 5,
  med: 50000,
  ppm: 600,
  c5: 0.01,
  c10: 0.05,
  dd: -0.1,
  jr: null,
  c1: null,
  c2: null,
  c3: null,
  rn: null,
  r5: null,
  r10: null,
  j5: null,
  j10: null,
  amin: 84,
  amax: 84,
  lo: false,
  ld: '2026-11-01',
  lp: 50000,
  gu: '11110',
  guName: '종로구',
  ...p,
});

const none: Filters = { groups: [], yearFrom: null, yearTo: null, hideLow: false };

describe('필터', () => {
  const us = [
    unit({ id: 'a', g: '59', b: 1995 }),
    unit({ id: 'b', g: '84', b: 2010, lo: true }),
    unit({ id: 'c', g: '84', b: null }),
  ];
  it('면적 그룹을 고르지 않으면 모두', () => {
    expect(filterUnits(us, none)).toHaveLength(3);
  });
  it('면적 그룹', () => {
    expect(filterUnits(us, { ...none, groups: ['84'] }).map((u) => u.id)).toEqual(['b', 'c']);
  });
  it('준공연도 범위를 주면 연도 모르는 단지는 뺀다', () => {
    expect(filterUnits(us, { ...none, yearFrom: 2000 }).map((u) => u.id)).toEqual(['b']);
    expect(filterUnits(us, { ...none, yearTo: 2000 }).map((u) => u.id)).toEqual(['a']);
  });
  it('표본 적음 숨기기', () => {
    expect(filterUnits(us, { ...none, hideLow: true }).map((u) => u.id)).toEqual(['a', 'c']);
  });
});

describe('예산 맞춤', () => {
  const a = affordability(70000, costs);
  it('85㎡ 초과는 더 낮은 최대 가격을 쓴다', () => {
    expect(a.large!).toBeLessThan(a.small!);
    const mid = Math.floor((a.large! + a.small!) / 2) + 1;
    const ms = matchUnits([unit({ id: 's', med: mid, amax: 84.9 }), unit({ id: 'l', med: mid, amax: 85.2 })], a, costs);
    expect(ms.map((m) => m.u.id)).toEqual(['s']);
  });
  it('중위가가 최대 가격과 같으면 포함, 넘으면 제외', () => {
    const ms = matchUnits([unit({ id: 'eq', med: a.small! }), unit({ id: 'over', med: a.small! + 1 })], a, costs);
    expect(ms.map((m) => m.u.id)).toEqual(['eq']);
    expect(ms[0].fit).toBe(1);
  });
});

describe('정렬', () => {
  const a = affordability(100000, costs);
  const ms = matchUnits(
    [
      unit({ id: 'p', med: 60000, c5: null, n: 3 }),
      unit({ id: 'q', med: 90000, c5: 0.02, n: 10 }),
      unit({ id: 'r', med: 30000, c5: 0.08, n: 1 }),
    ],
    a,
    costs,
  );
  it('기본: 예산에 가까운 순', () => {
    expect(sortMatches(ms, 'fit').map((m) => m.u.id)).toEqual(['q', 'p', 'r']);
  });
  it('값이 없는 단지는 뒤로', () => {
    expect(sortMatches(ms, 'c5').map((m) => m.u.id)).toEqual(['r', 'q', 'p']);
  });
  it('거래 많은 순', () => {
    expect(sortMatches(ms, 'n').map((m) => m.u.id)).toEqual(['q', 'p', 'r']);
  });
});

describe('가격대로 찾기', () => {
  const us = [unit({ id: 'lo', med: 59999 }), unit({ id: 'in', med: 60000 }), unit({ id: 'top', med: 90000 }), unit({ id: 'hi', med: 90001 })];
  it('최소~최대(둘 다 포함)', () => {
    expect(matchRange(us, 60000, 90000).map((m) => m.u.id)).toEqual(['in', 'top']);
  });
  it('비운 쪽은 제한 없음, 최소가 최대보다 크면 없음', () => {
    expect(matchRange(us, null, 60000).map((m) => m.u.id)).toEqual(['lo', 'in']);
    expect(matchRange(us, 90000, null).map((m) => m.u.id)).toEqual(['top', 'hi']);
    expect(matchRange(us, 90000, 60000)).toEqual([]);
  });
  it('fit = 중위가 ÷ 최대 가격, 최대 가격이 없으면 null', () => {
    expect(matchRange(us, null, 90000)[2].fit).toBe(1);
    expect(matchRange(us, 60000, null)[0].fit).toBeNull();
  });
});

describe('점수 정렬', () => {
  const ms = matchRange([unit({ id: 'a', n: 1 }), unit({ id: 'b', n: 9 }), unit({ id: 'c', n: 5 })], null, null);
  it('점수 높은 순, 점수 없으면 뒤로', () => {
    const sc = withScores(ms, [
      { score: 40, price: 40, cond: null, parts: [] },
      { score: null, price: null, cond: null, parts: [] },
      { score: 80, price: null, cond: 80, parts: [] },
    ]);
    expect(sortMatches(sc, 'score').map((m) => m.u.id)).toEqual(['c', 'a', 'b']);
    expect(sc[0].price).toBe(40);
    expect(sc[2].cond).toBe(80);
  });
  it('조건 대비 가격 낮은 순, 값 없으면 뒤로 (v0.15)', () => {
    const vs = matchRange(
      [unit({ id: 'a', vr: 0.05 }), unit({ id: 'b', vr: null }), unit({ id: 'c', vr: -0.12 })],
      null,
      null,
    );
    expect(sortMatches(vs, 'vr').map((m) => m.u.id)).toEqual(['c', 'a', 'b']);
  });
});

describe('지금 기준 가격으로 찾기 (v0.8)', () => {
  it('지금 기준 가격이 있으면 그 값, 없으면 12개월 중위가', () => {
    expect(priceOf({ nw: 61000, med: 58000 })).toBe(61000);
    expect(priceOf({ nw: null, med: 58000 })).toBe(58000);
    expect(priceOf({ med: 58000 })).toBe(58000);
  });
  it('가격대는 지금 기준 가격으로 거른다', () => {
    const us = [unit({ id: 'up', med: 58000, nw: 61000 }), unit({ id: 'down', med: 61000, nw: 59000 }), unit({ id: 'old', med: 60500 })];
    expect(matchRange(us, 60000, 90000).map((m) => m.u.id)).toEqual(['up', 'old']);
    expect(matchRange(us, 60000, 61000)[0].fit).toBe(1);
  });
  it('예산도 지금 기준 가격으로 견준다', () => {
    const a = affordability(70000, costs);
    const ms = matchUnits([unit({ id: 'up', med: a.small! - 100, nw: a.small! + 1 }), unit({ id: 'down', med: a.small! + 100, nw: a.small! })], a, costs);
    expect(ms.map((m) => m.u.id)).toEqual(['down']);
    expect(ms[0].fit).toBe(1);
  });
});
