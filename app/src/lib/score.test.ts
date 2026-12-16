import { describe, expect, it } from 'vitest';
import meta from '../../public/data/meta.json';
import { backtestNote, changedCount, critText, critValue, percentiles, scoreUnits, settingsFor } from './score';
import type { Backtest, ScoreConfig, Unit } from './types';

const cfg = meta.score as unknown as ScoreConfig;
const crit = (key: string) => cfg.criteria.find((c) => c.key === key)!;

const unit = (p: Partial<Unit>): Unit => ({
  id: 'a',
  g: '84',
  nm: '가',
  dong: '동',
  b: 2000,
  n: 5,
  med: 50000,
  ppm: 600,
  c5: null,
  c10: null,
  dd: null,
  jr: null,
  c1: null,
  c2: null,
  c3: null,
  rn: null,
  r5: null,
  r10: null,
  j5: null,
  j10: null,
  amin: 84,
  amax: 84,
  lo: false,
  ld: '2026-11-01',
  lp: 50000,
  gu: '11110',
  guName: '종로구',
  ...p,
});

describe('백분위', () => {
  it('작은 값이 0, 큰 값이 100, 같은 값은 평균 순위', () => {
    expect(percentiles([3, 1, 2])).toEqual([100, 0, 50]);
    expect(percentiles([1, 1, 3])).toEqual([25, 25, 100]);
  });
  it('값이 없으면 null, 하나뿐이면 50', () => {
    expect(percentiles([null, 7, null])).toEqual([null, 50, null]);
  });
});

describe('설정', () => {
  it('저장값 중 쓸 수 있는 것만 얹는다', () => {
    const s = settingsFor(cfg, { chg: { w: 3, dir: 'high', p: 2 }, jg: { w: 9, p: 7 }, age: { dir: 'sideways' as never } });
    expect(s.chg).toEqual({ w: 3, dir: 'high', p: 2 });
    expect(s.jg).toEqual({ w: crit('jg').weight, dir: crit('jg').dir, p: crit('jg').period });
    expect(s.age.dir).toBe(crit('age').dir);
    expect(changedCount(cfg, s)).toBe(1);
  });
});

describe('기준값', () => {
  const s = settingsFor(cfg);
  it('연식은 경과 연수', () => {
    expect(critValue(unit({ b: 2010 }), crit('age'), s.age, 2026)).toBe(16);
  });
  it('상승률은 고른 기간', () => {
    const u = unit({ c1: 0.1, c2: 0.2, c3: 0.3 });
    expect(critValue(u, crit('chg'), { ...s.chg, p: 2 }, 2026)).toBe(0.2);
  });
  it('전세가율 변화는 현재 − 과거 평균, 구 대비 수준 변화는 현재 ÷ 과거 평균 − 1', () => {
    const u = unit({ jr: 0.6, j5: 0.5, j10: 0.4, rn: 1.2, r5: 1.0, r10: 0.8 });
    expect(critValue(u, crit('jg'), { ...s.jg, p: 5 }, 2026)).toBeCloseTo(0.1);
    expect(critValue(u, crit('jg'), { ...s.jg, p: 10 }, 2026)).toBeCloseTo(0.2);
    expect(critValue(u, crit('rg'), { ...s.rg, p: 10 }, 2026)).toBeCloseTo(0.5);
    expect(critValue(unit({ jr: 0.6 }), crit('jg'), s.jg, 2026)).toBeNull();
  });
  it('세대수는 단지 정보와 이은 단지만 (0이나 없음은 값 없음)', () => {
    expect(critValue(unit({ hh: 4509 }), crit('hh'), s.hh, 2026)).toBe(4509);
    expect(critValue(unit({ hh: 0 }), crit('hh'), s.hh, 2026)).toBeNull();
    expect(critValue(unit({}), crit('hh'), s.hh, 2026)).toBeNull();
    expect(critText(crit('hh'), 4509)).toBe('4,509세대');
  });

  it('역까지 거리·언덕(높이 차 크기) (v0.9)', () => {
    const s = settingsFor(cfg);
    expect(critValue(unit({ sd: 473 }), crit('sd'), s.sd, 2026)).toBe(473);
    expect(critValue(unit({}), crit('sd'), s.sd, 2026)).toBeNull();
    expect(critValue(unit({ hd: -12.5 }), crit('hl'), s.hl, 2026)).toBe(12.5);
    expect(critValue(unit({ hd: 3 }), crit('hl'), s.hl, 2026)).toBe(3);
    expect(critText(crit('sd'), 1250)).toBe('직선 1,250m');
    expect(critText(crit('hl'), 12.5)).toBe('12.5m');
  });
});

