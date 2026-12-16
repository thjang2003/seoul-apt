// "조건에 맞는 단지" 목록. 단위는 단지 × 전용면적 그룹. 기본 정렬은 내 기준 점수(후보 안의 상대 순위).
// 가격은 지금 기준 가격(추정, v0.8~): 최근 거래를 구 가격 흐름으로 기준 달에 맞춘 값. 없으면 최근 12개월 중위가.
import { useMemo } from 'react';
import { area, dot, eok, groupPyeong, num, pct, unitFlags, unitPyeong, ymLabel } from '../lib/format';
import { priceOf, type Afford, type Match, type SortKey } from '../lib/recommend';
import { aptHash } from '../lib/route';
import { balanceOf, type CritSettings } from '../lib/score';
import type { Inputs } from '../lib/storage';
import type { Backtest, Meta, Unit, ValueMeta } from '../lib/types';
import { BAND_NAMES, valueBand, vrPct } from '../lib/value';
import { CriteriaPanel } from './CriteriaPanel';
import { rangeText } from './Home';

interface Props {
  meta: Meta;
  inp: Inputs;
  update: (p: Partial<Inputs>) => void;
  afford: Afford;
  filtered: Unit[];
  matches: Match[];
  shown: number;
  more: () => void;
  pending: string[];
  set: CritSettings;
  bt: Backtest | null;
}

function Row({
  m,
  label,
  py,
  rent,
  price,
  p,
  asOf,
  vlab,
}: {
  m: Match;
  label: string;
  py: string;
  rent: boolean;
  price: boolean;
  p: number;
  asOf: string;
  vlab?: ValueMeta['label'];
}) {
  const u = m.u;
  const flags = unitFlags(u, asOf);
  // 조건 대비 가격 (v0.15~): 예상 가격보다 많이 낮으면 넣지 못한 조건(재건축·동·향·소형 단지·자료 오류 등)을 확인하라고 표시
  const band = vlab ? valueBand(u.vr, vlab) : null;
  if (band === 'vlow') flags.push('조건보다 많이 낮음: 이유 확인');
  const chg = p === 1 ? u.c1 : p === 2 ? u.c2 : u.c3;
  const bar = m.score != null ? m.score / 100 : !price && m.fit != null ? m.fit : null;
  return (
    <li>
      <a className="row" href={'#' + aptHash(u.gu, u.id, u.g)}>
        <div className="r1">
          <span className="nm">{u.nm}</span>
          <span className="price">{eok(priceOf(u))}</span>
        </div>
        <div className="r2">
          <span>
            {u.guName} {u.dong} · {py ? `${py} · ` : ''}{label} {area(u.amin, u.amax)} · {u.b ? `${u.b}년` : '준공 미상'}
            {u.hh ? ` · ${num(u.hh)}세대` : ''}
            {u.sn && u.sd != null ? ` · ${u.sn}역 ${num(u.sd)}m` : ''}
          </span>
          {m.score != null && <span className="fit">내 기준 {Math.round(m.score)}점</span>}
        </div>
        <div className="r3">
          <span>
            {band && u.vr != null && (
              <>
                <b className={`vr ${band}`}>
                  조건 대비 {vrPct(u.vr)} {BAND_NAMES[band]}
                </b>
                {' · '}
              </>
            )}
            최근 12개월 {u.n}건 · {p}년 {pct(chg, 0)}
            {rent && u.jr != null ? ` · 전세가율 ${pct(u.jr, 0, false)}` : ''}
            {!price && m.fit != null ? ` · 예산의 ${Math.round(m.fit * 100)}%` : ''}
          </span>
          {m.score != null && m.price != null && m.cond != null ? (
            <span className="subsc">
              가격 {Math.round(m.price)} · 조건 {Math.round(m.cond)}
            </span>
          ) : null}
        </div>
        {flags.length > 0 && (
          <div className="r4">
            <span className="badge">{flags.join(' · ')}</span>
          </div>
        )}
        {bar != null && (
          <div className="fitbar" aria-hidden="true">
            <i style={{ width: `${Math.min(100, Math.max(1, bar * 100))}%` }} />
          </div>
        )}
      </a>
    </li>
  );
}

