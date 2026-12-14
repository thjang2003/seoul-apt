import type { CostBreakdown } from '../lib/costs';
import { pct, won } from '../lib/format';

/** 부대비용 항목별 금액 */
export function CostList({ b }: { b: CostBreakdown }) {
  const rows: [string, string, number][] = [
    [b.rural > 0 ? '취득세·교육세·농특세' : '취득세·지방교육세', pct(b.acqTotal / b.price, 2, false), b.acqTotal],
    ['중개보수', `상한 ${pct(b.brokerageRate, 1, false)}+부가세`, b.brokerage],
    ['등기·법무', '추정', b.registration],
  ];
  return (
    <dl className="costs">
      {rows.map(([t, s, v]) => (
        <div key={t}>
          <dt>
            {t} <span>{s}</span>
          </dt>
          <dd>{won(v)}</dd>
        </div>
      ))}
      <div className="sum">
        <dt>부대비용 합계</dt>
        <dd>{won(b.total)}</dd>
      </div>
    </dl>
  );
}
