// "조건에 맞는 단지" 고르기와 정렬. 매수 권유가 아니라 예산·가격대 조건에 맞는지만 따진다.
import { maxAffordable, totalNeed } from './costs';
import { spanText } from './format';
import { agesFromYears } from './stepRange';
import { loanLimits, maxAffordableWithLoan, monthlyPayment, RATE_STEP, rateSteps, termYears, type Bind, type LoanInput, type LoanLimits } from './loan';
import type { Part, Scored } from './score';
import type { Costs, ListUnit, LoanConfig, Unit } from './types';

export type SortKey = 'score' | 'fit' | 'vr' | 'c5' | 'c10' | 'n' | 'jr' | 'hh';

/** 찾기 방식: 가격대로 찾기(price) / 내 조건으로 찾기(budget, 현금 + 대출 → 최대 가격) */
export type Mode = 'price' | 'budget';

export interface Filters {
  /** 비어 있으면 모든 면적 그룹 */
  groups: string[];
  /** 준공연도 범위 (화면에서는 연식으로 고른다, v0.19~) */
  yearFrom: number | null;
  yearTo: number | null;
  /** 세대수 범위 (v0.19~). 세대수를 모르는 단지는 hhUnknown일 때만 남긴다 */
  hhMin: number | null;
  hhMax: number | null;
  hhUnknown: boolean;
  /** 나홀로 아파트 빼기 (v0.19~): 1개 동이면서 주변에 아파트 단지가 없거나 상업지역. soloAll이면 1개 동 단지 모두 */
  hideSolo: boolean;
  soloAll: boolean;
  /** 표본 적음(최근 12개월 거래 3건 미만) 숨기기 */
  hideLow: boolean;
}

/** 나홀로 판정 비트 (목록 단위 so): 1개 동 / 직선 반경 안에 2개 동 이상 아파트 단지 없음 / 상업지역 */
export const SOLO_ONE = 1;
export const SOLO_ALONE = 2;
export const SOLO_COMM = 4;

/** 나홀로 아파트: 1개 동이면서 주변에 아파트 단지가 없거나 상업지역 (판정할 수 없으면 false) */
export const isSolo = (so: number | null | undefined): boolean => so != null && (so & SOLO_ONE) !== 0 && (so & (SOLO_ALONE | SOLO_COMM)) !== 0;

/** 세대수 범위를 정했는지 */
export const hhSet = (f: Pick<Filters, 'hhMin' | 'hhMax'>) => f.hhMin != null || f.hhMax != null;

/** 예산과 면적 구분별 매수 가능 최대 가격 (전용 85㎡ 초과는 농어촌특별세가 붙어 조금 낮다) */
export interface Afford {
  /** 현금 + 대출 (연소득으로 계산하면 85㎡ 이하 최대 가격에서의 대출 한도를 더한 값) */
  budget: number;
  small: number | null;
  large: number | null;
  /** 연소득으로 계산한 경우: 85㎡ 이하 최대 가격에서의 대출 한도 내역 */
  loan?: LoanLimits;
  /** 연소득으로 계산한 경우: 85㎡ 이하 최대 가격에 사는 데 필요한 대출(한도 이하) */
  need?: number;
}

export interface Match {
  u: Unit;
  /** 이 단위에 적용한 최대 가격 (내 조건: 매수 가능 최대 가격, 가격대: 입력한 최대 가격, 없으면 null) */
  max: number | null;
  /** 지금 기준 가격 ÷ 최대 가격 (1에 가까울수록 최대 가격에 가깝다) */
  fit: number | null;
  /** 내 기준 점수 0~100 (상대 비교, 고른 기준이 없으면 null) */
  score: number | null;
  /** 가격 판단 묶음·내 조건 묶음 점수 (v0.15~) */
  price?: number | null;
  cond?: number | null;
  parts: Part[];
}

/** 비교에 쓰는 가격: 지금 기준 가격(추정). 그 값이 없는 옛 자료면 최근 12개월 중위가 */
export const priceOf = (u: Pick<ListUnit, 'nw' | 'med'>): number => u.nw ?? u.med;

