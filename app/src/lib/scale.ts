// 축 눈금 계산: 1, 2, 2.5, 5 × 10^k 간격으로 보기 좋은 값을 고른다.

export function niceStep(span: number, count: number): number {
  const raw = Math.abs(span) / Math.max(1, count);
  if (!(raw > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(raw));
  const f = raw / p;
  const m = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10;
  return m * p;
}

/** min~max를 덮는 눈금 범위와 눈금 값 */
export function niceRange(min: number, max: number, count: number) {
  let a = min;
  let b = max;
  if (a === b) {
    a = a * 0.9;
    b = b * 1.1 || 1;
  }
  const step = niceStep(b - a, count);
  const lo = Math.floor(a / step) * step;
  const hi = Math.ceil(b / step) * step;
  const ticks: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return { lo, hi, step, ticks };
}
