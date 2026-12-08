# AI 여행 루트 — 프로젝트 지침

일본(오사카 먼저, 도쿄 다음) AI 여행 루트 추천 웹서비스를 만드는 1인 프로젝트다(대상: 해외 가는 한국인 여행자). **설계는 끝났고(5단계 ✅ D-029) 구현 중이다.** Claude Code는 이 폴더(`ai여행루트`)에서 연다. 그래야 이 파일이 자동으로 읽힌다.

## 시작할 때 (이 순서로 읽기)
1. `설계/00_INDEX.md` — 현재 상태와 다음 할 일.
2. `docs/대화요약_2026-12-06.md` — 지금까지의 맥락(기술 스택 설명, 실수, 헷갈린 점).
3. 지금 조각의 표 줄과 "S0 후 검토 반영"·"다각도 검토 반영" 절: `설계/단계/5_구현계획.md`. **다각도 검토 반영 절이 본문보다 우선**한다.
4. `설계/단계/4_설계.md` 맨 위 **"S1a~S5 정본"(D-040)** — 계약·추천 규칙·스키마·환경변수. 이 절이 가장 우선이고(단 계약은 S1a부터 `backend/app/contract.py`가 정본), 그 밖에는 "다각도 검토 반영" > "초안 검토 반영" > 본문.
- 결정의 이유는 `설계/결정기록.md`(D-000~)에서 필요한 번호만 찾는다. `설계/참고자료/`는 필요한 절만 읽는다.
- 문서 고치는 세부 규칙은 `00_INDEX.md`의 "문서 사용 규칙"이 기준이다. 옛 결정은 지우지 말고 "대체됨(D-xxx)"으로 바꾼다.

## 지금 할 일
- **S1a ✅(2026-12-07):** 배포 주소 https://ai-travel-route.cacarun37.workers.dev 에서 핀 5개 1초 간격 확인. Cloud Run 지출 캡도 설정됨(예산 및 한도 → 지출 한도, 프로젝트 ai-travel-route·Cloud Run만, 2026-12-07).
- **S1b ✅(2026-12-07):** 실측 15회 약 $0.15, 장소 선택 모델 Haiku 5.5(D-041).
- **S2a ✅(2026-12-07):** Supabase에 place 101·mymaps_row 48 적재(D-042 Overture 상한).
- **S2b ✅(2026-12-07):** 활성 장소 124곳(sight 60·food 39·cafe 25), 모두 좌표, 보강 반영.
- **S3 ✅(2026-12-07):** 실제 추천 파이프라인 배포(LLM_MODE=live·GOOGLE_MODE=live, 하루 15회 상한). live 측정 Jaccard 0.21·지어낸 ID 0, 배포 주소 첫 place 최대 2.31초.
- **S4 ✅(2026-12-07):** 지도 동선·타임라인 배포, 배포 주소 9회 모두 4.1초 안에 완료·휴무 위반 0.
- **S5 배포(2026-12-07):** Turnstile·IP 속도 제한·구글 카운터·한도 안내 동작 확인.
- **S5 ✅·1차 완료(2026-12-07):** 매일 작업 Cloud Scheduler(OIDC) 예약·실행 200 확인. 1차 성공 체크리스트 전부 통과.
- **다음: 2차(추천 품질)** — `5_구현계획.md` "2~4차" R1~R4를 들어갈 때 쪼갠다.
- 계약 정본은 이제 `backend/app/contract.py`(프론트 타입 `core/src/contract.ts`는 손으로 맞춤).
- 조각 순서: S1a → S1b → S2a → S2b → S3 → S4 → S5. 각 조각은 끝까지 동작하게 만들고 다음으로 간다.