export function affordability(budget: number, costs: Costs): Afford {
  const lim = costs.acquisition_tax.rural_special_area_over;
  return {
    budget,
    small: maxAffordable(budget, lim, costs),
    large: maxAffordable(budget, lim + 1, costs),
  };
}

/** 연소득으로 대출 한도를 계산할 때: 대출 한도가 가격에 따라 달라지므로 가격마다 한도를 다시 구한다 */
export function affordabilityWithLoan(cash: number, inp: LoanInput, cfg: LoanConfig, costs: Costs): Afford {
  const lim = costs.acquisition_tax.rural_special_area_over;
  const small = maxAffordableWithLoan(cash, lim, inp, cfg, costs);
  const large = maxAffordableWithLoan(cash, lim + 1, inp, cfg, costs);
  if (small == null) return { budget: Math.max(0, cash), small, large };
  const loan = loanLimits(small, inp, cfg);
  const need = Math.min(loan.loan, Math.max(0, totalNeed(small, lim, costs) - Math.max(0, cash)));
  return { budget: Math.max(0, cash) + loan.loan, small, large, loan, need };
}

export interface RateCase {
  /** 금리(연 %) */
  rate: number;
  /** 지금 금리에서 바꾼 폭(%p) */
  d: number;
  /** 전용 85㎡ 이하 매수 가능 가격 */
  small: number | null;
  /** 그 가격의 대출 한도 */
  loan: number;
  /** 그 가격에 사는 데 필요한 대출 (한도 이하) */
  need: number;
  /** 필요한 대출의 월 상환액 (원리금균등) */
  monthly: number;
  /** 한도를 정한 기준 */
  bind: Bind | null;
}

/** 금리만 ±step%p 바꿔 본 매수 가능 가격·대출 한도·월 상환액 (같은 현금·연소득·만기·금리 유형, v0.16~).
 *  DSR 한도만 금리에 따라 달라지므로, LTV나 집값 구간 한도가 가장 작으면 한도는 그대로이고 월 상환액만 바뀐다 */
export function rateCases(cash: number, inp: LoanInput, cfg: LoanConfig, costs: Costs, step = RATE_STEP): RateCase[] {
  return rateSteps(inp.rate, step).map(({ rate, d }) => {
    const a = affordabilityWithLoan(cash, { ...inp, rate }, cfg, costs);
    const need = a.need ?? 0;
    return {
      rate,
      d,
      small: a.small,
      loan: a.loan?.loan ?? 0,
      need,
      monthly: monthlyPayment(need, rate, termYears(inp.years, cfg)),
      bind: a.loan?.bind ?? null,
    };
  });
}

/** 최근 12개월 거래 중 가장 넓은 전용면적이 85㎡를 넘으면 85㎡ 초과로 본다(보수적으로) */
export const isLarge = (u: Pick<Unit, 'amax'>, costs: Costs) => u.amax > costs.acquisition_tax.rural_special_area_over;

export const maxFor = (u: Pick<Unit, 'amax'>, a: Afford, costs: Costs) => (isLarge(u, costs) ? a.large : a.small);

/** 적용한 단지 조건을 짧은 글로 (목록 머리말, v0.19): ["연식 10년 이하", "300세대 이상", "나홀로 뺌"] */
export function conditionText(f: Filters, year: number): string[] {
  const out: string[] = [];
  if (f.yearFrom != null || f.yearTo != null) {
    const [a, b] = agesFromYears(year, f.yearFrom, f.yearTo).map((v) => (v == null ? null : Math.max(0, v)));
    out.push(`연식 ${spanText(a, b, '년')}`);
  }
  if (hhSet(f)) out.push(`${spanText(f.hhMin, f.hhMax, '세대')}${f.hhUnknown ? '(세대수 모름 포함)' : ''}`);
  if (f.hideSolo) out.push(f.soloAll ? '1개 동 단지 뺌' : '나홀로 아파트 뺌');
  return out;
}

