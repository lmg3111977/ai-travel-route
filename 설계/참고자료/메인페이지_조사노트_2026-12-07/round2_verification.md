# 2차 검증: 메인 페이지 재설계에서 1차 조사가 "미확인"으로 남긴 6가지

접근일: 모두 2026-12-07. 방법: WebFetch가 사용량 한도로 막혀서 curl로 원문 HTML·공개 JSON을 직접 받아 텍스트로 바꿔 읽었다(네이버 서치어드바이저는 화면이 JS라 사이트가 쓰는 공개 API `searchadvisor.naver.com/api/post/find/<문서id>`로 본문을 읽음). 인용은 원문 그대로이고, 짧게 잘랐다.

## 1. Google Maps Platform 약관: 예시 루트용 Static Map 이미지를 미리 받아 빌드에 넣어도 되나? 비구글 SVG 도식 지도를 같은 사이트에 둬도 되나?

### Takeaway
**미리 받아 저장하면 안 된다.** 약관 3.2.3(a)는 Google Maps Content의 "pre-fetch, index, store"를 금지한다. (b)는 Service Specific Terms가 명시적으로 허용할 때만 캐시를 허용하는데, 현행 Service Specific Terms에는 Maps Static API 절이 아예 없다. 그래서 정적 지도는 방문 때 실시간으로 불러야 한다. 비구글 SVG 지도는 약관이 금지하지 않는다. 다만 구글 지도 서비스를 비구글 지도와 "with or near"(함께 또는 가까이) 쓰면 안 된다는 3.2.3(e)가 있으므로, **같은 화면에 섞거나 서로 링크하지 않아야 한다.**

