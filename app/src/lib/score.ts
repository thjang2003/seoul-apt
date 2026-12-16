// 내 기준 점수: 지금 목록에 든 후보 안에서 기준별 백분위(0~100)를 가중치로 평균한다.
// 후보 안의 상대 순위일 뿐 미래 가격을 예측하지 않는다. 기준·기본값은 meta.score (= config/score.yaml).
import { MINUS } from './format';
import type { Backtest, Criterion, Dir, ScoreConfig, Unit } from './types';

export interface CritSetting {
  /** 가중치 0 안 봄 / 1 조금 / 2 보통 / 3 중요 */
  w: number;
  dir: Dir;
  /** 기간 (상승률 1·2·3년, 과거 평균 5·10년) */
  p?: number;
}
export type CritSettings = Record<string, CritSetting>;
export type SavedSettings = Record<string, Partial<CritSetting>>;

export const MAX_W = 3;

/** 설정 파일의 기본값 위에 사용자가 바꾼 값(쓸 수 있는 것만)을 얹는다 */
export function settingsFor(cfg: ScoreConfig, saved?: SavedSettings): CritSettings {
  const out: CritSettings = {};
  for (const c of cfg.criteria) {
    const s = saved?.[c.key];
    const w = s?.w != null && Number.isInteger(s.w) && s.w >= 0 && s.w <= MAX_W ? s.w : c.weight;
    const dir: Dir = s?.dir === 'high' || s?.dir === 'low' ? s.dir : c.dir;
    if (c.periods?.length) {
      const p = s?.p != null && c.periods.includes(s.p) ? s.p : (c.period ?? c.periods[0]);
      out[c.key] = { w, dir, p };
    } else out[c.key] = { w, dir };
  }
  return out;
}

/** 기본값과 다른 기준 수 */
export function changedCount(cfg: ScoreConfig, set: CritSettings): number {
  return cfg.criteria.filter((c) => {
    const s = set[c.key];
    return s && (s.w !== c.weight || s.dir !== c.dir || (c.periods != null && s.p !== (c.period ?? c.periods[0])));
  }).length;
}

const fin = (v: number | null | undefined): number | null => (v != null && Number.isFinite(v) ? v : null);

/** 기준값. 연식은 경과 연수(기준일 연도 − 준공연도), 변화는 현재 ÷ 과거 평균 − 1 또는 현재 − 과거 평균, 세대수는 임대 포함,
 *  역까지 거리는 직선 m, 언덕은 역과 높이 차의 크기(m) */
export function critValue(u: Unit, c: Criterion, s: CritSetting, year: number): number | null {
  switch (c.key) {
    case 'age':
      return u.b != null ? year - u.b : null;
    case 'n':
      return u.n;
    case 'chg':
      return fin(s.p === 1 ? u.c1 : s.p === 2 ? u.c2 : u.c3);
    case 'dd':
      return fin(u.dd);
    case 'jr':
      return fin(u.jr);
    case 'jg': {
      const avg = s.p === 10 ? u.j10 : u.j5;
      return u.jr != null && avg != null ? u.jr - avg : null;
    }
    case 'rg': {
      const avg = s.p === 10 ? u.r10 : u.r5;
      return u.rn != null && avg != null && avg > 0 ? u.rn / avg - 1 : null;
    }
    case 'hh':
      return u.hh != null && u.hh > 0 ? u.hh : null;
    case 'sd':
      return fin(u.sd);
    case 'hl':
      // 오르막이든 내리막이든 높이 차의 크기로 본다
      return u.hd != null && Number.isFinite(u.hd) ? Math.abs(u.hd) : null;
    case 'el':
      return fin(u.el);
    case 'ac':
      return fin(u.ac);
    case 'cm':
      return fin(u.cm);
    default:
      return null;
  }
}

/** 값 → 백분위(0~100, 작은 값이 0). 같은 값은 평균 순위, 값이 하나뿐이면 50, 값이 없으면 null */
export function percentiles(vals: (number | null)[]): (number | null)[] {
  const idx: [number, number][] = [];
  vals.forEach((v, i) => {
    if (v != null && Number.isFinite(v)) idx.push([v, i]);
  });
  idx.sort((a, b) => a[0] - b[0]);
  const out: (number | null)[] = vals.map(() => null);
  const n = idx.length;
  for (let i = 0; i < n; ) {
    let j = i;
    while (j + 1 < n && idx[j + 1][0] === idx[i][0]) j++;
    const pc = n > 1 ? ((i + j) / 2 / (n - 1)) * 100 : 50;
    for (let k = i; k <= j; k++) out[idx[k][1]] = pc;
    i = j + 1;
  }
  return out;
}

