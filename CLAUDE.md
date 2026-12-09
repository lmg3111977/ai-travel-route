# AI 여행 루트 — 프로젝트 지침

일본(오사카 먼저, 도쿄 다음) AI 여행 루트 추천 웹서비스를 만드는 1인 프로젝트다(대상: 해외 가는 한국인 여행자). **설계는 끝났고(5단계 ✅ D-029) 구현 중이다.** Claude Code는 이 폴더(`ai여행루트`)에서 연다. 그래야 이 파일이 자동으로 읽힌다.

**이 파일은 고치지 않는다(민규 2026-12-09).** 새 명령은 `docs/운영_명령.md`, 새 규칙은 `docs/프로젝트_규칙.md`에 적는다.

## 시작할 때 (이 순서로 읽기)
1. `설계/00_INDEX.md` — 현재 상태와 다음 할 일.
2. `docs/대화요약_2026-12-06.md` — 지금까지의 맥락(기술 스택 설명, 실수, 헷갈린 점).
3. 지금 조각의 표 줄과 "S0 후 검토 반영"·"다각도 검토 반영" 절: `설계/단계/5_구현계획.md`. **다각도 검토 반영 절이 본문보다 우선**한다.
4. `설계/단계/4_설계.md` 맨 위 **"S1a~S5 정본"(D-040)** — 계약·추천 규칙·스키마·환경변수. 이 절이 가장 우선이고(단 계약은 S1a부터 `backend/app/contract.py`가 정본), 그 밖에는 "다각도 검토 반영" > "초안 검토 반영" > 본문.
5. `docs/프로젝트_규칙.md` — 이 파일 다음에 지키는 규칙 모음(반복된 실수·조각마다 생긴 규칙).
- 계약 정본은 `backend/app/contract.py`(프론트 타입 `core/src/contract.ts`는 손으로 맞춤).
- 결정의 이유는 `설계/결정기록.md`(D-000~)에서 필요한 번호만 찾는다. `설계/참고자료/`는 필요한 절만 읽는다.
- 문서 고치는 세부 규칙은 `00_INDEX.md`의 "문서 사용 규칙"이 기준이다. 옛 결정은 지우지 말고 "대체됨(D-xxx)"으로 바꾼다.

## 지금 할 일
- 현재 상태와 다음 할 일은 `설계/00_INDEX.md`에 있다(지난 조각 기록도 거기). 각 조각은 끝까지 동작하게 만들고 다음으로 간다.

## 기술 스택 (확정 D-020, D-030)
| 영역 | 선택 |
|---|---|
| 프론트 | Vue 3 + Vite + TypeScript (`web-vue/`). 화면과 무관한 로직은 `core/`(vue·react 의존성 금지). 마지막에 React 버전 `web-react/` 추가(D-017) |
| 프론트 배포 | Cloudflare Workers 정적 자산, `wrangler deploy`(git 연동 없음). `web-vue/wrangler.jsonc`에 assets.directory=./dist, not_found_handling=single-page-application. 주소 `*.cacarun37.workers.dev` |
| 백엔드 | FastAPI 0.135 이상(내장 SSE `fastapi.sse.EventSourceResponse`), Python 3.11, Cloud Run(asia-northeast1). 이미지는 Artifact Registry `web` |
| DB | Supabase PostgreSQL(도쿄) + PostGIS. pgvector는 2차. session pooler 주소(prepared statement 캐시 끔은 트랜잭션 풀러일 때만) |
| AI | Claude API 구조화 출력, 후보 별칭 c01~c20 enum(D-037). 개발 기본은 FakeLLM(녹화 응답) |
| 지도 | 구글 Maps Static(결과 화면 기본 이미지, D-044) · Maps JS(Advanced Marker, Map ID — [상세 지도 보기] 때만) · Routes · Places(New). 프론트가 Cloud Run 주소를 직접 호출(D-036), CORS는 배포 주소만(로컬 개발 서버는 `ALLOWED_ORIGINS` 기본값으로 localhost:5173 허용, 배포 서버에서는 뺌 D-063) |
| GCP 프로젝트 ID | `ai-travel-route-516913` (이름 ai-travel-route와 다름) |

