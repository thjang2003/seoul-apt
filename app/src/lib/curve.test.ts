import { describe, expect, it } from 'vitest';
import { curveSegs, splitPaths, tangents } from './curve';

// "C x1,y1 x2,y2 x,y" → 숫자 6개
const nums = (c: string) => c.slice(1).split(/[ ,]/).map(Number);

describe('tangents', () => {
  it('두 점이면 직선 기울기', () => {
    expect(tangents([0, 10], [0, 5])).toEqual([0.5, 0.5]);
  });
  it('꼭대기 점의 접선은 수평', () => {
    const m = tangents([0, 1, 2], [0, 10, 0]);
    expect(m[1]).toBe(0);
  });
  it('평평한 구간은 기울기 0', () => {
    expect(tangents([0, 1, 2, 3], [5, 5, 5, 5])).toEqual([0, 0, 0, 0]);
  });
});

describe('curveSegs', () => {
  it('단조 증가 자료에서 제어점이 두 점 사이 값을 벗어나지 않는다', () => {
    const xs = [0, 10, 20, 50, 60];
    const ys = [100, 90, 40, 35, 0];
    curveSegs(xs, ys).forEach((c, i) => {
      const [, y1, , y2] = nums(c);
      const lo = Math.min(ys[i], ys[i + 1]);
      const hi = Math.max(ys[i], ys[i + 1]);
      expect(y1).toBeGreaterThanOrEqual(lo - 1e-9);
      expect(y1).toBeLessThanOrEqual(hi + 1e-9);
      expect(y2).toBeGreaterThanOrEqual(lo - 1e-9);
      expect(y2).toBeLessThanOrEqual(hi + 1e-9);
    });
  });
  it('두 점이면 제어점이 직선 위에 있다', () => {
    const [x1, y1, x2, y2, x, y] = nums(curveSegs([0, 30], [0, 30])[0]);
    expect([x1, y1, x2, y2, x, y]).toEqual([10, 10, 20, 20, 30, 30]);
  });
  it('점이 하나면 곡선이 없다', () => {
    expect(curveSegs([5], [5])).toEqual([]);
  });
});

describe('splitPaths', () => {
  it('이어진 기간은 한 경로로, 빈 기간을 건너는 구간은 옅은 선으로', () => {
    const ks = [1, 2, 3, 6, 7];
    const xs = [0, 10, 20, 50, 60];
    const ys = [5, 6, 7, 8, 9];
    const { solid, bridge } = splitPaths(ks, xs, ys);
    // 진한 선: 1→2→3 한 덩어리, 6→7 한 덩어리 (M 두 번)
    expect(solid.match(/M/g)?.length).toBe(2);
    expect(solid.startsWith('M0,5C')).toBe(true);
    expect(solid).toContain('M50,8C');
    // 옅은 선: 3→6 하나
    expect(bridge.match(/M/g)?.length).toBe(1);
    expect(bridge.startsWith('M20,7C')).toBe(true);
    expect(bridge.endsWith('50,8')).toBe(true);
  });
  it('빈 기간이 없으면 옅은 선이 없다', () => {
    const { solid, bridge } = splitPaths([1, 2, 3], [0, 1, 2], [0, 1, 0]);
    expect(bridge).toBe('');
    expect(solid.match(/M/g)?.length).toBe(1);
  });
  it('떨어진 점만 있으면 모두 옅은 선', () => {
    const { solid, bridge } = splitPaths([1, 4, 9], [0, 30, 80], [1, 2, 3]);
    expect(solid).toBe('');
    expect(bridge.match(/M/g)?.length).toBe(2);
  });
});
