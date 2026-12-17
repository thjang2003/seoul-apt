// 내 기준 점수 (v0.15~ 묶음 구조): 기준마다 0~100점을 매겨 가중치로 평균하되, 가격 판단 묶음과 내 조건(교통·학군·단지) 묶음을
// 따로 평균한 뒤 가격 판단 비중으로 섞는다. 기준 점수는 두 방법 중 하나로 매긴다.
//   - 후보 안 순위(기본): 지금 후보 안에서 기준값의 백분위. 방향(높을수록/낮을수록)은 사용자가 고른다
//   - 과거 검증 반영: 기준값이 든 구간이 과거 이듬해 같은 구 가운데보다 얼마나 더(덜) 올랐는지(backtest.json buckets의 used)
// 상대 비교일 뿐 미래 가격을 예측하지 않는다. 기준·기본값은 meta.score (= config/score.yaml).
import { MINUS } from './format';
import type { Backtest, BucketResult, Criterion, Dir, ScoreConfig, Unit } from './types';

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

/** 점수 매기는 방법: 후보 안 순위 / 과거 검증 반영 */
export type ScoreMode = 'rank' | 'evidence';

export interface ScoreOpts {
  /** 가격 판단 비중 0~1 (나머지는 내 조건) */
  bal: number;
  mode: ScoreMode;
  /** 과거 검증 반영에 쓰는 구간별 결과 */
  bt?: Backtest | null;
}

export const PRICE_GROUP = 'price';

/** 기준 묶음 (설정에 없으면 가격 판단이 아닌 쪽으로 본다) */
export const groupOf = (c: Criterion): string => c.group ?? 'other';

/** 저장된 비중이 설정의 선택지 중 하나면 그 값, 아니면 기본값 */
export function balanceOf(cfg: ScoreConfig, saved?: number | null): number {
  const b = cfg.balance;
  if (!b) return 0.5;
  return saved != null && b.options.some(([v]) => Math.abs(v - saved) < 1e-9) ? saved : b.default;
}

/** 내 조건 빠른 설정 중 지금 가중치와 똑같은 것 (없으면 null) */
export function activePreset(cfg: ScoreConfig, set: CritSettings): string | null {
  for (const p of cfg.presets ?? []) {
    const keys = Object.keys(p.weights).filter((k) => set[k] != null);
    if (keys.length && keys.every((k) => set[k].w === p.weights[k])) return p.key;
  }
  return null;
}

/** 빠른 설정을 적용한 저장값: 교통·학군·단지 기준의 가중치만 바꾸고 방향·기간은 그대로 둔다 */
export function applyPreset(cfg: ScoreConfig, saved: SavedSettings, key: string): SavedSettings {
  const p = cfg.presets?.find((x) => x.key === key);
  if (!p) return saved;
  const out: SavedSettings = { ...saved };
  for (const [k, w] of Object.entries(p.weights)) {
    if (!cfg.criteria.some((c) => c.key === k)) continue;
    out[k] = { ...out[k], w };
  }
  return out;
}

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
 *  역까지 거리는 직선 m, 언덕은 역과 높이 차의 크기(m), 상승기 탄력·약세기 방어력은 그 해들에 같은 구 가운데보다 더 오른 정도의 평균 */
