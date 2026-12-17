import { describe, expect, it } from 'vitest';
import type { BacktestDim, BucketGroupStat, BucketResult, Regimes } from '../lib/types';
import { splitsOf } from './BucketTable';

const st = (v: number): BucketGroupStat => ({ uni: [v, v], upos: [1, 1], joint: [v, v], jpos: [1, 0], dates: [2, 2] });
const base: BucketResult = {
  kind: 'edges',
  edges: [null, 5],
  labels: ['5년 미만', '5년 이상'],
  n: [10, 10],
  uni: [0, 0],
  upos: [1, 1],
  udates: [2, 2],
  joint: [0, 0],
  jpos: [1, 1],
  used: [0, 0],
} as BucketResult;

const dims: Record<string, BacktestDim> = {
  market: { name: '서울 시장 흐름', labels: { up: '많이 오른 해', mid: '보통', down: '약했던 해' }, by_date: ['up', 'down', 'up', null] },
  gov: { name: '정부 계열', labels: { 민주: '민주당 계열 정부', 보수: '보수 정당 계열 정부' }, by_date: ['민주', '보수', '보수', '보수'] },
  kospi: { name: '주가 흐름', labels: { up: '코스피 오른 해', down: '코스피 내린 해' }, by_date: ['up', 'up', 'up', 'up'] },
};

describe('splitsOf', () => {
  it('정해진 순서(정부 계열 → 시장 흐름 → 주가 → 금리)로, 묶음이 둘 이상인 나눠 보기만', () => {
    const br = { ...base, byd: { market: { up: st(0.01), down: st(-0.02) }, gov: { 민주: st(0.03), 보수: st(0) }, kospi: { up: st(0.01) } } };
    const s = splitsOf(br, dims);
    expect(s.map((x) => x.key)).toEqual(['gov', 'market']);
    expect(s[0].groups.map((g) => [g.label, g.sub])).toEqual([
      ['민주당 계열', '정부 1개 시점'],
      ['보수 정당 계열', '정부 3개 시점'],
    ]);
    // 자료가 없는 묶음(보통)은 빼고 설정 순서대로
    expect(s[1].groups.map((g) => [g.g, g.sub])).toEqual([
      ['up', '2개 시점'],
      ['down', '1개 시점'],
    ]);
  });

  it('v0.15 자료(byg)는 정부 계열 하나로 읽는다', () => {
    const regimes: Regimes = {
      camps: { 민주: '민주당 계열 정부', 보수: '보수 정당 계열 정부' },
      presidents: [],
      by_date: [
        ['노무현', '민주'],
        ['이명박', '보수'],
      ],
    } as unknown as Regimes;
    const s = splitsOf({ ...base, byg: { 민주: st(0.01), 보수: st(0.02) } }, undefined, regimes);
    expect(s).toHaveLength(1);
    expect(s[0].groups.map((g) => g.sub)).toEqual(['정부 1개 시점', '정부 1개 시점']);
  });

  it('나눠 볼 자료가 없으면 빈 목록', () => {
    expect(splitsOf(base, dims)).toEqual([]);
  });
});
