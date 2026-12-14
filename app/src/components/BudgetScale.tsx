// 시작 화면의 눈금자: 선택한 구 단지(면적 그룹별)의 최근 12개월 중위가 분포 위에
// 매수 가능 최대 가격을 바늘로 표시한다. 진한 막대가 예산 안이다.
import { useState, type PointerEvent } from 'react';
import { eok } from '../lib/format';
import { maxFor, type Afford } from '../lib/recommend';
import { niceStep } from '../lib/scale';
import type { Costs, Unit } from '../lib/types';
import { useWidth } from '../lib/useWidth';

interface Props {
  units: Unit[];
  afford: Afford;
  costs: Costs;
  loading: boolean;
}

/** 아래쪽은 각지고 위쪽 모서리만 둥근 막대 */
function bar(x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

const T = 34; // 바늘 이름표 자리
const H = 88; // 막대 높이
const A = 26; // 축 글자 자리

export function BudgetScale({ units, afford, costs, loading }: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hov, setHov] = useState<number | null>(null);

  const base = Math.max(afford.budget, 10000) * 1.6;
  const step = niceStep(base, w < 520 ? 4 : 6);
  const D = Math.ceil(base / step) * step;
  const nb = w < 520 ? 30 : 60;
  const bw = D / nb;

  const ok = new Array<number>(nb).fill(0);
  const no = new Array<number>(nb).fill(0);
  let over = 0;
  let nOk = 0;
  for (const u of units) {
    const max = maxFor(u, afford, costs);
    const yes = max != null && u.med <= max;
    if (yes) nOk++;
    if (u.med >= D) {
      over++;
      continue;
    }
    const i = Math.min(nb - 1, Math.floor(u.med / bw));
    (yes ? ok : no)[i]++;
  }
  const top = Math.max(1, ...ok.map((v, i) => v + no[i]));
  const x = (v: number) => (v / D) * w;
  const colW = w / nb;
  const gap = colW > 6 ? 2 : 1;
  const ticks: number[] = [];
  for (let v = 0; v <= D + step / 2; v += step) ticks.push(v);
  const needle = afford.small != null ? x(afford.small) : null;

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.floor(((e.clientX - r.left) / r.width) * nb);
    setHov(i >= 0 && i < nb ? i : null);
  };

  let cap: string;
  if (loading) cap = '단지 자료를 불러오는 중…';
  else if (units.length === 0) cap = '지역을 고르면 단지별 중위가 분포가 여기에 나옵니다.';
  else if (hov != null)
    cap = `${eok(hov * bw)}~${eok((hov + 1) * bw)}: ${ok[hov] + no[hov]}개 중 예산 안 ${ok[hov]}개`;
  else
    cap =
      `막대 하나는 최근 12개월 중위가가 그 구간에 드는 단지·면적 수입니다. 진한 막대가 예산 안(${nOk}개)` +
      (over ? `, ${eok(D)} 넘는 ${over}개는 생략했습니다.` : '입니다.');

  return (
    <div className="scale" ref={ref}>
      {w > 0 && (
        <svg
          width={w}
          height={T + H + A}
          role="img"
          aria-label={`매수 가능 최대 가격 ${eok(afford.small)}. 선택 지역 단지·면적 ${units.length}개 중 ${nOk}개가 예산 안입니다.`}
          onPointerMove={onMove}
          onPointerDown={onMove}
          onPointerLeave={() => setHov(null)}
        >
          <g className="hist">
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
          <g className="axis">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={T + H} y2={T + H + 5} />
                <text x={x(t)} y={T + H + 20} textAnchor={t === 0 ? 'start' : t >= D ? 'end' : 'middle'}>
                  {t === 0 ? '0' : eok(t)}
                </text>
              </g>
            ))}
          </g>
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
