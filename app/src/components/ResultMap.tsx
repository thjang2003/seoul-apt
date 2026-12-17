// 지도로 보기 (v0.22~): 목록 화면의 결과 지도와 상세 "위치"의 작은 지도, 단지를 눌렀을 때 카드.
import { useMemo, type ReactNode } from 'react';
import { eok, num, unitPyeong } from '../lib/format';
import { fromLonLat, kakaoMapUrl, markersOf, toLonLat, type MapProj, type Marker } from '../lib/map';
import { useMapData } from '../lib/mapData';
import { priceOf, type Match } from '../lib/recommend';
import { aptHash } from '../lib/route';
import type { LocationInfo, Meta } from '../lib/types';
import { MapView } from './MapView';

/** 정렬 순서 앞에서부터 번호를 붙이는 단지 수 */
export const NUMBERED = 20;

export interface LineSel {
  ids: string[];
  radius: number;
}

function MapCard({ mk, meta, labels, proj }: { mk: Marker; meta: Meta; labels: Map<string, string>; proj: MapProj }) {
  const u = mk.ms[0].u;
  const [lon, lat] = toLonLat(proj, mk.x, mk.y);
  return (
    <div className="mcard">
      <div className="mh">
        {mk.rank <= NUMBERED && <span className="mk no">{mk.rank}</span>}
        <b>{u.nm}</b>
      </div>
      <p className="ms">
        {u.guName} {u.dong} · {u.b ? `${u.b}년` : '준공 미상'}
        {u.hh ? ` · ${num(u.hh)}세대` : ''}
        {u.sn && u.sd != null ? ` · ${u.sn}역 ${num(u.sd)}m(직선)` : ''}
      </p>
      <ul className="mu">
        {mk.ms.map((m) => {
          const py = unitPyeong(m.u.amin, m.u.amax, meta.area_pyeong);
          return (
            <li key={m.u.g}>
              <a href={'#' + aptHash(m.u.gu, m.u.id, m.u.g)}>
                {py ? `${py} · ` : ''}
                {labels.get(m.u.g) ?? `${m.u.g}형`} <b>{eok(priceOf(m.u))}</b>
                {m.score != null ? ` · 내 기준 ${Math.round(m.score)}점` : ''}
                <span aria-hidden="true"> ›</span>
              </a>
            </li>
          );
        })}
      </ul>
      <a className="ext" href={kakaoMapUrl(u.nm, lat, lon)} target="_blank" rel="noopener noreferrer">
        카카오맵에서 이 자리 보기 ↗
      </a>
    </div>
  );
}

const MAP_NOTE =
  '단지 점은 실거래 지번 필지의 중심(근사)이라 단지 한가운데와 다를 수 있고, 노선은 역 사이를 곧게 이은 선이라 실제 선로 모양과 다릅니다.';

function touchHint(meta: Meta) {
  return (
    <>
      휴대폰에서는 두 손가락으로 움직이고 벌려 확대합니다("크게"를 누르면 한 손가락으로 움직임). 컴퓨터에서는 끌어서 옮기고 Ctrl(⌘) +
      휠이나 +/− 버튼으로 확대합니다. 바탕 지도: {meta.map?.attribution}
      {meta.map ? ` 배포본 ${Array.isArray(meta.map.release) ? meta.map.release.join('·') : meta.map.release}` : ''}.
    </>
  );
}

