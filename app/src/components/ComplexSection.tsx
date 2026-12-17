// 단지 정보: 공동주택 단지 정보(국토교통부 공동주택관리정보시스템)의 세대수·동수·사용승인일·주차 등.
// 실거래 단지와 주소로 이었고, 지하철·버스 도보 시간은 관리사무소가 입력한 구간이다.
// 제목 "단지 정보"는 단지 상세의 접는 항목(Fold, v0.27~)이 단다.
import { LINK_METHOD, complexRows } from '../lib/complex';
import { dot } from '../lib/format';
import type { ComplexInfo, Meta } from '../lib/types';

export function ComplexSection({ meta, cx }: { meta: Meta; cx: ComplexInfo | null | undefined }) {
  if (!meta.kapt) return null;
  const fetched = meta.kapt.fetched;
  if (!cx) {
    return (
      <>
        <p className="note">
          공동주택 단지 정보에서 이 단지를 찾지 못했습니다. 의무관리 대상(300세대 이상, 또는 승강기나 중앙난방이 있는 150세대
          이상 등)이 아닌 작은 단지는 등록되지 않은 경우가 많습니다.
        </p>
      </>
    );
  }
  return (
    <>
      <table className="kv">
        <tbody>
          {complexRows(cx).map(([k, v]) => (
            <tr key={k}>
              <td>{k}</td>
              <td>{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        국토교통부 공동주택관리정보시스템(K-apt)에 등록된 값{fetched ? `(${dot(fetched[1])} 수집)` : ''}입니다. 지하철·버스 도보
        시간은 관리사무소가 입력한 구간입니다. 단지 정보상 이름은 "{cx.kn ?? '—'}"이고, 실거래 단지와 {LINK_METHOD[cx.m]}로
        이었습니다.
      </p>
    </>
  );
}
