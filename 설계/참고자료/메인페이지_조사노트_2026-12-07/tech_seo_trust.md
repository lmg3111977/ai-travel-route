# 메인 페이지(홈)의 기술·신뢰 제약 — Vue 3 + Vite SPA on Cloudflare Workers 정적 자산

조사일(접근일): 2026-12-07. 범위: 홈 화면에 필요한 것 + 홈 콘텐츠가 기존 루트·지도 기능으로 이어지는 방법(예시 루트 그림, 미리 채운 폼 링크). 출처 없는 내용은 "미확인/추정"으로 표시함.
조사 한계: searchadvisor.naver.com은 가져오기 도구가 막혀 원문 확인 못 함. Google Maps Service Specific Terms 본문은 페이지가 잘려 Static Maps 조항 원문 확인 못 함. law.go.kr 조문 본문도 로딩 안 됨(시행일 메타만 확인).

## 1. SEO(네이버·구글) — 클라이언트 렌더링 SPA가 색인되나, 무엇을 고를까

### Takeaway
구글은 JS를 렌더링하지만 서버 렌더링/프리렌더를 권장하고, 네이버 Yeti의 JS 실행 여부는 공식 원문으로 확인 못 했다(2차 출처는 "SSR 권장"이라 전함). 홈 한 장은 빌드 때 정적 HTML로 미리 만들어(prerender) 제목·설명·본문 텍스트·OG 태그가 첫 HTML에 들어 있게 하는 것이 가장 안전하다(추정, 근거는 아래).

