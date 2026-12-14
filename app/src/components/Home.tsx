// 시작 화면: 찾기 방식(가격대로 찾기 / 내 조건으로 찾기), 가격 표시와 분포 눈금자, 그 아래 입력.
import { costBreakdown } from '../lib/costs';
import { eok, won } from '../lib/format';
import type { Afford, Match, Mode } from '../lib/recommend';
import type { Inputs } from '../lib/storage';
import type { Meta, Unit } from '../lib/types';
import { BudgetScale } from './BudgetScale';
import { CostList } from './CostList';
import { Seg } from './Seg';

interface Props {
  meta: Meta;
  inp: Inputs;
  update: (p: Partial<Inputs>) => void;
  sample: boolean;
  afford: Afford;
  units: Unit[];
  matches: Match[];
  pending: string[];
  failed: string[];
}

export const MODES: [Mode, string][] = [
  ['price', '가격대로 찾기'],
  ['budget', '내 조건으로 찾기'],
];

function MoneyField({
  id,
  label,
  value,
  onChange,
  empty = '만원 단위로 입력',
}: {
  id: string;
  label: string;
  value: number | null;
  onChange: (v: number | null) => void;
  empty?: string;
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
          placeholder="0"
          value={value ? String(value) : ''}
          onChange={(e) => {
            const d = e.target.value.replace(/[^0-9]/g, '').slice(0, 8);
            onChange(d ? Number(d) : null);
          }}
        />
        <span className="unit">만원</span>
      </div>
      <p className="hint">{value ? won(value) : empty}</p>
    </div>
  );
}

function YearField({ id, label, value, onChange }: { id: string; label: string; value: number | null; onChange: (v: number | null) => void }) {
  return (
    <input
      id={id}
      aria-label={label}
      inputMode="numeric"
      autoComplete="off"
      placeholder={label}
      value={value ?? ''}
      onChange={(e) => {
        const d = e.target.value.replace(/[^0-9]/g, '').slice(0, 4);
        onChange(d ? Number(d) : null);
      }}
    />
  );
}

/** 가격대 표기 "6억~9억", "6억 이상", "9억 이하" */
export function rangeText(min: number | null, max: number | null): string {
  if (min != null && max != null) return `${eok(min)}~${eok(max)}`;
  if (min != null) return `${eok(min)} 이상`;
  if (max != null) return `${eok(max)} 이하`;
  return '가격대 미입력';
}

