import { describe, expect, it } from 'vitest';
import {
  area,
  compareOptions,
  daysBetween,
  eok,
  groupPyeong,
  groupRange,
  monthsBetween,
  pct,
  pyeongOf,
  qLabel,
  unitFlags,
  unitPyeong,
  won,
  ymLabel,
} from './format';
import { aptHash, decodeId, encodeId, parseHash } from './route';
import { niceRange } from './scale';
import { sanitize } from './storage';

describe('금액 표기', () => {
  it.each([
    [125000, '12억 5,000만원'],
    [120000, '12억원'],
    [9500, '9,500만원'],
    [0, '0원'],
    [-2500, '−2,500만원'],
  ])('won(%i) = %s', (v, s) => expect(won(v)).toBe(s));
  it('값이 없으면 대시', () => expect(won(null)).toBe('—'));
  it.each([
    [98000, '9.8억'],
    [98500, '9.85억'],
    [120000, '12억'],
    [9500, '9,500만'],
  ])('eok(%i) = %s', (v, s) => expect(eok(v)).toBe(s));
});

describe('비율·기간 표기', () => {
  it('부호와 자릿수', () => {
    expect(pct(0.0321)).toBe('+3.2%');
    expect(pct(-0.12)).toBe('−12.0%');
    expect(pct(0)).toBe('0.0%');
    expect(pct(0.0004)).toBe('0.0%');
    expect(pct(0.6812, 0, false)).toBe('68%');
    expect(pct(null)).toBe('—');
  });
  it('분기 번호', () => {
    expect(qLabel(8107)).toBe('2026년 4분기');
    expect(qLabel(8064)).toBe('2016년 1분기');
  });
  it('면적 범위', () => {
    expect(area(84.93, 84.93)).toBe('84.93㎡');
    expect(area(59.9, 84.97)).toBe('59.9~84.97㎡');
  });
});

describe('해시 라우팅', () => {
  it('단지 주소를 만들고 다시 읽는다', () => {
    const h = aptHash('11710', '11710-262', '135');
    expect(h).toBe('apt-11710-11710-262-135');
    expect(parseHash('#' + h)).toEqual({ name: 'apt', gu: '11710', id: '11710-262', g: '135' });
  });
  it('영문·숫자가 아닌 ID도 왕복한다', () => {
    const id = '11290|청량리동|123|샹그레빌';
    const enc = encodeId(id);
    expect(enc).toMatch(/^x[0-9a-f]+$/);
    expect(decodeId(enc)).toBe(id);
    expect(parseHash('#' + aptHash('11290', id, '84'))).toEqual({ name: 'apt', gu: '11290', id, g: '84' });
  });
  it('목록과 시작 화면', () => {
    expect(parseHash('#list')).toEqual({ name: 'list' });
    expect(parseHash('')).toEqual({ name: 'home' });
    expect(parseHash('#')).toEqual({ name: 'home' });
    expect(parseHash('#apt-xyz')).toEqual({ name: 'home' });
    expect(parseHash('#apt-11110-xzz-84')).toEqual({ name: 'home' });
  });
});

describe('축 눈금', () => {
  it('보기 좋은 간격', () => {
    const r = niceRange(65000, 157500, 4);
    expect(r.step).toBe(25000);
    expect(r.lo).toBe(50000);
    expect(r.hi).toBe(175000);
    expect(r.ticks).toEqual([50000, 75000, 100000, 125000, 150000, 175000]);
  });
  it('값이 하나여도 범위를 만든다', () => {
    const r = niceRange(50000, 50000, 4);
    expect(r.lo).toBeLessThan(50000);
    expect(r.hi).toBeGreaterThan(50000);
  });
});

describe('저장된 입력값 검사', () => {
  it('이상한 값은 버린다', () => {
    expect(sanitize(null)).toBeNull();
    const s = sanitize({ gus: ['11110', 'bad', 3, '11110'], cash: -5, loan: 1.6, sort: 'evil', hideLow: 'yes', yearFrom: 1990 })!;
    expect(s.gus).toEqual(['11110']);
    expect(s.cash).toBe(0);
    expect(s.loan).toBe(2);
    expect(s.sort).toBe('score');
    expect(s.hideLow).toBe(false);
    expect(s.yearFrom).toBe(1990);
    expect(s.yearTo).toBeNull();
    expect(s.mode).toBe('budget');
    expect(s.pmin).toBeNull();
    expect(s.crit).toEqual({});
  });
  it('가격대와 내 기준 설정', () => {
    const s = sanitize({
      mode: 'price',
      pmin: 60000,
      pmax: -1,
      crit: { chg: { w: 3, dir: 'low', p: 2 }, age: { w: 7, dir: 'up' }, 'bad key': { w: 1 }, n: 'x' },
    })!;
    expect(s.mode).toBe('price');
    expect(s.pmin).toBe(60000);
    expect(s.pmax).toBeNull();
    expect(s.crit).toEqual({ chg: { w: 3, dir: 'low', p: 2 }, age: { w: 3 } });
  });
  it('대출 입력: 없으면 직접 입력·기본 금리, 이상한 값은 버린다', () => {
    const d = sanitize({})!;
    expect(d.lmode).toBe('direct');
    expect(d.rate).toBeNull();
    expect(d.rtype).toBe('variable');
    expect(d.years).toBe(30);
    expect(d.first).toBe(false);
    const s = sanitize({ lmode: 'income', income: 8000.4, debt: -3, rate: 4.987, rtype: 'evil', years: 0, first: 'yes' })!;
    expect(s.lmode).toBe('income');
    expect(s.income).toBe(8000);
    expect(s.debt).toBe(0);
    expect(s.rate).toBe(4.99);
    expect(s.rtype).toBe('variable');
    expect(s.years).toBe(30);
    expect(s.first).toBe(false);
    expect(sanitize({ rate: 31 })!.rate).toBeNull();
    expect(sanitize({ rtype: 'periodic', first: true })!.rtype).toBe('periodic');
  });
});

