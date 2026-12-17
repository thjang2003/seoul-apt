// 파이프라인(scripts/build_app_data_v1.py)이 만드는 app/public/data/*.json의 형식.
// 금액은 만원, 면적은 ㎡, 비율은 소수(0.05 = 5%). 자세한 설명은 docs/data_schema.md.

export interface BrokerageBracket {
  below: number | null;
  rate: number;
  cap?: number;
}

export interface StampBracket {
  up_to: number | null;
  tax: number;
}

export interface Costs {
  assumption: string;
  checked_at: string;
  acquisition_tax: {
    title: string;
    source: string;
    checked_at: string;
    low_limit: number;
    high_limit: number;
    low_rate: number;
    high_rate: number;
    local_education_ratio: number;
    rural_special_rate: number;
    rural_special_area_over: number;
  };
  brokerage: {
    title: string;
    source: string;
    checked_at: string;
    note: string;
    include_vat: boolean;
    vat_rate: number;
    brackets: BrokerageBracket[];
  };
  registration: {
    title: string;
    note: string;
    stamp_duty: { title: string; source: string; buyer_share: number; brackets: StampBracket[] };
    bond_cost_rate: number;
    fixed_fees: number;
  };
}

/** 금리 유형 (스트레스 금리를 반영하는 비율이 다르다) */
export type RateType = 'variable' | 'mixed' | 'periodic';

/** 대출 한도 추정 기준값 (config/loan.yaml). 금액은 만원, 금리는 연 % */
export interface LoanConfig {
  assumption: string;
  checked_at: string;
  ltv: { title: string; source: string; general: number; first_home: number };
  /** 시가가 up_to 이하인 첫 구간의 한도. up_to가 null이면 그 이상 전체 */
  cap: { title: string; source: string; brackets: { up_to: number | null; cap: number }[] };
  dsr: {
    title: string;
    source: string;
    limit: number;
    max_years: number;
    repayment: string;
    stress: { title: string; source: string; rate: number; types: { key: RateType; label: string; ratio: number }[] };
  };
  rate: { title: string; source: string; basis: string; default: number };
  notes: string[];
}

/** 증여자 구분 (config/gift.yaml donors.items) */
export type DonorKey = 'parent' | 'grand' | 'spouse' | 'relative' | 'none';

/** 증여세 기준값 (config/gift.yaml, v0.19~). 금액은 만원 */
export interface GiftConfig {
  assumption: string;
  checked_at: string;
  donors: {
    title: string;
    source: string;
    /** deduction: 증여재산공제 한도, lineal: 직계존속(혼인·출산 공제 대상), skip: 세대를 건너뛴 증여(할증) */
    items: { key: DonorKey; label: string; deduction: number; lineal?: boolean; skip?: boolean }[];
    minor_lineal: number;
  };
  marriage: { title: string; source: string; amount: number; note: string };
  /** 과세표준이 up_to 이하인 첫 구간: 과세표준 × rate − deduct */
  rates: { title: string; source: string; brackets: { up_to: number | null; rate: number; deduct: number }[] };
  skip_generation: { title: string; source: string; rate: number; note: string };
  filing_credit: { title: string; source: string; rate: number; note: string };
  /** 과세최저한: 과세표준이 이 금액 미만이면 증여세 없음 */
  min_base: number;
  aggregate: { title: string; source: string; note: string };
  notes: string[];
}

export interface PyeongBasis {
  supply_ratio: number;
  m2_per_pyeong: number;
}

export interface AreaGroup {
  key: string;
  label: string;
  min: number;
  max: number;
}

export interface Region {
  code: string;
  name: string;
  units: number;
}

/**
 * 구·서울 비교 지표. ppm은 그 기간 모든 거래의 ㎡당 중위가(수준),
 * c1~c3(누적)·c5·c10(연평균)은 같은 단지끼리 비교한 상승 배수의 중위값으로 계산한 변화.
 */
