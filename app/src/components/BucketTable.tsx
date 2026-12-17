// 기준 하나의 구간별 과거 검증 (scripts/backtest_signals_v7.py → backtest.json buckets, docs/backtest.md "구간별 비교").
// 값 = 구간에 든 단지들의 이듬해 ㎡당 중위가 변화 − 같은 구·같은 시점 가운데 (시점 평균, %p). 과거 기록이며 예측이 아니다.
// 나눠 보기(v0.16~): 비교한 해의 정부 계열·서울 시장 흐름·주가·금리 흐름별로 같은 값을 고를 수 있다(buckets.*.byd).
// v0.15 자료(byg, 정부 계열만)도 읽는다.
import { useState } from 'react';
import { MINUS } from '../lib/format';
import { evidencePoints } from '../lib/score';
import type { BacktestDim, BucketGroupStat, BucketResult, Regimes } from '../lib/types';
import { Seg } from './Seg';

const pp = (v: number | null | undefined) =>
  v == null || !Number.isFinite(v) ? '—' : `${v < 0 ? MINUS : v > 0 ? '+' : ''}${Math.abs(v * 100).toFixed(1)}%p`;

/** 나눠 보기 순서와 짧은 이름 (버튼) */
const DIM_ORDER = ['gov', 'market', 'kospi', 'base_rate'];
const DIM_SHORT: Record<string, string> = { gov: '정부 계열', market: '시장 흐름', kospi: '주가', base_rate: '금리' };
const DIM_NOTE: Record<string, string> = {
  gov: '정부 계열별 값은 같은 시기의 금리·경기·공급과 섞여 있어 정책만의 효과가 아닙니다.',
  market: '시장 흐름은 비교한 해(이듬해)의 서울 같은 단지 기준 변화로 나눈 것이라 그해가 지나야 알 수 있습니다.',
  kospi: '주가 흐름은 비교한 해의 코스피 12개월 평균 변화로 나눈 것이라 그해가 지나야 알 수 있고, 같은 시기의 다른 요인과 섞여 있습니다.',
  base_rate: '금리 흐름은 비교한 해의 기준금리 12개월 평균 차이로 나눈 것이라 그해가 지나야 알 수 있고, 같은 시기의 다른 요인과 섞여 있습니다.',
};

interface Split {
  key: string;
  name: string;
  groups: { g: string; label: string; sub: string; stat: BucketGroupStat }[];
}

/** 이 기준에서 고를 수 있는 나눠 보기 (묶음이 둘 이상인 것만) */
export function splitsOf(br: BucketResult, dims?: Record<string, BacktestDim>, regimes?: Regimes): Split[] {
  if (br.byd && dims) {
    const keys = [...DIM_ORDER.filter((k) => dims[k]), ...Object.keys(dims).filter((k) => !DIM_ORDER.includes(k))];
    return keys
      .filter((k) => br.byd?.[k])
      .map((k) => {
        const d = dims[k];
        return {
          key: k,
          name: DIM_SHORT[k] ?? d.name,
          groups: Object.keys(d.labels)
            .filter((g) => br.byd![k][g])
            .map((g) => {
              const n = d.by_date.filter((x) => x === g).length;
              return {
                g,
                label: k === 'gov' ? d.labels[g].replace(/ 정부$/, '') : d.labels[g],
                sub: k === 'gov' ? `정부 ${n}개 시점` : `${n}개 시점`,
                stat: br.byd![k][g],
              };
            }),
        };
      })
      .filter((s) => s.groups.length > 1);
  }
  if (br.byg && regimes) {
    const groups = Object.keys(regimes.camps)
      .filter((c) => br.byg?.[c])
      .map((c) => ({
        g: c,
        label: regimes.camps[c].replace(/ 정부$/, ''),
        sub: `정부 ${regimes.by_date.filter((d) => d[1] === c).length}개 시점`,
        stat: br.byg![c],
      }));
    return groups.length > 1 ? [{ key: 'gov', name: DIM_SHORT.gov, groups }] : [];
  }
  return [];
}

