// "조건에 맞는 단지" 고르기와 정렬. 매수 권유가 아니라 예산 조건에 맞는지만 따진다.
import { maxAffordable } from './costs';
import type { Costs, Unit } from './types';

export type SortKey = 'fit' | 'c5' | 'c10' | 'n' | 'jr';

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
  /** 이 단위에 적용한 매수 가능 최대 가격 */
  max: number;
  /** 중위가 ÷ 매수 가능 최대 가격 (1에 가까울수록 예산에 가깝다) */
  fit: number;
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
    if (max != null && max > 0 && u.med <= max) out.push({ u, max, fit: u.med / max });
  }
  return out;
}

const KEYS: Record<SortKey, (m: Match) => number | null> = {
  fit: (m) => m.fit,
  c5: (m) => m.u.c5,
  c10: (m) => m.u.c10,
  n: (m) => m.u.n,
  jr: (m) => m.u.jr,
};

const tie = (a: Match, b: Match) => b.fit - a.fit || b.u.n - a.u.n || a.u.nm.localeCompare(b.u.nm, 'ko');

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