export interface CompareStats {
  n: number;
  ppm: number | null;
  n5: number;
  ppm5: number | null;
  n10: number;
  ppm10: number | null;
  c1: number | null;
  c2: number | null;
  c3: number | null;
  c5: number | null;
  c10: number | null;
  /** [k, g_k, 비교 단위 수]: 같은 단지 기준 상승 배수 (k년 전 창 → 최근 창). k=0은 1 */
  ix: [number, number | null, number][];
}

export type Dir = 'high' | 'low';

/** 구간 정의: edges는 구간의 아래 경계(null은 −∞), q5는 구 안 5분위 (config/score.yaml buckets, v0.15~) */
export interface BucketSpec {
  edges?: (number | null)[];
  q5?: boolean;
  labels?: string[];
}

/** 내 기준 점수의 기준 하나 (config/score.yaml) */
export interface Criterion {
  key: string;
  name: string;
  /** 묶음: price 가격 판단 / traffic 교통 / school 학군 / complex 단지 (v0.15~) */
  group?: string;
  field?: string;
  periods?: number[];
  period?: number;
  dir: Dir;
  weight: number;
  basis: 'backtest' | 'convention';
  signal: string;
  labels: Record<Dir, string>;
  buckets?: BucketSpec;
  /** 판단 보류(v0.15~): "후보 안 순위"에서 고른 방향 쪽으로 이 값을 넘으면(낮을수록이면 low 미만, 높을수록이면 high 이상)
   *  자료 없음처럼 가운데 점수로 둔다. 조건 대비 가격의 "많이 낮음"처럼 모형이 못 본 이유일 가능성이 큰 값 */
  hold?: { low?: number; high?: number };
}

export interface ScoreGroup {
  key: string;
  name: string;
  desc: string;
}

/** 내 조건 빠른 설정: 교통·학군·단지 기준의 가중치 */
export interface ScorePreset {
  key: string;
  name: string;
  weights: Record<string, number>;
}

export interface ScoreConfig {
  weight_labels: string[];
  missing_percentile: number;
  criteria: Criterion[];
  /** v0.15~: 기준 묶음, 가격 판단 비중(가격 판단 : 내 조건), 내 조건 빠른 설정, 과거 검증 반영 점수의 눈금(±scale → 0·100점) */
  groups?: ScoreGroup[];
  balance?: { options: [number, string][]; default: number };
  presets?: ScorePreset[];
  evidence?: { scale: number };
  /** 과거 검증 반영 점수에서 구 안 5분위로 나누는 기준의 구별 20·40·60·80% 경계 {신호: {구 코드: [4개]}} */
  qcuts?: Record<string, Record<string, (number | null)[]>>;
}

/** 점수 기준 검증 요약 (scripts/backtest_signals_v1.py → backtest.json) */
export interface BacktestStat {
  dates: number;
  rho: number;
  pos: number;
  spread: number;
  spos: number;
  verdict: string;
}

/** 구간별 비교 (scripts/backtest_signals_v6.py → backtest.json buckets). 값은 이듬해 같은 구 가운데 대비 변화(0.01 = 1%p) */
export interface BucketGroupStat {
  uni: (number | null)[];
  upos: number[];
  joint: (number | null)[];
  jpos: number[];
  dates: number[];
}
export interface BucketResult {
  kind: 'q5' | 'edges';
  edges?: (number | null)[];
  labels: string[];
  /** 구간별 단위×시점 수 */
  n: number[];
  /** 단독 비교: 시점 평균, 양(+)인 시점 수, 값이 있는 시점 수 */
  uni: (number | null)[];
  upos: number[];
  udates: number[];
  /** 함께 고려(다른 기준이 같을 때): 시점 평균, 양인 시점 수 (시점 수는 udates와 같다) */
  joint: (number | null)[];
  jpos: number[];
  /** 점수에 쓰는 값: 함께 고려한 값을 시점 사이 흔들림만큼 0 쪽으로 줄인 값 */
  used: (number | null)[];
  /** 정부 계열별 (config/regimes.yaml camps, v0.15. v0.16부터는 byd.gov) */
  byg?: Record<string, BucketGroupStat>;
  /** 나눠 보기별 (v0.16~): {나눠 보기 키(gov 정부 계열 / market 서울 시장 흐름 / kospi 주가 흐름 / base_rate 금리 흐름): {묶음: 값}} */
  byd?: Record<string, Record<string, BucketGroupStat>>;
}

