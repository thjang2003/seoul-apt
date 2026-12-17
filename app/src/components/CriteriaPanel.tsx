// 내 기준 점수 설정 (v0.15~): 가격 판단 비중, 내 조건 빠른 설정(출퇴근·학군·초품아…), 점수 매기는 방법(후보 안 순위 / 과거 검증 반영),
// 묶음(가격 판단·교통·학군·단지)별 기준의 가중치(안 봄/조금/보통/중요)·방향·기간, 기준마다 구간별 과거 검증 표.
// 기본값은 meta.score(= config/score.yaml), 과거 검증은 backtest.json.
import { activePreset, applyPreset, backtestNote, changedCount, groupOf, PRICE_GROUP, signalOf, evidenceSetting, type CritSettings, type SavedSettings, type ScoreMode } from '../lib/score';
import { MINUS } from '../lib/format';
import type { Backtest, Criterion, Dir, Meta } from '../lib/types';
import { condText, peerText } from '../lib/value';
import { BucketTable } from './BucketTable';
import { Seg } from './Seg';

interface Props {
  meta: Meta;
  set: CritSettings;
  saved: SavedSettings;
  bt: Backtest | null;
  onChange: (next: SavedSettings) => void;
  /** 가격 판단 비중·점수 매기는 방법 (null이면 기본값) */
  bal: number;
  smode: ScoreMode;
  onOpts: (p: { bal?: number | null; smode?: ScoreMode }) => void;
  nCand: number;
}

const periodText = (c: Criterion, p: number) => (c.key === 'chg' ? `${p}년` : `직전 ${p}년 평균`);
const ratio = (v: number) => `${Math.round(v * 10)}:${Math.round((1 - v) * 10)}`;

