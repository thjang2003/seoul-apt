import { describe, expect, it } from 'vitest';
import { complexRows, householdsText, parkingPerHousehold, walkText } from './complex';
import type { ComplexInfo } from './types';

const cx = (p: Partial<ComplexInfo>): ComplexInfo => ({
  k: 'A13606004',
  kn: '돈암한신한진아파트',
  m: 'road',
  hh: 4509,
  hr: 580,
  ho: 3929,
  dc: 34,
  tf: 25,
  ud: '1998-07-01',
  ab: [1000, 2929, 0, null],
  pk: 3929,
  st: '분양',
  ht: '지역난방',
  hl: '계단식',
  at: '아파트',
  bd: '한신공영',
  sl: '4호선',
  ss: '성신여대입구',
  sw: '5~10분이내',
  bw: '5분이내',
  ...p,
});

describe('단지 정보', () => {
  it('세대수: 따로 등록된 임대 세대를 밝힌다', () => {
    expect(householdsText(cx({}))).toBe('4,509세대 (따로 등록된 임대 580세대 포함)');
    expect(householdsText(cx({ hh: 440, hr: 0 }))).toBe('440세대');
    expect(householdsText(cx({ hh: null }))).toBe('자료 없음');
    expect(householdsText(cx({ hh: 2840, hr: 0, hf: true }))).toBe('2,840세대 (세대수 대신 등록된 호수)');
  });
  it('도보 시간 구간 띄어쓰기', () => {
    expect(walkText('5분이내')).toBe('5분 이내');
    expect(walkText('20분초과')).toBe('20분 초과');
    expect(walkText('5~10분이내')).toBe('5~10분 이내');
  });
  it('주차 세대당 대수는 이 단지로 등록된 세대 기준', () => {
    expect(parkingPerHousehold(cx({}))).toBe(1);
    expect(parkingPerHousehold(cx({ ho: 0 }))).toBeNull();
    expect(parkingPerHousehold(cx({ pk: null }))).toBeNull();
  });
  it('표: 값이 없는 항목은 빼고 면적대는 있는 것만', () => {
    const rows = new Map(complexRows(cx({ bd: null, bw: null, st: '혼합' })));
    const plain = (t?: string) => t?.replace(/\u2060/g, '').replace(/\u00a0/g, ' ');
    expect(plain(rows.get('전용면적별 세대'))).toBe('60㎡ 이하 1,000 · 60~85㎡ 2,929');
    // 항목 사이에서만 줄이 바뀐다 (보통 공백은 구분자 ' · ' 양쪽뿐)
    expect(rows.get('전용면적별 세대')?.split(' ')).toEqual(['60\u2060㎡\u00a0이하\u00a01,000', '·', '60~85\u2060㎡\u00a02,929']);
    expect(rows.get('지하철')).toBe('4호선 성신여대입구역 · 도보 5~10분 이내');
    expect(rows.get('분양 형태')).toBe('분양·임대 혼합');
    expect(rows.get('사용승인')).toBe('1998.07.01');
    expect(rows.has('시공사')).toBe(false);
    expect(rows.has('버스정류장')).toBe(false);
  });
  it('전용면적별 세대가 없거나(null) 모두 0이면 그 줄을 뺀다', () => {
    expect(new Map(complexRows(cx({ ab: null }))).has('전용면적별 세대')).toBe(false);
    expect(new Map(complexRows(cx({ ab: [0, 0, null, 0] }))).has('전용면적별 세대')).toBe(false);
  });
});
