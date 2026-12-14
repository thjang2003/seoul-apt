# 변경 이력

- 앱(`app/`)과 파이프라인(`data_pipeline/`)은 git 커밋으로 버전을 관리하고, 의미 있는 변경마다 여기에 버전별로 적는다.
- 단독 실행 스크립트(`scripts/`)는 덮어쓰지 않고 `_v1`, `_v2`로 새 파일을 만들며, 버전 이력은 각 파일 상단 주석에 적는다.

## [v0.1] - 2026-12-14

데이터 수집 기반을 갖춘 첫 버전.

### 추가
- 프로젝트 골격 (CLAUDE.md 5장 구조): `data_pipeline/`, `scripts/`, `data/raw/`, `config/`, `app/public/data/`, `docs/`
- `CLAUDE.md`: Claude 앱 대화에서 정리한 기획 인수인계 문서 원문
- `.gitignore`: `.env`, `data/raw/`(커밋 여부 결정 전까지), `logs/` 제외 / `.env.example`
- 설정
  - `config/regions.yaml`: 서울 25개 구 LAWD_CD
  - `config/collect.yaml`: API 주소, 수집 기간(133개월), 페이지 크기, 대기·재시도, 일일 한도, 재수집 기준(월말 + 60일)
- 파이프라인 (`data_pipeline/`)
  - `settings.py`: 경로, 설정 로딩, 인증키(환경변수 `DATA_GO_KR_SERVICE_KEY` → 없으면 `.env`), 로그의 키 가림 처리
  - `api_client.py`: 실거래가 API 호출, XML 파싱, 오류 분류(인증·한도·요청·일시), 지수 백오프 재시도, 페이지 넘김과 건수 검증
  - `fields.py`: 매매 32개 필드(실제 응답으로 확인)와 전월세 예상 필드 사전
  - `raw_store.py`: 구·월 단위 Parquet 원본 저장(원자적 교체), 수집 완료 기록(`_manifest.jsonl`), 날짜별 호출 수(`_calls.json`)
  - `collect.py`: 재개 가능한 수집 루프(확정된 달 건너뛰기, 확정 전 달 재수집, 동시 4개 호출, Ctrl+C·SIGTERM 시 진행 중인 달만 마무리)
  - `tests/`: 응답 파싱·오류 분류·페이지 넘김·재시도·재개 규칙 단위 테스트 29개
- 스크립트
  - `scripts/probe_api_v1.py`: 두 API를 1건씩 호출해 `docs/api_fields.md` 자동 생성
  - `scripts/collect_trades_v1.py`: 서울 25개 구 × 133개월 매매·전월세 수집 실행
- 문서: `docs/api_fields.md`(필드 매핑표), `docs/samples/`(응답 원문 1건)

### 확인된 사실 (2026-12-14)
- 매매 API 정상(`resultCode 000`). `pageNo`·`numOfRows` 동작, 1000건 단위 수신 가능.
- 매매 응답에 단지 일련번호 `aptSeq`가 있어 단지 ID로 쓴다.
- 직거래 구분(`dealingGbn`)·매도/매수자 구분·등기일은 옛 자료(2015~2020년 표본)에서 비어 있다.
- 전월세 API는 현재 키로 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`(활용신청 필요 또는 반영 대기).