/** 점수 기준 검증 나눠 보기 하나 (v0.16~): 이름, 묶음 이름, 기준 시점(dates)마다 묶음 */
export interface BacktestDim {
  name: string;
  labels: Record<string, string>;
  by_date: (string | null)[];
}

export interface Regimes {
  /** 계열 키 → 이름 (예: 민주 → 민주당 계열 정부) */
  camps: Record<string, string>;
  presidents: { name: string; party: string; camp: string; start: string; end: string | null }[];
  /** 기준 시점(dates)마다 [대통령, 계열] */
  by_date: [string | null, string | null][];
}

export interface Backtest {
  as_of: string;
  dates: string[];
  signals: Record<
    string,
    {
      name: string;
      desc: string;
      h1?: BacktestStat & {
        camps?: Record<string, [number | null, number, number]>;
        /** 나눠 보기별 [ρ 평균, +시점, 시점 수] (v0.16~) */
        dims?: Record<string, Record<string, [number, number, number]>>;
      };
      h2?: BacktestStat;
    }
  >;
  buckets?: Record<string, BucketResult>;
  regimes?: Regimes;
  /** 나눠 보기 정의 (v0.16~) */
  dims?: Record<string, BacktestDim>;
}

export interface Source {
  name: string;
  provider: string;
  id: string;
}

export interface Meta {
  generated_at: string;
  as_of: string;
  data_range: { from: string; to: string };
  windows: { recent: [string, string]; y5: [string, string]; y10: [string, string] };
  /** 과거 비교 창 [k, 시작일, 끝일]: 최근 12개월 창을 k년 앞으로 옮긴 기간 */
  hwin: [number, string, string][];
  history: { max_years: number; short_change_years: number[]; min_years_5: number; min_years_10: number; min_index_units: number };
  score: ScoreConfig;
  last_q: number;
  rules: Record<string, number | boolean>;
  counts: Record<string, number>;
  rent_available: boolean;
  costs: Costs;
  /** 대출 한도 추정 기준값 (v0.6부터, 옛 자료에는 없음) */
  loan?: LoanConfig;
  /** 증여세 기준값 (v0.19부터, 옛 자료에는 없음) */
  gift?: GiftConfig;
  area_groups: AreaGroup[];
  /** 평형(공급면적) 어림 기준: 공급면적 = 전용 ÷ supply_ratio, 1평 = m2_per_pyeong㎡ (v0.7~) */
  area_pyeong?: PyeongBasis;
  regions: Region[];
  seoul: CompareStats;
  gu: Record<string, CompareStats>;
  sources: Source[];
  /** 공동주택 단지 정보: 수집일 범위와 실거래 단지 연결 통계 (자료가 없으면 없음) */
  kapt?: KaptStats;
  /** 단지 위치 지표 (v0.9~) */
  location?: LocationMeta;
  school?: SchoolMeta;
  commute?: CommuteMeta;
  /** 지금 기준 가격(추정) 계산 기준 (v0.8~, config/metrics.yaml now_price) */
  now_price?: NowBasis | null;
  /** 조건 대비 가격 방법·정확도 (v0.15~, config/value.yaml, docs/value.md) */
  value?: ValueMeta;
  /** 서울 시장 흐름과 시장 흐름별 과거 기록 기준 (v0.16~, config/market.yaml) */
  market?: MarketMeta;
  /** 금리·주가 (v0.16~, 한국은행 ECOS 자료를 받았을 때만) */
  macro?: MacroMeta;
  /** 지하철 노선으로 찾기 (v0.17~, data/ref/line_stations.csv와 단지 좌표가 있을 때만) */
  lines?: LinesMeta;
  /** 지도 바탕 자료 (map/base.json이 있을 때만, v0.22~) */
  map?: MapMeta;
  /** 나홀로 아파트 판정 기준 (v0.19~, data/ref/complex_solo.csv가 있을 때만) */
  solo?: SoloMeta;
}

