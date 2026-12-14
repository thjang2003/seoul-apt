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

/** 구·서울 비교 지표 (㎡당 중위가와 연평균 상승률) */
export interface CompareStats {
  n: number;
  ppm: number | null;
  n5: number;
  ppm5: number | null;
  n10: number;
  ppm10: number | null;
  c5: number | null;
  c10: number | null;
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
  last_q: number;
  rules: Record<string, number | boolean>;
  counts: Record<string, number>;
  rent_available: boolean;
  costs: Costs;
  area_groups: AreaGroup[];
  regions: Region[];
  seoul: CompareStats;
  gu: Record<string, CompareStats>;
  sources: Source[];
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
  amin: number;
  amax: number;
  lo: boolean;
  ld: string;
  lp: number;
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

/** [중위가, 거래 수, ㎡당 중위가] */
export type PeriodStat = [number | null, number, number | null];

/** [계약일, 층, 금액, 전용면적, 유형("중"|"직"|"")] */
export type Trade = [string, number | null, number, number, string];

/** [전용면적(㎡, 내림), 매매 수, 매매 중위, 신규 전세 수, 전세 보증금 중위, 전세가율] */
export type JeonseRow = [number, number, number, number, number, number];

export interface DetailUnit {
  jibun: string | null;
  road: string | null;
  pr: PeriodStat;
  p5: PeriodStat;
  p10: PeriodStat;
  peak: [number, number] | null;
  now: number | null;
  /** 최근 12개월 신규 전세 거래 수 (이 단지·면적 그룹 전체) */
  jn: number | null;
  /** 같은 전용면적끼리 짝지은 전세가율 표 */
  jt: JeonseRow[];
  q: [number, number, number][];
  y: [number, number, number][];
  tr: Trade[];
}

export interface DetailFile {
  code: string;
  name: string;
  as_of: string;
  units: Record<string, DetailUnit>;
}
