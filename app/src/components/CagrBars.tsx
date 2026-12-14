// 연평균 상승률 비교 막대 (이 단지 / 같은 구 / 서울). 음수는 0 기준선 왼쪽으로 그린다.
import { pct } from '../lib/format';

export interface CagrRow {
  label: string;
  v: number | null;
  hl?: boolean;
}

export function CagrBars({ groups }: { groups: { title: string; rows: CagrRow[] }[] }) {
  const vals = groups.flatMap((g) => g.rows.map((r) => r.v)).filter((v): v is number => v != null && Number.isFinite(v));
  const lo = Math.min(0, ...vals);
  const hi = Math.max(0, ...vals);
  const span = hi - lo || 1;
  const pos = (v: number) => ((v - lo) / span) * 100;
  const z = pos(0);
  return (
    <div className="cgs">
      {groups.map((g) => (
        <div className="cg" key={g.title}>
          <h3>{g.title}</h3>
          {g.rows.map((r) => (
            <div className="cg-row" key={r.label}>
              <span className="cg-l">{r.label}</span>
              <span className="cg-t">
                {r.v == null ? (
                  <em>자료 부족</em>
                ) : (
                  <i
                    className={`${r.hl ? 'hl' : ''} ${r.v < 0 ? 'neg' : 'pos'}`}
                    style={{ left: `${Math.min(z, pos(r.v))}%`, width: `${Math.max(0.6, Math.abs(pos(r.v) - z))}%` }}
                  />
                )}
                {lo < 0 && <b className="zero" style={{ left: `${z}%` }} />}
              </span>
              <span className="cg-v">{pct(r.v)}</span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
