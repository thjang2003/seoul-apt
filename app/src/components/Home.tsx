// 시작 화면: 찾기 방식(가격대로 찾기 / 내 조건으로 찾기), 가격대·예산·대출 입력, 그 결과(가격 표시와 분포 눈금자),
// 그 아래 평형·지역·필터. (v0.12: 입력을 결과 위로 옮김 — 넣은 값에 맞춰 아래에 결과가 나오게)
// 지역은 구로 고르거나 지하철 노선으로 고른다(v0.17: 고른 노선 역에서 직선 반경 안 단지).
// 내 조건으로 찾기는 대출 금액을 직접 넣거나, 연소득으로 LTV·집값 구간 한도·DSR 중 가장 작은 값을 계산한다.
import { useEffect, useMemo, useState } from 'react';
import { costBreakdown } from '../lib/costs';
import { eok, groupPyeong, groupRange, pct, rangeText, spanText, won } from '../lib/format';
import { donorOf, type GiftTax } from '../lib/gift';
import { meters, radiusOf } from '../lib/lines';
import { termYears } from '../lib/loan';
import { hhSet, isSolo, rateCases, SOLO_ONE, type Afford, type Match, type Mode } from '../lib/recommend';
import { agesFromYears, inRange, yearsFromAges } from '../lib/stepRange';
import type { Inputs, LoanMode, Where } from '../lib/storage';
import type { PriceRange } from '../lib/rangeDrag';
import type { DonorKey, Meta, RateType, Unit } from '../lib/types';
import { BudgetScale } from './BudgetScale';
import { CostList } from './CostList';
import { GiftList } from './GiftList';
import { LoanList } from './LoanList';
import { RateCasesDirect, RateCasesIncome } from './RateCases';
import { Seg } from './Seg';
import { StepRange } from './StepRange';

interface Props {
  meta: Meta;
  inp: Inputs;
  update: (p: Partial<Inputs>) => void;
  sample: boolean;
  afford: Afford;
  /** 증여세 계산 (내 조건으로 찾기에서 증여받을 돈을 넣었을 때, v0.19~) */
  gift: GiftTax | null;
  /** 보유 현금 + 증여세를 뺀 증여 */
  cashAll: number;
  units: Unit[];
  /** 고른 지역의 모든 단위 (단지 조건을 걸기 전, 세대수·연식 분포와 나홀로 수를 세는 데 쓴다) */
  all: Unit[];
  matches: Match[];
  pending: string[];
  failed: string[];
  /** 고른 노선 중 자료에 있는 것의 수 (v0.17~) */
  nLines: number;
}

export const MODES: [Mode, string][] = [
  ['price', '가격대로 찾기'],
  ['budget', '내 조건으로 찾기'],
];

const LMODES: [LoanMode, string][] = [
  ['direct', '대출 직접 입력'],
  ['income', '연소득으로 계산'],
];

const WHERES: [Where, string][] = [
  ['gu', '구로 고르기'],
  ['line', '지하철 노선으로'],
];

function MoneyField({
  id,
  label,
  value,
  onChange,
  empty = '만원 단위로 입력',
  error,
}: {
  id: string;
  label: string;
  value: number | null;
  onChange: (v: number | null) => void;
  empty?: string;
  /** 맞지 않는 값일 때 알림(칸을 붉게 하고 안내 대신 보여 준다) */
  error?: string;
}) {
  return (
    <div className={`field${error ? ' bad' : ''}`}>
      <label htmlFor={id}>{label}</label>
      <div className="inp">
        <input
          id={id}
          inputMode="numeric"
          autoComplete="off"
          enterKeyHint="done"
          placeholder="0"
          aria-invalid={error ? true : undefined}
          aria-describedby={`${id}-hint`}
          value={value ? String(value) : ''}
          onChange={(e) => {
            const d = e.target.value.replace(/[^0-9]/g, '').slice(0, 8);
            onChange(d ? Number(d) : null);
          }}
        />
        <span className="unit">만원</span>
      </div>
      <p className="hint" id={`${id}-hint`} role={error ? 'alert' : undefined}>
        {value ? won(value) : empty}
        {error && <span className="err">{error}</span>}
      </p>
    </div>
  );
}