/** 나홀로 아파트 판정 기준과 집계 (config/solo.yaml, scripts/build_solo_v1.py) */
export interface SoloMeta {
  /** 주변 아파트 단지를 찾는 직선 반경(m) */
  radius_m: number;
  /** 이 동 수 이상인 단지를 "주변 아파트 단지"로 센다 */
  multi_dong: number;
  /** 실거래 신고 동 이름을 센 기간의 시작일 */
  trade_since?: string | null;
  /** 상업지역 판정 자료 (없으면 null) */
  zone: { source: string; date: string | null } | null;
  /** 앱 목록 단지 수: 전체, 판정한 단지, 1개 동, 나홀로, 동 수 출처별 */
  counts: { complexes: number; judged: number; one: number; solo: number; by_source: Record<string, number> };
  built_at: string | null;
}

/** 지하철 노선 (meta.lines.items, 설정 순서) */
export interface LineItem {
  id: string;
  name: string;
  /** 노선 색 (노선도 관례, 이름과 함께만 쓴다) */
  color: string;
  /** 싣는 역 수 (서울 안이거나 max_m 안에 단지가 있는 역) */
  ns: number;
  /** 역에서 max_m 안에 든 단지 수 */
  nc: number;
  /** 그 단지가 있는 구 코드 (목록 파일을 받을 구) */
  gus: string[];
}

export interface LinesMeta {
  /** 역에서 직선거리 선택지와 기본값(m) */
  radius: { options: number[]; default: number };
  /** 노선 파일에 실은 단지의 최대 직선거리(m) */
  max_m: number;
  /** 같은 이름 다른 노선 역이 이 거리 안이면 환승역으로 본다(m) */
  transfer_max_m: number;
  items: LineItem[];
  /** 단지가 없어 고를 수 없는 노선 (환승 표시에 이름·색만 쓴다) */
  other?: { id: string; name: string; color: string }[];
  built_at?: string | null;
  source?: string | null;
}

/** 노선 파일의 역 (노선 순서) */
export interface LineStation {
  /** 역 이름 */
  n: string;
  /** 공식 역 번호 (경로 자료에 없으면 null) */
  no: string | null;
  /** 갈아탈 수 있는 노선 id */
  x?: string[];
  /** 이 역부터 새 구간: f 역에서 갈라짐(k 'b') 또는 이어짐(k 'c'), nm 갈래 이름 */
  r?: { f: string; k: 'b' | 'c'; nm?: string };
  /** 순환: 이 역 다음은 lp 역으로 이어진다 */
  lp?: string;
  /** [단지 ID, 직선거리 m]: 이 노선에서 이 역이 가장 가까운 단지 (가까운 순) */
  c: [string, number][];
}

/** lines/{id}.json */
export interface LineFile {
  id: string;
  name: string;
  color: string;
  st: LineStation[];
}

export type Phase = 'up' | 'mid' | 'down';

/** 서울 시장 흐름: 창 k(최근 12개월 창을 k년 앞으로 옮긴 창)의 앞 창 대비 서울 같은 단지 기준 변화로 나눈다 */
export interface MarketMeta {
  max_years: number;
  min_units: number;
  /** 해마다 차이를 ±clip에서 자른다 */
  clip: number;
  /** 상승기 탄력·약세기 방어력을 낼 최소 해 수 */
  min_years: number;
  phase: { strong: number; weak: number; labels: Record<Phase, string> };
  /** [k, 창 시작일, 창 끝일, 서울 같은 단지 기준 변화, 비교 단위 수, 흐름] (k 오름차순 = 최근부터) */
  years: [number, string, string, number | null, number, Phase | null][];
  /** 구별 [k, 같은 단지 기준 변화(단위가 적으면 null), 비교 단위 수] */
  gu: Record<string, [number, number | null, number][]>;
  coverage: { units: number; mu: number; mw: number };
}

/** 금리·주가 계열 키 */
export type MacroKey = 'base_rate' | 'mortgage_rate' | 'ktb3' | 'kospi';

