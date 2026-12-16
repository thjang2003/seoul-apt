// 시작 화면의 눈금자: 선택한 구 단지(면적 그룹별)의 지금 기준 가격(추정) 분포 위에
// 매수 가능 최대 가격을 바늘로(내 조건으로 찾기), 또는 입력한 가격대를 띠로(가격대로 찾기) 표시한다.
// 진한 막대가 조건 안이다.
// 가격대로 찾기에서는 끌어서 가격대를 고른다(v0.12): 빈 곳을 끌면 새로 긋고, 양 끝 손잡이로 넓히거나 좁히고,
// 띠 안을 끌면 통째로 옮긴다. 손잡이는 키보드(화살표, PageUp/PageDown, Home/End)로도 움직인다.
// 끄는 동안에는 축을 고정하고, 손을 뗄 때 가격대를 바꾼다(목록 다시 계산은 그때 한 번).
import { useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { eok, rangeText } from '../lib/format';
import { clickTo, dragTo, keyTo, pickMode, rangeDomain, snapStep, toRange, valueAt, type DragStart, type PriceRange } from '../lib/rangeDrag';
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
  /** 끄는 동안의 가격대(끝나면 null). 판독부 숫자를 바로 바꿔 보여 주려고 */
  onDraft?: (r: PriceRange | null) => void;
}

