import { describe, expect, it } from 'vitest';
import {
  decode,
  fitBox,
  fromLonLat,
  hitTest,
  kakaoMapUrl,
  lineCrosses,
  lodIndex,
  markersBox,
  markersOf,
  pinchView,
  placeLabels,
  pointIndex,
  prepareBase,
  scaleBar,
  simplify,
  simplifyShape,
  toLonLat,
  toScreen,
  toWorld,
  viewBox,
  zoomAt,
  type BaseMapFile,
  type Hit,
} from './map';
import type { Match } from './recommend';
import type { Unit } from './types';

const pts = (...xy: number[]) => Int32Array.from(xy);

describe('풀기', () => {
  it('첫 점 + 차이를 절댓값으로 되돌린다', () => {
    expect(Array.from(decode([10, 20, 5, 0, 0, -3]))).toEqual([10, 20, 15, 20, 15, 17]);
    expect(decode([]).length).toBe(0);
  });

  it('base.json을 한 번만 풀고 형식 버전이 다르면 오류', () => {
    const f: BaseMapFile = {
      v: 1,
      proj: { lon0: 126.73, lat0: 37.745, kx: 88250, ky: 110574 },
      size: [40000, 40000],
      seoul: [3000, 3000, 37000, 33000],
      cell: 2500,
      adm: { o: [[0, 0, 10, 0]], g: [], n: [] },
      gu: [{ c: '11110', n: '종로구', l: [5, 5], f: [[[0, 0, 10, 0, 0, 10]]] }],
      nb: [],
      water: [[0, 0, 10, 10, [[[0, 0, 10, 0, 0, 10]]]]],
      stream: [[0, 0, 10, 10, [[0, 0, 10, 10]]]],
      green: [],
      road: { m: [], p: [] },
      lines: [{ id: '2', name: '2호선', color: '#00A84D', p: [[0, 0, 100, 0]] }],
      st: [{ n: '시청', m: [['1', 1, 2], ['2', 3, 4]] }],
    };
    const b = prepareBase(f);
    expect(prepareBase(f)).toBe(b);
    expect(Array.from(b.water.buckets[0].shapes[0][0])).toEqual([0, 0, 10, 0, 10, 10]);
    expect(b.stream.kind).toBe('line');
    expect(b.st[0].m[1]).toEqual({ line: '2', x: 3, y: 4 });
    expect(() => prepareBase({ ...f, v: 2 })).toThrow();
  });

  it('단지 점 색인과 경위도 바꾸기', () => {
    const m = pointIndex({ id: ['a', 'b'], xy: [1, 2, 3, 4] });
    expect(m.get('b')).toEqual([3, 4]);
    const p = { lon0: 126.73, lat0: 37.745, kx: 88250, ky: 110574 };
    const [x, y] = fromLonLat(p, 127.0, 37.5);
    const [lon, lat] = toLonLat(p, x, y);
    expect(lon).toBeCloseTo(127.0, 9);
    expect(lat).toBeCloseTo(37.5, 9);
    expect(y).toBeGreaterThan(0);
  });
});

describe('단순화', () => {
  it('곧은 선 위 점은 빼고 꺾인 점은 남긴다', () => {
    const p = pts(0, 0, 50, 1, 100, 0, 100, 100);
    expect(Array.from(simplify(p, 5))).toEqual([0, 0, 100, 0, 100, 100]);
    expect(simplify(p, 0)).toBe(p);
    expect(Array.from(simplify(p, 0.5))).toEqual(Array.from(p));
  });

  it('고리는 처음 점에서 가장 먼 점을 남겨 납작해지지 않는다', () => {
    const ring = pts(0, 0, 50, 0, 100, 0, 100, 50, 100, 100, 50, 100, 0, 100, 0, 50);
    const s = simplify(ring, 5, true);
    expect(Array.from(s)).toEqual([0, 0, 100, 0, 100, 100, 0, 100, 0, 50]);
  });

  it('작아진 고리와 선은 빼고 바깥 고리가 빠지면 면을 버린다', () => {
    const outer = pts(0, 0, 1000, 0, 1000, 1000, 0, 1000);
    const hole = pts(500, 500, 503, 500, 503, 503);
    expect(simplifyShape([outer, hole], 10, true)).toEqual([outer]);
    expect(simplifyShape([pts(0, 0, 4, 0, 4, 4, 0, 4)], 10, true)).toBeNull();
    expect(simplifyShape([pts(0, 0, 3, 0)], 10, false)).toEqual([pts(0, 0, 3, 0)]);
  });

  it('단계: 화면 1px의 0.6배 안쪽인 가장 큰 허용 오차', () => {
    expect(lodIndex(1)).toBe(0);
    expect(lodIndex(10)).toBe(1);
    expect(lodIndex(30)).toBe(2);
    expect(lodIndex(95)).toBe(3);
    expect(lodIndex(500)).toBe(4);
  });
});