/** 금리·주가: 창 k 평균과 앞 창 대비 변화(코스피는 비율, 금리는 %p) */
export interface MacroMeta {
  source: string | null;
  fetched_at: string | null;
  series: Partial<Record<MacroKey, { name: string; unit: string; table: string; stat: string; item: string; first: string | null; last: string | null; months: number }>>;
  min_months: number;
  /** 나눠 보기 이름·묶음 (config/macro.yaml dims) */
  dims?: Record<string, { name: string; labels: Record<string, string>; step?: number }>;
  years: ({ k: number } & Partial<Record<MacroKey, [number | null, number | null]>>)[];
  /** 기준금리를 올리던 기간 [첫 인상 달, 마지막 인상 달] ("YYYY-MM") */
  hikes: [string, string][];
  /** 기준금리가 바뀐 달과 값 (가격 추이 아래 띠 차트, v0.26~) */
  base_steps?: RateSteps | null;
}

/** 기준금리가 바뀐 달과 값: steps [[첫 달, 값], [바뀐 달, 값], …], last 마지막 달 ("YYYY-MM") */
export interface RateSteps {
  last: string;
  steps: [string, number][];
}

/** 조건 대비 가격: 같은 구 주변 단지(v0.20~ 같은 평형만) 시세를 이 단지 조건으로 고친 예상 가격과 지금 기준 가격 비교 */
/** 조건 대비 가격의 세대수 구간: 비교 단지 최소 세대수 이상 / 미만 / 세대수 정보 없음 (v0.21~) */
export type HhClass = 'big' | 'small' | 'unknown';

export interface ValueMeta {
  bandwidth_m: number;
  same_gu_only: boolean;
  gu_prior: number;
  /** 같은 평형(면적 그룹)끼리만 비교 (v0.20~). 없으면 v0.19까지처럼 모든 평형을 섞고 평형 차이를 보정 */
  same_group?: boolean;
  /** 같은 구·같은 평형 평균을 구 평균 쪽으로 당기는 무게(거래 건수어치, v0.20~) */
  group_prior?: number;
  /** 비교 단지 최소 세대수 (v0.21~, 2026-12-17 사용자 요청). 0이거나 없으면 제한 없음 */
  comp_min_hh?: number;
  /** 비교에 쓸 수 있는 단위(단지 × 평형) 수 (v0.21~) */
  comparable_units?: number;
  /** 세대수를 모르는 단지는 조건 대비 가격을 싣지 않음 (v0.23~, 2026-12-17 사용자 결정 "세대수 모르면 숨기기") */
  hide_unknown_hh?: boolean;
  /** 그래서 싣지 않은 단위(단지 × 평형) 수 (v0.23~) */
  hidden_units?: number;
  weight_cap: number;
  comparables: number;
  /** 표현 경계: very_low 미만 많이 낮음, low 미만 낮은 편, high 이상 높은 편, very_high 이상 많이 높음 */
  label: { low: number; high: number; very_low: number; very_high: number };
  /** 자기 단지를 빼고 맞힌 오차 |지금 ÷ 예상 − 1|의 중위값, [최근 12개월 거래 수 구간, 중위 오차, 단위 수].
   * by_hh(v0.21~): [세대수 구간 이름, 중위 오차, 단위 수, 'big'(최소 세대수 이상) | 'small'(미만) | 'unknown'(정보 없음)].
   * v0.23~: median·by_n·units는 싣는 값만으로 내고, by_hh는 싣지 않는 세대수 정보 없음 단위도 넣는다 */
  accuracy: { median: number; by_n: [string, number, number][]; units: number; by_hh?: [string, number, number, HhClass][] };
  shares: Record<string, number>;
  /** 같은 동네에서 조건 하나만 다를 때 ㎡당 가격 차이 [설명, 배수 − 1] */
  effects: [string, number][];
  units: number;
  dongs: number;
}

/** 지금 기준 가격 계산 기준과 기준 달까지 12개월 같은 단지 기준 가격 변화 */
export interface NowBasis {
  last_trades: number;
  max_gap_months: number;
  index_months: number;
  min_month_n: number;
  target_min_n: number;
  stale_days: number;
  /** 기준 달 "YYYY-MM" */
  target: string;
  ch12: { seoul: number | null; gu: Record<string, number | null> };
}

