// 단지 상세: 핵심 수치(지금 기준 가격과 계산 보기, 조건 대비 가격), 가격 추이, 조건 대비 가격(예상 가격·비교 단지),
// 내 기준 점수(묶음별), 이 가격에 사면, 상승률 비교, 기간별 중위가,
// 단지 정보(세대수 등), 구 안 상대 위치·비교 단지, 시장 흐름별 과거 기록(v0.16~), 전세가율(과거 포함), 최근 거래.
// v0.27~: 소제목마다 접기·펼치기 버튼(Fold), 머리말에 모두 접기·펼치기. 접은 항목은 이 기기에 기억한다(lib/folds.ts).
import { useEffect, useState } from 'react';
import { costBreakdown } from '../lib/costs';
import { loadDetail } from '../lib/data';
import { area, bytes, dot, eok, monthDay, num, pct, qLabel, shortDate, unitFlags, unitPyeong, won, ymLabel } from '../lib/format';
import { monthSpan, ratePct, ratePeriod, rateSegs, rateSpanText } from '../lib/market';
import { isSolo, priceOf, type Match } from '../lib/recommend';
import { balanceOf, critName, critText, evidenceSetting, groupOf, PRICE_GROUP, signalOf, type CritSettings } from '../lib/score';
import { naverHogaUrl, naverQuery } from '../lib/links';
import type { Inputs } from '../lib/storage';
import type { Backtest, ComplexInfo, DetailUnit, LocationInfo, Meta, SoloInfo, Unit } from '../lib/types';
import { BAND_NAMES, valueBand, valueHidden, vrPct } from '../lib/value';
import { CagrBars } from './CagrBars';
import { ComplexSection } from './ComplexSection';
import { LocationSection } from './LocationSection';
import { DetailMap, type LineSel } from './ResultMap';
import { SoloSection } from './SoloSection';
import { MarketSection } from './MarketSection';
import { CostList } from './CostList';
import { Fold, FoldAll, openAndGo } from './Fold';
import { NowCalc } from './NowCalc';
import { PriceChart, periodLabel, type Pt } from './PriceChart';
import { RelSection } from './RelSection';
import { Seg } from './Seg';
import { ValueSection } from './ValueSection';

