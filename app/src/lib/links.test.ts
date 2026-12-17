import { describe, expect, it } from 'vitest';
import { naverHogaUrl, naverQuery, searchName } from './links';

describe('searchName: 실거래 단지 이름을 검색어로 다듬기', () => {
  it('동 범위·동 번호·블록 번호 꼬리를 뗀다', () => {
    expect(searchName('상림마을6단지푸르지오(601~605동)BL1-8')).toBe('상림마을6단지푸르지오');
    expect(searchName('래미안목동아델리체(101동~118동)')).toBe('래미안목동아델리체');
    expect(searchName('가락3차쌍용스윗닷홈(103동)')).toBe('가락3차쌍용스윗닷홈');
    expect(searchName('건영(103동-106동)')).toBe('건영');
    expect(searchName('MID그린(1동)')).toBe('MID그린');
    expect(searchName('고려아파트(A동)')).toBe('고려아파트');
    expect(searchName('LG선릉에클라트(A)')).toBe('LG선릉에클라트');
    expect(searchName('현대6차(78~81,83,84,86,87동)')).toBe('현대6차');
  });

  it('괄호 없는 동 범위도 뗀다', () => {
    expect(searchName('옥수파크힐스101동~116동')).toBe('옥수파크힐스');
    expect(searchName('정릉우성아파트 101~105동')).toBe('정릉우성아파트');
    expect(searchName('동현아파트1~6')).toBe('동현아파트');
  });

  it('지번 괄호는 떼고, 단지·차수·별칭 괄호는 괄호만 뗀다', () => {
    expect(searchName('AirPalace(619-7)')).toBe('AirPalace');
    expect(searchName('(717-5)미래빌라')).toBe('미래빌라');
    expect(searchName('개포2차현대아파트(220)')).toBe('개포2차현대아파트');
    expect(searchName('DMC센트럴자이(1단지)')).toBe('DMC센트럴자이 1단지');
    expect(searchName('가락쌍용(2차)')).toBe('가락쌍용 2차');
    expect(searchName('SK리더스뷰(파스텔시티)')).toBe('SK리더스뷰 파스텔시티');
    expect(searchName('LIG대학마을(건영아파트3차)')).toBe('LIG대학마을 건영아파트3차');
  });

  it('이름이 지번뿐이면 지번을 남긴다', () => {
    expect(searchName('(627-120)')).toBe('627-120');
    expect(searchName('(1546-0)')).toBe('1546-0');
  });

  it('그 밖의 이름은 그대로 둔다', () => {
    expect(searchName('래미안대치팰리스')).toBe('래미안대치팰리스');
    expect(searchName('현대')).toBe('현대');
    expect(searchName("역삼I'PARK")).toBe("역삼I'PARK");
    expect(searchName('  헬리오시티 ')).toBe('헬리오시티');
  });
});

describe('naverQuery: 법정동 + 단지 이름 + 아파트', () => {
  it('법정동을 앞에, 아파트를 뒤에 붙인다', () => {
    expect(naverQuery('현대', '압구정동')).toBe('압구정동 현대 아파트');
    expect(naverQuery('상림마을6단지푸르지오(601~605동)BL1-8', '진관동')).toBe('진관동 상림마을6단지푸르지오 아파트');
    expect(naverQuery('(627-120)', '창신동')).toBe('창신동 627-120 아파트');
  });

  it('이름에 법정동이나 아파트가 이미 있으면 다시 붙이지 않는다', () => {
    expect(naverQuery('돈암동 풍림아파트 101~105동', '돈암동')).toBe('돈암동 풍림아파트');
    expect(naverQuery('가락금호아파트', '가락동')).toBe('가락동 가락금호아파트');
  });

  it('법정동이 없으면 이름만 쓴다', () => {
    expect(naverQuery('헬리오시티', null)).toBe('헬리오시티 아파트');
    expect(naverQuery('헬리오시티', '')).toBe('헬리오시티 아파트');
  });
});

describe('naverHogaUrl', () => {
  it('네이버 통합검색 주소에 검색어를 인코딩해 넣는다', () => {
    const url = naverHogaUrl('래미안대치팰리스(1단지)', '대치동');
    expect(url.startsWith('https://search.naver.com/search.naver?query=')).toBe(true);
    expect(new URL(url).searchParams.get('query')).toBe('대치동 래미안대치팰리스 1단지 아파트');
  });

  it('&·#·따옴표가 든 이름도 주소를 깨지 않는다', () => {
    const url = naverHogaUrl('A&B#1 광진We’vePark', '구의동');
    const u = new URL(url);
    expect(u.hash).toBe('');
    expect([...u.searchParams.keys()]).toEqual(['query']);
    expect(u.searchParams.get('query')).toBe('구의동 A&B#1 광진We’vePark 아파트');
  });
});
