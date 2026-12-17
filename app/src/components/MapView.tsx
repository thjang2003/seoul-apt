// 지도 (v0.22~): 검색 결과 단지와 지하철 노선·역을 바탕 지도(구 경계·물·녹지·도로) 위에 캔버스로 그린다.
// 확대·축소: +/− 버튼, 두 손가락, Ctrl(⌘) + 휠(크게 보기에서는 휠만), 두 번 누르기. 옮기기: 마우스로 끌기, 두 손가락
// (크게 보기에서는 한 손가락). 단지·역을 누르면 아래에 설명 카드가 열린다.
// v0.24~: 컴퓨터에서 단지·역에 마우스를 올리기만 해도 옆에 짧은 설명(단지 이름·평형별 가격·내 기준 점수, 역 이름·노선)이 뜬다
// (2026-12-17 사용자 요청). 휴대폰은 지금처럼 누르면 카드.
// 바탕 지도는 Overture Maps 배포본(OpenStreetMap 기반, ODbL) → map/base.json (scripts/build_basemap_v1.py)
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from 'react';
import { loadMapRoads } from '../lib/data';
import {
  clamp,
  clampView,
  fitBox,
  hitTest,
  lineCrosses,
  lodIndex,
  LOD_TOL,
  markersBox,
  overlaps,
  panBy,
  pinchView,
  placeLabels,
  prepareRoads,
  scaleBar,
  simplifyShape,
  toScreen,
  viewBox,
  zoomAt,
  type BaseMap,
  type Block,
  type Box,
  type Hit,
  type LabelReq,
  type Layer,
  type Marker,
  type Pts,
  type Roads,
  type View,
} from '../lib/map';
import type { Meta } from '../lib/types';

/** 상세 지도에서 크게 표시할 이 단지 */
export interface MapFocus {
  id: string;
  name: string;
  x: number;
  y: number;
}

interface Props {
  meta: Meta;
  base: BaseMap;
  /** 검색 결과 단지 (정렬 순서) */
  markers: Marker[];
  /** 정렬 순서 앞에서부터 번호를 붙일 단지 수 */
  numbered: number;
  focus?: MapFocus | null;
  /** 노선으로 찾기: 고른 노선 id와 역에서 반경(m) */
  lineSel?: { ids: string[]; radius: number } | null;
  /** 구로 찾기: 고른 구 코드 */
  gus?: string[];
  /** list: 결과 지도, mini: 상세의 작은 지도 */
  variant: 'list' | 'mini';
  /** 단지를 눌렀을 때 카드 내용 */
  card: (id: string) => ReactNode;
  /** 단지에 마우스를 올렸을 때 짧은 설명 (v0.24~). 없으면 띄우지 않는다 */
  tip?: (id: string) => ReactNode;
  /** 화면 읽기 프로그램용 설명 */
  label: string;
}

// 배율(CSS px / m)에 따라 보이는 것: 작은 길·큰길·역 이름·단지 이름·구 이름
const S_MINOR = 0.065;
const S_PRIMARY = 0.02;
const S_ST_LABEL = 0.03;
const S_CX_LABEL = 0.12;
const S_GU_LABEL = 0.055;
const S_NB_LABEL = 0.035;
const S_MAX = 1.5;

const COLOR_VARS = {
  out: '--map-out',
  land: '--map-land',
  sel: '--map-sel',
  green: '--map-green',
  water: '--map-water',
  road: '--map-road',
  road2: '--map-road2',
  major: '--map-major',
  adm: '--map-adm',
  adm2: '--map-adm2',
  ink: '--ink',
  ink2: '--ink2',
  mute: '--mute',
  face: '--face',
  accent: '--accent',
} as const;
type Colors = Record<keyof typeof COLOR_VARS, string>;

function readColors(el: HTMLElement): Colors {
  const probe = document.createElement('span');
  probe.style.display = 'none';
  el.appendChild(probe);
  const out = {} as Colors;
  for (const [k, v] of Object.entries(COLOR_VARS) as [keyof Colors, string][]) {
    probe.style.color = `var(${v})`;
    out[k] = getComputedStyle(probe).color;
  }
  probe.remove();
  return out;
}

function addPts(p: Path2D, r: Pts, close: boolean) {
  p.moveTo(r[0], r[1]);
  for (let i = 2; i < r.length; i += 2) p.lineTo(r[i], r[i + 1]);
  if (close) p.closePath();
}

function shapesPath(shapes: Pts[][], tol: number, poly: boolean): Path2D {
  const p = new Path2D();
  for (const sh of shapes) {
    const s = simplifyShape(sh, tol, poly);
    if (s) for (const r of s) addPts(p, r, poly);
  }
  return p;
}

/** 역 이름과 지나는 노선 (누른 카드·마우스를 올린 설명) */
function StationLines({ st, lineNames }: { st: BaseMap['st'][number]; lineNames: Map<string, BaseMap['lines'][number]> }) {
  return (
    <div className="stcard">
      <b>{st.n}역</b>
      <span className="xls">
        {[...new Set(st.m.map((m) => m.line))].map((id) => (
          <span key={id} className="xl">
            <i className="ldot" style={{ background: lineNames.get(id)?.color }} aria-hidden="true" />
            {lineNames.get(id)?.name ?? id}
          </span>
        ))}
      </span>
    </div>
  );
}

/** 움직이는 동안 옮겨 그릴 선명한 그림 (v0.27~) */
interface Snap {
  cv: HTMLCanvasElement;
  v: View;
  w: number;
  h: number;
}

/** 선명하게 그린 캔버스를 snap 캔버스로 옮겨 둔다 */
function keepSnap(cv: HTMLCanvasElement, d: { v: View; w: number; h: number }, ref: { current: Snap | null }) {
  let sn = ref.current;
  if (!sn) {
    sn = { cv: document.createElement('canvas'), ...d };
    ref.current = sn;
  }
  if (sn.cv.width !== cv.width || sn.cv.height !== cv.height) {
    sn.cv.width = cv.width;
    sn.cv.height = cv.height;
  }
  const g = sn.cv.getContext('2d');
  if (!g) {
    ref.current = null;
    return;
  }
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.globalCompositeOperation = 'copy';
  g.drawImage(cv, 0, 0);
  g.globalCompositeOperation = 'source-over';
  sn.v = d.v;
  sn.w = d.w;
  sn.h = d.h;
}

