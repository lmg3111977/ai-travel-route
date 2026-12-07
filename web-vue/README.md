# web-vue

Vue 3 + Vite 화면. 화면과 무관한 로직은 모두 `core/`(`@ai-travel/core`)에 있고, 이 폴더는 화면만 맡는다(D-017).

**디자인 토큰(V4):** 색·글꼴·글자 크기 단계·간격·모서리·고정 크기의 원본은 `core/src/design-tokens.ts`이고, `src/tokens.css`는 같은 값의 CSS 변수다(`main.ts`가 불러옴). 값을 바꾸면 두 파일을 같이 바꾼다 — core 테스트(`design-tokens.test.ts`)가 두 파일이 같은지와 글자·배경 짝(`TEXT_PAIRS`)의 WCAG AA 4.5:1을 확인한다. 화면 파일에는 색 값을 직접 쓰지 않는다(`var(--color-…)`, 지도 SVG·`main.ts`는 core `color`). 글꼴은 시스템 글꼴뿐(웹폰트 없음). 배치: 넓은 화면은 지도 왼쪽·시간표 오른쪽 400px(`--size-panel`), 640px 이하는 지도 위 45%·시간표 아래. 터치 기기(`pointer: coarse`)에서는 길찾기 링크·카드 동작(구글 지도·바꾸기)·[본 장소 초기화]도 44px(버튼은 늘 44px, 출처 링크는 제외), `prefers-reduced-motion`이면 움직임을 끈다.
실행·빌드·배포 명령은 루트 `CLAUDE.md` "실행·검사 명령".

## 컴포넌트 ↔ core 함수 대응 (React 버전 `web-react/`를 만들 때 이 표대로 옮긴다)

