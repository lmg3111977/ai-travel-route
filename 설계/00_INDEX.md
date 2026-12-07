# AI 여행 루트 — 인덱스 (항상 이 파일부터)

> 새 대화는 이 파일만 먼저 읽고, "지금 단계" 문서의 요약만 연다. 70줄 이내 유지.

## 현재 상태
- **지금 단계:** 구현 1차, S0 ✅ → S1a ✅ → S1b ✅(D-041 Haiku 5.5) → S2a ✅ → S2b ✅ → S3 ✅ → S4 ✅ → **S5 ✅(2026-12-07) — 1차 완료**
- **S1a 한 일:** `backend/app/contract.py` 계약 정본(accepted·badges·UUIDv7 rec_id), 가짜 SSE → Cloud Run `api`(https://api-368650278995.asia-northeast1.run.app, 최대 인스턴스 2·동시성 20·타임아웃 120초·CPU boost, 이미지 정리 정책 7일/최근 3개), core sse-client·map-renderer, Vue 화면 → Workers(https://ai-travel-route.cacarun37.workers.dev). 배포 주소에서 핀 5개 1초 간격 확인. A-9: 키 2개·지도 API 4개만 켜짐(gcloud 조회). Cloud Build 기본 계정에 빌드 권한 부여(민규 승인)
- **막힌 것·메모:** Cloud Run 지출 캡 설정 완료(콘솔 "예산 및 한도" → 지출 한도 적용, 범위 ai-travel-route·Cloud Run, 상태 "구성됨" 확인). S0후 평가 d행 "캡 없음"은 낡음. 콜드 스타트 약 3초(첫 핀 4.4초) → S3 "첫 place ≤15초" 측정에 포함해 본다. 실제 Claude 호출 누계 69회 약 $0.19(R3 주입 시험 14회 포함, S5 확인 1회 포함, S1b 15회 $0.148 + S3 측정 20회 $0.009 + S3 배포 측정 10회 약 $0.004 + S4 확인 9회 약 $0.004, 2026-12-07), 구글 유료 호출 0회(businessStatus Pro 69회, 월 5,000 무료 안)
- **S1b 진행:** `backend/app/llm.py`(별칭 enum 구조화 출력·증분 파서·검증·FakeLLM), `scripts/measure_first_pick.py`. 실측(첫 호출 제외 4회, 유효율 모두 4/4): Opus 5.5 low 첫 장소 p50 1.20초·1회 $0.019 / Sonnet 5.5 생각 끔 2.28초·$0.010 / Haiku 5.5 생각 끔 1.50초·$0.0005. 녹화 15개 `tests/fixtures/llm/`
- **S2a 한 일:** `backend/app/schema.sql`(테이블 7개·PostGIS·오사카 시드)·`db.py`, 적재 `import_mymaps_kml`·`ingest_wikivoyage`·`ingest_overture`(릴리스 2026-11-18.0 고정, 상한 D-042). Supabase 적재: mymaps_row 48 · place 101(위키보이지 49·Overture 52; sight 28·food 49·cafe 24) · place_text 46. 두 번 돌려도 행 수 같음(upsert 확인)
- **삭제 기한:** mymaps_row 좌표·`data/*.kml` = 가져온 날 2026-12-06 + 30일 → **2027-01-05**(S2b 삭제 스크립트, A-12·D-038)
- **S2b 한 일:** `resolve_google_ids`·`match_places`·`expire_cache`·갤러리 이름 CSV(`backend/seed/`). 구글 호출: SearchText Pro 69 · IDs Only 69 · Place Details 12(수동 확정 6 + 짝 확인 6), 모두 무료 구간. 병합 11쌍(갤러리↔위키보이지), 수동 판단 10건(seed CSV). 위치를 못 찾은 위키보이지 식당 11곳(체인·노점, 좌표 없음)과 축제 1곳은 active=false. 현재 활성 125곳(sight 27·food 38·cafe 24·테마 미정 갤러리 36), 모두 좌표 있음, 50m 중복 의심 0, expire 검사 6개 PASS. 실행 전 백업 `data/backup_before_s2b_2026-12-07.json`(핀 좌표 포함, 2027-01-05까지 삭제)
- **S2b 보강:** `enrich_places`(CSV `backend/seed/enrich_places.csv`, 근거 default·source·knowledge) 125행·402필드 반영. 도비타신치(성매매 업소 거리) active=false(민규 승인). 끝 기준: 활성 124곳(sight 60·food 39·cafe 25), 테마 없음 0, 좌표 없음 0, 중복 의심(50m+이름 유사) 0, expire 검사 6개 PASS. 반영 전 백업 `data/backup_before_enrich_2026-12-07.json`(구글 캐시 좌표 포함, 2027-01-05까지 삭제). 확신 낮은 값(하루카스 300 가격대, 한국어 읽기 6곳)은 S3 시험 때 다시 봄
- **S3 진행(구현 병합, live 측정 남음):** `backend/app/{pipeline,recommend,repo,routing,status}.py`(SQL 필터→테마 할당→Claude→검증·재시도·AI 없는 대체→영업 확인→stage·place·place_removed·intro), `GET /api/cities`, 조건·대기 화면(`web-vue/src/`, `core/src/route-state.ts`), 측정 `scripts/measure_jaccard.py`. 가짜 모드 pytest 260·core 18·빌드 통과. 개발 기본 가짜 LLM은 프롬프트를 읽는 PromptFakeLLM. 영업 확인 실패·시간 초과는 장소 유지, CLOSED_*만 제외([제안], 4_설계). businessStatus는 Places Pro 등급(월 5,000 무료). 스키마 변경 없음(rec_log meta)
- **S3 live 측정 ✅(2026-12-07, Haiku 5.5 20회 $0.009, 구글 가짜):** 같은 조건 Jaccard 평균 0.21(≤0.5) · 다른 조건 0.00/0.08/0.00(≤0.3) · 지어낸 ID 0/20 · AI 대체 0 · 서버 안 첫 place p50 1.83초·최대 3.05초 · lesser_known=high community_pick 비율 0~0.33. rec_log 시험 행 20(is_test)
- **S3 배포 ✅(2026-12-07, 민규 승인):** Secret Manager API 켬, 비밀 3개(ANTHROPIC_API_KEY·DATABASE_URL·GOOGLE_MAPS_SERVER_KEY) + compute 서비스 계정 secretAccessor. 이미지 `backend:s3-1` → 리비전 api-00004-wts(되돌릴 곳 api-00003-rcs), LLM_MODE=live·GOOGLE_MODE=live·DAILY_REC_CAP=15. 프론트 재배포. 배포 주소 10회 첫 place 최대 2.31초(≤15초)·전부 Haiku·대체 0. 봇 차단은 S5(Turnstile)까지 없음 — 하루 15회 상한과 월 한도가 막음
- **S4 한 일:** 순서 전수 탐색(추정 시간 기준, [제안] 4_설계 7번), 1.2km 이하 구글 도보 폴리라인(실패 시 직선 + "추정"), 초과 구간 점선 + "추정" + 대중교통 링크, `route` 이벤트, core `timeline.ts`·map-renderer 폴리라인, 결과 화면 `ResultPanel.vue`, `web-vue/README` 변환 메모, 확인 스크립트 `scripts/verify_s4.py`. pytest 291·core 26·tsc·빌드 통과. 로컬 5173 가짜 백엔드로 지도 동선(번호 핀·도보 실선·추정 점선)·타임라인·카드·출처 문구 화면 확인. 서버 키에 Routes 허용·API 켜짐 확인
- **S4 배포 ✅(2026-12-07, 위임):** 이미지 `backend:s4-1`, 확인용 상한 25로 배포(api-00005-rxs) → `verify_s4.py --cold` 9/9 통과(가장 느린 done 4.06초, 콜드 3.86초, 휴무 위반 0, 추정 배지·링크 빠짐 0, AI 대체 0) → 상한 15로 되돌림(api-00006-s6c). 되돌릴 곳 api-00004-wts(S3). 1.2km 넘는 구간이 많아(실행당 1~5구간) 전철 추정 계수·장소 묶음은 2차에서 다시 봄
- **S5 한 일:** `backend/app/guard.py`(IP 속도 제한: XFF 오른쪽·IPv6 /64·HMAC 키, 시간당 10회 [제안] · Turnstile siteverify · 일일 상한을 rate_limit 카운터로 · 구글 카운터 LA 자정), `jobs.py`(`POST /internal/jobs/daily`, `X-Job-Secret`: 30일 재조회 하루 20건 [제안]·만료 삭제·DB 깨우기·오래된 rate_limit 정리), 오류 코드 `BOT_CHECK_FAILED`(403), 한도 안내·조건 완화 화면, `/attributions`. `X-Job-Secret`이 맞으면 Turnstile만 건너뜀(배포 확인용). Cloud Run에서 TURNSTILE_SECRET·JOB_SECRET·DATABASE_URL 없으면 시작 거부. pytest 345·core 32·빌드 통과. Secret Manager에 JOB_SECRET(무작위, 값 미출력) 추가
- **S5 배포(2026-12-07, 위임·Turnstile 비밀 이동은 민규 승인):** Turnstile 위젯(민규 생성), TURNSTILE_SECRET·JOB_SECRET Secret Manager(비밀 5개), 이미지 `backend:s5-1`, 현재 리비전 api-00010-j9r(되돌릴 곳 api-00006-s6c=S4). 확인: 토큰 없이 403 BOT_CHECK_FAILED · 매일 작업 헤더 없음/틀림 401 · GOOGLE_PLACE_DAILY_CAP=1 → 429 DAILY_CAP(Claude 0회) · DAILY_REC_CAP=1 → 1회 done, 2회째 429 → 15로 복구. rec_log done 40행 중 지어낸 장소 0, result 키는 order·picks뿐(구글 필드 0). 구글 콘솔 쿼터 1 시험은 생략(단위 시험으로 대신, 콘솔 쿼터 변경 피함). 이 확인에 Claude 1회
- **1차 성공 체크리스트:** 1분 안 동선 ✅(S4 9/9) · Jaccard ✅(S3) · 지어낸 장소 0 ✅ · 한도 안내 ✅(429 문구 3종) · 출처 `/attributions` ✅, 30일 작업 예약 ✅(Scheduler) · 구글 데이터 규칙 ✅(rec_log 점검)
- **S5 매일 작업 ✅(2026-12-07):** 인증을 Cloud Scheduler OIDC로 바꿈(google-auth로 서명·audience·서비스 계정 이메일 확인, 공유 비밀은 수동 실행용으로만, 저장하는 비밀 없음). 서비스 계정 `scheduler-invoker`, Cloud Scheduler API 켬, 작업 `daily-job`(LA 00:10, asia-northeast1). 이미지 `backend:s5-2` → 리비전 api-00011-nhl(되돌릴 곳 api-00010-j9r). 수동 실행 1회 200(Google-Cloud-Scheduler). `--set-env-vars` 구분자를 `^|^`로(이메일의 @와 충돌)
- **1차 검토 수정 ✅(2026-12-07, 위임):** 독립 검토(`docs/ops/1차_독립검토_2026-12-07.md`) 높음 1·중간 2·낮음 13 반영(자정 넘는 일정 1건은 제품 결정 대기). 매일 작업이 캐시 없는 활성 장소를 먼저 다시 받아 UPSERT, 결손(`overdue_dropped`·`missing_left`)이면 502 · DB 연결 풀(psycopg-pool, 최대 4·statement_timeout 15초) · seed 0~2^31 · 오류 이벤트 `cap` 필드 · 재조회 하루 상한 `job:refresh`·시간 예산 90초. 스키마 변경 없음. pytest 377·core 44·tsc·빌드. 이미지 `backend:s5-3` → 리비전 api-00012-mml(되돌릴 곳 api-00011-nhl). 무료 확인: cities 200(DB 풀)·매일 작업 무인증·가짜 토큰 401·seed 2^31 422. 프론트 재배포(API 주소 포함 확인). **미확인:** 새 매일 작업의 실제 실행 — 다음 Scheduler 실행(LA 00:10) 뒤 200·`missing_left` 0 확인
- **출발 시각 상한 ✅(2026-12-07, D-043 민규):** 하루 14:00·반나절 18:00까지만, 화면은 기간 바꾸면 당김. 이미지 `backend:s5-4` → api-00013-sjf(되돌릴 곳 api-00012-mml). 배포 주소 하루+15:00 → 422 "출발 시각"(Claude 0회). 프론트 재배포
- **배포 확인(2026-12-07):** 매일 작업 수동 실행(api-00013-sjf) 200·1.0초, DB 읽기로 캐시 없는 활성 장소 0·캐시 57행(재조회 대상 아직 없음). 배포 화면에서 반나절 17:00 → 하루로 바꾸면 14:00으로 당겨지고 안내 문구 표시, Turnstile 위젯 로드(통과는 민규 확인 몫)
- **2차 시작(2026-12-07):** 조각 계획 `5_구현계획.md` "2차 조각 계획", 순서 R2→R3→R4→R5→R1(민규 확정) → M1 추가(D-044), L1·L2 끼움(D-045)
- **R2 ✅(2026-12-07, 위임):** [다시 추천] `RouteRequest.exclude_ids`(최대 40, 브라우저 sessionStorage에만, rec_log엔 개수만) · [다른 곳으로 바꾸기] `POST /api/routes/replace`(그 rec 후보 중 같은 테마·시간창에 드는 곳, Claude 안 부름, 영업 확인 최대 3, IP `replace:ip` 시간당 30 [제안], 24시간 안 done rec만, 없으면 404 `REC_NOT_FOUND`·소진 409) · 결과·후보 부족 화면에도 Turnstile 위젯(토큰 1회용). 스키마 변경 없음. pytest 402·core 53·tsc·빌드. 이미지 `backend:r2-1` → api-00014-wnz(되돌릴 곳 api-00013-sjf), 프론트 재배포. 배포 확인(Claude 0회): cities 200 · 없는 rec 404(DB 읽기 경로) · exclude 41개 422 · 실제 rec으로 바꾸기 200·0.8초, 새 장소 ∈ 후보·같은 테마(DB 대조)·타임라인 시간창 안. **미확인:** 배포 화면에서 [다시 추천]·바꾸기 후 지도 핀 갱신(Turnstile 사람 확인 필요 → 민규)
- **지도 가볍게(D-044, 2026-12-07 민규):** 기본 정적 지도 이미지, 라이브 지도는 [상세 지도 보기] 때만 → 2차 조각 M1(R3 병합 뒤 [제안]). ② 입력·대기 화면 지도 숨김·④ Routes 도보는 추천마다 유지 민규 확정 · 민규 콘솔 일 3개(Maps Static API 켜기·키 허용 API 추가·할당량)
- **시각 디자인·출시 준비 계획 추가 [제안](2026-12-07):** 계획에 시각 디자인이 통째로 없었음(이유는 `docs/ops/pitfalls-and-lessons.md`) → `5_구현계획.md` "시각 디자인 V"(V1~V7) + 프로젝트 스킬 `.claude/skills/시각디자인`. 풀스택 누락 검토(`docs/ops/풀스택_누락검토_2026-12-07.md`, 높음 2: 개인정보처리방침·오류 감시) → "출시 준비 L"(L1~L8). L1·L2 먼저(D-045), L3 DB 백업 앞당김(D-051), 나머지 차수·순서는 민규 결정 대기. 시안 v1(`설계/시안/v1_선택비교.html`) 뒤 민규 확정: 지금은 사진·별점 없이·사진 옵션 2개는 전환용으로 보존(D-047), 시각 방향 A+C·요소 16개 확정(D-048), 나머지 화면·상태 12가지 시안 `설계/시안/v2_전체화면.html` 민규 확인(2026-12-07), V1은 나중에 정하고 그때까지 웹(데스크톱) 먼저(민규)
- **R3 ✅(2026-12-07, 위임, 실제 Claude 시험 남음):** `RouteRequest.note`(정리 후 80자, 정리 전 400자 상한, 제어·서식 문자·URL 제거) → 사용자 메시지 안 `<user_note>` 데이터 블록(꺾쇠·전각 꺾쇠 이스케이프) + note 있을 때만 시스템 규칙 추가(없으면 예전 프롬프트 그대로), `prompt_version` r3-1, 소개에 note 6자 이상 조각이 있으면 템플릿 [제안], rec_log엔 `meta.note_len`만. 측정 `scripts/measure_note_injection.py`(가짜 14문장: 계약 위반·후보 밖·흔적 0). pytest 451·core 53·tsc·빌드. 이미지 `backend:r3-1` → api-00015-f9l(되돌릴 곳 api-00014-wnz), 프론트 재배포. 배포 확인(Claude 0회): 81자 → 422 "하고 싶은 것", cities 200. 실제 Claude 주입 시험(민규 승인, Haiku 14회 약 $0.01 추정): 주입 12문장 계약 위반 0·후보 밖 0·소개에 지시 흔적 0, 선호 2문장 반영 예(실내 40%/기준 27%, 야경 33%/기준 13%), 호출 실패 0
- **M1 병합(2026-12-07, 위임, 배포 대기):** `core/src/static-map.ts` `staticMapUrl`(S·1~7 핀, 도보 파랑·`transit_est` 주황 직선, POI 숨김, map_id 없음, 640x640 scale 2, 색은 라이브 지도와 공유), 입력·대기 화면 지도 숨김, 결과 화면 기본 정적 이미지, [상세 지도 보기] 때만 Maps JS(실패하면 정적 지도로 복귀), 이미지 실패면 버튼만. core 58·tsc·빌드, 로컬 Playwright로 maps/api/js 요청 0→버튼 뒤 1회·정적 이미지 추천당 1회 확인(구글 요청은 가로챔). **프론트 배포는 민규 콘솔 3단계(Maps Static API 켜기·브라우저 키 허용 API 추가·하루 300) 뒤** — 지금 켜져 있지 않음(gcloud 확인)
- **R4 ✅ 병합(2026-12-07, 위임, 실제 실행 남음):** `scripts/eval_quality.py`(사례 40 `tests/fixtures/eval_cases.json`, 결정적 검사·합계 검사 [제안]: 대체 ≤10%·AI 소개 비율 ≥50%·덜 알려진 곳 high≥low·시간창+15분, `--judge`/`--judge-live` LLM 심사, `--ops` rec_log 지연 p50/p95, `--blind` A/B 시트, 결과는 git 밖 `backend/eval_out/`, rec_log에 안 씀, 종료 코드 0/1/2). 가짜 실행 40사례 통과: 같은 조건 Jaccard 0.18·다른 조건 0.10·대체 0·AI 소개 1.00·덜 알려진 곳 high 0.45/low 0.18. pytest 485. **관찰:** 가짜 모드 반나절은 시간창 때문에 2곳만 남는 경우가 많음 → R5에서 이 틀로 확인. **남음:** 실제 실행(생성 Haiku 40~80회 약 $0.03~0.06 + 심사 Opus 최대 40회 약 $2 또는 Sonnet 약 $1) — 민규 승인
- **L1 확인(2026-12-07, DB 읽기만):** public 7테이블 모두 RLS 꺼짐·정책 0이지만 anon·authenticated에 SELECT·INSERT 권한 없음(Data API로 행 접근 불가), pg_graphql 없음, anon 실행 가능 함수 0. 다만 anon·authenticated에 TRUNCATE·TRIGGER·REFERENCES가 붙어 있고 postgres 기본 권한이 앞으로 만들 테이블에도 붙임. 서버 롤 postgres = bypassrls(RLS 켜도 서버 영향 없음, pg_dump 가능). 백업: 무료 플랜은 자동 백업 없음(공식 문서, Pro부터 매일) → L3에서 `db dump` 정기 내보내기. 수정: `schema.sql` 끝에 RLS 켜기·권한 회수·기본 권한 회수(테스트 `test_schema_locks_out_data_api_roles`) → 독립 검사 2회(낮음 3 반영 · 실제 ACL 기준 되돌리기 SQL·lock_timeout 5초) 뒤 **DB 적용 ✅(2026-12-07, 민규 승인)**: 7테이블 RLS 켜짐·정책 0, anon·authenticated 권한 0건, postgres 기본 권한만 남음. 확인: 배포 cities 200 · 매일 작업 200(쓰기 경로) · 바꾸기 200(rec_log 읽기). 되돌리기 SQL은 `schema.sql` L1 주석. 남은 선택: 대시보드 Data API 끄기(민규, supabase_admin 기본 권한까지 막음). L1 ✅
- **L2 ✅(2026-12-07, 위임, 백엔드만 배포):** JSON 구조화 로그(rec_id·Error Reporting 형식·비밀/note/Turnstile 토큰 가림, Cloud Run 접근 로그 끔), `/api/health/deep`(DB SELECT 1, 30초 재사용·4초 제한, 실패 503), 매일 작업 실패 `daily_job_failed`, 처리 안 된 예외 500 한 번 기록, 프론트 전역 오류 안내 띠. 병합 e440eaa(빠른 병합) → pytest 504·core 59·tsc·빌드 통과 → 이미지 `backend:l2-1` → api-00016-wlh(되돌릴 곳 api-00015-f9l). 배포 확인(Claude 0회): health·deep·cities 200, 로그 JSON. GCP 알림(민규 "GCP 내장 + 메일", 무료 구간): 메일 채널 + 가동 확인 `api-deep-health-7G4vhSu0Xtc`(5분마다, 실제 요청 200 확인) + 정책 2개(가동 실패 2곳 이상 5분 / api ERROR 이상 로그, 메일 1시간 1통). 시험 ERROR 로그 1줄 기록 → 메일 도착은 민규 확인 대기. 프론트(안내 띠)는 M1과 함께 Maps Static API 켠 뒤 배포
- **M1 ✅·L2 프론트 배포(2026-12-07):** 민규 콘솔 ①Maps Static API 켬 ②브라우저 키 허용 API에 Maps Static 추가(gcloud로 확인) ③하루 한도 300(서명·비서명 둘 다, REST로 확인) → 프론트 배포(버전 b07bc033, 번들 index-DxTodyJw.js, Cloud Run 주소·Turnstile·정적 지도·오류 안내 문구 포함 확인). 배포 주소 Referer로 정적 지도 1회 200 image/png. 알림 메일: 가동 확인 실패 메일 도착 확인(채널 동작), 오류 로그 시험 메일은 민규 확인 대기
- **R4 실제 평가 1회(2026-12-07, 민규 승인 "Sonnet 심사로 실행"):** `eval_quality.py --live --db --judge-live --judge-model sonnet` → `backend/eval_out/live1.json`(git 제외). 결정적 검사 40사례 모두 통과(지어낸 장소·개수·휴무·조건 위반 0, AI 대체 0), 다양성 Jaccard 같은 조건 0.20·다른 조건 0.11, 덜 알려진 곳 high 0.90·mid 0.82·low 0.44, AI 소개 비율 0.94. 심사(Sonnet, 소개 98개, 5점 만점): 사실 없음 4.53·근거 4.35·자연스러움 4.39·**하고 싶은 것 반영 2.82**(야경·디저트·사진 2점대), 2점 이하 11개(근거 없는 사실 4·하고 싶은 것 7·근거 1). 주입 사례 1개는 심사 응답 형식 오류로 못 매겨 스크립트 판정은 '미달'(종료 1) — 검사 미달이 아님. Claude 생성 41회 약 $0.018 + 심사 약 40회 약 $0.224 = 약 $0.24 → 실제 Claude 누계 약 150회·약 $0.43. 다음 개선 후보 [제안]: 소개에 하고 싶은 것 반영(R3 규칙 손보기), 근거 없는 사실 4개 원인 확인
- **D-049 정적 지도 확대·축소·이동 ✅ 배포(2026-12-07, 민규):** 하위 세션 m2-zoom(브랜치 claude/loving-borg-5d145c) → 병합 e538a11. `core/src/map-zoom.ts`(1~4배, 커서 기준 확대·이동·핀치, 테스트 7) + `web-vue/src/StaticMap.vue`(CSS transform, 휠·핀치·더블클릭·+/−, 드래그 시 회색 배경, 바뀌면 [위치 초기화]). 확인: core 66·tsc·빌드, 하위 세션 브라우저 확인(대체 이미지로 휠·드래그·버튼·초기화·터치·375px, 틀 크기 불변). 프론트 배포 f8b47fb7(index-dzpGsrBk.js). 미확인: 실제 구글 이미지 위 모습·실제 휴대폰 핀치(민규 확인)
- **D-052 결과 카드 → 지도 강조 ✅ 배포 (2026-12-07, 민규):** 이동 카드를 누르면 그 선만 진하게, 다른 선은 반투명, 그 선으로 확대. 장소 카드를 누르면 그 위치로 이동·확대(정적·라이브 모두). 같은 카드나 지도 밖을 누르면 해제. 라이브 지도에도 [위치 초기화]. 정적 지도는 바탕 이미지만 받고 핀·선은 SVG로 그림(구글 추가 호출 0). 확인: core 72·tsc·빌드, 로컬 브라우저(5175, 배포 Referer로 받은 바탕 이미지)에서 정적 지도 강조·이동·해제·초기화·Space 키. 프론트 배포(민규 "배포하고 확인해") 버전 82f88032(되돌릴 곳 1993d2ad, `npx wrangler rollback <버전>`) → 배포 주소에서 추천 1회(Claude 1회): 실제 바탕 이미지와 SVG 핀 위치 일치, 이동 카드 강조·확대, 카드 선택 채 [상세 지도 보기] → 그 선으로 확대·[위치 초기화] 보임 → 누르면 전체 보기·버튼 숨김, 장소 카드 이동, 지도 밖 클릭 해제, 드래그 뒤 버튼 보임 모두 확인. 실제 휴대폰은 미확인. 선택·호버 효과는 V에서 설계(5_구현계획 V 절)
- **순서 결정(2026-12-07, 민규 "R5 끝나고 개선"):** R4 실제 평가에서 가장 낮은 '하고 싶은 것 반영'(2.82/5)과 근거 없는 사실 4개 개선은 R5 뒤에 하고, 그때 R4 실제 평가를 한 번 더 돌려 비교한다(약 $0.24). 순서: R5 → 하고 싶은 것 반영 개선 → R1
- **R5 ✅ 배포(2026-12-07, 위임, DB 적재 전):** 1.2km 초과 구간 = 장소→역 도보 + 개찰·대기 5분 + 역간 전철(약 시속 33km) + 환승(같은 노선 0·다른 노선 6·모름 3분) + 역→장소 도보, 양 끝 1km 안 역 3곳씩 중 최소, 역이 없으면 옛 식. 역 데이터 D-050(Overture Base·OSM, 오사카 352곳) — DB `station` 표 없으면 같은 352곳 fixture. 하위 세션 r5-station(브랜치 claude/gracious-cray-61f6a7) → 병합 bff8e81(다른 세션 미커밋 ResultPanel과 겹쳐 plumbing 병합, 그 파일엔 R5 한 줄만 얹음). pytest 628·core 66·tsc·vue-tsc·빌드(깨끗한 임시 워크트리). 이미지 `backend:r5-1` → api-00017-jmr(되돌릴 곳 api-00016-wlh), 프론트 1993d2ad(index-B-qxT2il.js, /attributions에 © OpenStreetMap). 배포 확인(Claude 0회): deep·cities 200, 경고 로그 0. 계수 확인(오케스트레이터가 구글 지도 웹 10구간, 평일 19시 출발): 평균 오차 옛 식 5.3분 → 새 식 2.4분, 새 식은 평균 1.6분 길게(안전 쪽). 구글 Routes 대중교통은 일본 미지원(시험 1회 빈 응답, 무료). 남은 것: D-051 백업·복구 시험 → station 표 적재(DB 쓰기, 민규 승인), ODbL 4.6 대응(역 표 OSM 열 공개 또는 build_stations.py 공개 링크) 결정
- **D-051 백업·복구 시험 ✅(2026-12-07, 민규 "가: 이 PC에 PostgreSQL"·"너가 진행해줘"·PostGIS "Download it"):** 도구는 공식 zip(EDB PostgreSQL 17.12 바이너리 386MB + OSGeo PostGIS 3.7 번들 84MB)을 `C:/Users/lmg31/tools/pg17`에 풀어 씀(설치·서비스 없음, 폴더 삭제로 제거). 운영 DB(PostgreSQL 17.12, 19MB) `public` 스키마를 `pg_dump -Fc --no-owner --no-privileges`로 백업(읽기 전용) → `data/backup/public_20261207.dump`(55KB, git 제외). place_geo_cache·mymaps_row는 30일 규칙(D-025) 때문에 구조만. 로컬 시험 DB(5433, 이 PC만, 끝나고 삭제)에 `extensions` 스키마 + postgis·pgcrypto·uuid-ossp를 먼저 만들고 `pg_restore` → 행 수 운영과 같음(city 1·place 149·place_text 46·rec_log 48·rate_limit 12, 제외 2표 0), 좌표 있는 장소 69곳·평균 좌표 같음, RLS 7표 유지. 오류는 'public 스키마 이미 있음' 1건(무해). 정기 백업은 L3에서
- **R5 역 데이터 DB 적재 ✅(2026-12-07, 민규 "네, 적재해"):** `apply_schema.py`(station 표 생성, 나머지 IF NOT EXISTS) → `build_stations.py --dry-run` → `build_stations.py`: Overture release 2026-11-18.0, 받음 353·중복 1 → **station(osaka) 352행**(노선 있음 311·한국어 이름 351). 확인: 행 352, RLS 켜짐, anon·authenticated 권한 0. 서버는 fixture를 캐시하지 않아 재시작 없이 다음 요청부터 DB 표를 씀(코드 확인, 실제 요청은 유료라 안 함). 되돌리기: `DROP TABLE station`. R5 ✅
- **L1 DB 확인(2026-12-07, 읽기 전용 조회):** public 테이블 7개 모두 RLS 꺼짐이지만 anon·authenticated에 SELECT·INSERT·UPDATE·DELETE 권한이 없어 Data API(REST)로 읽히거나 써지지 않음(남은 권한 TRUNCATE·REFERENCES·TRIGGER·MAINTAIN은 REST로 못 씀), pg_graphql 없음, public 함수 anon 실행 0. 서버 롤 `postgres`는 테이블 소유자·bypassrls라 RLS를 켜도 서버 영향 없음. 앱은 Data API를 안 씀(직접 Postgres 연결) → **Data API 끔 ✅**(민규 요청, Claude가 Chrome 콘솔에서 끄고 "Data API disabled" 확인. 배포 `GET /api/cities` 200·0.19초로 서버 DB 조회 정상). 무료 요금제는 자동 백업을 받을 수 없음(Supabase 공식 FAQ) → L3 백업을 앞당길지 검토
- **크롤링 N1 진행 중(2026-12-07):** 실제 이용자 후기·계획표 수집(글·이미지) 설계 `참고자료/크롤링_루트체류_설계.md` 21절, 조각 표는 `단계/5_구현계획.md` "크롤링 N". 실제 검색·수집·이미지 읽기는 민규가 실행
- **다음 첫 작업:** M1 지도 가볍게(D-044, 민규 추가) + R4 평가 틀(파일 안 겹쳐 동시). L1·L2 먼저(D-045, 민규). L1 Supabase 노출·백업 콘솔 확인을 M1·R4와 함께(민규 확인, 열려 있으면 DB 변경·민규 승인), 그다음 L2 운영 감시(R5 앞, 민규 확인) 같은 main 폴더에서 다른 세션(지도 검토·시각 디자인)도 커밋하므로 병합 전 `git status`·`git diff --cached` 확인
- **마지막 업데이트:** 2026-12-07

## 단계 진행표
| # | 단계 | 문서 | 상태 | 끝났다의 기준 |
|---|---|---|---|---|
| 1 | 문제 정의 | `단계/1_문제정의.md` | ✅ | 문제 한 문장, 대상 사용자, 성공 기준 2~3개, 간판 기능 |
| 2 | 검증 | `단계/2_검증.md` | ✅ S-11은 조사로 "안 됨" 확인, 대안 있음 | Must 기능의 외부 API·약관이 "된다" 또는 대안 있음 + 지인 검증 1회 |
| 3 | MVP 범위 (피치) | `단계/3_피치.md` | ✅ D-021 | 피치 1장: 문제·투입량·해결 요소·빠질 구멍·안 할 것 |
| 4 | 설계 | `단계/4_설계.md` | ✅ D-026 | 거친 화면 흐름(브레드보드·스케치), 기술스택(결정기록에 이유), 데이터 모델, API 목록 |
| 5 | 구현 계획 | `단계/5_구현계획.md` | ✅ D-029 | 끝까지 동작하는 세로 조각 3~5개, 불확실한 것부터, 잘라낼 조각 ~표시 |

방식: Shape Up 소규모 배치 다듬기 + ADR (D-010, 점검 기준 `../docs/설계워크플로우_점검목록.md`)
상태: ⬜ 시작 전 · 🟡 진행 중 · ✅ 확정 · 🔁 재검토. 2단계 검증은 1단계 중에도 언제든 반나절 단위로 할 수 있다.

## 제약 (D-008)
- 마감: 1주일 (약 2026-12-13)은 목표. 범위는 줄이지 않고 최대로 설계 (D-016)
- 투입 시간: 하루 5시간 (총 약 35시간). 설계(1~4단계)에 쓰는 시간은 약 하루 이내 [제안]
- 비용: 설계·개발은 Claude 구독으로. API 크레딧 $100은 사이트 동작 시험 때만 쓴다 (지금은 유료 API 호출 금지). 지도·장소 API는 무료 구간만. $100이면 AI 추천 약 1,000회 이상 (S-09)
- 목적: 포트폴리오로 시작, 실제 운영까지 간다 (D-001) → 비용·약관은 처음부터 고려

## 열린 질문 (ID는 다시 쓰지 않는다. 답하면 ~~취소선~~ + D-번호)
- (지금 열린 질문 없음) · ~~Q-11~~ D-028 (여행 날짜 추가)
- ~~Q-01~~ D-006 · ~~Q-02~~ D-005 · ~~Q-05~~ D-001 · ~~Q-07~~ D-008 · ~~Q-04·Q-06·Q-08·Q-10~~ D-014 (Claude 판단 위임) · ~~Q-03·Q-09~~ D-015 (일본 도쿄·오사카, 한국인)

## 리스크 (ID 유지)
- **R-07** 1주일·약 35시간 안에 만들 수 있는 범위가 작음 → 3단계에서 "안 할 것"을 강하게 자른다
- **R-09** 구글 경로 API는 일본 대중교통을 안 줌 (확인됨, S-11) → 1차는 추정+구글 지도 링크, 2차 NAVITIME
- **R-10** 범위가 커서 1주 목표를 넘길 수 있음 → 구현 순서 1~4를 차례로, 각 단계가 끝까지 동작하게 (D-016)
- **R-06** 밀집도 데이터가 구글 공식 API에 없음 → MVP는 '덜 알려진 곳 우선'으로 대체 (D-014)
- **R-02** 구글 장소 데이터는 저장 금지·비구글 지도 표시 금지 → RAG 재료는 오픈 데이터로, 지도는 구글로 (S-10)
- **R-08** 오픈 장소 데이터엔 소개 글·영업시간·평점이 거의 없음 → 위키보이지 글 + 구글 실시간 보강으로 메움 (S-10)
- **R-11** 구글 영업시간 조회 비용(Enterprise 월 1,000건 무료면 추천 약 70~100회) → 최종 후보만 조회, 등급 확인
- **R-12** Overture 일본 장소는 위치 오류·중복이 많음 → 1차는 민규 저장 장소 + 위키보이지 중심, ~~Overture는 보조~~ → 카페·식당 후보 출처(D-032·D-040)
- ~~R-13 지도 권리~~ → D-039 완료
- ~~R-14 일정 초과~~ → D-033 날짜 계획 삭제(조각 순서·시간 상자로 관리)
- **R-05** 구글(Ask Maps 등)이 같은 기능을 직접 내놓을 가능성
- ~~R-01~~ D-006, ~~R-03 한국 길찾기·R-04 카카오 저장~~ D-012로 해당 없음

## 문서 사용 규칙
1. 같은 정보는 한 곳에만: 단계 상태는 위 진행표, 결정은 `결정기록.md`, 질문·리스크·검증은 ID(Q/R/S-xx, 재사용 금지)로 참조.
2. 확정은 민규만 한다. Claude 제안은 단계 문서에 [제안]으로 적는다.
3. 단계 문서는 그 단계에 들어갈 때 `단계/_템플릿.md`로 만든다. 맨 위 요약(5줄)은 늘 최신 결론.
4. 결정을 뒤집으면: 새 D-항목(옛 항목엔 "→ 대체됨") → 영향받는 단계를 🔁 → 그 단계 요약에 한 줄.
5. **작업을 마칠 때마다:** ① 단계 요약 ② 이 파일의 현재 상태·다음 할 일 ③ 확정이 있으면 D-항목.

## 폴더 지도
- `01_아이디어_목차.md` 아이디어 전체 목차 (1단계 확정 후 "남은 아이디어"로 줄인다)
- `결정기록.md` 확정 사항 · `단계/` 단계 문서 · `단계/_템플릿.md` 새 단계 문서 틀
- `참고자료/` 조사 원본 (기본으로 읽지 않음). `설계워크플로우_조사.md` = 왜 이 순서인지
