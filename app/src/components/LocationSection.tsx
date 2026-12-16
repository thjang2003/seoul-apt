// 상세 "위치": 가까운 역·직선거리·역과 높이 차 (v0.9~). 값은 근사치이며 출처를 함께 적는다
import { locationRows } from '../lib/location';
import type { LocationInfo, Meta } from '../lib/types';

export function LocationSection({ meta, lc, gap }: { meta: Meta; lc: LocationInfo | null | undefined; gap: boolean }) {
  const m = meta.location;
  if (!m) return null;
  const cls = gap ? 'gap' : undefined;
  if (!lc) {
    return (
      <>
        <h2 className={cls}>위치</h2>
        <p className="note">
          이 단지는 위치를 찾지 못했습니다(재개발 뒤 지번이 바뀐 단지 등). 역까지 거리와 언덕 기준은 {meta.score.missing_percentile}점으로
          계산합니다.
        </p>
      </>
    );
  }
  return (
    <>
      <h2 className={cls}>위치</h2>
      <table className="kv">
        <tbody>
          {locationRows(lc, m.walk_m).map(([k, v]) => (
            <tr key={k}>
              <td>{k}</td>
              <td>{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        단지 위치는 실거래 지번 필지의 중심점(국토교통부 연속지적도, 브이월드)이라 단지 한가운데와 다를 수 있습니다. 거리는 직선이라
        실제 걷는 길은 더 깁니다. 역세권은 직선 {m.walk_m}m(도보 약 10분) 안입니다. 지면 높이는 위성 표고 자료(Copernicus DEM)에서 건물
        높이를 걸러 낸 근사치이고, 가장 가까운 역 하나와만 비교합니다(산자락에 붙은 역은 역 높이가 높게 잡힐 수 있음).
      </p>
    </>
  );
}
