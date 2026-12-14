// 입력값을 브라우저에 기억한다. 저장소를 못 쓰는 환경(일부 미리보기 창)에서는 조용히 넘어간다.
import type { Filters, SortKey } from './recommend';

export interface Inputs extends Filters {
  gus: string[];
  /** 보유 현금(만원) */
  cash: number;
  /** 대출 가능 금액(만원) */
  loan: number;
  sort: SortKey;
}

/** 처음 열었을 때 보여 주는 예시 입력값 (화면에 "예시"라고 표시한다) */
export const SAMPLE: Inputs = {
  gus: ['11290', '11350', '11440'],
  cash: 30000,
  loan: 40000,
  groups: [],
  yearFrom: null,
  yearTo: null,
  sort: 'fit',
  hideLow: false,
};

const KEY = 'seoul-apt-budget:v1';
const SORTS: SortKey[] = ['fit', 'c5', 'c10', 'n', 'jr'];

const int = (v: unknown, max: number): number | null =>
  typeof v === 'number' && Number.isFinite(v) && v >= 0 ? Math.min(Math.round(v), max) : null;

const strs = (v: unknown, re: RegExp): string[] =>
  Array.isArray(v) ? [...new Set(v.filter((x): x is string => typeof x === 'string' && re.test(x)))] : [];

/** 저장된 값을 검사해 쓸 수 있는 값만 남긴다 */
export function sanitize(raw: unknown): Inputs | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  return {
    gus: strs(r.gus, /^\d{5}$/),
    cash: int(r.cash, 99_999_999) ?? 0,
    loan: int(r.loan, 99_999_999) ?? 0,
    groups: strs(r.groups, /^[0-9A-Za-z]{1,8}$/),
    yearFrom: int(r.yearFrom, 9999),
    yearTo: int(r.yearTo, 9999),
    sort: SORTS.includes(r.sort as SortKey) ? (r.sort as SortKey) : 'fit',
    hideLow: r.hideLow === true,
  };
}

export function loadInputs(): Inputs | null {
  try {
    const s = localStorage.getItem(KEY);
    return s ? sanitize(JSON.parse(s)) : null;
  } catch {
    return null;
  }
}

export function saveInputs(i: Inputs): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(i));
  } catch {
    // 저장소를 쓸 수 없으면 이번 방문에서만 기억한다
  }
}