폴더 구조(5_구현계획 [제안]): `backend/`(app/, scripts/, tests/fixtures/) · `core/` · `web-vue/` · `web-react/`(4차) · `data/`(git 제외 원본) · `설계/` · `docs/`.

## 자주 쓰는 명령
- 백엔드 테스트: `cd backend` → `.venv\Scripts\activate` → `pytest`(기본으로 `live` 제외, 실제 Claude를 부르지 않음. `tmp_path` 테스트가 권한 오류면 `--basetemp <임시 폴더>`). 설치·서버 실행은 운영 문서 "로컬 실행·테스트".
- 로컬 서버를 `--env-file .env`로 띄우면(메인 폴더) 가짜 모드여도 요청마다 운영 DB(rec_log·feedback)에 쓴다. 확인용은 `--env-file` 없이 띄운다(fixture·메모리).
- core: `cd core` → `npm test` · `npx tsc --noEmit`
- 프론트: `cd web-vue` → `npm test` · `npm run build`
- 스트림 확인(`backend`에서, PowerShell·bash 공통): `curl.exe -N -X POST http://localhost:8000/api/routes -H "Content-Type: application/json" --data-binary "@scripts/sample_request.json"` (빈 `{}`는 422)
- gcloud 기본 프로젝트가 이름(`ai-travel-route`)으로 잡혀 있으니 명령마다 `--project ai-travel-route-516913`을 붙인다.
- 나머지 명령·배포·백업·감시 절차와 환경변수 세부는 `docs/운영_명령.md`(로컬 실행·측정·데이터 적재·API 확인·안전 장치·매일 작업·감시·배포·DB 백업). 실제 Claude·구글 호출, DB 쓰기, 배포·클라우드 설정은 그 문서에 적힌 대로 민규 승인 후.
- 작업 하나는 1시간 이하, 확인 명령 하나로 끝낸다. 확인 출력을 본 뒤 커밋한다.

## 꼭 지킬 규칙
- **비밀정보:** 키·비밀번호는 `backend/.env`와 `web-vue/.env`에만 있다(gitignore). Claude는 `.env` 값을 읽거나 출력하거나 옮기지 않는다. 코드는 환경변수 이름만 쓴다(목록은 `설계/단계/4_설계.md` 정본 "환경변수", 변수별 세부는 `docs/운영_명령.md` "환경변수"). 두 폴더에 `.env.example`(이름과 비밀 아닌 기본값만, 비밀 값 없음)을 둔다. `.env.example`은 Claude가 직접 읽고 고친다: 환경변수를 더하거나 이름을 바꾸거나 없애는 변경에서 함께 맞춘다(2026-12-09 민규 지시, 전역 읽기 차단 규칙도 `.env.example`은 빼도록 좁힘).
- **비용:** 설계·개발은 Claude 구독으로 한다. Claude API 크레딧은 사이트 동작 시험 때만 쓴다. 실제 Claude 호출(S1b 시험·측정 스크립트 `--live`, 배포 확인)은 **민규에게 먼저 묻고**, 호출 수·비용을 INDEX에 남긴다. Claude 월 지출 한도는 현재 $1이고 S1b·S3 직전에 민규가 올린다. 구글은 무료 구간 + 일일 쿼터(GetPlace 150·SearchText 150·ComputeRoutes 300·지도 로드 300·정적 지도 300 [제안, 민규 콘솔 설정 대기])만 쓴다.
- **구글 데이터:** 장소 정보·경로 결과를 저장하지 않는다. 영구 저장은 place_id만, 좌표는 30일 캐시(D-025). 갤러리 장소는 구글 장소가 기준이고, 구글 displayName은 place_id 확인에만 쓰고 버린다(D-038).
- **날짜는 목표일 뿐(D-033):** 날짜 계획을 만들지 않고, 날짜나 크레딧 만료 때문에 조각 순서·범위를 바꾸자고 제안하지 않는다. 범위는 줄이지 않는다(D-016). 시간이 모자란 부분은 `~`로 다음 차수에 미룬다.
- **결정:** 제품 결정(무엇을 왜)은 민규가 한다. 선택지를 한 줄씩 보여 주고 추천을 붙인다. 돈이 드는 선택은 묻는다. Claude 제안은 문서에 [제안]으로 표시한다.
- **민규에게 안내할 때:** 콘솔 설정은 사이트별로 묶어 직접 주소 + 클릭 순서 + "끝나면 n번 완료"로. "무료 맞아?"에는 무료 횟수·한도를 표로, 예산(알림만)과 실제 차단(쿼터·한도)을 구분해 답한다. 질문은 파일을 가리키지 말고 채팅에 직접 쓴다.

