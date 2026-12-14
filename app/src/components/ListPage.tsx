// "조건에 맞는 단지" 목록. 단위는 단지 × 전용면적 그룹.
import { useMemo } from 'react';
import { area, dot, eok, pct } from '../lib/format';
import type { Afford, Match, SortKey } from '../lib/recommend';
import { aptHash } from '../lib/route';
import type { Inputs } from '../lib/storage';
import type { Meta, Unit } from '../lib/types';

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
}

function Row({ m, label, rent }: { m: Match; label: string; rent: boolean }) {
  const u = m.u;
  return (
    <li>
      <a className="row" href={'#' + aptHash(u.gu, u.id, u.g)}>
        <div className="r1">
          <span className="nm">{u.nm}</span>
          <span className="price">{eok(u.med)}</span>
        </div>
        <div className="r2">
          <span>
            {u.guName} {u.dong} · {label} {area(u.amin, u.amax)} · {u.b ? `${u.b}년` : '준공 미상'}
          </span>
          <span className="fit">예산의 {Math.round(m.fit * 100)}%</span>
        </div>
        <div className="r3">
          <span>
            최근 12개월 {u.n}건 · 5년 {pct(u.c5)} · 10년 {pct(u.c10)}
            {rent && u.jr != null ? ` · 전세가율 ${pct(u.jr, 0, false)}` : ''}
          </span>
          {u.lo && <span className="badge">표본 적음</span>}
        </div>
        <div className="fitbar" aria-hidden="true">
          <i style={{ width: `${Math.min(100, m.fit * 100)}%` }} />
        </div>
      </a>
    </li>
  );
}

export function ListPage({ meta, inp, update, afford, filtered, matches, shown, more, pending }: Props) {
  const nComplex = useMemo(() => new Set(matches.map((m) => m.u.id)).size, [matches]);
  const labels = useMemo(() => new Map(meta.area_groups.map((a) => [a.key, a.label])), [meta]);
  const guNames = inp.gus.map((c) => meta.regions.find((r) => r.code === c)?.name ?? c);
  const cheapest = useMemo(
    () => (matches.length ? null : filtered.reduce<Unit | null>((a, u) => (a == null || u.med < a.med ? u : a), null)),
    [matches, filtered],
  );
  const [w0, w1] = meta.windows.recent;
  const sorts: [SortKey, string, boolean][] = [
    ['fit', '예산에 가까운 순', true],
    ['c5', '5년 연평균 상승률 높은 순', true],
    ['c10', '10년 연평균 상승률 높은 순', true],
    ['n', '최근 거래 많은 순', true],
    ['jr', meta.rent_available ? '전세가율 높은 순' : '전세가율 순 (전월세 수집 후)', meta.rent_available],
  ];

  return (
    <main>
      <header className="band top">
        <div className="wrap">
          <a className="back" href="#">
            ← 조건 바꾸기
          </a>
          <h1>{pending.length ? '단지 자료를 불러오는 중…' : `예산 안에 드는 단지 ${nComplex}곳`}</h1>
          <p className="sub">
            {guNames.length ? guNames.join('·') : '지역 미선택'} · 면적 그룹으로 나누면 {matches.length}개 · 매수 가능 최대{' '}
            {eok(afford.small)} (85㎡ 초과 {eok(afford.large)})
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
          <p className="note basis">
            최근 12개월({dot(w0)}~{dot(w1)}) 중위 거래가가 매수 가능 가격 이하인 단지·면적입니다. 해제·직거래는 빼고 계산했고,
            상승률은 ㎡당 중위가의 연평균입니다. 표본 적음은 최근 12개월 거래 {String(meta.rules.low_sample_n)}건 미만입니다.
            {meta.rent_available &&
              ` 전세가율은 같은 전용면적끼리 비교한 최근 12개월 ${meta.rules.jeonse_exclude_renewal === true ? '신규 ' : ''}전세 보증금 중위 ÷ 매매 중위가입니다.`}
          </p>
        </div>
      </section>

      <section className="band face">
        <div className="wrap">
          {matches.length > 0 ? (
            <>
              <ul className="rows">
                {matches.slice(0, shown).map((m) => (
                  <Row key={m.u.id + '|' + m.u.g} m={m} label={labels.get(m.u.g) ?? `${m.u.g}형`} rent={meta.rent_available} />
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
                <h2>예산 안에 드는 단지가 없습니다</h2>
                {cheapest ? (
                  <p>
                    고른 조건에서 최근 12개월 중위가가 가장 낮은 곳은 {cheapest.guName} {cheapest.nm}{' '}
                    {labels.get(cheapest.g) ?? cheapest.g}, {eok(cheapest.med)}입니다. 지역을 늘리거나 면적·준공연도 필터를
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
