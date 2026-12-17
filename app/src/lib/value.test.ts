import { describe, expect, it } from 'vitest';
import type { ValueMeta } from './types';
import { condText, peerText, sameGroup, valueBand, valueText } from './value';

const LAB = { low: -0.1, high: 0.1, very_low: -0.2, very_high: 0.2 };
const vm = (same_group?: boolean): ValueMeta => ({
  bandwidth_m: 350,
  same_gu_only: true,
  gu_prior: 0.5,
  weight_cap: 10,
  comparables: 6,
  label: LAB,
  accuracy: { median: 0.106, by_n: [], units: 10 },
  shares: {},
  effects: [],
  units: 10,
  dongs: 3,
  ...(same_group == null ? {} : { same_group, group_prior: 3 }),
});

describe('조건 대비 가격 설명 문구 (v0.20 같은 평형끼리 비교)', () => {
  it('같은 평형끼리면 비교 대상에 "같은 평형"을 넣고 보정 조건에서 평형을 뺀다', () => {
    expect(sameGroup(vm(true))).toBe(true);
    expect(peerText(vm(true))).toBe('같은 구 주변의 같은 평형 단지');
    expect(condText(vm(true))).toBe('연식·세대수·역·언덕·학교·학원·업무지구');
    expect(condText(vm(true), true)).toBe('연식·세대수·역까지 거리·언덕·초등학교·학원·업무지구 접근성');
  });

  it('v0.19까지 자료(same_group 없음)는 모든 평형을 섞고 평형을 보정한다', () => {
    expect(sameGroup(vm())).toBe(false);
    expect(sameGroup(vm(false))).toBe(false);
    expect(peerText(vm())).toBe('같은 구 주변 단지');
    expect(condText(vm())).toBe('연식·세대수·평형·역·언덕·학교·학원·업무지구');
  });

  it('표현 구간은 아래 경계를 포함한다', () => {
    expect(valueBand(-0.2, LAB)).toBe('low');
    expect(valueBand(-0.2001, LAB)).toBe('vlow');
    expect(valueBand(0.1, LAB)).toBe('high');
    expect(valueText(null, LAB)).toBeNull();
    expect(valueText(-0.14, LAB)).toBe('−14% · 낮은 편');
  });
});
