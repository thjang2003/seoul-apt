// 화면 표기. 금액 입력값은 만원 단위.
import type { ListUnit } from './types';

const nf = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 0 });
export const MINUS = '−';

const ok = (v: number | null | undefined): v is number => v != null && Number.isFinite(v);

/** 정수 천 단위 쉼표 */
export const num = (v: number | null | undefined) => (ok(v) ? nf.format(Math.round(v)) : '—');

/** 만원 → "12억 5,000만원", "12억원", "9,500만원", "0원" */
export function won(man: number | null | undefined): string {
  if (!ok(man)) return '—';
  const v = Math.round(man);
  const sign = v < 0 ? MINUS : '';
  const a = Math.abs(v);
  const e = Math.floor(a / 10000);
  const r = a % 10000;
  if (a === 0) return '0원';
  if (e === 0) return `${sign}${nf.format(r)}만원`;
  return `${sign}${e}억${r ? ` ${nf.format(r)}만` : ''}원`;
}

/** 만원 → 짧은 표기 "9.85억", "12억", "9,500만" */
export function eok(man: number | null | undefined): string {
  if (!ok(man)) return '—';
  const sign = man < 0 ? MINUS : '';
  const a = Math.abs(man);
  if (Math.round(a) < 10000) return `${sign}${nf.format(Math.round(a))}만`;
  const s = (a / 10000).toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
  return `${sign}${s}억`;
}

/** 비율 → "+3.2%", "−12.0%", "0.0%" */
export function pct(r: number | null | undefined, digits = 1, signed = true): string {
  if (!ok(r)) return '—';
  const v = r * 100;
  const s = Math.abs(v).toFixed(digits);
  if (Number(s) === 0) return `${s}%`;
  return `${v < 0 ? MINUS : signed ? '+' : ''}${s}%`;
}

/** 분기 번호(연도 × 4 + 분기 − 1) → "2026년 4분기" */
export const qLabel = (qi: number) => `${Math.floor(qi / 4)}년 ${(qi % 4) + 1}분기`;

/** "2026-11-04" → "2026.11.04" */
export const dot = (d: string) => d.replace(/-/g, '.');

/** "2026-11-04" → "26.11.04" */
export const shortDate = (d: string) => d.slice(2).replace(/-/g, '.');

/** "2026-12-14" → "12월 14일" */
export const monthDay = (d: string) => `${Number(d.slice(5, 7))}월 ${Number(d.slice(8, 10))}일`;

/** 전용면적 범위 "84.93㎡", "59.9~84.97㎡" */
export function area(min: number, max: number): string {
  const f = (x: number) => x.toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
  return min === max ? `${f(min)}㎡` : `${f(min)}~${f(max)}㎡`;
}

/** 받은 바이트 → "412KB", "1.2MB" */
export const bytes = (b: number) => (b < 1048576 ? `${Math.max(1, Math.round(b / 1024))}KB` : `${(b / 1048576).toFixed(1)}MB`);

/**
 * 비교 단지 고르기 목록: "단지명 · 면적 그룹", 가나다순.
 * 이름·면적 그룹이 같은 단지가 둘 이상이면 법정동을, 그래도 같으면 준공연도를 붙여 구분한다.
 */
export function compareOptions(
  units: Pick<ListUnit, 'id' | 'g' | 'nm' | 'dong' | 'b'>[],
  groupLabel: Map<string, string>,
): { key: string; label: string }[] {
  const tally = (xs: string[]) => xs.reduce((m, x) => m.set(x, (m.get(x) ?? 0) + 1), new Map<string, number>());
  const base = units.map((u) => `${u.nm} · ${groupLabel.get(u.g) ?? u.g}`);
  const n1 = tally(base);
  const withDong = base.map((l, i) => ((n1.get(l) ?? 0) > 1 ? `${l} · ${units[i].dong}` : l));
  const n2 = tally(withDong);
  return units
    .map((u, i) => {
      const l = withDong[i];
      const label = (n2.get(l) ?? 0) > 1 && u.b != null ? `${l} · ${u.b}년 준공` : l;
      return { key: `${u.id}|${u.g}`, label };
    })
    .sort((a, b) => a.label.localeCompare(b.label, 'ko'));
}