| 화면(컴포넌트) | 하는 일 | 쓰는 core 함수·타입 |
|---|---|---|
| `main.ts` | 앱 시작, `tokens.css` 불러오기, 예상 못 한 오류 안내(L2, 빨간 띠 — 시안 v2 3번): `app.config.errorHandler`·`window` `error`(이 사이트 스크립트만)·`unhandledrejection`(스택에 이 사이트 주소가 있는 Error만) → Vue 밖에 안내 띠 한 번 + 콘솔 기록(서버로 안 보냄) | `CRASH_NOTICE`·`isOwnScriptError`·`isOwnRejection`(notices), `color`·`font`(design-tokens) |
| `App.vue` | 도시 목록, 스트림 열기(Turnstile 토큰 포함), 이벤트마다 상태 갱신, 화면 전환(조건 → 대기 → 결과), 결과 화면 지도(기본 정적 이미지, [상세 지도 보기] 때만 라이브 지도, D-044), 스트림 전 거절(403·429) 본문 읽기, 조건 완화 적용, [다시 추천](본 장소를 sessionStorage에 모아 `exclude_ids`로)·[다른 곳으로 바꾸기](`/api/routes/replace`, 늦게 온 옛 응답은 버림)·본 장소 초기화, `/attributions` 경로 나누기(라우터 없음), 결과 카드 강조 상태(`focus`, 같은 카드·지도 밖 클릭이면 해제, 새 추천·바꾸기 때 해제, D-052)와 라이브 지도 [위치 초기화], 마지막으로 바꿔 넣은 장소(`changedId`, 새 추천 때 비움), 대기 중 멈춤(`halted` = 연결 끊김·서버 시간 초과·서버 오류)이면 [다시 시도](= [다시 추천]과 같은 요청, Turnstile 토큰 필요) | `fetchCities`, `defaultTripDate`, `streamRoute`(+ `HttpError`·`StreamEndedError`), `initialRouteState`·`reduceRoute`(route-reducer), `staticMapUrl`·`staticOverlay`·`sameFocus`·`MapFocus`(static-map), `createMapRenderer`(+ `onMoved`·`focus`·`resetView`)·`drawState`, `ErrorBody`·`ErrorCode`·`CapKind`·`RelaxSuggestion`, `errorNotice`(멈춤 판정: 종류가 retry인지), `addSeen`·`loadSeen`·`saveSeen`·`replaceRoute`·`applyReplace`·`replaceErrorText`(replace) |
| `StaticMap.vue` | 결과 화면 정적 지도 이미지의 확대·축소·이동(D-049): 같은 이미지를 CSS transform으로만 키움(구글 재요청 없음). 휠(커서 기준)·핀치·더블클릭·+/− 버튼, 포인터 드래그(드러난 곳은 회색 배경), 배율·위치가 바뀌면 [위치 초기화](누르면 배율 1·위치 0). 더블클릭 2배·버튼 1.5배(틀 가운데 기준)는 컴포넌트 값. 핀·선은 이미지 위 SVG(같은 transform, 확대해도 화면 굵기 그대로). `focus`가 바뀌면 이동 카드는 그 선으로 확대하고 다른 선을 연하게, 장소 카드는 선 색은 그대로 두고 그 핀 둘레로 확대(D-052) | `zoomAt`·`panBy`·`pinchStep`·`wheelFactor`·`isInitialView`·`INITIAL_VIEW`·`fitBox`·`Point`(map-zoom), `staticOverlay`·`focusBox`·`MapFocus`·`StaticOverlay`·`STATIC_SIZE`·`WALK_COLOR`·`TRANSIT_COLOR`·`START_COLOR`(static-map), `color`(design-tokens) |
| `ConditionForm.vue` | 조건 입력(날짜·기간·출발 시각·지점·칩), 자유 입력 1줄 "하고 싶은 것"(선택, 글자 수 카운터·`maxlength`, [다시 추천] 때도 같은 값을 보냄) | `minTripDate`, `maxTripDate`, `clampStartTime`, `latestStartTime`, `NOTE_MAX`, `RouteRequest`·`City`·`Theme` |
| `WaitingPanel.vue` | 단계 진행 막대(D-048 ⑤ Carbon: 끝난 단계 검정·지금 파랑·멈춘 단계 빨강, 스트림 전 거절이면 숨김), 장소가 오는 대로 순서 번호 목록 + 다음 자리 회색 표시(⑥), 연결 끊김 오류 요약(⑮)과 [다시 시도], 오류·거절 안내(`NoticeBox`), 빠진 장소 | `STAGES`, `stageLabel`, `RouteState`, `RelaxForm` |
| `NoticeBox.vue` | 오류·거절 안내: 한도 초과(429 종류별 문구, 구글 한도는 hint로 구분)·사람 확인 실패(403)·후보 부족이면 조건 완화 버튼. 모양(D-048 ⑭⑮): 후보 부족은 파란 띠 "안내", 한도·확인 실패는 노란 띠, 다시 시도·입력 문제는 빨간 오류 요약 | `noticeFor`(`Notice`·`RelaxSuggestion`: 후보 부족일 때만 완화 제안을 붙임) |
| `TurnstileBox.vue` | Turnstile 위젯(`VITE_TURNSTILE_SITE_KEY`가 있을 때만). 토큰은 한 번만 쓰므로 조건 화면을 떠나면 지우고 돌아오면 새로 그림 | `renderTurnstile` |
| `AttributionsPage.vue` | `/attributions` 출처·라이선스(위키보이지 CC BY-SA 변경함, Overture 출처별·Foursquare NOTICE, 일관갤 지도 링크, Google, Turnstile). 맨 위 [← 루트로 돌아가기](시안 v2 1번) | 없음(문구만) |
| `ResultPanel.vue` | 세로 타임라인(D-048 ⑦⑧ NAVITIME: 시각 칸·노선 칸(흰 원 번호·출발 검은 사각, 도보 실선·추정 주황 점선)·내용), 머리 "오늘 루트 · N곳 · 시작–끝", 테마 스티커·배지·"휴무일 미확인" 태그(⑨), 장소 카드(소개·출처·"영업시간 미확인"·구글 지도 링크), 바꾼 장소는 옅은 파랑 + "변경함", AI 대체는 파란 안내 상자, 빠진 장소는 "뺀 곳" 안내 상자, 카드 호버 회색·선택 파란 테두리(정거장 원 채움·이동선 굵게)·키보드 포커스 검은 고리, 구간마다 길찾기 링크(전철 추정은 대중교통)와 "추정" 배지(구글 도보 실패로 직선 추정한 도보 구간 포함), 출처 문구, 카드별 [다른 곳으로 바꾸기]와 목록 아래 [다시 추천]·[조건 바꾸기]·[본 장소 초기화](App에 이벤트로 알림), 이동·장소 카드 클릭·Enter·Space로 지도 강조 알림(`focus`, 카드 안 링크·버튼은 제외, 선택 카드 표시, D-052) | `buildTimeline`(`TimelineRow`), `placeMapsUrl`, `sameFocus`, `Leg`·`MapFocus`·`RouteState` |

