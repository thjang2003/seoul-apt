// 기준 하나의 구간별 과거 검증 (scripts/backtest_signals_v6.py → backtest.json buckets, docs/backtest.md "구간별 비교").
// 값 = 구간에 든 단지들의 이듬해 ㎡당 중위가 변화 − 같은 구·같은 시점 가운데 (시점 평균, %p). 과거 기록이며 예측이 아니다.
import { MINUS } from '../lib/format';
import { evidencePoints } from '../lib/score';
import type { BucketResult, Regimes } from '../lib/types';

const pp = (v: number | null | undefined) =>
  v == null || !Number.isFinite(v) ? '—' : `${v < 0 ? MINUS : v > 0 ? '+' : ''}${Math.abs(v * 100).toFixed(1)}%p`;

interface Props {
  br: BucketResult;
  scale: number;
  regimes?: Regimes;
  /** 기준 시점 수와 첫·끝 연도 (설명 문장) */
  dates: string[];
  /** 강조할 구간 (상세 화면에서 이 단지가 든 구간) */
  sel?: number | null;
  /** 접지 않고 펼쳐 둘지 */
  open?: boolean;
}

export function BucketTable({ br, scale, regimes, dates, sel, open }: Props) {
  const camps = regimes ? Object.keys(regimes.camps).filter((c) => br.byg?.[c]) : [];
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
      {camps.length > 0 && regimes && (
        <div className="bk-scroll">
          <table className="bk-t">
            <thead>
              <tr>
                <th>구간 (함께 고려)</th>
                {camps.map((c) => (
                  <th key={c} className="camp">
                    {regimes.camps[c].replace(/ 정부$/, '')}
                    <small>정부 {regimes.by_date.filter((d) => d[1] === c).length}개 시점</small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {br.labels.map((lab, k) => (
                <tr key={lab} className={sel === k ? 'sel' : undefined}>
                  <td>{lab}</td>
                  {camps.map((c) => {
                    const g = br.byg![c];
                    return (
                      <td key={c}>
                        {pp(g.joint[k])}
                        <small>
                          +{g.jpos[k] ?? 0}/{g.dates[k] ?? 0}
                        </small>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="note">
        {y0}~{y1}년 {dates.length}개 시점마다 이 구간 단지들이 이듬해 같은 구 가운데보다 몇 %p 더(+)·덜(−) 올랐는지의 평균입니다. 작은
        글씨는 +였던 시점 수 / 값이 있는 시점 수와 단지×시점 수입니다. 단독은 이 기준만 나눠 본 값, 함께 고려는 다른 기준이 같을 때의
        차이입니다. 점수는 함께 고려한 값을 시점마다 엇갈린 만큼 줄여 매깁니다(±{Math.round(scale * 100)}%p → 0·100점, &quot;과거 검증
        반영&quot;을 고를 때).
        {camps.length > 0 &&
          ' 정부 계열별 값은 같은 시기의 금리·경기·공급과 섞여 있어 정책만의 효과가 아닙니다.'}{' '}
        과거 기록이며 앞으로도 그렇다는 보장은 없습니다.
      </p>
    </details>
  );
}
