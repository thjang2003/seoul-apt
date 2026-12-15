// 내 기준 점수 설정: 기준마다 가중치(안 봄/조금/보통/중요), 방향, 기간을 고른다.
// 기본값은 meta.score(= config/score.yaml), 방향의 근거는 과거 자료 검증(backtest.json) 한 줄로 보여 준다.
import { backtestNote, changedCount, type CritSettings, type SavedSettings } from '../lib/score';
import type { Backtest, Criterion, Dir, Meta } from '../lib/types';
import { Seg } from './Seg';

interface Props {
  meta: Meta;
  set: CritSettings;
  saved: SavedSettings;
  bt: Backtest | null;
  onChange: (next: SavedSettings) => void;
  nCand: number;
}

const periodText = (c: Criterion, p: number) => (c.key === 'chg' ? `${p}년` : `직전 ${p}년 평균`);

export function CriteriaPanel({ meta, set, saved, bt, onChange, nCand }: Props) {
  const cfg = meta.score;
  const changed = changedCount(cfg, set);
  const active = cfg.criteria.filter((c) => set[c.key].w > 0).length;
  const put = (key: string, patch: Partial<SavedSettings[string]>) => onChange({ ...saved, [key]: { ...set[key], ...patch } });
  const rentOff = !meta.rent_available;

  return (
    <details className="crit">
      <summary>
        내 기준 <span className="cnt">{active ? `${active}개 반영` : '고른 기준 없음'}{changed ? ` · 기본값에서 ${changed}개 바꿈` : ''}</span>
      </summary>
      <p className="note">
        점수는 지금 후보 {nCand.toLocaleString('ko-KR')}개 안에서 기준마다 순위를 0~100으로 바꾼 뒤(값이 없으면{' '}
        {cfg.missing_percentile}) 가중치로 평균한 값입니다. 후보가 바뀌면 점수도 바뀌며, 미래 가격을 예측하지 않습니다.
      </p>
      <ul className="crit-list">
        {cfg.criteria.map((c) => {
          const s = set[c.key];
          const note = backtestNote(c, s, bt);
          const off = rentOff && (c.key === 'jr' || c.key === 'jg');
          const hhOff = c.key === 'hh' && !meta.kapt;
          return (
            <li key={c.key} className={s.w === 0 ? 'off' : undefined}>
              <div className="crit-h">
                <span className="crit-n" id={`cn-${c.key}`}>
                  {c.name}
                </span>
                <Seg
                  label={`${c.name} 가중치`}
                  value={String(s.w)}
                  onChange={(v) => put(c.key, { w: Number(v) })}
                  options={cfg.weight_labels.map((t, i) => [String(i), t] as [string, string])}
                />
              </div>
              <div className="crit-o">
                <label className="sel">
                  <span>방향</span>
                  <select value={s.dir} onChange={(e) => put(c.key, { dir: e.target.value as Dir })} aria-describedby={`cn-${c.key}`}>
                    <option value="high">{c.labels.high} 높은 점수</option>
                    <option value="low">{c.labels.low} 높은 점수</option>
                  </select>
                </label>
                {c.periods && (
                  <label className="sel">
                    <span>기간</span>
                    <select value={s.p} onChange={(e) => put(c.key, { p: Number(e.target.value) })} aria-describedby={`cn-${c.key}`}>
                      {c.periods.map((p) => (
                        <option key={p} value={p}>
                          {periodText(c, p)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              {off || hhOff ? (
                <p className="note">
                  {off ? '전월세 자료' : '공동주택 단지 정보'} 수집 전이라 모든 후보가 {cfg.missing_percentile}점입니다.
                </p>
              ) : (
                note && <p className="note">{note}</p>
              )}
              {c.key === 'hh' && meta.kapt && (
                <p className="note">
                  공동주택 단지 정보에 없는 단지(대개 의무관리 대상이 아닌 작은 단지)는 값이 없어 {cfg.missing_percentile}점입니다.
                </p>
              )}
            </li>
          );
        })}
      </ul>
      <div className="crit-f">
        <button type="button" className="linkbtn" onClick={() => onChange({})} disabled={!changed}>
          기본값으로
        </button>
        <p className="note">
          기본 방향: 과거 자료 검증({bt ? `${bt.dates[0]?.slice(0, 4)}~${bt.dates[bt.dates.length - 1]?.slice(0, 4)}년 ${bt.dates.length}개 시점` : '시점별'}, 같은 구 안
          비교)에서 모든 시점이 같은 방향이었던 기준은 그 방향, 나머지는 흔히 쓰는 방향입니다. 과거 결과가 앞으로도 그렇다는
          보장은 없습니다.
        </p>
      </div>
    </details>
  );
}
