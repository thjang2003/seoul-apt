// 지도 자료 받기 (v0.22~): 바탕 지도와 단지 위치는 지도를 처음 열 때 한 번만 받는다(약 590KB).
import { useEffect, useState } from 'react';
import { loadMapBase, loadMapPoints } from './data';
import { pointIndex, prepareBase, type BaseMap, type PointsFile } from './map';

export interface MapData {
  base: BaseMap;
  /** 단지 id → 평면 좌표 */
  pts: Map<string, [number, number]>;
}

const indexes = new WeakMap<PointsFile, Map<string, [number, number]>>();
function indexOf(f: PointsFile) {
  let m = indexes.get(f);
  if (!m) {
    m = pointIndex(f);
    indexes.set(f, m);
  }
  return m;
}

/** on이 참이 되면 지도 자료를 받는다. 받기 전 data는 null, 실패하면 err */
export function useMapData(on: boolean): { data: MapData | null; err: string | null } {
  const [data, setData] = useState<MapData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!on || data) return;
    let live = true;
    Promise.all([loadMapBase(), loadMapPoints()]).then(
      ([b, p]) => {
        if (!live) return;
        try {
          setData({ base: prepareBase(b), pts: indexOf(p) });
        } catch (e) {
          setErr(String(e));
        }
      },
      (e: unknown) => {
        if (live) setErr(String(e));
      },
    );
    return () => {
      live = false;
    };
  }, [on, data]);
  return { data, err };
}
