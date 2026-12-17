// 시장 흐름별 과거 기록 (v0.16~, 사용자 요청 "거시 점수는 빼고 팩트 위주로"): 서울이 많이 오른 해·약했던 해에 이 단지가
// 같은 구 가운데보다 얼마나 더(덜) 올랐는지(상승기 탄력·약세기 방어력)와 해마다 값. 금리·주가 자료(meta.macro)가 있으면
// 서울 전체 변화와 금리·주가 변화를 해마다 나란히 보여 준다. 모두 과거 기록이며 예측이 아니다.
import { useMemo } from 'react';
import { dot, pct, shortDate } from '../lib/format';
import { macroCorr, macroRows, marketRows, phaseCounts, phaseStat, rateDir, type YearRow } from '../lib/market';
import { backtestNote, type CritSettings } from '../lib/score';
import type { Backtest, DetailUnit, MacroKey, Meta, Phase, Unit } from '../lib/types';
import { Fold } from './Fold';
import { pp, YearBars } from './YearBars';

interface Props {
  meta: Meta;
  gu: string;
  guName: string;
  unit: Unit;
  det: DetailUnit;
  gl: string;
  bt: Backtest | null;
  set: CritSettings;
}

const win = (r: YearRow) => `${shortDate(r.start)}~${shortDate(r.end)}`;

/** 상관계수 표기 */
const rr = (v: number | null) => (v == null ? '—' : `${v < 0 ? '−' : '+'}${Math.abs(v).toFixed(2)}`);

/** 상관 크기를 말로 (|r| 0.2 미만 거의 없음, 0.4 미만 약함, 0.6 미만 보통, 그 이상 강함) */
function corrWord(v: number | null): string {
  if (v == null) return '';
  const a = Math.abs(v);
  const s = a < 0.2 ? '거의 없음' : a < 0.4 ? '약함' : a < 0.6 ? '보통' : '강함';
  return a < 0.2 ? s : `${v > 0 ? '같은 방향' : '반대 방향'}, ${s}`;
}

const MACRO_NAMES: Record<MacroKey, string> = {
  kospi: '코스피',
  base_rate: '기준금리',
  mortgage_rate: '주담대 금리',
  ktb3: '국고채 3년',
};

/** 금리·주가 변화 표기: 코스피는 %, 금리는 %p */
const mchg = (key: MacroKey, v: number | null | undefined) =>
  key === 'kospi' ? pct(v, 0) : v == null ? '—' : `${v < 0 ? '−' : v > 0 ? '+' : ''}${Math.abs(v).toFixed(2)}%p`;
const mavg = (key: MacroKey, v: number | null | undefined) =>
  v == null ? '—' : key === 'kospi' ? Math.round(v).toLocaleString('ko-KR') : `${v.toFixed(2)}%`;

