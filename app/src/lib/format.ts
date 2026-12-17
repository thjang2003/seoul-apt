// 화면 표기. 금액 입력값은 만원 단위.
import type { AreaGroup, ListUnit, PyeongBasis } from './types';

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

/** "2026-11" → "2026년 11월" */
export const ymLabel = (ym: string) => `${Number(ym.slice(0, 4))}년 ${Number(ym.slice(5, 7))}월`;

/** 두 날짜("YYYY-MM-DD") 사이 일수 (b − a) */
export function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86400000);
}

/** a에서 b까지 꽉 찬 달 수: 2026-05-20 → 2026-12-14는 6 */
export function monthsBetween(a: string, b: string): number {
  const [y1, m1, d1] = a.split('-').map(Number);
  const [y2, m2, d2] = b.split('-').map(Number);
  return (y2 - y1) * 12 + (m2 - m1) - (d2 < d1 ? 1 : 0);
}

/** 목록·상세 배지: 표본 적음, 마지막 거래가 오래돼 지금 기준 가격이 덜 정확함 */
export function unitFlags(u: Pick<ListUnit, 'lo' | 'st' | 'ld'>, asOf: string): string[] {
  const out: string[] = [];
  if (u.lo) out.push('표본 적음');
  if (u.st) out.push(`마지막 거래 ${monthsBetween(u.ld, asOf)}개월 전`);
  return out;
}

/** 전용면적 범위 "84.93㎡", "59.9~84.97㎡" */
export function area(min: number, max: number): string {
  const f = (x: number) => x.toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
  return min === max ? `${f(min)}㎡` : `${f(min)}~${f(max)}㎡`;
}

/** 전용면적(㎡) → 공급면적 평형 어림값 (전용률 가정, 소수). 기준이 없으면 null */
export function pyeongOf(m2: number, basis?: PyeongBasis | null): number | null {
  if (!basis || !(basis.supply_ratio > 0) || !(basis.m2_per_pyeong > 0) || !Number.isFinite(m2)) return null;
  return m2 / basis.supply_ratio / basis.m2_per_pyeong;
}

/** 면적 그룹 → "24평형", "18평형 이하", "60평형 이상" */
/** 면적 그룹의 전용면적 범위: "55~65㎡", 양 끝은 "~45㎡"·"150㎡~" */
export function groupRange(a: AreaGroup): string {
  if (a.min <= 0) return `~${a.max}㎡`;
  if (a.max >= 10000) return `${a.min}㎡~`;
  return `${a.min}~${a.max}㎡`;
}

export function groupPyeong(a: AreaGroup, basis?: PyeongBasis | null): string {
  if (a.min <= 0) {
    const v = pyeongOf(a.max, basis);
    return v == null ? a.label : `${Math.round(v)}평형 이하`;
  }
  if (a.max >= 10000) {
    const v = pyeongOf(a.min, basis);
    return v == null ? a.label : `${Math.floor(v)}평형 이상`;
  }
  const rep = Number(a.key);
  const v = pyeongOf(Number.isFinite(rep) && rep > 0 ? rep : (a.min + a.max) / 2, basis);
  return v == null ? a.label : `${Math.round(v)}평형`;
}

/** 전용면적 범위 → "24평형", "24~25평형" */
export function unitPyeong(min: number, max: number, basis?: PyeongBasis | null): string {
  const lo = pyeongOf(min, basis);
  const hi = pyeongOf(max, basis);
  if (lo == null || hi == null) return '';
  const a = Math.round(lo);
  const b = Math.round(hi);
  return a === b ? `${a}평형` : `${a}~${b}평형`;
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

/** 가격대 표기 "6억~9억", "6억 이상", "9억 이하" */
export function rangeText(min: number | null, max: number | null): string {
  if (min != null && max != null) return `${eok(min)}~${eok(max)}`;
  if (min != null) return `${eok(min)} 이상`;
  if (max != null) return `${eok(max)} 이하`;
  return '가격대 미입력';
}

/** 범위 글자 (v0.19): [최소, 최대] (null은 제한 없음) → "300~1,000세대", "10년 이하", "제한 없음" */
export function spanText(lo: number | null, hi: number | null, unit: string, f: (v: number) => string = (v) => nf.format(v)): string {
  if (lo == null && hi == null) return '제한 없음';
  if (lo == null) return `${f(hi as number)}${unit} 이하`;
  if (hi == null) return `${f(lo)}${unit} 이상`;
  return `${f(lo)}~${f(hi)}${unit}`;
}
