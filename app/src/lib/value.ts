// 조건 대비 가격 (v0.15~): 지금 기준 가격 ÷ 예상 가격 − 1.
// 예상 가격 = 같은 구 주변 단지 중 같은 평형(v0.20~, 가까울수록 무겁게)의 ㎡당 지금 기준 가격을 이 단지 조건(연식·세대수·역·언덕·
// 초등학교·학원·업무지구)으로 고친 값의 평균 × 기준 면적. 방법은 docs/value.md, 기준값은 meta.value (= config/value.yaml).
// v0.21~: 비교 단지는 세대수가 meta.value.comp_min_hh(200) 이상인 단지만 쓴다(2026-12-17 사용자 요청).
// v0.23~: 세대수를 모르는 단지는 조건 대비 가격을 싣지 않는다(meta.value.hide_unknown_hh, 2026-12-17 사용자 결정). 점수는 가운데(50).
import { MINUS } from './format';
import type { HhClass, ValueMeta } from './types';

export type ValueBand = 'vlow' | 'low' | 'mid' | 'high' | 'vhigh';

export const BAND_NAMES: Record<ValueBand, string> = {
  vlow: '많이 낮음',
  low: '낮은 편',
  mid: '비슷함',
  high: '높은 편',
  vhigh: '많이 높음',
};

/** 표현 구간: [very_low, low, high, very_high] 경계, 아래 경계 포함 (파이프라인 value.label_shares와 같다) */
export function valueBand(v: number | null | undefined, lab: ValueMeta['label']): ValueBand | null {
  if (v == null || !Number.isFinite(v)) return null;
  if (v < lab.very_low) return 'vlow';
  if (v < lab.low) return 'low';
  if (v < lab.high) return 'mid';
  if (v < lab.very_high) return 'high';
  return 'vhigh';
}

/** −14%, +3%, 0% (정수 %) */
export function vrPct(v: number): string {
  const r = Math.round(v * 100);
  return r === 0 ? '0%' : `${r < 0 ? MINUS : '+'}${Math.abs(r)}%`;
}

/** 같은 평형끼리만 비교하는지 (v0.20~, 2026-12-17 사용자 요청). v0.19까지 자료는 모든 평형을 섞어 평형 차이를 보정했다 */
export function sameGroup(vm: ValueMeta): boolean {
  return vm.same_group === true;
}

/** 비교 단지 최소 세대수 (v0.21~). 0이면 제한 없음 */
export function minHh(vm: ValueMeta): number {
  return vm.comp_min_hh != null && vm.comp_min_hh > 0 ? vm.comp_min_hh : 0;
}

/** 비교 대상: "같은 구 주변의 200세대 이상 같은 평형 단지" / "같은 구 주변의 같은 평형 단지" / "같은 구 주변 단지" */
export function peerText(vm: ValueMeta): string {
  const m = minHh(vm);
  const hh = m ? `${m.toLocaleString('ko-KR')}세대 이상 ` : '';
  return sameGroup(vm) ? `같은 구 주변의 ${hh}같은 평형 단지` : m ? `같은 구 주변의 ${hh}단지` : '같은 구 주변 단지';
}

/** 단지 세대수가 비교 단지 기준 이상인지 (세대수를 모르면 unknown). 제한이 없으면 null */
export function hhClass(hh: number | null | undefined, vm: ValueMeta): HhClass | null {
  const m = minHh(vm);
  if (!m) return null;
  if (hh == null || !Number.isFinite(hh) || hh <= 0) return 'unknown';
  return hh >= m ? 'big' : 'small';
}

/** 세대수를 몰라 조건 대비 가격을 싣지 않은 단지인지 (v0.23~). 자료가 숨기지 않았으면(옛 자료) false */
export function valueHidden(hh: number | null | undefined, vm: ValueMeta | undefined): boolean {
  if (!vm?.hide_unknown_hh) return false;
  return hh == null || !Number.isFinite(hh) || hh <= 0;
}

/** 세대수 정보 없음 단지의 맞힌 오차 가운데(by_hh의 unknown 줄). 없으면 null */
export function unknownErr(vm: ValueMeta): number | null {
  const r = (vm.accuracy.by_hh ?? []).find((x) => x[3] === 'unknown');
  return r ? r[1] : null;
}

/** 보정하는 조건 이름 (짧게). 같은 평형끼리 비교하면 평형은 보정하지 않는다 */
export function condText(vm: ValueMeta, long = false): string {
  const c = long
    ? ['연식', '세대수', '평형', '역까지 거리', '언덕', '초등학교', '학원', '업무지구 접근성']
    : ['연식', '세대수', '평형', '역', '언덕', '학교', '학원', '업무지구'];
  return c.filter((x) => !(sameGroup(vm) && x === '평형')).join('·');
}

/** "조건 대비 −14% · 낮은 편" */
export function valueText(v: number | null | undefined, lab: ValueMeta['label']): string | null {
  const b = valueBand(v, lab);
  return b == null || v == null ? null : `${vrPct(v)} · ${BAND_NAMES[b]}`;
}
