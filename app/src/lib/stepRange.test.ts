import { describe, expect, it } from 'vitest';
import { agesFromYears, binCounts, clampPair, inRange, rangeOf, stopIndex, yearsFromAges } from './stepRange';

const S = [0, 100, 300, 1000, 3000];

describe('눈금 범위', () => {
  it('값 → 가장 가까운 눈금, null은 끝', () => {
    expect(stopIndex(S, null, 'lo')).toBe(0);
    expect(stopIndex(S, null, 'hi')).toBe(4);
    expect(stopIndex(S, 280, 'lo')).toBe(2);
    expect(stopIndex(S, 99999, 'hi')).toBe(4);
  });
  it('끝 눈금이면 그쪽 제한 없음', () => {
    expect(rangeOf(S, 0, 4)).toEqual([null, null]);
    expect(rangeOf(S, 1, 3)).toEqual([100, 1000]);
    expect(rangeOf(S, 2, 4)).toEqual([300, null]);
  });
  it('손잡이는 서로 넘거나 겹치지 않는다', () => {
    expect(clampPair('lo', 3, 1, 3, 4)).toEqual([2, 3]);
    expect(clampPair('hi', 0, 1, 3, 4)).toEqual([1, 2]);
    expect(clampPair('hi', 9, 1, 3, 4)).toEqual([1, 4]);
    expect(clampPair('lo', -2, 1, 3, 4)).toEqual([0, 3]);
  });
  it('칸별 개수: 첫 칸은 그 아래, 마지막 칸은 그 위 모두', () => {
    expect(binCounts(S, [-5, 0, 50, 100, 299, 300, 999, 1000, 2999, 3000, 9000, Number.NaN])).toEqual([3, 2, 2, 4]);
  });
  it('범위 안 (양 끝 포함)', () => {
    expect(inRange(300, 300, null)).toBe(true);
    expect(inRange(299, 300, null)).toBe(false);
    expect(inRange(5, null, 5)).toBe(true);
  });
});

describe('연식 ↔ 준공연도', () => {
  it('연식 5~10년은 준공 2016~2021년 (기준 2026년)', () => {
    expect(yearsFromAges(2026, 5, 10)).toEqual({ yearFrom: 2016, yearTo: 2021 });
    expect(agesFromYears(2026, 2016, 2021)).toEqual([5, 10]);
  });
  it('비운 쪽은 제한 없음', () => {
    expect(yearsFromAges(2026, null, 5)).toEqual({ yearFrom: 2021, yearTo: null });
    expect(yearsFromAges(2026, 30, null)).toEqual({ yearFrom: null, yearTo: 1996 });
    expect(agesFromYears(2026, null, null)).toEqual([null, null]);
  });
});
