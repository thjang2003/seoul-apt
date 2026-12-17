import { describe, expect, it } from 'vitest';
import { macroCorr, macroRows, marketRows, monthSpan, pearson, phaseCounts, phaseStat, rateDir } from './market';
import type { MacroMeta, MarketMeta } from './types';

const mk: MarketMeta = {
  max_years: 4,
  min_units: 10,
  clip: 0.3,
  min_years: 2,
  phase: { strong: 0.05, weak: 0.02, labels: { up: '많이 오른 해', mid: '보통', down: '약했던 해' } },
  years: [
    [0, '2025-12-17', '2026-12-16', 0.12, 100, 'up'],
    [1, '2024-12-17', '2025-12-16', -0.03, 90, 'down'],
    [2, '2023-12-17', '2024-12-16', 0.08, 80, 'up'],
    [3, '2022-12-17', '2023-12-16', 0.03, 70, 'mid'],
  ],
  gu: { '11680': [[0, 0.1, 30], [1, -0.02, 28], [2, null, 5], [3, 0.03, 20]] },
  coverage: { units: 10, mu: 5, mw: 3 },
};

describe('marketRows', () => {
  it('해마다 서울 흐름·구 가운데·이 단위 차이를 맞춘다', () => {
    const rows = marketRows(mk, '11680', [
      [0, 0.5, 0.3],
      [1, -0.01, 0.01],
      [2, 0.1, null],
    ]);
    expect(rows.map((r) => r.year)).toEqual([2026, 2025, 2024, 2023]);
    expect(rows[0]).toMatchObject({ phase: 'up', ch: 0.5, gch: 0.1, x: 0.3, clipped: true });
    expect(rows[1]).toMatchObject({ phase: 'down', x: 0.01, clipped: false });
    // 구 값이 없는 해는 차이도 없다
    expect(rows[2]).toMatchObject({ ch: 0.1, gch: null, x: null });
    // 이 단위 거래가 없는 해
    expect(rows[3]).toMatchObject({ ch: null, x: null, phase: 'mid' });
  });

  it('자료가 없는 구·단위도 서울 해는 모두 나온다', () => {
    const rows = marketRows(mk, '99999', undefined);
    expect(rows).toHaveLength(4);
    expect(rows.every((r) => r.gch == null && r.x == null)).toBe(true);
  });
});

describe('phaseStat', () => {
  const rows = marketRows(mk, '11680', [
    [0, 0.2, 0.1],
    [2, 0.1, -0.04],
    [1, 0.0, 0.02],
  ]);
  it('그 흐름의 해 수, 더 오른 해 수, 평균', () => {
    const up = phaseStat(rows, 'up', 2);
    expect(up.n).toBe(2);
    expect(up.pos).toBe(1);
    expect(up.mean).toBeCloseTo(0.03, 6);
  });
  it('해가 모자라면 평균을 내지 않는다', () => {
    expect(phaseStat(rows, 'down', 2)).toEqual({ n: 1, pos: 1, mean: null });
  });
  it('흐름별 해 수', () => {
    expect(phaseCounts(mk)).toEqual({ up: 2, mid: 1, down: 1 });
  });
});

describe('pearson', () => {
  it('완전한 양·음의 상관과 계산할 수 없는 경우', () => {
    expect(pearson([1, 2, 3], [2, 4, 6])).toBeCloseTo(1, 9);
    expect(pearson([1, 2, 3], [3, 2, 1])).toBeCloseTo(-1, 9);
    expect(pearson([1, 2], [1, 2])).toBeNull();
    expect(pearson([1, 1, 1], [1, 2, 3])).toBeNull();
  });
});

describe('macroRows·macroCorr', () => {
  const mc: MacroMeta = {
    source: 'test',
    fetched_at: '2026-12-17',
    series: {},
    min_months: 9,
    years: [
      { k: 0, kospi: [3000, 0.2], base_rate: [2.5, -0.5] },
      { k: 1, kospi: [2500, -0.1], base_rate: [3.0, 0.5] },
      { k: 2, kospi: [2780, 0.15], base_rate: [2.5, -0.25] },
      { k: 3, kospi: [2400, 0.01], base_rate: [2.75, 0.0] },
      { k: 4, kospi: [2380, 0.05], base_rate: [2.75, 0.25] },
    ],
    hikes: [],
  };
  it('서울 해마다 금리·주가를 붙이고, 같은 해·1년 전 상관을 낸다', () => {
    const rows = macroRows(mk, mc);
    expect(rows).toHaveLength(4);
    expect(rows[0].v.kospi).toEqual([3000, 0.2]);
    const c = macroCorr(rows, mc);
    const kospi = c.find((x) => x.key === 'kospi')!;
    expect(kospi.sameN).toBe(4);
    expect(kospi.same).toBeCloseTo(pearson([0.12, -0.03, 0.08, 0.03], [0.2, -0.1, 0.15, 0.01])!, 9);
    // 1년 전: 서울 k=0 ↔ 코스피 k=1, … 서울 k=3 ↔ 코스피 k=4
    expect(kospi.lagN).toBe(4);
    expect(kospi.lag).toBeCloseTo(pearson([0.12, -0.03, 0.08, 0.03], [-0.1, 0.15, 0.01, 0.05])!, 9);
    const m = c.find((x) => x.key === 'mortgage_rate')!;
    expect(m.sameN).toBe(0);
    expect(m.same).toBeNull();
  });
});

describe('rateDir·monthSpan', () => {
  it('기준금리 흐름: ±step 경계 포함', () => {
    expect(rateDir(0.25, 0.25)).toBe('up');
    expect(rateDir(-0.25, 0.25)).toBe('down');
    expect(rateDir(0.1, 0.25)).toBe('flat');
    expect(rateDir(null, 0.25)).toBeNull();
  });
  it('달 범위를 차트 가로 위치로', () => {
    // 연 단위: 2022년 1월 시작 = 2021.5, 2022년 12월 끝 = 2022.5
    expect(monthSpan('2022-01', '2022-12', 'y')).toEqual([2021.5, 2022.5]);
    // 분기 단위: 2022년 4월 시작 = 2분기 시작(2022×4 + 0.5), 6월 끝 = 2분기 끝(2022×4 + 1.5)
    expect(monthSpan('2022-04', '2022-06', 'q')).toEqual([2022 * 4 + 0.5, 2022 * 4 + 1.5]);
  });
});
