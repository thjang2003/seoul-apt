// 선 차트: 분기 또는 연도별 값(기본은 중위 거래가). 선은 단조 3차 곡선으로 부드럽게 그리고(점 사이에서
// 없던 고점·저점을 만들지 않음), 자료가 없던 기간은 앞뒤 값을 옅은 선으로 이어 끊기지 않게 한다(v0.14).
// 누르거나 끌면(키보드는 ←/→) 그 기간의 값이 차트 위 한 줄에 나온다.
// 같은 차트로 구 대비 상대 위치·비교 단지와의 가격 비율도 그린다(fmt·refs·read로 표기만 바꾼다).
// 바탕 음영(bands)으로 기간을 표시할 수 있다(가격 추이의 기준금리 인상 기간, v0.16~).
import { useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { splitPaths } from '../lib/curve';
import { eok, qLabel, won } from '../lib/format';
import { niceRange } from '../lib/scale';
import { useWidth } from '../lib/useWidth';

export interface Pt {
  k: number;
  v: number;
  n: number;
}

/** 가로 기준선 (전고점, 평균 등) */
export interface RefLine {
  v: number;
  label: string;
}

interface Props {
  pts: Pt[];
  mode: 'q' | 'y';
  k0: number;
  k1: number;
  refs?: RefLine[];
  idle: string;
  /** 축·마지막 값 표기 (기본: 억 단위 가격) */
  fmt?: (v: number) => string;
  /** 누른 기간 한 줄 (기본: 중위가와 거래 수) */
  read?: (p: Pt) => ReactNode;
  /** 스크린 리더용 설명 (기본: 중위 거래가 차트) */
  aria?: string;
  /** 기준선 이름을 차트 안이 아니라 아래 범례로 (선이 기준선 근처를 지나 글자가 겹칠 때) */
  refKey?: boolean;
  /** 옅은 선(자료가 없던 기간을 이은 구간) 설명 (기본: 거래가 없던 분기·해) */
  gapLabel?: string;
  /** 바탕 음영 기간 [시작, 끝] (k와 같은 단위, 예: 기준금리 인상 기간, v0.16~) */
  bands?: [number, number][];
  /** 음영 설명 (범례) */
  bandLabel?: string;
}

export const periodLabel = (k: number, mode: 'q' | 'y') => (mode === 'q' ? qLabel(k) : `${k}년`);

export function PriceChart({ pts, mode, k0, k1, refs = [], idle, fmt = eok, read, aria, refKey = false, gapLabel, bands = [], bandLabel }: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hi, setHi] = useState<number | null>(null);
  if (!pts.length) return <p className="note">표시할 거래가 없습니다.</p>;

  const H = w < 520 ? 220 : 280;
  const m = { l: 50, r: 16, t: 22, b: 30 };
  const iw = Math.max(10, w - m.l - m.r);
  const ih = H - m.t - m.b;
  const vals = pts.map((p) => p.v);
  for (const r of refs) vals.push(r.v);
  const rng = niceRange(Math.min(...vals), Math.max(...vals), 4);
  const span = Math.max(1, k1 - k0);
  const x = (k: number) => m.l + ((k - k0) / span) * iw;
  const y = (v: number) => m.t + ih - ((v - rng.lo) / (rng.hi - rng.lo)) * ih;

  // 한 곡선으로 잇되, 이어진 기간은 진한 선, 자료가 없던 기간을 건너는 구간은 옅은 선
  const path = splitPaths(
    pts.map((p) => p.k),
    pts.map((p) => x(p.k)),
    pts.map((p) => y(p.v)),
  );
  // 앞뒤 기간 모두 자료가 없는 점은 진한 선이 닿지 않으므로 점으로 표시한다
  const has = new Set(pts.map((p) => p.k));
  const solo = new Set(pts.filter((p) => !has.has(p.k - 1) && !has.has(p.k + 1)).map((p) => p.k));
  const keys: { cls: string; label: string }[] = refKey ? refs.map((r, i) => ({ cls: i ? 'ref alt' : 'ref', label: r.label })) : [];
  if (path.bridge)
    keys.push({
      cls: 'ln gap',
      label: gapLabel ?? `옅은 선: 거래가 없던 ${mode === 'q' ? '분기' : '해'}를 앞뒤 값으로 이은 구간`,
    });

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

  // 그리는 범위 안의 음영만 (양 끝은 그림 칸에서 자른다)
  const shown = bands
    .map(([a, b]) => [Math.max(m.l, x(a)), Math.min(m.l + iw, x(b))] as const)
    .filter(([a, b]) => b - a > 0.5);

  const lastLabelX = x(last.k);
  const lastLabelY = Math.max(m.t - 6, y(last.v) - 12);

  return (
    <div className="chart" ref={ref}>
      <p className="readline" aria-live="polite">
        {h ? (
          read ? (
            read(h)
          ) : (
            <>
              <b>{periodLabel(h.k, mode)}</b> 중위 {won(h.v)} · 거래 {h.n}건
            </>
          )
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
          aria-label={
            aria ??
            `${mode === 'q' ? '분기' : '연도'}별 중위 거래가 차트. ${periodLabel(pts[0].k, mode)}부터 ${periodLabel(last.k, mode)}까지. 아래 표로 보기에 같은 값이 있습니다.`
          }
          onPointerMove={pick}
          onPointerDown={pick}
          onPointerLeave={() => setHi(null)}
          onKeyDown={onKey}
          onBlur={() => setHi(null)}
        >
          {shown.map(([a, b]) => (
            <rect key={a} className="hike" x={a} y={m.t} width={b - a} height={ih} />
          ))}
          <g className="grid">
            {rng.ticks.map((t) => (
              <line key={t} x1={m.l} x2={w - m.r} y1={y(t)} y2={y(t)} />
            ))}
          </g>
          <g className="axis">
            {rng.ticks.map((t) => (
              <text key={t} x={m.l - 8} y={y(t) + 4} textAnchor="end">
                {fmt(t)}
              </text>
            ))}
            {years.map((yr) => (
              <text key={yr} x={x(kOfYear(yr))} y={H - 8} textAnchor="middle">
                {yr}
              </text>
            ))}
          </g>
          {refs.map((r, i) => (
            <g key={r.label}>
              <line className={i ? 'ref alt' : 'ref'} x1={m.l} x2={w - m.r} y1={y(r.v)} y2={y(r.v)} />
              {!refKey && (
                <text className="reft" x={m.l + 6} y={y(r.v) - 6}>
                  {r.label}
                </text>
              )}
            </g>
          ))}
          {path.bridge && <path className="ln gap" d={path.bridge} />}
          {path.solid && <path className="ln" d={path.solid} />}
          {pts.map((p) =>
            p !== last && (mode === 'y' || solo.has(p.k)) ? <circle key={p.k} className="dot" cx={x(p.k)} cy={y(p.v)} r={4} /> : null,
          )}
          <circle className="dot now" cx={x(last.k)} cy={y(last.v)} r={5} />
          <text className="lbl" x={lastLabelX} y={lastLabelY} textAnchor="end">
            {fmt(last.v)}
          </text>
          {h && (
            <g>
              <line className="xh" x1={x(h.k)} x2={x(h.k)} y1={m.t} y2={m.t + ih} />
              <circle className="ring" cx={x(h.k)} cy={y(h.v)} r={6} />
            </g>
          )}
        </svg>
      )}
      {(keys.length > 0 || (shown.length > 0 && bandLabel)) && (
        <p className="refkey">
          {keys.map((r) => (
            <span key={r.label}>
              <svg width="24" height="8" aria-hidden="true">
                <line className={r.cls} x1="2" x2="22" y1="4" y2="4" />
              </svg>
              {r.label}
            </span>
          ))}
          {shown.length > 0 && bandLabel && (
            <span>
              <svg width="18" height="12" aria-hidden="true">
                <rect className="hike" x="1" y="1" width="16" height="10" />
              </svg>
              {bandLabel}
            </span>
          )}
        </p>
      )}
    </div>
  );
}
