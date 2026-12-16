import { describe, expect, it } from 'vitest';
import { clickTo, dragTo, easeOut, keyTo, pickMode, rangeDomain, snapRange, snapStep, toRange, valueAt } from './rangeDrag';

describe('rangeDomain', () => {
  const prices = Array.from({ length: 100 }, (_, i) => (i + 1) * 2000); // 2천만~20억
  it('단지 가격 분포(상위 3% 뺌)에 맞춘다', () => {
    const { D, tick } = rangeDomain(prices, [null, null], 6);
    // 97% 분위 19.4억 × 1.05 ≈ 20.4억 → 눈금 간격의 배수로 올림
    expect(D).toBeGreaterThanOrEqual(203700);
    expect(D % tick).toBe(0);
    expect(D).toBeLessThan(260000);
  });
  it('눈금자 안의 가격대는 축을 바꾸지 않는다(손을 떼도 축이 움직이지 않게)', () => {
    const a = rangeDomain(prices, [null, null], 6);
    const b = rangeDomain(prices, [50000, a.D - 1], 6);
    expect(b).toEqual(a);
  });
  it('입력한 가격대가 눈금자를 넘으면 넓힌다', () => {
    const a = rangeDomain(prices, [null, null], 6);
    const b = rangeDomain(prices, [null, a.D], 6);
    expect(b.D).toBeGreaterThanOrEqual(a.D * 1.15);
    const c = rangeDomain(prices, [a.D * 2, null], 6);
    expect(c.D).toBeGreaterThanOrEqual(a.D * 2.6);
  });
  it('단지가 없으면 전처럼 가격대 기준', () => {
    const { D } = rangeDomain([], [60000, 90000], 6);
    expect(D).toBeGreaterThanOrEqual(144000);
  });
});

describe('snapStep · valueAt', () => {
  it('눈금자를 약 100칸으로 나눈 보기 좋은 간격, 최소 1천만', () => {
    expect(snapStep(400000)).toBe(5000);
    expect(snapStep(100000)).toBe(1000);
    expect(snapStep(30000)).toBe(1000);
  });
  it('화면 위치를 간격에 맞춰 반올림하고 0~D로 자른다', () => {
    expect(valueAt(150, 300, 400000, 5000)).toBe(200000);
    expect(valueAt(151, 300, 400000, 5000)).toBe(200000); // 201,333 → 200,000
    expect(valueAt(-20, 300, 400000, 5000)).toBe(0);
    expect(valueAt(320, 300, 400000, 5000)).toBe(400000);
    expect(valueAt(10, 0, 400000, 5000)).toBe(0);
  });
});

describe('pickMode', () => {
  it('손잡이 근처면 그 손잡이, 띠 안이면 옮기기, 나머지는 새로 긋기', () => {
    expect(pickMode(98, 100, 200, true, 10)).toBe('lo');
    expect(pickMode(205, 100, 200, true, 10)).toBe('hi');
    expect(pickMode(150, 100, 200, true, 10)).toBe('move');
    expect(pickMode(50, 100, 200, true, 10)).toBe('new');
    expect(pickMode(150, 100, 200, false, 10)).toBe('new');
  });
  it('띠가 좁아 두 손잡이가 겹치면 바깥쪽은 그쪽 손잡이, 안쪽은 가까운 쪽', () => {
    expect(pickMode(95, 100, 106, true, 14)).toBe('lo');
    expect(pickMode(110, 100, 106, true, 14)).toBe('hi');
    expect(pickMode(101, 100, 106, true, 14)).toBe('lo');
    expect(pickMode(105, 100, 106, true, 14)).toBe('hi');
  });
});

describe('dragTo', () => {
  const D = 400000;
  const st = 5000;
  it('최소 손잡이는 최대 − 간격을 넘지 못한다', () => {
    const s = { mode: 'lo' as const, lo: 100000, hi: 200000, anchor: 100000 };
    expect(dragTo(s, 150000, D, st)).toEqual([150000, 200000]);
    expect(dragTo(s, 250000, D, st)).toEqual([195000, 200000]);
    expect(dragTo(s, -10, D, st)).toEqual([0, 200000]);
  });
  it('최대 손잡이는 최소 + 간격보다 작아지지 않고 D를 넘지 않는다', () => {
    const s = { mode: 'hi' as const, lo: 100000, hi: 200000, anchor: 200000 };
    expect(dragTo(s, 50000, D, st)).toEqual([100000, 105000]);
    expect(dragTo(s, 500000, D, st)).toEqual([100000, 400000]);
  });
  it('옮기기는 폭을 지키며 0~D 안에 머문다', () => {
    const s = { mode: 'move' as const, lo: 100000, hi: 200000, anchor: 150000 };
    expect(dragTo(s, 180000, D, st)).toEqual([130000, 230000]);
    expect(dragTo(s, 0, D, st)).toEqual([0, 100000]);
    expect(dragTo(s, D, D, st)).toEqual([300000, 400000]);
  });
  it('새로 긋기는 누른 곳과 지금 위치 사이', () => {
    const s = { mode: 'new' as const, lo: 0, hi: D, anchor: 120000 };
    expect(dragTo(s, 90000, D, st)).toEqual([90000, 120000]);
    expect(dragTo(s, 160000, D, st)).toEqual([120000, 160000]);
  });
});

describe('clickTo · toRange · keyTo', () => {
  it('눌렀다 떼면 가까운 끝을 옮긴다', () => {
    expect(clickTo(100000, 200000, 80000, 5000, 400000)).toEqual([80000, 200000]);
    expect(clickTo(100000, 200000, 260000, 5000, 400000)).toEqual([100000, 260000]);
  });
  it('양 끝은 제한 없음으로 바꾼다', () => {
    expect(toRange(0, 400000, 400000)).toEqual([null, null]);
    expect(toRange(50000, 120000, 400000)).toEqual([50000, 120000]);
  });
  it('키보드: 화살표 한 칸, PageUp 열 칸, Home/End 끝까지, 그 밖의 키는 null', () => {
    expect(keyTo('ArrowRight', 'lo', 100000, 200000, 5000, 400000)).toEqual([105000, 200000]);
    expect(keyTo('ArrowLeft', 'hi', 100000, 200000, 5000, 400000)).toEqual([100000, 195000]);
    expect(keyTo('PageUp', 'hi', 100000, 200000, 5000, 400000)).toEqual([100000, 250000]);
    expect(keyTo('Home', 'lo', 100000, 200000, 5000, 400000)).toEqual([0, 200000]);
    expect(keyTo('End', 'hi', 100000, 200000, 5000, 400000)).toEqual([100000, 400000]);
    expect(keyTo('End', 'lo', 100000, 200000, 5000, 400000)).toEqual([195000, 200000]);
    expect(keyTo('a', 'lo', 100000, 200000, 5000, 400000)).toBeNull();
  });
});

describe('snapRange · easeOut', () => {
  it('움직이는 동안 글자는 간격에 맞춘 값, 양 끝은 제한 없음', () => {
    expect(snapRange(61200, 88900, 5000, 400000)).toEqual([60000, 90000]);
    expect(snapRange(1200, 399000, 5000, 400000)).toEqual([null, null]);
  });
  it('처음엔 빠르고 끝에서 천천히, 0~1 밖은 자른다', () => {
    expect(easeOut(0)).toBe(0);
    expect(easeOut(1)).toBe(1);
    expect(easeOut(0.5)).toBeCloseTo(0.875);
    expect(easeOut(-1)).toBe(0);
    expect(easeOut(2)).toBe(1);
  });
});
