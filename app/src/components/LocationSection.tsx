// 상세 "위치": 지도(v0.22~), 가까운 역·직선거리·역과 높이 차 (v0.9~). 값은 근사치이며 출처를 함께 적는다
import type { ReactNode } from 'react';
import { commuteRows, locationRows, schoolRows } from '../lib/location';
import type { LocationInfo, Meta } from '../lib/types';

export function LocationSection({
  meta,
  lc,
  gap,
  map,
}: {
  meta: Meta;
  lc: LocationInfo | null | undefined;
  gap: boolean;
  /** 위치 지도 (v0.22~) */
  map?: ReactNode;
}) {
  const m = meta.location;
  if (!m) return null;
  const cls = gap ? 'gap' : undefined;
  if (!lc) {
    return (
      <>
        <h2 className={cls} id="loc">
          위치
        </h2>
        <p className="note">
          이 단지는 위치를 찾지 못했습니다(재개발 뒤 지번이 바뀐 단지 등). 역까지 거리와 언덕 기준은 {meta.score.missing_percentile}점으로
          계산합니다.
        </p>
      </>
    );
  }
  return (
    <>
      <h2 className={cls} id="loc">
        위치
      </h2>
      {map}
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
      {meta.school && schoolRows(lc, meta.school.academy_radius_m).length > 0 && (
        <>
          <h3 className="gap">학군</h3>
          <Kv rows={schoolRows(lc, meta.school.academy_radius_m)} />
          <p className="note">
            배정 학교는 통학구역으로 정해져 가장 가까운 학교와 다를 수 있습니다. 학교 위치: {meta.school.elementary_source}.
            {lc.an != null
              ? ` 학원: ${meta.school.academy_source}, 건물 위치는 도로명주소로 찾은 근사치.`
              : ' 학원 수는 학원 건물 위치를 받은 뒤 보여 드립니다.'}
          </p>
        </>
      )}
      {meta.commute && lc.cw && (
        <>
          <h3 className="gap">업무지구까지 (대중교통 근사)</h3>
          <Kv rows={commuteRows(lc, meta.commute.destinations)} />
          <p className="note">
            걷기(직선거리, 분당 {meta.commute.walk_m_per_min}m) + 첫 열차 대기 {meta.commute.first_wait_min}분 + 지하철 시간입니다.
            직선 {meta.commute.search_m.toLocaleString('ko-KR')}m 안의 역 가운데 가장 빠른 역에서 출발합니다. 지하철 시간은{' '}
            {meta.commute.source}의 열차 시각으로 잰 첫 열차 출발부터 마지막 열차 도착까지(역 정차·환승 걷기·환승 대기 포함)이며,
            버스는 넣지 않았습니다. 접근성 값은
            세 곳(강남·여의도·종각/광화문) 각각 {meta.commute.full_min}분 이하 1점 ~ {meta.commute.zero_min}분 이상 0점에 판교 0.5배를
            더한 값입니다.
          </p>
        </>
      )}
    </>
  );
}

function Kv({ rows }: { rows: [string, string][] }) {
  return (
    <table className="kv">
      <tbody>
        {rows.map(([k, v]) => (
          <tr key={k}>
            <td>{k}</td>
            <td>{v}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
