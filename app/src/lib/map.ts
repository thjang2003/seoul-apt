// 지도 (v0.22~): 바탕 지도 자료(map/base.json·roads.json·points.json) 풀기, 보기(가운데·배율) 계산, 선 단순화,
// 이름표 자리 잡기, 누른 점 찾기. 그리기는 components/MapView.tsx.
// 좌표는 파이프라인(data_pipeline/basemap.py)과 같은 평면이다: m 단위 정수, x는 동쪽 +, y는 남쪽 +. 화면 좌표는 CSS px.
import type { Match } from './recommend';

/** 자료 형식 버전 (data_pipeline/basemap.py FORMAT과 같게) */
export const MAP_FORMAT = 1;

/** [x0, y0, dx1, dy1, …] 정수 (첫 점 + 차이) */
export type Enc = number[];
/** 칸 묶음 [x0, y0, x1, y1, 항목…] */
export type EncBucket<T> = [number, number, number, number, T[]];
export type Box = [number, number, number, number];

export interface MapProj {
  lon0: number;
  lat0: number;
  kx: number;
  ky: number;
}

export interface BaseMapFile {
  v: number;
  proj: MapProj;
  /** 받은 범위의 크기(m): 평면 좌표 (0, 0) ~ size */
  size: [number, number];
  /** 서울 범위 [x0, y0, x1, y1] */
  seoul: Box;
  cell: number;
  /** 행정 경계선: 서울 바깥(o)·구 사이(g)·이웃 시끼리(n) */
  adm: { o: Enc[]; g: Enc[]; n: Enc[] };
  /** 구: 코드, 이름, 이름표 자리, 면(고리 목록들) */
  gu: { c: string | null; n: string; l: [number, number]; f: Enc[][] }[];
  /** 이웃 시·군·구 이름과 자리 */
  nb: { n: string; l: [number, number] }[];
  water: EncBucket<Enc[]>[];
  stream: EncBucket<Enc>[];
  green: EncBucket<Enc[]>[];
  road: { m: EncBucket<Enc>[]; p: EncBucket<Enc>[] };
  /** 지하철 노선: 역을 곧게 이은 선 */
  lines: { id: string; name: string; color: string; p: Enc[] }[];
  /** 역 이름마다 [노선 id, x, y] (환승역은 노선마다 점이 따로 있다) */
  st: { n: string; m: [string, number, number][] }[];
}

export interface RoadsFile {
  v: number;
  road: { s: EncBucket<Enc>[]; t: EncBucket<Enc>[] };
}

export interface PointsFile {
  id: string[];
  xy: number[];
}

/** 점 x, y가 번갈아 든 배열 */
export type Pts = Int32Array;

/** 칸 하나: 범위와 도형들(선은 [선], 면은 [바깥 고리, 구멍…]) */
export interface Bucket {
  b: Box;
  shapes: Pts[][];
}

export interface Layer {
  kind: 'line' | 'poly';
  buckets: Bucket[];
}

export interface Station {
  n: string;
  /** 노선마다 점 */
  m: { line: string; x: number; y: number }[];
}

/** 앱이 그리기 좋게 푼 바탕 지도 */
export interface BaseMap {
  proj: MapProj;
  size: [number, number];
  seoul: Box;
  adm: { o: Pts[]; g: Pts[]; n: Pts[] };
  gu: { c: string | null; n: string; l: [number, number]; f: Pts[][] }[];
  nb: { n: string; l: [number, number] }[];
  water: Layer;
  stream: Layer;
  green: Layer;
  roadM: Layer;
  roadP: Layer;
  lines: { id: string; name: string; color: string; p: Pts[] }[];
  st: Station[];
}

export interface Roads {
  s: Layer;
  t: Layer;
}

// ---------- 풀기 ----------

export function decode(e: Enc): Pts {
  const n = e.length >> 1;
  const out = new Int32Array(n * 2);
  let x = 0;
  let y = 0;
  for (let i = 0; i < n; i++) {
    x += e[2 * i];
    y += e[2 * i + 1];
    out[2 * i] = x;
    out[2 * i + 1] = y;
  }
  return out;
}

export const lineLayer = (bs: EncBucket<Enc>[]): Layer => ({
  kind: 'line',
  buckets: bs.map(([x0, y0, x1, y1, items]) => ({ b: [x0, y0, x1, y1], shapes: items.map((e) => [decode(e)]) })),
});