/** 금리(연 %) 입력: "4." 같은 입력 중간 상태를 지키려고 글자를 따로 들고 있는다 */
function RateField({
  id,
  label,
  value,
  placeholder,
  hint,
  onChange,
}: {
  id: string;
  label: string;
  value: number | null;
  placeholder: string;
  hint: string;
  onChange: (v: number | null) => void;
}) {
  const [text, setText] = useState(value != null ? String(value) : '');
  useEffect(() => {
    setText((t) => {
      if (value == null) return t === '' || !Number.isFinite(Number(t)) ? t : '';
      return Number(t) === value ? t : String(value);
    });
  }, [value]);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="inp">
        <input
          id={id}
          inputMode="decimal"
          autoComplete="off"
          enterKeyHint="done"
          placeholder={placeholder}
          value={text}
          onChange={(e) => {
            let s = e.target.value.replace(/[^0-9.]/g, '');
            const i = s.indexOf('.');
            if (i >= 0) s = s.slice(0, i + 1) + s.slice(i + 1).replace(/\./g, '').slice(0, 2);
            s = s.slice(0, 5);
            setText(s);
            const v = Number(s);
            onChange(s === '' || !Number.isFinite(v) ? null : Math.min(v, 30));
          }}
        />
        <span className="unit">%</span>
      </div>
      <p className="hint">{hint}</p>
    </div>
  );
}

/** 정수 입력 (단위 표시) */
function IntField({
  id,
  label,
  value,
  unit,
  hint,
  max,
  onChange,
}: {
  id: string;
  label: string;
  value: number;
  unit: string;
  hint: string;
  max: number;
  onChange: (v: number) => void;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="inp">
        <input
          id={id}
          inputMode="numeric"
          autoComplete="off"
          enterKeyHint="done"
          value={value ? String(value) : ''}
          onChange={(e) => {
            const d = e.target.value.replace(/[^0-9]/g, '').slice(0, 2);
            onChange(d ? Math.min(Number(d), max) : 0);
          }}
        />
        <span className="unit">{unit}</span>
      </div>
      <p className="hint">{hint}</p>
    </div>
  );
}

/** 증여받을 돈 입력 (내 조건으로 찾기, v0.19~): 금액을 넣으면 주는 분·혼인출산 공제·10년 안 증여를 묻는다 */
function GiftInputs({ meta, inp, update }: { meta: Meta; inp: Inputs; update: (p: Partial<Inputs>) => void }) {
  const cfg = meta.gift;
  if (!cfg) return null;
  const d = donorOf(cfg, inp.donor);
  return (
    <div className="gift-in">
      <div className="money">
        <MoneyField
          id="gift"
          label="증여받을 돈 (선택)"
          value={inp.gift}
          onChange={(v) => update({ gift: v ?? 0 })}
          empty="부모님 등에게 받을 돈. 보유 현금에는 넣지 마세요"
        />
      </div>
      {inp.gift > 0 && (
        <>
          <fieldset>
            <legend>주는 분</legend>
            <div className="keys donors" role="group" aria-label="주는 분">
              {cfg.donors.items.map((x) => (
                <button key={x.key} type="button" className="key" aria-pressed={x.key === d.key} onClick={() => update({ donor: x.key as DonorKey })}>
                  {x.label}
                  <small>{x.deduction ? `공제 ${eok(x.deduction)}` : '공제 없음'}</small>
                </button>
              ))}
            </div>
            {d.skip && <p className="hint">{cfg.skip_generation.note}</p>}
          </fieldset>
          {d.lineal && (
            <label className="chk">
              <input type="checkbox" checked={inp.gmar} onChange={(e) => update({ gmar: e.target.checked })} />
              혼인·출산 공제 {eok(cfg.marriage.amount)} (혼인신고 전후 2년 또는 자녀 출생 2년 안에 받음)
            </label>
          )}
          <div className="money">
            <MoneyField
              id="gprior"
              label="10년 안에 같은 분에게 받은 증여"
              value={inp.gprior}
              onChange={(v) => update({ gprior: v ?? 0 })}
              empty={inp.donor === 'parent' ? '부모님 두 분에게 받은 것을 합쳐서. 없으면 비워 두세요' : '없으면 비워 두세요'}
            />
          </div>
        </>
      )}
    </div>
  );
}

export { rangeText } from '../lib/format';

/** 연식 눈금(년): 마지막은 "위 제한 없음" 자리 */
const AGE_STOPS = [0, 3, 5, 7, 10, 15, 20, 25, 30, 35, 40, 999];
const AGE_TICKS = [0, 2, 4, 6, 8, 10];
/** 세대수 눈금: 마지막은 "위 제한 없음" 자리 */
const HH_STOPS = [0, 100, 150, 200, 300, 500, 700, 1000, 1500, 2000, 3000, 999999];
const HH_TICKS = [0, 4, 7, 10];
const nfmt = new Intl.NumberFormat('ko-KR');