export function critValue(u: Unit, c: Criterion, s: CritSetting, year: number): number | null {
  switch (c.key) {
    case 'vr':
      return fin(u.vr);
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
    case 'mu':
      return fin(u.mu);
    case 'mw':
      return fin(u.mw);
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
  /** 과거 검증 반영: 기준값이 든 구간 번호 (구간 결과가 없으면 null) */
  b?: number | null;
  /** 후보 안 순위에서 판단 보류로 가운데 점수를 준 값 (Criterion.hold) */
  hold?: boolean;
}

export interface Scored {
  /** 점수 0~100 = 비중 × 가격 판단 + (1 − 비중) × 내 조건. 고른 기준이 없으면 null */
  score: number | null;
  /** 가격 판단 묶음·내 조건 묶음 점수 (그 묶음에 고른 기준이 없으면 null) */
  price: number | null;
  cond: number | null;
  parts: Part[];
}

/** 과거 검증 반영 점수에서 쓰는 백테스트 신호 이름. 기간을 고르는 상승률은 고른 기간, 과거 평균 기준은 검증한 기간(기본 기간) */
export function signalOf(c: Criterion, s: CritSetting): string {
  return c.signal.replace('{p}', String(s.p ?? c.period ?? ''));
}

/** 과거 검증 반영에서 기준값을 구할 때의 설정: 과거 평균 기간은 검증한 기본 기간으로 고정 */
export function evidenceSetting(c: Criterion, s: CritSetting): CritSetting {
  return c.periods && !c.signal.includes('{p}') ? { ...s, p: c.period ?? c.periods[0] } : s;
}

const MISSING_LABEL = '자료 없음';

/** 기준값 → 구간 번호. 값이 없으면 '자료 없음' 구간(없으면 null). 구 안 5분위는 구별 20·40·60·80% 경계(cuts)로 */
export function bucketOf(v: number | null, br: BucketResult, cuts?: (number | null)[] | null): number | null {
  const miss = br.labels.indexOf(MISSING_LABEL);
  if (v == null || !Number.isFinite(v)) return miss >= 0 ? miss : null;
  if (br.kind === 'q5') {
    if (!cuts || cuts.length !== 4 || cuts.some((x) => x == null)) return null;
    return (cuts as number[]).filter((x) => v > x).length;
  }
  const edges = br.edges ?? [];
  let k = 0;
  for (let i = 0; i < edges.length; i++) {
    const e = edges[i];
    if (e == null || v >= e) k = i;
  }
  return k;
}

/** 구간 값(이듬해 같은 구 가운데 대비) → 0~100점: 50 + 50 × 값 ÷ scale */
export function evidencePoints(used: number | null | undefined, scale: number): number {
  if (used == null || !Number.isFinite(used) || !(scale > 0)) return 50;
  return 50 + 50 * Math.max(-1, Math.min(1, used / scale));
}

/** 기준 하나의 과거 검증 반영 점수와 구간 번호 */
export function evidencePart(
  u: Unit,
  c: Criterion,
  s: CritSetting,
  year: number,
  cfg: ScoreConfig,
  bt: Backtest | null | undefined,
): { v: number | null; s: number; b: number | null } {
  const es = evidenceSetting(c, s);
  const v = critValue(u, c, es, year);
  const br = bt?.buckets?.[signalOf(c, es)];
  if (!br) return { v, s: 50, b: null };
  const b = bucketOf(v, br, br.kind === 'q5' ? cfg.qcuts?.[signalOf(c, es)]?.[u.gu] : null);
  return { v, s: b == null ? 50 : evidencePoints(br.used[b], cfg.evidence?.scale ?? 0.03), b };
}

/** 판단 보류: 고른 방향 쪽으로 hold 경계를 넘은 값 (낮을수록이면 low 미만, 높을수록이면 high 이상) */
export function isHeld(c: Criterion, dir: Dir, v: number | null): boolean {
  if (!c.hold || v == null || !Number.isFinite(v)) return false;
  if (dir === 'low') return c.hold.low != null && v < c.hold.low;
  return c.hold.high != null && v >= c.hold.high;
}

const wavg = (ps: Part[]): number | null => {
  const ws = ps.reduce((a, x) => a + x.w, 0);
  return ws > 0 ? ps.reduce((a, x) => a + x.s * x.w, 0) / ws : null;
};

export function scoreUnits(units: Unit[], cfg: ScoreConfig, set: CritSettings, year: number, opts?: ScoreOpts): Scored[] {
  const mode = opts?.mode ?? 'rank';
  const bal = opts?.bal ?? balanceOf(cfg);
  const active = cfg.criteria.filter((c) => (set[c.key]?.w ?? 0) > 0);
  const cols = active.map((c) => {
    const s = set[c.key];
    if (mode === 'evidence') {
      const ev = units.map((u) => evidencePart(u, c, s, year, cfg, opts?.bt));
      return { c, s, ev, v: ev.map((x) => x.v), held: null, p: [] as (number | null)[] };
    }
    const v = units.map((u) => critValue(u, c, s, year));
    // 판단 보류 값은 순위에서 빼고(자료 없음처럼) 가운데 점수를 준다
    const held = v.map((x) => isHeld(c, s.dir, x));
    return { c, s, ev: null, v, held, p: percentiles(v.map((x, j) => (held[j] ? null : x))) };
  });
  return units.map((_, i) => {
    const parts: Part[] = cols.map(({ c, s, ev, v, p, held }) => {
      if (ev) return { key: c.key, v: ev[i].v, s: ev[i].s, w: s.w, b: ev[i].b };
      const pc = p[i];
      const part: Part = { key: c.key, v: v[i], s: pc == null ? cfg.missing_percentile : s.dir === 'low' ? 100 - pc : pc, w: s.w };
      if (held?.[i]) part.hold = true;
      return part;
    });
    const isPrice = cols.map(({ c }) => groupOf(c) === PRICE_GROUP);
    const price = wavg(parts.filter((_, j) => isPrice[j]));
    const cond = wavg(parts.filter((_, j) => !isPrice[j]));
    const score = price != null && cond != null ? bal * price + (1 - bal) * cond : (price ?? cond);
    return { score, price, cond, parts };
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
    case 'vr':
      return `예상 대비 ${Math.round(v * 100) === 0 ? '' : sign(v)}${Math.abs(Math.round(v * 100))}%`;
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
    case 'mu':
    case 'mw':
      // 그 해들에 같은 구 가운데보다 해마다 평균 몇 %p 더(덜) 올랐나
      return `구 가운데보다 ${sign(v)}${Math.abs(v * 100).toFixed(1)}%p`;
    default:
      return `${sign(v)}${Math.abs(v * 100).toFixed(1)}%`.replace(/^\+0\.0%$/, '0.0%');
  }
}

/** 과거 자료 검증 한 줄 (docs/backtest.md 요약). 검증하지 않은 기준이면 null.
 *  판정(v0.15~): 시점의 75% 이상이 같은 방향이고 순위 상관 평균이 ±0.05 이상이며, 두 정부 계열 각각에서도 같은 방향이 더 많을 때 */
export function backtestNote(c: Criterion, s: CritSetting, bt: Backtest | null | undefined): string | null {
  if (!bt) return null;
  const key = c.signal.replace('{p}', String(s.p ?? ''));
  const st = bt.signals[key]?.h1;
  if (!st) return null;
  // 과거 평균의 기간(5·10년)은 직전 5년 평균으로만 검증했다
  const untested = !c.signal.includes('{p}') && c.periods != null && s.p != null && s.p !== (c.period ?? c.periods[0]);
  const pre = untested ? `직전 ${c.period}년 평균 기준 ` : '';
  const rho = `${st.rho < 0 ? MINUS : '+'}${Math.abs(st.rho).toFixed(2)}`;
  if (st.verdict === '판단 보류') return `과거 검증: ${pre}비교할 수 있는 시점이 ${st.dates}개뿐이라 판단 보류`;
  if (st.verdict === '높을수록' || st.verdict === '낮을수록') {
    const want: Dir = st.verdict === '높을수록' ? 'high' : 'low';
    const side = st.verdict === '높을수록' ? '높았던' : '낮았던';
    const cnt = want === 'high' ? st.pos : st.dates - st.pos;
    const all = cnt === st.dates ? '모두' : `중 ${cnt}번`;
    const camps = st.camps && Object.keys(st.camps).length > 1 ? '두 정부 계열 모두 같은 방향, ' : '';
    return (
      `과거 검증: ${pre}${st.dates}개 시점 ${all} 이 값이 ${side} 단지가 이듬해 같은 구 안에서 더 올랐음 (${camps}순위 상관 평균 ${rho})` +
      (s.dir !== want ? ' · 지금 고른 방향과 반대' : '')
    );
  }
  return `과거 검증: ${pre}${st.dates}개 시점 중 높았던 단지가 더 오른 때 ${st.pos}번, 방향이 일정하지 않음`;
}