export const polyLayer = (bs: EncBucket<Enc[]>[]): Layer => ({
  kind: 'poly',
  buckets: bs.map(([x0, y0, x1, y1, items]) => ({ b: [x0, y0, x1, y1], shapes: items.map((rings) => rings.map(decode)) })),
});

const prepared = new WeakMap<BaseMapFile, BaseMap>();

/** base.json → 그리기용 (같은 파일은 한 번만 푼다). 형식 버전이 다르면 오류 */
export function prepareBase(f: BaseMapFile): BaseMap {
  const got = prepared.get(f);
  if (got) return got;
  if (f.v !== MAP_FORMAT) throw new Error(`지도 자료 형식 ${f.v}(앱은 ${MAP_FORMAT})`);
  const out: BaseMap = {
    proj: f.proj,
    size: f.size,
    seoul: f.seoul,
    adm: { o: f.adm.o.map(decode), g: f.adm.g.map(decode), n: f.adm.n.map(decode) },
    gu: f.gu.map((g) => ({ ...g, f: g.f.map((rings) => rings.map(decode)) })),
    nb: f.nb,
    water: polyLayer(f.water),
    stream: lineLayer(f.stream),
    green: polyLayer(f.green),
    roadM: lineLayer(f.road.m),
    roadP: lineLayer(f.road.p),
    lines: f.lines.map((l) => ({ ...l, p: l.p.map(decode) })),
    st: f.st.map((s) => ({ n: s.n, m: s.m.map(([line, x, y]) => ({ line, x, y })) })),
  };
  prepared.set(f, out);
  return out;
}

export function prepareRoads(f: RoadsFile): Roads {
  if (f.v !== MAP_FORMAT) throw new Error(`지도 자료 형식 ${f.v}(앱은 ${MAP_FORMAT})`);
  return { s: lineLayer(f.road.s), t: lineLayer(f.road.t) };
}

/** 단지 id → 평면 좌표 */
export function pointIndex(f: PointsFile): Map<string, [number, number]> {
  const m = new Map<string, [number, number]>();
  f.id.forEach((id, i) => m.set(id, [f.xy[2 * i], f.xy[2 * i + 1]]));
  return m;
}

/** 평면 좌표 → [경도, 위도] */
export const toLonLat = (p: MapProj, x: number, y: number): [number, number] => [p.lon0 + x / p.kx, p.lat0 - y / p.ky];
/** [경도, 위도] → 평면 좌표 */
export const fromLonLat = (p: MapProj, lon: number, lat: number): [number, number] => [(lon - p.lon0) * p.kx, (p.lat0 - lat) * p.ky];

// ---------- 단순화 ----------

/** 더글라스-포이커 단순화. closed면 고리(닫는 점 없이 저장)로 보고 처음 점에서 가장 먼 점을 함께 남긴다 */
export function simplify(p: Pts, tol: number, closed = false): Pts {
  const n = p.length >> 1;
  if (tol <= 0 || n <= 2) return p;
  const keep = new Uint8Array(n);
  keep[0] = 1;
  keep[n - 1] = 1;
  const t2 = tol * tol;
  const stack: number[] = [];
  if (closed) {
    let far = 0;
    let fd = -1;
    for (let k = 1; k < n; k++) {
      const d = (p[2 * k] - p[0]) ** 2 + (p[2 * k + 1] - p[1]) ** 2;
      if (d > fd) {
        fd = d;
        far = k;
      }
    }
    keep[far] = 1;
    stack.push(0, far, far, n - 1);
  } else {
    stack.push(0, n - 1);
  }
  while (stack.length) {
    const j = stack.pop() as number;
    const i = stack.pop() as number;
    if (j - i < 2) continue;
    const ax = p[2 * i];
    const ay = p[2 * i + 1];
    const dx = p[2 * j] - ax;
    const dy = p[2 * j + 1] - ay;
    const len2 = dx * dx + dy * dy;
    let dmax = -1;
    let idx = -1;
    for (let k = i + 1; k < j; k++) {
      const px = p[2 * k] - ax;
      const py = p[2 * k + 1] - ay;
      let d2: number;
      if (len2 === 0) d2 = px * px + py * py;
      else {
        const t = Math.max(0, Math.min(1, (px * dx + py * dy) / len2));
        const qx = px - t * dx;
        const qy = py - t * dy;
        d2 = qx * qx + qy * qy;
      }
      if (d2 > dmax) {
        dmax = d2;
        idx = k;
      }
    }
    if (dmax > t2) {
      keep[idx] = 1;
      stack.push(i, idx, idx, j);
    }
  }
  let m = 0;
  for (let k = 0; k < n; k++) m += keep[k];
  if (m === n) return p;
  const out = new Int32Array(m * 2);
  let o = 0;
  for (let k = 0; k < n; k++) {
    if (!keep[k]) continue;
    out[o++] = p[2 * k];
    out[o++] = p[2 * k + 1];
  }
  return out;
}

