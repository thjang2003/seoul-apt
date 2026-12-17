// 증여세 계산 내역 (v0.19): 증여재산공제·혼인출산 공제 → 과세표준 → 산출세액 → 할증·이미 낸 세금·신고세액공제 → 증여세
import { pct, won } from '../lib/format';
import type { GiftTax } from '../lib/gift';
import type { GiftConfig } from '../lib/types';

const MINUS = '−';

export function GiftList({ t, cfg, donor }: { t: GiftTax; cfg: GiftConfig; donor: string }) {
  const rows: [string, string, string][] = [];
  if (t.prior > 0) rows.push(['10년 안에 받은 증여', '같은 분에게 받은 금액을 더해 계산', won(t.prior)]);
  rows.push([
    '증여재산공제',
    t.dedLimit > 0 ? `${donor} ${won(t.dedLimit)}까지 (10년 합산)` : `${donor}: 공제 없음`,
    t.ded > 0 ? `${MINUS}${won(t.ded)}` : '0원',
  ]);
  if (t.marriage > 0) rows.push(['혼인·출산 공제', `${won(cfg.marriage.amount)}까지`, `${MINUS}${won(t.marriage)}`]);
  rows.push(['과세표준', t.base > 0 && t.base < cfg.min_base ? `${won(cfg.min_base)} 미만이라 세금 없음` : '', won(t.base)]);
  if (t.calc > 0) {
    rows.push(['산출세액', `세율 ${pct(t.rate, 0, false)} 구간 (누진공제 반영)`, won(t.calc)]);
    if (t.surcharge > 0) rows.push(['세대생략 할증', `산출세액의 ${pct(cfg.skip_generation.rate, 0, false)}`, `+${won(t.surcharge)}`]);
    if (t.paid > 0) rows.push(['이미 낸 증여세', '10년 안 증여에 매긴 세액', `${MINUS}${won(t.paid)}`]);
    rows.push(['신고세액공제', `기한 안 신고 ${pct(cfg.filing_credit.rate, 0, false)}`, `${MINUS}${won(t.filing)}`]);
  }
  return (
    <dl className="costs gift" aria-label="증여세 계산 내역">
      {rows.map(([a, s, v]) => (
        <div key={a}>
          <dt>
            {a} {s && <span>{s}</span>}
          </dt>
          <dd>{v}</dd>
        </div>
      ))}
      <div className="sum">
        <dt>
          증여세 <span>{t.tax > 0 ? `받는 돈의 ${pct(t.tax / t.amount, 1, false)}` : '낼 세금 없음'}</span>
        </dt>
        <dd>{won(t.tax)}</dd>
      </div>
      <div>
        <dt>
          집 사는 데 보탤 돈 <span>증여액 − 증여세</span>
        </dt>
        <dd>{won(t.net)}</dd>
      </div>
    </dl>
  );
}
