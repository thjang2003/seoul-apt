// "조건에 맞는 단지" 고르기와 정렬. 매수 권유가 아니라 예산·가격대 조건에 맞는지만 따진다.
import { maxAffordable } from './costs';
import type { Part, Scored } from './score';
import type { Costs, Unit } from './types';

export type SortKey = 'score' | 'fit' | 'c5' | 'c10' | 'n' | 'jr' | 'hh';

/** 찾기 방식: 가격대로 찾기(price) / 내 조건으로 찾기(budget, 현금 + 대출 → 최대 가격) */
export type Mode = 'price' | 'budget';

export interface Filters {
  /** 비어 있으면 모든 면적 그룹 */
  groups: string[];
  yearFrom: number | null;
  yearTo: number | null;
  /** 표본 적음(최근 12개월 거래 3건 미만) 숨기기 */
  hideLow: boolean;
}

/** 예산과 면적 구분별 매수 가능 최대 가격 (전용 85㎡ 초과는 농어촌특별세가 붙어 조금 낮다) */
export interface Afford {
  budget: number;
  small: number | null;
  large: number | null;
}

export interface Match {
  u: Unit;
  /** 이 단위에 적용한 최대 가격 (내 조건: 매수 가능 최대 가격, 가격대: 입력한 최대 가격, 없으면 null) */
  max: number | null;
  /** 중위가 ÷ 최대 가격 (1에 가까울수록 최대 가격에 가깝다) */
  fit: number | null;
  /** 내 기준 점수 0~100 (후보 안의 상대 순위, 고른 기준이 없으면 null) */
  score: number | null;
  parts: Part[];
}

export function affordability(budget: number, costs: Costs): Afford {
  const lim = costs.acquisition_tax.rural_special_area_over;
  return {
    budget,
    small: maxAffordable(budget, lim, costs),
    large: maxAffordable(budget, lim + 1, costs),
  };
}

/** 최근 12개월 거래 중 가장 넓은 전용면적이 85㎡를 넘으면 85㎡ 초과로 본다(보수적으로) */
export const isLarge = (u: Pick<Unit, 'amax'>, costs: Costs) => u.amax > costs.acquisition_tax.rural_special_area_over;

export const maxFor = (u: Pick<Unit, 'amax'>, a: Afford, costs: Costs) => (isLarge(u, costs) ? a.large : a.small);

export function filterUnits(units: Unit[], f: Filters): Unit[] {
  const gs = new Set(f.groups);
  return units.filter(
    (u) =>
      (gs.size === 0 || gs.has(u.g)) &&
      (f.yearFrom == null || (u.b != null && u.b >= f.yearFrom)) &&
      (f.yearTo == null || (u.b != null && u.b <= f.yearTo)) &&
      !(f.hideLow && u.lo),
  );
}

/** 최근 12개월 중위가가 매수 가능 가격 이하인 단위 */
export function matchUnits(units: Unit[], a: Afford, costs: Costs): Match[] {
  const out: Match[] = [];
  for (const u of units) {
    const max = maxFor(u, a, costs);
    if (max != null && max > 0 && u.med <= max) out.push({ u, max, fit: u.med / max, score: null, parts: [] });
  }
  return out;
}

/** 최근 12개월 중위가가 입력한 가격대(최소~최대, 둘 다 포함) 안인 단위. 비운 쪽은 제한 없음 */
export function matchRange(units: Unit[], min: number | null, max: number | null): Match[] {
  const lo = min ?? 0;
  const hi = max ?? Infinity;
  if (lo > hi) return [];
  const out: Match[] = [];
  for (const u of units) {
    if (u.med >= lo && u.med <= hi) out.push({ u, max, fit: max ? u.med / max : null, score: null, parts: [] });
  }
  return out;
}

/** 점수 붙이기 (scoreUnits 결과는 ms와 같은 순서) */
export const withScores = (ms: Match[], sc: Scored[]): Match[] => ms.map((m, i) => ({ ...m, score: sc[i].score, parts: sc[i].parts }));

const KEYS: Record<SortKey, (m: Match) => number | null> = {
  score: (m) => m.score,
  // 가격대로 찾기에서 최대 가격을 비우면 fit이 없으니 중위가로 (한 후보 묶음 안에서는 둘이 섞이지 않는다)
  fit: (m) => m.fit ?? m.u.med,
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
