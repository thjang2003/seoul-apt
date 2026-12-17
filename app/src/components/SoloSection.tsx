// 상세 "나홀로 아파트 판정" (v0.19~): 동 수와 출처, 주변 아파트 단지 수, 용도지역(자료가 있을 때), 판정
import { num } from '../lib/format';
import { soloRows } from '../lib/solo';
import type { Meta, SoloInfo } from '../lib/types';

export function SoloSection({ meta, sl }: { meta: Meta; sl: SoloInfo | null | undefined }) {
  const m = meta.solo;
  if (!m) return null;
  return (
    <>
      <h3 className="gap">나홀로 아파트 판정</h3>
      {sl ? (
        <table className="kv">
          <tbody>
            {soloRows(sl, m).map(([k, v]) => (
              <tr key={k}>
                <td>{k}</td>
                <td>{v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="note">이 단지는 위치나 동 수를 몰라 판정하지 못했습니다. "나홀로 아파트 빼기"를 켜도 빼지 않습니다.</p>
      )}
      <p className="note">
        나홀로 아파트는 동이 1개인 단지 중 직선 {num(m.radius_m)}m 안에 동이 {m.multi_dong}개 이상인 다른 아파트 단지가 없는
        단지{m.zone ? '이거나 상업지역에 있는 단지' : ''}입니다. 동 수는 공동주택 단지 정보(K-apt) 동수와 실거래 신고의 동
        이름({m.trade_since ? `${m.trade_since.slice(0, 4)}년~` : '2023년~'}) 종류 수 중 큰 값이고, 동 이름 없이 신고된 작은 단지는 1개
        동으로 어림해 틀릴 수 있습니다. 주변 단지는 이 앱 목록의 단지(대표 필지 중심 좌표)만 셉니다.
        {m.zone ? '' : ' 상업지역 기준은 용도지역 자료를 받으면 더합니다.'}
      </p>
    </>
  );
}