## 기술 스택 (확정 D-020, D-030)
| 영역 | 선택 |
|---|---|
| 프론트 | Vue 3 + Vite + TypeScript (`web-vue/`). 화면과 무관한 로직은 `core/`(vue·react 의존성 금지). 마지막에 React 버전 `web-react/` 추가(D-017) |
| 프론트 배포 | Cloudflare Workers 정적 자산, `wrangler deploy`(git 연동 없음). `web-vue/wrangler.jsonc`에 assets.directory=./dist, not_found_handling=single-page-application. 주소 `*.cacarun37.workers.dev` |
| 백엔드 | FastAPI 0.135 이상(내장 SSE `fastapi.sse.EventSourceResponse`), Python 3.11, Cloud Run(asia-northeast1). 이미지는 Artifact Registry `web` |
| DB | Supabase PostgreSQL(도쿄) + PostGIS. pgvector는 2차. session pooler 주소(prepared statement 캐시 끔은 트랜잭션 풀러일 때만) |
| AI | Claude API 구조화 출력, 후보 별칭 c01~c20 enum(D-037). 개발 기본은 FakeLLM(녹화 응답) |
| 지도 | 구글 Maps Static(결과 화면 기본 이미지, D-044) · Maps JS(Advanced Marker, Map ID — [상세 지도 보기] 때만) · Routes · Places(New). 프론트가 Cloud Run 주소를 직접 호출(D-036), CORS는 배포 주소 + localhost:5173만 |
| GCP 프로젝트 ID | `ai-travel-route-516913` (이름 ai-travel-route와 다름) |

폴더 구조(5_구현계획 [제안]): `backend/`(app/, scripts/, tests/fixtures/) · `core/` · `web-vue/` · `web-react/`(4차) · `data/`(git 제외 원본) · `설계/` · `docs/`.