/** 목록 화면: 결과 단지 지도와 번호 순 단지 */
export function ResultMap({
  meta,
  matches,
  lineSel,
  gus,
  labels,
  rowOf,
  toList,
}: {
  meta: Meta;
  matches: Match[];
  lineSel: LineSel | null;
  gus: string[];
  labels: Map<string, string>;
  /** 목록 줄 그리기 (번호, 같은 단지의 다른 평형 수) */
  rowOf: (m: Match, no: number, more: number) => ReactNode;
  toList: () => void;
}) {
  const { data, err } = useMapData(true);
  const mk = useMemo(() => (data ? markersOf(matches, data.pts) : null), [data, matches]);
  if (err) return <p className="note">지도 자료를 불러오지 못했습니다. 새로고침해 보세요. ({err})</p>;
  if (!data || !mk) {
    return (
      <div className="mapwrap">
        <div className="mapbox loading" role="status">
          지도를 불러오는 중…
        </div>
      </div>
    );
  }
  const top = mk.markers.slice(0, NUMBERED);
  return (
    <>
      <MapView
        meta={meta}
        base={data.base}
        markers={mk.markers}
        numbered={NUMBERED}
        lineSel={lineSel}
        gus={lineSel ? undefined : gus}
        variant="list"
        card={(id) => {
          const m = mk.markers.find((x) => x.id === id);
          return m ? <MapCard mk={m} meta={meta} labels={labels} proj={data.base.proj} /> : null;
        }}
        label={`검색 결과 단지 ${mk.markers.length}곳과 지하철 노선·역 지도. 같은 단지가 아래 번호 순 목록과 목록 보기에 있습니다.`}
      />
      <p className="note mapnote">
        단지 {mk.markers.length}곳을 찍었습니다
        {mk.missing ? `(위치를 찾지 못한 ${mk.missing}곳은 지도에 없음)` : ''}. 번호는 지금 정렬 순서이고, 점을 누르면 평형별 가격과
        상세로 가는 길이 나옵니다. {MAP_NOTE} {touchHint(meta)}
      </p>
      {top.length > 0 && (
        <>
          <h2 className="maph">지도 번호 순 {top.length}곳</h2>
          <ul className="rows">{top.map((k) => rowOf(k.ms[0], k.rank, k.ms.length - 1))}</ul>
          {mk.markers.length > top.length && (
            <button type="button" className="more" onClick={toList}>
              목록으로 모두 보기 (단지 {mk.markers.length}곳)
            </button>
          )}
        </>
      )}
    </>
  );
}

/** 상세 "위치": 이 단지와 다른 검색 결과, 지하철 노선·역 */
export function DetailMap({
  meta,
  id,
  name,
  lc,
  matches,
  lineSel,
  labels,
}: {
  meta: Meta;
  id: string;
  name: string;
  lc: LocationInfo | null | undefined;
  matches: Match[];
  lineSel: LineSel | null;
  labels: Map<string, string>;
}) {
  const { data, err } = useMapData(true);
  const others = useMemo(() => (data ? markersOf(matches.filter((m) => m.u.id !== id), data.pts).markers : []), [data, matches, id]);
  const at = data ? (data.pts.get(id) ?? (lc ? fromLonLat(data.base.proj, lc.lon, lc.lat) : null)) : null;
  const focus = useMemo(() => (at ? { id, name, x: at[0], y: at[1] } : null), [at?.[0], at?.[1], id, name]);
  if (err) return <p className="note">지도 자료를 불러오지 못했습니다. ({err})</p>;
  if (!data) {
    return (
      <div className="mapwrap mini">
        <div className="mapbox loading" role="status">
          지도를 불러오는 중…
        </div>
      </div>
    );
  }
  if (!focus) return null;
  return (
    <>
      <MapView
        meta={meta}
        base={data.base}
        markers={others}
        numbered={0}
        focus={focus}
        lineSel={lineSel}
        variant="mini"
        card={(cid) => {
          if (cid === id) {
            const [lon, lat] = toLonLat(data.base.proj, focus.x, focus.y);
            return (
              <div className="mcard">
                <div className="mh">
                  <b>{name}</b>
                </div>
                <p className="ms">이 단지 (필지 중심)</p>
                <a className="ext" href={kakaoMapUrl(name, lat, lon)} target="_blank" rel="noopener noreferrer">
                  카카오맵에서 이 자리 보기 ↗
                </a>
              </div>
            );
          }
          const m = others.find((x) => x.id === cid);
          return m ? <MapCard mk={m} meta={meta} labels={labels} proj={data.base.proj} /> : null;
        }}
        label={`${name} 위치 지도: 둘레의 지하철역과 다른 검색 결과 단지`}
      />
      <p className="note mapnote">
        가장 큰 점이 이 단지이고, 작은 주황 점은 지금 조건의 다른 검색 결과입니다. {MAP_NOTE} {touchHint(meta)}
      </p>
    </>
  );
}
