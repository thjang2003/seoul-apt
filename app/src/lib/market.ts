// 시장 흐름별 과거 기록 (v0.16~). 해마다(최근 12개월 창을 k년 앞으로 옮긴 창) 서울 같은 단지 기준 변화로 나눈
// 흐름(많이 오른 해·보통·약했던 해)과, 단위의 같은 구 가운데 대비 차이를 맞춰 본다.
// 상승기 탄력·약세기 방어력(목록 mu·mw)은 그 흐름의 해 차이의 평균이다(data_pipeline/market.py, docs/market.md).
// 금리·주가(meta.macro)가 있으면 서울 변화와 같은 해·1년 전 금리·주가 변화의 상관도 낸다. 모두 과거 기록이며 예측이 아니다.
import type { DetailUnit, MacroKey, MacroMeta, MarketMeta, Phase, RateSteps } from './types';

export interface YearRow {
  k: number;
  /** 창 끝 연도 (그해 12개월) */
  year: number;
  start: string;
  end: string;
  /** 서울 같은 단지 기준 변화 (앞 창 대비) */
  seoul: number | null;
  /** 서울 비교 단위 수 */
  units: number;
  phase: Phase | null;
  /** 이 단위의 변화 (두 창 모두 거래가 있어야) */
  ch: number | null;
  /** 같은 구 가운데 변화 */
  gch: number | null;
  /** 차이: 이 단위 − 구 가운데 (±clip에서 자른 값, 상승기 탄력·약세기 방어력 평균에 쓴다) */
  x: number | null;
  /** 차이를 잘랐는지 */
  clipped: boolean;
}

/** 해마다 한 줄 (k 오름차순 = 최근부터) */
export function marketRows(mk: MarketMeta, gu: string, mh?: DetailUnit['mh'] | null): YearRow[] {
  const gmap = new Map((mk.gu[gu] ?? []).map(([k, ch]) => [k, ch]));
  const umap = new Map((mh ?? []).map(([k, ch, x]) => [k, { ch, x }]));
  return mk.years.map(([k, start, end, seoul, units, phase]) => {
    const u = umap.get(k);
    const gch = gmap.get(k) ?? null;
    const ch = u?.ch ?? null;
    const x = u?.x ?? null;
    // 내보낼 때 소수 셋째 자리로 반올림하므로 그보다 크게 다를 때만 자른 값으로 본다
    const clipped = ch != null && gch != null && x != null && Math.abs(ch - gch - x) > 0.002;
    return { k, year: Number(end.slice(0, 4)), start, end, seoul, units, phase, ch, gch, x, clipped };
  });
}

export interface PhaseStat {
  /** 그 흐름의 해 중 차이가 있는 해 수 */
  n: number;
  /** 그중 같은 구 가운데보다 더 오른(차이 > 0) 해 수 */
  pos: number;
  /** 차이의 평균 (해 수가 min 미만이면 null) */
  mean: number | null;
}

export function phaseStat(rows: YearRow[], phase: Phase, min: number): PhaseStat {
  const xs = rows.filter((r) => r.phase === phase && r.x != null).map((r) => r.x as number);
  return {
    n: xs.length,
    pos: xs.filter((v) => v > 0).length,
    mean: xs.length >= min && xs.length > 0 ? xs.reduce((a, b) => a + b, 0) / xs.length : null,
  };
}

/** 서울 시장 흐름별 해 수 */
export function phaseCounts(mk: MarketMeta): Record<Phase, number> {
  const out: Record<Phase, number> = { up: 0, mid: 0, down: 0 };
  for (const r of mk.years) if (r[5]) out[r[5]]++;
  return out;
}