/** 점들이 차지하는 가로·세로 중 긴 쪽 길이 */
function extent(p: Pts): number {
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (let i = 0; i < p.length; i += 2) {
    x0 = Math.min(x0, p[i]);
    x1 = Math.max(x1, p[i]);
    y0 = Math.min(y0, p[i + 1]);
    y1 = Math.max(y1, p[i + 1]);
  }
  return Math.max(x1 - x0, y1 - y0);
}

/** 도형 하나를 단순화한다. 면은 허용 오차보다 작거나 점이 3개 안 되는 고리를 빼고, 바깥 고리가 빠지면 null.
 *  선은 점 2개 미만이면 null */
export function simplifyShape(shape: Pts[], tol: number, poly: boolean): Pts[] | null {
  if (tol <= 0) return shape;
  if (!poly) {
    const s = simplify(shape[0], tol, false);
    return s.length >= 4 ? [s] : null;
  }
  const out: Pts[] = [];
  for (let i = 0; i < shape.length; i++) {
    // 허용 오차보다 작은 고리(가로·세로 모두)는 그 배율에서 점 하나 크기라 뺀다
    const s = extent(shape[i]) < tol ? null : simplify(shape[i], tol, true);
    if (!s || s.length < 6) {
      if (i === 0) return null;
      continue;
    }
    out.push(s);
  }
  return out;
}

/** 단순화 단계별 허용 오차(m). 화면 1px이 mpp(m)일 때 0.6px 안쪽인 가장 큰 단계를 쓴다 */
export const LOD_TOL = [0, 4, 12, 36, 108];

export function lodIndex(mpp: number): number {
  let i = 0;
  for (let k = 1; k < LOD_TOL.length; k++) if (LOD_TOL[k] <= 0.6 * mpp) i = k;
  return i;
}

// ---------- 보기 ----------

/** 화면 가운데의 평면 좌표(cx, cy)와 배율 s(CSS px / m) */
export interface View {
  cx: number;
  cy: number;
  s: number;
}

export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

export const toScreen = (v: View, w: number, h: number, x: number, y: number): [number, number] => [
  w / 2 + (x - v.cx) * v.s,
  h / 2 + (y - v.cy) * v.s,
];

export const toWorld = (v: View, w: number, h: number, sx: number, sy: number): [number, number] => [
  v.cx + (sx - w / 2) / v.s,
  v.cy + (sy - h / 2) / v.s,
];

/** 화면에 보이는 평면 범위 */
export function viewBox(v: View, w: number, h: number): Box {
  const hw = w / 2 / v.s;
  const hh = h / 2 / v.s;
  return [v.cx - hw, v.cy - hh, v.cx + hw, v.cy + hh];
}

export const overlaps = (a: Box, b: Box) => a[0] <= b[2] && b[0] <= a[2] && a[1] <= b[3] && b[1] <= a[3];

/** 범위 b가 화면(가장자리 pad px)에 들어오게. 점 하나처럼 작은 범위는 minSpan(m)만큼은 보이게 */
export function fitBox(b: Box, w: number, h: number, pad: number, sMin: number, sMax: number, minSpan = 0): View {
  const bw = Math.max(b[2] - b[0], minSpan, 1);
  const bh = Math.max(b[3] - b[1], minSpan, 1);
  const s = clamp(Math.min((w - 2 * pad) / bw, (h - 2 * pad) / bh), sMin, sMax);
  return { cx: (b[0] + b[2]) / 2, cy: (b[1] + b[3]) / 2, s };
}

/** 화면 점 (sx, sy) 아래의 땅을 그 자리에 둔 채 f배 확대 */
export function zoomAt(v: View, w: number, h: number, sx: number, sy: number, f: number, sMin: number, sMax: number): View {
  const s = clamp(v.s * f, sMin, sMax);
  const [wx, wy] = toWorld(v, w, h, sx, sy);
  return { cx: wx - (sx - w / 2) / s, cy: wy - (sy - h / 2) / s, s };
}

