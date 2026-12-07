# web-vue

Vue 3 + Vite 화면. 화면과 무관한 로직은 모두 `core/`(`@ai-travel/core`)에 있고, 이 폴더는 화면만 맡는다(D-017).
실행·빌드·배포 명령은 루트 `CLAUDE.md` "실행·검사 명령".

## 컴포넌트 ↔ core 함수 대응 (React 버전 `web-react/`를 만들 때 이 표대로 옮긴다)

| 화면(컴포넌트) | 하는 일 | 쓰는 core 함수·타입 |
|---|---|---|
| `App.vue` | 도시 목록, 스트림 열기(Turnstile 토큰 포함), 이벤트마다 상태 갱신·지도 갱신, 화면 전환(조건 → 대기 → 결과), 스트림 전 거절(403·429) 본문 읽기, 조건 완화 적용, [다시 추천](본 장소를 sessionStorage에 모아 `exclude_ids`로)·[다른 곳으로 바꾸기](`/api/routes/replace`, 늦게 온 옛 응답은 버림)·본 장소 초기화, `/attributions` 경로 나누기(라우터 없음) | `fetchCities`, `defaultTripDate`, `streamRoute`(+ `HttpError`·`StreamEndedError`), `initialRouteState`·`reduceRoute`(route-reducer), `createMapRenderer`(`addPlace`·`removePlace`·`showRoute`·`clear`), `legPaths`, `ErrorBody`·`ErrorCode`·`RelaxSuggestion`, `addSeen`·`loadSeen`·`saveSeen`·`replaceRoute`·`applyReplace`·`replaceErrorText`(replace) |
| `ConditionForm.vue` | 조건 입력(날짜·기간·출발 시각·지점·칩), 자유 입력 1줄 "하고 싶은 것"(선택, 글자 수 카운터·`maxlength`, [다시 추천] 때도 같은 값을 보냄) | `minTripDate`, `maxTripDate`, `clampStartTime`, `latestStartTime`, `NOTE_MAX`, `RouteRequest`·`City`·`Theme` |
| `WaitingPanel.vue` | 단계 표시, 핀이 오는 대로 장소 목록, 오류·거절 안내(`NoticeBox`), 빠진 장소 | `STAGES`, `stageLabel`, `RouteState`, `RelaxForm` |
| `NoticeBox.vue` | 오류·거절 안내: 한도 초과(429 종류별 문구, 구글 한도는 hint로 구분)·사람 확인 실패(403)·후보 부족이면 조건 완화 버튼 | `errorNotice`(`Notice`), `relaxSuggestions` |
| `TurnstileBox.vue` | Turnstile 위젯(`VITE_TURNSTILE_SITE_KEY`가 있을 때만). 토큰은 한 번만 쓰므로 조건 화면을 떠나면 지우고 돌아오면 새로 그림 | `renderTurnstile` |
| `AttributionsPage.vue` | `/attributions` 출처·라이선스(위키보이지 CC BY-SA 변경함, Overture 출처별·Foursquare NOTICE, 일관갤 지도 링크, Google) | 없음(문구만) |
| `ResultPanel.vue` | 타임라인(출발·이동·장소), 장소 카드(소개·출처·"영업시간 미확인"·구글 지도 링크), 구간마다 길찾기 링크(전철 추정은 대중교통)와 "추정" 배지(구글 도보 실패로 직선 추정한 도보 구간 포함), 빠진 장소, AI 대체 표시, 출처 문구, 카드별 [다른 곳으로 바꾸기]·[다시 추천] 버튼(App에 이벤트로 알림) | `buildTimeline`(`TimelineRow`), `placeMapsUrl`, `Leg`·`RouteState` |

- 상태는 `reduceRoute`가 만든 `RouteState` 하나다. 컴포넌트는 그것을 읽기만 한다.
- 지도는 `createMapRenderer`가 구글 지도 JS를 직접 다룬다(Vue·React 공통). 화면은 이벤트에 맞춰 메서드만 부른다:
  `place` → `addPlace`, `place_removed` → `removePlace`, `route` → `showRoute(legPaths(legs, places, 출발 지점), order, 출발 지점)`.
- 화면 문구(단계명·배지·빠진 이유·출처 문구)는 컴포넌트에 있다. React로 옮길 때 같이 옮긴다. 오류·거절 안내 문구와 조건 완화 제안은 core `notices.ts`에 있다.
- Turnstile: 로컬 개발은 공개 테스트 사이트 키 `1x00000000000000000000AA`(항상 통과)를 빌드 환경변수로 넘기면 위젯이 보인다(PowerShell: `$env:VITE_TURNSTILE_SITE_KEY="1x00000000000000000000AA"; npm run dev`). 비면 위젯 없이 보내고, 로컬 백엔드는 `TURNSTILE_SECRET`이 비어 검사를 건너뛴다. 배포 빌드에는 실제 사이트 키가 꼭 있어야 한다(없으면 배포 서버가 403).
