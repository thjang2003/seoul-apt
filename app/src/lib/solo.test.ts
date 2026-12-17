import { describe, expect, it } from 'vitest';
import { dongSource, soloRows, soloVerdict } from './solo';
import type { SoloInfo, SoloMeta } from './types';

const META: SoloMeta = {
  radius_m: 300,
  multi_dong: 2,
  zone: null,
  counts: { complexes: 10, judged: 9, one: 5, solo: 2, by_source: {} },
  built_at: null,
};
const info = (o: Partial<SoloInfo>): SoloInfo => ({ dn: 1, ds: 'kapt', gn: 1, nr: 0, mn: 0, z: null, so: 3, ...o });

describe('나홀로 판정 문구', () => {
  it('나홀로면 이유를 붙인다', () => {
    expect(soloVerdict(3, 1)).toBe('나홀로 아파트 (1개 동 · 주변에 아파트 단지 없음)');
    expect(soloVerdict(5, 1)).toBe('나홀로 아파트 (1개 동 · 상업지역)');
    expect(soloVerdict(7, 1)).toBe('나홀로 아파트 (1개 동 · 주변에 아파트 단지 없음 · 상업지역)');
  });
  it('1개 동이어도 주변에 단지가 있으면 나홀로가 아니다', () => {
    expect(soloVerdict(1, 1)).toContain('나홀로로 보지 않음');
  });
  it('여러 동이면 주변과 상관없이 나홀로가 아니다', () => {
    expect(soloVerdict(2, 4)).toBe('나홀로 아님 (4개 동)');
    expect(soloVerdict(0, null)).toBe('나홀로 아님 (여러 동)');
    expect(soloVerdict(null, 1)).toBe('판정하지 못함');
  });
  it('동 수 출처', () => {
    expect(dongSource({ ds: 'group', gn: 6 })).toBe('동마다 나뉜 실거래 단지 6곳을 묶음');
    expect(dongSource({ ds: 'blank', gn: 1 })).toContain('1개 동으로 어림');
    expect(dongSource({ ds: null, gn: null })).toBe('출처 없음');
  });
  it('표: 용도지역 줄은 자료가 있을 때만', () => {
    const rows = soloRows(info({ nr: 4, mn: 1, so: 1 }), META);
    expect(rows.map((r) => r[0])).toEqual(['판정', '동 수', '직선 300m 안 아파트 단지']);
    expect(rows[2][1]).toBe('동 2개 이상 1곳 · 1개 동 단지 포함 4곳');
    const z = soloRows(info({ z: '일반상업지역', so: 5 }), { ...META, zone: { source: '용도지역', date: '2026-12-01' } });
    expect(z[3]).toEqual(['용도지역', '일반상업지역']);
  });
});
