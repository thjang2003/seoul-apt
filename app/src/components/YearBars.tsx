// 해마다 막대 (v0.16~): 이 단지 변화 − 같은 구 가운데 변화(%p)를 0 기준선 위아래로 그리고, 서울 시장 흐름을 바탕 음영으로
// 표시한다(많이 오른 해 = 옅은 주황, 약했던 해 = 빗금). 누르거나 끌면(키보드는 ←/→) 그해 값이 위 한 줄에 나온다.
import { useId, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { MINUS } from '../lib/format';
import type { YearRow } from '../lib/market';
import { niceRange } from '../lib/scale';
import type { Phase } from '../lib/types';
import { useWidth } from '../lib/useWidth';

/** %p 표기: 0.021 → "+2.1%p" */
export const pp = (v: number | null | undefined, digits = 1) =>
  v == null || !Number.isFinite(v)
    ? '—'
    : `${Math.round(v * 10 ** (digits + 2)) === 0 ? '' : v < 0 ? MINUS : '+'}${Math.abs(v * 100).toFixed(digits)}%p`;

/** 막대 하나: 0 기준선에 붙은 쪽은 각지게, 값 쪽 끝만 둥글게 */
function barPath(x: number, w: number, y0: number, y1: number, r: number): string {
  const h = Math.abs(y1 - y0);
  const rr = Math.min(r, w / 2, h);
  if (h < 0.5) return `M${x},${y0}h${w}`;
  if (y1 < y0) {
    // 위로 (양수)
    return `M${x},${y0}V${y1 + rr}Q${x},${y1} ${x + rr},${y1}H${x + w - rr}Q${x + w},${y1} ${x + w},${y1 + rr}V${y0}Z`;
  }
  return `M${x},${y0}V${y1 - rr}Q${x},${y1} ${x + rr},${y1}H${x + w - rr}Q${x + w},${y1} ${x + w},${y1 - rr}V${y0}Z`;
}

interface Props {
  /** 오래된 해부터 */
  rows: YearRow[];
  labels: Record<Phase, string>;
  idle: string;
  read: (r: YearRow) => ReactNode;
  aria: string;
  /** 음영 설명 (범례) */
  keyUp: string;
  keyDown: string;
}

export function YearBars({ rows, labels, idle, read, aria, keyUp, keyDown }: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hi, setHi] = useState<number | null>(null);
  const pid = `hatch-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;
  const vals = rows.map((r) => r.x).filter((v): v is number => v != null);
  if (!rows.length || !vals.length) return <p className="note">이 단지는 해마다 비교할 거래가 부족합니다.</p>;

  const H = w < 520 ? 200 : 240;
  const m = { l: 50, r: 10, t: 12, b: 28 };
  const iw = Math.max(10, w - m.l - m.r);
  const ih = H - m.t - m.b;
  const rng = niceRange(Math.min(0, ...vals), Math.max(0, ...vals), 4);
  const n = rows.length;
  const slot = iw / n;
  const bw = Math.max(3, Math.min(16, slot * 0.56));
  const xs = (i: number) => m.l + i * slot;
  const y = (v: number) => m.t + ih - ((v - rng.lo) / (rng.hi - rng.lo || 1)) * ih;
  const y0 = y(0);
  // 연도 글자: 겹치지 않을 간격으로, 마지막 해부터 거꾸로
  const every = slot >= 36 ? 1 : slot >= 18 ? 2 : 5;
  const h = hi != null && hi < n ? rows[hi] : null;

  const pick = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.floor((e.clientX - r.left - m.l) / slot);
    setHi(Math.max(0, Math.min(n - 1, i)));
  };
  const onKey = (e: KeyboardEvent<SVGSVGElement>) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const d = e.key === 'ArrowLeft' ? -1 : 1;
      setHi((cur) => (cur == null ? n - 1 : Math.max(0, Math.min(n - 1, cur + d))));
    } else if (e.key === 'Escape') setHi(null);
  };

  return (
    <div className="chart ybars" ref={ref}>
      <p className="readline" aria-live="polite">
        {h ? read(h) : idle}
      </p>
      {w > 0 && (
        <svg
          width={w}
          height={H}
          tabIndex={0}
          role="img"
          aria-label={aria}
          onPointerMove={pick}
          onPointerDown={pick}
          onPointerLeave={() => setHi(null)}
          onKeyDown={onKey}
          onBlur={() => setHi(null)}
        >
          <defs>
            <pattern id={pid} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <line className="hatch" x1="0" y1="0" x2="0" y2="6" />
            </pattern>
          </defs>
          {rows.map((r, i) =>
            r.phase === 'up' || r.phase === 'down' ? (
              <rect
                key={`p${r.k}`}
                className={`ph ${r.phase}`}
                x={xs(i) + 1}
                y={m.t}
                width={slot - 2}
                height={ih}
                fill={r.phase === 'down' ? `url(#${pid})` : undefined}
              >
                <title>{labels[r.phase]}</title>
              </rect>
            ) : null,
          )}
          <g className="grid">
            {rng.ticks.map((t) => (
              <line key={t} x1={m.l} x2={w - m.r} y1={y(t)} y2={y(t)} />
            ))}
          </g>
          <g className="axis">
            {rng.ticks.map((t) => (
              <text key={t} x={m.l - 8} y={y(t) + 4} textAnchor="end">
                {Math.round(t * 100) === 0 ? '0' : `${t < 0 ? MINUS : '+'}${Math.abs(Math.round(t * 100))}%p`}
              </text>
            ))}
            {rows.map((r, i) =>
              (n - 1 - i) % every === 0 ? (
                <text key={r.k} x={xs(i) + slot / 2} y={H - 8} textAnchor="middle">
                  {every >= 2 ? `'${String(r.year).slice(2)}` : r.year}
                </text>
              ) : null,
            )}
          </g>
          {rows.map((r, i) =>
            r.x != null ? (
              <path
                key={`b${r.k}`}
                className={`bar${hi === i ? ' on' : ''}`}
                d={barPath(xs(i) + (slot - bw) / 2, bw, y0, y(r.x), 4)}
              />
            ) : null,
          )}
          <line className="base" x1={m.l} x2={w - m.r} y1={y0} y2={y0} />
          {h && <rect className="pick" x={xs(hi!) + 0.5} y={m.t} width={slot - 1} height={ih} />}
        </svg>
      )}
      <p className="refkey">
        <span>
          <svg width="18" height="12" aria-hidden="true">
            <rect className="ph up" x="1" y="1" width="16" height="10" />
          </svg>
          {keyUp}
        </span>
        <span>
          <svg width="18" height="12" aria-hidden="true">
            <defs>
              <pattern id={`${pid}-k`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line className="hatch" x1="0" y1="0" x2="0" y2="6" />
              </pattern>
            </defs>
            <rect className="ph down" x="1" y="1" width="16" height="10" fill={`url(#${pid}-k)`} />
          </svg>
          {keyDown}
        </span>
      </p>
    </div>
  );
}