interface Props {
  meta: Meta;
  gu: string;
  id: string;
  g: string;
  /** undefined = 목록 불러오는 중, null = 목록에 없음 */
  unit: Unit | null | undefined;
  listErr?: string;
  inp: Inputs;
  /** 지금 조건의 후보이면 점수가 붙은 항목, 아니면 null */
  match: Match | null;
  rank: number;
  total: number;
  /** 지금 조건의 검색 결과 (상세 지도에 다른 단지로, v0.22~) */
  matches: Match[];
  /** 노선으로 찾기: 고른 노선과 반경 (지도에 표시) */
  lineSel: LineSel | null;
  /** 내 조건으로 찾기의 예산 (현금 + 증여세를 뺀 증여 + 대출) */
  budget: number;
  set: CritSettings;
  bt: Backtest | null;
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

/** 기간별 표에 보여 줄 창: 최근, 1·2·3·5·10년 전 */
const PERIOD_KS = [0, 1, 2, 3, 5, 10];

export function DetailPage({ meta, gu, id, g, unit, listErr, inp, match, rank, total, matches, lineSel, budget, set, bt }: Props) {
  const [det, setDet] = useState<DetailUnit | null | undefined>(undefined);
  const [names, setNames] = useState<Record<string, string>>({});
  const [cx, setCx] = useState<ComplexInfo | null>(null);
  const [lc, setLc] = useState<LocationInfo | null>(null);
  const [sl, setSl] = useState<SoloInfo | null>(null);
  const [got, setGot] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [mode, setMode] = useState<'y' | 'q'>('y');

  useEffect(() => {
    let live = true;
    setDet(undefined);
    setCx(null);
    setLc(null);
    setSl(null);
    setErr(null);
    setGot(0);
    loadDetail(gu, (b) => {
      if (live) setGot(b);
    }).then(
      (f) => {
        if (!live) return;
        setDet(f.units[`${id}|${g}`] ?? null);
        setNames(f.nm ?? {});
        setCx(f.cx?.[id] ?? null);
        setLc(f.lc?.[id] ?? null);
        setSl(f.sl?.[id] ?? null);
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
  // 기준금리 인상 기간 음영 (금리 자료가 있을 때, v0.16~)
  const hikes = (meta.macro?.hikes ?? []).map(([a, b]) => monthSpan(a, b, mode));
  // 기준금리 띠 (가격 추이 아래, 같은 시간축, v0.26~). 두 번째 세로축으로 겹치지 않는다(PriceChart 머리말)
  const rs = meta.macro?.base_steps ?? null;
  const rateAt = (k: number) => (rs ? rateSpanText(ratePeriod(rs, k, mode)) : null);
  const strip = rs
    ? {
        segs: rateSegs(rs, mode),
        title: '기준금리 (한국은행, 연%)',
        fmt: ratePct,
        read: (k: number) => {
          const t = rateAt(k);
          return t ? `기준금리 ${t}` : null;
        },
        aria: `아래 띠는 한국은행 기준금리(월말 기준, ${ymLabel(rs.steps[0][0])}~${ymLabel(rs.last)})이고 지금 ${ratePct(rs.steps[rs.steps.length - 1][1])}입니다. 표로 보기에 기간별 기준금리가 있습니다.`,
      }
    : undefined;
  const idle =
    mode === 'y'
      ? `연도별 중위 거래가 · ${lastYear}년은 ${monthDay(meta.as_of)} 계약분까지`
      : '분기별 중위 거래가 · 누르면 그 분기 값';

  const price = inp.mode === 'price';
  // 내 조건으로 찾기의 예산: 현금(증여세를 뺀 증여 포함) + 대출(연소득으로 계산하면 매수 가능 가격의 한도)
  // 평형은 전용면적을 전용률로 나눈 어림값 (config/area_groups.yaml pyeong)
  const py = unit ? unitPyeong(unit.amin, unit.amax, meta.area_pyeong) : '';
  // 지금 기준 가격(추정): 최근 거래를 구 가격 흐름으로 기준 달에 맞춘 값. 옛 자료에는 없어 12개월 중위가를 쓴다
  const nb = meta.now_price;
  const hasNow = unit?.nw != null && nb != null;
  const cur = unit ? priceOf(unit) : 0;
  const flags = unit ? [...unitFlags(unit, meta.as_of), ...(isSolo(unit.so) ? ['나홀로 아파트'] : [])].join(' · ') : '';
  const cb = unit ? costBreakdown(cur, unit.amax, meta.costs) : null;
  const need = unit && cb ? cur + cb.total : 0;
  const gs = meta.gu[gu];
  const minN = Number(meta.rules.min_cagr_n);
  // 전세가율 기준: 갱신 계약을 뺐으면 '신규 전세' (config/metrics.yaml jeonse.exclude_renewal)
  const newOnly = meta.rules.jeonse_exclude_renewal === true;
  const jLabel = newOnly ? '신규 전세' : '전세';
  // 같은 전용면적끼리 짝지은 전세·매매 (config/metrics.yaml jeonse.area_step_m2)
  const jt = det?.jt ?? [];
  const jUsed = jt.reduce((s, t) => s + t[3], 0);
  const year = Number(meta.as_of.slice(0, 4));
  const wmap = new Map((det?.w ?? []).map((r) => [r[0], r]));
  const w0 = wmap.get(0);
  const winOf = (k: number) => meta.hwin.find((r) => r[0] === k);
  const crits = new Map(meta.score.criteria.map((c) => [c.key, c]));
  const groupLabel = (k: string) => meta.area_groups.find((a) => a.key === k)?.label ?? `${k}형`;
  const vband = unit && meta.value ? valueBand(unit.vr, meta.value.label) : null;
  const ev = inp.smode === 'evidence';
  const bal = balanceOf(meta.score, inp.bal);
  // 점수 표: 가격 판단 묶음 → 내 조건 묶음 순으로
  const priceParts = match ? match.parts.filter((pt) => crits.get(pt.key) && groupOf(crits.get(pt.key)!) === PRICE_GROUP) : [];
  const condParts = match ? match.parts.filter((pt) => crits.get(pt.key) && groupOf(crits.get(pt.key)!) !== PRICE_GROUP) : [];
  const groupName = (k: string) => meta.score.groups?.find((x) => x.key === k)?.name ?? '';

  return (
    <main>
      <header className="band top">
        <div className="wrap">
          <div className="toprow">
            <a className="back" href="#list">
              ← 목록
            </a>
            {unit && det && <FoldAll />}
          </div>
          <h1>{unit ? unit.nm : '불러오는 중…'}</h1>
          {unit && (
            <p className="sub">
              {guName} {unit.dong} {det?.jibun ?? ''}
              {det?.road ? ` · ${det.road}` : ''} · {gl}{py ? `(${py})` : ''} 전용 {area(unit.amin, unit.amax)} ·{' '}
              {unit.b ? `${unit.b}년 준공` : '준공연도 미상'}
              {unit.hh ? ` · ${num(unit.hh)}세대` : ''}
              {meta.map && meta.location && (
                <>
                  {' · '}
                  <button
                    type="button"
                    className="maplink"
                    onClick={() => openAndGo('loc', 'loc')}
                  >
                    지도에서 위치 보기 ↓
                  </button>
                </>
              )}
            </p>
          )}
        </div>
      </header>

      {unit && (
        <section className="band face">
          <div className="wrap">
            <div className="figs">
              {hasNow && nb ? (
                <Fig
                  wide
                  label="지금 기준 가격(추정)"
                  value={won(cur)}
                  sub={`최근 거래 ${unit.nwn ?? 0}건을 ${ymLabel(nb.target)} 수준으로 맞춘 값 · 마지막 거래 ${dot(unit.ld)} ${eok(unit.lp)} · 최근 12개월 중위 ${eok(unit.med)}(${unit.n}건)`}
                  flag={flags || undefined}
                />
              ) : (
                <Fig
                  wide
                  label="최근 12개월 중위 거래가"
                  value={won(unit.med)}
                  sub={`거래 ${unit.n}건 · ㎡당 ${num(unit.ppm)}만원 · 마지막 거래 ${dot(unit.ld)} ${eok(unit.lp)}`}
                  flag={unit.lo ? '표본 적음' : undefined}
                />
              )}
              {meta.value && (
                <Fig
                  label="조건 대비 가격"
                  value={unit.vr != null ? vrPct(unit.vr) : '—'}
                  sub={
                    unit.vr != null && vband && unit.ve != null
                      ? `${BAND_NAMES[vband]} · 같은 조건 예상 ${eok(unit.ve)}`
                      : valueHidden(unit.hh, meta.value)
                        ? '세대수 정보가 없어 싣지 않음'
                        : '예상 가격 계산 안 함'
                  }
                  flag={vband === 'vlow' ? '이유 확인' : undefined}
                />
              )}
              <Fig label="3년 변화" value={pct(unit.c3)} sub={`㎡당 중위가 · ${guName} ${pct(gs?.c3)}`} />
              <Fig label="5년 연평균" value={pct(unit.c5)} sub={`㎡당 중위가 · ${guName} ${pct(gs?.c5)}`} />
              <Fig
                label="전고점 대비"
                value={pct(unit.dd)}
                sub={det?.peak ? `전고점 ${eok(det.peak[1])}(${qLabel(det.peak[0])}까지 4개 분기)` : '거래가 적어 계산 안 함'}
              />
              <Fig
                label="전세가율"
                value={meta.rent_available ? pct(unit.jr, 0, false) : '—'}
                sub={
                  !meta.rent_available
                    ? '전월세 자료 수집 전'
                    : !det
                      ? '—'
                      : jt.length === 1
                        ? `전용 ${jt[0][0]}㎡대 · ${jLabel} ${jt[0][3]}건`
                        : jt.length > 1
                          ? `면적 ${jt.length}개 평균 · ${jLabel} ${jUsed}건`
                          : '같은 면적 비교 자료 부족'
                }
              />
            </div>
            {/* 호가 확인 (v0.25~): 네이버 단지 번호는 자동 수집 금지라 쓰지 않고, 동 + 단지 이름으로 네이버 통합검색을 새 창에 연다 (lib/links.ts) */}
            <div className="hoga">
              <a className="hogalink" href={naverHogaUrl(unit.nm, unit.dong)} target="_blank" rel="noopener noreferrer">
                네이버에서 이 단지 호가 찾기 ↗
              </a>
              <p className="snote">
                위 가격은 실거래로 만든 값이라 지금 매물로 나온 가격(호가)과 다를 수 있습니다. 누르면 네이버 검색(검색어 “
                {naverQuery(unit.nm, unit.dong)}”)이 새 창으로 열리고, 검색 결과의 부동산 단지 정보에서 매물 호가를 볼 수 있습니다(작은
                단지는 나오지 않을 수 있음). 호가는 파는 사람이 부른 값이라 실제 거래가와도 다를 수 있습니다.
              </p>
            </div>
            {det && <NowCalc meta={meta} gu={gu} guName={guName} unit={unit} det={det} />}

            <Fold
              id="trend"
              title="가격 추이"
              className="ftop"
              extra={
                <Seg
                  label="차트 단위"
                  value={mode}
                  onChange={setMode}
                  options={[
                    ['y', '연'],
                    ['q', '분기'],
                  ]}
                />
              }
            >
            {det ? (
              <>
                <PriceChart
                  key={mode}
                  pts={pts}
                  mode={mode}
                  k0={k0}
                  k1={k1}
                  refs={det.peak ? [{ v: det.peak[1], label: `전고점 ${eok(det.peak[1])}` }] : []}
                  idle={idle}
                  bands={hikes}
                  bandLabel="음영: 기준금리를 올리던 기간 (한국은행)"
                  strip={strip}
                />
                <p className="note">
                  {det.peak
                    ? `점선은 전고점: 4개 분기(12개월) 이동 중위가의 최댓값(${qLabel(det.peak[0])}까지). ${hasNow ? '전고점 대비는 지금 기준 가격 ÷ 전고점 − 1입니다. ' : ''}`
                    : ''}
                  차트를 누르거나 끌면 그 기간 값이 위에 나옵니다. 해제·직거래 제외.
                  {rs &&
                    ` 아래 띠는 한국은행 기준금리(월말 기준, ${ymLabel(rs.last)}까지)이고 세로축은 0%부터입니다. 기간 안에 바뀌었으면 처음→끝 값으로 적습니다. 기준금리와 서울 아파트값의 관계는 약했고 원인과 결과로 읽을 수 없습니다(해마다 기록은 아래 “서울 전체와 금리·주가”).`}
                </p>
                <details className="tbl">
                  <summary>표로 보기</summary>
                  <table>
                    <thead>
                      <tr>
                        <th>{mode === 'q' ? '분기' : '연도'}</th>
                        <th>중위가</th>
                        <th>거래</th>
                        {rs && <th>기준금리</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {[...pts].reverse().map((p) => (
                        <tr key={p.k}>
                          <td>{periodLabel(p.k, mode)}</td>
                          <td>{won(p.v)}</td>
                          <td>{p.n}건</td>
                          {rs && <td>{rateAt(p.k) ?? '–'}</td>}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            ) : (
              <p className="loading">상세 자료를 받는 중… {got ? bytes(got) : ''}</p>
            )}
            </Fold>
          </div>
        </section>
      )}

      {unit && det && (
        <section className="band">
          <div className="wrap cols">
            <div className="block">
              <ValueSection meta={meta} unit={unit} det={det} names={names} groupLabel={groupLabel} bt={bt} />

              <Fold id="score" title="내 기준 점수">
              {match && match.score != null ? (
                <>
                  <p className="score-line">
                    <b>{Math.round(match.score)}점</b> · 지금 후보 {total.toLocaleString('ko-KR')}개 중 {rank}위
                  </p>
                  {match.price != null && match.cond != null && (
                    <p className="note">
                      가격 판단 {Math.round(match.price)}점 × {Math.round(bal * 100)}% + 내 조건 {Math.round(match.cond)}점 ×{' '}
                      {Math.round((1 - bal) * 100)}%
                    </p>
                  )}
                  <table className="score-tbl">
                    <thead>
                      <tr>
                        <th>기준</th>
                        <th>값</th>
                        <th>점수</th>
                        <th>가중치</th>
                      </tr>
                    </thead>
                    {[
                      { key: 'p', title: groupName(PRICE_GROUP) || '가격 판단', sub: match.price, parts: priceParts },
                      { key: 'c', title: '내 조건 (교통·학군·단지)', sub: match.cond, parts: condParts },
                    ]
                      .filter((gp) => gp.parts.length > 0)
                      .map((gp) => (
                        <tbody key={gp.key}>
                          <tr className="grp">
                            <th colSpan={2}>{gp.title}</th>
                            <th>{gp.sub != null ? Math.round(gp.sub) : '—'}</th>
                            <th />
                          </tr>
                          {gp.parts.map((pt) => {
                            const c = crits.get(pt.key)!;
                            const blab =
                              ev && pt.b != null ? bt?.buckets?.[signalOf(c, evidenceSetting(c, set[pt.key]))]?.labels[pt.b] : null;
                            return (
                              <tr key={pt.key}>
                                <td>
                                  {critName(c, set[pt.key])}
                                  <small>
                                    {ev
                                      ? blab
                                        ? `구간 ${blab}`
                                        : '구간 결과 없음'
                                      : pt.hold
                                        ? '판단 보류: 너무 벗어나 가운데 점수'
                                        : `${c.labels[set[pt.key].dir]} 높은 점수`}
                                  </small>
                                </td>
                                <td>
                                  {pt.key === 'vr' && pt.v == null && valueHidden(unit.hh, meta.value)
                                    ? '싣지 않음(세대수 모름)'
                                    : critText(c, pt.v)}
                                </td>
                                <td>{Math.round(pt.s)}</td>
                                <td>{meta.score.weight_labels[pt.w]}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      ))}
                  </table>
                  <p className="note">
                    {ev
                      ? '기준 점수는 그 값이 든 구간이 과거 이듬해 같은 구 가운데보다 얼마나 더·덜 올랐는지(다른 기준을 함께 고려하고 시점마다 엇갈린 만큼 줄인 값)로 매겼습니다. 과거 기록이며 앞으로도 그렇다는 보장은 없습니다.'
                      : `기준 점수는 지금 목록의 후보 안에서 매긴 순위(0~100, 값이 없으면 ${meta.score.missing_percentile})입니다.${
                          match.parts.some((pt) => pt.hold)
                            ? ` "판단 보류"는 조건 대비 가격처럼 값이 고른 방향으로 너무 벗어나 자료에 없는 이유일 가능성이 큰 경우로, 순위에서 빼고 ${meta.score.missing_percentile}점을 줬습니다.`
                            : ''
                        }`}{' '}
                    묶음 점수는 기준 점수를 가중치로 평균한 값입니다. 비중·가중치·방향은 목록 화면의 &quot;내 기준&quot;에서 바꿉니다. 미래
                    가격을 예측하지 않습니다.
                  </p>
                </>
              ) : (
                <p className="note">
                  {match
                    ? '목록 화면의 "내 기준"에서 기준을 하나 이상 고르면 점수가 나옵니다.'
                    : '지금 입력한 지역·가격 조건의 후보가 아니라서 점수를 매기지 않았습니다.'}
                </p>
              )}
              </Fold>

              {cb && (
                <Fold id="cost" title={price ? '이 가격에 사면' : '입력한 예산으로 보면'}>
                  <p>
                    {hasNow ? '지금 기준 가격' : '중위가'} {won(cur)}에 산다면 부대비용 {won(cb.total)}이 더 들어 모두 {won(need)}입니다.
                    {!price &&
                      budget > 0 &&
                      ` 입력한 예산 ${won(budget)}보다 ${won(Math.abs(budget - need))} ${budget >= need ? '적습니다' : '많습니다'}.`}
                  </p>
                  <CostList b={cb} />
                </Fold>
              )}

              <Fold id="chg" title="최근 1·2·3년 변화">
              <CagrBars
                groups={[1, 2, 3].map((y) => ({
                  title: `${y}년`,
                  rows: [
                    { label: `이 단지 ${gl}`, v: y === 1 ? unit.c1 : y === 2 ? unit.c2 : unit.c3, hl: true },
                    { label: guName, v: (y === 1 ? gs?.c1 : y === 2 ? gs?.c2 : gs?.c3) ?? null },
                    { label: '서울', v: y === 1 ? meta.seoul.c1 : y === 2 ? meta.seoul.c2 : meta.seoul.c3 },
                  ],
                }))}
              />
              <p className="note">
                최근 12개월 ㎡당 중위가 ÷ 1·2·3년 전 같은 12개월 ㎡당 중위가 − 1 (누적). 두 기간 모두 거래가 {minN}건 이상일 때만
                계산합니다.
              </p>
              </Fold>

              <Fold id="cagr" title="연평균 상승률">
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
                모두 ㎡당 중위가 기준입니다. {guName}·서울은 두 기간에 모두 거래가 있는 단지마다 변화를 구해 그 중위값("가운데
                단지")을 씁니다. 구·서울 전체 거래의 중위가는 어느 지역·단지가 많이 거래됐는지에 따라 흔들리기 때문입니다.
              </p>
              </Fold>

              <Fold id="period" title="기간별 중위가">
              <table>
                <thead>
                  <tr>
                    <th>기간</th>
                    <th>중위가</th>
                    <th>㎡당</th>
                    <th>거래</th>
                    <th>지금까지</th>
                  </tr>
                </thead>
                <tbody>
                  {PERIOD_KS.map((k) => {
                    const r = wmap.get(k);
                    const win = winOf(k);
                    const ch =
                      k > 0 && r && w0 && r[2] >= minN && w0[2] >= minN && r[3] && w0[3] ? w0[3] / r[3] - 1 : null;
                    return (
                      <tr key={k}>
                        <td>
                          {k === 0 ? '최근 12개월' : `${k}년 전`}
                          {win && (
                            <small>
                              {shortDate(win[1])}~{shortDate(win[2])}
                            </small>
                          )}
                        </td>
                        <td>{eok(r?.[1])}</td>
                        <td>{r?.[3] != null ? `${num(r[3])}만` : '—'}</td>
                        <td>{r ? `${r[2]}건` : '0건'}</td>
                        <td>{k === 0 ? '' : pct(ch)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="note">지금까지 = 최근 12개월 ㎡당 중위가 ÷ 그 기간 ㎡당 중위가 − 1 (두 기간 모두 {minN}건 이상).</p>
              </Fold>
            </div>

            <div className="block">
              {(meta.kapt || meta.solo) && (
                <Fold id="cx" title="단지 정보">
                  <ComplexSection meta={meta} cx={cx} />
                  <SoloSection meta={meta} sl={sl} />
                </Fold>
              )}
              <LocationSection
                meta={meta}
                lc={lc}
                map={
                  meta.map && unit && lc ? (
                    <DetailMap
                      meta={meta}
                      id={id}
                      name={unit.nm}
                      dong={unit.dong}
                      lc={lc}
                      matches={matches}
                      lineSel={lineSel}
                      labels={new Map(meta.area_groups.map((a) => [a.key, a.label]))}
                    />
                  ) : null
                }
              />
              <RelSection meta={meta} gu={gu} guName={guName} unit={unit} det={det} gl={gl} />
              <MarketSection meta={meta} gu={gu} guName={guName} unit={unit} det={det} gl={gl} bt={bt} set={set} />

              <Fold id="jeonse" title="전세가율">
              {meta.rent_available ? (
                <>
                  {jt.length > 0 ? (
                    <table>
                      <thead>
                        <tr>
                          <th>전용면적</th>
                          <th>{jLabel} 중위</th>
                          <th>매매 중위</th>
                          <th>전세가율</th>
                        </tr>
                      </thead>
                      <tbody>
                        {jt.map(([ab, n, smed, jn, jmed, jr]) => (
                          <tr key={ab}>
                            <td>{ab}㎡대</td>
                            <td>
                              {eok(jmed)}
                              <small>{jn}건</small>
                            </td>
                            <td>
                              {eok(smed)}
                              <small>{n}건</small>
                            </td>
                            <td>{pct(jr, 0, false)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <p>
                      같은 전용면적에서 최근 12개월 {jLabel} {String(meta.rules.min_jeonse_n)}건 이상과 매매가 함께 있는 면적이
                      없어 계산하지 않았습니다(이 면적 그룹의 {jLabel} {det.jn ?? 0}건).
                    </p>
                  )}
                  {jt.length > 1 && (
                    <p className="note">
                      이 단지의 전세가율 {pct(unit.jr, 0, false)}는 면적별 전세가율을 매매 거래 수로 가중평균한 값입니다.
                    </p>
                  )}
                  {(unit.j5 != null || unit.j10 != null) && (
                    <p className="jhist">
                      지금 {pct(unit.jr, 0, false)} · 직전 5년 평균 {pct(unit.j5, 0, false)} · 직전 10년 평균{' '}
                      {pct(unit.j10, 0, false)}
                    </p>
                  )}
                  {det.jy.length > 0 && (
                    <details className="tbl">
                      <summary>해마다 전세가율 보기</summary>
                      <table>
                        <thead>
                          <tr>
                            <th>기간</th>
                            <th>전세가율</th>
                            <th>매매</th>
                            <th>전세</th>
                          </tr>
                        </thead>
                        <tbody>
                          {det.jy.map(([k, jr, nm, jm]) => {
                            const win = winOf(k);
                            return (
                              <tr key={k}>
                                <td>
                                  {year - k}년
                                  {win && (
                                    <small>
                                      {shortDate(win[1])}~{shortDate(win[2])}
                                    </small>
                                  )}
                                </td>
                                <td>{pct(jr, 0, false)}</td>
                                <td>{nm ?? 0}건</td>
                                <td>{jm ?? 0}건</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </details>
                  )}
                  <p className="note">
                    같은 단지·같은 전용면적({String(meta.rules.jeonse_area_step_m2 ?? 1)}㎡ 단위)의 전세 보증금과 매매가만
                    비교합니다. 면적이 다른 집끼리는 섞지 않습니다.{' '}
                    {newOnly
                      ? '월세·반전세는 빼고, 갱신 계약은 인상 상한(5%) 때문에 시세보다 낮아 뺐습니다. 계약구분이 없는 옛 신고 건은 포함합니다.'
                      : '월세·반전세는 빼고 계산했습니다. 신규·갱신 계약을 모두 포함합니다.'}{' '}
                    계약구분은 2021년 무렵부터 채워져, 그 전 해(직전 10년 평균에 들어가는 해)에는 갱신 계약이 섞입니다.
                  </p>
                </>
              ) : (
                <p className="note">전월세 실거래 자료를 아직 받지 못해 계산 전입니다.</p>
              )}
              </Fold>

              <Fold id="trades" title="최근 거래">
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
                직거래는 표시만 하고 중위가·지금 기준 가격 계산에서는 뺍니다. 유형이 —인 거래는 신고 자료에 구분 값이 없던 옛 거래입니다.
              </p>
              </Fold>
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
