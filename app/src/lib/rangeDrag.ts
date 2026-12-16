// 가격대로 찾기 눈금자에서 끌어서 가격대 고르기 (v0.12, 2026-12-16 사용자 요청)
// 값은 모두 만원. 화면 좌표(px)와 가격 사이 변환, 끌기 방식 고르기, 끈 뒤 가격대 계산을 맡는다.
import { niceStep } from './scale';

/** [최소, 최대] — null은 그쪽 제한 없음 */
export type PriceRange = [number | null, number | null];
/** lo·hi: 손잡이 끌기, move: 띠 통째로 옮기기, new: 빈 곳에서 새로 긋기 */
export type DragMode = 'lo' | 'hi' | 'move' | 'new';

function quantile(sorted: number[], q: number): number {
  if (!sorted.length) return 0;
  const i = Math.min(sorted.length - 1, Math.max(0, Math.round(q * (sorted.length - 1))));
  return sorted[i];
}

/** 기준값 b를 덮는 눈금자: 끝값 D(눈금 간격의 배수)와 눈금 간격 */
function fit(b: number, count: number): { D: number; tick: number } {
  const tick = niceStep(b, count);
  return { D: Math.ceil(b / tick) * tick, tick };
}

/**
 * 가격대로 찾기 눈금자의 끝값과 눈금 간격. 고른 지역 단지 가격 분포(상위 3%를 뺀 범위)에 맞추고,
 * 입력한 가격대가 눈금자를 넘을 때만 가격대에 맞춰 넓힌다. 끌어서 고른 가격대는 늘 눈금자 안이라
 * 손을 떼도 축이 움직이지 않는다. 단지가 없으면(불러오는 중) 전처럼 가격대를 기준으로 한다.
 */
export function rangeDomain(prices: number[], range: PriceRange, count: number): { D: number; tick: number } {
  const [lo, hi] = range;
  if (!prices.length) return fit(Math.max(hi ?? (lo != null ? lo * 1.5 : 100000), 10000) * 1.6, count);
  const s = [...prices].sort((a, b) => a - b);
  const d = fit(Math.max(quantile(s, 0.97) * 1.05, 10000), count);
  if ((hi ?? 0) < d.D && (lo ?? 0) < d.D) return d;
  return fit(Math.max(d.D, (hi ?? 0) * 1.15, (lo ?? 0) * 1.3), count);
}

/** 끌 때 값이 붙는 간격(만원): 눈금자 전체를 약 100칸으로 나눈 보기 좋은 값 (40억이면 5천만, 10억이면 1천만) */
export function snapStep(D: number): number {
  return Math.max(1000, niceStep(D, 100));
}

/** 화면 위치 → 가격 (간격에 맞춰 반올림, 0~D 안) */
export function valueAt(px: number, w: number, D: number, step: number): number {
  if (!(w > 0)) return 0;
  const v = Math.round(((px / w) * D) / step) * step;
  return Math.min(D, Math.max(0, v));
}

/** 누른 곳에 따라 끌기 방식: 손잡이 가까이(tol px 안)면 그 손잡이, 띠 안이면 옮기기, 나머지는 새로 긋기 */
export function pickMode(px: number, loPx: number, hiPx: number, hasBand: boolean, tol: number): DragMode {
  if (hasBand) {
    const dl = Math.abs(px - loPx);
    const dh = Math.abs(px - hiPx);
    if (Math.min(dl, dh) <= tol) {
      if (px < loPx) return 'lo';
      if (px > hiPx) return 'hi';
      return dl < dh ? 'lo' : dh < dl ? 'hi' : px <= (loPx + hiPx) / 2 ? 'lo' : 'hi';
    }
    if (px > loPx && px < hiPx) return 'move';
  }
  return 'new';
}

export interface DragStart {
  mode: DragMode;
  lo: number; // 시작할 때 최소(제한 없음은 0)
  hi: number; // 시작할 때 최대(제한 없음은 D)
  anchor: number; // 누른 곳의 가격
}

/** 끄는 중인 가격 v에서의 [최소, 최대] (숫자, 0~D) */
export function dragTo(s: DragStart, v: number, D: number, step: number): [number, number] {
  switch (s.mode) {
    case 'lo':
      return [Math.max(0, Math.min(v, s.hi - step)), s.hi];
    case 'hi':
      return [s.lo, Math.min(D, Math.max(v, s.lo + step))];
    case 'move': {
      const width = s.hi - s.lo;
      const lo = Math.min(Math.max(0, s.lo + (v - s.anchor)), D - width);
      return [lo, lo + width];
    }
    case 'new':
      return v >= s.anchor ? [s.anchor, v] : [v, s.anchor];
  }
}

/** 눌렀다 바로 뗐을 때: 띠가 있으면 가까운 끝을 그 가격으로 옮긴다 */
export function clickTo(lo: number, hi: number, v: number, step: number, D: number): [number, number] {
  if (Math.abs(v - lo) <= Math.abs(v - hi)) return [Math.max(0, Math.min(v, hi - step)), hi];
  return [lo, Math.min(D, Math.max(v, lo + step))];
}

/** 숫자 [최소, 최대] → 가격대 (0이면 최소 제한 없음, D 이상이면 최대 제한 없음) */
export function toRange(lo: number, hi: number, D: number): PriceRange {
  return [lo <= 0 ? null : lo, hi >= D ? null : hi];
}

/** 키보드로 손잡이 옮기기: 화살표 한 칸, PageUp/PageDown 열 칸, Home/End 끝까지. 다룬 키가 아니면 null */
export function keyTo(
  key: string,
  which: 'lo' | 'hi',
  lo: number,
  hi: number,
  step: number,
  D: number,
): [number, number] | null {
  const d =
    key === 'ArrowRight' || key === 'ArrowUp' ? step
    : key === 'ArrowLeft' || key === 'ArrowDown' ? -step
    : key === 'PageUp' ? step * 10
    : key === 'PageDown' ? -step * 10
    : key === 'Home' ? -Infinity
    : key === 'End' ? Infinity
    : null;
  if (d == null) return null;
  if (which === 'lo') return [Math.max(0, Math.min(lo + d, hi - step)), hi];
  return [lo, Math.min(D, Math.max(hi + d, lo + step))];
}

/** 숫자 [최소, 최대]를 간격에 맞춰 반올림한 가격대 (움직이는 동안 글자로 보여 줄 값) */
export function snapRange(lo: number, hi: number, step: number, D: number): PriceRange {
  return toRange(Math.round(lo / step) * step, Math.round(hi / step) * step, D);
}

/** 0~1 진행도 → 처음엔 빠르고 끝에서 천천히 멈추는 곡선 (띠가 미끄러져 자리 잡는 느낌) */
export function easeOut(k: number): number {
  const t = Math.min(1, Math.max(0, k));
  return 1 - (1 - t) ** 3;
}
