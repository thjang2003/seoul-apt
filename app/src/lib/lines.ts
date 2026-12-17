// 지하철 노선으로 찾기 (v0.17~): 고른 노선 파일에서 역 반경 안 단지를 모으고, 목록의 역 순서 보기로 묶는다.
// 거리는 단지 대표 지번 필지 중심 ↔ 역 좌표의 직선거리다(걷는 길은 더 길다). 한 단지는 노선마다 가장 가까운 역 하나에만 붙는다.
import type { Match } from './recommend';
import type { LineFile, LineItem, LinesMeta, LineStation } from './types';

/** 단지가 붙은 노선 역 */
export interface Near {
  /** 노선 id */
  line: string;
  /** 역 이름 */
  st: string;
  /** 직선거리(m) */
  m: number;
}

/** 거리 표시: 1000 → 1km, 800 → 800m */
export const meters = (m: number) => (m >= 1000 && m % 1000 === 0 ? `${m / 1000}km` : `${m}m`);

/** 이름 뒤 조사 "으로/로": 받침이 없거나 ㄹ 받침이면 "로" (시청으로, 서울로, 신촌으로) */
export function withRo(w: string): string {
  const c = w.charCodeAt(w.length - 1) - 0xac00;
  if (c < 0 || c > 11171) return `${w}(으)로`;
  const jong = c % 28;
  return w + (jong === 0 || jong === 8 ? '로' : '으로');
}

/** 노선 id → 이름·색 (고를 수 있는 노선 + 환승 표시만 하는 노선) */
export function lineLookup(lm: LinesMeta | undefined): Map<string, { name: string; color: string }> {
  const out = new Map<string, { name: string; color: string }>();
  for (const x of [...(lm?.items ?? []), ...(lm?.other ?? [])]) out.set(x.id, { name: x.name, color: x.color });
  return out;
}

/** 저장된 반경이 선택지에 없으면(설정이 바뀜) 기본값 */
export function radiusOf(lm: LinesMeta, r: number): number {
  return lm.radius.options.includes(r) ? r : lm.radius.default;
}

/** 고른 노선 중 자료에 있는 것만, 설정 순서로 */
export function selectedLines(lm: LinesMeta | undefined, ids: string[]): LineItem[] {
  if (!lm) return [];
  const set = new Set(ids);
  return lm.items.filter((x) => set.has(x.id));
}

/** 고른 노선들에서 단지 ID → 반경 안 노선 역 (가까운 순) */
export function nearMap(files: LineFile[], radius: number): Map<string, Near[]> {
  const out = new Map<string, Near[]>();
  for (const f of files) {
    for (const s of f.st) {
      for (const [id, m] of s.c) {
        if (m > radius) break; // 역마다 가까운 순으로 실려 있다
        let a = out.get(id);
        if (!a) out.set(id, (a = []));
        a.push({ line: f.id, st: s.n, m });
      }
    }
  }
  for (const a of out.values()) a.sort((x, y) => x.m - y.m);
  return out;
}

/** 역 순서 보기의 한 줄 */
export type StationRow =
  /** 구간 표시: from 역에서 갈라짐(branch) 또는 이어짐 */
  | { kind: 'run'; from: string; branch: boolean; name?: string }
  /** 후보가 있는 역: 후보는 목록 정렬 순서 그대로, d는 역까지 직선거리(m) */
  | { kind: 'st'; s: LineStation; items: { m: Match; d: number }[]; complexes: number }
  /** 후보가 없는 이어진 역들 */
  | { kind: 'empty'; names: string[] }
  /** 순환: to 역으로 이어짐 */
  | { kind: 'loop'; to: string };

/** 노선 파일과 정렬된 후보로 역 순서 보기를 만든다. 반경 밖 단지와 후보가 아닌 단지는 뺀다. */
export function stationRows(f: LineFile, ms: Match[], radius: number): StationRow[] {
  const byId = new Map<string, Match[]>();
  const rank = new Map<Match, number>();
  ms.forEach((m, i) => {
    rank.set(m, i);
    const a = byId.get(m.u.id);
    if (a) a.push(m);
    else byId.set(m.u.id, [m]);
  });
  const rows: StationRow[] = [];
  let empty: string[] = [];
  const flush = () => {
    if (empty.length) rows.push({ kind: 'empty', names: empty });
    empty = [];
  };
  for (const s of f.st) {
    if (s.r) {
      flush();
      rows.push({ kind: 'run', from: s.r.f, branch: s.r.k === 'b', ...(s.r.nm ? { name: s.r.nm } : {}) });
    }
    const items: { m: Match; d: number }[] = [];
    let complexes = 0;
    for (const [id, d] of s.c) {
      if (d > radius) break;
      const a = byId.get(id);
      if (!a) continue;
      complexes += 1;
      for (const m of a) items.push({ m, d });
    }
    if (items.length) {
      flush();
      items.sort((x, y) => (rank.get(x.m) ?? 0) - (rank.get(y.m) ?? 0));
      rows.push({ kind: 'st', s, items, complexes });
    } else {
      empty.push(s.n);
    }
    if (s.lp) {
      flush();
      rows.push({ kind: 'loop', to: s.lp });
    }
  }
  flush();
  return rows;
}

/** 구간 표시 글: "성수에서 갈라짐 · 성수지선", "응암에서 이어짐" */
export function runText(r: { from: string; branch: boolean; name?: string }): string {
  return `${r.from}에서 ${r.branch ? '갈라짐' : '이어짐'}${r.name ? ` · ${r.name}` : ''}`;
}