/** 아래쪽은 각지고 위쪽 모서리만 둥근 막대 */
function bar(x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

const T = 34; // 바늘 이름표 자리
const H = 88; // 막대 높이
const A = 26; // 축 글자 자리

interface Drag {
  s: DragStart;
  D: number;
  tick: number;
  step: number;
  x0: number;
  moved: boolean;
  last: [number, number];
}

export function BudgetScale({ units, afford, costs, loading, range, onRange, onDraft }: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hov, setHov] = useState<number | null>(null);
  const [draft, setDraft] = useState<[number, number] | null>(null);
  const drag = useRef<Drag | null>(null);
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
  const bw = D / nb;

  const [lo, hi]: PriceRange = draft ? toRange(draft[0], draft[1], D) : (range ?? [null, null]);
  const ok = new Array<number>(nb).fill(0);
  const no = new Array<number>(nb).fill(0);
  let over = 0;
  let nOk = 0;
  for (const u of units) {
    const p = priceOf(u);
    let yes: boolean;
    if (range) yes = p >= (lo ?? 0) && p <= (hi ?? Infinity);
    else {
      const max = maxFor(u, afford, costs);
      yes = max != null && p <= max;
    }
    if (yes) nOk++;
    if (p >= D) {
      over++;
      continue;
    }
    const i = Math.min(nb - 1, Math.floor(p / bw));
    (yes ? ok : no)[i]++;
  }
  const top = Math.max(1, ...ok.map((v, i) => v + no[i]));
  const x = (v: number) => (v / D) * w;
  const colW = w / nb;
  const gap = colW > 6 ? 2 : 1;
  const ticks: number[] = [];
  for (let v = 0; v <= D + step / 2; v += step) ticks.push(v);
  const needle = !range && afford.small != null ? x(afford.small) : null;
  const hasBand = range != null && (lo != null || hi != null) && (lo ?? 0) < (hi ?? Infinity);
  const bandL = range ? x(Math.min(lo ?? 0, D)) : 0;
  const bandR = range ? x(Math.min(hi ?? D, D)) : 0;
  const inLabel = range ? '가격대 안' : '예산 안';

  const pxOf = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return ((e.clientX - r.left) / r.width) * w;
  };
  const hover = (px: number) => {
    const i = Math.floor((px / w) * nb);
    setHov(i >= 0 && i < nb ? i : null);
  };
  const show = (r: [number, number] | null, Dn: number) => {
    setDraft(r);
    onDraft?.(r ? toRange(r[0], r[1], Dn) : null);
  };
  const end = () => {
    drag.current = null;
    show(null, D);
  };

  const onDown = (e: PointerEvent<SVGSVGElement>) => {
    const px = pxOf(e);
    if (!pick || (e.pointerType === 'mouse' && e.button !== 0)) return hover(px);
    const st = snapStep(D);
    const mode = pickMode(px, bandL, bandR, hasBand, e.pointerType === 'mouse' ? 10 : 22);
    const s: DragStart = { mode, lo: lo ?? 0, hi: Math.min(hi ?? D, D), anchor: valueAt(px, w, D, st) };
    drag.current = { s, D, tick: step, step: st, x0: px, moved: false, last: [s.lo, s.hi] };
    e.currentTarget.setPointerCapture(e.pointerId);
    setHov(null);
    if (mode !== 'new') show([s.lo, s.hi], D);
  };
  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const px = pxOf(e);
    const d = drag.current;
    if (!d) return e.pointerType === 'mouse' ? hover(px) : undefined;
    if (!d.moved && Math.abs(px - d.x0) < 4) return;
    d.moved = true;
    d.last = dragTo(d.s, valueAt(px, w, d.D, d.step), d.D, d.step);
    show(d.last, d.D);
  };
  const onUp = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d || !onRange) return;
    let [a, b] = d.last;
    if (!d.moved) {
      const v = valueAt(pxOf(e), w, d.D, d.step);
      if (d.s.mode === 'new') [a, b] = hasBand ? clickTo(d.s.lo, d.s.hi, v, d.step, d.D) : [v, Math.min(d.D, v + d.step * 10)];
      else return end(); // 손잡이·띠를 눌렀다 뗀 것은 바꾸지 않는다
    }
    if (b - a < d.step) {
      if (a + d.step <= d.D) b = a + d.step;
      else a = b - d.step;
    }
    onRange(toRange(a, b, d.D));
    end();
  };
  const onKey = (which: 'lo' | 'hi') => (e: KeyboardEvent<SVGGElement>) => {
    if (!onRange) return;
    const st = snapStep(D);
    const r = keyTo(e.key, which, lo ?? 0, Math.min(hi ?? D, D), st, D);
    if (!r) return;
    e.preventDefault();
    onRange(toRange(r[0], r[1], D));
  };

  let cap: string;
  if (loading) cap = '단지 자료를 불러오는 중…';
  else if (units.length === 0) cap = '지역을 고르면 단지별 지금 기준 가격 분포가 여기에 나옵니다.';
  else if (draft) cap = `${rangeText(lo, hi)} · ${inLabel} ${nOk}개. 손을 떼면 목록이 바뀝니다.`;
  else if (hov != null)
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
        className="grip"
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

  return (
    <div className={`scale${pick ? ' pick' : ''}${draft ? ' dragging' : ''}`} ref={ref}>
      {w > 0 && (
        <svg
          width={w}
          height={T + H + A}
          role="group"
          aria-label={
            range
              ? `가격대 ${rangeText(lo, hi)}. 선택 지역 단지·면적 ${units.length}개 중 ${nOk}개가 가격대 안입니다.`
              : `매수 가능 최대 가격 ${eok(afford.small)}. 선택 지역 단지·면적 ${units.length}개 중 ${nOk}개가 예산 안입니다.`
          }
          onPointerDown={onDown}
          onPointerMove={onMove}
          onPointerUp={onUp}
          onPointerCancel={end}
          onPointerLeave={() => setHov(null)}
        >
          {range && bandR > bandL && <rect className="band" x={bandL} y={T - 8} width={bandR - bandL} height={H + 8} />}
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
            {ticks.map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={T + H} y2={T + H + 5} />
                <text x={x(t)} y={T + H + 20} textAnchor={t === 0 ? 'start' : t >= D ? 'end' : 'middle'}>
                  {t === 0 ? '0' : eok(t)}
                </text>
              </g>
            ))}
          </g>
          {range && bandR > bandL && (
            <g className="needle" aria-hidden="true">
              {lo != null && lo > 0 && <line x1={bandL} x2={bandL} y1={T - 8} y2={T + H} />}
              {hi != null && hi < D && <line x1={bandR} x2={bandR} y1={T - 8} y2={T + H} />}
              <text x={Math.min(Math.max((bandL + bandR) / 2, 52), w - 52)} y={T - 21} textAnchor="middle">
                {rangeText(lo, hi)}
              </text>
            </g>
          )}
          {pick && hasBand && bandR > bandL && <rect className="band-hit" x={bandL} y={T - 8} width={bandR - bandL} height={H + 8} />}
          {pick && hasBand && grip('lo', bandL, lo)}
          {pick && hasBand && grip('hi', bandR, hi)}
          {needle != null && (
            <g className="needle">
              <line x1={needle} x2={needle} y1={T - 8} y2={T + H} />
              <path d={`M${needle - 6},${T - 16}h12l-6,8z`} />
              <text x={Math.min(Math.max(needle, 44), w - 44)} y={T - 21} textAnchor="middle">
                최대 {eok(afford.small)}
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