describe('비교 단지 목록', () => {
  const groups = new Map([['84', '84형']]);
  const u = (id: string, nm: string, dong: string, b: number | null) => ({ id, g: '84', nm, dong, b });
  it('이름이 같으면 동을, 동도 같으면 준공연도를 붙인다', () => {
    const opts = compareOptions(
      [u('a', '아남', '보문동6가', 1994), u('b', '아남', '하월곡동', 1996), u('c', '극동', '석관동', 1990),
        u('d', '뉴캐슬', '대조동', 2013), u('e', '뉴캐슬', '대조동', 2014)],
      groups,
    );
    expect(opts.map((o) => o.label)).toEqual([
      '극동 · 84형',
      '뉴캐슬 · 84형 · 대조동 · 2013년 준공',
      '뉴캐슬 · 84형 · 대조동 · 2014년 준공',
      '아남 · 84형 · 보문동6가',
      '아남 · 84형 · 하월곡동',
    ]);
    expect(opts[0].key).toBe('c|84');
  });
});

describe('평형 어림 (전용률 75%)', () => {
  const basis = { supply_ratio: 0.75, m2_per_pyeong: 3.3058 };
  const g = (key: string, min: number, max: number) => ({ key, label: `${key}형`, min, max });
  it('흔히 부르는 평형과 맞는다', () => {
    expect(groupPyeong(g('59', 55, 65), basis)).toBe('24평형');
    expect(groupPyeong(g('84', 80, 90), basis)).toBe('34평형');
    expect(groupPyeong(g('74', 65, 80), basis)).toBe('30평형');
    expect(groupPyeong(g('49', 45, 55), basis)).toBe('20평형');
  });
  it('양 끝 그룹은 이하·이상', () => {
    expect(groupPyeong(g('40', 0, 45), basis)).toBe('18평형 이하');
    expect(groupPyeong(g('150', 150, 10000), basis)).toBe('60평형 이상');
  });
  it('기준이 없으면 원래 이름, 단위 범위는 a~b평형', () => {
    expect(groupPyeong(g('59', 55, 65), undefined)).toBe('59형');
    expect(unitPyeong(59.9, 59.99, basis)).toBe('24평형');
    expect(unitPyeong(59, 64, basis)).toBe('24~26평형');
    expect(unitPyeong(84.9, 84.9, null)).toBe('');
    expect(pyeongOf(84, basis)).toBeCloseTo(33.88, 2);
    expect(groupRange(g('40', 0, 45))).toBe('~45㎡');
    expect(groupRange(g('150', 150, 10000))).toBe('150㎡~');
    expect(groupRange(g('59', 55, 65))).toBe('55~65㎡');
  });
});


describe('지금 기준 가격 표기 (v0.8)', () => {
  it('기준 달과 날짜 차이', () => {
    expect(ymLabel('2026-11')).toBe('2026년 11월');
    expect(daysBetween('2026-11-14', '2026-12-14')).toBe(30);
    expect(daysBetween('2025-12-14', '2026-12-14')).toBe(365);
    expect(monthsBetween('2026-05-20', '2026-12-14')).toBe(6);
    expect(monthsBetween('2026-05-14', '2026-12-14')).toBe(7);
  });
  it('배지: 표본 적음, 마지막 거래가 오래됨', () => {
    expect(unitFlags({ lo: false, st: false, ld: '2026-11-01' }, '2026-12-14')).toEqual([]);
    expect(unitFlags({ lo: true, st: true, ld: '2026-03-02' }, '2026-12-14')).toEqual(['표본 적음', '마지막 거래 9개월 전']);
    expect(unitFlags({ lo: false, ld: '2026-03-02' }, '2026-12-14')).toEqual([]);
  });
});
