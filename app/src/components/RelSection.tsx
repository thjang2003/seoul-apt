// 상대평가: 구 안 상대 위치와 비교 단지와의 가격 비율을 과거와 비교한다 (㎡당 중위가 기준).
// - 구 대비: 창 k의 단지 ㎡당 중위가 ÷ 구 기준값. 구 기준값 = 최근 12개월 구 ㎡당 중위가 ÷ 같은 단지 기준 상승 배수 g_k
// - 비교 단지: 창 k의 두 단지 ㎡당 중위가 비율 (두 단지 모두 그 창에 거래 min_cagr_n건 이상)
import { useEffect, useMemo, useState } from 'react';
import { loadDetail, loadList } from '../lib/data';
import { compareOptions, num, pct } from '../lib/format';
import type { DetailUnit, ListUnit, Meta, Unit, WindowStat } from '../lib/types';
import { PriceChart, type Pt, type RefLine } from './PriceChart';

interface Props {
  meta: Meta;
  gu: string;
  guName: string;
  unit: Unit;
  det: DetailUnit;
  gl: string;
  /** 위에 다른 칸이 있으면 제목 위 여백 */
  gap?: boolean;
}

/** 비율 표기: 1.12 → "+12%", 0.9 → "−10%" */
const rel = (v: number | null | undefined) => (v == null ? '—' : pct(v - 1, 0));

/** 창 k(1..years)의 평균, 값이 minYears개 미만이면 null */
function avgOf(series: Map<number, number>, years: number, minYears: number): number | null {
  const vs: number[] = [];
  for (let k = 1; k <= years; k++) {
    const v = series.get(k);
    if (v != null) vs.push(v);
  }
  return vs.length >= minYears ? vs.reduce((a, b) => a + b, 0) / vs.length : null;
}

/** 거래가 min건 이상인 창의 ㎡당 중위가 */
function ppmByK(w: WindowStat[], min: number): Map<number, number> {
  const out = new Map<number, number>();
  for (const [k, , n, ppm] of w) if (n >= min && ppm != null) out.set(k, ppm);
  return out;
}

