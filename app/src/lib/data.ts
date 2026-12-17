// 정적 JSON 읽기. 아티팩트처럼 하위 경로에 올려도 되도록 상대 경로로 부른다.
import type { BaseMapFile, PointsFile, RoadsFile } from './map';
import type { Backtest, DetailFile, LineFile, ListFile, Meta, NowCheck } from './types';

const BASE = './data/';

/** JSON을 받는다. onProgress를 주면 받은 바이트 수를 알려 준다(큰 상세 파일용) */
export async function fetchJson<T>(path: string, onProgress?: (bytes: number) => void): Promise<T> {
  const res = await fetch(BASE + path, { cache: 'no-cache' });
  if (!res.ok) throw new Error(`${path} 응답 ${res.status}`);
  if (!onProgress || !res.body) return (await res.json()) as T;
  const reader = res.body.getReader();
  const parts: Uint8Array[] = [];
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    got += value.byteLength;
    onProgress(got);
  }
  const all = new Uint8Array(got);
  let off = 0;
  for (const p of parts) {
    all.set(p, off);
    off += p.byteLength;
  }
  return JSON.parse(new TextDecoder().decode(all)) as T;
}

function cached<T>(cache: Map<string, Promise<T>>, key: string, make: () => Promise<T>): Promise<T> {
  let p = cache.get(key);
  if (!p) {
    p = make();
    cache.set(key, p);
    // 실패한 요청은 다음에 다시 받을 수 있게 지운다
    p.catch(() => cache.delete(key));
  }
  return p;
}

const metas = new Map<string, Promise<Meta>>();
const backtests = new Map<string, Promise<Backtest>>();
const nowChecks = new Map<string, Promise<NowCheck>>();
const lists = new Map<string, Promise<ListFile>>();
const details = new Map<string, Promise<DetailFile>>();
const lineFiles = new Map<string, Promise<LineFile>>();
const mapFiles = new Map<string, Promise<unknown>>();

export const loadMeta = () => cached(metas, 'meta', () => fetchJson<Meta>('meta.json'));
/** 점수 기준 검증 요약 (없어도 앱은 동작한다) */
export const loadBacktest = () => cached(backtests, 'bt', () => fetchJson<Backtest>('backtest.json'));
/** 지금 기준 가격 과거 검증 요약 (없어도 앱은 동작한다) */
export const loadNowCheck = () => cached(nowChecks, 'now', () => fetchJson<NowCheck>('now_check.json'));
export const loadList = (code: string) => cached(lists, code, () => fetchJson<ListFile>(`list/${code}.json`));
export const loadDetail = (code: string, onProgress?: (bytes: number) => void) =>
  cached(details, code, () => fetchJson<DetailFile>(`detail/${code}.json`, onProgress));
/** 지하철 노선 파일: 역 순서와 역마다 가까운 단지 (v0.17~) */
export const loadLine = (id: string) => cached(lineFiles, id, () => fetchJson<LineFile>(`lines/${id}.json`));
/** 지도 (v0.22~): 바탕 지도(구 경계·물·녹지·큰길·지하철), 작은 길(확대했을 때), 단지 위치 */
export const loadMapBase = () => cached(mapFiles, 'base', () => fetchJson<BaseMapFile>('map/base.json')) as Promise<BaseMapFile>;
export const loadMapRoads = () => cached(mapFiles, 'roads', () => fetchJson<RoadsFile>('map/roads.json')) as Promise<RoadsFile>;
export const loadMapPoints = () => cached(mapFiles, 'points', () => fetchJson<PointsFile>('map/points.json')) as Promise<PointsFile>;