describe('보기', () => {
  const v = { cx: 1000, cy: 2000, s: 0.5 };

  it('화면 ↔ 평면', () => {
    expect(toScreen(v, 400, 300, 1000, 2000)).toEqual([200, 150]);
    expect(toScreen(v, 400, 300, 1100, 1900)).toEqual([250, 100]);
    expect(toWorld(v, 400, 300, 250, 100)).toEqual([1100, 1900]);
    expect(viewBox(v, 400, 300)).toEqual([600, 1700, 1400, 2300]);
  });

  it('누른 자리를 그대로 두고 확대·축소하며 배율은 범위 안', () => {
    const z = zoomAt(v, 400, 300, 300, 50, 2, 0.01, 2);
    expect(z.s).toBe(1);
    expect(toWorld(z, 400, 300, 300, 50)).toEqual(toWorld(v, 400, 300, 300, 50));
    expect(zoomAt(v, 400, 300, 0, 0, 100, 0.01, 2).s).toBe(2);
  });

  it('두 손가락: 벌린 만큼 확대하고 가운데를 따라 옮긴다', () => {
    const z = pinchView(v, 400, 300, [100, 100], [200, 100], [100, 120], [300, 120], 0.01, 2);
    expect(z.s).toBe(1);
    // 처음 두 손가락 가운데(150, 100) 아래 땅이 지금 가운데(200, 120)에 온다
    const before = toWorld(v, 400, 300, 150, 100);
    const after = toWorld(z, 400, 300, 200, 120);
    expect(after[0]).toBeCloseTo(before[0], 9);
    expect(after[1]).toBeCloseTo(before[1], 9);
  });

  it('범위 맞추기와 점 하나', () => {
    const f = fitBox([0, 0, 1000, 500], 420, 320, 10, 0.01, 2);
    expect(f).toEqual({ cx: 500, cy: 250, s: 0.4 });
    expect(fitBox([5, 5, 5, 5], 420, 320, 10, 0.01, 2, 2000).s).toBeCloseTo(0.15, 9);
  });

  it('축척 막대', () => {
    expect(scaleBar(0.5)).toEqual({ m: 100, px: 50, label: '100m' });
    expect(scaleBar(0.01).label).toBe('5km');
  });
});

describe('단지 표시', () => {
  const u = (id: string, g: string) => ({ id, g }) as Unit;
  const m = (id: string, g: string) => ({ u: u(id, g), score: null, fit: null, max: null, parts: [] }) as Match;

  it('정렬 순서로 단지마다 묶고 위치 없는 단지는 센다', () => {
    const at = new Map<string, [number, number]>([
      ['a', [10, 20]],
      ['b', [30, 40]],
    ]);
    const { markers, missing } = markersOf([m('b', '84'), m('x', '59'), m('a', '59'), m('b', '59')], at);
    expect(markers.map((k) => [k.id, k.rank, k.ms.length])).toEqual([
      ['b', 1, 2],
      ['a', 2, 1],
    ]);
    expect(missing).toBe(1);
    expect(markersBox(markers)).toEqual([10, 20, 30, 40]);
    expect(markersBox([])).toBeNull();
  });

  it('누른 자리: 우선순위가 높은 것, 같으면 가까운 것', () => {
    const hits: Hit[] = [
      { kind: 'st', key: '시청', sx: 100, sy: 100, r: 4, pri: 1 },
      { kind: 'cx', key: 'a', sx: 108, sy: 100, r: 5, pri: 2 },
      { kind: 'cx', key: 'b', sx: 103, sy: 100, r: 5, pri: 2 },
    ];
    expect(hitTest(hits, 101, 100, 10)?.key).toBe('b');
    expect(hitTest(hits, 300, 300, 10)).toBeNull();
    expect(hitTest(hits.slice(0, 1), 101, 100, 10)?.key).toBe('시청');
  });
});