export function Home({ meta, inp, update, sample, afford, gift, cashAll, units, all, matches, pending, failed, nLines }: Props) {
  const costs = meta.costs;
  const lim = costs.acquisition_tax.rural_special_area_over;
  const price = inp.mode === 'price';
  const lc = meta.loan;
  // 연소득으로 계산: 내 조건으로 찾기 + 기준값이 있는 자료(v0.6~)일 때만
  const loanOn = !price && inp.lmode === 'income' && lc != null;
  const rateNow = inp.rate ?? lc?.rate.default ?? 0;
  const rtypes: [RateType, string][] = lc ? lc.dsr.stress.types.map((x) => [x.key, x.label]) : [];
  const rtypeNow = lc?.dsr.stress.types.find((x) => x.key === inp.rtype) ?? lc?.dsr.stress.types[0];
  // 금리가 1%p 바뀌면 (v0.16~): 연소득으로 계산할 때 같은 조건에서 금리만 바꿔 매수 가능 가격·한도·월 상환액
  const rcases = useMemo(
    () =>
      loanOn && lc
        ? rateCases(cashAll, { income: inp.income, debt: inp.debt, rate: rateNow, rtype: inp.rtype, years: inp.years, first: inp.first }, lc, costs)
        : [],
    [loanOn, lc, costs, cashAll, inp.income, inp.debt, rateNow, inp.rtype, inp.years, inp.first],
  );
  // 눈금자를 끄는 동안의 가격대(손을 떼면 inp에 저장된다). 판독부 숫자만 바로 따라간다
  const [draft, setDraft] = useState<PriceRange | null>(null);
  const [pmin, pmax] = draft ?? [inp.pmin, inp.pmax];
  // 입력칸에 적었지만 최대 < 최소라 반영하지 않은 가격대. 고칠 때까지 그래프·목록은 전 가격대 그대로 둔다
  const [pend, setPend] = useState<{ min: number | null; max: number | null; edited: 'min' | 'max' } | null>(null);
  const fMin = pend ? pend.min : inp.pmin;
  const fMax = pend ? pend.max : inp.pmax;
  const badRange = fMin != null && fMax != null && fMax < fMin;
  const setPrice = (min: number | null, max: number | null, edited: 'min' | 'max') => {
    if (min != null && max != null && max < min) setPend({ min, max, edited });
    else {
      setPend(null);
      update({ pmin: min, pmax: max });
    }
  };
  const rangeErr = badRange
    ? `최대 가격이 최소 가격(${eok(fMin)})보다 작습니다. 고칠 때까지 아래 그래프와 목록은 전 가격대(${rangeText(inp.pmin, inp.pmax)})로 둡니다.`
    : undefined;
  const shownMax = price ? pmax : afford.small;
  const b = shownMax != null && shownMax > 0 ? costBreakdown(shownMax, lim, costs) : null;
  const nComplex = new Set(matches.map((m) => m.u.id)).size;
  const order = meta.regions.map((r) => r.code);
  // 지하철 노선으로 고르기 (자료에 노선이 있을 때만)
  const lm = meta.lines;
  const byLine = inp.where === 'line' && lm != null;
  const radius = lm ? radiusOf(lm, inp.radius) : inp.radius;
  const lineIds = lm ? lm.items.map((x) => x.id) : [];
  const toggleLine = (id: string) => {
    const set = new Set(inp.lines);
    if (set.has(id)) set.delete(id);
    else set.add(id);
    update({ lines: lineIds.filter((x) => set.has(x)) });
  };
  const area = byLine ? `고른 노선 역 ${meters(radius)} 안` : '선택 지역';

  const toggleGu = (c: string) => {
    const set = new Set(inp.gus);
    if (set.has(c)) set.delete(c);
    else set.add(c);
    update({ gus: order.filter((x) => set.has(x)) });
  };
  const toggleGroup = (k: string) =>
    update({ groups: inp.groups.includes(k) ? inp.groups.filter((x) => x !== k) : [...inp.groups, k] });
  const nFilters = (inp.yearFrom != null || inp.yearTo != null ? 1 : 0) + (hhSet(inp) ? 1 : 0) + (inp.hideSolo ? 1 : 0) + (inp.hideLow ? 1 : 0);
  // 단지 조건(v0.19): 고른 지역 단지(면적 그룹을 합쳐 단지 하나씩)의 연식·세대수 분포와 나홀로 수
  const Y = Number(meta.as_of.slice(0, 4));
  const cxs = useMemo(() => {
    const seen = new Map<string, Unit>();
    for (const u of all) if (!seen.has(u.id)) seen.set(u.id, u);
    return [...seen.values()];
  }, [all]);
  const ages = useMemo(() => cxs.filter((u) => u.b != null).map((u) => Math.max(0, Y - (u.b as number))), [cxs, Y]);
  const hhs = useMemo(() => cxs.filter((u) => u.hh != null && u.hh > 0).map((u) => u.hh as number), [cxs]);
  const [ageLo, ageHi] = agesFromYears(Y, inp.yearFrom, inp.yearTo).map((v) => (v == null ? null : Math.max(0, v))) as [number | null, number | null];
  const soloN = useMemo(
    () => ({
      solo: cxs.filter((u) => isSolo(u.so)).length,
      one: cxs.filter((u) => u.so != null && (u.so & SOLO_ONE) !== 0).length,
      unknown: cxs.filter((u) => u.so == null).length,
    }),
    [cxs],
  );
  const hasSolo = cxs.some((u) => u.so !== undefined);
  const hhUnknownN = cxs.length - hhs.length;
  const sl = meta.solo;

  let why = '';
  if (byLine && !nLines) why = '지하철 노선을 1개 이상 고르세요.';
  else if (!byLine && !inp.gus.length) why = '희망 지역을 1곳 이상 고르세요.';
  else if (price && inp.pmin == null && inp.pmax == null) why = '찾을 가격대를 입력하세요.';
  else if (price && badRange) why = '최대 가격이 최소 가격보다 작습니다. 가격대를 고쳐 주세요.';
  else if (!price && afford.small == null) why = loanOn ? '보유 현금과 연소득을 입력하세요.' : '보유 현금과 대출 가능 금액을 입력하세요.';
  else if (pending.length) why = '단지 자료를 불러오는 중입니다.';
  const ready = !why;

  return (
    <main>
      <header className="band top">
        <div className="wrap">
          <h1>서울 아파트 예산 맞춤</h1>
          <p className="sub">
            실거래가로 서울 아파트 단지를 찾습니다. 원하는 가격대로 찾거나, 현금과 대출로 부대비용까지 내고 살 수 있는 가격
            안에서 찾습니다. 지역은 구나 지하철 노선으로 고르고, 내가 고른 기준으로 순위를 매겨 봅니다. 데이터 기준일 {meta.as_of}.
          </p>
        </div>
      </header>

      <section className="band face" aria-labelledby="ro-lab">
        <div className="wrap">
          <div className="modes">
            <Seg label="찾기 방식" value={inp.mode} onChange={(m) => update({ mode: m })} options={MODES} />
            <p className="note">
              {price
                ? '원하는 가격대와 지역을 넣으면 지금 기준 가격(최근 거래를 시세 흐름에 맞춘 추정치)이 그 안인 단지를 보여 줍니다.'
                : '보유 현금과 대출로 부대비용까지 내고 살 수 있는 최대 가격을 계산해 그 안의 단지를 보여 줍니다.'}
            </p>
          </div>
          <div className="inputs">
            {sample && <p className="note sample">처음 보여 드리는 예시 입력값입니다. 내 조건으로 바꿔 보세요.</p>}
            {price ? (
              <div className="money">
                <MoneyField
                  id="pmin"
                  label="최소 가격"
                  value={fMin}
                  onChange={(v) => setPrice(v, fMax, 'min')}
                  empty="비우면 제한 없음"
                  error={rangeErr && pend?.edited === 'min' ? rangeErr : undefined}
                />
                <MoneyField
                  id="pmax"
                  label="최대 가격"
                  value={fMax}
                  onChange={(v) => setPrice(fMin, v, 'max')}
                  empty="비우면 제한 없음"
                  error={rangeErr && pend?.edited !== 'min' ? rangeErr : undefined}
                />
              </div>
            ) : (
              <>
                {lc && <Seg label="대출 금액 입력 방식" value={inp.lmode} onChange={(v) => update({ lmode: v })} options={LMODES} />}
                {!loanOn ? (
                  <div className="money">
                    <MoneyField id="cash" label="보유 현금" value={inp.cash} onChange={(v) => update({ cash: v ?? 0 })} />
                    <MoneyField id="loan" label="대출 가능 금액" value={inp.loan} onChange={(v) => update({ loan: v ?? 0 })} />
                  </div>
                ) : (
                  lc && (
                    <>
                      <div className="money">
                        <MoneyField id="cash" label="보유 현금" value={inp.cash} onChange={(v) => update({ cash: v ?? 0 })} />
                        <MoneyField
                          id="income"
                          label="연소득 (대출받는 사람)"
                          value={inp.income}
                          onChange={(v) => update({ income: v ?? 0 })}
                          empty="세전 연소득을 만원 단위로"
                        />
                        <MoneyField
                          id="debt"
                          label="기존 대출의 연간 원리금"
                          value={inp.debt}
                          onChange={(v) => update({ debt: v ?? 0 })}
                          empty="신용대출·할부 등이 없으면 비워 두세요"
                        />
                      </div>
                      <div className="money">
                        <RateField
                          id="rate"
                          label="금리"
                          value={inp.rate}
                          placeholder={String(lc.rate.default)}
                          hint={`${inp.rate == null ? '비우면' : '기본값'} ${lc.rate.default}% · ${lc.rate.basis}`}
                          onChange={(v) => update({ rate: v })}
                        />
                        <IntField
                          id="years"
                          label="만기"
                          value={inp.years}
                          unit="년"
                          max={50}
                          hint={
                            termYears(inp.years, lc) !== inp.years
                              ? `${termYears(inp.years, lc)}년으로 계산합니다 (서울은 최장 ${lc.dsr.max_years}년)`
                              : `서울(규제지역)은 최장 ${lc.dsr.max_years}년`
                          }
                          onChange={(v) => update({ years: v })}
                        />
                      </div>
                      <fieldset>
                        <legend>금리 유형</legend>
                        <Seg label="금리 유형" value={inp.rtype} onChange={(v) => update({ rtype: v })} options={rtypes} />
                        {rtypeNow && (
                          <p className="hint">
                            DSR을 계산할 때 스트레스 금리 {(lc.dsr.stress.rate * rtypeNow.ratio).toFixed(1)}%p를 더합니다 ({rtypeNow.label}{' '}
                            {pct(rtypeNow.ratio, 0, false)} 반영)
                          </p>
                        )}
                      </fieldset>
                      <label className="chk">
                        <input type="checkbox" checked={inp.first} onChange={(e) => update({ first: e.target.checked })} />
                        생애최초 주택 구입 (LTV {pct(lc.ltv.first_home, 0, false)}, 6개월 안에 전입)
                      </label>
                      {inp.first && <p className="hint">부대비용에는 생애최초 취득세 감면을 넣지 않았습니다(감면 전 금액으로 계산).</p>}
                    </>
                  )
                )}
                {meta.gift && <GiftInputs meta={meta} inp={inp} update={update} />}
              </>
            )}
          </div>
          <div className="readout">
            {price ? (
              <>
                <p className="lab" id="ro-lab">
                  찾는 가격대 · 지금 기준 가격(추정)
                </p>
                <p className="big">{rangeText(pmin, pmax)}</p>
                <p className="sub2">
                  {b && pmax
                    ? `${eok(pmax)}에 사면 부대비용 ${won(b.total)}을 더해 모두 ${won(pmax + b.total)}이 듭니다 (전용 85㎡ 이하 기준)`
                    : '최대 가격을 넣으면 그 가격에 살 때 드는 부대비용을 함께 보여 줍니다'}
                </p>
              </>
            ) : (
              <>
                <p className="lab" id="ro-lab">
                  매수 가능 가격 · 전용 85㎡ 이하
                </p>
                <p className="big">{won(afford.small)}</p>
                <p className="sub2">
                  {loanOn
                    ? `85㎡ 초과는 ${won(afford.large)} · 현금 ${won(inp.cash)}${gift ? ` + 증여(세후) ${won(gift.net)}` : ''} + 대출 한도 ${won(afford.loan?.loan ?? 0)}`
                    : gift
                      ? `85㎡ 초과는 ${won(afford.large)} · 예산(현금+증여 세후+대출) ${won(afford.budget)}`
                      : `85㎡ 초과는 ${won(afford.large)} · 예산(현금+대출) ${won(afford.budget)}`}
                </p>
              </>
            )}
          </div>
          <BudgetScale
            units={units}
            afford={afford}
            costs={costs}
            loading={pending.length > 0}
            area={area}
            emptyCap={
              byLine
                ? '지하철 노선을 고르면 그 노선 역 가까이 단지의 지금 기준 가격 분포가 여기에 나옵니다.'
                : '지역을 고르면 단지별 지금 기준 가격 분포가 여기에 나옵니다.'
            }
            range={price ? [inp.pmin, inp.pmax] : undefined}
            onRange={
              price
                ? ([lo, hi]) => {
                    setPend(null);
                    update({ pmin: lo, pmax: hi });
                  }
                : undefined
            }
            onDraft={setDraft}
          />
          {!price && gift && meta.gift && (
            <>
              <p className="lab sec">증여세 (추정)</p>
              <GiftList t={gift} cfg={meta.gift} donor={donorOf(meta.gift, inp.donor).label} />
            </>
          )}
          {b && <CostList b={b} />}
          {loanOn && lc && afford.loan && <LoanList l={afford.loan} need={afford.need ?? 0} cfg={lc} rate={rateNow} income={inp.income} debt={inp.debt} />}
          {loanOn && lc && afford.small != null && rtypeNow && (
            <RateCasesIncome
              cases={rcases}
              stress={lc.dsr.stress.rate * rtypeNow.ratio}
              years={termYears(inp.years, lc)}
              repayment={lc.dsr.repayment}
            />
          )}
          {!price && !loanOn && lc && (
            <RateCasesDirect
              loan={inp.loan}
              rate={rateNow}
              years={termYears(inp.years, lc)}
              repayment={lc.dsr.repayment}
              rateNote={
                inp.rate != null
                  ? `"연소득으로 계산"에 넣은 ${inp.rate}%를 기준으로 했습니다`
                  : `기본값 ${lc.rate.default}%(${lc.rate.basis})를 기준으로 했습니다`
              }
            />
          )}
          <p className="note assume">
            {costs.assumption} 가정 · 85㎡ 초과는 농어촌특별세 0.2%가 더 붙습니다 · 세율·요율 확인일 {costs.checked_at}
          </p>
          {!price && gift && meta.gift && (
            <details className="opts basis">
              <summary>증여세 계산 기준</summary>
              <p className="note">
                실제 신고 전에 세무사나 국세청(홈택스·국세상담센터 126)에서 확인하세요. {meta.gift.assumption} 가정 · 기준 확인일 {meta.gift.checked_at}
              </p>
              <ul>
                <li>
                  {meta.gift.donors.title}: {meta.gift.donors.items.map((d) => `${d.label} ${d.deduction ? won(d.deduction) : '없음'}`).join(', ')} ·{' '}
                  {meta.gift.donors.source}
                </li>
                <li>
                  {meta.gift.marriage.title} {won(meta.gift.marriage.amount)}: {meta.gift.marriage.note} · {meta.gift.marriage.source}
                </li>
                <li>
                  {meta.gift.rates.title}:{' '}
                  {meta.gift.rates.brackets.map((r) => `${r.up_to != null ? `${eok(r.up_to)} 이하` : '그 초과'} ${pct(r.rate, 0, false)}`).join(', ')} ·{' '}
                  {meta.gift.rates.source}
                </li>
                <li>
                  {meta.gift.skip_generation.title}: {meta.gift.skip_generation.note} · {meta.gift.skip_generation.source}
                </li>
                <li>
                  {meta.gift.filing_credit.title}: {meta.gift.filing_credit.note} · {meta.gift.filing_credit.source}
                </li>
                <li>
                  {meta.gift.aggregate.title}: {meta.gift.aggregate.note} · {meta.gift.aggregate.source}
                </li>
                <li>과세최저한: 과세표준이 {won(meta.gift.min_base)} 미만이면 증여세가 없습니다.</li>
                {meta.gift.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </details>
          )}
          {loanOn && lc && (
            <>
              <p className="note">
                대출 한도는 규제 기준으로 계산한 추정치이며, 실제 한도는 은행 심사(신용, 소득 인정 방식, 상품)에 따라 다릅니다.
                특정 대출상품을 안내하지 않습니다. {lc.assumption} 가정 · 기준 확인일 {lc.checked_at}
              </p>
              <details className="opts basis">
                <summary>대출 한도 계산 기준</summary>
                <ul>
                  <li>
                    {lc.ltv.title}: 일반 {pct(lc.ltv.general, 0, false)}, 생애최초 {pct(lc.ltv.first_home, 0, false)} · {lc.ltv.source}
                  </li>
                  <li>
                    {lc.cap.title}: {lc.cap.source}
                  </li>
                  <li>
                    {lc.dsr.title}: 연소득의 {pct(lc.dsr.limit, 0, false)} 안에서 기존 대출과 새 대출의 연간 원리금을 갚을 수 있는 금액
                    ({lc.dsr.repayment}, 최장 {lc.dsr.max_years}년) · {lc.dsr.source}
                  </li>
                  <li>
                    {lc.dsr.stress.title}: DSR을 계산할 때만 금리에 {lc.dsr.stress.rate.toFixed(1)}%p ×{' '}
                    {lc.dsr.stress.types.map((x) => `${x.label} ${pct(x.ratio, 0, false)}`).join(', ')}를 더합니다 · {lc.dsr.stress.source}
                  </li>
                  <li>
                    {lc.rate.title} {lc.rate.default}%: {lc.rate.source}
                  </li>
                  {lc.notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              </details>
            </>
          )}
        </div>
      </section>

      <section className="band ctrl">
        <div className="wrap">
          <fieldset>
            <legend>
              평형 <span className="cnt">{inp.groups.length ? `${inp.groups.length}개 선택` : '고르지 않으면 전체'}</span>
            </legend>
            <div className="keys wide pyeong">
              {meta.area_groups.map((a) => (
                <button
                  key={a.key}
                  type="button"
                  className="key"
                  aria-pressed={inp.groups.includes(a.key)}
                  title={`${a.label} · 전용 ${groupRange(a)}`}
                  onClick={() => toggleGroup(a.key)}
                >
                  {groupPyeong(a, meta.area_pyeong)}
                  <small>{a.min <= 0 || a.max >= 10000 ? groupRange(a) : `${a.key}형 · ${groupRange(a)}`}</small>
                </button>
              ))}
            </div>
            {inp.groups.length > 0 && (
              <button type="button" className="linkbtn" onClick={() => update({ groups: [] })}>
                평형 모두 해제
              </button>
            )}
            {meta.area_pyeong && (
              <p className="hint">
                평형은 실거래 자료의 전용면적(㎡)을 전용률 {Math.round(meta.area_pyeong.supply_ratio * 100)}%로 나눠 어림한 공급면적이라
                단지마다 1~3평 다를 수 있습니다. 고른 평형의 전용면적 범위로 찾습니다.
              </p>
            )}
          </fieldset>

          <fieldset>
            <legend>
              희망 지역{' '}
              <span className="cnt">{byLine ? (nLines ? `노선 ${nLines}개 · 역 ${meters(radius)} 안` : '노선을 고르세요') : `${inp.gus.length}곳 선택`}</span>
            </legend>
            {lm && (
              <div className="where">
                <Seg label="지역 고르는 방법" value={byLine ? 'line' : 'gu'} onChange={(v) => update({ where: v })} options={WHERES} />
              </div>
            )}
            {byLine && lm ? (
              <>
                <div className="keys wide lines">
                  {lm.items.map((x) => (
                    <button
                      key={x.id}
                      type="button"
                      className="key"
                      aria-pressed={inp.lines.includes(x.id)}
                      title={`${x.name}: 서울 안이거나 ${meters(lm.max_m)} 안에 단지가 있는 역 ${x.ns}곳`}
                      onClick={() => toggleLine(x.id)}
                    >
                      <span className="lname">
                        <i className="ldot" style={{ background: x.color }} aria-hidden="true" />
                        {x.name}
                      </span>
                      <small>역 {x.ns}곳</small>
                    </button>
                  ))}
                </div>
                {inp.lines.length > 0 && (
                  <button type="button" className="linkbtn" onClick={() => update({ lines: [] })}>
                    노선 모두 해제
                  </button>
                )}
                <div className="radius">
                  <span className="lab">역에서 거리 (직선)</span>
                  <Seg
                    label="역에서 거리 (직선)"
                    value={String(radius)}
                    onChange={(v) => update({ radius: Number(v) })}
                    options={lm.radius.options.map((r): [string, string] => [String(r), meters(r)])}
                  />
                </div>
                <p className="hint">
                  고른 노선 역에서 단지(대표 지번 필지 중심)까지 직선거리로 찾습니다. 걷는 길은 이보다 길며, 흔히 역세권이라 부르는
                  걸어서 10분은 직선 800m로 어림합니다. 한 단지는 노선마다 가장 가까운 역 하나에만 붙고, 노선을 여러 개 고르면 그중
                  하나라도 가까운 단지가 들어갑니다.
                </p>
              </>
            ) : (
              <>
                <div className="keys">
                  {meta.regions.map((r) => (
                    <button key={r.code} type="button" className="key" aria-pressed={inp.gus.includes(r.code)} onClick={() => toggleGu(r.code)}>
                      {r.name}
                    </button>
                  ))}
                </div>
                <button type="button" className="linkbtn" onClick={() => update({ gus: inp.gus.length === order.length ? [] : order })}>
                  {inp.gus.length === order.length ? '모두 해제' : '25개 구 모두 선택'}
                </button>
              </>
            )}
            {failed.length > 0 && (
              <p className="note">일부 {byLine ? '노선·구' : '구'} 자료를 불러오지 못했습니다. 새로고침해 보세요.</p>
            )}
          </fieldset>

          <details className="opts" open={nFilters > 0}>
            <summary>단지 조건: 연식·세대수·나홀로 아파트{nFilters ? ` (${nFilters}개 적용)` : ''}</summary>
            <div className="filters">
              <fieldset>
                <legend>
                  연식{' '}
                  <span className="cnt">
                    {spanText(ageLo, ageHi, '년')}
                    {(inp.yearFrom != null || inp.yearTo != null) &&
                      ` · 준공 ${spanText(inp.yearFrom, inp.yearTo, '년', String).replace(' 이하', '까지').replace(' 이상', '부터')}`}
                  </span>
                </legend>
                {/* 손잡이를 끄는 동안 fieldset 바로 아래 자식이 늘거나 줄면 Chrome이 끌기를 놓친다(한 칸만 움직임). 내용을 div로 감싼다 */}
                <div className="fsb">
                  <StepRange
                    id="age"
                    name="연식"
                    stops={AGE_STOPS}
                    lo={ageLo}
                    hi={ageHi}
                    onChange={(lo, hi) => update(yearsFromAges(Y, lo, hi))}
                    fmt={(v) => `${v}년`}
                    values={ages}
                    ticks={AGE_TICKS}
                  />
                  <p className="hint">
                    연식 = {Y}년 − 준공연도. 고른 지역 단지 {nfmt.format(cxs.length)}곳의 분포이고, 진한 막대가 고른 범위입니다.
                    {inp.yearFrom != null || inp.yearTo != null ? ` 범위 안 ${nfmt.format(ages.filter((a) => inRange(a, ageLo, ageHi)).length)}곳.` : ''}
                  </p>
                </div>
              </fieldset>
              <fieldset>
                <legend>
                  세대수 <span className="cnt">{spanText(inp.hhMin, inp.hhMax, '세대')}</span>
                </legend>
                <div className="fsb">
                  <StepRange
                    id="hh"
                    name="세대수"
                    stops={HH_STOPS}
                    lo={inp.hhMin}
                    hi={inp.hhMax}
                    onChange={(lo, hi) => update({ hhMin: lo, hhMax: hi })}
                    fmt={(v) => nfmt.format(v)}
                    values={hhs}
                    ticks={HH_TICKS}
                  />
                  <p className="hint">
                    공동주택 단지 정보에 세대수가 있는 단지 {nfmt.format(hhs.length)}곳의 분포입니다
                    {hhSet(inp) ? ` (범위 안 ${nfmt.format(hhs.filter((h) => inRange(h, inp.hhMin, inp.hhMax)).length)}곳)` : ''}. 세대수 정보가 없는 단지{' '}
                    {nfmt.format(hhUnknownN)}곳은 대개 의무관리 대상이 아닌 작은 단지입니다.
                  </p>
                  {hhSet(inp) && (
                    <label className="chk">
                      <input type="checkbox" checked={inp.hhUnknown} onChange={(e) => update({ hhUnknown: e.target.checked })} />
                      세대수 정보가 없는 단지도 보기 ({nfmt.format(hhUnknownN)}곳)
                    </label>
                  )}
                </div>
              </fieldset>
              {hasSolo && sl && (
                <fieldset>
                  <legend>
                    나홀로 아파트{' '}
                    <span className="cnt">
                      고른 지역 {nfmt.format(soloN.solo)}곳 · 1개 동 {nfmt.format(soloN.one)}곳
                    </span>
                  </legend>
                  <label className="chk">
                    <input type="checkbox" checked={inp.hideSolo} onChange={(e) => update({ hideSolo: e.target.checked })} />
                    나홀로 아파트 빼기
                  </label>
                  {inp.hideSolo && (
                    <label className="chk sub">
                      <input type="checkbox" checked={inp.soloAll} onChange={(e) => update({ soloAll: e.target.checked })} />
                      주변과 상관없이 1개 동 단지는 모두 빼기
                    </label>
                  )}
                  <p className="hint">
                    나홀로 아파트: 동이 1개인 단지 중 직선 {nfmt.format(sl.radius_m)}m 안에 동이 {sl.multi_dong}개 이상인 다른 아파트 단지가{' '}
                    {sl.zone ? '없거나 상업지역에 있는 단지' : '없는 단지'}. 동 수는 공동주택 단지 정보에 있으면 그 값을, 없으면 실거래 신고의 동
                    이름으로 어림합니다(거래가 적은 작은 단지는 틀릴 수 있음).
                    {soloN.unknown > 0 ? ` 판정하지 못한 ${nfmt.format(soloN.unknown)}곳은 빼지 않습니다.` : ''}
                  </p>
                </fieldset>
              )}
              <label className="chk">
                <input type="checkbox" checked={inp.hideLow} onChange={(e) => update({ hideLow: e.target.checked })} />
                표본 적음(최근 12개월 거래 {String(meta.rules.low_sample_n)}건 미만) 숨기기
              </label>
            </div>
          </details>
        </div>
      </section>

      <div className="go">
        <div className="wrap">
          {ready ? (
            <>
              <p className="go-sum">
                {price ? (
                  <>
                    <b>{rangeText(inp.pmin, inp.pmax)}</b>
                    <span>찾는 가격대</span>
                  </>
                ) : (
                  <>
                    <b>최대 {eok(afford.small)}</b>
                    <span>예산 {eok(afford.budget)}</span>
                  </>
                )}
              </p>
              <a className="cta" href="#list">
                단지 {nComplex}곳 보기
              </a>
            </>
          ) : (
            <span className="cta" aria-disabled="true">
              {why}
            </span>
          )}
        </div>
      </div>
    </main>
  );
}