## 실행·검사 명령 (S1a에서 확정, 이후 조각마다 갱신)
- 백엔드: `cd backend` → `python -m venv .venv` → `.venv\Scripts\activate` → `pip install -r requirements.txt -r requirements-dev.txt`(한글 주석 때문에 PowerShell은 먼저 `$env:PYTHONUTF8=1`) → `uvicorn app.main:app --reload --port 8000 --env-file .env`(`.env`는 이 옵션으로만 읽힘. 활성화가 막히면 `.venv\Scripts\python -m uvicorn …`) / 테스트 `pytest` (기본으로 `live` 제외. 실제 Claude 호출은 `pytest -m live`만. 이 PC는 pytest 기본 임시 폴더 권한이 없어 `tmp_path` 테스트가 실패하면 `--basetemp <임시 폴더>`를 붙인다) / S1b 첫 장소 측정 `.venv\Scripts\python scripts\measure_first_pick.py --fake`(실제는 `--live --runs 5` = 15회, 민규 승인 후) / S3 Jaccard 측정 `.venv\Scripts\python -X utf8 scripts\measure_jaccard.py`(가짜·fixture 기본. 실제는 `--live --total 20 --max-calls 40` = Claude 20~40회, DB에 rec_log is_test=true 기록, 민규 승인 후) / S4 확인 `.venv\Scripts\python -X utf8 scripts\verify_s4.py --fixture`(조건 3세트×3회, 기본 대상은 localhost:8000. 로컬 가짜 백엔드(`--env-file` 없이 띄움)는 `--fixture`로 휴무 정보를 서버와 같은 fixture에서 읽음. 배포 주소는 `--base-url <Cloud Run 주소> --cold`(9번째 실행 전 15분 쉼, `--trip-date`로 요일 지정) = 실제 Claude 9~18회(서비스 일일 상한에 9회 셈 → 그날 남은 상한이 9회 이상일 때)·businessStatus 최대 81·Routes 도보 최대 63, 민규 승인 후. 종료 코드 0 = 통과) · 서버는 `DATABASE_URL`이 있으면 DB, 없으면 fixture 36곳(`app/fixtures/osaka_places.json`), `LLM_MODE`·`GOOGLE_MODE`(businessStatus·S4부터 Routes 도보)는 기본 fake(로컬 `--env-file .env`에 `DATABASE_URL`이 있으면 가짜 LLM이라도 요청마다 rec_log를 DB에 쓴다) / R4 품질 평가 `.venv\Scripts\python -X utf8 scripts\eval_quality.py`(고정 사례 40개 `tests/fixtures/eval_cases.json`, 가짜 LLM·가짜 구글·fixture 장소. 종료 코드 0 = 통과·1 = 미달·2 = 설정 문제(기준은 스크립트 첫 설명), 결과 JSON은 `backend/eval_out/`(git 제외, 장소 id·지표·검사 결과·AI 소개 문장·심사 점수만). `--judge` 가짜 심사 · `--db` DB 장소 읽기만 · `--no-ai` AI 없는 대체 기준선 · `--blind A.json B.json` 블라인드 비교 시트+정답 키 · `--ops --days 7` rec_log 운영 지표 읽기 전용. 실제는 `--live --db --live-embed --judge-live --max-calls 90`(R1부터 `--live-embed` 필수: 빠지면 DB의 voyage-4 벡터를 못 읽어 MMR이 꺼진 채 평가됨, Voyage 메모 임베딩은 무료 구간) = 생성 Haiku 40~80회 + 심사 Opus 최대 40회를 합계 90회에서 멈춤(재시도가 10회를 넘으면 남은 심사를 건너뛰고 1), rec_log에 쓰지 않음, 민규 승인 후) / 스키마 변경(L3b, `backend`에서): `.venv\Scripts\python -X utf8 scripts\apply_schema.py --dry-run`(DB 없이 `migrations/` 파일 목록·이름 검사) → `apply_schema.py`(DB 변경이라 민규 승인 후. 번호 순서로 새 파일만 한 트랜잭션씩 적용해 `schema_migrations`에 기록, 다시 돌리면 0건. 스키마를 바꿀 땐 다음 번호 `.sql`을 추가하고 적용된 파일은 고치지 않음) / R1 임베딩(같은 폴더): `apply_schema.py`(0002 = pgvector 확장 + place.embedding 열, DB 변경이라 민규 승인 후) → `embed_texts.py --dry-run`(DB 읽기만, 대상 수·추정 토큰. `--fixture --fake`는 DB·네트워크 없이 흐름만) → `embed_texts.py`(Voyage document 임베딩 + DB 쓰기, 해시가 바뀐 장소만, 민규 승인 후). 후보 단계 측정 `measure_candidates.py`(가짜·fixture 기본: R1 전 무작위 vs MMR λ0.5·0.7의 메모 관련 수·몫 위반·Jaccard·후보 안 유사도. 실제는 `--db --live-embed` = Voyage 메모 임베딩 약 6회, 민규 승인 후). 서버는 `EMBED_MODE`(기본 fake: 해시 벡터, fixture 저장소면 바로 동작. live = Voyage + `VOYAGE_API_KEY`)가 고른 모델의 장소 벡터만 10분 캐시로 읽고, 벡터가 없으면 R1 전 seed 무작위로 고른다 / S2a 적재(같은 폴더, DB 변경이라 민규 승인 후): `apply_schema.py` → `import_mymaps_kml.py` → `ingest_wikivoyage.py` → `ingest_overture.py`(각 `--dry-run`은 DB 없이 행 수만) / R5 역(같은 폴더): `apply_schema.py`(station 표는 기준선 0001에 있음, DB 변경이라 민규 승인 후) → `build_stations.py --dry-run`(DB 없이 행 수·표본) → `build_stations.py`(DB 쓰기, 민규 승인 후). `--fixture`는 역 fixture(`app/fixtures/osaka_stations.json`, DB와 같은 역 전체)를 다시 만듦. 서버는 station 표가 없거나 비면 역 fixture로 전철 시간을 추정 / S2b(같은 폴더, DB·구글 무료 구간): `resolve_google_ids.py --phase gallery` → `match_places.py` → `resolve_google_ids.py --phase others` → `match_places.py` → `expire_cache.py --dry-run`(끝 기준 검사) → `enrich_places.py --dry-run` 후 반영(DB 변경이라 민규 승인). 수동 판단은 `backend/seed/*.csv`
- 스트림 확인(`backend`에서, PowerShell·bash 공통): `curl.exe -N -X POST http://localhost:8000/api/routes -H "Content-Type: application/json" --data-binary "@scripts/sample_request.json"` (빈 `{}`는 422)
- R2 다시 추천·바꾸기 확인: 요청 본문에 `"exclude_ids":["pl_…"]`(최대 40)를 넣으면 그 장소가 빠진다. 바꾸기는 스트림 `accepted`의 rec_id로(PowerShell) `Invoke-RestMethod -Method Post http://localhost:8000/api/routes/replace -ContentType "application/json" -Body (@{rec_id="<rec_id>"; replace_id="<루트의 장소 id>"; kept_ids=@("<route.order의 id>", "…"); exclude_ids=@()} | ConvertTo-Json)`(JSON 응답, Claude 안 부름, IP 제한은 `replace:ip` 키로 시간당 30회). DB 없이 띄운 서버는 최근 rec 200개를 프로세스 메모리에 두므로 같은 서버에서 받은 rec_id만 쓸 수 있다(재시작하면 404 `REC_NOT_FOUND`). 화면 확인은 web-vue 결과 화면의 [다시 추천]·[다른 곳으로 바꾸기](본 장소 id는 탭의 sessionStorage `ai-travel:seen-ids`)
- 다른 세션이 8000·5173을 쓰고 있으면(PowerShell, 값은 그 창을 닫을 때까지 남음): 백엔드 `$env:ALLOWED_ORIGINS="http://localhost:5174"; uvicorn app.main:app --port 8001`(환경변수가 `.env` 값보다 우선) / 프론트 `$env:VITE_API_BASE_URL="http://localhost:8001"; npx vite --port 5174 --strictPort`
- S5 안전 장치(`backend/app/guard.py`): 스트림 전에 IP 속도 제한(매시 UTC 정각에 초기화되는 고정 창 10회, 429 `RATE_LIMITED`) → Turnstile(403 `BOT_CHECK_FAILED`, `TURNSTILE_SECRET`이 비면 로컬은 건너뜀·Cloud Run은 시작 안 함. 헤더 `X-Job-Secret`이 `JOB_SECRET`과 같으면 Turnstile만 건너뜀 — 배포 확인 스크립트용) → 서비스 일일 상한(JST 자정, 429 `DAILY_CAP`) → 구글 카운터(LA 자정, `GOOGLE_PLACE_DAILY_CAP` 기본 150·`GOOGLE_ROUTES_DAILY_CAP` 기본 300, 429 `DAILY_CAP`). 카운터는 `DATABASE_URL`이 있으면 DB `rate_limit`, 없으면 프로세스 메모리. IP 키는 HMAC-SHA256(키는 `JOB_SECRET`에서 파생, 로컬에서 비면 고정 개발용 키) / 매일 작업 `POST /internal/jobs/daily`(헤더 `X-Job-Secret` = 환경변수 `JOB_SECRET`, 비면 늘 401, DB 필요): DB 깨우기 쿼리·내 지도 핀 30일 NULL·구글 위치 캐시 재조회(`GOOGLE_MODE=live`일 때만, 캐시 없는 활성 갤러리 장소 먼저 다시 만들고 그다음 만료 임박 순, 하루 20건(rate_limit `job:refresh`)·구글 카운터·시간 예산 90초 안, 건별 저장. 아니면 재조회 없이 `stopped=no_locator`)·30일 넘은 캐시 삭제·오래된 rate_limit 정리. 재조회 오류·재조회 못 해 지운 30일 초과 행(`overdue_dropped`)·남은 캐시 없는 활성 장소(`missing_left`)가 있으면 502(다음 날 작업이 먼저 다시 받음). 구글 404로 사라진 장소는 `gone`에 place_id가 나오니 그 장소를 비활성으로 바꿀지 판단한다(DB 쓰기라 민규 승인). DB 쓰기라 로컬에서 부를 때도 민규 승인 후. 로컬 `.env`에 `TURNSTILE_SECRET`이 있으면 위 curl 스트림 확인은 403이 나니 비우고 확인한다
- L2 운영 감시(`backend/app/logs.py`): Cloud Run(`K_SERVICE` 있음)은 표준 출력에 JSON 한 줄(`severity`·`message`·`logger`·스트림·바꾸기 요청이면 `rec_id`, ERROR는 Error Reporting 형식), 로컬은 `INFO 로거 [rec_id]: 문구`. 로그의 비밀(키·DB 주소)·note·Turnstile 토큰은 `[REDACTED]`. 로그 보기(읽기 전용): `gcloud logging read 'resource.type="cloud_run_revision" AND jsonPayload.rec_id="<rec_id>"' --project ai-travel-route-516913 --limit 50` · 매일 작업 실패는 `jsonPayload.message:"daily_job_failed"`. DB까지 보는 가동 확인 `curl.exe -s http://localhost:8000/api/health/deep`(200 `{"ok":true}`·실패 503 `{"ok":false}`, 결과 30초 재사용, `DATABASE_URL`이 없으면 `{"ok":true,"db":"none"}`). 프론트는 예상 못 한 오류에 화면 위 안내 띠("문제가 생겼습니다. 새로고침해 주세요.")와 콘솔 기록(서버로 안 보냄)
  - L2 알림(GCP Cloud Monitoring, 2026-12-07 설정, 무료 구간): 메일 채널 1개 → 가동 확인 `api-deep-health-7G4vhSu0Xtc`(`/api/health/deep`, 5분마다) + 알림 정책 2개("api 가동 확인 실패" = 2곳 이상 실패가 5분 지속, "api 오류 로그" = api 서비스 ERROR 이상 로그, 메일은 1시간에 1통까지). 목록: `gcloud monitoring policies list --project ai-travel-route-516913` · `gcloud monitoring uptime list-configs --project ai-travel-route-516913`. 되돌리기: `gcloud monitoring policies delete <이름>` · `gcloud monitoring uptime delete <이름>` · `gcloud beta monitoring channels delete <이름>`(모두 `--project ai-travel-route-516913`)
