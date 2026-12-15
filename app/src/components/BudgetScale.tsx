// 시작 화면의 눈금자: 선택한 구 단지(면적 그룹별)의 지금 기준 가격(추정) 분포 위에
// 매수 가능 최대 가격을 바늘로(내 조건으로 찾기), 또는 입력한 가격대를 띠로(가격대로 찾기) 표시한다.
// 진한 막대가 조건 안이다.
import { useState, type PointerEvent } from 'react';
import { eok } from '../lib/format';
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
  range?: [number | null, number | null];
}

/** 아래쪽은 각지고 위쪽 모서리만 둥근 막대 */
function bar(x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

const T = 34; // 바늘 이름표 자리
const H = 88; // 막대 높이
const A = 26; // 축 글자 자리

export function BudgetScale({ units, afford, costs, loading, range }: Props) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [hov, setHov] = useState<number | null>(null);

  const [lo, hi] = range ?? [null, null];
  const ref0 = range ? (hi ?? (lo != null ? lo * 1.5 : 100000)) : afford.budget;
  const base = Math.max(ref0, 10000) * 1.6;
  const step = niceStep(base, w < 520 ? 4 : 6);
  const D = Math.ceil(base / step) * step;
  const nb = w < 520 ? 30 : 60;
  const bw = D / nb;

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
  const bandL = range ? x(Math.min(lo ?? 0, D)) : 0;
  const bandR = range ? x(Math.min(hi ?? D, D)) : 0;
  const inLabel = range ? '가격대 안' : '예산 안';

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.floor(((e.clientX - r.left) / r.width) * nb);
    setHov(i >= 0 && i < nb ? i : null);
  };

  let cap: string;
  if (loading) cap = '단지 자료를 불러오는 중…';
  else if (units.length === 0) cap = '지역을 고르면 단지별 지금 기준 가격 분포가 여기에 나옵니다.';
  else if (hov != null)
    cap = `${eok(hov * bw)}~${eok((hov + 1) * bw)}: ${ok[hov] + no[hov]}개 중 ${inLabel} ${ok[hov]}개`;
  else
    cap =
      `막대 하나는 지금 기준 가격(추정)이 그 구간에 드는 단지·면적 수입니다. 진한 막대가 ${inLabel}(${nOk}개)` +
      (over ? `, ${eok(D)} 넘는 ${over}개는 생략했습니다.` : '입니다.');
  const rangeText = range ? `${lo != null ? eok(lo) : '0'}~${hi != null ? eok(hi) : ''}` : '';

  return (
    <div className="scale" ref={ref}>
      {w > 0 && (
        <svg
          width={w}
          height={T + H + A}
          role="img"
          aria-label={
            range
              ? `가격대 ${rangeText}. 선택 지역 단지·면적 ${units.length}개 중 ${nOk}개가 가격대 안입니다.`
              : `매수 가능 최대 가격 ${eok(afford.small)}. 선택 지역 단지·면적 ${units.length}개 중 ${nOk}개가 예산 안입니다.`
          }
          onPointerMove={onMove}
          onPointerDown={onMove}
          onPointerLeave={() => setHov(null)}
        >
          {range && bandR > bandL && <rect className="band" x={bandL} y={T - 8} width={bandR - bandL} height={H + 8} />}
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
          {range && bandR > bandL && (
            <g className="needle">
              {lo != null && lo > 0 && <line x1={bandL} x2={bandL} y1={T - 8} y2={T + H} />}
              {hi != null && hi < D && <line x1={bandR} x2={bandR} y1={T - 8} y2={T + H} />}
              <text x={Math.min(Math.max((bandL + bandR) / 2, 52), w - 52)} y={T - 21} textAnchor="middle">
                {rangeText}
              </text>
            </g>
          )}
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
