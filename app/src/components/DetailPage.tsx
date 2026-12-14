// 단지 상세: 핵심 수치, 가격 추이, 예산 대비, 상승률 비교, 기간별 중위가, 전세가율, 최근 거래.
import { useEffect, useState } from 'react';
import { costBreakdown } from '../lib/costs';
import { loadDetail } from '../lib/data';
import { area, bytes, dot, eok, monthDay, num, pct, qLabel, shortDate, won } from '../lib/format';
import type { DetailUnit, Meta, PeriodStat, Unit } from '../lib/types';
import { CagrBars } from './CagrBars';
import { CostList } from './CostList';
import { PriceChart, periodLabel, type Pt } from './PriceChart';
import { Seg } from './Seg';

interface Props {
  meta: Meta;
  gu: string;
  id: string;
  g: string;
  /** undefined = 목록 불러오는 중, null = 목록에 없음 */
  unit: Unit | null | undefined;
  listErr?: string;
  budget: number;
}

function Fig({ label, value, sub, wide, flag }: { label: string; value: string; sub?: string; wide?: boolean; flag?: string }) {
  return (
    <div className={wide ? 'fig wide' : 'fig'}>
      <p className="lab">{label}</p>
      <p className="v">{value}</p>
      {sub && <p className="s">{sub}</p>}
      {flag && <span className="badge">{flag}</span>}
    </div>
  );
}

/** 데이터 첫 달이 1월이 아니면 그해는 일부 달만 있으므로 그다음 해부터 그린다 */
function firstFullYear(meta: Meta) {
  const [yy, mm] = meta.data_range.from.split('-').map(Number);
  return mm === 1 ? yy : yy + 1;
}