describe('점수', () => {
  const only = (key: string, dir: 'high' | 'low', w = 2) => {
    const s = settingsFor(cfg);
    for (const k of Object.keys(s)) s[k] = { ...s[k], w: 0 };
    s[key] = { ...s[key], w, dir };
    return s;
  };
  const us = [unit({ id: 'a', n: 10 }), unit({ id: 'b', n: 5 }), unit({ id: 'c', n: 1 })];

  it('방향 high는 큰 값이 100점, low는 작은 값이 100점', () => {
    expect(scoreUnits(us, cfg, only('n', 'high'), 2026).map((x) => x.score)).toEqual([100, 50, 0]);
    expect(scoreUnits(us, cfg, only('n', 'low'), 2026).map((x) => x.score)).toEqual([0, 50, 100]);
  });
  it('값이 없는 기준은 50점', () => {
    const r = scoreUnits([unit({ jr: 0.5 }), unit({ jr: null }), unit({ jr: 0.7 })], cfg, only('jr', 'high'), 2026);
    expect(r.map((x) => x.score)).toEqual([0, cfg.missing_percentile, 100]);
    expect(r[1].parts[0].v).toBeNull();
  });
  it('가중평균', () => {
    const s = only('n', 'high', 3);
    s.age = { ...s.age, w: 1, dir: 'low' };
    const r = scoreUnits(
      [unit({ id: 'a', n: 10, b: 1990 }), unit({ id: 'b', n: 1, b: 2020 })],
      cfg,
      s,
      2026,
    );
    // a: 거래량 100 × 3 + 연식 0 × 1 → 75 / b: 0 × 3 + 100 × 1 → 25
    expect(r.map((x) => x.score)).toEqual([75, 25]);
  });
  it('고른 기준이 없으면 점수 없음', () => {
    const s = only('n', 'high', 0);
    expect(scoreUnits(us, cfg, s, 2026)[0].score).toBeNull();
  });
});

describe('검증 한 줄', () => {
  const bt: Backtest = {
    as_of: '2026-12-14',
    dates: [],
    signals: {
      c3: { name: '', desc: '', h1: { dates: 6, rho: -0.2, pos: 0, spread: -0.05, spos: 0, verdict: '낮을수록' } },
      jg: { name: '', desc: '', h1: { dates: 6, rho: 0.14, pos: 6, spread: 0.03, spos: 6, verdict: '높을수록' } },
      n: { name: '', desc: '', h1: { dates: 6, rho: 0.04, pos: 3, spread: 0.01, spos: 3, verdict: '일정하지 않음' } },
    },
  };
  const s = settingsFor(cfg);
  it('일정한 방향과 고른 방향 비교', () => {
    expect(backtestNote(crit('chg'), { ...s.chg, p: 3, dir: 'low' }, bt)).toContain('낮았던');
    expect(backtestNote(crit('chg'), { ...s.chg, p: 3, dir: 'high' }, bt)).toContain('반대');
    expect(backtestNote(crit('chg'), { ...s.chg, p: 1 }, bt)).toBeNull();
  });
  it('10년 평균은 5년 기준 결과임을 밝힌다', () => {
    expect(backtestNote(crit('jg'), { ...s.jg, p: 10 }, bt)).toContain('직전 5년 평균 기준');
    expect(backtestNote(crit('jg'), { ...s.jg, p: 5 }, bt)).not.toContain('기준 6');
  });
  it('일정하지 않음', () => {
    expect(backtestNote(crit('n'), s.n, bt)).toContain('일정하지 않음');
  });
});
