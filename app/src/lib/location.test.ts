import { describe, expect, it } from 'vitest';
import { commuteRows, commuteText, distanceText, heightText, locationRows, schoolRows } from './location';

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

describe('학군·업무지구 표기 (v0.10)', () => {
  const base = { lat: 37.5, lon: 127, sn: '대치', sl: '3호선', sd: 353, n8: 2, g: 20, sg: 19, hd: 1 };
  it('학군: 학원 수가 없으면 초등학교 줄만', () => {
    expect(schoolRows({ ...base, en: '서울대곡초등학교', ed: 212.4, e8: 3 }, 1000)).toEqual([
      ['가까운 공립 초등학교', '서울대곡초등학교 · 직선 212m'],
      ['직선 800m 안 공립 초등학교', '3곳'],
    ]);
    const r = schoolRows({ ...base, en: 'A', ed: 100, e8: 1, an: 1234, ab: 310 }, 1000);
    expect(r[2]).toEqual(['직선 1,000m 안 학원·교습소', '1,234곳 (건물 310곳)']);
    expect(schoolRows(base, 1000)).toEqual([]);
  });
  it('업무지구 시간 문장', () => {
    expect(commuteText([31.6, '대치', 4.4, 1])).toBe('약 32분 · 대치역에서 (걷기 4분, 환승 1회)');
    expect(commuteText([12.0, '강남', 12.0, 0])).toBe('약 12분 · 강남역까지 걷기');
    expect(commuteText([20, '신당', 3, 0])).toBe('약 20분 · 신당역에서 (걷기 3분, 환승 없음)');
    expect(commuteText([null, null, null, null])).toBe('자료 없음');
  });
  it('업무지구 표 줄과 접근성 값', () => {
    const l = { ...base, cw: { gangnam: [20, '대치', 4, 1] as [number, string, number, number] }, cr: 2.345 };
    expect(commuteRows(l, [{ key: 'gangnam', name: '강남' }, { key: 'pangyo', name: '판교' }])).toEqual([
      ['강남', '약 20분 · 대치역에서 (걷기 4분, 환승 1회)'],
      ['판교', '자료 없음'],
      ['접근성 값', '2.35 / 3.5'],
    ]);
  });
});
