import { describe, expect, it } from 'vitest';
import { lineLookup, meters, nearMap, radiusOf, runText, selectedLines, stationRows, withRo } from './lines';
import type { Match } from './recommend';
import type { LineFile, LinesMeta, Unit } from './types';

const lm: LinesMeta = {
  radius: { options: [500, 800, 1000], default: 800 },
  max_m: 1000,
  transfer_max_m: 500,
  items: [
    { id: '1', name: '1호선', color: '#0052A4', ns: 3, nc: 3, gus: ['11110'] },
    { id: '2', name: '2호선', color: '#00A84D', ns: 3, nc: 2, gus: ['11140'] },
  ],
};

// 2호선 모양: 가-나-다, 다에서 갈라지는 라(지선), 마가 가로 이어지는 순환
const two: LineFile = {
  id: '2',
  name: '2호선',
  color: '#00A84D',
  st: [
    { n: '가', no: '201', c: [['a', 300], ['b', 900]] },
    { n: '나', no: '202', c: [] },
    { n: '다', no: '203', x: ['1'], c: [['c', 100]] },
    { n: '라', no: '203-1', r: { f: '다', k: 'b', nm: '지선' }, c: [['d', 700]] },
    { n: '마', no: '204', r: { f: '다', k: 'c' }, lp: '가', c: [['e', 50]] },
  ],
};
const one: LineFile = {
  id: '1',
  name: '1호선',
  color: '#0052A4',
  st: [{ n: '다', no: '101', x: ['2'], c: [['c', 400], ['f', 600]] }],
};

const match = (id: string, g = '84'): Match => ({
  u: { id, g, nm: id } as unknown as Unit,
  max: null,
  fit: null,
  score: null,
  parts: [],
});

describe('노선 고르기', () => {
  it('반경은 선택지에 있을 때만 쓴다', () => {
    expect(radiusOf(lm, 500)).toBe(500);
    expect(radiusOf(lm, 650)).toBe(800);
  });
  it('자료에 있는 노선만 설정 순서로', () => {
    expect(selectedLines(lm, ['2', 'zz', '1']).map((x) => x.id)).toEqual(['1', '2']);
    expect(selectedLines(undefined, ['1'])).toEqual([]);
  });
});

describe('nearMap', () => {
  it('반경 안 단지를 노선마다 모으고 가까운 순으로', () => {
    const m = nearMap([two, one], 800);
    expect([...m.keys()].sort()).toEqual(['a', 'c', 'd', 'e', 'f']); // b는 900m라 빠짐
    expect(m.get('c')).toEqual([
      { line: '2', st: '다', m: 100 },
      { line: '1', st: '다', m: 400 },
    ]);
    expect(nearMap([two], 500).has('d')).toBe(false);
  });
});

describe('stationRows', () => {
  it('구간·순환 표시를 넣고 후보 없는 역을 묶는다', () => {
    const ms = [match('e'), match('a', '59'), match('c'), match('a', '84')];
    const rows = stationRows(two, ms, 800);
    // 가(a) · 나(없음) · 다(c) · [다에서 갈라짐 지선] 라(d는 후보 아님) · [다에서 이어짐] 마(e) · ↻가
    expect(rows.map((r) => r.kind)).toEqual(['st', 'empty', 'st', 'run', 'empty', 'run', 'st', 'loop']);
    expect(rows[3]).toEqual({ kind: 'run', from: '다', branch: true, name: '지선' });
    expect(rows[5]).toEqual({ kind: 'run', from: '다', branch: false });
    expect(rows[7]).toEqual({ kind: 'loop', to: '가' });
    const first = rows[0];
    if (first.kind !== 'st') throw new Error('kind');
    // 같은 단지의 면적 두 개가 목록 정렬 순서대로, 거리는 역까지
    expect(first.items.map((x) => [x.m.u.id, x.m.u.g, x.d])).toEqual([
      ['a', '59', 300],
      ['a', '84', 300],
    ]);
    expect(first.complexes).toBe(1);
    expect(rows[1]).toEqual({ kind: 'empty', names: ['나'] });
    expect(rows[4]).toEqual({ kind: 'empty', names: ['라'] });
  });
  it('후보가 아니거나 반경 밖이면 빈 역', () => {
    const rows = stationRows(two, [match('c')], 50);
    expect(rows.filter((r) => r.kind === 'st')).toEqual([]);
    expect(rows[0]).toEqual({ kind: 'empty', names: ['가', '나', '다'] });
  });
  it('구간 글', () => {
    expect(runText({ from: '성수', branch: true, name: '성수지선' })).toBe('성수에서 갈라짐 · 성수지선');
    expect(runText({ from: '응암', branch: false })).toBe('응암에서 이어짐');
  });
});

describe('글자', () => {
  it('거리와 조사', () => {
    expect(meters(800)).toBe('800m');
    expect(meters(1000)).toBe('1km');
    expect(withRo('시청')).toBe('시청으로');
    expect(withRo('서울')).toBe('서울로');
    expect(withRo('가좌')).toBe('가좌로');
    expect(withRo('DMC')).toBe('DMC(으)로');
  });
  it('환승 표시용 노선 이름', () => {
    const m = lineLookup({ ...lm, other: [{ id: 'ic1', name: '인천1호선', color: '#7CA8D5' }] });
    expect(m.get('2')?.name).toBe('2호선');
    expect(m.get('ic1')?.color).toBe('#7CA8D5');
  });
});