describe('이름표', () => {
  it('겹치면 다른 쪽으로, 자리가 없으면 싣지 않는다', () => {
    const reqs = [
      { key: 'a', x: 100, y: 100, r: 4, w: 40, h: 14, pri: 2 },
      { key: 'b', x: 102, y: 100, r: 4, w: 40, h: 14, pri: 1 },
    ];
    const out = placeLabels(reqs, [], 400, 300);
    expect(out.map((p) => p.key)).toEqual(['a', 'b']);
    expect(out[0].x).toBe(107);
    expect(out[1].x).toBe(102 - 7 - 40);
    // 화면 밖·막힌 곳
    expect(placeLabels([{ key: 'c', x: 395, y: 5, r: 2, w: 60, h: 14, pri: 1 }], [], 400, 300)).toEqual([]);
    const blocked = placeLabels([{ key: 'd', x: 100, y: 100, r: 4, w: 20, h: 14, pri: 1 }], [[0, 0, 400, 300]], 400, 300);
    expect(blocked).toEqual([]);
  });

  it('우선순위가 높은 이름표가 먼저 자리를 잡는다', () => {
    const reqs = [
      { key: 'low', x: 100, y: 100, r: 0, w: 30, h: 10, pri: 0, center: true },
      { key: 'high', x: 100, y: 100, r: 0, w: 30, h: 10, pri: 5, center: true },
    ];
    expect(placeLabels(reqs, [], 400, 300).map((p) => p.key)).toEqual(['high']);
  });
});

it('카카오맵 주소', () => {
  expect(kakaoMapUrl('래미안,1차', 37.5, 127)).toBe(
    'https://map.kakao.com/link/map/%EB%9E%98%EB%AF%B8%EC%95%88%201%EC%B0%A8,37.500000,127.000000',
  );
});

describe('화면 안을 지나는 선', () => {
  const run = (...xy: number[]) => Int32Array.from(xy);
  it('상자 안을 지나는 선분만 참', () => {
    const box: [number, number, number, number] = [0, 0, 10, 10];
    expect(lineCrosses([run(-5, 5, 15, 5)], box)).toBe(true); // 가로지름 (양 끝은 밖)
    expect(lineCrosses([run(2, 2, 3, 3)], box)).toBe(true); // 안에만 있음
    expect(lineCrosses([run(-5, -5, -1, 20)], box)).toBe(false); // 왼쪽 밖
    expect(lineCrosses([run(-1, 12, 12, -1)], box)).toBe(true); // 대각선으로 모서리를 지남
    expect(lineCrosses([run(-10, 9, 9, 30)], box)).toBe(false); // 상자 범위는 겹치지만 선은 모서리 밖
    expect(lineCrosses([run(-5, 5, -1, 5), run(20, 20, 30, 30)], box)).toBe(false);
    expect(lineCrosses([run(-5, 5, -1, 5, 5, 5)], box)).toBe(true); // 둘째 선분
  });
});

describe('이름표: 자기 점', () => {
  it('다섯째 값이 같은 key인 막힌 곳은 그 이름표만 지나간다', () => {
    const req = { key: 'st|공덕', x: 50, y: 50, r: 4, w: 30, h: 14, pri: 2 };
    // 오른쪽 자리를 같은 역의 다른 노선 점이 막고 있음
    const own: [number, number, number, number, string] = [56, 44, 66, 54, 'st|공덕'];
    expect(placeLabels([req], [own], 200, 200)[0].x).toBe(57);
    // 다른 이름표에는 막힌 곳
    expect(placeLabels([{ ...req, key: 'cx|1' }], [own], 200, 200)[0].x).toBe(50 - 7 - 30);
  });
});
