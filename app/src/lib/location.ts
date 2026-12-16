// 단지 위치 표기: 가까운 역까지 직선거리(역세권)와 역과 높이 차(언덕). 계산은 data_pipeline/location.py
import type { LocationInfo } from './types';

/** 역과 높이 차 문장: 단지 − 역 (m) */
export function heightText(hd: number | null | undefined): string {
  if (hd == null || !Number.isFinite(hd)) return '자료 없음';
  const a = Math.abs(hd);
  if (a < 1) return '역과 거의 같은 높이';
  return `단지가 역보다 ${a.toFixed(1)}m ${hd > 0 ? '높음(역에서 오르막)' : '낮음(역으로 오르막)'}`;
}

/** 직선거리 문장. 역세권(walkM 안)이면 표시 */
export function distanceText(sd: number | null | undefined, walkM: number): string {
  if (sd == null || !Number.isFinite(sd)) return '자료 없음';
  return `직선 ${Math.round(sd).toLocaleString('ko-KR')}m${sd <= walkM ? ' · 역세권' : ''}`;
}

/** 상세 표 줄 */
export function locationRows(l: LocationInfo, walkM: number): [string, string][] {
  const rows: [string, string][] = [];
  rows.push(['가까운 역', l.sn ? `${l.sn}역${l.sl ? ` (${l.sl})` : ''}` : '자료 없음']);
  rows.push(['역까지 거리', distanceText(l.sd, walkM)]);
  if (l.n8 != null) rows.push([`직선 ${walkM}m 안 역`, `${l.n8}곳`]);
  rows.push(['역과 높이 차', heightText(l.hd)]);
  if (l.g != null && l.sg != null) rows.push(['지면 높이(근사)', `단지 ${l.g.toFixed(0)}m · 역 ${l.sg.toFixed(0)}m`]);
  return rows;
}