export function RelSection({ meta, gu, guName, unit, det, gl, gap }: Props) {
  const year = Number(meta.as_of.slice(0, 4));
  const minN = Number(meta.rules.min_cagr_n);
  const h = meta.history;
  const mine = useMemo(() => ppmByK(det.w, minN), [det.w, minN]);
  const gs = meta.gu[gu];

  // 구 대비 상대 위치 시계열과 창마다의 구 기준값
  const { relK, baseK } = useMemo(() => {
    const relK = new Map<number, number>();
    const baseK = new Map<number, number>();
    if (!gs?.ppm) return { relK, baseK };
    for (const [k, gk] of gs.ix) {
      if (gk != null && gk > 0) baseK.set(k, gs.ppm / gk);
    }
    for (const [k, ppm] of mine) {
      const b = baseK.get(k);
      if (b != null) relK.set(k, ppm / b);
    }
    return { relK, baseK };
  }, [mine, gs]);
  const relPts: Pt[] = [...relK.entries()].map(([k, v]) => ({ k: year - k, v, n: det.w.find((r) => r[0] === k)?.[2] ?? 0 })).sort((a, b) => a.k - b.k);
  const r5 = unit.r5;
  const r10 = unit.r10;

  // 비교 단지
  const [cgu, setCgu] = useState(gu);
  const [clist, setClist] = useState<ListUnit[] | null>(null);
  const [ckey, setCkey] = useState('');
  const [cdet, setCdet] = useState<DetailUnit | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    setClist(null);
    loadList(cgu).then(
      (f) => {
        if (live) setClist(f.units);
      },
      () => {
        if (live) setClist([]);
      },
    );
    return () => {
      live = false;
    };
  }, [cgu]);
  useEffect(() => {
    let live = true;
    setCdet(undefined);
    if (!ckey) return;
    loadDetail(cgu).then(
      (f) => {
        if (live) setCdet(f.units[ckey] ?? null);
      },
      () => {
        if (live) setCdet(null);
      },
    );
    return () => {
      live = false;
    };
  }, [cgu, ckey]);
  const labels = useMemo(() => new Map(meta.area_groups.map((a) => [a.key, a.label])), [meta]);
  const opts = useMemo(
    () =>
      compareOptions(clist ?? [], labels).filter(
        (o) => !(cgu === gu && o.key === `${unit.id}|${unit.g}`),
      ),
    [clist, cgu, gu, unit.id, unit.g, labels],
  );
  const cname = opts.find((o) => o.key === ckey)?.label ?? '';
  const ratioK = useMemo(() => {
    const out = new Map<number, number>();
    if (!cdet) return out;
    const other = ppmByK(cdet.w, minN);
    for (const [k, v] of mine) {
      const o = other.get(k);
      if (o) out.set(k, v / o);
    }
    return out;
  }, [cdet, mine, minN]);
  const ratioPts: Pt[] = [...ratioK.entries()].map(([k, v]) => ({ k: year - k, v, n: 0 })).sort((a, b) => a.k - b.k);
  const c0 = ratioK.get(0) ?? null;
  const c5 = avgOf(ratioK, 5, h.min_years_5);
  const c10 = avgOf(ratioK, 10, h.min_years_10);
  const winText = (k: number) => {
    const wv = meta.hwin.find((r) => r[0] === k);
    return wv ? `${wv[1].slice(2).replace(/-/g, '.')}~${wv[2].slice(2).replace(/-/g, '.')}` : '';
  };
  const k0 = year - h.max_years;

  const relRefs: RefLine[] = [{ v: 1, label: `${guName} 기준값` }];
  if (r5 != null) relRefs.push({ v: r5, label: `직전 5년 평균 ${rel(r5)}` });

  return (
    <>
      <h2 className={gap ? 'gap' : undefined}>구 안 상대 위치</h2>
      {unit.rn != null ? (
        <p>
          최근 12개월 이 단지 {gl}의 ㎡당 가격은 {guName} 기준값 대비 <b>{rel(unit.rn)}</b>입니다.{' '}
          {r5 != null || r10 != null
            ? `직전 5년 평균은 ${rel(r5)}, 직전 10년 평균은 ${rel(r10)}입니다.`
            : '과거 평균을 낼 만큼 해마다 거래가 있지는 않았습니다.'}
        </p>
      ) : (
        <p>최근 12개월 거래가 {minN}건 미만이라 계산하지 않았습니다.</p>
      )}
      {relPts.length > 1 && (
        <>
          <PriceChart
            pts={relPts}
            mode="y"
            k0={k0}
            k1={year}
            refs={relRefs}
            idle="해마다 12개월(12월 15일~이듬해 12월 14일) 기준 · 누르면 값"
            fmt={(v) => rel(v)}
            read={(p) => (
              <>
                <b>{p.k}년</b>({winText(year - p.k)}) {guName} 기준값 대비 {rel(p.v)} · 거래 {p.n}건
              </>
            )}
            aria={`${guName} 기준값 대비 이 단지 ㎡당 가격의 연도별 상대 위치. 아래 표로 보기에 같은 값이 있습니다.`}
            refKey
            gapLabel={`옅은 선: 이 단지 거래가 ${minN}건 미만인 해를 앞뒤 값으로 이은 구간`}
          />
          <details className="tbl">
            <summary>표로 보기</summary>
            <table>
              <thead>
                <tr>
                  <th>기간</th>
                  <th>이 단지 ㎡당</th>
                  <th>구 기준값</th>
                  <th>상대 위치</th>
                </tr>
              </thead>
              <tbody>
                {[...relK.entries()]
                  .sort((a, b) => a[0] - b[0])
                  .map(([k, v]) => (
                    <tr key={k}>
                      <td>
                        {year - k}년<small>{winText(k)}</small>
                      </td>
                      <td>{num(mine.get(k))}만</td>
                      <td>{num(baseK.get(k))}만</td>
                      <td>{rel(v)}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </details>
        </>
      )}
      <p className="note">
        구 기준값은 최근 12개월 {guName} ㎡당 중위가({num(gs?.ppm)}만원, 모든 면적)를 같은 단지끼리 비교한 상승 배수로 과거
        12개월마다 되돌린 값입니다. 그래서 상대 위치가 과거 평균보다 높으면 이 단지가 {guName}의 가운데 단지보다 더 올랐다는
        뜻입니다. 이 단지 거래가 {minN}건 이상인 해만 씁니다.
      </p>

      <h3 className="gap">비교 단지와 가격 비율</h3>
      <div className="cmp-pick">
        <label className="sel">
          <span>구</span>
          <select
            value={cgu}
            onChange={(e) => {
              setCgu(e.target.value);
              setCkey('');
            }}
          >
            {meta.regions.map((r) => (
              <option key={r.code} value={r.code}>
                {r.name}
              </option>
            ))}
          </select>
        </label>
        <label className="sel grow">
          <span>단지</span>
          <select value={ckey} onChange={(e) => setCkey(e.target.value)} disabled={!clist}>
            <option value="">{clist ? '비교할 단지를 고르세요' : '불러오는 중…'}</option>
            {opts.map((o) => (
              <option key={o.key} value={o.key}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {ckey &&
        (cdet === undefined ? (
          <p className="loading">비교 단지 자료를 받는 중…</p>
        ) : cdet === null ? (
          <p className="note">비교 단지 자료를 찾지 못했습니다.</p>
        ) : (
          <>
            <p>
              {c0 != null ? (
                <>
                  최근 12개월 이 단지의 ㎡당 가격은 {cname}의 <b>{c0.toFixed(2)}배</b>({rel(c0)})입니다.{' '}
                  {c5 != null ? `직전 5년 평균은 ${c5.toFixed(2)}배` : ''}
                  {c5 != null && c10 != null ? ', ' : ''}
                  {c10 != null ? `직전 10년 평균은 ${c10.toFixed(2)}배` : ''}
                  {c5 != null || c10 != null ? '입니다.' : '과거 평균을 낼 만큼 두 단지가 같은 해에 거래되지 않았습니다.'}
                </>
              ) : (
                `최근 12개월에 두 단지 모두 거래가 ${minN}건 이상 있어야 비교합니다.`
              )}
            </p>
            {ratioPts.length > 1 && (
              <PriceChart
                pts={ratioPts}
                mode="y"
                k0={k0}
                k1={year}
                refs={[{ v: 1, label: '같은 가격' }, ...(c5 != null ? [{ v: c5, label: `직전 5년 평균 ${c5.toFixed(2)}배` }] : [])]}
                idle="해마다 12개월 기준 · 이 단지 ㎡당 ÷ 비교 단지 ㎡당"
                fmt={(v) => `${v.toFixed(2)}배`}
                read={(p) => (
                  <>
                    <b>{p.k}년</b>({winText(year - p.k)}) 비교 단지의 {p.v.toFixed(2)}배
                  </>
                )}
                aria={`이 단지 ㎡당 가격 ÷ ${cname} ㎡당 가격의 연도별 비율`}
                refKey
                gapLabel={`옅은 선: 두 단지 중 한쪽이라도 거래가 ${minN}건 미만인 해를 앞뒤 값으로 이은 구간`}
              />
            )}
          </>
        ))}
      <p className="note">
        두 단지 모두 그해 12개월 거래가 {minN}건 이상일 때만 비교합니다. ㎡당 가격이라 면적이 달라도 비교할 수 있지만, 같은
        면적끼리 보는 편이 정확합니다.
      </p>
    </>
  );
}
