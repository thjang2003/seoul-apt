// 해시 라우팅. claude.ai 아티팩트는 "#영문·숫자·하이픈" 형태의 해시만 주소에 남기므로
// 화면을 #list, #apt-{구코드}-{단지ID}-{면적그룹}으로 나눈다. 시작 화면은 해시 없음.

export type Route =
  | { name: 'home' }
  | { name: 'list' }
  | { name: 'apt'; gu: string; id: string; g: string };

const SAFE = /^[0-9A-Za-z-]+$/;

/** 단지 ID가 영문·숫자·하이픈이 아니면(예: aptSeq가 없어 조합한 ID) 'x' + UTF-8 16진수로 바꾼다 */
export function encodeId(id: string): string {
  if (SAFE.test(id) && !id.startsWith('x')) return id;
  return 'x' + Array.from(new TextEncoder().encode(id), (b) => b.toString(16).padStart(2, '0')).join('');
}

export function decodeId(s: string): string | null {
  if (!s.startsWith('x')) return s;
  const hex = s.slice(1);
  if (!/^(?:[0-9a-f]{2})+$/.test(hex)) return null;
  const bytes = new Uint8Array(hex.length / 2);
  for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    return null;
  }
}

export const aptHash = (gu: string, id: string, g: string) => `apt-${gu}-${encodeId(id)}-${g}`;

export function parseHash(hash: string): Route {
  const h = hash.replace(/^#/, '');
  if (h === 'list') return { name: 'list' };
  const m = /^apt-(\d{5})-(.+)-([0-9A-Za-z]+)$/.exec(h);
  if (m) {
    const id = decodeId(m[2]);
    if (id) return { name: 'apt', gu: m[1], id, g: m[3] };
  }
  return { name: 'home' };
}