/** 세대수 조건: 범위를 정하지 않았으면 모두, 정했으면 범위 안(세대수를 모르는 단지는 unknown일 때만) */
export function hhOk(hh: number | null | undefined, f: Pick<Filters, 'hhMin' | 'hhMax' | 'hhUnknown'>): boolean {
  if (!hhSet(f)) return true;
  if (hh == null || !(hh > 0)) return f.hhUnknown;
  return hh >= (f.hhMin ?? 0) && hh <= (f.hhMax ?? Infinity);
}

/** 나홀로 조건: 빼기를 켰을 때 나홀로(soloAll이면 1개 동 단지 모두)를 뺀다. 판정할 수 없는 단지는 남긴다 */
export function soloOk(so: number | null | undefined, f: Pick<Filters, 'hideSolo' | 'soloAll'>): boolean {
  if (!f.hideSolo || so == null) return true;
  return f.soloAll ? (so & SOLO_ONE) === 0 : !isSolo(so);
}

export function filterUnits(units: Unit[], f: Filters): Unit[] {
  const gs = new Set(f.groups);
  return units.filter(
    (u) =>
      (gs.size === 0 || gs.has(u.g)) &&
      (f.yearFrom == null || (u.b != null && u.b >= f.yearFrom)) &&
      (f.yearTo == null || (u.b != null && u.b <= f.yearTo)) &&
      hhOk(u.hh, f) &&
      soloOk(u.so, f) &&
      !(f.hideLow && u.lo),
  );
}

/** 지금 기준 가격이 매수 가능 가격 이하인 단위 */
export function matchUnits(units: Unit[], a: Afford, costs: Costs): Match[] {
  const out: Match[] = [];
  for (const u of units) {
    const max = maxFor(u, a, costs);
    const p = priceOf(u);
    if (max != null && max > 0 && p <= max) out.push({ u, max, fit: p / max, score: null, parts: [] });
  }
  return out;
}

/** 지금 기준 가격이 입력한 가격대(최소~최대, 둘 다 포함) 안인 단위. 비운 쪽은 제한 없음 */
export function matchRange(units: Unit[], min: number | null, max: number | null): Match[] {
  const lo = min ?? 0;
  const hi = max ?? Infinity;
  if (lo > hi) return [];
  const out: Match[] = [];
  for (const u of units) {
    const p = priceOf(u);
    if (p >= lo && p <= hi) out.push({ u, max, fit: max ? p / max : null, score: null, parts: [] });
  }
  return out;
}

/** 점수 붙이기 (scoreUnits 결과는 ms와 같은 순서) */
export const withScores = (ms: Match[], sc: Scored[]): Match[] =>
  ms.map((m, i) => ({ ...m, score: sc[i].score, price: sc[i].price, cond: sc[i].cond, parts: sc[i].parts }));

const KEYS: Record<SortKey, (m: Match) => number | null> = {
  score: (m) => m.score,
  // 가격대로 찾기에서 최대 가격을 비우면 fit이 없으니 지금 기준 가격으로 (한 후보 묶음 안에서는 둘이 섞이지 않는다)
  fit: (m) => m.fit ?? priceOf(m.u),
  // 조건 대비 가격이 낮은 순 (예상 가격보다 많이 낮은 단지가 앞)
  vr: (m) => (m.u.vr != null && Number.isFinite(m.u.vr) ? -m.u.vr : null),
  c5: (m) => m.u.c5,
  c10: (m) => m.u.c10,
  n: (m) => m.u.n,
  jr: (m) => m.u.jr,
  hh: (m) => (m.u.hh != null && m.u.hh > 0 ? m.u.hh : null),
};

const tie = (a: Match, b: Match) => (b.fit ?? 0) - (a.fit ?? 0) || b.u.n - a.u.n || a.u.nm.localeCompare(b.u.nm, 'ko');

/** 큰 값 먼저, 값이 없는 단위는 뒤로 */
export function sortMatches(ms: Match[], key: SortKey): Match[] {
  const k = KEYS[key];
  return ms.slice().sort((a, b) => {
    const x = k(a);
    const y = k(b);
    if (x == null && y == null) return tie(a, b);
    if (x == null) return 1;
    if (y == null) return -1;
    return y - x || tie(a, b);
  });
}
