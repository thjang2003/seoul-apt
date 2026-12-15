// 지금 기준 가격(추정) 계산 보기: 쓴 거래와 보정, 구 가격 흐름, 과거 검증 오차 (v0.8~)
// 계산은 data_pipeline/now_price.py, 검증은 scripts/backtest_now_price_v1.py → now_check.json
import { useEffect, useState } from 'react';
import { loadNowCheck } from '../lib/data';
import { daysBetween, dot, eok, num, pct, won, ymLabel } from '../lib/format';
import type { DetailUnit, Meta, NowCheck, Unit } from '../lib/types';

/** 일수 구간 (하한, 상한] → "1개월 안", "6~12개월 전" */
function ageText(lo: number, hi: number) {
  const m = (d: number) => Math.min(12, Math.round(d / 30.4));
  return lo < 0 ? `${m(hi)}개월 안` : `${m(lo)}~${m(hi)}개월 전`;
}

function median(xs: number[]): number | null {
  const s = [...xs].sort((a, b) => a - b);
  const n = s.length;
  if (!n) return null;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
}

/** 시점별 오차 중위 → "3.3~9.1%, 가운데 3.9%" */
function spread(xs: number[]) {
  if (!xs.length) return '—';
  const lo = Math.min(...xs);
  const hi = Math.max(...xs);
  return `${pct(lo, 1, false).replace('%', '')}~${pct(hi, 1, false)}, 가운데 ${pct(median(xs), 1, false)}`;
}

interface Props {
  meta: Meta;
  gu: string;
  guName: string;
  unit: Unit;
  det: DetailUnit;
}

export function NowCalc({ meta, gu, guName, unit, det }: Props) {
  const [ck, setCk] = useState<NowCheck | null>(null);
  useEffect(() => {
    let live = true;
    loadNowCheck().then(
      (c) => live && setCk(c),
      () => live && setCk(null),
    );
    return () => {
      live = false;
    };
  }, []);

  const nb = meta.now_price;
  const nt = det.nt ?? [];
  if (!nb || unit.nw == null || unit.na == null || nt.length === 0) return null;
  const tgt = ymLabel(nb.target);
  const age = daysBetween(unit.ld, meta.as_of);
  const bin = ck?.by_age.find(([lo, hi]) => age > lo && age <= hi);
  const gch = nb.ch12.gu[gu];
  const first = ck?.dates[ck.dates.length - 1];
  const last = ck?.dates[0];

  return (
    <details className="tbl now">
      <summary>지금 기준 가격은 이렇게 구했습니다</summary>
      <p className="note">
        최근 12개월 거래 중 가장 최근 것부터 최대 {nb.last_trades}건(가장 최근 거래에서 {nb.max_gap_months}개월 안)을 골라, 계약한
        달부터 {tgt}까지 {guName} 아파트값이 움직인 만큼 맞췄습니다. {tgt} 뒤 거래는 그대로 씁니다.
        {gch != null &&
          ` ${guName} 아파트값은 같은 단지끼리 견줘 최근 12개월 동안 ${pct(gch)} 움직였습니다(서울 ${pct(nb.ch12.seoul)}).`}
      </p>
      <table>
        <thead>
          <tr>
            <th>계약일</th>
            <th>층·전용</th>
            <th>거래가</th>
            <th>{tgt} 수준</th>
          </tr>
        </thead>
        <tbody>
          {nt.map(([d, fl, p, a, f], i) => (
            <tr key={i}>
              <td>{dot(d)}</td>
              <td>
                {fl != null ? `${fl}층` : '—'}
                <small>{a}㎡</small>
              </td>
              <td>{eok(p)}</td>
              <td>
                {eok(p * f)}
                <small>{f === 1 ? '그대로' : pct(f - 1)}</small>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        면적이 조금씩 달라도 견줄 수 있게 ㎡당 가격으로 바꿔 가운데 값(㎡당 {num(unit.nw / unit.na)}만원)을 구하고, 이 면적 그룹의 보통
        전용면적(최근 12개월 거래의 가운데 값 {unit.na}㎡)을 곱해 {won(unit.nw)}입니다.
      </p>
      {ck && first && last && (
        <p className="note">
          과거 {ck.dates.length}개 시점({dot(first)}~{dot(last)}, 6개월 간격)에 그때까지의 거래만으로 같은 방법을 써 보니, 그 뒤{' '}
          {ck.hold_months}개월 실제 거래가와의 차이(단지별 차이의 중위값)가 시점마다 {spread(ck.now.mdape)}였습니다. 최근 12개월
          중위가로는 {spread(ck.med12.mdape)}였습니다.
          {bin &&
            bin[3] != null &&
            bin[4] != null &&
            ` 이 단지처럼 마지막 거래가 ${ageText(bin[0], bin[1])}인 경우(모든 시점 합쳐 ${num(bin[2])}건)는 차이 중위값 ${pct(bin[3], 1, false)}, 10곳 중 1곳은 ${pct(bin[4], 0, false)} 넘게 차이 났습니다.`}
        </p>
      )}
      <p className="note">
        실거래로 만든 추정치이며 매물 호가나 앞으로의 가격과 다를 수 있습니다. 최근 1~2개월 거래는 신고가 늦어 빠져 있을 수 있습니다.
      </p>
    </details>
  );
}
