// 입력값을 브라우저에 기억한다. 저장소를 못 쓰는 환경(일부 미리보기 창)에서는 조용히 넘어간다.
import type { Filters, Mode, SortKey } from './recommend';
import type { SavedSettings, ScoreMode } from './score';
import type { DonorKey, RateType } from './types';

/** 대출 금액: 직접 입력(direct) / 연소득으로 계산(income) */
export type LoanMode = 'direct' | 'income';

/** 지역을 구로 고를지(gu), 지하철 노선으로 고를지(line) (v0.17~) */
export type Where = 'gu' | 'line';

/** 노선으로 찾을 때 목록 보기: 역 순서(station) / 한 줄로 정렬(flat) */
export type LineView = 'station' | 'flat';

/** 결과 보기: 목록(list) / 지도(map) (v0.22~) */
export type ResultView = 'list' | 'map';

export interface Inputs extends Filters {
  /** 찾기 방식: 가격대로 찾기 / 내 조건으로 찾기 */
  mode: Mode;
  /** 지역을 고르는 방법 (v0.17~) */
  where: Where;
  gus: string[];
  /** 고른 지하철 노선 id (meta.lines.items, v0.17~) */
  lines: string[];
  /** 노선 역에서 직선거리(m). meta.lines.radius.options에 없으면 기본값을 쓴다 */
  radius: number;
  /** 노선으로 찾을 때 목록 보기 */
  lview: LineView;
  /** 결과를 목록으로 볼지 지도로 볼지 (v0.22~) */
  rview: ResultView;
  /** 보유 현금(만원) */
  cash: number;
  /** 대출 가능 금액(만원, 직접 입력) */
  loan: number;
  /** 대출 금액을 직접 넣을지, 연소득으로 계산할지 */
  lmode: LoanMode;
  /** 연소득(만원) */
  income: number;
  /** 기존 대출의 연간 원리금 상환액(만원) */
  debt: number;
  /** 금리(연 %). null이면 meta.loan의 기본 금리 */
  rate: number | null;
  /** 금리 유형 (스트레스 금리 반영 비율) */
  rtype: RateType;
  /** 만기(년). 계산할 때 설정의 최장 만기를 넘지 않게 줄인다 */
  years: number;
  /** 생애최초 주택 구입 */
  first: boolean;
  /** 증여받을 돈(만원, 보유 현금과 별도, v0.19~) */
  gift: number;
  /** 증여하는 분 */
  donor: DonorKey;
  /** 혼인·출산 증여재산공제를 받을 수 있음 (부모·조부모 증여만) */
  gmar: boolean;
  /** 10년 안에 같은 분에게 이미 받은 증여(만원) */
  gprior: number;
  /** 가격대(만원). 비우면 제한 없음 */
  pmin: number | null;
  pmax: number | null;
  sort: SortKey;
  /** 내 기준 점수: 사용자가 바꾼 기준만 (나머지는 meta.score 기본값) */
  crit: SavedSettings;
  /** 가격 판단 비중 (null이면 meta.score.balance 기본값, v0.15~) */
  bal: number | null;
  /** 점수 매기는 방법: 후보 안 순위 / 과거 검증 반영 (v0.15~) */
  smode: ScoreMode;
}

/** 처음 열었을 때 보여 주는 예시 입력값 (화면에 "예시"라고 표시한다) */
export const SAMPLE: Inputs = {
  mode: 'budget',
  where: 'gu',
  gus: ['11290', '11350', '11440'],
  lines: [],
  radius: 800,
  lview: 'station',
  rview: 'list',
  cash: 30000,
  loan: 40000,
  lmode: 'direct',
  income: 0,
  debt: 0,
  rate: null,
  rtype: 'variable',
  years: 30,
  first: false,
  gift: 0,
  donor: 'parent',
  gmar: false,
  gprior: 0,
  pmin: 60000,
  pmax: 90000,
  groups: [],
  yearFrom: null,
  yearTo: null,
  hhMin: null,
  hhMax: null,
  hhUnknown: false,
  hideSolo: false,
  soloAll: false,
  sort: 'score',
  hideLow: false,
  crit: {},
  bal: null,
  smode: 'rank',
};

const KEY = 'seoul-apt-budget:v2';
const OLD_KEYS = ['seoul-apt-budget:v1'];
const SORTS: SortKey[] = ['score', 'fit', 'vr', 'c5', 'c10', 'n', 'jr', 'hh'];
const RTYPES: RateType[] = ['variable', 'mixed', 'periodic'];
const DONORS: DonorKey[] = ['parent', 'grand', 'spouse', 'relative', 'none'];

/** 금리(연 %)는 0~30, 소수 둘째 자리까지 */
const rateOf = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= 30 ? Math.round(v * 100) / 100 : null;

