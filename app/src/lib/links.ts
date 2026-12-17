// 바깥 사이트로 넘어가는 링크 (v0.25~).
// 2026-12-17 사용자 요청: "지금 아파트 가격이 실제 호가가 아니기 때문에 네이버 부동산에 올라온 실제 가격은 다를 수도 있습니다.
// 그래서 해당 아파트의 실제 호가 확인을 위해서 바로 네이버 부동산에서 해당 아파트를 볼 수 있도록 링크를 걸어서 바로 넘어갈 수 있도록".
//
// 네이버 부동산의 단지 페이지 주소에는 네이버 안에서만 쓰는 단지 번호가 들어간다. 이 번호는 공개 자료에 없고, 네이버에서 자동으로 모으는
// 것은 하지 않으므로(CLAUDE.md 4장: 매물 플랫폼 자동 수집 금지) 단지 페이지로 바로 가는 주소는 만들 수 없다. 대신 네이버 통합검색 주소에
// "법정동 단지 이름 아파트"를 넣는다. 아파트 이름을 검색하면 나오는 부동산 단지 정보에서 매물 호가를 볼 수 있다.
// 네이버 부동산 주소 형식이 바뀌는 중이라(fin.land.naver.com으로 옮김) 오래 쓰여 온 통합검색 주소를 골랐다. 형식을 바꿀 때는 이 파일만 고친다.
// 앱은 네이버에 아무것도 요청하지 않고, 사용자가 링크를 누를 때만 새 창이 열린다(검색어인 동·단지 이름이 네이버로 간다).

/** 괄호 안이 동 번호·동 범위·지번이면 뗀다: (101동), (103동-106동), (A동), (B), (가동), (627-120), (220), (78~81,83,84동) */
const BUILDING_OR_LOT = /^(?:\d+|[A-Za-z]|[가나다라마바사아자차카타파하])동?(?:\s*[~-]\s*(?:\d+|[A-Za-z]|[가나다라마바사아자차카타파하])동?)?$/;
const NUMBER_LIST = /^[\d\s,~-]+동?$/;
const isBuildingOrLot = (x: string) => BUILDING_OR_LOT.test(x) || NUMBER_LIST.test(x);

/**
 * 실거래 단지 이름을 검색어로 다듬는다. 실거래 신고 이름에는 단지를 나눠 신고한 꼬리가 붙어 있어(예: "상림마을6단지푸르지오(601~605동)BL1-8")
 * 그대로 검색하면 맞는 단지가 잘 나오지 않는다.
 * - 끝의 블록 번호(BL1-8)와 괄호 없는 동 범위(101동~116동, 101~105동, 1~6)를 뗀다
 * - 괄호 안이 동 번호·동 범위·지번이면 괄호째 떼고, 그 밖(1단지, 2차, 파스텔시티)은 괄호만 떼어 띄어 쓴다
 * - 이름이 지번뿐이면(예: "(627-120)") 그 지번을 남긴다
 */
export function searchName(nm: string): string {
  const raw = nm.replace(/\s+/g, ' ').trim();
  let s = raw.replace(/\s*BL\s*\d+(?:-\d+)?$/i, '');
  s = s.replace(/\(([^()]*)\)/g, (_, inner: string) => (isBuildingOrLot(inner.trim()) ? ' ' : ` ${inner.trim()} `));
  s = s.replace(/\s*\d+동?\s*~\s*\d+동?\s*$/, '');
  s = s.replace(/\s+/g, ' ').trim();
  if (/[A-Za-z가-힣]/.test(s)) return s;
  // 이름이 지번이나 동 번호뿐이면 괄호만 떼어 그대로 쓴다 (주소로 검색되게)
  return raw.replace(/[()]/g, ' ').replace(/\s+/g, ' ').trim();
}

/** 네이버 검색어: "법정동 단지 이름 아파트". 이름에 법정동이 이미 들어 있으면 앞에 붙이지 않고, '아파트'가 들어 있으면 덧붙이지 않는다 */
export function naverQuery(nm: string, dong?: string | null): string {
  const name = searchName(nm);
  const d = (dong ?? '').trim();
  const head = d && !name.includes(d) ? `${d} ` : '';
  const tail = name.includes('아파트') ? '' : ' 아파트';
  return `${head}${name}${tail}`;
}

/** 네이버 통합검색 주소 (호가 확인용, 새 창으로 연다) */
export function naverHogaUrl(nm: string, dong?: string | null): string {
  return `https://search.naver.com/search.naver?query=${encodeURIComponent(naverQuery(nm, dong))}`;
}
