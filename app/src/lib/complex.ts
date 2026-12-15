// 공동주택 단지 정보(상세 파일 cx) 표기. 값은 국토교통부 공동주택관리정보시스템(K-apt)에 등록된 그대로 쓴다.
import { dot, num } from './format';
import type { ComplexInfo } from './types';

/** 실거래 단지와 이은 방법 */
export const LINK_METHOD: Record<ComplexInfo['m'], string> = {
  road: '도로명주소',
  jibun: '지번',
  bonbun: '지번 본번과 단지명',
  name: '법정동·단지명·준공연도',
};

// 항목 안에서는 줄을 바꾸지 않는다: 숫자와 ㎡ 사이에 단어 결합 문자(U+2060), 낱말 사이에 줄바꿈 없는 공백(U+00A0).
// 브라우저는 keep-all에서도 숫자와 ㎡ 사이를 줄바꿈 위치로 본다. 줄은 항목 사이 ' · '에서만 바뀐다.
const NB = '\u00a0';
const WJ = '\u2060';
const BANDS = [`60${WJ}㎡${NB}이하`, `60~85${WJ}㎡`, `85~135${WJ}㎡`, `135${WJ}㎡${NB}초과`];

/** 도보 시간 구간: "5~10분이내" → "5~10분 이내", "20분초과" → "20분 초과" */
export const walkText = (s: string) => s.replace(/분(이내|초과)$/, '분 $1');

/** 주차 세대당 대수 (이 단지로 등록된 세대 기준) */
export function parkingPerHousehold(c: ComplexInfo): number | null {
  return c.pk != null && c.ho != null && c.ho > 0 ? c.pk / c.ho : null;
}

/** 세대수 한 줄: "4,509세대 (따로 등록된 임대 580세대 포함)" */
export function householdsText(c: ComplexInfo): string {
  if (c.hh == null) return '자료 없음';
  const notes = [c.hr > 0 ? `따로 등록된 임대 ${num(c.hr)}세대 포함` : null, c.hf ? '세대수 대신 등록된 호수' : null].filter(Boolean);
  return `${num(c.hh)}세대${notes.length ? ` (${notes.join(', ')})` : ''}`;
}

/** 단지 정보 표의 [항목, 값] (값이 없는 항목은 뺀다) */
export function complexRows(c: ComplexInfo): [string, string][] {
  const per = parkingPerHousehold(c);
  const bands = c.ab?.some((v) => v != null && v > 0)
    ? c.ab
        .map((v, i) => (v ? `${BANDS[i]}${NB}${num(v)}` : null))
        .filter(Boolean)
        .join(' · ')
    : null;
  const join = (xs: (string | null)[]) => xs.filter(Boolean).join(' · ') || null;
  const rows: [string, string | null][] = [
    ['세대수', householdsText(c)],
    ['동·층', join([c.dc != null ? `${c.dc}개 동` : null, c.tf != null ? `최고 ${c.tf}층` : null])],
    ['사용승인', c.ud ? dot(c.ud) : null],
    ['전용면적별 세대', bands],
    ['주차', c.pk != null ? `${num(c.pk)}대${per != null ? ` (세대당 ${per.toFixed(2)}대)` : ''}` : null],
    ['난방·복도', join([c.ht, c.hl])],
    ['분양 형태', c.st === '혼합' ? '분양·임대 혼합' : c.st],
    ['단지 분류', c.at],
    ['시공사', c.bd],
    ['지하철', c.ss ? `${c.sl ? `${c.sl} ` : ''}${c.ss}역${c.sw ? ` · 도보 ${walkText(c.sw)}` : ''}` : null],
    ['버스정류장', c.bw ? `도보 ${walkText(c.bw)}` : null],
  ];
  return rows.filter((r): r is [string, string] => r[1] != null && r[1] !== '');
}