/** 피어슨 상관계수. 짝이 3개 미만이거나 한쪽이 모두 같으면 null */
export function pearson(xs: number[], ys: number[]): number | null {
  const n = Math.min(xs.length, ys.length);
  if (n < 3) return null;
  const mx = xs.slice(0, n).reduce((a, b) => a + b, 0) / n;
  const my = ys.slice(0, n).reduce((a, b) => a + b, 0) / n;
  let sxy = 0;
  let sxx = 0;
  let syy = 0;
  for (let i = 0; i < n; i++) {
    const dx = xs[i] - mx;
    const dy = ys[i] - my;
    sxy += dx * dy;
    sxx += dx * dx;
    syy += dy * dy;
  }
  return sxx > 0 && syy > 0 ? sxy / Math.sqrt(sxx * syy) : null;
}

export const MACRO_KEYS: MacroKey[] = ['kospi', 'base_rate', 'mortgage_rate', 'ktb3'];

export interface MacroRow {
  k: number;
  year: number;
  seoul: number | null;
  phase: Phase | null;
  /** 계열마다 [창 평균, 앞 창 대비 변화(코스피는 비율, 금리는 %p)] */
  v: Partial<Record<MacroKey, [number | null, number | null]>>;
}

/** 서울 시장 흐름 해마다 금리·주가를 붙인다 */
export function macroRows(mk: MarketMeta, mc: MacroMeta): MacroRow[] {
  const byK = new Map(mc.years.map((r) => [r.k, r]));
  return mk.years.map(([k, , end, seoul, , phase]) => {
    const r = byK.get(k);
    const v: MacroRow['v'] = {};
    if (r) for (const key of MACRO_KEYS) if (r[key]) v[key] = r[key];
    return { k, year: Number(end.slice(0, 4)), seoul, phase, v };
  });
}

export interface Corr {
  key: MacroKey;
  /** 같은 해 변화끼리 */
  same: number | null;
  sameN: number;
  /** 1년 전 금리·주가 변화와 그해 서울 변화 */
  lag: number | null;
  lagN: number;
}

/** 서울 같은 단지 기준 변화와 금리·주가 변화의 상관 (같은 해, 1년 전). 1년 전 값은 서울 해 범위 밖(가장 오래된 해의 앞 해)도 쓴다 */
export function macroCorr(rows: MacroRow[], mc: MacroMeta): Corr[] {
  const byK = new Map(mc.years.map((r) => [r.k, r]));
  return MACRO_KEYS.map((key) => {
    const s: [number, number][] = [];
    const l: [number, number][] = [];
    for (const r of rows) {
      if (r.seoul == null) continue;
      const c = r.v[key]?.[1];
      if (c != null) s.push([r.seoul, c]);
      // 1년 전 = 창 k+1의 변화
      const p = byK.get(r.k + 1)?.[key]?.[1];
      if (p != null) l.push([r.seoul, p]);
    }
    return {
      key,
      same: pearson(
        s.map((x) => x[0]),
        s.map((x) => x[1]),
      ),
      sameN: s.length,
      lag: pearson(
        l.map((x) => x[0]),
        l.map((x) => x[1]),
      ),
      lagN: l.length,
    };
  });
}

/** 기준금리 흐름: 앞 창 대비 평균 차이가 +step 이상 오름, −step 이하 내림, 그 사이 비슷함 (config/macro.yaml dims.base_rate.step) */
export function rateDir(ch: number | null | undefined, step: number): 'up' | 'flat' | 'down' | null {
  if (ch == null || !Number.isFinite(ch)) return null;
  if (ch >= step - 1e-9) return 'up';
  if (ch <= -step + 1e-9) return 'down';
  return 'flat';
}

/** 'YYYY-MM' → 차트 가로 위치 [시작, 끝]. 연 단위 차트는 해 k가 그해 가운데, 분기 단위는 분기 k(연×4+분기)가 그 분기 가운데 */
export function monthSpan(from: string, to: string, mode: 'y' | 'q'): [number, number] {
  const pos = (ym: string, edge: 0 | 1) => {
    const y = Number(ym.slice(0, 4));
    const m = Number(ym.slice(5, 7)) + edge; // 달 끝 = 다음 달 시작
    return mode === 'y' ? y + (m - 7) / 12 : y * 4 + (m - 2.5) / 3;
  };
  return [pos(from, 0), pos(to, 1)];
}