### Cited Findings
- 3.2.3(a) No Scraping: "Customer will not: (i) pre-fetch, index, store, reshare, or rehost Google Maps Content outside the services; (ii) bulk download Google Maps tiles…" — [Google Maps Platform Terms of Service](https://cloud.google.com/maps-platform/terms) (접근 2026-12-07, 이전 판 목록 맨 앞이 "Last modified August 26, 2026")
- 3.2.3(b) No Caching: "Customer will not cache Google Maps Content except as expressly permitted under the Maps Service Specific Terms." — 같은 출처
- 현행 Service Specific Terms의 일반 조항 3 "Google ID Caching"은 place_id(Places·Directions·Geolocation·Routes), Street View Static의 pano_ID, Aerial View의 video_ID 캐시만 허용한다. API별 절 목록(Address Validation, Air Quality, Directions, Distance Matrix, Geocoding, Geolocation, Maps Datasets, Maps SDK, Navigation, Places, Pollen, Roads, Route Optimization, Routes, Solar, Weather 등)에는 **"Maps Static API" 절이 없고**, 페이지 전체에서 "Static"은 "Street View Static API" 한 번만 나온다. — [Google Maps Platform Service Specific Terms](https://cloud.google.com/maps-platform/terms/maps-service-terms) (접근 2026-12-07, 이전 판 목록 맨 앞 "Last modified November 24, 2026")
- Maps Static API는 "Google Maps Core Services" 목록에 들어 있다(목록에 "Maps Static API"가 명시됨). — [Google Maps Platform Core Services 목록](https://cloud.google.com/maps-platform/terms/maps-services/) (접근 2026-12-07)
- 3.2.3(e) No Use With Non-Google Maps: "Customer will not use the Google Maps Core Services with or near a non-Google Map in a Customer Application. For example, … (i) display or use Places content on a non-Google Map, … (iii) link a Google Map to non-Google Maps Content or a non-Google Map." — [ToS](https://cloud.google.com/maps-platform/terms)
- 3.2.3(c) No Creating Content From Google Maps Content: 예시로 "(iv) use latitude/longitude values from the Places API as an input for point-in-polygon analysis"를 든다. — 같은 출처
- 3.2.2(a): 앱 이용약관에 "the Customer Application includes Google Maps features and content"를 알리고, Google 약관을 따른다고 적어야 한다. — 같은 출처
- Maps Static 문서에 별도 policies 페이지는 없다(`/maps/documentation/maps-static/policies`가 404). 사용·요금 문서는 서명 없는 요청의 쿼터 제한과 최대 640×640을 말하고, 사용 범위는 ToS의 License Restrictions를 보라고 한다. — [Maps Static API Usage and Billing](https://developers.google.com/maps/documentation/maps-static/usage-and-billing) (Last updated 2026-11-19, 접근 2026-12-07)

### Inferences
- 빌드 때 Static Map PNG를 받아 `dist/`에 넣는 것은 (a)의 "pre-fetch … store … rehost"에 그대로 해당한다. Static Maps에는 캐시 예외도 없다 → **불가**(직접 근거 있는 추정).
- 홈에서 구글 정적 지도를 쓰려면 결과 화면처럼 런타임 `<img src=staticmap URL>`로만 쓴다. 방문마다 쿼터를 쓴다.
- 비구글 SVG 도식은 허용된다(금지 조항 없음). 다만 (e) 때문에 아래를 지킨다(추정, "near"의 범위가 정의되지 않음):
  - 홈의 SVG 도식과 구글 지도(Static/JS)를 한 화면에 함께 두지 않는다.
  - SVG 위에 구글 Places 데이터(이름·평점 등)를 올리지 않는다. 이름은 우리 DB(위키보야지·Overture·내 지도) 것만 쓴다.
  - SVG 카드를 누르면 구글 지도가 있는 결과 화면으로 가는 흐름은 "link a Google Map to … a non-Google Map"에 걸리는지 애매하다. 보수적으로는 SVG 카드에서 바로 구글 지도로 가지 않고, "이 조건으로 루트 만들기"(새 요청) 버튼을 두는 편이 안전하다.
- SVG 좌표는 구글 좌표(30일 캐시)를 쓰면 안 된다. Overture·위키보야지 좌표를 써야 한다. 1차 노트의 판단이 (a)·(c)로 뒷받침된다.

### Gaps
- "near"의 범위(같은 페이지의 다른 섹션, 다른 라우트)는 약관에 정의가 없다 → 미확인. 확실히 하려면 구글 지원에 문의해야 한다.
- EEA용 약관은 별도인데(Service Specific Terms 서두에 명시), 우리 결제 계정 주소가 EEA 밖이라고 가정했다.

## 2. 네이버 서치어드바이저: JS·SPA 렌더링, robots, 사이트맵, 메타 태그. Yeti가 JS를 렌더링하나?

### Takeaway
**Yeti는 JS를 렌더링한다(공식 확인).** 다만 스크립트를 따로 수집해 두었다가 **재방문할 때** 렌더링하는 2단계 방식이다. 네이버는 SPA라도 "HTML의 주요 영역"은 SSR로 만들라고 권장한다. fragment(#) URL은 잘라 버리므로 경로형 URL을 써야 한다. 사이트 소유 확인은 meta 태그 또는 HTML 파일로 한다. 사이트맵은 소유 확인된 도메인만, 10MB·5만 URL 이하.

### Cited Findings
- "네이버 웹사이트 검색에서도 이러한 트렌드를 고려하여 SPA 기반으로 제작된 사이트의 수집 및 색인을 지원하고 있습니다." / "SPA 사이트라도 HTML의 주요 영역 생성은 검색로봇이 잘 인식할 수 있도록 서버에서 렌더링 (Server Side Rendering)을 처리하는 것을 권장합니다." — [네이버 서치어드바이저 "자바스크립트 검색 최적화"](https://searchadvisor.naver.com/guide/seo-advanced-javascript) (문서 수정 2025-02-10, 접근 2026-12-07, API로 본문 확인)
- 렌더링 절차: "2. 자바스크립트가 수집되어 있지 않으면 정적인 HTML의 내용을 먼저 수집/분석하여 색인 처리합니다." → 스크립트는 따로 수집해 렌더링 서버에 저장 → "4. 검색로봇이 해당 페이지를 재 방문할 때 확보된 자바 스크립트가 있다면 해당 스크립트를 포함하여 HTML을 렌더링" — 같은 출처
- 같은 문서: JS URL에 timestamp·hash를 넣어 최신성을 강제하는 방식은 "권장하지 않습니다". — 같은 출처
- fragment: "네이버 검색로봇은 수집 대상 URL 을 해석하는 과정에서 fragment 부분을 제거합니다." SPA의 #·#! URL은 permalink로 바꾸라고 한다. — 같은 출처
- 렌더링용 UA 예: "…(KHTML, like Gecko; compatible; Yeti/1.1; +https://naver.me/spd) Chrome/W.X.Y.Z Safari/537.36" — 같은 출처
- 수집 우선순위와 색인 규모에 한계가 있어 "이미 수집이 되었더라도 색인 및 검색 노출을 보장하지는 않습니다." — 같은 출처
- robots.txt: 루트에 text/plain으로 둔다. 없으면 모두 허용으로 본다. 5xx는 "'모두 허용하지 않음'으로 해석". "HTML 및 JavaScript를 통한 redirection은 해석되지 않으므로 주의". JS·CSS 경로도 수집을 허용하라고 한다. `Sitemap:` 줄로 사이트맵 위치를 알린다. — [robots.txt 설정하기](https://searchadvisor.naver.com/guide/seo-basic-robots) (수정 2025-10-14, 접근 2026-12-07)
- 사이트 등록은 "호스트 단위만 지원"한다(예: blog.mysite.com O, mysite.com/myid X). "사이트의 소유 확인은 HTML의 meta 태그를 활용하는 방법 혹은 HTML 파일 업로드를 통해서 진행". 메인 페이지가 JS나 meta refresh로 redirect되면 소유 확인이 불가하다. — [검색엔진 최적화의 목적(seo-basic-intro)](https://searchadvisor.naver.com/guide/seo-basic-intro) (수정 2025-02-10, 접근 2026-12-07)
- 사이트맵 제출 검증: "사이트맵 피드내 모든 URL의 도메인은 소유확인 된 사이트와 동일한 도메인 이어야 합니다", 10MB 이상 제출 불가, "하나의 사이트맵은 50,000 개 이상의 URL 을 포함할 수 없습니다". — [RSS 및 사이트맵 제출(request-feed)](https://searchadvisor.naver.com/guide/request-feed) (수정 2021-10-19, 접근 2026-12-07)
- 메타 태그(콘텐츠 마크업):
  - 메인 페이지 title은 브랜드명을 쓰라고 한다. 모든 페이지를 같은 제목으로 두지 말라고 한다.
  - `meta name="description"`은 1~2문장. 키워드 반복이나 제목과 같은 문구는 불이익을 받을 수 있다.
  - og:type/title/description/image/url은 "가급적 같이 기입"을 권장한다.
  - og:image는 150×150보다 크고, 5,000 byte 이상, 가로:세로 3:1 이하, 페이지 고유 이미지(사이트 공통 로고는 사용 안 될 수 있음).
  - [콘텐츠 마크업(markup-content)](https://searchadvisor.naver.com/guide/markup-content) (수정 2024-05-10, 접근 2026-12-07)
- 대표 URL은 `rel="canonical"`(절대 경로)로 지정한다. robots meta의 noindex/nofollow, 그리고 "nosourceinfo를 사용하는 경우, 해당 사이트에 대해 AI로 자동 생성된 출처설명이 제공되지 않습니다." — [선호 URL 및 로봇 메타 태그(markup-structure)](https://searchadvisor.naver.com/guide/markup-structure) (수정 2025-12-11, 접근 2026-12-07)
- 오류 페이지: "'페이지가 없습니다'라는 내용만 출력하고 HTTP 200 OK return 하지 말아 주세요." redirect는 JS가 아닌 HTTP redirect를 쓰라고 한다. — [웹 사이트를 만들 때(seo-basic-create)](https://searchadvisor.naver.com/guide/seo-basic-create) (수정 2020-08-03, 접근 2026-12-07)

### Inferences
- 우리 Vue SPA는 Vite 빌드가 JS 파일 이름에 hash를 넣는다. 네이버가 "권장하지 않"는 패턴이라 렌더링 색인이 늦거나 불안정할 수 있다 → 홈·프리셋 페이지는 첫 HTML에 제목·설명·본문·OG를 넣는 프리렌더가 필요하다(1차 노트의 판단이 공식 근거로 확정됨).
- Workers의 `not_found_handling=single-page-application`은 없는 경로에도 200으로 index.html을 준다. 네이버가 금지한 "소프트 404"(200 응답)에 해당할 수 있다(추정) → 색인 대상 경로 외에는 404를 주는 방법을 따로 검토해야 한다.
- 등록이 호스트 단위라 `ai-travel-route.cacarun37.workers.dev` 하위 도메인 자체는 형식상 등록 대상이다(추정). meta 태그 소유 확인이라 정적 HTML에 넣을 수 있다.
- og:image는 사이트 공통 로고보다 페이지별 고유 이미지(예: 루트 도식 SVG→PNG)가 네이버 썸네일로 쓰이기 쉽다.

### Gaps
- `*.workers.dev`처럼 공유 하위 도메인을 실제로 등록할 수 있는지는 콘솔에서 해 봐야 안다 → 미확인(로그인 필요).
- 렌더링 재방문 주기와 지연 시간 수치는 공개되지 않았다.

## 3. Kakao Developers: 카카오톡 링크 미리보기의 OG 스크랩(이미지 크기·비율·캐시)과 카카오톡 공유(JS SDK) 무료 한도

### Takeaway
**카카오톡 공유는 하루 30,000건이 무료이고, 월 쿼터는 전체 API 합산 3,000,000건이다.** 초과분은 유료 설정 후 건당 50원(2026-02-02~2027-12-31은 80% 할인해 10원). 스크랩 메시지는 페이지 `<head>`의 og:title/description/image/site_name을 읽는다. 이미지는 최대 5MB이고, 템플릿 이미지는 기본 템플릿 최소 200×200·사용자 정의 템플릿 최소 400×400이다. **스크랩 미리보기의 권장 비율(800×400)과 캐시 시간은 공식 문서에서 찾지 못했다.**

### Cited Findings
- 무료 제공 쿼터: 월간 "전체 API 3,000,000건". 일간 "카카오톡 공유 30,000건"(같은 표에 카카오톡 메시지 전송 30,000건, 지도 Web SDK 300,000건). "월간 쿼터는 추후 변경될 수 있습니다." — [Kakao Developers 쿼터](https://developers.kakao.com/docs/latest/ko/getting-started/quota) (접근 2026-12-07)
- 추가 쿼터 요금: "기본 템플릿으로 메시지 발송 50원/건 / 사용자 정의 템플릿으로 메시지 발송 50원/건 / 스크랩 메시지 발송 50원/건". "2026년 2월 2일부터 2027년 12월 31일까지 80% 할인된 금액인 건당 10원". — 같은 출처
- "무료 제공 쿼터 이상 사용하려면 유료 사용 설정 이 필요합니다." 쿼터 상향은 "유료 사용 설정 후 필요한 만큼 사용할 수 있습니다". — [카카오톡 공유 이해하기](https://developers.kakao.com/docs/latest/ko/kakaotalk-share/common) (접근 2026-12-07)
- 방화벽이 카카오 스크랩 서버를 막으면 "이미지의 전송이 매우 느리거나 표시되지 않을 수 있습니다". 카카오톡 최소 버전은 Android·iOS 10.0.0. JS SDK 함수는 `Kakao.Share.createScrapButton()`, `Kakao.Share.sendScrap`, `uploadImage/scrapImage/deleteImage`. — 같은 출처
- 스크랩 메시지 작동 방식: 사용자가 링크를 스크랩하면 페이지 HTML `<head>`의 오픈 그래프 메타 태그 정보를 읽는다. og:image는 대표 이미지, og:title·og:description은 "최대 2줄씩 표시", og:site_name은 버튼에 쓰인다(없으면 도메인). — [메시지 템플릿 이해하기](https://developers.kakao.com/docs/latest/ko/message-template/common) (접근 2026-12-07)
- 이미지 제약: "최대 5MB". 이미지 업로드 API 경로는 100일간 보관된다. 이미지 크기는 "기본 템플릿: 최소 200x200 픽셀 이상 / 사용자 정의 템플릿: 최소 400x400 픽셀 이상". 버튼은 최대 2개. 메시지 링크는 [앱]>[제품 링크 관리]에 등록된 도메인만 쓸 수 있다. — 같은 출처
- (1차에서 확인함, 다시 하지 않음) OG 캐시 초기화 도구와 웹 도메인 등록 요구는 [메시지 템플릿 FAQ]에, 800×400 권장·1시간 캐시는 DevTalk(공식 포럼 답변)에만 있다 — tech_seo_trust.md 참조

### Inferences
- 개인 프로젝트 규모에서는 하루 30,000건 무료로 충분하다. 다만 유료 설정을 켜지 않으면 초과 때 공유가 실패하고 과금은 되지 않는다(추정. 문서상 초과에는 유료 설정이 "필요"하다고만 되어 있음).
- 카카오 스크랩 서버가 JS를 실행한다는 문구는 없고, 문서가 "HTML `<head>`의 메타 태그"를 읽는다고만 한다 → OG는 첫 HTML에 넣어야 한다(직접 근거 있는 추정).

### Gaps
- 스크랩 미리보기 이미지의 권장 비율·잘림 규칙과 캐시 유지 시간: 공식 문서에서 찾지 못했다(포럼 답변만 있음) → 미확인.
- 쿼터 문서에 "카카오톡 공유" 일간 30,000건이 스크랩/기본/사용자 정의 템플릿 합산인지는 문구로 명시되어 있지 않다 → 미확인.

## 4. Osaka Info(한국어판) "모델 코스" 구조와 콘텐츠 재사용 조건

### Takeaway
홈에는 모델 코스가 두 블록으로 있다.
- 지역 지도 카드("주목의 여정": 북쪽/남쪽 지역 = 지도 PNG + 소개 + "더 보기" → `/ko/modelcourse/kita/`, `/minami/`)
- "모델 코스 MODEL COURSE" 블록(테마 카드 → 개별 코스, "모델 코스 더 보기")

지역 코스 페이지는 "하루 일정"을 시간대별 장소 카드(설명·주소·휴무·영업시간·"Google Map은 여기" 링크)로 나열한다. **재사용은 불가하고 링크만 가능하다.** 사이트 정책이 내용을 자기 홈페이지에 넣는 것을 금지한다. 링크는 원칙적으로 자유지만 "大阪観光局"이라고 표기해야 하고, 링크했으면 알려 달라고 한다.

### Cited Findings
- 홈 HTML `section#area`: 슬라이드마다 h2 "주목의 여정" + h3 "북쪽 지역"/"남쪽 지역" + 한 줄 소개 + 설명 + `<a class="link" href="https://osaka-info.jp/ko/modelcourse/kita/">더 보기</a>` + 지도 이미지 `/en_new/assets/img/area/map/map01.png`(alt "키타 지역"), map03.png(alt "미나미 지역"). 이어서 "여행에서 자극을 받다 … 좋아하는 것을 발견하면 북마크에 저장하세요" 아래에 1일 코스 카드(On tram to the historical town of Sakai 1일, Kita: From the Ground & the Sky 1일, Retro Buildings Stroll 1일 …)가 있다. — [osaka-info.jp/ko](https://osaka-info.jp/ko/) (HTML 직접 확인, 접근 2026-12-07)
- 같은 홈의 "모델 코스 MODEL COURSE" 블록: 카드마다 테마 태그(초심자 대상·전철 여행·건축, 아트를 즐긴다) + 제목 + 설명 + 지역 태그(키타 지역·사카이・센호쿠 지역) → "모델 코스 더 보기". 테마 목록 링크는 `/ko/modelcourse/beginner/`, `/train/`, `/art/`, `/history/`, `/nature/`, `/kofun/`. — 같은 출처
- 지역 코스 페이지 예(키타): 제목 "키타 (우메다) 관광 1 일 모델 코스 | 예술과 절경 · 음식을 만끽". 지역 소개 다음에 "하루 일정"이 있고, 장소 카드는 "오사카 나카노시마 미술관 10:00 ～ 12:00", "빌보 드라이브 오사카 16:30 ~ 18:00"처럼 시간대를 붙인다. 각 카드에 강추 포인트·위치·전화·정기휴일·개장 시간·요금·액세스·"Google Map은 여기"가 있다. — [osaka-info.jp/ko/modelcourse/kita/](https://osaka-info.jp/ko/modelcourse/kita/) (접근 2026-12-07)
- 한국어는 WOVN 번역(HTML 주석 `wovn-src:注目の旅程`)이라 문장이 어색하다(예: "흔들림 여행"). — 홈 HTML
- 사이트 정책(2019-11-13): "当サイトの画面あるいは内容を自分のホームページに取り込んではいけません。" "著作権法で許された範囲内で複製する場合でも、改変するなど手を加えてはいけません。" 링크는 "原則フリーですが、…「大阪観光局」と記載してください。また、リンクされた場合は、下記までご一報ください。" — [Site Policy (osaka-info.jp/ko/octb-site-policy/)](https://osaka-info.jp/ko/octb-site-policy/) (접근 2026-12-07)

### Inferences
- 우리 홈의 "지역 카드(키타/미나미) → 하루 루트" 형식은 Osaka Info의 구조(지역 지도 카드 → 지역 1일 코스 → 시간대별 장소 카드)와 같다. 형식(구성 방식)은 저작물이 아니므로 참고할 수 있다. 문장·사진·지도 PNG·코스 장소 순서를 옮기면 정책 위반이다(추정, 법률 판단 아님).
- 외부 참고 링크를 두려면 "大阪観光局(오사카관광국)" 표기와 링크 사실 통지가 필요하다. 통지는 "ご一報ください"(요청)이라 의무 강도는 애매하다.

### Gaps
- 남쪽(미나미) 코스 페이지의 세부 구조는 열지 않았다(키타와 같은 템플릿으로 추정).
- 모바일 레이아웃에서 블록 순서는 미확인(curl은 데스크톱 HTML만 받음).

## 5. JMA 예보 JSON(bosai/forecast/data/forecast/270000.json) 이용 조건

### Takeaway
JMA 홈페이지 콘텐츠는 권리 표기가 없는 한 「公共データ利用規約(第1.0版)」(PDL1.0)를 따른다. PDL1.0은 **"商用利用も可能です"**이고, 출처 표기가 필수다. 가공했으면 가공 사실을 표기하고, 국가가 만든 것처럼 보이게 하면 안 된다. 수치 데이터는 저작권 대상이 아니라 자유롭게 쓸 수 있다. 다만 기상업무법 17조상 **자체 예보를 만들어 내면 허가가 필요하다.**

### Cited Findings
- "気象庁ホームページで公開している情報（以下「コンテンツ」といいます。）は、権利表記の記載がない限り「公共データ利用規約（第1.0版）」に準拠した利用条件の下で、利用することができます。" 출처 예 "出典：気象庁ホームページ （当該ページのURL）". 편집·가공 시에는 별도로 그 사실을 적고, "あたかも国（又は府省等）が作成したかのような態様で公表・利用してはいけません。" 개별 법령 제약으로 気象業務法 17조(예보 업무 허가)·23조(경보 제한)를 든다. — [気象庁ホームページについて](https://www.jma.go.jp/jma/kishou/info/coment.html) (접근 2026-12-07)
- PDL1.0: "複製、公衆送信、翻訳・変形等の翻案等、自由に利用できます … 商用利用も可能です。" "数値データ、簡単な表・グラフ等は著作権による保護の対象ではありませんので、これらについては本利用ルールの適用はなく、自由に利用できます。" 면책: 콘텐츠는 "予告なく変更、移転、削除等が行われることがあります". 令和6年(2024)7月5日 제정. — [デジタル庁 公共データ利用規約（第1.0版）](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) (접근 2026-12-07)
- 気象業務法 17조: "気象庁以外の者が気象…の予報の業務（以下「予報業務」という。）を行おうとする場合は、気象庁長官の許可を受けなければならない。" — [気象庁 気象業務法「第十七条」](https://www.jma.go.jp/jma/kishou/info/ml-17.html) (접근 2026-12-07)
- JMA 홈페이지는 "予告なしに内容を変更又は削除もしくはURL（アドレス）の変更をする場合があります". 링크는 "リンクフリー"이고, 링크할 때 "「気象庁ホームページ」へのリンクである旨を明示"해야 한다. — [気象庁ホームページについて](https://www.jma.go.jp/jma/kishou/info/coment.html)

### Inferences
- 우리 서비스가 상업적이어도 JMA 예보를 출처("出典：気象庁ホームページ (URL)")와 함께 보여 줄 수 있다. 예: 화면 문구 "기상청(일본) 예보 기준 강수확률 70%" + 출처.
- "비 확률이 높으니 실내 코스"처럼 JMA 수치에 근거한 **안내**는 자체 예보가 아니라 활용이다. 반면 JMA에 없는 시간대·장소의 예보를 우리가 계산해 내면 17조 문제가 될 수 있다(추정, 법률 해석 미확인).
- bosai JSON은 공식 API 문서가 없는 화면용 데이터라 예고 없이 바뀔 수 있다(위 면책 문구와 맞음) → 실패해도 홈이 깨지지 않게 처리해야 한다.

### Gaps
- `bosai/forecast/data/*.json` 경로에 PDL과 다른 별도 권리 표기가 있는지: 해당 JSON에 권리 표기 필드가 없음은 1차에서 확인했지만, 이 경로를 명시한 별도 이용 규정 문서는 찾지 못했다 → coment.html의 일반 규칙이 적용된다고 보는 것은 추정.
- 17조에서 "예보 업무"의 경계(JMA 수치를 재해석한 안내가 해당하는지): 気象庁 「予報業務の許可について」 페이지는 열지 않았다 → 미확인.

## 6. 내각부 공휴일 CSV(syukujitsu.csv) 이용 조건

### Takeaway
내각부 홈페이지 콘텐츠도 권리 표기가 없으면 PDL1.0이 적용된다(2025-03-25 기준). 공휴일 날짜 목록은 수치·단순 표 성격이라 PDL상 "자유롭게 이용"할 수 있는 범주에 가깝다. 출처 표기를 붙이면 안전하다. 2026·2027년 공휴일이 공개되어 있고, 2028년분은 2027년 2월에 게시될 예정이다.

### Cited Findings
- "当ウェブサイトで公開している情報（以下「コンテンツ」という。）の著作権は、特記されていない限り内閣府に帰属し、権利表記の記載がない限り 公共データ利用規約（第1.0版）（デジタル庁） が適用されます。"(令和7年3月25日現在) — [内閣府ホームページ利用規約](https://www.cao.go.jp/notice/rule.html) (접근 2026-12-07)
- 「国民の祝日について」 페이지는 2026·2027년 표와 "昭和30年（1955年）から令和9年（2027年）国民の祝日（csv形式：22KB）"를 제공한다. "令和10年（2028年）の国民の祝日は、前年（令和9年（2027年））の２月に掲載します。" 예외 목록(별도 규칙 사이트)에 이 페이지는 없다. — [内閣府 国民の祝日について](https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html) (접근 2026-12-07); 예외 목록은 [利用規約](https://www.cao.go.jp/notice/rule.html)
- 2026년 공휴일 예: 5월 6일 "祝日法第3条第2項による休日"(대체휴일), 9월 22일 "祝日法第3条第3項による休日". 2027년 3월 22일은 대체휴일. — [内閣府 国民の祝日について](https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html)
- PDL1.0: 상업 이용 가능, 출처 표기 필요, 수치 데이터·단순 표는 규칙 적용 밖으로 자유 이용 — [デジタル庁 PDL1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0)

### Inferences
- CSV를 저장소에 넣고 1년에 한 번 갱신해도 PDL상 문제없다. 출처는 "出典：内閣府「国民の祝日について」(URL)、PDL1.0"(추정 형식, PDL 예시를 따름).
- 공휴일 날짜 자체는 법률(祝日法)로 정해진 사실이다. 저작권 대상인지와 관계없이 이용할 수 있다(추정).

### Gaps
- CSV 파일 자체(인코딩 Shift_JIS 등)와 열 형식은 이번에 받지 않았다 → 구현 때 확인 필요.
- syukujitsu.csv 다운로드 URL의 정확한 경로는 페이지 링크 텍스트로만 확인했다(href 미확인).
