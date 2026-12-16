import { describe, expect, it } from 'vitest';
import meta from '../../public/data/meta.json';
import {
  activePreset,
  applyPreset,
  backtestNote,
  balanceOf,
  bucketOf,
  changedCount,
  critText,
  critValue,
  evidencePoints,
  isHeld,
  percentiles,
  scoreUnits,
  settingsFor,
} from './score';
import type { Backtest, BucketResult, ScoreConfig, Unit } from './types';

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
  it('모든 시점이 아니면 몇 번인지, 정부 계열이 있으면 함께 적는다 (v0.15)', () => {
    const bt2: Backtest = {
      ...bt,
      signals: {
        c3: {
          name: '',
          desc: '',
          h1: { dates: 19, rho: -0.08, pos: 3, spread: -0.02, spos: 4, verdict: '낮을수록', camps: { 민주: [-0.1, 1, 7], 보수: [-0.07, 2, 12] } },
        },
        n: { name: '', desc: '', h1: { dates: 2, rho: 0.1, pos: 2, spread: 0.01, spos: 2, verdict: '판단 보류' } },
      },
    };
    const t = backtestNote(crit('chg'), { ...s.chg, p: 3, dir: 'low' }, bt2)!;
    expect(t).toContain('19개 시점 중 16번');
    expect(t).toContain('두 정부 계열 모두 같은 방향');
    expect(t).not.toContain('반대');
    expect(backtestNote(crit('n'), s.n, bt2)).toContain('판단 보류');
    expect(backtestNote(crit('chg'), { ...s.chg, p: 3, dir: 'low' }, bt)).toContain('6개 시점 모두');
  });
});

describe('묶음·비중 (v0.15)', () => {
  const only2 = (keys: string[], w = 2) => {
    const s = settingsFor(cfg);
    for (const k of Object.keys(s)) s[k] = { ...s[k], w: keys.includes(k) ? w : 0 };
    return s;
  };
  // a: 조건 대비 가격 낮음(가격 판단 100점), 거래 적음(내 조건 0점) / b: 반대
  const us = [unit({ id: 'a', vr: -0.2, n: 1 }), unit({ id: 'b', vr: 0.2, n: 9 })];
  it('가격 판단과 내 조건을 따로 평균한 뒤 비중으로 섞는다', () => {
    const s = only2(['vr', 'n']);
    s.n = { ...s.n, dir: 'high' };
    const r = scoreUnits(us, cfg, s, 2026, { bal: 0.7, mode: 'rank' });
    expect(r[0].price).toBe(100);
    expect(r[0].cond).toBe(0);
    expect(r[0].score).toBeCloseTo(70);
    expect(r[1].score).toBeCloseTo(30);
    expect(scoreUnits(us, cfg, s, 2026, { bal: 0.3, mode: 'rank' })[0].score).toBeCloseTo(30);
  });
  it('한 묶음만 고르면 그 묶음 점수가 점수', () => {
    const r = scoreUnits(us, cfg, only2(['vr']), 2026, { bal: 0.7, mode: 'rank' });
    expect(r[0].cond).toBeNull();
    expect(r[0].score).toBe(100);
  });
  it('비중은 설정의 선택지만 받는다', () => {
    expect(balanceOf(cfg, 0.7)).toBe(0.7);
    expect(balanceOf(cfg, 0.42)).toBe(cfg.balance!.default);
    expect(balanceOf(cfg, null)).toBe(cfg.balance!.default);
  });
  it('빠른 설정은 내 조건 가중치만 바꾸고 방향은 둔다', () => {
    const saved = applyPreset(cfg, { sd: { dir: 'high' }, vr: { w: 1 } }, 'commute');
    const s = settingsFor(cfg, saved);
    const p = cfg.presets!.find((x) => x.key === 'commute')!;
    for (const [k, w] of Object.entries(p.weights)) expect(s[k].w).toBe(w);
    expect(s.sd.dir).toBe('high');
    expect(s.vr.w).toBe(1);
    expect(activePreset(cfg, s)).toBe('commute');
    expect(activePreset(cfg, settingsFor(cfg))).toBe('even');
  });
});