// ── 가격 추이 아래 기준금리 띠 차트 (v0.26~). 2026-12-17 사용자 선택: 같은 차트에 두 번째 축으로 겹치지 않고, 같은 시간축의 얇은 띠로 따로 그린다.

/** 띠 차트 구간 [시작, 끝, 값] (monthSpan과 같은 가로 단위). 한 값이 바뀐 달 첫날부터 다음에 바뀐 달 첫날까지, 마지막 값은 마지막 달 끝까지 */
export function rateSegs(rs: RateSteps, mode: 'y' | 'q'): [number, number, number][] {
  const out: [number, number, number][] = [];
  rs.steps.forEach(([ym, v], i) => {
    const next = rs.steps[i + 1]?.[0];
    const a = monthSpan(ym, ym, mode)[0];
    const b = next ? monthSpan(next, next, mode)[0] : monthSpan(rs.last, rs.last, mode)[1];
    if (b > a) out.push([a, b, v]);
  });
  return out;
}

/** 'YYYY-MM' 달의 기준금리 (자료 밖이면 null) */
export function rateOn(rs: RateSteps, ym: string): number | null {
  const first = rs.steps[0]?.[0];
  if (!first || ym < first || ym > rs.last) return null;
  let v: number | null = null;
  for (const [s, x] of rs.steps) {
    if (s > ym) break;
    v = x;
  }
  return v;
}

/** 기간 k의 첫 달·마지막 달 (연 단위는 해, 분기 단위는 k = 연×4 + 분기(0~3)) */
export function periodMonths(k: number, mode: 'y' | 'q'): [string, string] {
  if (mode === 'y') return [`${k}-01`, `${k}-12`];
  const y = Math.floor(k / 4);
  const q = k - y * 4;
  const mm = (m: number) => String(m).padStart(2, '0');
  return [`${y}-${mm(q * 3 + 1)}`, `${y}-${mm(q * 3 + 3)}`];
}

/** 'YYYY-MM' 앞 달 */
const prevMonth = (ym: string) => {
  const y = Number(ym.slice(0, 4));
  const m = Number(ym.slice(5, 7));
  return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`;
};

/**
 * 기간 k의 기준금리 [기간이 시작할 때 값, 기간 마지막 달 값]. 월별 자료는 달마다 한 값이라, 기간 첫 달에 바뀐 것도 보이도록 시작 값은 앞 달 값으로 본다.
 * 기간이 자료 앞뒤로 걸치면 자료가 있는 달까지만 보고, 기간 전체가 자료 밖이면 null
 */
export function ratePeriod(rs: RateSteps, k: number, mode: 'y' | 'q'): [number, number] | null {
  const first = rs.steps[0]?.[0];
  if (!first) return null;
  const [a, b] = periodMonths(k, mode);
  if (b < first || a > rs.last) return null;
  const before = prevMonth(a);
  const va = before >= first ? rateOn(rs, before) : rateOn(rs, a < first ? first : a);
  const vb = rateOn(rs, b > rs.last ? rs.last : b);
  return va == null || vb == null ? null : [va, vb];
}

/** 금리 표기 "3.25%" (소수 둘째 자리) */
export const ratePct = (v: number) => `${v.toFixed(2)}%`;

/** 기간 안 기준금리: 그대로면 "3.25%", 바뀌었으면 "2.50→3.25%" (기간 시작 → 마지막 달) */
export function rateSpanText(r: [number, number] | null): string | null {
  if (!r) return null;
  return Math.abs(r[0] - r[1]) < 1e-9 ? ratePct(r[1]) : `${r[0].toFixed(2)}→${ratePct(r[1])}`;
}