export function Home({ meta, inp, update, sample, afford, units, matches, pending, failed }: Props) {
  const costs = meta.costs;
  const lim = costs.acquisition_tax.rural_special_area_over;
  const price = inp.mode === 'price';
  const shownMax = price ? inp.pmax : afford.small;
  const b = shownMax != null && shownMax > 0 ? costBreakdown(shownMax, lim, costs) : null;
  const nComplex = new Set(matches.map((m) => m.u.id)).size;
  const order = meta.regions.map((r) => r.code);

  const toggleGu = (c: string) => {
    const set = new Set(inp.gus);
    if (set.has(c)) set.delete(c);
    else set.add(c);
    update({ gus: order.filter((x) => set.has(x)) });
  };
  const toggleGroup = (k: string) =>
    update({ groups: inp.groups.includes(k) ? inp.groups.filter((x) => x !== k) : [...inp.groups, k] });
  const nFilters = (inp.groups.length ? 1 : 0) + (inp.yearFrom != null || inp.yearTo != null ? 1 : 0) + (inp.hideLow ? 1 : 0);

  let why = '';
  if (!inp.gus.length) why = '희망 지역을 1곳 이상 고르세요.';
  else if (price && inp.pmin == null && inp.pmax == null) why = '찾을 가격대를 입력하세요.';
  else if (price && inp.pmin != null && inp.pmax != null && inp.pmin > inp.pmax) why = '최소 가격이 최대 가격보다 큽니다.';
  else if (!price && afford.small == null) why = '보유 현금과 대출 가능 금액을 입력하세요.';
  else if (pending.length) why = '단지 자료를 불러오는 중입니다.';
  const ready = !why;

  return (
    <main>
      <header className="band top">
        <div className="wrap">
          <h1>서울 아파트 예산 맞춤</h1>
          <p className="sub">
            실거래가로 서울 아파트 단지를 찾습니다. 원하는 가격대로 찾거나, 현금과 대출로 부대비용까지 내고 살 수 있는 가격
            안에서 찾고, 내가 고른 기준으로 순위를 매겨 봅니다. 데이터 기준일 {meta.as_of}.
          </p>
        </div>
      </header>

      <section className="band face" aria-labelledby="ro-lab">
        <div className="wrap">
          <div className="modes">
            <Seg label="찾기 방식" value={inp.mode} onChange={(m) => update({ mode: m })} options={MODES} />
            <p className="note">
              {price
                ? '원하는 가격대(최근 12개월 중위 거래가)와 지역을 넣으면 그 안의 단지를 보여 줍니다.'
                : '보유 현금과 대출로 부대비용까지 내고 살 수 있는 최대 가격을 계산해 그 안의 단지를 보여 줍니다.'}
            </p>
          </div>
          <div className="readout">
            {price ? (
              <>
                <p className="lab" id="ro-lab">
                  찾는 가격대 · 최근 12개월 중위 거래가
                </p>
                <p className="big">{rangeText(inp.pmin, inp.pmax)}</p>
                <p className="sub2">
                  {b && inp.pmax
                    ? `${eok(inp.pmax)}에 사면 부대비용 ${won(b.total)}을 더해 모두 ${won(inp.pmax + b.total)}이 듭니다 (전용 85㎡ 이하 기준)`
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
                  85㎡ 초과는 {won(afford.large)} · 예산(현금+대출) {won(afford.budget)}
                </p>
              </>
            )}
          </div>
          <BudgetScale
            units={units}
            afford={afford}
            costs={costs}
            loading={pending.length > 0}
            range={price ? [inp.pmin, inp.pmax] : undefined}
          />
          {b && <CostList b={b} />}
          <p className="note assume">
            {costs.assumption} 가정 · 85㎡ 초과는 농어촌특별세 0.2%가 더 붙습니다 · 세율·요율 확인일 {costs.checked_at}
          </p>
        </div>
      </section>

      <section className="band ctrl">
        <div className="wrap">
          {sample && <p className="note sample">처음 보여 드리는 예시 입력값입니다. 내 조건으로 바꿔 보세요.</p>}
          {price ? (
            <div className="money">
              <MoneyField id="pmin" label="최소 가격" value={inp.pmin} onChange={(v) => update({ pmin: v })} empty="비우면 제한 없음" />
              <MoneyField id="pmax" label="최대 가격" value={inp.pmax} onChange={(v) => update({ pmax: v })} empty="비우면 제한 없음" />
            </div>
          ) : (
            <div className="money">
              <MoneyField id="cash" label="보유 현금" value={inp.cash} onChange={(v) => update({ cash: v ?? 0 })} />
              <MoneyField id="loan" label="대출 가능 금액" value={inp.loan} onChange={(v) => update({ loan: v ?? 0 })} />
            </div>
          )}

          <fieldset>
            <legend>
              희망 지역 <span className="cnt">{inp.gus.length}곳 선택</span>
            </legend>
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
            {failed.length > 0 && <p className="note">일부 구 자료를 불러오지 못했습니다. 새로고침해 보세요.</p>}
          </fieldset>

          <details className="opts" open={nFilters > 0}>
            <summary>선택 필터{nFilters ? ` (${nFilters})` : ''}</summary>
            <div className="filters">
              <fieldset>
                <legend>전용면적 그룹 (고르지 않으면 전체)</legend>
                <div className="keys wide">
                  {meta.area_groups.map((a) => (
                    <button
                      key={a.key}
                      type="button"
                      className="key"
                      aria-pressed={inp.groups.includes(a.key)}
                      title={`전용 ${a.min}~${a.max >= 10000 ? '' : a.max}㎡`}
                      onClick={() => toggleGroup(a.key)}
                    >
                      {a.label}
                      <small>
                        {a.min}~{a.max >= 10000 ? '' : a.max}㎡
                      </small>
                    </button>
                  ))}
                </div>
              </fieldset>
              <fieldset>
                <legend>준공연도</legend>
                <div className="years">
                  <YearField id="yf" label="부터 (예: 2000)" value={inp.yearFrom} onChange={(v) => update({ yearFrom: v })} />
                  <span>~</span>
                  <YearField id="yt" label="까지 (예: 2026)" value={inp.yearTo} onChange={(v) => update({ yearTo: v })} />
                </div>
              </fieldset>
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
