# 서울 아파트 추천 앱 (가칭) — 1단계 웹 프로토타입

기획과 작업 규칙은 [CLAUDE.md](CLAUDE.md), 변경 이력은 [CHANGELOG.md](CHANGELOG.md)를 본다.

## 준비

```bash
pip install -r requirements.txt
```

인증키는 환경변수 `DATA_GO_KR_SERVICE_KEY`로 넣는다. 로컬에서는 `.env.example`을 복사한 `.env`에 넣어도 된다(`.env`는 커밋되지 않음).

## 데이터 수집

```bash
python3 scripts/probe_api_v1.py                      # API 응답 필드 확인 → docs/api_fields.md
python3 scripts/collect_trades_v1.py --dry-run       # 받을 작업 수 확인
python3 scripts/collect_trades_v1.py                 # 매매·전월세 모두 수집 (처음부터 약 30분, 끊겨도 다시 실행하면 이어받음)
python3 scripts/collect_trades_v1.py --kinds trade   # 매매만
python3 scripts/collect_trades_v1.py --kinds rent    # 전월세만
python3 -m pytest -q data_pipeline/tests             # 단위 테스트
```

- 원본: `data/raw/{trade|rent}/{구코드}/{YYYYMM}.parquet`, 완료 기록 `data/raw/_manifest.jsonl`
- 다시 실행하면 확정된 달(월말 + 60일 이후에 받은 달)은 건너뛰고, 최근 달은 다시 받는다.
- 개발계정 한도(API별 하루 10,000회)에 닿기 전에 멈추며, 다음 날 다시 실행하면 이어받는다.

## 앱 데이터 만들기

```bash
python3 scripts/build_app_data_v1.py   # 정제 → 지표 → app/public/data/*.json
```

계산 방법은 [docs/metrics.md](docs/metrics.md), JSON 형식은 [docs/data_schema.md](docs/data_schema.md).

## 앱 (`app/`)

```bash
cd app
npm install
npm test          # 계산 로직 단위 테스트
npm run dev       # 개발 서버
npm run build     # app/dist 생성 (정적 파일, 상대 경로)
```

- 서버 없이 `app/dist`의 `index.html`, `assets/`, `data/`만 있으면 동작한다. 인증키는 앱에 들어가지 않는다.
- claude.ai 아티팩트로 다시 올릴 때는 이 세 가지를 같은 경로로 올린다(CLAUDE.md 10장).