export interface Part {
  key: string;
  /** 기준값 (없으면 null) */
  v: number | null;
  /** 기준 점수 0~100 (값이 없으면 missing_percentile) */
  s: number;
  w: number;
}

export interface Scored {
  /** 가중평균 점수 0~100. 고른 기준이 없으면 null */
  score: number | null;
  parts: Part[];
}

export function scoreUnits(units: Unit[], cfg: ScoreConfig, set: CritSettings, year: number): Scored[] {
  const active = cfg.criteria.filter((c) => (set[c.key]?.w ?? 0) > 0);
  const cols = active.map((c) => {
    const s = set[c.key];
    const v = units.map((u) => critValue(u, c, s, year));
    return { c, s, v, p: percentiles(v) };
  });
  const wsum = cols.reduce((a, x) => a + x.s.w, 0);
  return units.map((_, i) => {
    const parts = cols.map(({ c, s, v, p }) => {
      const pc = p[i];
      return { key: c.key, v: v[i], s: pc == null ? cfg.missing_percentile : s.dir === 'low' ? 100 - pc : pc, w: s.w };
    });
    return { score: wsum > 0 ? parts.reduce((a, x) => a + x.s * x.w, 0) / wsum : null, parts };
  });
}

/** 기준 이름 (기간이 있으면 붙인다) */
export function critName(c: Criterion, s: CritSetting): string {
  if (c.key === 'chg') return `${s.p}년 ${c.name}`;
  if (c.periods && s.p != null) return `${c.name} (직전 ${s.p}년 평균 대비)`;
  return c.name;
}

const sign = (v: number) => (v < 0 ? MINUS : '+');

/** 기준값 표기 */
export function critText(c: Criterion, v: number | null): string {
  if (v == null || !Number.isFinite(v)) return '자료 없음';
  switch (c.key) {
    case 'age':
      return `${v}년 지남`;
    case 'n':
      return `${v}건`;
    case 'hh':
      return `${v.toLocaleString('ko-KR')}세대`;
    case 'sd':
      return `직선 ${Math.round(v).toLocaleString('ko-KR')}m`;
    case 'hl':
      return `${v.toFixed(1)}m`;
    case 'el':
      return `직선 ${Math.round(v).toLocaleString('ko-KR')}m`;
    case 'ac':
      return `${Math.round(v).toLocaleString('ko-KR')}곳`;
    case 'cm':
      return `${v.toFixed(2)} / 3.5`;
    case 'jr':
      return `${Math.round(v * 100)}%`;
    case 'jg':
      return `${sign(v)}${Math.abs(v * 100).toFixed(1)}%p`;
    default:
      return `${sign(v)}${Math.abs(v * 100).toFixed(1)}%`.replace(/^\+0\.0%$/, '0.0%');
  }
}

/** 과거 자료 검증 한 줄 (docs/backtest.md 요약). 검증하지 않은 기준이면 null */
export function backtestNote(c: Criterion, s: CritSetting, bt: Backtest | null | undefined): string | null {
  if (!bt) return null;
  const key = c.signal.replace('{p}', String(s.p ?? ''));
  const st = bt.signals[key]?.h1;
  if (!st) return null;
  // 과거 평균의 기간(5·10년)은 5년 기준으로만 검증했다 (10년 평균은 기준 시점 앞 자료가 모자람)
  const untested = !c.signal.includes('{p}') && c.periods != null && s.p != null && s.p !== (c.period ?? c.periods[0]);
  const pre = untested ? `직전 ${c.period}년 평균 기준 ` : '';
  const rho = `${st.rho < 0 ? MINUS : '+'}${Math.abs(st.rho).toFixed(2)}`;
  if (st.verdict === '높을수록' || st.verdict === '낮을수록') {
    const want: Dir = st.verdict === '높을수록' ? 'high' : 'low';
    const side = st.verdict === '높을수록' ? '높았던' : '낮았던';
    return (
      `과거 검증: ${pre}${st.dates}개 시점 모두 이 값이 ${side} 단지가 이듬해 같은 구 안에서 더 올랐음 (순위 상관 ${rho})` +
      (s.dir !== want ? ' · 지금 고른 방향과 반대' : '')
    );
  }
  return `과거 검증: ${pre}${st.dates}개 시점 중 높았던 단지가 더 오른 때 ${st.pos}번, 방향이 일정하지 않음`;
}