/** 화면에서 (dx, dy)px 끈 만큼 옮긴다 */
export const panBy = (v: View, dx: number, dy: number): View => ({ ...v, cx: v.cx - dx / v.s, cy: v.cy - dy / v.s });

/** 두 손가락: 처음 두 점(p1, p2)과 지금 두 점(q1, q2)으로 처음 보기 v0을 옮기고 확대한다 */
export function pinchView(
  v0: View,
  w: number,
  h: number,
  p1: [number, number],
  p2: [number, number],
  q1: [number, number],
  q2: [number, number],
  sMin: number,
  sMax: number,
): View {
  const d0 = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]);
  const d1 = Math.hypot(q2[0] - q1[0], q2[1] - q1[1]);
  const s = clamp(d0 > 0 ? (v0.s * d1) / d0 : v0.s, sMin, sMax);
  const [wx, wy] = toWorld(v0, w, h, (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2);
  const mx = (q1[0] + q2[0]) / 2;
  const my = (q1[1] + q2[1]) / 2;
  return { cx: wx - (mx - w / 2) / s, cy: wy - (my - h / 2) / s, s };
}

/** 가운데가 범위 b 밖으로 나가지 않게 */
export const clampView = (v: View, b: Box): View => ({ ...v, cx: clamp(v.cx, b[0], b[2]), cy: clamp(v.cy, b[1], b[3]) });

const NICE = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];

/** 축척 막대: maxPx 안에 드는 가장 긴 깔끔한 거리 */
export function scaleBar(s: number, maxPx = 96): { m: number; px: number; label: string } {
  let m = NICE[0];
  for (const n of NICE) if (n * s <= maxPx) m = n;
  return { m, px: m * s, label: m >= 1000 ? `${m / 1000}km` : `${m}m` };
}

// ---------- 단지 표시 ----------

/** 지도 위 단지: 정렬 순서로 처음 나온 순서(rank, 1부터)와 그 단지의 후보(평형별) */
export interface Marker {
  id: string;
  x: number;
  y: number;
  rank: number;
  ms: Match[];
}

/** 정렬된 후보를 단지마다 묶는다. 위치가 없는 단지는 빼고 그 수를 따로 센다 */
export function markersOf(matches: Match[], pts: Map<string, [number, number]>): { markers: Marker[]; missing: number } {
  const by = new Map<string, Marker>();
  const miss = new Set<string>();
  const out: Marker[] = [];
  for (const m of matches) {
    const id = m.u.id;
    const mk = by.get(id);
    if (mk) {
      mk.ms.push(m);
      continue;
    }
    const p = pts.get(id);
    if (!p) {
      miss.add(id);
      continue;
    }
    const n: Marker = { id, x: p[0], y: p[1], rank: out.length + 1, ms: [m] };
    by.set(id, n);
    out.push(n);
  }
  return { markers: out, missing: miss.size };
}

/** 단지 무리의 범위 (없으면 null) */
export function markersBox(ms: { x: number; y: number }[]): Box | null {
  if (!ms.length) return null;
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const m of ms) {
    x0 = Math.min(x0, m.x);
    y0 = Math.min(y0, m.y);
    x1 = Math.max(x1, m.x);
    y1 = Math.max(y1, m.y);
  }
  return [x0, y0, x1, y1];
}

/** 누를 수 있는 것: 화면 자리, 반지름, 우선순위(높을수록 먼저) */
export interface Hit {
  kind: 'cx' | 'st';
  key: string;
  sx: number;
  sy: number;
  r: number;
  pri: number;
}

/** (x, y)를 눌렀을 때: 반지름 + slop 안에 든 것 중 우선순위가 높고 가까운 것 */
export function hitTest(hits: Hit[], x: number, y: number, slop: number): Hit | null {
  let best: Hit | null = null;
  let bd = Infinity;
  for (const h of hits) {
    const d = Math.hypot(h.sx - x, h.sy - y);
    if (d > h.r + slop) continue;
    if (!best || h.pri > best.pri || (h.pri === best.pri && d < bd)) {
      best = h;
      bd = d;
    }
  }
  return best;
}

// ---------- 이름표 ----------