export function MarketSection({ meta, gu, guName, unit, det, gl, bt, set }: Props) {
  const mk = meta.market;
  const rows = useMemo(() => (mk ? marketRows(mk, gu, det.mh) : []), [mk, gu, det.mh]);
  if (!mk) return null;
  const L = mk.phase.labels;
  const cnt = phaseCounts(mk);
  const up = phaseStat(rows, 'up', mk.min_years);
  const dn = phaseStat(rows, 'down', mk.min_years);
  const y1 = rows[0]?.year;
  const y0 = rows[rows.length - 1]?.year;
  const asc = [...rows].reverse();
  const strong = Math.round(mk.phase.strong * 100);
  const weak = Math.round(mk.phase.weak * 100);
  const crit = (k: string) => meta.score?.criteria.find((c) => c.key === k);
  const cu = crit('mu');
  const cw = crit('mw');
  const noteU = cu && set[cu.key] ? backtestNote(cu, set[cu.key], bt) : null;
  const noteW = cw && set[cw.key] ? backtestNote(cw, set[cw.key], bt) : null;
  // 다음 해 흐름별 (나눠 보기): 상승기 탄력이 높던 단지가 그다음 많이 오른 해에도 더 올랐나
  const dimU = bt?.signals.mu?.h1?.dims?.market?.up;
  const dimW = bt?.signals.mw?.h1?.dims?.market?.down;

  const tile = (name: string, ph: Phase, st: typeof up, v: number | null | undefined) => (
    <div className="fig">
      <p className="lab">{name}</p>
      <p className="v">{v != null ? pp(v) : '—'}</p>
      <p className="s">
        {v != null
          ? `${L[ph]} ${cnt[ph]}번 중 거래가 있던 ${st.n}번 평균 · ${st.pos}번 ${guName} 가운데보다 ${ph === 'up' ? '더 오름' : '높음'}`
          : `${L[ph]}에 이 단지를 비교할 수 있던 해가 ${st.n}번뿐이라 내지 않음 (${mk.min_years}번 이상)`}
      </p>
    </div>
  );

  return (
    <Fold id="market" title="시장 흐름별 과거 기록">
      <p>
        {y0}~{y1}년 {rows.length}개 해 중 서울 아파트값이 같은 단지 기준 +{strong}% 이상 오른 해가 {cnt.up}번, +{weak}% 미만이던
        해(내린 해 포함)가 {cnt.down}번이었습니다. 그런 해에 이 단지 {gl}의 ㎡당 가격이 {guName} 가운데보다 해마다 평균 몇 %p
        더(덜) 올랐는지입니다.
      </p>
      <div className="figs">
        {tile('상승기 탄력', 'up', up, unit.mu)}
        {tile('약세기 방어력', 'down', dn, unit.mw)}
      </div>
      <YearBars
        rows={asc}
        labels={L}
        idle={`막대: 해마다 이 단지 변화 − ${guName} 가운데 변화 · 누르면 값`}
        read={(r) => (
          <>
            <b>{r.year}년</b>({win(r)}) 서울 {pct(r.seoul)}
            {r.phase ? ` ${L[r.phase]}` : ''} · 이 단지 {pct(r.ch)} · {guName} {pct(r.gch)} · 차이 {pp(r.ch != null && r.gch != null ? r.ch - r.gch : null)}
          </>
        )}
        aria={`해마다 이 단지 ㎡당 중위가 변화에서 ${guName} 가운데 변화를 뺀 값(%p) 막대. 바탕 음영은 서울 시장 흐름. 아래 표로 보기에 같은 값이 있습니다.`}
        keyUp={`서울 ${L.up}(+${strong}% 이상)`}
        keyDown={`${L.down}(+${weak}% 미만)`}
      />
      <details className="tbl">
        <summary>표로 보기</summary>
        <div className="bk-scroll">
          <table className="mk-t">
            <thead>
              <tr>
                <th>해</th>
                <th>서울</th>
                <th>이 단지</th>
                <th>{guName}</th>
                <th>차이</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.k}>
                  <td>{r.year}년</td>
                  <td>
                    {pct(r.seoul)}
                    <small>{r.phase ? L[r.phase] : '—'}</small>
                  </td>
                  <td>{pct(r.ch)}</td>
                  <td>{pct(r.gch)}</td>
                  <td>
                    {pp(r.ch != null && r.gch != null ? r.ch - r.gch : null)}
                    {r.clipped && <small>평균엔 {pp(r.x, 0)}</small>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="note">
        해마다 12개월(전년 {dot(mk.years[0][1]).slice(5)}~그해 {dot(mk.years[0][2]).slice(5)}) ㎡당 중위가를 앞 12개월과 비교했습니다(두 기간 모두
        거래 {meta.rules.min_cagr_n}건 이상). 서울·{guName} 값은 두 기간 모두 거래가 있는 단지·평형 변화의 가운데(중위값)이며, 단지 구성이 바뀌어도
        흔들리지 않도록 같은 단지끼리 비교했습니다. 차이는 ±{Math.round(mk.clip * 100)}%p에서 잘라 평균합니다(재건축처럼 한 해에 크게 뛴 값이
        평균을 좌우하지 않게). 서울 목록 {mk.coverage.units.toLocaleString('ko-KR')}개 단지·평형 중 상승기 탄력은{' '}
        {mk.coverage.mu.toLocaleString('ko-KR')}개, 약세기 방어력은 {mk.coverage.mw.toLocaleString('ko-KR')}개에만 값이 있습니다.
      </p>
      {(noteU || noteW) && (
        <p className="note">
          {noteU && <>상승기 탄력 — {noteU}. </>}
          {dimU && dimU[2] > 0 && (
            <>
              그다음 해도 {L.up}였던 시점만 보면 {dimU[2]}개 중 {dimU[1]}개 시점에서 상승기 탄력이 높던 단지가 더 올랐습니다(ρ 평균 {rr(dimU[0])}).{' '}
            </>
          )}
          {noteW && <>약세기 방어력 — {noteW}. </>}
          {dimW && dimW[2] > 0 && (
            <>
              그다음 해도 {L.down}였던 시점만 보면 {dimW[2]}개 중 {dimW[1]}개 시점에서 약세기 방어력이 높던 단지가 더 올랐습니다(ρ 평균 {rr(dimW[0])}).{' '}
            </>
          )}
        </p>
      )}
      <p className="note">
        과거 기록입니다. 다음 상승기·약세기에도 그렇다는 보장은 없고, 그해 흐름은 지나야 알 수 있습니다. 내 기준 점수에서는 두 기준 모두
        기본값이 &quot;안 봄&quot;이며 원하면 켤 수 있습니다.
      </p>
      {meta.macro && <MacroBlock meta={meta} />}
    </Fold>
  );
}