/** 축척 막대 (왼쪽 아래, 화면 px. r = 캔버스 칸 ÷ 화면 px) */
function drawScale(ctx: CanvasRenderingContext2D, c: Colors, font: string, sb: { px: number; label: string }, h: number, r: number) {
  const bx = 12;
  const by = h - 14;
  ctx.setTransform(r, 0, 0, r, 0, 0);
  ctx.globalAlpha = 1;
  ctx.strokeStyle = c.ink;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(bx, by - 5);
  ctx.lineTo(bx, by);
  ctx.lineTo(bx + sb.px, by);
  ctx.lineTo(bx + sb.px, by - 5);
  ctx.stroke();
  ctx.font = `500 12px ${font}`;
  ctx.textBaseline = 'bottom';
  ctx.textAlign = 'left';
  ctx.fillStyle = c.ink;
  ctx.lineWidth = 3;
  ctx.strokeStyle = c.land;
  ctx.strokeText(sb.label, bx + 4, by - 4);
  ctx.fillText(sb.label, bx + 4, by - 4);
}

/** 같은 것을 같은 자리에서 가리키는지 */
const sameHit = (a: Hit | null, b: Hit | null) =>
  a === b || (a != null && b != null && a.kind === b.kind && a.key === b.key && a.sx === b.sx && a.sy === b.sy);

/** 말줄임: 글자 수가 n을 넘으면 자른다 */
const short = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + '…' : s);

