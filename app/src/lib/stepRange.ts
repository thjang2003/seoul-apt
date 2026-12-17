// 세대수·연식 범위 고르기 (v0.19, 2026-12-17 사용자 요청 "세대수, 연식도 레인지로 선택해서 필터").
// 정해 둔 눈금(stops) 사이를 손잡이 두 개로 고른다. 첫 눈금은 "아래 제한 없음", 마지막 눈금은 "위 제한 없음"이다.

/** 값 → 가장 가까운 눈금 번호 (null이면 끝: 아래쪽은 0, 위쪽은 마지막) */
export function stopIndex(stops: number[], v: number | null, side: 'lo' | 'hi'): number {
  if (v == null) return side === 'lo' ? 0 : stops.length - 1;
  let best = 0;
  for (let i = 1; i < stops.length; i++) if (Math.abs(stops[i] - v) < Math.abs(stops[best] - v)) best = i;
  return best;
}

/** 눈금 번호 둘 → [최소, 최대] (끝 눈금이면 그쪽 제한 없음) */
export function rangeOf(stops: number[], lo: number, hi: number): [number | null, number | null] {
  const n = stops.length - 1;
  return [lo <= 0 ? null : stops[lo], hi >= n ? null : stops[hi]];
}

/** 손잡이를 옮긴 뒤 두 손잡이가 겹치지 않게(최소 < 최대) 맞춘 번호 */
export function clampPair(which: 'lo' | 'hi', v: number, lo: number, hi: number, n: number): [number, number] {
  if (which === 'lo') return [Math.max(0, Math.min(v, hi - 1)), hi];
  return [lo, Math.min(n, Math.max(v, lo + 1))];
}

/** 눈금 사이 칸마다 값의 수: 칸 i는 [stops[i], stops[i+1]) (마지막 칸은 그 위 모두, 첫 칸은 그 아래 모두) */
export function binCounts(stops: number[], values: number[]): number[] {
  const out = new Array<number>(Math.max(0, stops.length - 1)).fill(0);
  if (!out.length) return out;
  for (const v of values) {
    if (!Number.isFinite(v)) continue;
    let i = 0;
    while (i < out.length - 1 && v >= stops[i + 1]) i++;
    out[i]++;
  }
  return out;
}

/** 범위 [lo, hi](null은 제한 없음)에 드는지 */
export const inRange = (v: number, lo: number | null, hi: number | null) => v >= (lo ?? -Infinity) && v <= (hi ?? Infinity);

/** 연식(데이터 기준 연도 − 준공연도) 범위 ↔ 준공연도 범위 */
export function yearsFromAges(year: number, ageMin: number | null, ageMax: number | null): { yearFrom: number | null; yearTo: number | null } {
  return { yearFrom: ageMax == null ? null : year - ageMax, yearTo: ageMin == null ? null : year - ageMin };
}

export function agesFromYears(year: number, yearFrom: number | null, yearTo: number | null): [number | null, number | null] {
  return [yearTo == null ? null : year - yearTo, yearFrom == null ? null : year - yearFrom];
}
