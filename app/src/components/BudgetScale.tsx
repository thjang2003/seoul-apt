// 시작 화면의 눈금자: 선택한 구 단지(면적 그룹별)의 지금 기준 가격(추정) 분포 위에
// 매수 가능 최대 가격을 바늘로(내 조건으로 찾기), 또는 입력한 가격대를 띠로(가격대로 찾기) 표시한다.
// 진한 막대가 조건 안이다.
// 가격대로 찾기에서는 끌어서 가격대를 고른다(v0.12): 빈 곳을 끌면 새로 긋고, 양 끝 손잡이로 넓히거나 좁히고,
// 띠 안을 끌면 통째로 옮긴다. 손잡이는 키보드(화살표, PageUp/PageDown, Home/End)로도 움직인다.
// 끄는 동안에는 축을 고정하고, 손을 뗄 때 가격대를 바꾼다(목록 다시 계산은 그때 한 번).
// 최대 가격은 최소 가격보다 한 칸(간격) 이상 크게 둔다(손잡이가 서로 넘지 못한다).
// 움직임(v0.12): 끄는 동안 띠는 손을 그대로 따라가고(글자는 간격에 맞춘 값), 손을 떼면 가까운 칸으로 붙는다.
// 누르기·키보드·직접 입력으로 바뀐 띠와 바늘, 축 끝값은 미끄러지듯 옮겨 가고 막대 색도 그에 맞춰 바뀐다.
// 기기에서 '동작 줄이기'를 켰으면 움직임 없이 바로 바꾼다.
import { useEffect, useMemo, useReducer, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { eok, rangeText } from '../lib/format';
import {
  clickTo,
  dragTo,
  easeOut,
  keyTo,
  pickMode,
  rangeDomain,
  snapRange,
  snapStep,
  toRange,
  valueAt,
  type DragStart,
  type PriceRange,
} from '../lib/rangeDrag';
import { maxFor, priceOf, type Afford } from '../lib/recommend';
import { niceStep } from '../lib/scale';
import type { Costs, Unit } from '../lib/types';
import { useWidth } from '../lib/useWidth';

interface Props {
  units: Unit[];
  afford: Afford;
  costs: Costs;
  loading: boolean;
  /** 가격대로 찾기: [최소, 최대] (비운 쪽은 제한 없음). 없으면 매수 가능 가격 바늘을 그린다 */
  range?: PriceRange;
  /** 가격대로 찾기: 끌기를 마치거나 키보드로 손잡이를 옮겼을 때 새 가격대 */
  onRange?: (r: PriceRange) => void;
  /** 끄는 동안·미끄러지는 동안 보여 줄 가격대(끝나면 null). 판독부 숫자를 함께 움직이려고 */
  onDraft?: (r: PriceRange | null) => void;
  /** 후보 범위 이름 (기본 "선택 지역", 노선으로 찾기는 "고른 노선 역 800m 안", v0.17~) */
  area?: string;
  /** 아직 고르지 않았을 때 안내 */
  emptyCap?: string;
}

/** 아래쪽은 각지고 위쪽 모서리만 둥근 막대 */
function bar(x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

const T = 34; // 바늘 이름표 자리
const H = 88; // 막대 높이
const A = 26; // 축 글자 자리
const GLIDE_MS = 280; // 미끄러지는 시간

function reducedMotion(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

/**
 * 목표값들로 부드럽게 옮겨 가는 값. instant(끄는 중)면 목표를 바로 따른다. [지금 보이는 값, 움직이는 중인지].
 * 끄기를 마친 순간에는 마지막으로 보인 값(손 위치)에서 출발해 간격에 맞춘 값으로 붙는다.
 */
function useGlide(target: number[], instant: boolean): [number[], boolean] {
  const cur = useRef<number[]>(target);
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  if (instant || cur.current.length !== target.length) cur.current = target;
  const moving = target.some((v, i) => v !== cur.current[i]);
  const key = target.join(',');
  useEffect(() => {
    if (!moving) return;
    const to = key.split(',').map(Number);
    if (reducedMotion()) {
      cur.current = to;
      redraw();
      return;
    }
    const from = cur.current;
    const t0 = performance.now();
    let id = 0;
    const frame = (now: number) => {
      const k = Math.min(1, (now - t0) / GLIDE_MS);
      const e = easeOut(k);
      cur.current = k >= 1 ? to : from.map((f, i) => f + (to[i] - f) * e);
      redraw();
      if (k < 1) id = requestAnimationFrame(frame);
    };
    id = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(id);
  }, [key, moving]);
  return [cur.current, moving];
}

interface Drag {
  s: DragStart; // 간격에 맞춘 값으로 계산(글자·저장)
  r: DragStart; // 손 위치 그대로(띠 그리기)
  D: number;
  tick: number;
  step: number;
  x0: number;
  moved: boolean;
  last: [number, number];
}

export function BudgetScale({
  units,
  afford,
  costs,
  loading,
  range,
  onRange,
  onDraft,
  area = '선택 지역',
  emptyCap = '지역을 고르면 단지별 지금 기준 가격 분포가 여기에 나옵니다.',
}: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hov, setHov] = useState<number | null>(null);
  const [draft, setDraft] = useState<[number, number] | null>(null); // 끄는 중, 간격에 맞춘 값
  const [vis, setVis] = useState<[number, number] | null>(null); // 끄는 중, 손 위치 그대로
  const drag = useRef<Drag | null>(null);
  const textAnim = useRef<PriceRange | null>(null); // 누르기·키보드로 바꾼 가격대: 판독부 숫자도 그때까지 함께 움직인다
  const prices = useMemo(() => units.map(priceOf), [units]);
  const pick = range != null && onRange != null;

  // 눈금자 끝값 D: 끄는 동안에는 누를 때 값으로 고정한다
  const nTick = w < 520 ? 4 : 6;
  const dom = useMemo(() => {
    if (range) return rangeDomain(prices, range, nTick);
    const base = Math.max(afford.budget, 10000) * 1.6;
    const tick = niceStep(base, nTick);
    return { D: Math.ceil(base / tick) * tick, tick };
  }, [prices, range?.[0], range?.[1], range != null, afford.budget, nTick]);
  const D = drag.current?.D ?? dom.D;
  const step = drag.current?.tick ?? dom.tick;
  const nb = w < 520 ? 30 : 60;

  // 보이는 값: [띠 최소, 띠 최대, 눈금자 끝값, 바늘]
  const committed: PriceRange = range ?? [null, null];
  const c0 = Math.min(committed[0] ?? 0, D);
  const c1 = Math.min(committed[1] ?? D, D);
  const dragging = vis != null;
  const [[sLo, sHi, Dv, sNeedle], moving] = useGlide(
    [vis ? vis[0] : c0, vis ? vis[1] : c1, D, range ? 0 : (afford.small ?? 0)],
    dragging,
  );
  const snap = snapStep(D);
  // 글자로 보여 줄 가격대: 끄는 중이면 간격에 맞춘 값, 미끄러지는 중이면 보이는 값을 간격에 맞춘 것
  const [lo, hi]: PriceRange = draft
    ? toRange(draft[0], draft[1], D)
    : moving && range
      ? snapRange(sLo, sHi, snap, D)
      : committed;

  useEffect(() => {
    const t = textAnim.current;
    if (!t || !onDraft) return;
    // 그사이 입력칸 등 다른 곳에서 가격대가 바뀌었거나 다 옮겨 갔으면 판독부는 저장된 값으로 돌아간다
    if (moving && committed[0] === t[0] && committed[1] === t[1]) onDraft(snapRange(sLo, sHi, snap, D));
    else {
      textAnim.current = null;
      onDraft(null);
    }
  }, [sLo, sHi, moving, committed[0], committed[1]]);

  const bw = Dv / nb;
  const ok = new Array<number>(nb).fill(0);
  const no = new Array<number>(nb).fill(0);
  let over = 0;
  let nOk = 0;
  // 막대 색은 보이는 띠·바늘로(움직이는 동안 차례로 바뀐다), 개수 글자는 글자 가격대로 센다
  const needleK = afford.small ? sNeedle / afford.small : 1;
  const visHi = sHi >= Dv - 1e-6 ? Infinity : sHi;
  for (const u of units) {
    const p = priceOf(u);
    let yes: boolean;
    let yesV: boolean;
    if (range) {
      yes = p >= (lo ?? 0) && p <= (hi ?? Infinity);
      yesV = p >= sLo && p <= visHi;
    } else {
      const max = maxFor(u, afford, costs);
      yes = max != null && p <= max;
      yesV = max != null && p <= max * needleK;
    }
    if (yes) nOk++;
    if (p >= D) over++;
    if (p >= Dv) continue;
    const i = Math.min(nb - 1, Math.floor(p / bw));
    (yesV ? ok : no)[i]++;
  }
  const top = Math.max(1, ...ok.map((v, i) => v + no[i]));
  const x = (v: number) => (v / Dv) * w;
  const colW = w / nb;
  const gap = colW > 6 ? 2 : 1;
  const ticks: number[] = [];
  for (let v = 0; v <= Dv + step / 2 && ticks.length < 40; v += step) if (v <= Dv * 1.001) ticks.push(v);
  const needle = !range && afford.small != null ? x(sNeedle) : null;
  const hasBand = range != null && (lo != null || hi != null) && (lo ?? 0) < (hi ?? Infinity);
  const bandL = range ? x(Math.min(sLo, Dv)) : 0;
  const bandR = range ? x(Math.min(sHi, Dv)) : 0;
  const bandOn = hasBand && bandR > bandL;
  const inLabel = range ? '가격대 안' : '예산 안';
  const activeGrip = dragging ? drag.current?.s.mode : undefined;

  const pxOf = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return ((e.clientX - r.left) / r.width) * w;
  };
  const rawAt = (px: number, Dn: number) => Math.min(Dn, Math.max(0, w > 0 ? (px / w) * Dn : 0));
  const hover = (px: number) => {
    const i = Math.floor((px / w) * nb);
    setHov(i >= 0 && i < nb ? i : null);
  };
  const show = (snapped: [number, number] | null, raw: [number, number] | null, Dn: number) => {
    setDraft(snapped);
    setVis(raw);
    onDraft?.(snapped ? toRange(snapped[0], snapped[1], Dn) : null);
  };
  const end = () => {
    drag.current = null;
    show(null, null, D);
  };
  /** 누르기·키보드로 바꿀 때: 판독부 숫자를 지금 값에서 새 값까지 함께 움직인다 */
  const commitGlide = (r: PriceRange) => {
    if (!onRange) return;
    textAnim.current = r;
    onDraft?.([lo, hi]);
    onRange(r);
  };

  const onDown = (e: PointerEvent<SVGSVGElement>) => {
    const px = pxOf(e);
    if (!pick || (e.pointerType === 'mouse' && e.button !== 0)) return hover(px);
    const st = snapStep(D);
    const mode = pickMode(px, bandL, bandR, hasBand, e.pointerType === 'mouse' ? 10 : 22);
    const s: DragStart = { mode, lo: c0, hi: c1, anchor: valueAt(px, w, D, st) };
    drag.current = { s, r: { ...s, anchor: rawAt(px, D) }, D, tick: step, step: st, x0: px, moved: false, last: [c0, c1] };
    e.currentTarget.setPointerCapture(e.pointerId);
    setHov(null);
    textAnim.current = null;
    if (mode !== 'new') show([c0, c1], [c0, c1], D);
  };
  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const px = pxOf(e);
    const d = drag.current;
    if (!d) return e.pointerType === 'mouse' ? hover(px) : undefined;
    if (!d.moved && Math.abs(px - d.x0) < 4) return;
    d.moved = true;
    d.last = dragTo(d.s, valueAt(px, w, d.D, d.step), d.D, d.step);
    show(d.last, dragTo(d.r, rawAt(px, d.D), d.D, d.step), d.D);
  };
  const onUp = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d || !onRange) return;
    let [a, b] = d.last;
    const click = !d.moved;
    if (click) {
      const v = valueAt(pxOf(e), w, d.D, d.step);
      if (d.s.mode === 'new') [a, b] = hasBand ? clickTo(d.s.lo, d.s.hi, v, d.step, d.D) : [v, Math.min(d.D, v + d.step * 10)];
      else return end(); // 손잡이·띠를 눌렀다 뗀 것은 바꾸지 않는다
    }
    if (b - a < d.step) {
      if (a + d.step <= d.D) b = a + d.step;
      else a = b - d.step;
    }
    const r = toRange(a, b, d.D);
    if (click) {
      // 눌렀다 뗀 것: 띠가 그곳까지 미끄러지고 판독부 숫자도 함께 움직인다
      drag.current = null;
      setDraft(null);
      setVis(null);
      commitGlide(r);
    } else {
      // 끈 것: 손 위치에서 간격에 맞춘 값으로 살짝 붙는다
      onRange(r);
      end();
    }
  };
  const onKey = (which: 'lo' | 'hi') => (e: KeyboardEvent<SVGGElement>) => {
    const r = keyTo(e.key, which, c0, c1, snap, D);
    if (!r) return;
    e.preventDefault();
    commitGlide(toRange(r[0], r[1], D));
  };

  let cap: string;
  if (loading) cap = '단지 자료를 불러오는 중…';
  else if (units.length === 0) cap = emptyCap;
  else if (draft) cap = `${rangeText(lo, hi)} · ${inLabel} ${nOk}개. 손을 떼면 목록이 바뀝니다.`;
  else if (hov != null && hov * bw < Dv)
    cap = `${eok(hov * bw)}~${eok((hov + 1) * bw)}: ${ok[hov] + no[hov]}개 중 ${inLabel} ${ok[hov]}개`;
  else
    cap =
      `막대 하나는 지금 기준 가격(추정)이 그 구간에 드는 단지·면적 수입니다. 진한 막대가 ${inLabel}(${nOk}개)` +
      (over ? `, ${eok(D)} 넘는 ${over}개는 생략했습니다.` : '입니다.') +
      (pick ? ' 그래프를 끌어 가격대를 고르거나 양 끝 손잡이로 넓히고 좁힐 수 있습니다.' : '');

  const grip = (which: 'lo' | 'hi', px: number, v: number | null) => {
    const gx = Math.min(Math.max(px, 6), w - 6);
    return (
      <g
        className={`grip${activeGrip === which ? ' active' : ''}`}
        role="slider"
        tabIndex={0}
        aria-label={which === 'lo' ? '최소 가격' : '최대 가격'}
        aria-valuemin={0}
        aria-valuemax={D}
        aria-valuenow={v ?? (which === 'lo' ? 0 : D)}
        aria-valuetext={v != null ? eok(v) : '제한 없음'}
        onKeyDown={onKey(which)}
      >
        <rect className="grip-hit" x={gx - 14} y={T - 8} width={28} height={H + 8} />
        <rect className="knob" x={gx - 5} y={T + H / 2 - 15} width={10} height={30} rx={4} />
        <line className="knob-l" x1={gx - 1.5} x2={gx - 1.5} y1={T + H / 2 - 6} y2={T + H / 2 + 6} />
        <line className="knob-l" x1={gx + 1.5} x2={gx + 1.5} y1={T + H / 2 - 6} y2={T + H / 2 + 6} />
      </g>
    );
  };
  const tickX = (t: number) => {
    const px = x(t);
    return { px, anchor: (px < 12 ? 'start' : px > w - 24 ? 'end' : 'middle') as 'start' | 'end' | 'middle' };
  };

  return (
    <div className={`scale${pick ? ' pick' : ''}${dragging ? ' dragging' : ''}`} ref={ref}>
      {w > 0 && (
        <svg
          width={w}
          height={T + H + A}
          role="group"
          aria-label={
            range
              ? `가격대 ${rangeText(lo, hi)}. ${area} 단지·면적 ${units.length}개 중 ${nOk}개가 가격대 안입니다.`
              : `매수 가능 최대 가격 ${eok(afford.small)}. ${area} 단지·면적 ${units.length}개 중 ${nOk}개가 예산 안입니다.`
          }
          onPointerDown={onDown}
          onPointerMove={onMove}
          onPointerUp={onUp}
          onPointerCancel={end}
          onPointerLeave={() => setHov(null)}
        >
          {range && (
            <rect
              className={`band${bandOn ? '' : ' off'}`}
              x={bandOn ? bandL : 0}
              y={T - 8}
              width={bandOn ? bandR - bandL : w}
              height={H + 8}
            />
          )}
          <g className="hist" aria-hidden="true">
            {ok.map((v, i) => {
              const bx = i * colW + gap / 2;
              const bwPx = Math.max(1, colW - gap);
              const hOk = (v / top) * H;
              const hNo = (no[i] / top) * H;
              const sep = hOk > 0 && hNo > 0 ? 2 : 0;
              return (
                <g key={i}>
                  {hNo > 0 && <path className="no" d={bar(bx, T + H - hOk - hNo, bwPx, Math.max(1, hNo - sep), 3)} />}
                  {hOk > 0 && (
                    <path
                      className="ok"
                      d={hNo > 0 ? `M${bx},${T + H}V${T + H - hOk}H${bx + bwPx}V${T + H}Z` : bar(bx, T + H - hOk, bwPx, hOk, 3)}
                    />
                  )}
                  {hov === i && <rect className="hl" x={i * colW} y={T - 4} width={colW} height={H + 4} />}
                </g>
              );
            })}
          </g>
          <line className="base" x1={0} x2={w} y1={T + H + 0.5} y2={T + H + 0.5} />
          <g className="axis" aria-hidden="true">
            {ticks.map((t) => {
              const { px, anchor } = tickX(t);
              return (
                <g key={t}>
                  <line x1={px} x2={px} y1={T + H} y2={T + H + 5} />
                  <text x={px} y={T + H + 20} textAnchor={anchor}>
                    {t === 0 ? '0' : eok(t)}
                  </text>
                </g>
              );
            })}
          </g>
          {bandOn && (
            <g className="needle" aria-hidden="true">
              {sLo > 0.5 && <line x1={bandL} x2={bandL} y1={T - 8} y2={T + H} />}
              {sHi < Dv - 0.5 && <line x1={bandR} x2={bandR} y1={T - 8} y2={T + H} />}
              <text x={Math.min(Math.max((bandL + bandR) / 2, 52), w - 52)} y={T - 21} textAnchor="middle">
                {rangeText(lo, hi)}
              </text>
            </g>
          )}
          {pick && bandOn && <rect className="band-hit" x={bandL} y={T - 8} width={bandR - bandL} height={H + 8} />}
          {pick && hasBand && grip('lo', bandL, lo)}
          {pick && hasBand && grip('hi', bandR, hi)}
          {needle != null && (
            <g className="needle">
              <line x1={needle} x2={needle} y1={T - 8} y2={T + H} />
              <path d={`M${needle - 6},${T - 16}h12l-6,8z`} />
              <text x={Math.min(Math.max(needle, 44), w - 44)} y={T - 21} textAnchor="middle">
                최대 {eok(moving ? Math.round(sNeedle / 100) * 100 : afford.small)}
              </text>
            </g>
          )}
        </svg>
      )}
      <p className="cap" aria-live="polite">
        {cap}
      </p>
    </div>
  );
}