const int = (v: unknown, max: number): number | null =>
  typeof v === 'number' && Number.isFinite(v) && v >= 0 ? Math.min(Math.round(v), max) : null;

const strs = (v: unknown, re: RegExp): string[] =>
  Array.isArray(v) ? [...new Set(v.filter((x): x is string => typeof x === 'string' && re.test(x)))] : [];

/** 기준 설정은 모양만 검사한다 (기준 이름·기간이 맞는지는 meta.score를 받은 뒤 settingsFor에서) */
function crit(v: unknown): SavedSettings {
  if (!v || typeof v !== 'object' || Array.isArray(v)) return {};
  const out: SavedSettings = {};
  for (const [k, raw] of Object.entries(v as Record<string, unknown>)) {
    if (!/^[a-z0-9_]{1,12}$/.test(k) || !raw || typeof raw !== 'object') continue;
    const r = raw as Record<string, unknown>;
    const s: SavedSettings[string] = {};
    const w = int(r.w, 3);
    if (w != null) s.w = w;
    if (r.dir === 'high' || r.dir === 'low') s.dir = r.dir;
    const p = int(r.p, 99);
    if (p != null) s.p = p;
    out[k] = s;
  }
  return out;
}

/** 저장된 값을 검사해 쓸 수 있는 값만 남긴다 */
export function sanitize(raw: unknown): Inputs | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  return {
    mode: r.mode === 'price' ? 'price' : 'budget',
    where: r.where === 'line' ? 'line' : 'gu',
    gus: strs(r.gus, /^\d{5}$/),
    // 노선 id가 meta에 있는지는 meta를 받은 뒤 고른 노선을 셀 때 본다
    lines: strs(r.lines, /^[0-9a-z]{1,6}$/),
    radius: int(r.radius, 5000) || 800,
    lview: r.lview === 'flat' ? 'flat' : 'station',
    rview: r.rview === 'map' ? 'map' : 'list',
    cash: int(r.cash, 99_999_999) ?? 0,
    loan: int(r.loan, 99_999_999) ?? 0,
    lmode: r.lmode === 'income' ? 'income' : 'direct',
    income: int(r.income, 99_999_999) ?? 0,
    debt: int(r.debt, 99_999_999) ?? 0,
    rate: rateOf(r.rate),
    rtype: RTYPES.includes(r.rtype as RateType) ? (r.rtype as RateType) : 'variable',
    // 비운 칸(0)이나 없는 값은 최장 만기(30년)로 본다 (계산도 0이면 최장 만기를 쓴다)
    years: int(r.years, 50) || 30,
    first: r.first === true,
    gift: int(r.gift, 99_999_999) ?? 0,
    donor: DONORS.includes(r.donor as DonorKey) ? (r.donor as DonorKey) : 'parent',
    gmar: r.gmar === true,
    gprior: int(r.gprior, 99_999_999) ?? 0,
    pmin: int(r.pmin, 99_999_999),
    pmax: int(r.pmax, 99_999_999),
    groups: strs(r.groups, /^[0-9A-Za-z]{1,8}$/),
    yearFrom: int(r.yearFrom, 9999),
    yearTo: int(r.yearTo, 9999),
    hhMin: int(r.hhMin, 99_999),
    hhMax: int(r.hhMax, 99_999),
    hhUnknown: r.hhUnknown === true,
    hideSolo: r.hideSolo === true,
    soloAll: r.soloAll === true,
    sort: SORTS.includes(r.sort as SortKey) ? (r.sort as SortKey) : 'score',
    hideLow: r.hideLow === true,
    crit: crit(r.crit),
    // 비중은 0~1 사이 값만 받고, 설정의 선택지인지는 meta.score를 받은 뒤 balanceOf에서 본다
    bal: typeof r.bal === 'number' && Number.isFinite(r.bal) && r.bal > 0 && r.bal < 1 ? r.bal : null,
    smode: r.smode === 'evidence' ? 'evidence' : 'rank',
  };
}

/** v1(가격대·점수 이전)에 저장한 값은 지역·금액·필터만 가져오고 정렬은 새 기본값(내 기준 점수)으로 */
function migrate(raw: unknown): Inputs | null {
  const v = sanitize(raw);
  return v && { ...v, sort: 'score', pmin: SAMPLE.pmin, pmax: SAMPLE.pmax };
}

export function loadInputs(): Inputs | null {
  try {
    const s = localStorage.getItem(KEY);
    if (s) return sanitize(JSON.parse(s));
    for (const k of OLD_KEYS) {
      const o = localStorage.getItem(k);
      if (o) return migrate(JSON.parse(o));
    }
    return null;
  } catch {
    return null;
  }
}

export function saveInputs(i: Inputs): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(i));
  } catch {
    // 저장소를 쓸 수 없으면 이번 방문에서만 기억한다
  }
}