export function MapView({ meta, base, markers, numbered, focus, lineSel, gus, variant, card, tip: tipOf, label }: Props) {
  const boxRef = useRef<HTMLDivElement>(null);
  const cvRef = useRef<HTMLCanvasElement>(null);
  const viewRef = useRef<View | null>(null);
  const sizeRef = useRef({ w: 0, h: 0 });
  const colorsRef = useRef<Colors | null>(null);
  const fontRef = useRef('sans-serif');
  const paths = useRef(new Map<string, Path2D>());
  const widths = useRef(new Map<string, number>());
  const hitsRef = useRef<Hit[]>([]);
  const raf = useRef(0);
  const drawRef = useRef<() => void>(() => {});
  /**
   * 손가락·휠로 움직이는 동안 (v0.27~): 마지막으로 선명하게 그린 그림(snap)을 지금 보기에 맞게 옮기고 키워 그리기만 한다.
   * 멈추거나(140ms) 손을 떼면, 오래 움직이면 400ms마다 선명하게 다시 그린다. 휴대폰에서 지도 전체를 매번 다시 그리면 손가락을 못 따라온다.
   */
  const gestRef = useRef(false);
  const snapRef = useRef<Snap | null>(null);
  /** 마지막으로 선명하게 그린 때 */
  const sharpAt = useRef(0);
  const fastRef = useRef<() => void>(() => {});
  const pauseTimer = useRef(0);
  const visLinesRef = useRef('');
  const [full, setFull] = useState(false);
  const [sel, setSel] = useState<Hit | null>(null);
  /** 마우스를 올린 것 (v0.24~). 그리기에서는 tipRef를 읽고, 마우스 자리는 mouseRef(끌거나 밖이면 null) */
  const [tip, setTip] = useState<Hit | null>(null);
  const tipRef = useRef<Hit | null>(null);
  const mouseRef = useRef<[number, number] | null>(null);
  const tipElRef = useRef<HTMLDivElement>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [roads, setRoads] = useState<Roads | null>(null);
  const [visLines, setVisLines] = useState('');
  const hintTimer = useRef(0);
  const settleTimer = useRef(0);
  const legendTimer = useRef(0);
  /** 이름표를 놓지 않을 곳: 버튼 묶음·출처 글 (화면 px, 크기를 잴 때 갱신) */
  const overlayRef = useRef<Box[]>([]);
  const ctlRef = useRef<HTMLDivElement>(null);
  const attrRef = useRef<HTMLDivElement>(null);
  const touchPan = full;

  const lineNames = useMemo(() => new Map(base.lines.map((l) => [l.id, l])), [base]);
  const byId = useMemo(() => new Map(markers.map((m) => [m.id, m])), [markers]);
  const selLines = useMemo(() => (lineSel ? new Set(lineSel.ids) : null), [lineSel]);
  const selGus = useMemo(() => new Set(gus ?? []), [gus]);
  const markerKey = useMemo(() => {
    let sx = 0;
    let sy = 0;
    for (const m of markers) {
      sx += m.x;
      sy += m.y;
    }
    return `${markers.length}:${sx}:${sy}:${focus?.id ?? ''}`;
  }, [markers, focus]);

  const limits = useCallback(() => {
    const { w, h } = sizeRef.current;
    const sMin = Math.min(w / base.size[0], h / base.size[1]) * 0.9;
    return { sMin, sMax: S_MAX };
  }, [base]);

  /** 보일 범위: 결과 단지 전체(상세는 이 단지 둘레 약 2.4km) */
  const homeView = useCallback((): View => {
    const { w, h } = sizeRef.current;
    const { sMin, sMax } = limits();
    if (focus) return { cx: focus.x, cy: focus.y, s: clamp(Math.min(w, h) / 2400, sMin, sMax) };
    const b = markersBox(markers) ?? base.seoul;
    // 오른쪽 버튼 묶음(약 52px)을 뺀 자리에 맞추고 그만큼 가운데를 옮긴다
    const v = fitBox(b, Math.max(w - 52, w * 0.6), h, 28, sMin, 0.25, 1500);
    return { ...v, cx: v.cx + (w - Math.max(w - 52, w * 0.6)) / 2 / v.s };
  }, [focus, markers, base, limits]);

  const showHint = useCallback((t: string) => {
    setHint(t);
    window.clearTimeout(hintTimer.current);
    hintTimer.current = window.setTimeout(() => setHint(null), 1800);
  }, []);

  // ---------- 그리기 ----------
  const pathOf = useCallback((key: string, make: () => Path2D) => {
    let p = paths.current.get(key);
    if (!p) {
      p = make();
      paths.current.set(key, p);
    }
    return p;
  }, []);

  const drawLayer = useCallback(
    (ctx: CanvasRenderingContext2D, name: string, layer: Layer, lod: number, vb: Box, fill: boolean) => {
      const tol = LOD_TOL[lod];
      const poly = layer.kind === 'poly';
      const vis: number[] = [];
      layer.buckets.forEach((b, i) => {
        if (overlaps(b.b, vb)) vis.push(i);
      });
      if (!vis.length) return;
      if (vis.length > layer.buckets.length * 0.5) {
        const p = pathOf(`${name}|*|${lod}`, () => {
          const all = new Path2D();
          layer.buckets.forEach((b) => all.addPath(shapesPath(b.shapes, tol, poly)));
          return all;
        });
        if (fill) ctx.fill(p, 'evenodd');
        else ctx.stroke(p);
        return;
      }
      for (const i of vis) {
        const p = pathOf(`${name}|${i}|${lod}`, () => shapesPath(layer.buckets[i].shapes, tol, poly));
        if (fill) ctx.fill(p, 'evenodd');
        else ctx.stroke(p);
      }
    },
    [pathOf],
  );

  const textW = useCallback((ctx: CanvasRenderingContext2D, font: string, t: string) => {
    const k = font + '|' + t;
    let v = widths.current.get(k);
    if (v == null) {
      ctx.font = font;
      v = ctx.measureText(t).width;
      widths.current.set(k, v);
    }
    return v;
  }, []);

  /** 마우스 자리에서 가리킨 것을 다시 찾는다 (마지막으로 그린 점 자리 기준). 가리킨 것이 바뀌었으면 true(고리를 다시 그림) */
  const reHover = useCallback((): boolean => {
    const p = mouseRef.current;
    const hv = p ? hitTest(hitsRef.current, p[0], p[1], 4) : null;
    const prev = tipRef.current;
    if (sameHit(hv, prev)) return false;
    tipRef.current = hv;
    setTip(hv);
    const cv = cvRef.current;
    if (cv) cv.style.cursor = hv ? 'pointer' : '';
    return hv?.kind !== prev?.kind || hv?.key !== prev?.key;
  }, []);

  const draw = useCallback(() => {
    raf.current = 0;
    const cv = cvRef.current;
    const v = viewRef.current;
    const c = colorsRef.current;
    const { w, h } = sizeRef.current;
    if (!cv || !v || !c || !w || !h) return;
    // 화면 배율은 2까지만 (3이면 칸 수가 2.25배라 그리기가 무겁고, 지도에서는 차이가 작다, v0.27~)
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const W = Math.round(w * dpr);
    const H = Math.round(h * dpr);
    if (cv.width !== W || cv.height !== H) {
      cv.width = W;
      cv.height = H;
    }
    const ctx = cv.getContext('2d');
    if (!ctx) return;
    const vb = viewBox(v, w, h);
    const lod = lodIndex(1 / v.s);
    const z = clamp(Math.log2(v.s / 0.01), 0, 7);
    const u = 1 / v.s;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 1;
    ctx.fillStyle = c.out;
    ctx.fillRect(0, 0, w, h);

    // 평면 좌표로 그리기 (선 굵기는 화면 px ÷ 배율)
    const k = v.s * dpr;
    ctx.setTransform(k, 0, 0, k, dpr * (w / 2 - v.cx * v.s), dpr * (h / 2 - v.cy * v.s));
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.fillStyle = c.land;
    ctx.fill(
      pathOf('land', () => {
        const p = new Path2D();
        for (const g of base.gu) for (const f of g.f) for (const r of f) addPts(p, r, true);
        return p;
      }),
      'evenodd',
    );
    if (selGus.size) {
      const key = [...selGus].sort().join(',');
      ctx.fillStyle = c.sel;
      ctx.fill(
        pathOf('gus|' + key, () => {
          const p = new Path2D();
          for (const g of base.gu) if (g.c && selGus.has(g.c)) for (const f of g.f) for (const r of f) addPts(p, r, true);
          return p;
        }),
        'evenodd',
      );
    }
    ctx.fillStyle = c.green;
    drawLayer(ctx, 'green', base.green, lod, vb, true);
    ctx.fillStyle = c.water;
    drawLayer(ctx, 'water', base.water, lod, vb, true);
    ctx.strokeStyle = c.water;
    ctx.lineWidth = (0.8 + 0.3 * z) * u;
    drawLayer(ctx, 'stream', base.stream, lod, vb, false);
    if (v.s >= S_MINOR && roads) {
      ctx.strokeStyle = c.road2;
      ctx.lineWidth = (0.4 + 0.25 * z) * u;
      drawLayer(ctx, 'road-t', roads.t, lod, vb, false);
      ctx.lineWidth = (0.5 + 0.3 * z) * u;
      drawLayer(ctx, 'road-s', roads.s, lod, vb, false);
    }
    if (v.s >= S_PRIMARY) {
      ctx.strokeStyle = c.road;
      ctx.lineWidth = (0.6 + 0.35 * z) * u;
      drawLayer(ctx, 'road-p', base.roadP, lod, vb, false);
    }
    // 길은 회색만 쓴다: 색은 지하철 노선에 남겨 둔다 (9호선·수인분당선처럼 노란·베이지 노선과 헷갈리지 않게)
    ctx.strokeStyle = c.major;
    ctx.lineWidth = (0.8 + 0.4 * z) * u;
    drawLayer(ctx, 'road-m', base.roadM, lod, vb, false);
    // 행정 경계: 이웃 시끼리·구 사이는 옅게, 서울 바깥 경계는 진하게
    const admPath = (key: 'o' | 'g' | 'n') =>
      pathOf('adm|' + key, () => {
        const p = new Path2D();
        for (const r of base.adm[key]) addPts(p, r, false);
        return p;
      });
    ctx.strokeStyle = c.adm2;
    ctx.lineWidth = u;
    ctx.stroke(admPath('n'));
    ctx.stroke(admPath('g'));
    ctx.strokeStyle = c.adm;
    ctx.lineWidth = 1.6 * u;
    ctx.stroke(admPath('o'));
    // 노선으로 찾기: 고른 노선 역에서 반경 안 (노선마다 한 번에 칠해 겹쳐도 진해지지 않음)
    if (lineSel && selLines) {
      ctx.globalAlpha = 0.13;
      for (const ln of base.lines) {
        if (!selLines.has(ln.id)) continue;
        ctx.fillStyle = ln.color;
        ctx.fill(
          pathOf(`ring|${ln.id}|${lineSel.radius}`, () => {
            const p = new Path2D();
            for (const s of base.st)
              for (const m of s.m)
                if (m.line === ln.id) {
                  p.moveTo(m.x + lineSel.radius, m.y);
                  p.arc(m.x, m.y, lineSel.radius, 0, Math.PI * 2);
                }
            return p;
          }),
        );
      }
      ctx.globalAlpha = 1;
    }
    // 지하철 노선
    const lw = Math.min(1.6 + 0.5 * z, 5);
    for (const pass of [0, 1]) {
      for (const ln of base.lines) {
        const on = !selLines || selLines.has(ln.id);
        if ((pass === 1) !== (on && selLines != null)) continue;
        ctx.globalAlpha = on ? 1 : 0.28;
        ctx.strokeStyle = ln.color;
        ctx.lineWidth = (selLines && on ? lw * 1.35 : lw) * u;
        ctx.stroke(
          pathOf('line|' + ln.id, () => {
            const p = new Path2D();
            for (const r of ln.p) addPts(p, r, false);
            return p;
          }),
        );
      }
    }
    ctx.globalAlpha = 1;

    // ---------- 화면 좌표로 그리기: 역·단지·이름표·축척 ----------
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const hits: Hit[] = [];
    const reqs: LabelReq[] = [];
    // 축척 막대 자리 (막대는 맨 나중에 그린다)
    const sb = scaleBar(v.s, Math.min(110, w / 4));
    const blocked: Block[] = [...overlayRef.current, [0, h - 34, 12 + Math.max(sb.px, 40) + 6, h]];
    const font = fontRef.current;
    const fSt = `500 12px ${font}`;
    const fCx = `600 12px ${font}`;
    const fGu = `600 13px ${font}`;
    const fNb = `500 12px ${font}`;
    const margin = 40 / v.s;
    const inView = (x: number, y: number) => x >= vb[0] - margin && x <= vb[2] + margin && y >= vb[1] - margin && y <= vb[3] + margin;
    // 범례에 넣을 노선: 화면 안을 지나는 노선만 (역 하나 없이 지나가는 구간도)
    const vis = new Set<string>();
    for (const ln of base.lines) if (lineCrosses(ln.p, vb)) vis.add(ln.id);
    // 역
    const rSt = Math.min(1.7 + 0.45 * z, 5);
    for (const s of base.st) {
      const xfer = new Set(s.m.map((m) => m.line)).size > 1;
      let shown = false;
      let lx = 0;
      let ly = 0;
      let onSel = false;
      for (const m of s.m) {
        if (!inView(m.x, m.y)) continue;
        if (m.x >= vb[0] && m.x <= vb[2] && m.y >= vb[1] && m.y <= vb[3]) vis.add(m.line);
        const on = !selLines || selLines.has(m.line);
        onSel ||= selLines != null && selLines.has(m.line);
        const [sx, sy] = toScreen(v, w, h, m.x, m.y);
        ctx.globalAlpha = on ? 1 : 0.45;
        ctx.beginPath();
        ctx.arc(sx, sy, xfer ? rSt + 0.8 : rSt, 0, Math.PI * 2);
        ctx.fillStyle = c.face;
        ctx.fill();
        ctx.lineWidth = xfer ? 1.6 : 1.3;
        ctx.strokeStyle = xfer ? c.ink : (lineNames.get(m.line)?.color ?? c.ink);
        ctx.stroke();
        // 역 이름이 보일 만큼 확대하면 단지 이름표가 역 점을 덮지 않게 한다 (그 역 이름은 예외)
        if (v.s >= S_ST_LABEL) {
          const rr = rSt + 2;
          blocked.push([sx - rr, sy - rr, sx + rr, sy + rr, 'st|' + s.n]);
        }
        if (!shown) {
          shown = true;
          lx = sx;
          ly = sy;
        }
      }
      ctx.globalAlpha = 1;
      if (!shown) continue;
      hits.push({ kind: 'st', key: s.n, sx: lx, sy: ly, r: rSt + 2, pri: 1 });
      if (v.s >= S_ST_LABEL) {
        const t = s.n;
        reqs.push({ key: 'st|' + s.n, x: lx, y: ly, r: rSt + 1, w: textW(ctx, fSt, t) + 2, h: 15, pri: xfer ? 3 : onSel ? 2.5 : 2 });
      }
    }
    // 결과 단지
    const rDot = 4;
    const visM = markers.filter((m) => inView(m.x, m.y));
    const plain = visM.filter((m) => m.rank > numbered && m.id !== focus?.id);
    const batch = plain.length > 600;
    if (batch) {
      const ring = new Path2D();
      const dot = new Path2D();
      for (const m of plain) {
        const [sx, sy] = toScreen(v, w, h, m.x, m.y);
        ring.moveTo(sx + rDot + 1.5, sy);
        ring.arc(sx, sy, rDot + 1.5, 0, Math.PI * 2);
        dot.moveTo(sx + rDot, sy);
        dot.arc(sx, sy, rDot, 0, Math.PI * 2);
      }
      ctx.fillStyle = c.face;
      ctx.fill(ring);
      ctx.fillStyle = c.accent;
      ctx.fill(dot);
    }
    for (let i = plain.length - 1; i >= 0; i--) {
      const m = plain[i];
      const [sx, sy] = toScreen(v, w, h, m.x, m.y);
      if (!batch) {
        ctx.beginPath();
        ctx.arc(sx, sy, rDot + 1.5, 0, Math.PI * 2);
        ctx.fillStyle = c.face;
        ctx.fill();
        ctx.beginPath();
        ctx.arc(sx, sy, rDot, 0, Math.PI * 2);
        ctx.fillStyle = c.accent;
        ctx.fill();
      }
      hits.push({ kind: 'cx', key: m.id, sx, sy, r: rDot + 2, pri: 2 });
      if (v.s >= S_CX_LABEL && i < 120) {
        const t = short(m.ms[0].u.nm, 12);
        reqs.push({ key: 'cx|' + m.id, x: sx, y: sy, r: rDot + 1, w: textW(ctx, fCx, t) + 2, h: 15, pri: 4 - m.rank / 1e5 });
      }
    }
    // 번호 붙인 단지 (1번이 맨 위)
    const top = visM.filter((m) => m.rank <= numbered && m.id !== focus?.id).sort((a, b) => b.rank - a.rank);
    const rNo = 10;
    const noMark = (sx: number, sy: number, rank: number) => {
      ctx.beginPath();
      ctx.arc(sx, sy, rNo + 2, 0, Math.PI * 2);
      ctx.fillStyle = c.face;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(sx, sy, rNo, 0, Math.PI * 2);
      ctx.fillStyle = c.accent;
      ctx.fill();
      // 주황 바탕 위 번호는 어두운 글자 (흰 글자는 대비 3:1 안팎이라 읽기 어렵다)
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = '#111';
      ctx.font = `700 ${rank >= 10 ? 11 : 12}px ${font}`;
      ctx.fillText(String(rank), sx, sy + 0.5);
    };
    for (const m of top) {
      const [sx, sy] = toScreen(v, w, h, m.x, m.y);
      noMark(sx, sy, m.rank);
      blocked.push([sx - rNo - 2, sy - rNo - 2, sx + rNo + 2, sy + rNo + 2]);
      hits.push({ kind: 'cx', key: m.id, sx, sy, r: rNo + 2, pri: 3 });
      if (v.s >= S_CX_LABEL) {
        const t = short(m.ms[0].u.nm, 12);
        reqs.push({ key: 'cx|' + m.id, x: sx, y: sy, r: rNo + 1, w: textW(ctx, fCx, t) + 2, h: 15, pri: 5 - m.rank / 1e5 });
      }
    }
    // 이 단지 (상세)
    if (focus && inView(focus.x, focus.y)) {
      const [sx, sy] = toScreen(v, w, h, focus.x, focus.y);
      ctx.beginPath();
      ctx.arc(sx, sy, 11, 0, Math.PI * 2);
      ctx.fillStyle = c.face;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(sx, sy, 9, 0, Math.PI * 2);
      ctx.fillStyle = c.ink;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(sx, sy, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = c.accent;
      ctx.fill();
      blocked.push([sx - 11, sy - 11, sx + 11, sy + 11]);
      hits.push({ kind: 'cx', key: focus.id, sx, sy, r: 12, pri: 4 });
      const t = short(focus.name, 16);
      reqs.push({ key: 'cx|' + focus.id, x: sx, y: sy, r: 11, w: textW(ctx, fCx, t) + 2, h: 15, pri: 9 });
    }
    // 누른 것 표시
    if (sel) {
      const at =
        sel.kind === 'cx'
          ? (byId.get(sel.key) ?? (focus?.id === sel.key ? focus : null))
          : base.st.find((s) => s.n === sel.key)?.m[0];
      if (at && inView(at.x, at.y)) {
        const [sx, sy] = toScreen(v, w, h, at.x, at.y);
        ctx.beginPath();
        ctx.arc(sx, sy, sel.kind === 'cx' && sel.pri >= 3 ? 15 : 9, 0, Math.PI * 2);
        ctx.lineWidth = 2;
        ctx.strokeStyle = c.ink;
        ctx.stroke();
      }
    }
    // 마우스를 올린 것 (v0.24~): 겹친 점 사이에서도 보이게 맨 위에 다시 그리고 고리를 두른다 (누른 것과 같으면 그대로)
    const hv = tipRef.current;
    if (hv && !(sel && sel.kind === hv.kind && sel.key === hv.key)) {
      let at: { x: number; y: number } | null | undefined = null;
      if (hv.kind === 'cx') at = byId.get(hv.key) ?? (focus?.id === hv.key ? focus : null);
      else at = base.st.find((s) => s.n === hv.key)?.m.find((m) => inView(m.x, m.y));
      if (at && inView(at.x, at.y)) {
        const [sx, sy] = toScreen(v, w, h, at.x, at.y);
        const mk = hv.kind === 'cx' ? byId.get(hv.key) : undefined;
        if (mk && mk.rank <= numbered && mk.id !== focus?.id) noMark(sx, sy, mk.rank);
        else if (mk && mk.id !== focus?.id) {
          ctx.beginPath();
          ctx.arc(sx, sy, rDot + 3, 0, Math.PI * 2);
          ctx.fillStyle = c.face;
          ctx.fill();
          ctx.beginPath();
          ctx.arc(sx, sy, rDot + 1.5, 0, Math.PI * 2);
          ctx.fillStyle = c.accent;
          ctx.fill();
        }
        ctx.beginPath();
        ctx.arc(sx, sy, hv.kind === 'st' ? rSt + 4 : hv.pri >= 3 ? 15 : 9, 0, Math.PI * 2);
        ctx.lineWidth = 2;
        ctx.strokeStyle = c.ink;
        ctx.stroke();
      }
    }
    // 구·이웃 시 이름 (멀리서 볼 때)
    if (v.s < S_GU_LABEL)
      for (const g of base.gu) {
        if (!inView(g.l[0], g.l[1])) continue;
        const [sx, sy] = toScreen(v, w, h, g.l[0], g.l[1]);
        reqs.push({ key: 'gu|' + g.n, x: sx, y: sy, r: 0, w: textW(ctx, fGu, g.n) + 2, h: 16, pri: 1.5, center: true });
      }
    if (v.s < S_NB_LABEL)
      for (const g of base.nb) {
        if (!inView(g.l[0], g.l[1])) continue;
        const [sx, sy] = toScreen(v, w, h, g.l[0], g.l[1]);
        reqs.push({ key: 'nb|' + g.n, x: sx, y: sy, r: 0, w: textW(ctx, fNb, g.n) + 2, h: 15, pri: 0.5, center: true });
      }
    // 이름표: 바탕색 테두리를 둘러 선 위에서도 읽히게
    const placed = placeLabels(reqs, blocked, w, h);
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 3;
    ctx.strokeStyle = c.land;
    for (const p of placed) {
      const [kind, name] = [p.key.slice(0, 2), p.key.slice(3)];
      let t = name;
      if (kind === 'cx') {
        const m = byId.get(name);
        t = short(m ? m.ms[0].u.nm : (focus?.name ?? name), focus?.id === name ? 16 : 12);
        ctx.font = fCx;
        ctx.fillStyle = c.ink;
      } else if (kind === 'st') {
        ctx.font = fSt;
        ctx.fillStyle = c.ink2;
      } else if (kind === 'gu') {
        ctx.font = fGu;
        ctx.fillStyle = c.ink2;
      } else {
        ctx.font = fNb;
        ctx.fillStyle = c.mute;
      }
      ctx.strokeText(t, p.x + 1, p.y + p.h / 2);
      ctx.fillText(t, p.x + 1, p.y + p.h / 2);
    }
    // 움직일 때 옮겨 그릴 그림은 축척 막대를 그리기 전에 떠 둔다 (막대는 화면에 붙어 있어야 해서, v0.27~)
    keepSnap(cv, { v, w, h }, snapRef);
    drawScale(ctx, c, font, sb, h, dpr);
    hitsRef.current = hits;
    // 확대·옮기기로 점이 움직였으면 마우스 아래 것을 다시 찾는다 (바뀌었으면 고리를 한 번 더 그림)
    if ((mouseRef.current || tipRef.current) && reHover()) raf.current = requestAnimationFrame(() => drawRef.current());
    const vk = [...vis].sort().join(',');
    if (vk !== visLinesRef.current) {
      visLinesRef.current = vk;
      window.clearTimeout(legendTimer.current);
      legendTimer.current = window.setTimeout(() => setVisLines(visLinesRef.current), 250);
    }
    // 지금 보기 (화면 확인용: 배율, 가운데)
    cv.dataset.view = `${v.s.toPrecision(5)},${Math.round(v.cx)},${Math.round(v.cy)}`;
    sharpAt.current = performance.now();
  }, [base, roads, markers, byId, numbered, focus, lineSel, selLines, selGus, sel, lineNames, drawLayer, pathOf, textW, reHover]);
  drawRef.current = draw;

  /** 움직이는 동안: snap을 지금 보기에 맞게 옮겨 그린다 (드러난 가장자리는 서울 안이면 땅 색) */
  const drawFast = useCallback(() => {
    raf.current = 0;
    const cv = cvRef.current;
    const v = viewRef.current;
    const c = colorsRef.current;
    const sn = snapRef.current;
    const { w, h } = sizeRef.current;
    const ctx = cv?.getContext('2d');
    if (!cv || !v || !c || !sn || !ctx || sn.w !== w || sn.h !== h || sn.cv.width !== cv.width || sn.cv.height !== cv.height) {
      drawRef.current();
      return;
    }
    const r = cv.width / w;
    const k = v.s / sn.v.s;
    const tx = (w / 2) * (1 - k) + (sn.v.cx - v.cx) * v.s;
    const ty = (h / 2) * (1 - k) + (sn.v.cy - v.cy) * v.s;
    const vb = viewBox(v, w, h);
    const sb = base.seoul;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.fillStyle = vb[0] >= sb[0] && vb[1] >= sb[1] && vb[2] <= sb[2] && vb[3] <= sb[3] ? c.land : c.out;
    ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.imageSmoothingEnabled = true;
    ctx.setTransform(k, 0, 0, k, tx * r, ty * r);
    ctx.drawImage(sn.cv, 0, 0);
    drawScale(ctx, c, fontRef.current, scaleBar(v.s, Math.min(110, w / 4)), h, r);
  }, [base]);
  fastRef.current = drawFast;

  /** 다음 화면 새로 고침 때 한 번 그린다 (움직이는 중이면 가볍게, 400ms마다는 선명하게) */
  const request = useCallback(() => {
    if (raf.current) return;
    raf.current = requestAnimationFrame(() => {
      if (gestRef.current && snapRef.current && performance.now() - sharpAt.current < 400) fastRef.current();
      else drawRef.current();
    });
  }, []);

  /** 움직이기 시작 (snap은 선명하게 그릴 때마다 떠 두므로 첫 화면부터 가볍게 그린다) */
  const gestStart = useCallback(() => {
    window.clearTimeout(pauseTimer.current);
    if (gestRef.current) return;
    gestRef.current = true;
    sharpAt.current = performance.now();
  }, []);
  /** 움직이는 중: 잠깐 멈추면 선명하게 */
  const gestMove = useCallback(() => {
    window.clearTimeout(pauseTimer.current);
    pauseTimer.current = window.setTimeout(() => {
      sharpAt.current = 0;
      request();
    }, 140);
  }, [request]);
  /** 손을 뗌: 선명하게 */
  const gestEnd = useCallback(() => {
    window.clearTimeout(pauseTimer.current);
    if (!gestRef.current) return;
    gestRef.current = false;
    request();
  }, [request]);

  const setView = useCallback(
    (v: View) => {
      viewRef.current = clampView(v, [0, 0, base.size[0], base.size[1]]);
      request();
    },
    [base, request],
  );

  // 확대하면 작은 길을 받는다
  const wantRoads = useRef(false);
  const maybeRoads = useCallback(() => {
    const v = viewRef.current;
    if (!v || v.s < S_MINOR || wantRoads.current) return;
    wantRoads.current = true;
    loadMapRoads().then(
      (f) => setRoads(prepareRoads(f)),
      () => {
        wantRoads.current = false;
      },
    );
  }, []);

  // 바탕 지도가 바뀌면 그려 둔 경로를 버린다
  useEffect(() => {
    paths.current = new Map();
  }, [base, roads]);

  // 크기·색
  useLayoutEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const read = () => {
      const r = box.getBoundingClientRect();
      const first = sizeRef.current.w === 0;
      sizeRef.current = { w: Math.round(r.width), h: Math.round(r.height) };
      overlayRef.current = [ctlRef.current, attrRef.current]
        .filter((e): e is HTMLDivElement => e != null)
        .map((e) => {
          const o = e.getBoundingClientRect();
          return [o.left - r.left - 4, o.top - r.top - 4, o.right - r.left + 4, o.bottom - r.top + 4] as Box;
        });
      if (first || !viewRef.current) viewRef.current = homeView();
      maybeRoads();
      request();
    };
    const colors = () => {
      colorsRef.current = readColors(box);
      fontRef.current = getComputedStyle(document.body).fontFamily || 'sans-serif';
      widths.current = new Map();
      request();
    };
    colors();
    read();
    const ro = new ResizeObserver(read);
    ro.observe(box);
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    mq.addEventListener('change', colors);
    const mo = new MutationObserver(colors);
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class', 'style'] });
    return () => {
      ro.disconnect();
      mq.removeEventListener('change', colors);
      mo.disconnect();
    };
    // homeView는 처음 크기를 잴 때만 쓴다 (결과가 바뀌어 다시 맞추는 것은 아래 markerKey 효과)
  }, [request, maybeRoads]);

  // 결과가 바뀌면 다시 맞춘다
  useEffect(() => {
    if (!sizeRef.current.w) return;
    viewRef.current = homeView();
    setSel(null);
    maybeRoads();
    request();
  }, [markerKey]);

  // 그릴 내용(결과·고른 것·작은 길 등)이 바뀌면 다시 그린다
  useEffect(() => {
    request();
  }, [draw, request]);

  useEffect(
    () => () => {
      cancelAnimationFrame(raf.current);
      window.clearTimeout(hintTimer.current);
      window.clearTimeout(settleTimer.current);
      window.clearTimeout(legendTimer.current);
      window.clearTimeout(pauseTimer.current);
    },
    [],
  );


  // 크게 보기: 화면 전체, 페이지 스크롤 막기, Esc로 닫기
  useEffect(() => {
    if (!full) return;
    const prev = document.documentElement.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setFull(false);
    };
    window.addEventListener('keydown', onKey);
    return () => {
      document.documentElement.style.overflow = prev;
      window.removeEventListener('keydown', onKey);
    };
  }, [full]);

  // ---------- 손가락·마우스 ----------
  // 손가락은 터치 이벤트로 받는다 (v0.27~). 포인터 이벤트만 쓰면 브라우저가 두 손가락 움직임을 페이지 스크롤·확대로 가져가
  // 지도가 멈추는 일이 있었다(특히 아이폰). 터치 이벤트에서는 지도가 쓰는 손짓만 preventDefault로 막는다:
  // 두 손가락은 언제나, 한 손가락은 "크게"(화면 전체)에서만. 작은 지도에서 한 손가락은 페이지를 넘기고, 그렇게 시작한 손짓은
  // 손가락을 모두 뗄 때까지 페이지 몫이다(중간에 두 번째 손가락이 닿아도 지도를 움직이지 않는다). 마우스·펜은 포인터 이벤트.
  useEffect(() => {
    const cv = cvRef.current;
    if (!cv) return;
    type Kind = 'mouse' | 'pen' | 'touch';
    const pts = new Map<number, [number, number]>();
    // 이번 손짓: 시작 보기, 손가락 자리, 손가락 수, 움직였는지, 손가락 둘 이상이었는지(그러면 누르기가 아님)
    let start: { v: View; a: [number, number]; b?: [number, number]; n: number; moved: boolean; multi: boolean } | null = null;
    let lastTap = { t: 0, x: 0, y: 0 };
    let warned = false;
    /** 페이지 스크롤로 시작한 손짓 (손가락을 모두 뗄 때까지) */
    let paged = false;
    const local = (e: { clientX: number; clientY: number }): [number, number] => {
      const r = cv.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    };
    const restart = () => {
      const arr = [...pts.values()];
      const v = viewRef.current;
      start =
        v && arr.length
          ? { v, a: arr[0], b: arr[1], n: arr.length, moved: start?.moved ?? false, multi: (start?.multi ?? false) || arr.length > 1 }
          : null;
    };
    const down = (id: number, p: [number, number]) => {
      // 끄는 동안은 마우스를 올린 설명을 숨긴다
      if (mouseRef.current) {
        mouseRef.current = null;
        if (reHover()) request();
      }
      pts.set(id, p);
      if (pts.size === 1) start = null;
      restart();
    };
    /** 자리를 옮긴다. 지도가 이 움직임을 썼으면 true */
    const move = (moves: [number, [number, number]][], kind: Kind): boolean => {
      let mine = false;
      for (const [id, p] of moves)
        if (pts.has(id)) {
          pts.set(id, p);
          mine = true;
        }
      if (!mine || !start || paged) return false;
      const arr = [...pts.values()];
      const { w, h } = sizeRef.current;
      const { sMin, sMax } = limits();
      if (arr.length >= 2 && start.b) {
        start.moved = true;
        gestStart();
        setView(pinchView(start.v, w, h, start.a, start.b, arr[0], arr[1], sMin, sMax));
        gestMove();
        return true;
      }
      const dx = arr[0][0] - start.a[0];
      const dy = arr[0][1] - start.a[1];
      if (!start.moved && Math.hypot(dx, dy) < 6) return touchPan || kind === 'mouse';
      if (kind !== 'mouse' && !touchPan) {
        // 작은 지도에서 한 손가락은 페이지를 넘긴다 (가로로 끌면 알려 준다)
        start.moved = true;
        paged = kind === 'touch';
        if (!warned && Math.abs(dx) > Math.abs(dy)) {
          warned = true;
          showHint('두 손가락으로 움직이거나 "크게"를 누르세요');
        }
        return false;
      }
      start.moved = true;
      gestStart();
      setView(panBy(start.v, dx, dy));
      gestMove();
      return true;
    };
    const up = (id: number, ended: boolean, kind: Kind) => {
      const p = pts.get(id);
      if (!p) return;
      pts.delete(id);
      const tap = ended && start != null && !start.moved && !start.multi && pts.size === 0;
      if (tap) {
        const now = performance.now();
        const v = viewRef.current;
        if (v && now - lastTap.t < 320 && Math.hypot(p[0] - lastTap.x, p[1] - lastTap.y) < 24) {
          const { w, h } = sizeRef.current;
          const { sMin, sMax } = limits();
          setView(zoomAt(v, w, h, p[0], p[1], 2, sMin, sMax));
          lastTap = { t: 0, x: 0, y: 0 };
          maybeRoads();
        } else {
          lastTap = { t: now, x: p[0], y: p[1] };
          const hit = hitTest(hitsRef.current, p[0], p[1], kind === 'mouse' ? 4 : 12);
          setSel(hit);
          request();
        }
      }
      if (pts.size) restart();
      else {
        start = null;
        warned = false;
        paged = false;
        gestEnd();
        maybeRoads();
      }
      // 마우스를 놓으면 그 자리 설명을 다시 찾는다
      if (kind === 'mouse' && ended) {
        mouseRef.current = p;
        if (reHover()) request();
      }
    };

    // 마우스·펜 (손가락은 아래 터치 이벤트에서)
    const onDown = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return;
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      cv.setPointerCapture(e.pointerId);
      down(e.pointerId, local(e));
    };
    const onMove = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return;
      // 마우스를 올리기만 했을 때 (단추를 누르지 않음): 가리킨 단지·역 설명 (v0.24~)
      if (e.pointerType === 'mouse' && !pts.size) {
        mouseRef.current = local(e);
        if (reHover()) request();
        return;
      }
      move([[e.pointerId, local(e)]], e.pointerType === 'mouse' ? 'mouse' : 'pen');
    };
    const onUp = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return;
      up(e.pointerId, e.type === 'pointerup', e.pointerType === 'mouse' ? 'mouse' : 'pen');
    };
    const onLeave = (e: PointerEvent) => {
      if (e.pointerType !== 'mouse' || pts.size) return;
      mouseRef.current = null;
      if (reHover()) request();
    };

    // 손가락 (포인터 번호와 겹치지 않게 번호를 옮긴다)
    const tid = (t: Touch) => 1e6 + t.identifier;
    const onTouchStart = (e: TouchEvent) => {
      for (const t of Array.from(e.changedTouches)) down(tid(t), local(t));
      if (!paged && (touchPan || pts.size >= 2) && e.cancelable) e.preventDefault();
    };
    const onTouchMove = (e: TouchEvent) => {
      const used = move(
        Array.from(e.changedTouches).map((t) => [tid(t), local(t)] as [number, [number, number]]),
        'touch',
      );
      if (!paged && (used || touchPan || pts.size >= 2) && e.cancelable) e.preventDefault();
    };
    const onTouchEnd = (e: TouchEvent) => {
      for (const t of Array.from(e.changedTouches)) up(tid(t), e.type === 'touchend', 'touch');
      // 크게 보기에서는 누른 뒤 따라오는 마우스 흉내·클릭을 막는다
      if (touchPan && e.cancelable) e.preventDefault();
    };
    // 아이폰 Safari의 두 손가락 확대(페이지 확대)를 막는다 (표준이 아닌 gesture 이벤트)
    const onGesture = (e: Event) => e.preventDefault();

    const onWheel = (e: WheelEvent) => {
      if (!touchPan && !(e.ctrlKey || e.metaKey)) {
        showHint('Ctrl(⌘) + 휠로 확대·축소합니다');
        return;
      }
      e.preventDefault();
      const v = viewRef.current;
      if (!v) return;
      const [x, y] = local(e);
      const { w, h } = sizeRef.current;
      const { sMin, sMax } = limits();
      // 마우스 휠 한 칸(약 100px)은 약 1.5배, 터치패드 벌리기(작은 값이 잇달아 옴)는 부드럽게
      const dy = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaMode === 2 ? e.deltaY * 400 : e.deltaY;
      const f = clamp(Math.exp(-dy * (Math.abs(dy) >= 50 ? 0.004 : 0.012)), 0.5, 2);
      setHint(null);
      gestStart();
      setView(zoomAt(v, w, h, x, y, f, sMin, sMax));
      window.clearTimeout(settleTimer.current);
      settleTimer.current = window.setTimeout(() => {
        gestEnd();
        maybeRoads();
      }, 160);
    };
    const opt = { passive: false } as const;
    cv.addEventListener('pointerdown', onDown);
    cv.addEventListener('pointermove', onMove);
    cv.addEventListener('pointerup', onUp);
    cv.addEventListener('pointercancel', onUp);
    cv.addEventListener('pointerleave', onLeave);
    cv.addEventListener('touchstart', onTouchStart, opt);
    cv.addEventListener('touchmove', onTouchMove, opt);
    cv.addEventListener('touchend', onTouchEnd, opt);
    cv.addEventListener('touchcancel', onTouchEnd, opt);
    cv.addEventListener('gesturestart', onGesture, opt);
    cv.addEventListener('gesturechange', onGesture, opt);
    cv.addEventListener('wheel', onWheel, opt);
    return () => {
      cv.removeEventListener('pointerdown', onDown);
      cv.removeEventListener('pointermove', onMove);
      cv.removeEventListener('pointerup', onUp);
      cv.removeEventListener('pointercancel', onUp);
      cv.removeEventListener('pointerleave', onLeave);
      cv.removeEventListener('touchstart', onTouchStart);
      cv.removeEventListener('touchmove', onTouchMove);
      cv.removeEventListener('touchend', onTouchEnd);
      cv.removeEventListener('touchcancel', onTouchEnd);
      cv.removeEventListener('gesturestart', onGesture);
      cv.removeEventListener('gesturechange', onGesture);
      cv.removeEventListener('wheel', onWheel);
    };
  }, [touchPan, limits, setView, showHint, maybeRoads, request, reHover, gestStart, gestMove, gestEnd]);

  const zoomBy = (f: number) => {
    const v = viewRef.current;
    if (!v) return;
    const { w, h } = sizeRef.current;
    const { sMin, sMax } = limits();
    setView(zoomAt(v, w, h, w / 2, h / 2, f, sMin, sMax));
    maybeRoads();
  };
  const onKey = (e: ReactKeyboardEvent) => {
    const v = viewRef.current;
    if (!v) return;
    const step = 80;
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [step, 0],
      ArrowRight: [-step, 0],
      ArrowUp: [0, step],
      ArrowDown: [0, -step],
    };
    if (e.key === '+' || e.key === '=') zoomBy(1.6);
    else if (e.key === '-' || e.key === '_') zoomBy(1 / 1.6);
    else if (moves[e.key]) setView(panBy(v, ...moves[e.key]));
    else if (e.key === 'Escape' && sel) setSel(null);
    else return;
    e.preventDefault();
  };

  const legend = visLines
    .split(',')
    .filter(Boolean)
    .map((id) => lineNames.get(id))
    .filter((l): l is NonNullable<typeof l> => l != null);
  const order = new Map(base.lines.map((l, i) => [l.id, i]));
  legend.sort((a, b) => (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0));
  const stSel = sel?.kind === 'st' ? base.st.find((s) => s.n === sel.key) : null;
  const nTop = Math.min(numbered, markers.length);
  // 마우스를 올린 것의 설명 (v0.24~): 누른 카드와 같은 것이면 띄우지 않는다
  const tipHit = tip && !(sel && sel.kind === tip.kind && sel.key === tip.key) ? tip : null;
  const tipSt = tipHit?.kind === 'st' ? base.st.find((s) => s.n === tipHit.key) : null;
  const tipBody =
    tipHit?.kind === 'cx' ? (tipOf ? tipOf(tipHit.key) : null) : tipSt ? <StationLines st={tipSt} lineNames={lineNames} /> : null;

  // 설명 자리: 점 오른쪽(모자라면 왼쪽), 세로는 점에 맞추고 지도 안으로
  useLayoutEffect(() => {
    const el = tipElRef.current;
    if (!el || !tipHit) return;
    const { w, h } = sizeRef.current;
    const tw = el.offsetWidth;
    const th = el.offsetHeight;
    const gap = tipHit.r + 8;
    let x = tipHit.sx + gap;
    if (x + tw > w - 6) x = tipHit.sx - gap - tw;
    x = clamp(x, 6, Math.max(6, w - tw - 6));
    const y = clamp(tipHit.sy - th / 2, 6, Math.max(6, h - th - 6));
    el.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    el.style.visibility = 'visible';
  });

  return (
    <div className={`mapwrap ${variant}${full ? ' full' : ''}`}>
      <div className="mapbox" ref={boxRef}>
        <canvas
          ref={cvRef}
          className={touchPan ? 'mapcv pan' : 'mapcv'}
          role="img"
          aria-label={label}
          tabIndex={0}
          onKeyDown={onKey}
        />
        <div className="mapctl" ref={ctlRef}>
          <button type="button" aria-label="확대" onClick={() => zoomBy(1.8)}>
            +
          </button>
          <button type="button" aria-label="축소" onClick={() => zoomBy(1 / 1.8)}>
            −
          </button>
          <button
            type="button"
            className="txt"
            aria-label={focus ? '이 단지로 돌아가기' : '결과 전체 보기'}
            onClick={() => {
              viewRef.current = homeView();
              maybeRoads();
              request();
            }}
          >
            {focus ? '이 단지' : '전체'}
          </button>
          <button type="button" className="txt" aria-pressed={full} onClick={() => setFull((f) => !f)}>
            {full ? '닫기' : '크게'}
          </button>
        </div>
        {hint && (
          <div className="maphint" role="status">
            {hint}
          </div>
        )}
        {tipHit && tipBody && (
          <div className={`maptip${tipHit.kind === 'st' ? ' st' : ''}`} ref={tipElRef} aria-hidden="true">
            {tipBody}
          </div>
        )}
        {sel && (
          <div className="mapcard" role="dialog" aria-label="누른 곳 설명">
            <button type="button" className="x" aria-label="설명 닫기" onClick={() => setSel(null)}>
              ×
            </button>
            {sel.kind === 'cx' ? (
              card(sel.key)
            ) : stSel ? (
              <StationLines st={stSel} lineNames={lineNames} />
            ) : null}
          </div>
        )}
        <div className="mapattr" ref={attrRef}>
          {meta.map?.attribution ?? '© OpenStreetMap 기여자 (ODbL)'}
        </div>
      </div>
      <div className="maplegend" aria-label="지도 범례">
        {focus && (
          <span className="lg">
            <i className="mk focus" aria-hidden="true" />이 단지
          </span>
        )}
        {nTop > 0 && (
          <span className="lg">
            <i className="mk no" aria-hidden="true">
              1
            </i>
            {focus ? '검색 결과' : '정렬 순서'} 1~{nTop}번
          </span>
        )}
        {markers.length > nTop && (
          <span className="lg">
            <i className="mk dot" aria-hidden="true" />
            {focus ? '다른 검색 결과' : '그 밖의 결과'}
          </span>
        )}
        {lineSel && (
          <span className="lg">
            <i className="mk ring" aria-hidden="true" />
            고른 노선 역 {lineSel.radius.toLocaleString('ko-KR')}m 안
          </span>
        )}
        {gus && gus.length > 0 && (
          <span className="lg">
            <i className="mk gu" aria-hidden="true" />
            고른 구
          </span>
        )}
        {legend.map((l) => (
          <span key={l.id} className="lg">
            <i className="ldot" style={{ background: l.color }} aria-hidden="true" />
            {l.name}
          </span>
        ))}
      </div>
    </div>
  );
}
