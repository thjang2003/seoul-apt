import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { anyOpen, FOLD_KEY, isOpen, mount, resetFoldsForTest, setAllOpen, setOpen } from './folds';

/** 시험용 저장소 (vitest 환경은 node라 localStorage가 없다) */
function fakeStorage(init: Record<string, string> = {}) {
  const m = new Map(Object.entries(init));
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    m,
  };
}

describe('접은 항목 기억 (folds)', () => {
  let st: ReturnType<typeof fakeStorage>;
  beforeEach(() => {
    st = fakeStorage();
    vi.stubGlobal('localStorage', st);
    resetFoldsForTest();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('처음에는 모두 펼쳐져 있고, 접으면 저장소에 남는다', () => {
    expect(isOpen('trades')).toBe(true);
    setOpen('trades', false);
    expect(isOpen('trades')).toBe(false);
    expect(JSON.parse(st.m.get(FOLD_KEY)!)).toEqual(['trades']);
    setOpen('trades', true);
    expect(isOpen('trades')).toBe(true);
    expect(JSON.parse(st.m.get(FOLD_KEY)!)).toEqual([]);
  });

  it('다시 열어도(다른 단지) 접은 항목을 기억한다', () => {
    setOpen('value', false);
    setOpen('market', false);
    resetFoldsForTest();
    expect(isOpen('value')).toBe(false);
    expect(isOpen('market')).toBe(false);
    expect(isOpen('trend')).toBe(true);
  });

  it('모두 접기·펼치기는 화면에 있는 항목만 바꾼다', () => {
    expect(anyOpen()).toBeNull();
    const ua = mount('a');
    const ub = mount('b');
    expect(anyOpen()).toBe(true);
    setAllOpen(false);
    expect(isOpen('a') || isOpen('b')).toBe(false);
    expect(isOpen('c')).toBe(true);
    expect(anyOpen()).toBe(false);
    setOpen('b', true);
    expect(anyOpen()).toBe(true);
    setAllOpen(true);
    expect(isOpen('a') && isOpen('b')).toBe(true);
    ub();
    ua();
    expect(anyOpen()).toBeNull();
  });

  it('같은 항목이 두 번 나타나면 둘 다 사라져야 목록에서 빠진다', () => {
    const u1 = mount('x');
    const u2 = mount('x');
    u1();
    expect(anyOpen()).toBe(true);
    u2();
    expect(anyOpen()).toBeNull();
  });

  it('저장소 값이 깨졌거나 쓸 수 없어도 모두 펼친 채로 동작한다', () => {
    vi.stubGlobal('localStorage', fakeStorage({ [FOLD_KEY]: '{"a":1}' }));
    resetFoldsForTest();
    expect(isOpen('a')).toBe(true);
    vi.stubGlobal('localStorage', fakeStorage({ [FOLD_KEY]: 'not json' }));
    resetFoldsForTest();
    expect(isOpen('a')).toBe(true);
    vi.stubGlobal('localStorage', {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
    });
    resetFoldsForTest();
    expect(isOpen('a')).toBe(true);
    setOpen('a', false);
    expect(isOpen('a')).toBe(false);
  });
});
