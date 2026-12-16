import { describe, expect, it } from 'vitest';
import { distanceText, heightText, locationRows } from './location';

describe('위치 표기 (v0.9)', () => {
  it('높이 차: 단지 − 역, 1m 미만은 같은 높이', () => {
    expect(heightText(12.34)).toBe('단지가 역보다 12.3m 높음(역에서 오르막)');
    expect(heightText(-5)).toBe('단지가 역보다 5.0m 낮음(역으로 오르막)');
    expect(heightText(0.4)).toBe('역과 거의 같은 높이');
    expect(heightText(null)).toBe('자료 없음');
  });
  it('직선거리와 역세권(800m 안)', () => {
    expect(distanceText(473, 800)).toBe('직선 473m · 역세권');
    expect(distanceText(1250, 800)).toBe('직선 1,250m');
    expect(distanceText(undefined, 800)).toBe('자료 없음');
  });
  it('상세 표 줄', () => {
    const rows = locationRows({ lat: 37.5, lon: 127, sn: '종로3가', sl: '1호선·3호선', sd: 417, n8: 2, g: 31.2, sg: 26.8, hd: 4.4 }, 800);
    expect(rows[0]).toEqual(['가까운 역', '종로3가역 (1호선·3호선)']);
    expect(rows.map((r) => r[0])).toEqual(['가까운 역', '역까지 거리', '직선 800m 안 역', '역과 높이 차', '지면 높이(근사)']);
  });
});