/** 지금 기준 가격 과거 검증 요약 (scripts/backtest_now_price_v1.py → now_check.json) */
export interface CheckStat {
  mdape: number[];
  bias: number[];
  within5: number[];
  p90: number[];
}
export interface NowCheck {
  generated_at: string;
  as_of: string;
  hold_months: number;
  dates: string[];
  units: number[];
  now: CheckStat;
  med12: CheckStat;
  pooled: { mdape: number; p90: number };
  /** [하한일, 상한일, 단위×시점 수, 오차 중위, 90%]: 가장 최근 거래가 (하한, 상한]일 전인 경우 */
  by_age: [number, number, number, number | null, number | null][];
  /** [쓴 거래 수, 단위×시점 수, 오차 중위, 90%] */
  by_n: [number, number, number | null, number | null][];
}

export interface KaptStats {
  fetched: [string, string] | null;
  complexes: number;
  matched: number;
  methods: Record<string, number>;
  with_households: number;
  /** 전용면적별 세대수가 실거래 면적과 크게 어긋나 싣지 않은 단지 수 */
  area_conflicts?: number;
  recent_complexes?: number;
  recent_with_households?: number;
  recent_trade_share?: number | null;
}

/** 목록 단위 = 단지 × 면적 그룹 */
export interface ListUnit {
  id: string;
  g: string;
  nm: string;
  dong: string;
  b: number | null;
  n: number;
  med: number;
  ppm: number | null;
  c5: number | null;
  c10: number | null;
  dd: number | null;
  jr: number | null;
  /** 1·2·3년 누적 변화 (㎡당 중위가) */
  c1: number | null;
  c2: number | null;
  c3: number | null;
  /** 구 대비 상대 위치: 현재, 직전 5년·10년 평균 */
  rn: number | null;
  r5: number | null;
  r10: number | null;
  /** 전세가율 직전 5년·10년 평균 */
  j5: number | null;
  j10: number | null;
  amin: number;
  amax: number;
  lo: boolean;
  ld: string;
  lp: number;
  /** 세대수 (공동주택 단지 정보, 같은 도로명주소의 임대 포함). 단지 정보와 잇지 못한 단지는 null */
  hh?: number | null;
  /** 지금 기준 가격(추정, 만원): 최근 거래 몇 건을 같은 구 가격 흐름으로 기준 달에 맞춘 값 (v0.8~, 없으면 med를 쓴다) */
  nw?: number | null;
  /** 지금 기준 가격에 쓴 거래 수 */
  nwn?: number | null;
  /** 지금 기준 가격의 기준 면적: 최근 12개월 거래 전용면적의 가운데 값(㎡) */
  na?: number | null;
  /** 가장 최근 거래가 now_price.stale_days보다 오래됨 */
  st?: boolean;
  /** 가까운 지하철역 이름, 그 역까지 직선거리(m), 역과 높이 차(m, 단지 − 역. 양수면 단지가 높다). 단지 좌표가 없으면 null (v0.9~) */
  sn?: string | null;
  sd?: number | null;
  hd?: number | null;
  /** 가장 가까운 공립 초등학교까지 직선거리(m, v0.10~) */
  el?: number | null;
  /** 직선 1km 안 입시·보습·어학 학원·교습소 수 (학원 위치를 받은 뒤, v0.10~) */
  ac?: number | null;
  /** 업무지구 접근성 원값 0~3.5 (v0.10~) */
  cm?: number | null;
  /** 조건 대비 가격: 지금 기준 가격 ÷ 예상 가격 − 1, 예상 가격(만원, 기준 면적) (v0.15~) */
  vr?: number | null;
  ve?: number | null;
  /** 상승기 탄력·약세기 방어력: 서울이 많이 오른 해·약했던 해에 같은 구 가운데보다 더 오른 정도의 평균 (v0.16~) */
  mu?: number | null;
  mw?: number | null;
  /** 동 수 (공동주택 단지 정보, 없으면 실거래 신고의 동 이름으로 어림, v0.19~). 모르면 null */
  dn?: number | null;
  /** 나홀로 판정 비트 (v0.19~): 1 = 1개 동, 2 = 직선 반경 안에 2개 동 이상 아파트 단지 없음, 4 = 상업지역. 판정 못 하면 null */
  so?: number | null;
}

