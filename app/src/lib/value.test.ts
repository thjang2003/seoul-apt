import { describe, expect, it } from 'vitest';
import type { ValueMeta } from './types';
import { condText, hhClass, minHh, peerText, sameGroup, unknownErr, valueBand, valueHidden, valueText } from './value';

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

describe('비교 단지 세대수 기준 (v0.21, 200세대 이상)', () => {
  const v21 = (): ValueMeta => ({ ...vm(true), comp_min_hh: 200 });
  it('비교 대상 문구에 최소 세대수를 넣는다', () => {
    expect(minHh(v21())).toBe(200);
    expect(peerText(v21())).toBe('같은 구 주변의 200세대 이상 같은 평형 단지');
    expect(peerText({ ...vm(false), comp_min_hh: 1000 })).toBe('같은 구 주변의 1,000세대 이상 단지');
  });
  it('기준이 없거나 0이면 예전 문구 그대로', () => {
    expect(minHh(vm(true))).toBe(0);
    expect(minHh({ ...vm(true), comp_min_hh: 0 })).toBe(0);
    expect(peerText({ ...vm(true), comp_min_hh: 0 })).toBe('같은 구 주변의 같은 평형 단지');
    expect(hhClass(50, vm(true))).toBeNull();
  });
  it('단지 세대수 구간: 기준 이상 / 미만 / 모름', () => {
    expect(hhClass(200, v21())).toBe('big');
    expect(hhClass(199, v21())).toBe('small');
    expect(hhClass(null, v21())).toBe('unknown');
    expect(hhClass(undefined, v21())).toBe('unknown');
    expect(hhClass(0, v21())).toBe('unknown');
  });
});

describe('세대수 모르는 단지는 싣지 않음 (v0.23, 2026-12-17 사용자 결정)', () => {
  const v23 = (hide?: boolean): ValueMeta => ({
    ...vm(true),
    comp_min_hh: 200,
    ...(hide == null ? {} : { hide_unknown_hh: hide, hidden_units: 3237 }),
    accuracy: {
      median: 0.092,
      by_n: [],
      units: 6837,
      by_hh: [
        ['200세대 이상', 0.086, 5319, 'big'],
        ['200세대 미만', 0.116, 1518, 'small'],
        ['세대수 정보 없음', 0.19, 3237, 'unknown'],
      ],
    },
  });
  it('세대수가 없거나 0이면 숨긴 단지', () => {
    expect(valueHidden(null, v23(true))).toBe(true);
    expect(valueHidden(undefined, v23(true))).toBe(true);
    expect(valueHidden(0, v23(true))).toBe(true);
    expect(valueHidden(Number.NaN, v23(true))).toBe(true);
  });
  it('세대수를 알면 작은 단지도 숨기지 않는다', () => {
    expect(valueHidden(80, v23(true))).toBe(false);
    expect(valueHidden(1200, v23(true))).toBe(false);
  });
  it('숨기지 않은 옛 자료·자료 없음이면 false', () => {
    expect(valueHidden(null, v23())).toBe(false);
    expect(valueHidden(null, v23(false))).toBe(false);
    expect(valueHidden(null, undefined)).toBe(false);
  });
  it('세대수 정보 없음 줄의 오차', () => {
    expect(unknownErr(v23(true))).toBe(0.19);
    expect(unknownErr(vm(true))).toBeNull();
  });
});