interface Props {
  br: BucketResult;
  scale: number;
  /** 나눠 보기 정의 (backtest.json dims, v0.16~) */
  dims?: Record<string, BacktestDim>;
  /** v0.15 자료의 정부 계열 (dims가 없을 때) */
  regimes?: Regimes;
  /** 기준 시점 수와 첫·끝 연도 (설명 문장) */
  dates: string[];
  /** 강조할 구간 (상세 화면에서 이 단지가 든 구간) */
  sel?: number | null;
  /** 접지 않고 펼쳐 둘지 */
  open?: boolean;
}

export function BucketTable({ br, scale, dims, regimes, dates, sel, open }: Props) {
  const splits = splitsOf(br, dims, regimes);
  const [pick, setPick] = useState<string>(splits[0]?.key ?? '');
  const sp = splits.find((s) => s.key === pick) ?? splits[0];
  const y0 = dates[0]?.slice(0, 4);
  const y1 = dates[dates.length - 1]?.slice(0, 4);
  return (
    <details className="bk" open={open}>
      <summary>과거 검증 자세히 (구간별 이듬해 상승률 차이)</summary>
      <div className="bk-scroll">
        <table className="bk-t">
          <thead>
            <tr>
              <th>구간</th>
              <th>단독</th>
              <th>함께 고려</th>
              <th>점수</th>
            </tr>
          </thead>
          <tbody>
            {br.labels.map((lab, k) => (
              <tr key={lab} className={sel === k ? 'sel' : undefined}>
                <td>
                  {lab}
                  <small>{br.n[k]?.toLocaleString('ko-KR') ?? 0}개</small>
                </td>
                <td>
                  {pp(br.uni[k])}
                  <small>
                    +{br.upos[k] ?? 0}/{br.udates[k] ?? 0}
                  </small>
                </td>
                <td>
                  {pp(br.joint[k])}
                  <small>
                    +{br.jpos[k] ?? 0}/{br.udates[k] ?? 0}
                  </small>
                </td>
                <td>{Math.round(evidencePoints(br.used[k], scale))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sp && (
        <>
          <div className="bk-dim">
            <span>나눠 보기</span>
            {splits.length > 1 ? (
              <Seg
                label="나눠 보기"
                value={sp.key}
                onChange={setPick}
                options={splits.map((s) => [s.key, s.name] as [string, string])}
              />
            ) : (
              <b>{sp.name}</b>
            )}
          </div>
          <div className="bk-scroll">
            <table className="bk-t">
              <thead>
                <tr>
                  <th>구간 (함께 고려)</th>
                  {sp.groups.map((c) => (
                    <th key={c.g} className="camp">
                      {c.label}
                      <small>{c.sub}</small>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {br.labels.map((lab, k) => (
                  <tr key={lab} className={sel === k ? 'sel' : undefined}>
                    <td>{lab}</td>
                    {sp.groups.map((c) => (
                      <td key={c.g}>
                        {pp(c.stat.joint[k])}
                        <small>
                          +{c.stat.jpos[k] ?? 0}/{c.stat.dates[k] ?? 0}
                        </small>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="note">
        {y0}~{y1}년 {dates.length}개 시점마다 이 구간 단지들이 이듬해 같은 구 가운데보다 몇 %p 더(+)·덜(−) 올랐는지의 평균입니다. 작은
        글씨는 +였던 시점 수 / 값이 있는 시점 수와 단지×시점 수입니다. 단독은 이 기준만 나눠 본 값, 함께 고려는 다른 기준이 같을 때의
        차이입니다. 점수는 함께 고려한 값을 시점마다 엇갈린 만큼 줄여 매깁니다(±{Math.round(scale * 100)}%p → 0·100점, &quot;과거 검증
        반영&quot;을 고를 때).
        {sp && ` ${DIM_NOTE[sp.key] ?? ''}`} 과거 기록이며 앞으로도 그렇다는 보장은 없습니다.
      </p>
    </details>
  );
}