export function CriteriaPanel({ meta, set, saved, bt, onChange, bal, smode, onOpts, nCand }: Props) {
  const cfg = meta.score;
  const balDefault = cfg.balance?.default ?? 0.5;
  const changed = changedCount(cfg, set) + (Math.abs(bal - balDefault) > 1e-9 ? 1 : 0) + (smode !== 'rank' ? 1 : 0);
  const active = cfg.criteria.filter((c) => set[c.key].w > 0).length;
  const put = (key: string, patch: Partial<SavedSettings[string]>) => onChange({ ...saved, [key]: { ...set[key], ...patch } });
  const rentOff = !meta.rent_available;
  const preset = activePreset(cfg, set);
  const ev = smode === 'evidence';
  const byBacktest = cfg.criteria.filter((c) => c.basis === 'backtest');
  const scale = cfg.evidence?.scale ?? 0.03;
  // 묶음 순서대로 기준을 나눈다 (묶음 정보가 없는 옛 자료는 한 묶음)
  const groups = cfg.groups?.length
    ? cfg.groups.map((g) => ({ ...g, crits: cfg.criteria.filter((c) => groupOf(c) === g.key) })).filter((g) => g.crits.length)
    : [{ key: 'all', name: '', desc: '', crits: cfg.criteria }];
  const btYears = bt && bt.dates.length ? `${bt.dates[0].slice(0, 4)}~${bt.dates[bt.dates.length - 1].slice(0, 4)}년 ${bt.dates.length}개 시점` : '';

  return (
    <details className="crit">
      <summary>
        내 기준 <span className="cnt">{active ? `${active}개 반영` : '고른 기준 없음'}{changed ? ` · 기본값에서 ${changed}개 바꿈` : ''}</span>
      </summary>
      <p className="note">
        점수 = 가격 판단 점수 × 비중 + 내 조건(교통·학군·단지) 점수 × (1 − 비중). 묶음 점수는 기준 점수(0~100)를 가중치로 평균한 값입니다.
        {ev
          ? ` 기준 점수는 그 기준값이 든 구간이 과거(${btYears || '검증 시점'}) 이듬해 같은 구 가운데보다 얼마나 더·덜 올랐는지로 매깁니다.`
          : ` 기준 점수는 지금 후보 ${nCand.toLocaleString('ko-KR')}개 안의 순위입니다(값이 없으면 ${cfg.missing_percentile}). 후보가 바뀌면 점수도 바뀝니다.`}{' '}
        미래 가격을 예측하지 않습니다.
      </p>
      <div className="crit-opts">
        {cfg.balance && (
          <div className="opt">
            <span className="opt-n">가격 판단 비중</span>
            <Seg
              label="가격 판단 비중"
              value={String(bal)}
              onChange={(v) => onOpts({ bal: Number(v) })}
              options={cfg.balance.options.map(([v, t]) => [String(v), `${t} ${ratio(v)}`] as [string, string])}
            />
            <p className="note">비슷한 가격대라면 가격이 조건에 비해 합리적인지와 내 조건에 맞는지 중 무엇을 더 볼지 고릅니다.</p>
          </div>
        )}
        {cfg.presets && cfg.presets.length > 0 && (
          <div className="opt">
            <span className="opt-n">내 조건 빠른 설정</span>
            <div className="keys wide">
              {cfg.presets.map((p) => (
                <button key={p.key} type="button" className="key" aria-pressed={preset === p.key} onClick={() => onChange(applyPreset(cfg, saved, p.key))}>
                  {p.name}
                </button>
              ))}
            </div>
            <p className="note">교통·학군·단지 기준의 가중치만 바꿉니다. 아래에서 기준마다 더 고칠 수 있습니다.</p>
          </div>
        )}
        <div className="opt">
          <span className="opt-n">점수 매기는 방법</span>
          <Seg
            label="점수 매기는 방법"
            value={smode}
            onChange={(v) => onOpts({ smode: v })}
            options={[
              ['rank', '후보 안 순위'],
              ['evidence', '과거 검증 반영'],
            ]}
          />
          <p className="note">
            {ev
              ? `과거 검증 반영: 기준값이 든 구간이 ${btYears || '과거 시점'}에 이듬해 같은 구 가운데보다 몇 %p 더·덜 올랐는지(다른 기준을 함께 고려하고, 시점마다 엇갈린 만큼 줄인 값)를 점수로 바꿉니다(±${Math.round(scale * 100)}%p → 0·100점). 방향은 과거 결과가 정하므로 고르지 않습니다. 과거에 그랬다는 기록일 뿐 앞으로도 그렇다는 보장은 없습니다.`
              : '후보 안 순위: 지금 후보들 사이의 순위로 매기고, 기준마다 높을수록·낮을수록 중 어느 쪽에 높은 점수를 줄지 고릅니다.'}
            {ev && !bt?.buckets ? ' 과거 검증 자료를 받지 못해 모든 기준이 50점입니다.' : ''}
          </p>
        </div>
      </div>
      {groups.map((g) => (
        <section key={g.key} className="crit-g">
          {g.name && (
            <h3>
              {g.key === PRICE_GROUP ? g.name : `내 조건 · ${g.name}`}
              <small>{g.desc}</small>
            </h3>
          )}
      <ul className="crit-list">
        {g.crits.map((c) => {
          const s = set[c.key];
          const note = backtestNote(c, s, bt);
          const br = bt?.buckets?.[signalOf(c, evidenceSetting(c, s))];
          const off = rentOff && (c.key === 'jr' || c.key === 'jg');
          const hhOff = c.key === 'hh' && !meta.kapt;
          const locOff = (c.key === 'sd' || c.key === 'hl') && !meta.location;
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
                  <select
                    value={s.dir}
                    disabled={ev}
                    title={ev ? '과거 검증 반영에서는 구간별 과거 결과가 방향을 정합니다' : undefined}
                    onChange={(e) => put(c.key, { dir: e.target.value as Dir })}
                    aria-describedby={`cn-${c.key}`}
                  >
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
              {off || hhOff || locOff ? (
                <p className="note">
                  {off ? '전월세 자료' : hhOff ? '공동주택 단지 정보' : '단지 위치'} 수집 전이라 모든 후보가 {cfg.missing_percentile}점입니다.
                </p>
              ) : (
                note && <p className="note">{note}</p>
              )}
              {c.key === 'vr' && meta.value && (
                <p className="note">
                  지금 기준 가격이 예상 가격({peerText(meta.value)}의 시세를 이 단지 조건 — {condText(meta.value)} — 으로 고친
                  값)보다 낮으면 −, 높으면 +입니다. ±{Math.round(meta.value.label.high * 100)}% 안은 &quot;비슷함&quot;으로 봅니다.
                  동·향·조망·브랜드·관리 상태·재건축 기대처럼 넣지 못한 조건 때문에 자기 단지를 빼고 맞혀 본 오차가 가운데{' '}
                  {Math.round(meta.value.accuracy.median * 100)}%입니다.
                  {meta.value.hide_unknown_hh &&
                    ` 세대수 정보가 없는 단지는 비교 단지와 규모를 알 수 없어(오차가 더 큼) 값을 싣지 않고, ${ev ? '이 기준을 "자료 없음" 구간의 과거 기록으로 매깁니다' : `이 기준을 가운데(${cfg.missing_percentile}점)로 둡니다`}.`}
                  {c.hold && s.dir === 'low' && c.hold.low != null && !ev && (
                    <>
                      {' '}
                      {MINUS}
                      {Math.round(Math.abs(c.hold.low) * 100)}%보다 낮은 &quot;많이 낮음&quot;은 넣지 못한 약점일 가능성이 커서(과거 검증에서도 이
                      구간은 이듬해 더 오르지 않았습니다) 순위 점수에서는 가운데({cfg.missing_percentile}점)로 둡니다.
                    </>
                  )}
                  {c.hold && s.dir === 'high' && c.hold.high != null && !ev && (
                    <>
                      {' '}+{Math.round(c.hold.high * 100)}% 이상인 &quot;많이 높음&quot;은 넣지 못한 장점일 가능성이 커서 순위 점수에서는
                      가운데({cfg.missing_percentile}점)로 둡니다.
                    </>
                  )}
                </p>
              )}
              {br && bt && (
                <BucketTable br={br} scale={scale} dims={bt.dims} regimes={bt.regimes} dates={bt.dates} />
              )}
              {(c.key === 'mu' || c.key === 'mw') && meta.market && (
                <p className="note">
                  {meta.market.max_years}년 중 서울 아파트값이 같은 단지 기준{' '}
                  {c.key === 'mu'
                    ? `+${Math.round(meta.market.phase.strong * 100)}% 이상 오른 해`
                    : `+${Math.round(meta.market.phase.weak * 100)}% 미만이던 해(내린 해 포함)`}
                  에 같은 구 가운데보다 해마다 평균 몇 %p 더 올랐는지입니다(그런 해에 거래가 {meta.market.min_years}번 이상 있어야 내고, 해마다
                  차이는 ±{Math.round(meta.market.clip * 100)}%p에서 자름). 목록{' '}
                  {meta.market.coverage.units.toLocaleString('ko-KR')}개 중{' '}
                  {(c.key === 'mu' ? meta.market.coverage.mu : meta.market.coverage.mw).toLocaleString('ko-KR')}개만 값이 있고 나머지는 후보 안
                  순위에서 {cfg.missing_percentile}점입니다. 과거 기록이며 다음 {c.key === 'mu' ? '상승기' : '약세기'}에도 그렇다는 보장은 없습니다. 단지
                  상세의 &quot;시장 흐름별 과거 기록&quot;에 해마다 값이 있습니다.
                </p>
              )}
              {c.key === 'sd' && meta.location && (
                <p className="note">
                  가장 가까운 지하철역까지 직선거리입니다. 실제 걷는 길은 더 깁니다. 역세권은 직선 {meta.location.walk_m}m(도보 약
                  10분) 안으로 봅니다.
                </p>
              )}
              {c.key === 'hl' && meta.location && (
                <p className="note">
                  단지와 가장 가까운 역의 지면 높이 차이입니다(오르막·내리막 모두 크기로 비교). 위성 표고 자료에서 건물 높이를
                  걸러 낸 근사치라 몇 m 오차가 있고, 산자락에 붙은 역은 역 높이가 높게 잡혀 차이가 크게 나올 수 있습니다. 길 중간의
                  고개는 보지 않습니다.
                </p>
              )}
              {c.key === 'el' && meta.school && (
                <p className="note">
                  가장 가까운 공립 초등학교까지 직선거리입니다. 실제 배정 학교는 통학구역으로 정해져 가장 가까운 학교와 다를 수
                  있습니다. 사립·국립 초등학교는 넣지 않았습니다.
                </p>
              )}
              {c.key === 'ac' && meta.school && (
                <p className="note">
                  단지에서 직선 {meta.school.academy_radius_m.toLocaleString('ko-KR')}m 안의 입시·보습·어학 학원과 교습소 수입니다(성인
                  과정 제외, 나이스 학원 목록 {meta.school.academies_fetched_at?.slice(0, 10) ?? ''} 기준). 학원 건물 위치는 도로명주소로
                  찾은 근사치입니다.
                  {meta.school.academies != null && meta.school.academies_found != null
                    ? ` 학원·교습소 ${meta.school.academies.toLocaleString('ko-KR')}곳 중 ${meta.school.academies_found.toLocaleString('ko-KR')}곳의 건물 위치를 찾아 셌습니다.`
                    : ''}
                </p>
              )}
              {c.key === 'cm' && meta.commute && (
                <p className="note">
                  강남·여의도·종각/광화문까지 각각 {meta.commute.full_min}분 이하면 1, {meta.commute.zero_min}분 이상이면 0으로 매겨 더하고
                  판교는 0.5배로 더한 값입니다(0~3.5). 시간은 걷기(직선거리, 분당 {meta.commute.walk_m_per_min}m) + 첫 열차 대기{' '}
                  {meta.commute.first_wait_min}분 + 지하철(평일 오전 8시 최소 시간 경로의 열차 시각, 환승 포함)의 근사치입니다. 버스는
                  넣지 않았습니다.
                </p>
              )}
              {(c.key === 'sd' || c.key === 'hl' || c.key === 'el' || c.key === 'ac' || c.key === 'cm') &&
                meta.location &&
                meta.location.with_coords < meta.location.complexes && (
                <p className="note">
                  위치를 찾지 못한 단지 {(meta.location.complexes - meta.location.with_coords).toLocaleString('ko-KR')}곳은{' '}
                  {cfg.missing_percentile}점입니다.
                </p>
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
        </section>
      ))}
      <div className="crit-f">
        <button
          type="button"
          className="linkbtn"
          onClick={() => {
            onChange({});
            onOpts({ bal: null, smode: 'rank' });
          }}
          disabled={!changed}
        >
          기본값으로
        </button>
        <p className="note">
          기본 방향: 과거 자료 검증({btYears || '시점별'}, 같은 구 안 비교)에서 시점의 4분의 3 이상과 두 정부 계열(민주당 계열·보수 정당
          계열) 모두에서 같은 방향이었던 기준은 그 방향, 나머지는 흔히 쓰는 방향(가격 판단은 덜 비싼 쪽)입니다.{' '}
          {byBacktest.length
            ? `검증 방향을 따른 기준: ${byBacktest.map((c) => c.name).join(', ')}.`
            : '지금은 그런 기준이 없어 모두 흔히 쓰는 방향입니다.'}{' '}
          과거 결과가 앞으로도 그렇다는 보장은 없습니다.
        </p>
      </div>
    </details>
  );
}