export interface LabelReq {
  key: string;
  /** 점 자리(화면)와 점 반지름 */
  x: number;
  y: number;
  r: number;
  /** 글자 상자 크기 */
  w: number;
  h: number;
  pri: number;
  /** 점 없이 그 자리 가운데에 (구 이름 등) */
  center?: boolean;
}

export interface Placed {
  key: string;
  /** 글자 상자 왼쪽 위 */
  x: number;
  y: number;
  w: number;
  h: number;
}

const GRID = 64;

/** 꺾은선이 상자 안을 지나는지 (선분마다 Liang–Barsky로 자른다) */
export function lineCrosses(runs: Pts[], b: Box): boolean {
  for (const r of runs) {
    for (let i = 0; i + 3 < r.length; i += 2) {
      const x0 = r[i];
      const y0 = r[i + 1];
      const dx = r[i + 2] - x0;
      const dy = r[i + 3] - y0;
      let t0 = 0;
      let t1 = 1;
      let ok = true;
      for (const [p, q] of [
        [-dx, x0 - b[0]],
        [dx, b[2] - x0],
        [-dy, y0 - b[1]],
        [dy, b[3] - y0],
      ]) {
        if (p === 0) {
          if (q < 0) ok = false;
        } else {
          const t = q / p;
          if (p < 0) t0 = Math.max(t0, t);
          else t1 = Math.min(t1, t);
        }
        if (!ok || t0 > t1) {
          ok = false;
          break;
        }
      }
      if (ok) return true;
    }
  }
  return false;
}

/** 우선순위가 높은 것부터 점 오른쪽 → 왼쪽 → 위 → 아래 가운데 다른 이름표·막힌 곳과 겹치지 않고 화면 안인 자리에 둔다 */
/** 이름표를 놓지 않을 곳. 다섯째 값이 있으면 그 key의 이름표만은 겹쳐도 된다 (역 이름과 그 역의 노선별 점) */
export type Block = Box | [number, number, number, number, string];

export function placeLabels(reqs: LabelReq[], blocked: Block[], w: number, h: number): Placed[] {
  const cells = new Map<number, Block[]>();
  const key = (i: number, j: number) => i * 4096 + j;
  const add = (b: Block) => {
    for (let i = Math.floor(b[0] / GRID); i <= Math.floor(b[2] / GRID); i++)
      for (let j = Math.floor(b[1] / GRID); j <= Math.floor(b[3] / GRID); j++) {
        const k = key(i, j);
        const a = cells.get(k);
        if (a) a.push(b);
        else cells.set(k, [b]);
      }
  };
  const free = (b: Box, own: string) => {
    if (b[0] < 2 || b[1] < 2 || b[2] > w - 2 || b[3] > h - 2) return false;
    for (let i = Math.floor(b[0] / GRID); i <= Math.floor(b[2] / GRID); i++)
      for (let j = Math.floor(b[1] / GRID); j <= Math.floor(b[3] / GRID); j++)
        for (const o of cells.get(key(i, j)) ?? [])
          if (o[4] !== own && b[0] < o[2] && o[0] < b[2] && b[1] < o[3] && o[1] < b[3]) return false;
    return true;
  };
  for (const b of blocked) add(b);
  const out: Placed[] = [];
  const order = reqs.map((r, i) => [r, i] as const).sort((a, b) => b[0].pri - a[0].pri || a[1] - b[1]);
  for (const [r] of order) {
    const g = r.r + 3;
    const cands: [number, number][] = r.center
      ? [[r.x - r.w / 2, r.y - r.h / 2]]
      : [
          [r.x + g, r.y - r.h / 2],
          [r.x - g - r.w, r.y - r.h / 2],
          [r.x - r.w / 2, r.y - g - r.h],
          [r.x - r.w / 2, r.y + g],
        ];
    for (const [x, y] of cands) {
      const b: Box = [x, y, x + r.w, y + r.h];
      if (!free(b, r.key)) continue;
      add(b);
      out.push({ key: r.key, x, y, w: r.w, h: r.h });
      break;
    }
  }
  return out;
}

/** 카카오맵에서 그 자리를 여는 주소 (이름에 쉼표가 있으면 주소가 깨져 공백으로 바꾼다) */
export function kakaoMapUrl(name: string, lat: number, lon: number): string {
  return `https://map.kakao.com/link/map/${encodeURIComponent(name.replace(/,/g, ' '))},${lat.toFixed(6)},${lon.toFixed(6)}`;
}