describe('과거 검증 반영 (v0.15)', () => {
  const nb: BucketResult = {
    kind: 'edges',
    edges: [0, 3, 6],
    labels: ['3건 미만', '3~5건', '6건 이상'],
    n: [100, 100, 100],
    uni: [-0.01, 0, 0.01],
    upos: [1, 3, 5],
    udates: [6, 6, 6],
    joint: [-0.02, 0, 0.02],
    jpos: [0, 3, 6],
    used: [-0.015, 0, 0.06],
  };
  const c3: BucketResult = {
    kind: 'q5',
    labels: ['하위', '2', '3', '4', '상위', '자료 없음'],
    n: [1, 1, 1, 1, 1, 1],
    uni: [0, 0, 0, 0, 0, 0],
    upos: [0, 0, 0, 0, 0, 0],
    udates: [6, 6, 6, 6, 6, 6],
    joint: [0, 0, 0, 0, 0, 0],
    jpos: [0, 0, 0, 0, 0, 0],
    used: [0.012, 0, 0, 0, 0, 0.003],
  };
  const bt: Backtest = { as_of: '2026-12-14', dates: [], signals: {}, buckets: { n: nb, c3 } };
  const cfg2: ScoreConfig = { ...cfg, qcuts: { ...cfg.qcuts, c3: { '11110': [0.1, 0.2, 0.3, 0.4] } } };

  it('구간 번호: 아래 경계 포함, 범위 아래 값은 첫 구간, 값이 없으면 자료 없음 구간', () => {
    expect(bucketOf(0, nb)).toBe(0);
    expect(bucketOf(3, nb)).toBe(1);
    expect(bucketOf(99, nb)).toBe(2);
    expect(bucketOf(-5, nb)).toBe(0);
    expect(bucketOf(null, nb)).toBeNull();
    expect(bucketOf(null, c3, [0.1, 0.2, 0.3, 0.4])).toBe(5);
    expect(bucketOf(0.05, c3, [0.1, 0.2, 0.3, 0.4])).toBe(0);
    expect(bucketOf(0.25, c3, [0.1, 0.2, 0.3, 0.4])).toBe(2);
    expect(bucketOf(0.9, c3, [0.1, 0.2, 0.3, 0.4])).toBe(4);
    expect(bucketOf(0.25, c3, null)).toBeNull();
  });
  it('점수 = 50 + 50 × 값 ÷ 눈금, 0~100에서 자름', () => {
    expect(evidencePoints(0.015, 0.03)).toBe(75);
    expect(evidencePoints(-0.09, 0.03)).toBe(0);
    expect(evidencePoints(null, 0.03)).toBe(50);
  });
  it('구간 값으로 매기고 방향 설정은 쓰지 않는다', () => {
    const s = settingsFor(cfg2);
    for (const k of Object.keys(s)) s[k] = { ...s[k], w: 0 };
    s.n = { ...s.n, w: 2, dir: 'low' };
    s.chg = { ...s.chg, w: 2, p: 3 };
    const us = [unit({ id: 'a', n: 1, c3: 0.05 }), unit({ id: 'b', n: 7, c3: null })];
    const r = scoreUnits(us, cfg2, s, 2026, { bal: 0.5, mode: 'evidence', bt });
    const pa = r[0].parts.find((p) => p.key === 'n')!;
    const pb = r[1].parts.find((p) => p.key === 'n')!;
    expect(pa.b).toBe(0);
    expect(pa.s).toBeCloseTo(25);
    expect(pb.s).toBe(100);
    expect(r[0].parts.find((p) => p.key === 'chg')!.s).toBeCloseTo(70);
    expect(r[1].parts.find((p) => p.key === 'chg')!.s).toBeCloseTo(55);
  });
  it('구간 결과가 없으면 50점', () => {
    const s = settingsFor(cfg2);
    for (const k of Object.keys(s)) s[k] = { ...s[k], w: 0 };
    s.age = { ...s.age, w: 2 };
    const r = scoreUnits([unit({ b: 2020 })], cfg2, s, 2026, { bal: 0.5, mode: 'evidence', bt });
    expect(r[0].score).toBe(50);
    expect(r[0].parts[0].b).toBeNull();
  });
});

describe('조건 대비 가격 값 (v0.15)', () => {
  const s = settingsFor(cfg);
  it('목록 vr을 그대로 쓰고 표기는 예상 대비 정수 %', () => {
    expect(critValue(unit({ vr: -0.175 }), crit('vr'), s.vr, 2026)).toBe(-0.175);
    expect(critValue(unit({}), crit('vr'), s.vr, 2026)).toBeNull();
    expect(critText(crit('vr'), -0.176)).toBe('예상 대비 −18%');
    expect(critText(crit('vr'), 0.001)).toBe('예상 대비 0%');
  });
  it('판단 보류: 고른 방향 쪽으로 많이 벗어난 값은 순위에서 빼고 가운데 점수', () => {
    const vr = { ...crit('vr'), hold: { low: -0.2, high: 0.2 } };
    const c1: ScoreConfig = { ...cfg, criteria: [vr] };
    const set = settingsFor(c1);
    const us = [-0.35, -0.15, 0, 0.25].map((v, i) => unit({ id: String(i), vr: v }));
    const low = scoreUnits(us, c1, { vr: { ...set.vr, dir: 'low', w: 3 } }, 2026);
    // −35%는 보류(50), 나머지 셋 중 −15%가 1등(100), +25%가 꼴찌(0)
    expect(low.map((x) => x.score)).toEqual([50, 100, 50, 0]);
    expect(low.map((x) => !!x.parts[0].hold)).toEqual([true, false, false, false]);
    // 높을수록을 고르면 +25%가 보류, −35%가 꼴찌
    const high = scoreUnits(us, c1, { vr: { ...set.vr, dir: 'high', w: 3 } }, 2026);
    expect(high.map((x) => x.score)).toEqual([0, 50, 100, 50]);
    expect(high.map((x) => !!x.parts[0].hold)).toEqual([false, false, false, true]);
    // 경계값: 낮을수록에서 −20%는 보류하지 않는다(많이 낮음은 −20% 미만), 높을수록에서 +20%는 보류
    expect(isHeld(vr, 'low', -0.2)).toBe(false);
    expect(isHeld(vr, 'high', 0.2)).toBe(true);
    expect(isHeld(crit('age'), 'low', -1)).toBe(false);
  });
});