export function DetailPage({ meta, gu, id, g, unit, listErr, budget }: Props) {
  const [det, setDet] = useState<DetailUnit | null | undefined>(undefined);
  const [got, setGot] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [mode, setMode] = useState<'y' | 'q'>('y');

  useEffect(() => {
    let live = true;
    setDet(undefined);
    setErr(null);
    setGot(0);
    loadDetail(gu, (b) => {
      if (live) setGot(b);
    }).then(
      (f) => {
        if (live) setDet(f.units[`${id}|${g}`] ?? null);
      },
      (e: unknown) => {
        if (live) setErr(String(e));
      },
    );
    return () => {
      live = false;
    };
  }, [gu, id, g]);

  const guName = meta.regions.find((r) => r.code === gu)?.name ?? gu;
  const gl = meta.area_groups.find((a) => a.key === g)?.label ?? `${g}형`;

  if (listErr || err || unit === null || det === null) {
    return (
      <main>
        <header className="band top">
          <div className="wrap">
            <a className="back" href="#list">
              ← 목록
            </a>
            <h1>단지를 찾지 못했습니다</h1>
            <p className="sub">{listErr || err ? '자료를 불러오지 못했습니다. 새로고침해 보세요.' : '주소가 바뀌었거나 자료가 갱신됐을 수 있습니다.'}</p>
          </div>
        </header>
      </main>
    );
  }

  const fy = firstFullYear(meta);
  const lastYear = Math.floor(meta.last_q / 4);
  const pts: Pt[] = det
    ? (mode === 'y' ? det.y.filter((r) => r[0] >= fy) : det.q.filter((r) => r[0] >= fy * 4)).map(([k, v, n]) => ({ k, v, n }))
    : [];
  const k0 = mode === 'y' ? fy : fy * 4;
  const k1 = mode === 'y' ? lastYear : meta.last_q;
  const idle =
    mode === 'y'
      ? `연도별 중위 거래가 · ${lastYear}년은 ${monthDay(meta.as_of)} 계약분까지`
      : '분기별 중위 거래가 · 거래가 없는 분기는 선을 끊음';

  const cb = unit && budget > 0 ? costBreakdown(unit.med, unit.amax, meta.costs) : null;
  const need = unit && cb ? unit.med + cb.total : 0;
  const gs = meta.gu[gu];
  // 전세가율 기준: 갱신 계약을 뺐으면 '신규 전세' (config/metrics.yaml jeonse.exclude_renewal)
  const newOnly = meta.rules.jeonse_exclude_renewal === true;
  const jLabel = newOnly ? '신규 전세' : '전세';
  const periods: [string, [string, string], PeriodStat | undefined][] = [
    ['최근 12개월', meta.windows.recent, det?.pr],
    ['5년 전', meta.windows.y5, det?.p5],
    ['10년 전', meta.windows.y10, det?.p10],
  ];

  return (
    <main>
      <header className="band top">
        <div className="wrap">
          <a className="back" href="#list">
            ← 목록
          </a>
          <h1>{unit ? unit.nm : '불러오는 중…'}</h1>
          {unit && (
            <p className="sub">
              {guName} {unit.dong} {det?.jibun ?? ''}
              {det?.road ? ` · ${det.road}` : ''} · {gl} 전용 {area(unit.amin, unit.amax)} ·{' '}
              {unit.b ? `${unit.b}년 준공` : '준공연도 미상'}
            </p>
          )}
        </div>
      </header>

      {unit && (
        <section className="band face">
          <div className="wrap">
            <div className="figs">
              <Fig
                wide
                label="최근 12개월 중위 거래가"
                value={won(unit.med)}
                sub={`거래 ${unit.n}건 · ㎡당 ${num(unit.ppm)}만원 · 마지막 거래 ${dot(unit.ld)} ${eok(unit.lp)}`}
                flag={unit.lo ? '표본 적음' : undefined}
              />
              <Fig label="5년 연평균" value={pct(unit.c5)} sub="㎡당 중위가" />
              <Fig label="10년 연평균" value={pct(unit.c10)} sub="㎡당 중위가" />
              <Fig
                label="전고점 대비"
                value={pct(unit.dd)}
                sub={det?.peak ? `${qLabel(det.peak[0])}까지 4개 분기 ${eok(det.peak[1])}` : '거래가 적어 계산 안 함'}
              />
              <Fig
                label="전세가율"
                value={meta.rent_available ? pct(unit.jr, 0, false) : '—'}
                sub={
                  !meta.rent_available
                    ? '전월세 자료 수집 전'
                    : unit.jr != null
                      ? `${jLabel} ${det?.jn ?? '—'}건 · 중위 ${eok(det?.jmed)}`
                      : `최근 12개월 ${jLabel} ${det?.jn ?? 0}건`
                }
              />
            </div>

            <div className="chead">
              <h2>가격 추이</h2>
              <Seg
                label="차트 단위"
                value={mode}
                onChange={setMode}
                options={[
                  ['y', '연'],
                  ['q', '분기'],
                ]}
              />
            </div>
            {det ? (
              <>
                <PriceChart key={mode} pts={pts} mode={mode} k0={k0} k1={k1} peak={det.peak ? det.peak[1] : null} idle={idle} />
                <p className="note">
                  {det.peak ? `점선은 전고점: 4개 분기(12개월) 이동 중위가의 최댓값(${qLabel(det.peak[0])}까지). ` : ''}
                  차트를 누르거나 끌면 그 기간 값이 위에 나옵니다. 해제·직거래 제외.
                </p>
                <details className="tbl">
                  <summary>표로 보기</summary>
                  <table>
                    <thead>
                      <tr>
                        <th>{mode === 'q' ? '분기' : '연도'}</th>
                        <th>중위가</th>
                        <th>거래</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...pts].reverse().map((p) => (
                        <tr key={p.k}>
                          <td>{periodLabel(p.k, mode)}</td>
                          <td>{won(p.v)}</td>
                          <td>{p.n}건</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            ) : (
              <p className="loading">상세 자료를 받는 중… {got ? bytes(got) : ''}</p>
            )}
          </div>
        </section>
      )}

      {unit && det && (
        <section className="band">
          <div className="wrap cols">
            <div className="block">
              {cb && (
                <>
                  <h2>입력한 예산으로 보면</h2>
                  <p>
                    중위가 {won(unit.med)}에 산다면 부대비용 {won(cb.total)}이 더 들어 모두 {won(need)}입니다. 입력한 예산{' '}
                    {won(budget)}보다 {won(Math.abs(budget - need))} {budget >= need ? '적습니다' : '많습니다'}.
                  </p>
                  <CostList b={cb} />
                </>
              )}

              <h2 className="gap">연평균 상승률 비교</h2>
              <CagrBars
                groups={[
                  {
                    title: '5년',
                    rows: [
                      { label: `이 단지 ${gl}`, v: unit.c5, hl: true },
                      { label: guName, v: gs?.c5 ?? null },
                      { label: '서울', v: meta.seoul.c5 },
                    ],
                  },
                  {
                    title: '10년',
                    rows: [
                      { label: `이 단지 ${gl}`, v: unit.c10, hl: true },
                      { label: guName, v: gs?.c10 ?? null },
                      { label: '서울', v: meta.seoul.c10 },
                    ],
                  },
                ]}
              />
              <p className="note">
                모두 ㎡당 중위가로 계산했습니다. {guName}·서울은 그 기간에 거래된 모든 아파트를 합친 값이라 단지 구성이 바뀌면
                함께 달라집니다. 두 기간 모두 거래가 {String(meta.rules.min_cagr_n)}건 이상일 때만 계산합니다.
              </p>

              <h2 className="gap">기간별 중위가</h2>
              <table>
                <thead>
                  <tr>
                    <th>기간</th>
                    <th>중위가</th>
                    <th>㎡당</th>
                    <th>거래</th>
                  </tr>
                </thead>
                <tbody>
                  {periods.map(([lab, win, s]) => (
                    <tr key={lab}>
                      <td>
                        {lab}
                        <small>
                          {shortDate(win[0])}~{shortDate(win[1])}
                        </small>
                      </td>
                      <td>{eok(s?.[0])}</td>
                      <td>{s?.[2] != null ? `${num(s[2])}만` : '—'}</td>
                      <td>{s ? `${s[1]}건` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <h2 className="gap">전세가율</h2>
              {meta.rent_available ? (
                <>
                  {unit.jr != null ? (
                    <p>
                      최근 12개월 {jLabel} 보증금 중위 {won(det.jmed)}({det.jn}건) ÷ 매매 중위가 {won(unit.med)} ={' '}
                      <b>{pct(unit.jr, 0, false)}</b>
                    </p>
                  ) : (
                    <p>
                      최근 12개월 {jLabel} 거래가 {det.jn ?? 0}건이라 계산하지 않았습니다({String(meta.rules.min_jeonse_n)}건 이상일 때 계산).
                    </p>
                  )}
                  <p className="note">
                    {newOnly
                      ? '월세·반전세는 빼고, 갱신 계약은 인상 상한(5%) 때문에 시세보다 낮아 뺐습니다. 계약구분이 없는 옛 신고 건은 포함합니다.'
                      : '월세·반전세는 빼고 계산했습니다. 신규·갱신 계약을 모두 포함합니다.'}
                  </p>
                </>
              ) : (
                <p className="note">전월세 실거래 자료를 아직 받지 못해 계산 전입니다.</p>
              )}
            </div>

            <div className="block">
              <h2>최근 거래</h2>
              <p className="note">최근 12개월 {unit.n}건 · 아래는 최근 {det.tr.length}건(해제 거래 제외)</p>
              <table className="trades">
                <thead>
                  <tr>
                    <th>계약일</th>
                    <th>층</th>
                    <th>전용㎡</th>
                    <th>금액</th>
                    <th>유형</th>
                  </tr>
                </thead>
                <tbody>
                  {det.tr.map((t, i) => (
                    <tr key={i} className={t[4] === '직' ? 'direct' : undefined}>
                      <td>{shortDate(t[0])}</td>
                      <td>{t[1] ?? '—'}</td>
                      <td>{t[3]}</td>
                      <td>{eok(t[2])}</td>
                      <td>{t[4] === '중' ? '중개' : t[4] === '직' ? '직거래' : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="note">
                직거래는 표시만 하고 중위가 계산에서는 뺍니다. 유형이 —인 거래는 신고 자료에 구분 값이 없던 옛 거래입니다.
              </p>
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
