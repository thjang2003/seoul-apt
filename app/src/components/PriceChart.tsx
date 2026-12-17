// 선 차트: 분기 또는 연도별 값(기본은 중위 거래가). 선은 단조 3차 곡선으로 부드럽게 그리고(점 사이에서
// 없던 고점·저점을 만들지 않음), 자료가 없던 기간은 앞뒤 값을 옅은 선으로 이어 끊기지 않게 한다(v0.14).
// 누르거나 끌면(키보드는 ←/→) 그 기간의 값이 차트 위 한 줄에 나온다.
// 같은 차트로 구 대비 상대 위치·비교 단지와의 가격 비율도 그린다(fmt·refs·read로 표기만 바꾼다).
// 바탕 음영(bands)으로 기간을 표시할 수 있다(가격 추이의 기준금리 인상 기간, v0.16~).
// 아래 띠(strip)로 다른 값을 같은 시간축에 따로 그릴 수 있다(가격 추이 아래 한국은행 기준금리, v0.26~). 두 번째 세로축을 같은 그림에
// 겹치지 않는다: 두 축의 범위를 어떻게 잡느냐에 따라 두 선이 붙거나 엇갈려 보여 없는 관계를 만들 수 있어서다. 띠의 세로축은 0%부터.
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

/** 아래 띠 (가격 추이의 기준금리, v0.26~): 같은 시간축, 따로 세운 세로축(0부터) */
export interface Strip {
  /** [시작, 끝, 값] (k와 같은 단위, 이어진 계단) */
  segs: [number, number, number][];
  /** 띠 이름 (띠 왼쪽 위) */
  title: string;
  /** 값 표기 (예: 3.25%) */
  fmt: (v: number) => string;
  /** 누른 기간 k의 한 줄 (없으면 null) */
  read: (k: number) => string | null;
  /** 스크린 리더용 설명 */
  aria: string;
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
  /** 아래 띠 (v0.26~) */
  strip?: Strip;
}

export const periodLabel = (k: number, mode: 'q' | 'y') => (mode === 'q' ? qLabel(k) : `${k}년`);

