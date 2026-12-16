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

/** 학군 표 줄 (v0.10~): 가까운 공립 초등학교, 800m 안 수, 반경 안 학원·교습소 수 */
export function schoolRows(l: LocationInfo, radiusM: number): [string, string][] {
  const rows: [string, string][] = [];
  if (l.ed == null) return rows;
  rows.push(['가까운 공립 초등학교', `${l.en ?? ''} · 직선 ${Math.round(l.ed).toLocaleString('ko-KR')}m`]);
  if (l.e8 != null) rows.push(['직선 800m 안 공립 초등학교', `${l.e8}곳`]);
  if (l.an != null)
    rows.push([
      `직선 ${radiusM.toLocaleString('ko-KR')}m 안 학원·교습소`,
      `${l.an.toLocaleString('ko-KR')}곳${l.ab != null ? ` (건물 ${l.ab.toLocaleString('ko-KR')}곳)` : ''}`,
    ]);
  return rows;
}

/** 업무지구까지 시간 한 줄: "약 32분 · 신당역에서 (걷기 6분, 환승 1회)" */
export function commuteText(v: [number | null, string | null, number | null, number | null] | undefined): string {
  if (!v || v[0] == null) return '자료 없음';
  const [min, from, walk, tr] = v;
  const m = `약 ${Math.round(min)}분`;
  if (walk != null && min - walk < 0.05) return `${m} · ${from}역까지 걷기`;
  const parts = [walk != null ? `걷기 ${Math.round(walk)}분` : '', tr != null ? (tr > 0 ? `환승 ${tr}회` : '환승 없음') : '']
    .filter(Boolean)
    .join(', ');
  return `${m} · ${from}역에서${parts ? ` (${parts})` : ''}`;
}

/** 업무지구 표 줄 */
export function commuteRows(l: LocationInfo, dests: { key: string; name: string }[]): [string, string][] {
  if (!l.cw) return [];
  const rows: [string, string][] = dests.map((d) => [d.name, commuteText(l.cw?.[d.key])]);
  if (l.cr != null) rows.push(['접근성 값', `${l.cr.toFixed(2)} / 3.5`]);
  return rows;
}
