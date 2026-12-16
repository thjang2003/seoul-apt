// 차트 선을 부드럽게 잇는 단조 3차 곡선 (Steffen 1990, d3 curveMonotoneX와 같은 방식).
// 점과 점 사이에서 곡선이 두 점의 값 밖으로 나가지 않아, 없던 고점·저점을 만들지 않는다.

const sign = (v: number) => (v < 0 ? -1 : 1);

/** 점마다 접선 기울기. xs는 커지는 순서여야 한다. */
export function tangents(xs: number[], ys: number[]): number[] {
  const n = xs.length;
  if (n < 2) return n ? [0] : [];
  const h: number[] = [];
  const s: number[] = [];
  for (let i = 0; i < n - 1; i++) {
    h.push(xs[i + 1] - xs[i]);
    s.push(h[i] ? (ys[i + 1] - ys[i]) / h[i] : 0);
  }
  if (n === 2) return [s[0], s[0]];
  const m = new Array<number>(n).fill(0);
  for (let i = 1; i < n - 1; i++) {
    const p = (s[i - 1] * h[i] + s[i] * h[i - 1]) / (h[i - 1] + h[i]);
    m[i] = (sign(s[i - 1]) + sign(s[i])) * Math.min(Math.abs(s[i - 1]), Math.abs(s[i]), 0.5 * Math.abs(p)) || 0;
  }
  // 양 끝은 한쪽 기울기 (d3와 같음)
  m[0] = (3 * s[0] - m[1]) / 2;
  m[n - 1] = (3 * s[n - 2] - m[n - 2]) / 2;
  return m;
}

/** 점 i에서 i+1까지의 3차 베지어 명령("C …")들. 길이는 점 수 − 1. */
export function curveSegs(xs: number[], ys: number[]): string[] {
  const m = tangents(xs, ys);
  const f = (v: number) => (Math.round(v * 10) / 10).toString();
  const out: string[] = [];
  for (let i = 0; i < xs.length - 1; i++) {
    const d = (xs[i + 1] - xs[i]) / 3;
    out.push(
      `C${f(xs[i] + d)},${f(ys[i] + d * m[i])} ${f(xs[i + 1] - d)},${f(ys[i + 1] - d * m[i + 1])} ${f(xs[i + 1])},${f(ys[i + 1])}`,
    );
  }
  return out;
}

/**
 * 이어진 기간(k가 1씩 늘어남)은 진한 선, 자료가 없던 기간을 건너는 구간은 옅은 선으로 나눈다.
 * 두 경로는 같은 곡선 조각으로 만들어 이음매 없이 이어진다.
 */
export function splitPaths(ks: number[], xs: number[], ys: number[]): { solid: string; bridge: string } {
  const cs = curveSegs(xs, ys);
  const f = (v: number) => (Math.round(v * 10) / 10).toString();
  let solid = '';
  let bridge = '';
  let open = false;
  for (let i = 0; i < cs.length; i++) {
    const start = `M${f(xs[i])},${f(ys[i])}`;
    if (ks[i + 1] === ks[i] + 1) {
      solid += (open ? '' : start) + cs[i];
      open = true;
    } else {
      bridge += start + cs[i];
      open = false;
    }
  }
  return { solid, bridge };
}