- 상태는 `reduceRoute`가 만든 `RouteState` 하나다. 컴포넌트는 그것을 읽기만 한다.
- 지도(D-044): 지도 칸은 결과 화면에만 있다(조건·대기 화면은 지도 없음, 페이지를 열기만 해서는 Maps JS 요청 0).
  - 기본은 `staticMapUrl(state, 출발 지점, { key })`가 만든 구글 Maps Static API 바탕 이미지 1장(핀·선 없음, POI 숨김, center·zoom은 모든 점이 들어가게 직접 계산). 핀(출발 = 검은 사각 "출발", 방문 순서 1~7 = 흰 원 + 파란 테두리, 고른 장소는 채움 — V6 노선도형)과 선(도보 폴리라인 파랑·`transit_est` 주황 점선)은 `staticOverlay`로 같은 좌표에 SVG로 그린다(D-052). 결과 상태가 바뀌면(바꾸기) 주소를 다시 만든다.
  - 결과 카드 강조(D-052): `ResultPanel`의 이동·장소 카드를 누르면 `focus`(`MapFocus`)가 바뀌고, 같은 카드를 다시 누르거나 지도 밖(`.map-wrap`과 `[data-focus]` 바깥)을 누르면 풀린다. 카드 안 링크·버튼은 강조를 바꾸지 않는다. 라이브 지도는 `renderer.focus()`, 전체 보기에서 벗어나면(`onMoved`) [위치 초기화](`renderer.resetView()`)가 보인다.
  - 정적 이미지는 `StaticMap.vue`로 확대(1~4배)·이동한다(D-049). 틀 크기는 그대로이고 이미지 transform만 바뀐다(이동 범위 제한 없음, 드러난 곳은 회색). 계산은 `transform-origin: 0 0`이 전제이고, 이 스타일과 `touch-action: none`(정적 이미지 틀 위 터치는 페이지를 스크롤하지 않음)은 `App.vue`의 `.static-map`·`.static-layer`(`transform-origin`은 여기)·`.zoom-ctl`·`.zoom-reset`(`.live`)·`[data-focus]`·`.selected`에 있다(React로 옮길 때 같이 옮긴다). 이미지 주소가 바뀌면(새 결과·바꾸기) 배율 1·위치 0으로 돌아간다. 브라우저 키가 없거나 이미지가 실패하면 이미지 없이 [상세 지도 보기] 버튼만 가운데에 보인다.
  - [상세 지도 보기]를 처음 누를 때만 `createMapRenderer`가 Maps JS를 불러오고 `drawState`로 도보 실선·추정 점선과 노선도형 핀(흰 원 번호·검은 사각 "출발", 정적 지도와 같은 모양)을 그린다. 바꾸기 뒤에도 `drawState`. 라이브 → 정적 되돌리기 버튼은 없다.
  - 새 추천([다시 추천] 포함)은 늘 정적 지도로 시작하고, 대기 중에는 라이브 지도에 그리지 않는다(이미 불러온 Maps JS는 다시 받지 않음).
  - 정적 이미지 `<img>`는 결과 화면에서만 만든다. 숨은 칸의 이미지도 브라우저가 받아 와서, 대기 중에 만들면 장소마다 이미지 요청(과금)이 생긴다.
- 화면 문구(단계명·배지·빠진 이유·출처 문구)는 컴포넌트에 있다. React로 옮길 때 같이 옮긴다. 오류·거절 안내 문구와 조건 완화 제안은 core `notices.ts`에 있다.
- Turnstile: 로컬 개발은 공개 테스트 사이트 키 `1x00000000000000000000AA`(항상 통과)를 빌드 환경변수로 넘기면 위젯이 보인다(PowerShell: `$env:VITE_TURNSTILE_SITE_KEY="1x00000000000000000000AA"; npm run dev`). 비면 위젯 없이 보내고, 로컬 백엔드는 `TURNSTILE_SECRET`이 비어 검사를 건너뛴다. 배포 빌드에는 실제 사이트 키가 꼭 있어야 한다(없으면 배포 서버가 403).
