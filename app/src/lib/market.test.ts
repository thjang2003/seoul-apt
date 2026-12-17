import { describe, expect, it } from 'vitest';
import { macroCorr, macroRows, marketRows, monthSpan, pearson, periodMonths, phaseCounts, phaseStat, rateDir, rateOn, ratePeriod, rateSegs, rateSpanText } from './market';
import type { MacroMeta, MarketMeta, RateSteps } from './types';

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

describe('기준금리 띠 차트 (v0.26)', () => {
  const rs: RateSteps = { last: '2020-06', steps: [['2019-07', 1.5], ['2019-10', 1.25], ['2020-03', 0.75], ['2020-05', 0.5]] };

  it('rateSegs: 바뀐 달 첫날부터 다음 바뀐 달 첫날까지, 마지막은 마지막 달 끝까지 (연 단위)', () => {
    const segs = rateSegs(rs, 'y');
    expect(segs.length).toBe(4);
    // 2019-07 시작 = 2019 + (7 − 7)/12 = 2019, 2019-10 시작 = 2019 + 3/12
    expect(segs[0][0]).toBeCloseTo(2019, 9);
    expect(segs[0][1]).toBeCloseTo(2019.25, 9);
    expect(segs[0][2]).toBe(1.5);
    // 구간이 끊기지 않고 이어진다
    for (let i = 1; i < segs.length; i++) expect(segs[i][0]).toBeCloseTo(segs[i - 1][1], 9);
    // 마지막 구간은 2020-06 끝 = 2020-07 시작 = 2020 + 0/12
    expect(segs[3][1]).toBeCloseTo(2020, 9);
  });

  it('rateSegs: 분기 단위도 monthSpan과 같은 자리', () => {
    const segs = rateSegs(rs, 'q');
    expect(segs[0][0]).toBeCloseTo(monthSpan('2019-07', '2019-07', 'q')[0], 9);
    expect(segs[3][1]).toBeCloseTo(monthSpan('2020-06', '2020-06', 'q')[1], 9);
  });

  it('rateOn: 그 달에 적용된 값, 자료 밖은 null', () => {
    expect(rateOn(rs, '2019-06')).toBeNull();
    expect(rateOn(rs, '2019-07')).toBe(1.5);
    expect(rateOn(rs, '2019-12')).toBe(1.25);
    expect(rateOn(rs, '2020-04')).toBe(0.75);
    expect(rateOn(rs, '2020-06')).toBe(0.5);
    expect(rateOn(rs, '2020-07')).toBeNull();
  });

  it('periodMonths: 해와 분기(k = 연×4 + 0~3)', () => {
    expect(periodMonths(2020, 'y')).toEqual(['2020-01', '2020-12']);
    expect(periodMonths(2020 * 4 + 0, 'q')).toEqual(['2020-01', '2020-03']);
    expect(periodMonths(2020 * 4 + 3, 'q')).toEqual(['2020-10', '2020-12']);
  });

  it('ratePeriod·rateSpanText: 기간 시작(앞 달 값) → 마지막 달, 자료 앞뒤는 자료가 있는 달까지', () => {
    expect(rateSpanText(ratePeriod(rs, 2019 * 4 + 3, 'q'))).toBe('1.50→1.25%'); // 2019 4분기: 첫 달 10월에 내림 → 앞 달 9월 값에서 시작
    expect(rateSpanText(ratePeriod(rs, 2020 * 4 + 0, 'q'))).toBe('1.25→0.75%');
    expect(rateSpanText(ratePeriod(rs, 2020 * 4 + 1, 'q'))).toBe('0.75→0.50%'); // 4~6월, 6월이 마지막 달
    expect(rateSpanText(ratePeriod(rs, 2019, 'y'))).toBe('1.50→1.25%'); // 7월부터 자료 (앞 달이 자료 앞이면 첫 자료 달 값)
    expect(rateSpanText(ratePeriod(rs, 2019 * 4 + 2, 'q'))).toBe('1.50%'); // 3분기는 7월부터 그대로
    expect(rateSpanText(ratePeriod(rs, 2020, 'y'))).toBe('1.25→0.50%'); // 6월까지 자료
    expect(ratePeriod(rs, 2018, 'y')).toBeNull();
    expect(ratePeriod(rs, 2021, 'y')).toBeNull();
    expect(rateSpanText([3.25, 3.25])).toBe('3.25%');
    expect(rateSpanText(null)).toBeNull();
  });
});
