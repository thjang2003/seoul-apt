// 앱 상태(입력값, 해시 라우팅, 구별 목록 자료)를 들고 화면을 고른다.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { DetailPage } from './components/DetailPage';
import { Footer } from './components/Footer';
import { Home } from './components/Home';
import { ListPage } from './components/ListPage';
import { loadBacktest, loadLine, loadList, loadMeta } from './lib/data';
import { giftTax } from './lib/gift';
import { nearMap, radiusOf, selectedLines } from './lib/lines';
import { affordability, affordabilityWithLoan, filterUnits, matchRange, matchUnits, sortMatches, withScores } from './lib/recommend';
import { parseHash, type Route } from './lib/route';
import { balanceOf, scoreUnits, settingsFor } from './lib/score';
import { SAMPLE, loadInputs, saveInputs, type Inputs } from './lib/storage';
import type { Backtest, LineFile, ListFile, Meta, Unit } from './lib/types';

const PAGE = 30;

const unitCache = new WeakMap<ListFile, Unit[]>();
function unitsOf(f: ListFile): Unit[] {
  let us = unitCache.get(f);
  if (!us) {
    us = f.units.map((u) => ({ ...u, gu: f.code, guName: f.name }));
    unitCache.set(f, us);
  }
  return us;
}

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaErr, setMetaErr] = useState<string | null>(null);
  const [bt, setBt] = useState<Backtest | null>(null);
  const [route, setRoute] = useState<Route>(() => parseHash(location.hash));
  const [saved] = useState(loadInputs);
  const [inp, setInp] = useState<Inputs>(saved ?? SAMPLE);
  const [sample, setSample] = useState(saved == null);
  const [shown, setShown] = useState(PAGE);
  const [files, setFiles] = useState<Record<string, ListFile>>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
  // 지하철 노선 파일 (v0.17~): 노선 id → 파일·오류
  const [lfiles, setLfiles] = useState<Record<string, LineFile>>({});
  const [lerrs, setLerrs] = useState<Record<string, string>>({});
  // 노선 역 순서 보기에서 펼친 역 ("노선id|역 이름")
  const [openSt, setOpenSt] = useState<ReadonlySet<string>>(new Set());
  const listY = useRef(0);
  const prev = useRef<Route>(route);

  useEffect(() => {
    loadMeta().then(setMeta, (e: unknown) => setMetaErr(String(e)));
    // 검증 요약은 기준 옆 설명과 "과거 검증 반영" 점수에 쓴다. 못 받으면 과거 검증 반영 점수는 모두 50점이 된다
    loadBacktest().then(setBt, () => setBt(null));
  }, []);

  // 목록 → 상세 → 목록으로 돌아오면 보던 위치로 되돌린다
  useEffect(() => {
    const on = () => {
      const next = parseHash(location.hash);
      if (prev.current.name === 'list') listY.current = window.scrollY;
      prev.current = next;
      setRoute(next);
    };
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  useLayoutEffect(() => {
    window.scrollTo(0, route.name === 'list' ? listY.current : 0);
  }, [route]);

  useEffect(() => {
    if (!sample) saveInputs(inp);
  }, [inp, sample]);

  // 노선으로 찾기: 고른 노선(자료에 있는 것만)과 그 노선 역 가까이에 단지가 있는 구
  // (노선 자료가 없는 옛 자료면 구로 찾는다. meta를 받기 전에는 어느 쪽인지 몰라 구 목록을 받지 않는다)
  const wantLine = inp.where === 'line';
  const byLine = wantLine && meta?.lines != null;
  const lineSel = useMemo(() => (byLine ? selectedLines(meta?.lines, inp.lines) : []), [byLine, meta, inp.lines]);
  const radius = meta?.lines ? radiusOf(meta.lines, inp.radius) : inp.radius;
  const areaGus = useMemo(() => {
    if (!wantLine) return inp.gus;
    if (!meta) return [];
    if (!byLine) return inp.gus;
    const set = new Set(lineSel.flatMap((x) => x.gus));
    return meta.regions.map((r) => r.code).filter((c) => set.has(c));
  }, [wantLine, byLine, lineSel, inp.gus, meta]);
  const needGus = route.name === 'apt' && !areaGus.includes(route.gu) ? [...areaGus, route.gu] : areaGus;
  const needKey = needGus.join(',');
  const lineKey = lineSel.map((x) => x.id).join(',');
  useEffect(() => {
    let live = true;
    for (const id of lineKey ? lineKey.split(',') : []) {
      loadLine(id).then(
        (f) => {
          if (live) setLfiles((p) => (p[id] ? p : { ...p, [id]: f }));
        },
        (e: unknown) => {
          if (live) setLerrs((p) => ({ ...p, [id]: String(e) }));
        },
      );
    }
    return () => {
      live = false;
    };
  }, [lineKey]);
  useEffect(() => {
    let live = true;
    for (const c of needKey ? needKey.split(',') : []) {
      loadList(c).then(
        (f) => {
          if (live) setFiles((p) => (p[c] ? p : { ...p, [c]: f }));
        },
        (e: unknown) => {
          if (live) setErrs((p) => ({ ...p, [c]: String(e) }));
        },
      );
    }
    return () => {
      live = false;
    };
  }, [needKey]);

  const update = (p: Partial<Inputs>) => {
    setInp((o) => ({ ...o, ...p }));
    // 찾기 방식·보기만 바꾸면 예시 입력값 표시는 그대로 둔다
    const keys = Object.keys(p);
    if (!keys.every((k) => k === 'mode' || k === 'rview' || k === 'lview')) setSample(false);
    setShown(PAGE);
    setOpenSt(new Set());
    listY.current = 0;
  };

  // 내 조건으로 찾기: 대출을 직접 넣으면 현금 + 대출이 예산, 연소득으로 계산하면 가격마다 대출 한도를 다시 구한다
  // 증여받을 돈이 있으면 증여세를 뺀 금액을 현금에 더한다 (v0.19~)
  const { cash, loan, lmode, income, debt, rate, rtype, years, first, gift: giftAmt, donor, gmar, gprior } = inp;
  const gift = useMemo(
    () => (meta?.gift && giftAmt > 0 ? giftTax({ amount: giftAmt, donor, marriage: gmar, prior: gprior }, meta.gift) : null),
    [meta, giftAmt, donor, gmar, gprior],
  );
  const cashAll = cash + (gift?.net ?? 0);
  const afford = useMemo(() => {
    if (!meta) return null;
    if (lmode === 'income' && meta.loan) {
      const li = { income, debt, rate: rate ?? meta.loan.rate.default, rtype, years, first };
      return affordabilityWithLoan(cashAll, li, meta.loan, meta.costs);
    }
    return affordability(cashAll + loan, meta.costs);
  }, [meta, cashAll, loan, lmode, income, debt, rate, rtype, years, first]);
  // 노선으로 찾기는 고른 노선 역 반경 안 단지만 (한 단지는 노선마다 가장 가까운 역 하나에 붙는다)
  const lineFiles = useMemo(() => lineSel.map((x) => lfiles[x.id]).filter((f): f is LineFile => f != null), [lineSel, lfiles]);
  const near = useMemo(() => (byLine ? nearMap(lineFiles, radius) : null), [byLine, lineFiles, radius]);
  const selUnits = useMemo(() => {
    const us = areaGus.flatMap((c) => (files[c] ? unitsOf(files[c]) : []));
    return near ? us.filter((u) => near.has(u.id)) : us;
  }, [areaGus, files, near]);
  const filtered = useMemo(() => filterUnits(selUnits, inp), [selUnits, inp]);
  const set = useMemo(() => (meta ? settingsFor(meta.score, inp.crit) : null), [meta, inp.crit]);
  const year = meta ? Number(meta.as_of.slice(0, 4)) : 0;
  // 후보: 가격대로 찾기는 입력한 가격대, 내 조건으로 찾기는 매수 가능 가격 이하. 점수는 후보 안에서 매긴다
  const cands = useMemo(() => {
    if (!meta || !afford) return [];
    return inp.mode === 'price' ? matchRange(filtered, inp.pmin, inp.pmax) : matchUnits(filtered, afford, meta.costs);
  }, [meta, afford, filtered, inp.mode, inp.pmin, inp.pmax]);
  const bal = meta ? balanceOf(meta.score, inp.bal) : 0.5;
  const smode = inp.smode;
  const scored = useMemo(
    () =>
      meta && set
        ? withScores(cands, scoreUnits(cands.map((m) => m.u), meta.score, set, year, { bal, mode: smode, bt }))
        : cands,
    [cands, meta, set, year, bal, smode, bt],
  );
  const matches = useMemo(() => sortMatches(scored, inp.sort), [scored, inp.sort]);
  const pending = [
    ...areaGus.filter((c) => !files[c] && !errs[c]),
    ...lineSel.filter((x) => !lfiles[x.id] && !lerrs[x.id]).map((x) => 'line:' + x.id),
  ];
  const failed = [...areaGus.filter((c) => errs[c]), ...lineSel.filter((x) => lerrs[x.id]).map((x) => 'line:' + x.id)];

  if (metaErr) {
    return (
      <header className="band top">
        <div className="wrap">
          <h1>서울 아파트 예산 맞춤</h1>
          <p className="sub">자료를 불러오지 못했습니다. 새로고침해 보세요. ({metaErr})</p>
        </div>
      </header>
    );
  }
  if (!meta || !afford || !set) {
    return (
      <header className="band top">
        <div className="wrap">
          <h1>서울 아파트 예산 맞춤</h1>
          <p className="sub">실거래 자료를 불러오는 중…</p>
        </div>
      </header>
    );
  }

  let page;
  if (route.name === 'list') {
    page = (
      <ListPage
        meta={meta}
        inp={inp}
        update={update}
        afford={afford}
        filtered={filtered}
        matches={matches}
        shown={shown}
        more={() => setShown((s) => s + PAGE)}
        pending={pending}
        set={set}
        bt={bt}
        lines={byLine ? { sel: lineSel, files: lineFiles, near: near ?? new Map(), radius } : null}
        openSt={openSt}
        toggleSt={(k) =>
          setOpenSt((o) => {
            const n = new Set(o);
            if (n.has(k)) n.delete(k);
            else n.add(k);
            return n;
          })
        }
      />
    );
  } else if (route.name === 'apt') {
    const f = files[route.gu];
    const unit = f ? (unitsOf(f).find((u) => u.id === route.id && u.g === route.g) ?? null) : undefined;
    const mi = unit ? matches.findIndex((m) => m.u === unit) : -1;
    page = (
      <DetailPage
        key={`${route.gu}|${route.id}|${route.g}`}
        meta={meta}
        gu={route.gu}
        id={route.id}
        g={route.g}
        unit={unit}
        listErr={errs[route.gu]}
        inp={inp}
        match={mi >= 0 ? matches[mi] : null}
        rank={mi >= 0 ? 1 + matches.filter((m) => m.score != null && m.score > (matches[mi].score ?? -1)).length : 0}
        total={matches.length}
        matches={matches}
        lineSel={byLine ? { ids: lineSel.map((x) => x.id), radius } : null}
        budget={afford.budget}
        set={set}
        bt={bt}
      />
    );
  } else {
    page = (
      <Home
        meta={meta}
        inp={inp}
        update={update}
        sample={sample}
        afford={afford}
        gift={gift}
        cashAll={cashAll}
        units={filtered}
        all={selUnits}
        matches={matches}
        pending={pending}
        failed={failed}
        nLines={lineSel.length}
      />
    );
  }

  return (
    <>
      {page}
      <Footer meta={meta} />
    </>
  );
}
