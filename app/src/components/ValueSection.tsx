// 상세 "조건 대비 가격" (v0.15~): 지금 기준 가격과 예상 가격(같은 구에서 가까운 단지들의 ㎡당 시세를 이 단지 조건으로 고친 값),
// 예상에 쓴 주변 단지와 몫, 조건 보정 기준, 정확도와 한계, 구간별 과거 검증. 방법은 docs/value.md.
// v0.20~: 같은 평형(면적 그룹) 단지끼리만 비교한다(meta.value.same_group, 2026-12-17 사용자 요청).
// v0.21~: 비교 단지는 세대수가 meta.value.comp_min_hh(200) 이상인 단지만 쓴다(2026-12-17 사용자 요청). 이 단지가 작으면 따로 알린다.
// v0.23~: 세대수를 모르는 단지는 값을 싣지 않고 까닭을 적는다(meta.value.hide_unknown_hh, 2026-12-17 사용자 결정).
import { MINUS, num, won } from '../lib/format';
import { priceOf } from '../lib/recommend';
import { bucketOf, evidencePoints } from '../lib/score';
import type { Backtest, DetailUnit, Meta, Unit } from '../lib/types';
import { BAND_NAMES, condText, hhClass, minHh, sameGroup, unknownErr, valueBand, valueHidden, vrPct } from '../lib/value';
import { BucketTable } from './BucketTable';
import { Fold } from './Fold';
import type { ReactNode } from 'react';

interface Props {
  meta: Meta;
  unit: Unit;
  det: DetailUnit;
  /** 이 구 단지 이름 */
  names: Record<string, string>;
  /** 면적 그룹 → "84형" */
  groupLabel: (g: string) => string;
  bt: Backtest | null;
}

const sharePct = (v: number) => (v >= 0.995 ? '100%' : v < 0.005 ? '1% 미만' : `${Math.round(v * 100)}%`);
const effPct = (v: number) => `${v < 0 ? MINUS : '+'}${Math.abs(v * 100).toFixed(1)}%`;

/** 최근 12개월 거래 수 → 정확도 표의 구간 이름 */
function nLabel(n: number): string {
  if (n <= 1) return '1건';
  if (n === 2) return '2건';
  if (n <= 4) return '3~4건';
  if (n <= 9) return '5~9건';
  return '10건 이상';
}