- core: `cd core` → `npm install` → `npm test`(vitest, 브라우저 없이) / `npx tsc --noEmit`
- 프론트: `cd web-vue` → `npm install` → `npm run dev`(http://localhost:5173, `VITE_API_BASE_URL`이 비면 localhost:8000. `web-vue/.env`에 실제 `VITE_TURNSTILE_SITE_KEY`가 있으면 localhost에서 Turnstile이 통과하지 않아 [루트 만들기]를 누르면 '사람인지 확인하지 못했어요' 안내만 뜸 → 로컬 확인은 PowerShell에서 `$env:VITE_TURNSTILE_SITE_KEY='1x00000000000000000000AA'; $env:VITE_API_BASE_URL='http://localhost:8000'` 뒤 `npm run dev`) / `npm test`(L4 화면 테스트: vitest + happy-dom, 브라우저 없이 가짜 서버 응답으로 조건→결과 한 흐름. core를 먼저 `npm install`) / `npm run build`(vue-tsc 포함)
- 법률 문서(L5): 화면 `/privacy`·`/terms`·결과 화면 면책 한 줄. 문구 정본은 `core/src/legal/`(`privacy.md`·`terms.md`)와 `core/src/legal.ts`의 `DISCLAIMER`이고, 고치면 `설계/참고자료/L5_법률문서_초안.md` "게시본" 절도 글자까지 같게 고친다(시행일·변경 7일 전 고지 문구 포함)
- CI(L4, `.github/workflows/ci.yml`): push·PR마다 backend `pytest`(live 제외, 비밀 없음) · core `npm test`·`npx tsc --noEmit` · web-vue `npm test`·`npm run build`. 의존성 버전 업데이트 PR은 `.github/dependabot.yml`(주 1회, 열린 PR은 항목마다 2개까지, pip·npm 메이저 업데이트는 제외 — 필요할 때 따로). 취약점 알림은 저장소 설정에서 따로 켠다
- 프론트 배포: `web-vue/.env`에 `VITE_API_BASE_URL`이 있으면 `npm run build` → `npx wrangler deploy`. 없으면 빌드 때만 넘김(PowerShell: `$env:VITE_API_BASE_URL="https://api-368650278995.asia-northeast1.run.app"; npm run build` — 그 창을 닫을 때까지 남음). 주소 https://ai-travel-route.cacarun37.workers.dev
- 백엔드 배포(Docker 없이 Cloud Build). S3부터 **실제 모드**라 배포와 배포 주소 확인은 유료 Claude 호출 → 민규 승인 후, 호출 수는 INDEX에. 주소 https://api-368650278995.asia-northeast1.run.app (`.gcloudignore`가 `.env` 업로드를 막음. `ALLOWED_ORIGINS`가 비면 서버가 시작하지 않음)
  - 빌드: `cd backend` → `gcloud builds submit . --tag asia-northeast1-docker.pkg.dev/ai-travel-route-516913/web/backend:<새 태그> --project ai-travel-route-516913` (두 명령에 같은 새 태그. 직전 태그는 INDEX 현재 상태, 예: s3-1 → s3-2)
  - R1 배포부터: 아래 `--set-env-vars`에 `EMBED_MODE=live`를, `--set-secrets`에 `VOYAGE_API_KEY=VOYAGE_API_KEY:latest`(Secret Manager에 먼저 만듦)를 더한다. 빠지면 가짜 임베딩 모드라 DB 벡터(voyage-4)를 못 읽어 메모가 있는 모든 요청에 '반영하지 못했어요' 안내가 뜬다. 적용 순서는 0002 적용 → `embed_texts.py` 적재 → 배포
  - 배포: `gcloud run deploy api --image asia-northeast1-docker.pkg.dev/ai-travel-route-516913/web/backend:<새 태그> --project ai-travel-route-516913 --region asia-northeast1 --allow-unauthenticated --max-instances 2 --concurrency 20 --timeout 120 --cpu-boost --memory 512Mi --set-env-vars "^|^ALLOWED_ORIGINS=https://ai-travel-route.cacarun37.workers.dev,http://localhost:5173|LLM_MODE=live|GOOGLE_MODE=live|DAILY_REC_CAP=15|JOB_OIDC_AUDIENCE=https://api-368650278995.asia-northeast1.run.app/internal/jobs/daily|JOB_INVOKER_EMAIL=scheduler-invoker@ai-travel-route-516913.iam.gserviceaccount.com" --set-secrets "ANTHROPIC_API_KEY=ANTHROPIC_API_KEY:latest,DATABASE_URL=DATABASE_URL:latest,GOOGLE_MAPS_SERVER_KEY=GOOGLE_MAPS_SERVER_KEY:latest,TURNSTILE_SECRET=TURNSTILE_SECRET:latest,JOB_SECRET=JOB_SECRET:latest"`
  - 처음 한 번 준비(완료 2026-12-07): Secret Manager API, 비밀 3개(환경변수와 같은 이름), 기본 compute 서비스 계정에 `roles/secretmanager.secretAccessor`. 키를 바꾸면 `gcloud secrets versions add <이름> --data-file=- --project ai-travel-route-516913`(값은 화면에 내지 않음) 후 같은 배포 명령으로 재배포한다(값은 인스턴스 시작 때 읽힘, 리비전을 되돌려도 키는 안 돌아감).
  - S5부터: 위 배포 명령에 비밀 5개가 들어 있다( `TURNSTILE_SECRET`·`DATABASE_URL`·`JOB_SECRET`이 비면 서버가 시작하지 않음). 프론트 빌드에는 `VITE_TURNSTILE_SITE_KEY`(실제 사이트 키)도 넘긴다(없으면 배포 서버가 모든 요청을 403). S5 이후 `verify_s4.py --base-url <Cloud Run>`은 `JOB_SECRET`(환경변수 또는 `backend/.env`, 값은 출력 안 함)을 `X-Job-Secret` 헤더로 보내 Turnstile만 건너뛴다(IP 속도 제한 10회/시간·일일 상한·구글 카운터는 그대로 셈). 없으면 403
  - Cloud Scheduler(매일 작업, 무료 3개 중 1개, 인증은 구글 서명 토큰 OIDC — 저장하는 비밀 없음): 서비스 계정 `scheduler-invoker@ai-travel-route-516913.iam.gserviceaccount.com`. `gcloud scheduler jobs create http daily-job --project ai-travel-route-516913 --location asia-northeast1 --schedule "10 0 * * *" --time-zone "America/Los_Angeles" --uri "https://api-368650278995.asia-northeast1.run.app/internal/jobs/daily" --http-method POST --oidc-service-account-email scheduler-invoker@ai-travel-route-516913.iam.gserviceaccount.com --oidc-token-audience "https://api-368650278995.asia-northeast1.run.app/internal/jobs/daily" --attempt-deadline 120s`(LA 자정 10분 뒤 = 구글 쿼터 초기화 직후). 서버 환경변수 `JOB_OIDC_AUDIENCE`(위 주소)·`JOB_INVOKER_EMAIL`(위 계정)이 둘 다 있어야 토큰을 받는다. 손으로 한 번 돌리기: `gcloud scheduler jobs run daily-job --project ai-travel-route-516913 --location asia-northeast1`
  - 되돌리기: 이전 리비전 이름은 `gcloud run revisions list --service api --project ai-travel-route-516913 --region asia-northeast1` → `gcloud run services update-traffic api --to-revisions=<이전 리비전>=100 --project ai-travel-route-516913 --region asia-northeast1`. 그 뒤 다시 배포하면 새 리비전에 트래픽이 가지 않으니 배포 직후 `gcloud run services update-traffic api --to-latest --project ai-travel-route-516913 --region asia-northeast1`.
- gcloud 기본 프로젝트가 이름(`ai-travel-route`)으로 잡혀 있으니 명령마다 `--project ai-travel-route-516913`을 붙인다.
- 작업 하나는 1시간 이하, 확인 명령 하나로 끝낸다. 확인 출력을 본 뒤 커밋한다.

## 꼭 지킬 규칙
- **비밀정보:** 키·비밀번호는 `backend/.env`와 `web-vue/.env`에만 있다(gitignore). Claude는 `.env` 값을 읽거나 출력하거나 옮기지 않는다. 코드는 환경변수 이름만 쓴다(목록은 `설계/단계/4_설계.md` 정본 "환경변수"): 프론트 `VITE_API_BASE_URL`, `VITE_GOOGLE_MAPS_BROWSER_KEY`, `VITE_GOOGLE_MAP_ID` / 백엔드 `GOOGLE_MAPS_SERVER_KEY`, `ANTHROPIC_API_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS`, `LLM_MODE`, `GOOGLE_MODE`(S3, 기본 fake), `DAILY_REC_CAP`, `TURNSTILE_SECRET`(S5), R1 `EMBED_MODE`(기본 fake)·`VOYAGE_API_KEY`·`MMR_LAMBDA`·`MMR_NOISE`(0~1, 범위 밖이면 서버 시작 안 함). 두 폴더에 `.env.example`(값 없음)을 둔다.
- 크롤링 환경변수(D-046, `backend/scripts/crawl_reviews.py` 전용): 백엔드 `NAVER_API_KEY_ID`·`NAVER_API_KEY`(네이버 API HUB 검색, 민규가 `backend/.env`에 넣음).
- S5 새 환경변수: 프론트 `VITE_TURNSTILE_SITE_KEY`(공개 값, 비면 위젯 없음) / 백엔드 `JOB_SECRET`(매일 작업·배포 확인 우회 공유 비밀이자 IP 해시 키의 원천, Secret Manager, Cloud Run 필수), `GOOGLE_PLACE_DAILY_CAP`·`GOOGLE_ROUTES_DAILY_CAP`(선택, 배포 후 초과 확인 때 잠시 낮춤). Turnstile 테스트 키: 사이트 `1x00000000000000000000AA`(항상 통과)·`2x00000000000000000000AB`(항상 실패), 비밀 `1x0000000000000000000000000000000AA`·`2x0000000000000000000000000000000AA` / 매일 작업 OIDC `JOB_OIDC_AUDIENCE`·`JOB_INVOKER_EMAIL`(비밀 아님, 둘 다 있어야 Scheduler 토큰을 받음)
- **비용:** 설계·개발은 Claude 구독으로 한다. Claude API 크레딧은 사이트 동작 시험 때만 쓴다. 실제 Claude 호출(S1b 시험, `pytest -m live`, 배포 확인)은 **민규에게 먼저 묻고**, 호출 수·비용을 INDEX에 남긴다. Claude 월 지출 한도는 현재 $1이고 S1b·S3 직전에 민규가 올린다. 구글은 무료 구간 + 일일 쿼터(GetPlace 150·SearchText 150·ComputeRoutes 300·지도 로드 300·정적 지도 300 [제안, 민규 콘솔 설정 대기])만 쓴다.
- **구글 데이터:** 장소 정보·경로 결과를 저장하지 않는다. 영구 저장은 place_id만, 좌표는 30일 캐시(D-025). 갤러리 장소는 구글 장소가 기준이고, 구글 displayName은 place_id 확인에만 쓰고 버린다(D-038).
- **날짜는 목표일 뿐(D-033):** 날짜 계획을 만들지 않고, 날짜나 크레딧 만료 때문에 조각 순서·범위를 바꾸자고 제안하지 않는다. 범위는 줄이지 않는다(D-016). 시간이 모자란 부분은 `~`로 다음 차수에 미룬다.
- **결정:** 제품 결정(무엇을 왜)은 민규가 한다. 선택지를 한 줄씩 보여 주고 추천을 붙인다. 돈이 드는 선택은 묻는다. Claude 제안은 문서에 [제안]으로 표시한다.
- **민규에게 안내할 때:** 콘솔 설정은 사이트별로 묶어 직접 주소 + 클릭 순서 + "끝나면 n번 완료"로. "무료 맞아?"에는 무료 횟수·한도를 표로, 예산(알림만)과 실제 차단(쿼터·한도)을 구분해 답한다. 질문은 파일을 가리키지 말고 채팅에 직접 쓴다.

## 코드 작업 절차
- 기능은 테스트 먼저(core·backend), 버그는 원인부터 찾고 고친다. 완료라고 말하기 전에 확인 명령 출력을 본다.
- 하위 에이전트 등 기능 사용은 `docs/claude-code-기능활용.md` 기준(넓은 조사·병렬·긴 작업일 때만 읽음). 워크플로우·agent teams·반복 실행은 민규가 요청할 때만.
- **오케스트레이터 세션만:** 민규가 "오케스트레이터"·"오케스트레이션 세션"으로 시킨 세션은 `docs/오케스트레이션-역할.md`와 `docs/ops/오케스트레이션_진행판.md`를 읽고 따른다("디자인 오케스트레이터"·"디자인 오케스트레이션"은 아래 줄). 하위 세션은 이 줄을 무시하고 받은 brief를 따른다.
- **디자인 오케스트레이터 세션만:** 민규가 "디자인 오케스트레이터"·"디자인 오케스트레이션"으로 시킨 세션은 메인 오케스트레이터가 아니다. `docs/디자인-오케스트레이션-역할.md`를 읽고 따르며, 메인 오케스트레이터 문서와 다르면 디자인 문서 머리말대로 디자인 문서 3·4절이 우선한다. 하위 세션은 이 줄을 무시하고 받은 brief를 따른다.
- 승인·비밀정보·되돌리기 어려운 동작은 전역지침(`~/.claude/CLAUDE.md`) 그대로 따른다.

## 실수와 교훈
- 실수를 발견하면 그때 바로 `docs/ops/pitfalls-and-lessons.md`에 적고 같은 커밋에 넣는다(모아서 적으면 빠진다). 반복되면 이 파일 규칙으로 올린다.
- 오케스트레이터가 만든 하위 세션은 이 절의 기록(실수 기록·INDEX)을 하지 않고 보고에 적는다. 오케스트레이터가 옮긴다.
- 다른 프로젝트에도 쓸 교훈은 `docs/next-project/README.md`에 적는다.
- 문서(특히 `설계/결정기록.md`, 줄바꿈이 섞여 있음)를 스크립트로 고칠 땐 `open(..., newline="")`로 읽고 바꿀 부분만 바꾼다(텍스트 모드로 통째로 다시 쓰지 않는다). 커밋 전 `git diff --stat`의 줄 수가 실제 편집량과 맞는지 본다(2026-12-07 두 번 반복).
- 조각이 끝나면 `설계/00_INDEX.md` 현재 상태를 고친다.

## Git
- 원격: GitHub `lmg3111977/ai-travel-route` (private), 기본 브랜치 main.
- 검증된 작업 단위로 커밋한다. **push는 민규가 요청할 때만** 한다.