export function ListPage({ meta, inp, update, afford, filtered, matches, shown, more, pending, set, bt }: Props) {
  const price = inp.mode === 'price';
  const nComplex = useMemo(() => new Set(matches.map((m) => m.u.id)).size, [matches]);
  const labels = useMemo(() => new Map(meta.area_groups.map((a) => [a.key, a.label])), [meta]);
  const pyeongSel = meta.area_groups
    .filter((a) => inp.groups.includes(a.key))
    .map((a) => groupPyeong(a, meta.area_pyeong))
    .join('·');
  const guNames = inp.gus.map((c) => meta.regions.find((r) => r.code === c)?.name ?? c);
  const cheapest = useMemo(
    () => (matches.length || price ? null : filtered.reduce<Unit | null>((a, u) => (a == null || priceOf(u) < priceOf(a) ? u : a), null)),
    [matches, filtered, price],
  );
  const active = meta.score.criteria.filter((c) => set[c.key].w > 0).length;
  const p = set.chg?.p ?? 3;
  const [w0, w1] = meta.windows.recent;
  const nb = meta.now_price;
  // 마지막 거래가 이보다 오래되면 배지 (config/metrics.yaml now_price.stale_days)
  const staleM = nb ? Math.round(nb.stale_days / 30.44) : null;
  const sorts: [SortKey, string, boolean][] = [
    ['score', active ? '내 기준 점수 높은 순' : '내 기준 점수 (기준을 고르세요)', active > 0],
    ['fit', price ? '가격 높은 순' : '예산에 가까운 순', true],
    ['vr', meta.value ? '조건 대비 가격 낮은 순' : '조건 대비 가격 순 (자료 없음)', meta.value != null],
    ['c5', '5년 연평균 상승률 높은 순', true],
    ['c10', '10년 연평균 상승률 높은 순', true],
    ['n', '최근 거래 많은 순', true],
    ['hh', meta.kapt ? '세대수 많은 순' : '세대수 순 (단지 정보 수집 후)', meta.kapt != null],
    ['jr', meta.rent_available ? '전세가율 높은 순' : '전세가율 순 (전월세 수집 후)', meta.rent_available],
  ];

  const title = pending.length
    ? '단지 자료를 불러오는 중…'
    : price
      ? `가격대 안의 단지 ${nComplex}곳`
      : `예산 안에 드는 단지 ${nComplex}곳`;

  return (
    <main>
      <header className="band top">
        <div className="wrap">
          <a className="back" href="#">
            ← 조건 바꾸기
          </a>
          <h1>{title}</h1>
          <p className="sub">
            {guNames.length ? guNames.join('·') : '지역 미선택'}
            {pyeongSel ? ` · ${pyeongSel}` : ''} · 면적 그룹으로 나누면 {matches.length}개 ·{' '}
            {price
              ? `가격대 ${rangeText(inp.pmin, inp.pmax)}`
              : `매수 가능 최대 ${eok(afford.small)} (85㎡ 초과 ${eok(afford.large)})`}
          </p>
        </div>
      </header>

      <section className="band">
        <div className="wrap">
          <div className="tools">
            <label className="sel">
              <span>정렬</span>
              <select value={inp.sort} onChange={(e) => update({ sort: e.target.value as SortKey })}>
                {sorts.map(([k, t, on]) => (
                  <option key={k} value={k} disabled={!on}>
                    {t}
                  </option>
                ))}
              </select>
            </label>
            <label className="chk">
              <input type="checkbox" checked={inp.hideLow} onChange={(e) => update({ hideLow: e.target.checked })} />
              표본 적음 숨기기
            </label>
          </div>
          <CriteriaPanel
            meta={meta}
            set={set}
            saved={inp.crit}
            bt={bt}
            onChange={(crit) => update({ crit })}
            bal={balanceOf(meta.score, inp.bal)}
            smode={inp.smode}
            onOpts={(o) => update(o)}
            nCand={matches.length}
          />
          <p className="note basis">
            {nb ? (
              <>
                가격은 <b>지금 기준 가격(추정)</b>입니다. 최근 12개월({dot(w0)}~{dot(w1)}) 거래 중 가장 최근 것(최대 {nb.last_trades}건,
                가장 최근 거래에서 {nb.max_gap_months}개월 안)을 같은 구 아파트값 흐름으로 {ymLabel(nb.target)} 수준에 맞춘 값이며, 이
                값이 {price ? '입력한 가격대 안' : '매수 가능 가격 이하'}인 단지·면적을 보여 줍니다. 마지막 거래가 {staleM}개월보다
                오래된 곳은 덜 정확해 "마지막 거래 N개월 전"으로 표시합니다. 매물 호가가 아니라 실거래로 만든 추정치입니다.
              </>
            ) : (
              <>
                최근 12개월({dot(w0)}~{dot(w1)}) 중위 거래가가 {price ? '입력한 가격대 안' : '매수 가능 가격 이하'}인
                단지·면적입니다.
              </>
            )}{' '}
            해제·직거래는 빼고 계산했고, 상승률은 ㎡당 중위가 기준입니다. 표본 적음은 최근 12개월 거래{' '}
            {String(meta.rules.low_sample_n)}건 미만입니다.
            {meta.rent_available &&
              ` 전세가율은 같은 전용면적끼리 비교한 최근 12개월 ${meta.rules.jeonse_exclude_renewal === true ? '신규 ' : ''}전세 보증금 중위 ÷ 매매 중위가입니다.`}{' '}
            {meta.value &&
              ` "조건 대비"는 지금 기준 가격이 같은 구 주변 단지 시세를 이 단지 조건(연식·세대수·평형·역·언덕·학교·학원·업무지구)으로 고친 예상 가격보다 얼마나 낮은지(−)·높은지(+)이며, ±${Math.round(meta.value.label.high * 100)}% 안은 비슷함으로 봅니다(오차 가운데 ${Math.round(meta.value.accuracy.median * 100)}%).`}{' '}
            "내 기준 점수"는 상대 비교이며 좋고 나쁨이나 앞으로의 가격을 뜻하지 않습니다.
          </p>
        </div>
      </section>

      <section className="band face">
        <div className="wrap">
          {matches.length > 0 ? (
            <>
              <ul className="rows">
                {matches.slice(0, shown).map((m) => (
                  <Row
                    key={m.u.id + '|' + m.u.g}
                    m={m}
                    label={labels.get(m.u.g) ?? `${m.u.g}형`}
                    py={unitPyeong(m.u.amin, m.u.amax, meta.area_pyeong)}
                    rent={meta.rent_available}
                    price={price}
                    p={p}
                    asOf={meta.as_of}
                    vlab={meta.value?.label}
                  />
                ))}
              </ul>
              {shown < matches.length && (
                <button type="button" className="more" onClick={more}>
                  더 보기 ({matches.length - shown}개 남음)
                </button>
              )}
            </>
          ) : (
            !pending.length && (
              <div className="empty">
                <h2>{price ? '가격대 안에 드는 단지가 없습니다' : '예산 안에 드는 단지가 없습니다'}</h2>
                {price ? (
                  <p>
                    고른 지역과 필터에서 {nb ? '지금 기준 가격이' : '최근 12개월 중위가가'} 이 가격대에 드는 단지가 없습니다. 가격대나
                    지역을 넓혀 보세요.
                  </p>
                ) : cheapest ? (
                  <p>
                    고른 조건에서 {nb ? '지금 기준 가격이' : '최근 12개월 중위가가'} 가장 낮은 곳은 {cheapest.guName} {cheapest.nm}{' '}
                    {labels.get(cheapest.g) ?? cheapest.g}, {eok(priceOf(cheapest))}입니다. 지역을 늘리거나 평형·준공연도 조건을
                    풀어 보세요.
                  </p>
                ) : (
                  <p>고른 지역과 필터에 해당하는 단지가 없습니다. 조건을 바꿔 보세요.</p>
                )}
              </div>
            )
          )}
        </div>
      </section>
    </main>
  );
}