### Cited Findings
- 구글 검색은 최신 Chromium으로 JS를 실행하지만, 먼저 크롤링한 뒤 렌더링 대기열에 넣는다. 200 상태 페이지만 대기열에 들어가고, 대기는 몇 초 이상 걸릴 수 있다. — [Google Search Central: JavaScript SEO basics](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics) (접근 2026-12-07)
- 같은 문서: 서버 측 렌더링이나 프리렌더링을 권장(사용자·크롤러 모두 빠르고, 모든 봇이 JS를 실행하지는 않음). 화면 전환은 History API로, `#/경로` 같은 fragment URL로 다른 내용을 띄우지 말 것. 링크는 `href` 있는 `<a>`. — 같은 출처
- 같은 문서: `<title>`·meta description은 JS로 바꿔도 되지만, `noindex`를 보면 렌더링을 건너뛸 수 있어 JS로 robots를 바꾸는 건 신뢰 못 함. canonical은 원래 HTML과 맞출 것. SPA의 soft 404는 404를 돌려주는 URL로 JS 리다이렉트하거나 JS로 `noindex`를 넣는다. — 같은 출처
- 구글 "동적 렌더링"은 임시방편(workaround)으로 분류돼 있다. — [Google: 동적 렌더링](https://developers.google.com/search/docs/crawling-indexing/javascript/dynamic-rendering?hl=ko) (검색 결과 요약으로만 확인, 접근 2026-12-07)
- 네이버 공식 가이드가 "로봇이 자바스크립트 실행 후 콘텐츠도 읽을 수 있도록 SSR 도입을 권장"한다는 내용은 2차 출처(블로그)로만 확인. — [inblog: 네이버 공식 SEO 가이드 정리](https://inblog.ai/ko/blog/naver-official-seo-guide) (2차, 접근 2026-12-07)
- Yeti는 네이버 크롤러이며 robots.txt `User-agent: Yeti`로 제어. — [Dark Visitors: Yeti](https://darkvisitors.com/agents/yeti) (3차, 접근 2026-12-07)

### Inferences
- 현재 배포(`not_found_handling=single-page-application`)는 모든 경로에 같은 `index.html`을 준다. 따라서 (1) 홈 메타·본문을 첫 HTML에 넣으려면 빌드 때 프리렌더가 필요하고, (2) 없는 경로도 200을 돌려주므로 구글 문서의 soft 404 대책(`/not-found` 리다이렉트 또는 `noindex`)이 필요하다(추정).
- 선택지(모두 추정, 각 도구 문서는 이번에 확인 못 함):
  - A. 홈만 정적 HTML로 프리렌더(vite-ssg 또는 빌드 후 프리렌더 스크립트). 결과 화면은 계속 SPA. 가장 작은 변경.
  - B. `index.html` 자체에 정적 마크업(히어로 문구·FAQ 텍스트·메타)을 직접 쓰고 Vue가 그 위에 마운트. 의존성 없음, 단 내용 이중 관리.
  - C. Workers 스크립트로 HTML 응답을 고쳐 메타 주입(HTMLRewriter 등). 공유 링크별 OG에 필요할 수 있음(3절). 정적 자산만 쓰던 구조에 코드가 생김.
- 홈은 구조가 정해진 콘텐츠(히어로·작동 방식·FAQ)라 A/B로 충분. 경로가 늘지 않으면 사이트맵은 홈 1개 + 정적 안내 페이지 정도(추정).
- 네이버 서치어드바이저 사이트 등록·사이트맵 제출·소유 확인(meta 태그 또는 HTML 파일)은 일반적 절차로 알려져 있으나 이번에 원문 확인 못 함 → 미확인.

### Gaps
- 네이버 Yeti의 JS 렌더링 여부·서치어드바이저 SPA 안내 원문(도메인 가져오기 차단). 민규가 https://searchadvisor.naver.com/guide 에서 직접 확인 필요.
- `*.workers.dev` 하위 도메인을 네이버 서치어드바이저에 등록할 수 있는지(소유 확인 방식) 미확인.
- vite-ssg / vite-plugin-prerender의 현재(2025~2026) 유지 상태·Vite 버전 호환 미확인.

## 2. 공유 — 카카오톡 미리보기, OG 태그, "이 루트 공유" 링크

### Takeaway
카카오 미리보기는 OG 태그를 읽고, 캐시가 남아 이미지 바꿀 땐 URL에 버전 파라미터를 붙이는 게 실무 표준이다. 루트별 미리보기를 원하면 루트마다 다른 OG를 서버가 HTML에 넣어야 하는데, 지금 구조(정적 자산 + SPA)로는 모든 링크가 홈 OG로 보인다(추정).

### Cited Findings
- 카카오는 OG 프로토콜로 페이지 정보를 읽고 내용을 고치지 않는다. 미리보기가 틀리면 og 태그 값을 확인. 이미지 5MB 초과 시 안 나옴. 캐시 삭제는 [도구] > [초기화 도구] > [OG 캐시]에 URL 입력. 웹 도메인 설정에 등록된 도메인만 링크에 쓸 수 있음. — [Kakao Developers: 메시지 템플릿 FAQ](https://developers.kakao.com/docs/ko/message-template/faq) (접근 2026-12-07)
- 권장 이미지 800×400(2:1), 허용 비율 밖이면 잘림; `og:image:width/height`로 표시 크기를 바꾸진 못했다는 사례. — [Kakao DevTalk: 미리보기 이미지 크기 문의](https://devtalk.kakao.com/t/url/30286), [DevTalk: 800x400인데 잘림](https://devtalk.kakao.com/t/og-image-800x400/147559) (공식 포럼 답변, 공식 문서 아님, 접근 2026-12-07)
- 같은 URL은 최소 1시간 캐시, 이미지는 이미지 URL 기준 카카오 서버에 몇 시간 + 사용자 기기에도 따로 캐시. og:image 경로에 `?v=1` 같은 버전 파라미터 권장. 끝 슬래시 유무가 다른 캐시로 처리된 사례. 디버거와 실제 채팅방 결과가 다를 수 있음. — [DevTalk: 스크랩 체크리스트](https://devtalk.kakao.com/t/scrap-url/116202), [DevTalk: 슬래시 유무](https://devtalk.kakao.com/t/url-og/151203), [DevTalk: OG 이미지 변경 후 기존 노출](https://devtalk.kakao.com/t/og/151262) (포럼, 접근 2026-12-07)

### Inferences
- 카카오 스크랩 서버가 JS를 실행하지 않는다는 공식 문구는 못 찾음(미확인). 실무상 OG는 첫 HTML에 있어야 한다고 보는 게 안전(추정) → 홈 OG는 1절 A/B로 해결.
- 홈 OG 이미지: 800×400 PNG/JPG, 5MB 훨씬 아래, 파일명에 버전(`og-home.v1.png`)을 넣어 캐시 문제 회피. canonical URL은 끝 슬래시 형태 하나로 고정(추정).
- "루트 공유" 링크 설계 제약(추정):
  - 구글 데이터 규칙상 영구 저장은 place_id만(프로젝트 D-025, D-038). 그래서 공유 링크는 `rec_id` 또는 `place_id` 순서만 담고, 열 때 다시 조회해 그리는 방식이 맞다. 장소 이름·좌표·경로 결과를 링크·OG 이미지에 박으면 그 자체가 구글 콘텐츠 저장이 될 수 있음.
  - 루트별 OG(제목 "오사카 하루 루트: ○○→○○")를 보이려면 Workers 스크립트가 공유 URL 요청에서 메타를 주입해야 함(1절 C). 장소 이름이 우리 DB(위키보야지·Overture·내 지도 출처) 이름이면 문제 적고, 구글 displayName이면 쓰면 안 됨(D-038).
  - 최소안: 공유 링크는 홈과 같은 일반 OG("AI가 짠 오사카 하루 루트")를 쓰고, 열면 SPA가 루트를 다시 불러옴. 루트별 미리보기는 나중(~).
- 카카오 공유 SDK(JS)는 앱 키·웹 도메인 등록이 필요(FAQ에 도메인 등록 언급). 단순 링크 복사 + OS 공유(Web Share API)로 시작하면 SDK 없이 가능(추정).
- 홈 → 기능 연결: 예시 루트·추천 루트 카드는 "미리 채운 폼" 링크(`/?area=namba&mood=food` 같은 쿼리)로 폼 상태를 채우고, 실제 생성은 사용자가 버튼을 눌러야 시작하게(Turnstile·일일 상한 15회 보호). 쿼리에 개인정보는 넣지 않음(추정·설계 제안).

### Gaps
- 카카오 메시지 템플릿 문서의 이미지 제약(최소 크기·비율) 원문 미확인(FAQ가 그 문서를 가리킴).
- 카카오 공유 SDK 현재 버전·초기화 방법 미확인.
- Cloudflare Workers 정적 자산에서 특정 경로만 스크립트를 먼저 타게 하는 설정(`run_worker_first` 등) 원문 미확인.

## 3. 성능 — Core Web Vitals, 폰트, Turnstile, 예시 지도 이미지

### Takeaway
목표는 LCP ≤2.5초·INP ≤200ms·CLS ≤0.1(75번째 백분위, 모바일·데스크톱 따로). 홈은 시스템 폰트·SVG·정적 텍스트로 이 기준은 어렵지 않고, Turnstile은 폼에서만 explicit 렌더링 + execute 모드로 늦추는 게 맞다. 예시 지도는 구글 Static Maps 이미지를 미리 받아 두는 대신 우리 SVG 선 지도로 그리는 쪽이 약관 위험이 적다(조항 원문은 미확인).

### Cited Findings
- 좋음 기준: LCP 2.5초 이하, INP 200ms 이하, CLS 0.1 이하. 75번째 백분위로 측정, 모바일·데스크톱 구분, 셋 다 맞아야 통과. 문서 최종 수정 2024-10-31. — [web.dev: Web Vitals](https://web.dev/articles/vitals) (접근 2026-12-07)
- Turnstile: explicit 렌더링(`render=explicit`, `turnstile.render()` 직접 호출)은 SPA·나중에 생기는 폼에 맞음. `execution: 'execute'`면 위젯은 그려도 `turnstile.execute()`를 부를 때까지 챌린지를 시작 안 함. 토큰 유효 300초, 한 번만 검증 가능, 서버 siteverify 필수. 스크립트는 "가능한 한 일찍" 실행하라고 권장. `api.js`를 프록시·캐시하면 업데이트 때 깨짐. — [Cloudflare Turnstile: Client-side rendering](https://developers.cloudflare.com/turnstile/get-started/client-side-rendering/) (접근 2026-12-07)
- 기본 동작은 위젯이 그려질 때 토큰을 받음(보이지 않는 모드도). — [Cloudflare Turnstile: Widget configurations](https://developers.cloudflare.com/turnstile/concepts/appearance-modes/) (검색 요약, 접근 2026-12-07)
- 구글 일반 원칙: 약관이 명시적으로 허용한 경우 말고는 콘텐츠를 pre-fetch·색인·저장·캐시하면 안 됨. place_id는 예외로 저장 가능. — [Google Maps Platform: Map Tiles API Policies](https://developers.google.com/maps/documentation/tile/policies) (검색 요약으로 확인, Static Maps 문서 아님, 접근 2026-12-07)
- Service Specific Terms에서 place_id(Places·Directions·Routes 등) 캐시 허용, 일부 API는 좌표 30일 임시 캐시 허용. Static Maps 이미지에 대한 별도 허용 조항은 검색에서 찾지 못함. — [Google Maps Platform Service Specific Terms(2025-06-04 보관본)](https://cloud.google.com/archive/maps-platform/terms/maps-service-terms-20250604) (검색 요약, 본문 가져오기 실패, 접근 2026-12-07)

### Inferences
- Turnstile과 "가능한 한 일찍" 권장의 충돌: 토큰은 300초면 만료되고 1회용이라, 홈 첫 화면에서 받아 두면 폼 작성이 5분 넘을 때 어차피 다시 받아야 함. 그래서 홈 진입 시 스크립트만(또는 폼이 화면에 들어올 때) 불러오고, 제출 버튼에서 `execute()` → 토큰 → 요청 순서가 LCP·INP 영향과 만료 문제를 함께 줄임(추정). 스크립트를 우리 번들에 넣거나 Workers로 캐시하면 안 됨(위 원문).
- Static Maps 이미지를 빌드 때 받아 `dist/`에 넣는 건 "pre-fetch·저장"에 해당할 가능성이 큼(추정, 조항 원문 미확인). 홈 예시 지도는:
  - SVG 선 지도(점·선·번호, 실제 지도 타일 없음)를 우리가 그림 → 구글 콘텐츠가 아님. 단 좌표를 구글에서 받은 값(30일 캐시, D-025)으로 쓰면 영구 정적 파일에 구글 좌표를 굳히는 셈이 됨 → 좌표는 Overture·위키보야지·OSM 등 비구글 출처, 또는 정확한 좌표 없는 도식(“난바 → 도톤보리 → 구로몬” 순서 그림)으로 그림(추정).
  - 또는 결과 화면처럼 Static Maps URL을 런타임에 `<img>`로 부름(저장 아님). 대신 홈 방문마다 정적 지도 로드가 쿼터(하루 300 제안값)를 씀 + 키가 HTML에 노출(브라우저 키 리퍼러 제한 필요). 홈에는 비추천(추정).
- 폰트: 시스템 폰트(Apple SD Gothic Neo·Malgun Gothic 등)만 쓰면 웹폰트 다운로드·FOIT가 없어 LCP·CLS에 유리(추정, 측정 없음). 이미지·지도 영역은 `width/height` 또는 `aspect-ratio`로 자리를 미리 잡아 CLS 방지(일반 원칙, 원문 미확인).
- 측정은 배포 후 PageSpeed Insights/Lighthouse로 전후 비교 필요(전역 지침의 성능 측정 규칙).

### Gaps
- Maps Static API 캐시·저장 조항 원문(현재판) — https://cloud.google.com/maps-platform/terms/maps-service-terms 에서 "Maps Static" 절을 직접 확인 필요.
- OSM 데이터로 SVG를 그릴 때 ODbL 표기 의무 세부 미확인.
- 한국 모바일 환경 기준의 페이지 무게 예산(KB) 공식 수치는 찾지 못함.

## 4. AI 결과 신뢰 표시 + 하단 법적 페이지

### Takeaway
개인정보 처리방침은 "개인정보처리자"면 공개 의무가 있고(미공개 과태료 1천만 원 이하, 2차 출처), 우리 서비스는 로그인이 없어도 IP를 해시해 저장·rec_log를 남기므로 해당 여부를 보수적으로 "해당"으로 보고 간단한 처리방침을 두는 게 안전하다(추정). 사업자 정보 표시는 유료 판매가 없으면 필요 근거를 찾지 못했다(미확인).

### Cited Findings
- 개인정보 보호법 현재판 시행일 2026-09-11(법률 제21445호, 2026-03-10 일부개정). — [국가법령정보센터: 개인정보 보호법](https://www.law.go.kr/법령/개인정보보호법) (메타만 확인, 조문 본문 로딩 실패, 접근 2026-12-07)
- 처리방침을 정하지 않거나 공개하지 않으면 1천만 원 이하 과태료. 홈페이지에 지속 게재하는 방식으로 공개. — [위키독스: 개인정보 처리방침 공개](https://wikidocs.net/230549), [IT위키: 개인정보 보호법 제30조](https://itwiki.kr/w/개인정보 보호법 제30조) (2차, 접근 2026-12-07)
- 제30조의2에 따라 개인정보보호위원회가 처리방침을 평가(적정성·가독성·접근성)하고 개선 권고할 수 있음. — [보안뉴스](https://m.boannews.com/html/detail.html?idx=130578) (언론, 접근 2026-12-07)

### Inferences
- "개인정보처리자"는 업무 목적으로 개인정보파일을 운용하는 공공기관·법인·단체·개인을 포함하는 것으로 알려져 있음(조문 원문 이번에 확인 못 함 → 미확인). 비영리·개인이라 해서 면제라는 근거는 못 찾음.
- 우리 서비스가 다루는 것: IP의 HMAC 해시(속도 제한용), rec_log(요청 조건·결과), 사용자가 쓰는 메모(note, 로그에서는 가림), Turnstile(Cloudflare로 데이터 전송), 구글 지도 JS/Static(브라우저가 구글에 직접 요청). 해시된 IP가 개인정보인지(가명정보 여부)는 법률 판단이라 미확인. 처리방침에 수집 항목·목적·보유 기간(rate_limit 정리 주기·rec_log 기간)·국외 이전(Cloudflare·Google·Anthropic·Supabase 도쿄)을 적는 형태가 안전(추정).
- 하단 링크 최소 구성(추정): 개인정보 처리방침, 이용 안내/면책("AI가 만든 추천이며 영업시간·휴무는 방문 전 확인 필요"), 데이터 출처 표기(Google Maps 로고·저작권은 지도 위에 그대로, 위키보야지 CC BY-SA, Overture 라이선스 표기), 문의 연락처. 사업자 정보는 판매가 없으면 생략 가능(근거 미확인 — 전자상거래법상 통신판매업자 표시 의무는 판매 행위에 붙는 것으로 알려짐, 원문 미확인).
- AI 신뢰 표시(추정, 공식 근거 아님): 홈에 "어떻게 만드나요" 절로 ① 장소 후보는 우리가 고른 목록(124곳)에서만 ② AI는 순서·조합만 고름(지어낸 장소 0, S3 측정) ③ 영업 여부는 구글에서 실시간 확인, 그래도 "방문 전 확인 필요" 배지. 측정 숫자(지어낸 ID 0 등)를 홈에 쓰려면 같은 조건 재측정 근거가 있어야 함.

### Gaps
- 개인정보 보호법 제2조 제5호·제30조 조문 원문(law.go.kr 본문 로딩 실패).
- 개인정보보호위원회의 "개인정보 처리방침 작성지침"(최신판) 미확인 — https://www.pipc.go.kr 에서 확인 필요.
- 비영리 포트폴리오 서비스의 사업자 정보 표시 의무 공식 근거 미확인.
- 다른 AI 여행 플래너가 출처·면책을 어떻게 보여 주는지 사례 조사 못 함(도구 호출 한도).

## 5. 접근성 — WCAG 2.2 AA 홈 빠른 목록

### Takeaway
WCAG 2.2(2023-10-05 권고안)는 9개 기준을 추가했고, 홈에 바로 걸리는 AA 기준은 포커스 가림 금지(2.4.11), 드래그 대체(2.5.7), 터치 대상 24×24 CSS px(2.5.8)다.

### Cited Findings
- 2.4.11 Focus Not Obscured (Minimum, AA): 포커스 받은 요소가 작성자 콘텐츠(고정 헤더·쿠키 배너 등)에 완전히 가려지면 안 됨. — [W3C: What's New in WCAG 2.2](https://www.w3.org/WAI/standards-guidelines/wcag/new-in-22/) (접근 2026-12-07)
- 2.5.7 Dragging Movements (AA): 드래그 기능은 한 번 클릭/탭으로도 가능해야 함. 2.5.8 Target Size (Minimum, AA): 포인터 대상 24×24 CSS px 이상 또는 간격 확보. 3.2.6 Consistent Help (A): 반복되는 도움 수단은 같은 순서. 3.3.7 Redundant Entry (A): 이미 입력한 정보는 다시 치게 하지 않음. 3.3.8 Accessible Authentication (AA). 4.1.1 Parsing 삭제. 2.0·2.1 기준은 그대로. — 같은 출처

### Inferences
- 홈에 적용(추정): 고정 상단바가 있으면 `scroll-padding-top`으로 포커스 가림 방지(2.4.11); 지도 확대·이동(D-049)은 버튼 대안 제공(2.5.7); 칩·태그 버튼 최소 24px(모바일은 44px 권장 관행, 근거 미확인); 홈 예시 루트 → 폼 미리 채우기는 3.3.7과 맞음; SVG 예시 지도는 `role="img"` + 순서를 글로 적은 대체 텍스트; FAQ는 `<details>/<summary>` 또는 버튼+`aria-expanded`; 대비 4.5:1(본문)·3:1(큰 글자·UI)은 2.1부터 있던 기준(이번에 원문 재확인 안 함); `<html lang="ko">`.
- Turnstile 위젯 자체의 접근성은 Cloudflare 몫이지만, execute 모드로 숨기면 사용자에게 보이는 체크 단계가 줄어 3.3.8 부담도 줄어듦(추정).

### Gaps
- 한국 KWCAG 2.2(국가표준) 적용 의무(민간 비영리) 미확인.