export function ValueSection({ meta, unit, det, names, groupLabel, bt }: Props) {
  const vm = meta.value;
  if (!vm) return null;
  // 접고 펼 수 있는 항목 (v0.27~)
  const fold = (body: ReactNode) => (
    <Fold id="value" title="조건 대비 가격">
      {body}
    </Fold>
  );
  const v = unit.vr;
  const band = valueBand(v, vm.label);
  if (v == null && valueHidden(unit.hh, vm)) {
    const mh0 = minHh(vm);
    const ue = unknownErr(vm);
    return fold(
      <>
        <p className="note">
          이 단지는 세대수 정보가 없어(공동주택 단지 정보에 없는 작은 단지가 대부분) 조건 대비 가격을 싣지 않습니다. 예상 가격은{' '}
          {mh0 ? `${mh0.toLocaleString('ko-KR')}세대 이상 ` : ''}
          {sameGroup(vm) ? '같은 평형 ' : ''}단지 시세로 맞히는데, 세대수를 모르면 규모 차이를 고칠 수 없어
          {ue != null ? ` 자기 단지를 빼고 맞힌 오차가 가운데 ${Math.round(ue * 100)}%로` : ' 오차가'} &quot;비슷함&quot; 기준(±
          {Math.round(vm.label.high * 100)}%)보다 큽니다. 내 기준 점수에서 이 기준은 후보 안 순위로 매길 때 가운데(
          {meta.score.missing_percentile}점), 과거 검증 반영으로 매길 때 &quot;자료 없음&quot; 구간의 과거 기록으로 매깁니다.
        </p>
      </>
    );
  }
  if (v == null || band == null || unit.ve == null) {
    return fold(
      <>
        <p className="note">단지 위치나 지금 기준 가격이 없어 예상 가격을 계산하지 못했습니다.</p>
      </>
    );
  }
  const cur = priceOf(unit);
  const area = unit.na ?? null;
  const comps = det.vc ?? [];
  const shown = comps.reduce((a, r) => a + (r[5] ?? 0), 0);
  const prior = det.vp ?? 0;
  const rest = Math.max(0, 1 - shown - prior);
  const acc = vm.accuracy.by_n.find((r) => r[0] === nLabel(unit.n));
  const br = bt?.buckets?.vr;
  const sel = br ? bucketOf(v, br) : null;
  const scale = meta.score.evidence?.scale ?? 0.03;
  const sg = sameGroup(vm);
  const gl = groupLabel(unit.g);
  // 비교 단지 최소 세대수 (v0.21~): 문구에 "200세대 이상"을 넣고, 이 단지가 작거나 세대수를 모르면 오차가 크다고 알린다
  const mh = minHh(vm);
  const mhText = mh ? `${mh.toLocaleString('ko-KR')}세대 이상 ` : '';
  const hc = hhClass(unit.hh, vm);
  const byHh = vm.accuracy.by_hh ?? [];
  const accOf = (k: string) => byHh.find((r) => r[3] === k);

  return fold(
    <>
      <p className="vr-line">
        <b className={`vr ${band}`}>
          {vrPct(v)} · {BAND_NAMES[band]}
        </b>
      </p>
      <p>
        지금 기준 가격 {won(cur)}은, 같은 구에서 가까운 {mhText}{sg ? `같은 평형(${gl}) 단지들` : '단지들'}의 시세를 이 단지 조건({condText(vm, true)})으로
        고친 예상 가격 {won(unit.ve)}
        {Math.round(v * 100) === 0 ? '과 거의 같습니다' : `보다 ${Math.abs(Math.round(v * 100))}% ${v < 0 ? '낮습니다' : '높습니다'}`}.
        ±{Math.round(vm.label.high * 100)}% 안은 &quot;비슷함&quot;, ±{Math.round(vm.label.very_high * 100)}%를 넘으면 &quot;많이&quot;로
        적습니다.
      </p>
      {(hc === 'small' || hc === 'unknown') && (
        <p className="note">
          {hc === 'small' ? `이 단지는 ${num(unit.hh ?? 0)}세대로 ${mh.toLocaleString('ko-KR')}세대보다 작아` : '이 단지는 세대수 정보가 없어(단지 정보에 없는 작은 단지가 대부분)'}{' '}
          비교 단지({mhText}단지)와 규모가 다릅니다. 큰 단지 시세를 세대수 차이만큼 고쳐 견준 값이라
          {accOf(hc) && accOf('big')
            ? ` 덜 정확합니다(자기 단지를 빼고 맞힌 오차 가운데 ${Math.round(accOf(hc)![1] * 100)}%, ${mhText}단지 ${Math.round(accOf('big')![1] * 100)}%).`
            : ' 덜 정확합니다.'}
        </p>
      )}
      {band === 'vlow' && (
        <p className="warn">
          예상보다 많이 낮은 단지는 넣지 못한 조건(재건축·리모델링 진행 상황, 동·층·향, 소형 단지, 대지 지분, 신고 자료 오류 등) 때문인 경우가
          많습니다.
          {br && br.joint[0] != null
            ? ` 과거 검증에서 이 구간(${br.labels[0]}) 단지는 이듬해 같은 구 가운데보다 평균 ${Math.abs(br.joint[0]! * 100).toFixed(1)}%p ${br.joint[0]! < 0 ? '덜' : '더'} 올랐습니다(다른 기준을 함께 고려, +였던 시점 ${br.jpos[0]}/${br.udates[0]}).`
            : ''}{' '}
          낮다는 숫자만으로 판단하지 말고 이유를 확인하세요.
        </p>
      )}
      {comps.length > 0 && (
        <div className="bk-scroll">
          <table className="vc-t">
            <thead>
              <tr>
                <th>예상에 쓴 단지</th>
                <th>거리</th>
                <th>㎡당</th>
                <th>이 조건이면</th>
                <th>몫</th>
              </tr>
            </thead>
            <tbody>
              {area != null && (
                <tr className="self">
                  <td>
                    이 단지 (지금 기준)
                    <small>{groupLabel(unit.g)}</small>
                  </td>
                  <td>—</td>
                  <td>{num(cur / area)}만</td>
                  <td>
                    예상 {num(unit.ve / area)}만
                  </td>
                  <td />
                </tr>
              )}
              {comps.map(([id, g, d, ppm, f, sh]) => (
                <tr key={`${id}|${g}`}>
                  <td>
                    {names[id] ?? id}
                    <small>{groupLabel(g)}</small>
                  </td>
                  <td>{num(d)}m</td>
                  <td>{ppm != null ? `${num(ppm)}만` : '—'}</td>
                  <td>
                    {ppm != null && f != null ? `${num(ppm * f)}만` : '—'}
                    {f != null && <small>×{f.toFixed(2)}</small>}
                  </td>
                  <td>{sh != null ? sharePct(sh) : '—'}</td>
                </tr>
              ))}
              {rest >= 0.005 && (
                <tr>
                  <td>그 밖의 주변 단지</td>
                  <td />
                  <td />
                  <td />
                  <td>{sharePct(rest)}</td>
                </tr>
              )}
              {prior >= 0.005 && (
                <tr>
                  <td>
                    {sg ? `구의 ${gl} 평균 (이 단지 제외)` : '구 평균 (이 단지 제외)'}
                    {mh > 0 && <small>{mhText}단지</small>}
                  </td>
                  <td />
                  <td />
                  <td />
                  <td>{sharePct(prior)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
      <p className="note">
        예상 ㎡당 가격은 {sg ? `같은 구의 ${mhText}같은 평형(${gl}) 단지들` : `같은 구 ${mhText}단지들`}(이 단지 제외)의 ㎡당 지금 기준 가격을 이 단지 조건으로 고친
        값(×보정 배수)을, 가까울수록 크게(약 {vm.bandwidth_m.toLocaleString('ko-KR')}m에서 몫이 0.6배, {(vm.bandwidth_m * 4).toLocaleString('ko-KR')}m 밖은 0) 최근 거래가 많을수록 크게(최대{' '}
        {vm.weight_cap}건) 평균한 값입니다.{' '}
        {sg
          ? `59형과 84형처럼 평형이 다르면 ㎡당 가격 차이가 동네마다 달라 같은 평형끼리만 견줍니다. 주변에 같은 평형 단지가 적으면 구의 같은 평형 평균 쪽으로 당깁니다.`
          : '주변 단지가 적으면 구 평균 쪽으로 당깁니다.'}{' '}
        {mh > 0 &&
          `비교 단지와 구 평균에는 세대수(공동주택 단지 정보, 같은 주소의 임대 포함)가 ${mh.toLocaleString('ko-KR')}세대 이상인 단지만 쓰고, 세대수 정보가 없는 단지도 뺍니다. `}
        표에는 몫이 큰 {vm.comparables}곳까지 보입니다. ㎡당 가격은 만원입니다.
      </p>
      {vm.effects.length > 0 && (
        <details className="tbl">
          <summary>조건 보정 기준 보기 (같은 동네에서 조건 하나만 다를 때)</summary>
          <table>
            <thead>
              <tr>
                <th>조건</th>
                <th>㎡당 가격 차이</th>
              </tr>
            </thead>
            <tbody>
              {vm.effects.map(([t, e]) => (
                <tr key={t}>
                  <td>{t}</td>
                  <td>{effPct(e)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note">
            서울 {vm.units.toLocaleString('ko-KR')}개 단지·평형을 같은 법정동({vm.dongs}곳){sg ? '·같은 평형' : ''} 안에서 비교해 구한 평균적인
            차이입니다. 원인과 결과가 아니라 함께 나타나는 가격 차이입니다.
            {sg &&
              ' 평형 차이(59형 → 84형)는 참고로 보여 주는 서울 평균입니다. 같은 평형끼리 비교하므로 예상 가격에는 구에 같은 평형 단지가 거의 없을 때만 씁니다.'}
          </p>
        </details>
      )}
      <p className="note">
        정확도: 이 방법으로 단지마다 자기 단지를 빼고 맞혀 보면 오차가 가운데 {Math.round(vm.accuracy.median * 100)}%
        {acc ? `(최근 12개월 거래 ${acc[0]}인 단지 ${Math.round(acc[1] * 100)}%)` : ''}입니다.
        {byHh.length > 0 && ` 세대수로 나누면 ${byHh.map((r) => `${r[0]} ${Math.round(r[1] * 100)}%`).join(', ')}입니다.`} 동·층·향·조망·브랜드·관리 상태·재건축 기대·학교
        배정·대지 지분은 넣지 못했습니다. 호가가 아니라 실거래로 만든 추정치이며 사거나 피하라는 뜻이 아닙니다.
      </p>
      {br && bt && (
        <>
          <p className="note">
            과거 검증: 이 단지가 든 구간({br.labels[sel ?? 0]})의 &quot;과거 검증 반영&quot; 점수는{' '}
            {sel != null ? Math.round(evidencePoints(br.used[sel], scale)) : 50}점입니다.
          </p>
          <BucketTable br={br} scale={scale} dims={bt.dims} regimes={bt.regimes} dates={bt.dates} sel={sel} />
        </>
      )}
    </>
  );
}
