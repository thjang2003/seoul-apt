// 나홀로 아파트 판정 근거를 화면 문구로 (v0.19~). 판정 자체는 파이프라인(data_pipeline/solo.py)이 하고 앱은 비트를 읽는다
import { num } from './format';
import { isSolo, SOLO_ALONE, SOLO_COMM, SOLO_ONE } from './recommend';
import type { SoloInfo, SoloMeta } from './types';

/** 동 수 출처 문구 */
export function dongSource(s: Pick<SoloInfo, 'ds' | 'gn'>): string {
  switch (s.ds) {
    case 'kapt':
      return '공동주택 단지 정보';
    case 'trade':
      return '실거래 신고의 동 이름';
    case 'blank':
      return '동 이름 없이 신고돼 1개 동으로 어림';
    case 'group':
      return `동마다 나뉜 실거래 단지 ${s.gn ?? 2}곳을 묶음`;
    default:
      return '출처 없음';
  }
}

/** 판정 문구: 나홀로면 이유(주변 단지 없음·상업지역)를 붙인다 */
export function soloVerdict(so: number | null | undefined, dn: number | null | undefined): string {
  if (so == null) return '판정하지 못함';
  if (isSolo(so)) {
    const why = [(so & SOLO_ALONE) !== 0 ? '주변에 아파트 단지 없음' : '', (so & SOLO_COMM) !== 0 ? '상업지역' : '']
      .filter(Boolean)
      .join(' · ');
    return `나홀로 아파트 (1개 동 · ${why})`;
  }
  if ((so & SOLO_ONE) !== 0) return '1개 동 단지 (주변에 아파트 단지가 있어 나홀로로 보지 않음)';
  return `나홀로 아님 (${dn != null ? `${num(dn)}개 동` : '여러 동'})`;
}

/** 상세 표의 줄 [이름, 값] */
export function soloRows(s: SoloInfo, m: SoloMeta): [string, string][] {
  const rows: [string, string][] = [
    ['판정', soloVerdict(s.so, s.dn)],
    ['동 수', s.dn != null ? `${num(s.dn)}개 동 (${dongSource(s)})` : '모름'],
    [
      `직선 ${num(m.radius_m)}m 안 아파트 단지`,
      s.mn != null ? `동 ${m.multi_dong}개 이상 ${num(s.mn)}곳 · 1개 동 단지 포함 ${num(s.nr ?? s.mn)}곳` : '—',
    ],
  ];
  if (m.zone) rows.push(['용도지역', s.z ?? '자료 없음']);
  return rows;
}
