// 눈금 사이를 손잡이 두 개로 고르는 범위 (세대수·연식, v0.19). 위에는 고른 지역 단지의 분포 막대를 깔고,
// 고른 범위 안 막대를 진하게 한다(가격 눈금자와 같은 방식). 손잡이는 끌거나 키보드 화살표로 한 칸씩 옮긴다.
// 두 손잡이는 서로 넘지 않고, 양 끝 눈금은 "제한 없음"이다.
import { binCounts, clampPair, rangeOf, stopIndex } from '../lib/stepRange';

interface Props {
  id: string;
  /** 손잡이 이름 앞부분 (예: "연식") */
  name: string;
  stops: number[];
  lo: number | null;
  hi: number | null;
  onChange: (lo: number | null, hi: number | null) => void;
  /** 눈금 값 → 글자 (손잡이 읽어 주기와 눈금 글자) */
  fmt: (v: number, side: 'lo' | 'hi') => string;
  /** 분포 막대에 쓸 값 (고른 지역 단지마다 하나) */
  values: number[];
  /** 눈금 글자를 붙일 번호 (마지막 눈금은 "위 제한 없음" 자리라 글자를 붙이지 않는다) */
  ticks: number[];
}

export function StepRange({ id, name, stops, lo, hi, onChange, fmt, values, ticks }: Props) {
  const n = stops.length - 1;
  const li = stopIndex(stops, lo, 'lo');
  const hiI = stopIndex(stops, hi, 'hi');
  // 저장된 값이 눈금과 달라 두 손잡이가 같은 눈금에 오면 한 칸 벌린다(화면 위치만)
  const [a, b] = li < hiI ? [li, hiI] : li < n ? [li, li + 1] : [n - 1, n];
  const counts = binCounts(stops, values);
  const top = Math.max(1, ...counts);
  const set = (which: 'lo' | 'hi', v: number) => {
    const [x, y] = clampPair(which, v, a, b, n);
    if (x === a && y === b) return;
    const [l, h] = rangeOf(stops, x, y);
    onChange(l, h);
  };
  const pos = (i: number) => `calc(22px + (100% - 44px) * ${i / n})`;
  const val = (i: number, side: 'lo' | 'hi') => (side === 'lo' ? (i <= 0 ? '제한 없음' : fmt(stops[i], 'lo')) : i >= n ? '제한 없음' : fmt(stops[i], 'hi'));
  return (
    <div className="srange">
      <div className="hist" aria-hidden="true">
        {counts.map((c, i) => (
          <i key={i} className={i >= a && i < b ? 'in' : undefined} style={{ height: `${c > 0 ? Math.max(6, (c / top) * 100) : 0}%` }} />
        ))}
      </div>
      <div className="track">
        <span className="fill" style={{ left: pos(a), width: `calc((100% - 44px) * ${(b - a) / n})` }} />
        <input
          id={`${id}-lo`}
          type="range"
          min={0}
          max={n}
          step={1}
          value={a}
          className={a > n / 2 ? 'up' : undefined}
          aria-label={`${name} 최소`}
          aria-valuetext={val(a, 'lo')}
          onChange={(e) => set('lo', Number(e.target.value))}
        />
        <input
          id={`${id}-hi`}
          type="range"
          min={0}
          max={n}
          step={1}
          value={b}
          aria-label={`${name} 최대`}
          aria-valuetext={val(b, 'hi')}
          onChange={(e) => set('hi', Number(e.target.value))}
        />
      </div>
      <div className="ticks" aria-hidden="true">
        {ticks
          .filter((i) => i >= 0 && i < n)
          .map((i) => (
            <span key={i} style={{ left: pos(i) }}>
              {fmt(stops[i], 'lo')}
            </span>
          ))}
      </div>
    </div>
  );
}
