import { describe, expect, it } from 'vitest';
import meta from '../../public/data/meta.json';
import { affordability, filterUnits, matchUnits, sortMatches, type Filters } from './recommend';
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