/** 앱 안에서 쓰는 단위: 목록 파일의 구 코드와 이름을 붙인다 */
export interface Unit extends ListUnit {
  gu: string;
  guName: string;
}

export interface ListFile {
  code: string;
  name: string;
  as_of: string;
  units: ListUnit[];
}

/** [k, 중위가, 거래 수, ㎡당 중위가]: 창 k (0 = 최근 12개월, k = k년 전 같은 12개월) */
export type WindowStat = [number, number | null, number, number | null];

/** [k, 전세가율, 짝지은 매매 수, 짝지은 전세 수] */
export type JeonseYear = [number, number | null, number | null, number | null];

/** [계약일, 층, 금액, 전용면적, 유형("중"|"직"|"")] */
export type Trade = [string, number | null, number, number, string];

/** [계약일, 층, 금액, 전용면적, 기준 달로 옮기는 보정 배수]: 지금 기준 가격에 쓴 거래 */
export type NowTrade = [string, number | null, number, number, number];

/** [전용면적(㎡, 내림), 매매 수, 매매 중위, 신규 전세 수, 전세 보증금 중위, 전세가율] */
export type JeonseRow = [number, number, number, number, number, number];

export interface DetailUnit {
  jibun: string | null;
  road: string | null;
  /** 창 k별 중위가 (거래가 있는 창만) */
  w: WindowStat[];
  peak: [number, number] | null;
  now: number | null;
  /** 최근 12개월 신규 전세 거래 수 (이 단지·면적 그룹 전체) */
  jn: number | null;
  /** 같은 전용면적끼리 짝지은 전세가율 표 */
  jt: JeonseRow[];
  /** 창 k별 전세가율 (같은 면적끼리) */
  jy: JeonseYear[];
  q: [number, number, number][];
  y: [number, number, number][];
  tr: Trade[];
  /** 지금 기준 가격에 쓴 거래 (v0.8~) */
  nt?: NowTrade[];
  /** 조건 대비 가격의 주변 비교 단위 [단지, 면적 그룹, 거리 m, ㎡당 지금 기준, 조건 보정 배수, 몫]과 구 평균 몫 (v0.15~) */
  vc?: [string, string, number, number | null, number | null, number | null][];
  vp?: number | null;
  /** 해마다 [k, 이 단위 변화(창 k+1 → 창 k), 같은 구 가운데 대비 차이(±clip에서 자름, 구 값이 없으면 null)] (v0.16~) */
  mh?: [number, number | null, number | null][];
}

/** 공동주택 단지 정보 (국토교통부 공동주택관리정보시스템, 관리사무소가 입력한 값 포함) */
export interface ComplexInfo {
  /** 단지코드, 단지 정보상 이름, 실거래 단지와 이은 방법 (road 도로명주소 / jibun 지번 / bonbun 본번+이름 / name 이름+준공연도) */
  k: string;
  kn: string | null;
  m: 'road' | 'jibun' | 'bonbun' | 'name';
  /** 세대수 (임대 포함), 더한 임대 세대수, 이 단지로 등록된 세대수 */
  hh: number | null;
  hr: number;
  ho: number | null;
  /** 세대수가 0으로 등록돼 호수를 세대수로 쓴 단지 */
  hf?: boolean;
  /** 동수, 최고층, 사용승인일 */
  dc: number | null;
  tf: number | null;
  ud: string | null;
  /** 전용면적별 세대수 [60㎡ 이하, 60~85, 85~135, 135 초과]. 실거래 면적과 크게 어긋나 싣지 않은 단지는 null */
  ab: (number | null)[] | null;
  /** 주차대수 (지상 + 지하) */
  pk: number | null;
  /** 분양형태, 난방방식, 복도유형, 단지분류, 시공사 */
  st: string | null;
  ht: string | null;
  hl: string | null;
  at: string | null;
  bd: string | null;
  /** 지하철 노선·역·도보 시간 구간, 버스정류장 도보 시간 구간 (관리사무소 입력) */
  sl: string | null;
  ss: string | null;
  sw: string | null;
  bw: string | null;
}