/** 서울 전체 변화와 금리·주가 (한국은행 ECOS 자료가 있을 때만) */
function MacroBlock({ meta }: { meta: Meta }) {
  const mk = meta.market!;
  const mc = meta.macro!;
  const rows = useMemo(() => macroRows(mk, mc), [mk, mc]);
  const corr = useMemo(() => macroCorr(rows, mc), [rows, mc]);
  const keys = (['kospi', 'base_rate', 'mortgage_rate'] as MacroKey[]).filter((k) => mc.series[k] && rows.some((r) => r.v[k]?.[1] != null));
  if (!keys.length) return null;
  const L = mk.phase.labels;
  const step = mc.dims?.base_rate?.step ?? 0.25;
  // 서울이 많이 오른 해·약했던 해에 기준금리 흐름이 어땠나 (해 수)
  const cross = (ph: Phase) => {
    const c = { up: 0, flat: 0, down: 0 };
    for (const r of rows) {
      if (r.phase !== ph) continue;
      const d = rateDir(r.v.base_rate?.[1], step);
      if (d) c[d]++;
    }
    return c;
  };
  const cu = cross('up');
  const cd = cross('down');
  const src = Object.values(mc.series)
    .map((s) => s && `${s.name}(${s.table})`)
    .filter(Boolean)
    .join(', ');
  return (
    <>
      <h3 className="gap">서울 전체와 금리·주가</h3>
      <p>
        해마다 같은 12개월의 서울 같은 단지 기준 변화와 금리·주가의 12개월 평균 변화를 나란히 놓았습니다.
        {keys.includes('base_rate') && (
          <>
            {' '}
            서울이 {L.up} {cu.up + cu.flat + cu.down}번 중 기준금리가 내린 해 {cu.down}번·비슷한 해 {cu.flat}번·오른 해 {cu.up}번, {L.down}{' '}
            {cd.up + cd.flat + cd.down}번 중 내린 해 {cd.down}번·비슷한 해 {cd.flat}번·오른 해 {cd.up}번이었습니다.
          </>
        )}
      </p>
      <ul className="mc-corr">
        {corr
          .filter((c) => keys.includes(c.key))
          .map((c) => (
            <li key={c.key}>
              {MACRO_NAMES[c.key]} 변화와 서울 변화의 상관: 같은 해 <b>{rr(c.same)}</b>
              <small>
                {corrWord(c.same)} · {c.sameN}개 해
              </small>{' '}
              · 1년 전 {MACRO_NAMES[c.key]} 변화와 <b>{rr(c.lag)}</b>
              <small>
                {corrWord(c.lag)} · {c.lagN}개 해
              </small>
            </li>
          ))}
      </ul>
      <details className="tbl">
        <summary>해마다 보기</summary>
        <div className="bk-scroll">
          <table className="mk-t">
            <thead>
              <tr>
                <th>해</th>
                <th>서울</th>
                {keys.map((k) => (
                  <th key={k}>
                    {MACRO_NAMES[k]}
                    <small>{k === 'kospi' ? '변화 · 평균' : '차이 · 평균'}</small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.k}>
                  <td>{r.year}년</td>
                  <td>
                    {pct(r.seoul)}
                    <small>{r.phase ? L[r.phase] : '—'}</small>
                  </td>
                  {keys.map((k) => (
                    <td key={k}>
                      {mchg(k, r.v[k]?.[1])}
                      <small>{mavg(k, r.v[k]?.[0])}</small>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="note">
        상관은 해마다 값 {rows.length}개 안팎으로 낸 것이라 우연의 영향이 크고, 원인과 결과를 뜻하지 않습니다. 금리·주가는 같은 시기의 대출
        규제·공급·경기와 섞여 있습니다. 출처: 한국은행 경제통계시스템(ECOS) {src}
        {mc.fetched_at ? `, ${dot(mc.fetched_at.slice(0, 10))} 수집` : ''}. 12개월 중 {mc.min_months}개월 이상 값이 있는 해만 씁니다.
      </p>
    </>
  );
}