export function PriceChart({ pts, mode, k0, k1, refs = [], idle, fmt = eok, read, aria, refKey = false, gapLabel, bands = [], bandLabel, strip }: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hi, setHi] = useState<number | null>(null);
  if (!pts.length) return <p className="note">표시할 거래가 없습니다.</p>;

  const H0 = w < 520 ? 220 : 280;
  const m = { l: 50, r: 16, t: 22, b: 30 };
  const iw = Math.max(10, w - m.l - m.r);
  const ih = H0 - m.t - m.b;
  const vals = pts.map((p) => p.v);
  for (const r of refs) vals.push(r.v);
  const rng = niceRange(Math.min(...vals), Math.max(...vals), 4);
  // 띠가 있으면 양 끝에 반 기간씩 둬서 그림 칸이 첫 기간 시작 ~ 마지막 기간 끝(달력)과 같게 한다. 연 단위에서 점은 해의 가운데(7월 초)에
  // 있어 그냥 두면 마지막 해 하반기의 금리 변화가 잘린다(2026년 7·8·11월 인상)
  const kL = strip ? k0 - 0.5 : k0;
  const span = Math.max(1, (strip ? k1 + 0.5 : k1) - kL);
  const x = (k: number) => m.l + ((k - kL) / span) * iw;
  const y = (v: number) => m.t + ih - ((v - rng.lo) / (rng.hi - rng.lo)) * ih;
  const cx = (px: number) => Math.max(m.l, Math.min(m.l + iw, px));

  // 아래 띠: 그림 칸에 걸치는 구간만. 가격 그림 높이는 그대로 두고 띠 이름 줄과 띠 높이만큼 늘린다(연도 눈금은 맨 아래 하나로 함께 쓴다)
  const sv = strip ? strip.segs.filter(([a, b]) => x(b) > m.l + 0.5 && x(a) < m.l + iw - 0.5) : [];
  const hasStrip = sv.length > 0;
  const SG = hasStrip ? 22 : 0;
  const SH = hasStrip ? (w < 520 ? 46 : 58) : 0;
  const H = H0 + SG + SH;
  const sTop = m.t + ih + SG;
  const sBot = sTop + SH;
  const sHi = hasStrip ? Math.max(1, Math.ceil(Math.max(...sv.map((s) => s[2])) + 0.25)) : 1;
  const ys = (v: number) => sBot - (v / sHi) * SH;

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
    const k = kL + ((e.clientX - r.left - m.l) / iw) * span;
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

  // 띠: 계단선, 이름은 지금(오른쪽 끝)·최고·최저만. 글자가 띠 위로 나가면 선 아래에, 가로로 겹치면 최고·최저를 뺀다
  let sPath = '';
  const sLabs: { x: number; y: number; t: string; a: 'end' | 'middle'; now?: boolean }[] = [];
  if (hasStrip && strip) {
    sv.forEach(([a, b, v], i) => {
      sPath += i === 0 ? `M${cx(x(a))},${ys(v)}H${cx(x(b))}` : `V${ys(v)}H${cx(x(b))}`;
    });
    const ly = (v: number) => (ys(v) - 5 - 11 < sTop ? ys(v) + 14 : ys(v) - 5);
    const tw = (t: string) => t.length * 7;
    const end = sv[sv.length - 1];
    const ex = cx(x(end[1]));
    const boxes: [number, number][] = [[ex - tw(strip.fmt(end[2])), ex]];
    sLabs.push({ x: ex, y: ly(end[2]), t: strip.fmt(end[2]), a: 'end', now: true });
    const hi = sv.reduce((p, c) => (c[2] > p[2] ? c : p));
    const lo = sv.reduce((p, c) => (c[2] < p[2] ? c : p));
    for (const sg of [hi, lo]) {
      if (Math.abs(sg[2] - end[2]) < 1e-9) continue;
      const t = strip.fmt(sg[2]);
      const half = tw(t) / 2;
      const mx = Math.max(m.l + half, Math.min(m.l + iw - half, (cx(x(sg[0])) + cx(x(sg[1]))) / 2));
      const bx: [number, number] = [mx - half - 6, mx + half + 6];
      if (boxes.some(([p, q]) => bx[0] < q && bx[1] > p)) continue;
      boxes.push(bx);
      sLabs.push({ x: mx, y: ly(sg[2]), t, a: 'middle' });
    }
  }
  const hRead = h && hasStrip && strip ? strip.read(h.k) : null;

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
        {hRead && <> · {hRead}</>}
      </p>
      {w > 0 && (
        <svg
          width={w}
          height={H}
          tabIndex={0}
          role="img"
          aria-label={
            (aria ??
              `${mode === 'q' ? '분기' : '연도'}별 중위 거래가 차트. ${periodLabel(pts[0].k, mode)}부터 ${periodLabel(last.k, mode)}까지. 아래 표로 보기에 같은 값이 있습니다.`) +
            (hasStrip && strip ? ` ${strip.aria}` : '')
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
          {hasStrip &&
            shown.map(([a, b]) => <rect key={`s${a}`} className="hike" x={a} y={sTop} width={b - a} height={SH} />)}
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
          {hasStrip && strip && (
            <g className="strip">
              <text className="stt" x={m.l} y={sTop - 7}>
                {strip.title}
              </text>
              <g className="grid">
                <line x1={m.l} x2={w - m.r} y1={sTop} y2={sTop} />
                <line x1={m.l} x2={w - m.r} y1={sBot} y2={sBot} />
              </g>
              <g className="axis">
                <text x={m.l - 8} y={sTop + 4} textAnchor="end">
                  {strip.fmt(sHi).replace('.00', '')}
                </text>
                <text x={m.l - 8} y={sBot + 4} textAnchor="end">
                  {strip.fmt(0).replace('.00', '')}
                </text>
              </g>
              <path className="rate" d={sPath} />
              {sLabs.map((l) => (
                <text key={l.t + l.x} className={l.now ? 'rlbl now' : 'rlbl'} x={l.x} y={l.y} textAnchor={l.a}>
                  {l.t}
                </text>
              ))}
            </g>
          )}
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
              <line className="xh" x1={x(h.k)} x2={x(h.k)} y1={m.t} y2={hasStrip ? sBot : m.t + ih} />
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
