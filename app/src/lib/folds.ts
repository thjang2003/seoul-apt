// 단지 상세의 접은 항목 (v0.27~, 2026-12-17 사용자 요청 "각 소제목 옆에 버튼을 만들어서 내용 숨기고 표시하고가 가능하게").
// 접은 항목의 이름(id)을 이 기기에 저장해 다른 단지를 열어도 그대로 둔다. 저장소를 쓸 수 없으면 이번 방문에서만 기억한다.
import { useSyncExternalStore } from 'react';

export const FOLD_KEY = 'seoul-apt-fold:v1';

function load(): Set<string> {
  try {
    const s = localStorage.getItem(FOLD_KEY);
    const a: unknown = s ? JSON.parse(s) : [];
    return new Set(Array.isArray(a) ? a.filter((x): x is string => typeof x === 'string') : []);
  } catch {
    return new Set();
  }
}

let shut: Set<string> = load();
const subs = new Set<() => void>();
/** 지금 화면에 있는 항목 (모두 접기·펼치기가 다루는 것) */
const mounted = new Map<string, number>();

function save() {
  try {
    localStorage.setItem(FOLD_KEY, JSON.stringify([...shut].sort()));
  } catch {
    // 저장소를 쓸 수 없으면 이번 방문에서만 기억한다
  }
}
function emit() {
  for (const f of subs) f();
}
function subscribe(f: () => void) {
  subs.add(f);
  return () => {
    subs.delete(f);
  };
}

export const isOpen = (id: string) => !shut.has(id);

export function setOpen(id: string, open: boolean) {
  if (open === !shut.has(id)) return;
  if (open) shut.delete(id);
  else shut.add(id);
  save();
  emit();
}

/** 화면에 있는 항목을 모두 접거나 편다 */
export function setAllOpen(open: boolean) {
  for (const id of mounted.keys()) {
    if (open) shut.delete(id);
    else shut.add(id);
  }
  save();
  emit();
}

/** 항목이 화면에 나타남 (되돌리는 함수를 준다) */
export function mount(id: string): () => void {
  mounted.set(id, (mounted.get(id) ?? 0) + 1);
  emit();
  return () => {
    const n = (mounted.get(id) ?? 1) - 1;
    if (n > 0) mounted.set(id, n);
    else mounted.delete(id);
    emit();
  };
}

/** 화면의 항목 중 펼친 것이 있나 (항목이 없으면 null) */
export function anyOpen(): boolean | null {
  if (!mounted.size) return null;
  for (const id of mounted.keys()) if (!shut.has(id)) return true;
  return false;
}

export const useFoldOpen = (id: string): boolean => useSyncExternalStore(subscribe, () => !shut.has(id));
export const useAnyOpen = (): boolean | null => useSyncExternalStore(subscribe, anyOpen);

/** 시험용: 저장소에서 다시 읽고 화면 항목을 비운다 */
export function resetFoldsForTest() {
  shut = load();
  mounted.clear();
  emit();
}
