// 가격 추이 선 차트: 분기 또는 연도별 중위 거래가. 거래가 없던 기간은 선을 끊는다.
// 누르거나 끌면(키보드는 ←/→) 그 기간의 값이 차트 위 한 줄에 나온다.
import { useState, type KeyboardEvent, type PointerEvent } from 'react';
import { eok, qLabel, won } from '../lib/format';
import { niceRange } from '../lib/scale';
import { useWidth } from '../lib/useWidth';

export interface Pt {
  k: number;
  v: number;
  n: number;
}

interface Props {
  pts: Pt[];
  mode: 'q' | 'y';
  k0: number;
  k1: number;
  peak: number | null;
  idle: string;
}

export const periodLabel = (k: number, mode: 'q' | 'y') => (mode === 'q' ? qLabel(k) : `${k}년`);

export function PriceChart({ pts, mode, k0, k1, peak, idle }: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hi, setHi] = useState<number | null>(null);
  if (!pts.length) return <p className="note">표시할 거래가 없습니다.</p>;

  const H = w < 520 ? 220 : 280;
  const m = { l: 50, r: 16, t: 22, b: 30 };
  const iw = Math.max(10, w - m.l - m.r);
  const ih = H - m.t - m.b;
  const vals = pts.map((p) => p.v);
  if (peak != null) vals.push(peak);
  const rng = niceRange(Math.min(...vals), Math.max(...vals), 4);
  const span = Math.max(1, k1 - k0);
  const x = (k: number) => m.l + ((k - k0) / span) * iw;
  const y = (v: number) => m.t + ih - ((v - rng.lo) / (rng.hi - rng.lo)) * ih;

  // 이어진 기간끼리만 선으로 잇는다
  const segs: Pt[][] = [];
  for (const p of pts) {
    const s = segs[segs.length - 1];
    if (s && p.k === s[s.length - 1].k + 1) s.push(p);
    else segs.push([p]);
  }
  const solo = new Set(segs.filter((s) => s.length === 1).map((s) => s[0].k));

  // 연도 눈금: 마지막 해부터 거꾸로, 글자가 겹치지 않을 간격으로
  const y0 = mode === 'q' ? Math.ceil(k0 / 4) : k0;
  const y1 = mode === 'q' ? Math.floor(k1 / 4) : k1;
  const pxYear = ((mode === 'q' ? 4 : 1) * iw) / span;
  const every = pxYear >= 46 ? 1 : pxYear >= 23 ? 2 : 5;
  const years: number[] = [];
  for (let yr = y0; yr <= y1; yr++) if ((y1 - yr) % every === 0) years.push(yr);
  const kOfYear = (yr: number) => (mode === 'q' ? yr * 4 : yr);

  const last = pts[pts.length - 1];
  const h = hi != null && hi < pts.length ? pts[hi] : null;

  const pick = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const k = k0 + ((e.clientX - r.left - m.l) / iw) * span;
    let best = 0;
    let d = Infinity;
    pts.forEach((p, i) => {
      const dd = Math.abs(p.k - k);
      if (dd < d) {
        d = dd;
        best = i;
      }
    });
    setHi(best);
  };
  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const d = e.key === 'ArrowLeft' ? -1 : 1;
      setHi((cur) => (cur == null ? pts.length - 1 : Math.max(0, Math.min(pts.length - 1, cur + d))));
    } else if (e.key === 'Escape') setHi(null);
  };

  const lastLabelX = x(last.k);
  const lastLabelY = Math.max(m.t - 6, y(last.v) - 12);

  return (
    <div className="chart" ref={ref}>
      <p className="readline" aria-live="polite">
        {h ? (
          <>
            <b>{periodLabel(h.k, mode)}</b> 중위 {won(h.v)} · 거래 {h.n}건
          </>
        ) : (
          idle
        )}
      </p>
      {w > 0 && (
        <svg
          width={w}
          height={H}
          tabIndex={0}
          role="img"
          aria-label={`${mode === 'q' ? '분기' : '연도'}별 중위 거래가 차트. ${periodLabel(pts[0].k, mode)}부터 ${periodLabel(last.k, mode)}까지. 아래 표로 보기에 같은 값이 있습니다.`}
          onPointerMove={pick}
          onPointerDown={pick}
          onPointerLeave={() => setHi(null)}
          onKeyDown={onKey}
          onBlur={() => setHi(null)}
        >
          <g className="grid">
            {rng.ticks.map((t) => (
              <line key={t} x1={m.l} x2={w - m.r} y1={y(t)} y2={y(t)} />
            ))}
          </g>
          <g className="axis">
            {rng.ticks.map((t) => (
              <text key={t} x={m.l - 8} y={y(t) + 4} textAnchor="end">
                {eok(t)}
              </text>
            ))}
            {years.map((yr) => (
              <text key={yr} x={x(kOfYear(yr))} y={H - 8} textAnchor="middle">
                {yr}
              </text>
            ))}
          </g>
          {peak != null && (
            <g>
              <line className="ref" x1={m.l} x2={w - m.r} y1={y(peak)} y2={y(peak)} />
              <text className="reft" x={m.l + 6} y={y(peak) - 6}>
                전고점 {eok(peak)}
              </text>
            </g>
          )}
          {segs
            .filter((s) => s.length > 1)
            .map((s) => (
              <path
                key={s[0].k}
                className="ln"
                d={s.map((p, j) => `${j ? 'L' : 'M'}${x(p.k).toFixed(1)},${y(p.v).toFixed(1)}`).join('')}
              />
            ))}
          {pts.map((p) =>
            p !== last && (mode === 'y' || solo.has(p.k)) ? <circle key={p.k} className="dot" cx={x(p.k)} cy={y(p.v)} r={4} /> : null,
          )}
          <circle className="dot now" cx={x(last.k)} cy={y(last.v)} r={5} />
          <text className="lbl" x={lastLabelX} y={lastLabelY} textAnchor="end">
            {eok(last.v)}
          </text>
          {h && (
            <g>
              <line className="xh" x1={x(h.k)} x2={x(h.k)} y1={m.t} y2={m.t + ih} />
              <circle className="ring" cx={x(h.k)} cy={y(h.v)} r={6} />
            </g>
          )}
        </svg>
      )}
    </div>
  );
}