## 코드 작업 절차
- 기능은 테스트 먼저(core·backend), 버그는 원인부터 찾고 고친다. 완료라고 말하기 전에 확인 명령 출력을 본다.
- 하위 에이전트 등 기능 사용은 `docs/claude-code-기능활용.md` 기준(넓은 조사·병렬·긴 작업일 때만 읽음). 워크플로우·agent teams·반복 실행은 민규가 요청할 때만.
- **오케스트레이터 세션만:** 민규가 "오케스트레이터"·"오케스트레이션 세션"으로 시킨 세션은 `docs/오케스트레이션-역할.md`와 `docs/ops/오케스트레이션_진행판.md`를 읽고 따른다("디자인 오케스트레이터"·"디자인 오케스트레이션"은 아래 줄). 하위 세션은 이 줄을 무시하고 받은 brief를 따른다.
- **디자인 오케스트레이터 세션만:** 민규가 "디자인 오케스트레이터"·"디자인 오케스트레이션"으로 시킨 세션은 메인 오케스트레이터가 아니다. `docs/디자인-오케스트레이션-역할.md`와 `docs/ops/디자인_진행판.md`를 읽고 따르며, 메인 오케스트레이터 문서와 다르면 디자인 문서 머리말대로 디자인 문서 3·4절이 우선한다. 하위 세션은 이 줄을 무시하고 받은 brief를 따른다.
- 스키마·법률 문구·외부 도메인을 바꿀 때는 `docs/운영_명령.md` 해당 절의 규칙을 먼저 읽는다: 적용된 `migrations/` `.sql`은 고치지 않고 다음 번호를 추가, 법률 문구 정본을 고치면 L5 "게시본"도 글자까지 같게, 새 외부 도메인은 먼저 CSP 허용 목록(`web-vue/public/_headers`)에.
- 승인·비밀정보·되돌리기 어려운 동작은 전역지침(`~/.claude/CLAUDE.md`) 그대로 따른다.

## 실수와 교훈
- 실수를 발견하면 그때 바로 `docs/ops/pitfalls-and-lessons.md`에 적고 같은 커밋에 넣는다(모아서 적으면 빠진다). 반복되면 `docs/프로젝트_규칙.md`로 올린다.
- 오케스트레이터가 만든 하위 세션도 실수 기록은 바로 `docs/ops/pitfalls-and-lessons.md` 끝에 덧붙인다(덧붙이기만, 기존 줄은 고치거나 지우지 않음. 여러 브랜치가 끝에 붙여도 `.gitattributes`의 `merge=union`으로 충돌 없이 둘 다 남음). INDEX는 쓰지 않고 보고에 적으며 오케스트레이터가 옮긴다(이 줄은 "이 파일은 고치지 않는다"의 예외, 민규 2026-12-09 지시).
- 다른 프로젝트에도 쓸 교훈은 `docs/next-project/README.md`에 적는다.
- 문서(특히 `설계/결정기록.md`, 줄바꿈이 섞여 있음)를 스크립트로 고칠 땐 `open(..., newline="")`로 읽고 바꿀 부분만 바꾼다(텍스트 모드로 통째로 다시 쓰지 않는다). 커밋 전 `git diff --stat`의 줄 수가 실제 편집량과 맞는지 본다(2026-12-07 두 번 반복).
- 조각이 끝나면 `설계/00_INDEX.md` 현재 상태를 고친다.

## Git
- 원격: GitHub `lmg3111977/ai-travel-route` (private), 기본 브랜치 main.
- 검증된 작업 단위로 커밋한다. **push는 민규가 요청할 때만** 한다.