export interface DetailFile {
  code: string;
  name: string;
  as_of: string;
  units: Record<string, DetailUnit>;
  /** 단지(apt_id)별 공동주택 단지 정보 (이은 단지만) */
  cx?: Record<string, ComplexInfo>;
  /** 단지(apt_id)별 위치 (좌표가 있는 단지만, v0.9~) */
  lc?: Record<string, LocationInfo>;
  /** 이 구 단지 이름 (조건 대비 가격의 비교 단지 표시, v0.15~) */
  nm?: Record<string, string>;
  /** 단지(apt_id)별 나홀로 판정 근거 (v0.19~, 판정 표가 있을 때만) */
  sl?: Record<string, SoloInfo>;
}

/** 나홀로 판정 근거 (data/ref/complex_solo.csv) */
export interface SoloInfo {
  /** 동 수 (실거래가 동마다 나눈 단지는 묶어 더한 값), 모르면 null */
  dn: number | null;
  /** 동 수 출처: kapt(공동주택 단지 정보) / trade(실거래 신고 동 이름) / blank(동 이름 없이 신고 → 1개 동으로 봄) / group(묶은 단지) */
  ds: string | null;
  /** 묶은 실거래 단지 수 */
  gn: number | null;
  /** 직선 반경 안 다른 단지 수, 그중 동이 multi_dong개 이상인 단지 수 */
  nr: number | null;
  mn: number | null;
  /** 용도지역 (자료가 있을 때만) */
  z: string | null;
  /** 판정 비트 (목록 so와 같음) */
  so: number | null;
}

/** 단지 위치: 필지 중심 좌표, 가까운 역(이름·노선·직선거리 m), 800m 안 역 수, 단지·역 지면 높이와 차이(m, 근사) */
export interface LocationInfo {
  lat: number;
  lon: number;
  sn: string | null;
  sl: string | null;
  sd: number | null;
  n8: number | null;
  g: number | null;
  sg: number | null;
  hd: number | null;
  /** 학군(v0.10~): 가까운 공립 초등학교 이름·직선거리(m)·800m 안 수, 반경 안 학원·교습소 수·건물 수 */
  en?: string | null;
  ed?: number | null;
  e8?: number | null;
  an?: number | null;
  ab?: number | null;
  /** 업무지구까지 시간(v0.10~): {key: [분, 출발역, 도보 분, 환승 수]}, 원값 */
  cw?: Record<string, [number | null, string | null, number | null, number | null]>;
  cr?: number | null;
}

/** meta.school: 학군 지표 출처와 요약 (v0.10~) */
export interface SchoolMeta {
  complexes: number;
  elementary: number;
  elementary_source: string;
  el_m_median: number;
  academy_radius_m: number;
  academy_source: string;
  academies_fetched_at?: string;
  buildings?: number;
  buildings_found?: number;
  academies?: number;
  academies_found?: number;
  ac_n_median?: number;
}

/** meta.commute: 업무지구 접근성 기준과 출처 (v0.10~) */
export interface CommuteMeta {
  source: string;
  search_dt: string;
  stations: number;
  stations_with_times: number;
  destinations: { key: string; name: string; stations: string[]; weight: number }[];
  walk_m_per_min: number;
  first_wait_min: number;
  search_m: number;
  full_min: number;
  zero_min: number;
  median_min: Record<string, number>;
}

/** meta.location: 위치 지표 출처와 요약 */
export interface LocationMeta {
  complexes: number;
  with_coords: number;
  stations: number;
  coords_source: string;
  within_800m_share: number;
  st_m_median: number;
  abs_hd_m_median: number;
  walk_m: number;
  walk_note: string;
  dem_attribution: string;
}

/** 지도 바탕 자료: Overture Maps 배포본(OpenStreetMap 기반)과 받은 날·만든 때·출처 표기, 위치 점 수 (v0.22~) */
export interface MapMeta {
  release: string | string[];
  fetched: [string, string];
  built_at: string;
  attribution: string;
  v: number;
  points: number;
  bytes: { base: number; roads: number | null };
}
