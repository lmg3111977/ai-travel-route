# 경쟁 서비스 메인(홈) 페이지 분석 — AI 여행 플래너·한국/일본 여행 서비스 (관찰일 2026-12-07)

> 범위(코디네이터 지시 반영): 각 서비스의 **메인(홈) 화면만** 본다. 특히 홈에서 플래너·지도 기능으로 이어지는 블록(지도 미리보기가 붙은 예시 일정, 미리 만든 여행 진입점, "이 루트 써 보기" 같은 링크)에 집중한다.
>
> 관찰 방법과 한계(모든 항목에 공통):
> - "직접 관찰"은 2026-12-07에 WebFetch로 홈 HTML을 가져와 텍스트로 바꾼 결과다. **화면 캡처가 아니라서 모바일/데스크톱 첫 화면(above the fold) 경계는 볼 수 없었다.** 블록 순서는 HTML 순서이고, 실제로 그려진 화면과 다를 수 있다(JS로 그리는 블록은 빠졌을 수 있음).
> - WebFetch는 작은 모델이 페이지를 요약해 주므로, 문구 인용은 그 요약에서 옮긴 것이다(원문과 한두 글자 다를 수 있음).
> - "2차 자료"는 기사·앱스토어·공식 블로그이고 직접 본 홈 화면이 아니다. 근거가 없는 판단은 "추정"으로 표시했다.

## 1. 글로벌 AI 플래너의 홈 블록 순서와 주요 CTA

### Takeaway
글로벌 AI 플래너 홈은 둘로 나뉜다. ① 홈에 바로 입력창을 두는 곳(Layla 채팅, Stippl "Ask Stippl")과 ② 기능 소개 랜딩만 두고 버튼으로 플래너에 보내는 곳(Mindtrip, Wonderplan, Wanderlog, Trip Planner AI)이다. 홈에서 플래너로 이어주는 가장 강한 장치는 **"다른 사람이 만든 일정" 카드**(Layla "Trips made by our community", Stippl "Someone already planned your dream trip", Trip Planner AI 커뮤니티 일정)인데, **지도 미리보기가 붙은 예시 일정을 홈에 둔 곳은 Layla 하나**(Grid/Map 보기 전환)뿐이었다.

### Cited Findings
**Mindtrip** (직접 관찰, 2026-12-07)
- 블록 순서: 상단 메뉴(Stays·Flights·Eats·Experiences·Events·Trips, Get app) → 히어로 "Travel that gets you." / "Meet your personal travel assistant — the one that learns what matters to you…" → "취향을 배운다" 블록(정적 프롬프트 칩 "Foodie spots, but kid-friendly", "Local gems only" 등) → "대신 일한다"(예시 요청 "Direct flight, under $600" + 항공권 이미지) → "한발 앞서 알려준다"(가격 하락 예시 SFO-LAX $598→$389, 비 오는 날 실내 장소 제안) → 기능 카드 4개(Watch·Build·Book·Explore) → "Shaped by real experience"(여행자·현지 전문가 가이드, Explore guides 링크) → 후기 5개 → 언론 로고(NYT, TechCrunch, Bloomberg 등) → 마지막 CTA + iOS 앱 QR → 푸터 — [mindtrip.ai](https://mindtrip.ai/)
- 주요 CTA: "Set up your travel assistant" / "Get started"(같은 버튼이 블록마다 반복). 홈에는 입력창·예시 일정·목적지 그리드·FAQ가 **없었다** — [mindtrip.ai](https://mindtrip.ai/)
- 신뢰 문구: "guides and perspectives from real travelers and local experts"(출처·검증 방법은 안 밝힘), 푸터에 "How We Make Money" 링크 — [mindtrip.ai](https://mindtrip.ai/)

**Layla** (직접 관찰, 2026-12-07)
- 블록 순서: 헤더(Advisor 링크, 통화·온도 단위) → 히어로 "AI travel agent that plans and books." + 채팅 인사 "Hi, I'm Layla. What kind of trip would you like?" → **채팅 입력창 + 프롬프트 칩**("Create a new trip", "Inspire me where to go", "Plan a road trip", "Plan a last-minute escape") → CTA "Start planning" → 상담사 배지 "With real travel advisors behind every trip." → **"Trips made by our community"**(테마 필터 For you·Adventure·Culture & history 등, **Grid/Map 보기 전환**, 카드마다 만든 사람·제목·1인 가격, 예: "Pilgrimage and nature in Verona" €398.00 p.p.) → "A real travel advisor books every trip" 작동 방식 + 상담사 3명 프로필 → 뉴스레터 → 푸터 — [layla.ai](https://layla.ai/)
- 신뢰 문구: 페이지 제목의 "Trusted by Millions", 크리에이터 "Verified" 배지, 상담사가 "checks every detail"하고 WhatsApp으로 함께함 — [layla.ai](https://layla.ai/)

**Trip Planner AI (tripplanner.ai, 구 iMean 계열로 알려짐 — 이 연결은 이번에 확인 못 함)** (직접 관찰, 2026-12-07)
- 히어로 "AI Trip Planner" → 홈에 입력창 없음, CTA "Create a New Trip"이 **Layla.ai 채팅으로 이동**(미리 채운 프롬프트) → 예시 요청 목록(7일 로마, 도쿄에서 박물관을 푸드투어로 바꾸기 등) → 기능 4개 → 숫자("8M+ trips planned", "4.9 ★ average") + 제휴사 로고(Booking, Viator, GetYourGuide, Skyscanner) → 여행 유형별 안내 → 작동 방식 → 후기 3개 → 도시 가이드(Tokyo Trip Planner 2025/2026 등) → **커뮤니티 일정 4개(Tokyo, Dubai, New York, Rome)** → FAQ(2025-09-01 갱신 표시) → 푸터(© 2023) — [tripplanner.ai](https://tripplanner.ai/)
- 브랜드가 Trip Planner AI·Tripplanner.ai·Layla.ai로 섞여 있고 예약은 Layla.ai에서 함 — [tripplanner.ai](https://tripplanner.ai/)

**Wonderplan** (직접 관찰, 2026-12-07)
- 히어로 "Craft Unforgettable Itineraries with AI Trip Planner." / "Your personal trip planner and travel curator…" → CTA "Get started—it's free"(별도 플래너 페이지로 이동, 홈에 입력창 없음) → 기능 4개(일정 조정, 숙소 추천, PDF 오프라인, 한 페이지 정리) → "Try Now" 배너 → FAQ 6개 → **"Most Popular Destinations"(Japan 등 7일 일정 링크, FAQ 아래 맨 끝)** → 푸터 — [wonderplan.ai](https://wonderplan.ai/)
- 후기·숫자 등 사회적 증거 없음, 데이터 출처 언급 없음 — [wonderplan.ai](https://wonderplan.ai/)

**Stippl** (직접 관찰, 2026-12-07)
- 히어로 "Plan with AI. Travel together." / "The free AI travel planner for the people you travel with." + App Store 4.7 → **히어로 안 "Ask Stippl" 채팅형 입력창 + 예시 칩**(호텔, eSIM, 링크에서 가져오기) → CTA "Plan a new trip" → 인기 목적지 카드(Thailand, **Kyoto**, Bali …, "Over 2 million trips planned on Stippl") → 도시 가이드 9개(Tokyo 포함) → 작동 방식 5단계(Discover·Plan·Book·Go together·Relive, 단계마다 예시 프롬프트) → **"Someone already planned your dream trip"(공개 일정 카드 4개, 일수·복사 횟수 표시)** → 숫자·스토어 평점·후기 → 제휴사 → 뉴스 → 기업용 → FAQ 6개(데이터 출처 항목 포함) → 마지막 CTA + 스토어 배지 → 푸터 — [stippl.io](https://www.stippl.io/)
- 신뢰 문구: "Rated 4.7 by 8,000+ travellers on the App Store", 추천 근거를 "200만 개 넘는 일정·자체 도시 가이드·사용자가 붙여 넣은 내용"으로 FAQ에서 밝힘, 무료는 AI 일정 2개까지 — [stippl.io](https://www.stippl.io/)

**Wanderlog** (직접 관찰, 2026-12-07, 페이지가 길어 앞 10만 자만 읽음 → FAQ·푸터 미확인)
- 히어로 "One app for all your travel planning needs." / "Create detailed itineraries, explore user-shared guides, and manage your bookings…" → CTA "Start planning" + "Get the app"(입력창 없음) → **"Your itinerary and your map in one view"**(일정+지도 한 화면이 핵심 메시지) → 후기("Over 1 million people…") → 기능 카드 6개 → 언론 인용 → 숫자("8M+ Trips planned", 4.9 App Store, 4.7 Google Play) → 앱 다운로드 → 기능 탭 14개(Route optimization, Map view 등) — [wanderlog.com](https://wanderlog.com/)
- 홈에 예시 일정 없음 — [wanderlog.com](https://wanderlog.com/)

**Trip.com TripGenie 한국어 페이지** (직접 관찰, 2026-12-07; 메인이 아니라 TripGenie 소개 페이지)
- 히어로 "AI가 완벽한 여행을 설계해 드려요" → 입력창 대신 시작 질문 카드("다음 질문으로 시작해 보세요", 공항 도착 시간·뱃멀미·시차 등) → "트립지니에게 물어보기" 카드 5개(미국 가족 2박 3일 일정 등) → 기능 3가지(180여 개 국가·지역 100만 곳 이상 명소 등) → 긴 프롬프트 목록(중복 많음) → 앱 QR → FAQ 4개 → 숫자 라벨("Downloads" 등, 숫자는 비어 있음) — [kr.trip.com/tripgenie](https://kr.trip.com/tripgenie)
- 예시 일정 결과·지도 미리보기 없음 — [kr.trip.com/tripgenie](https://kr.trip.com/tripgenie)

**Google Maps Ask Maps** (2차 자료 — 홈 화면이 아니라 기능 발표)
- 2026-11-16 발표: Ask Maps가 하루~여러 날 일정을 **번호 붙은 지도 핀과 함께** 날짜별로 만들어 주고, 공유·Google Docs 내보내기(데스크톱), 여행 중 길 안내·영업 여부 실시간 정보를 줌. 300M+ 장소와 500M+ 기여자 리뷰를 근거로 든다고 함 — [Google 블로그](https://blog.google/products-and-platforms/products/maps/ask-maps-holiday-travel-features-2026/) (검색 결과 요약으로 확인, 본문 직접 읽기는 안 함)
- Ask Maps 자체는 2026-03 공개 — [MacRumors](https://www.macrumors.com/2026/03/12/google-maps-gemini-integration/)

### Inferences
- 홈에 입력창을 두는 곳(Layla·Stippl)은 칩으로 "무엇을 물어볼지"를 알려 준다. 칩은 첫 방문자의 빈 입력창 부담을 줄이는 장치로 보인다(추정).
- "다른 사람이 만든 일정 → 복사/열기"가 홈과 플래너를 잇는 공통 다리다. 우리처럼 조건을 넣고 결과를 받는 서비스라면 "미리 만든 오사카 하루 루트 카드 → 누르면 결과 화면(타임라인+지도)"이 같은 역할을 할 수 있다(추정).
- Wanderlog의 "itinerary and map in one view"처럼 **일정+지도 한 화면 자체를 히어로 메시지로 쓰는 곳**이 있다. 우리 결과 화면의 강점과 겹친다(추정).

### Gaps
- 모바일/데스크톱 첫 화면 경계: 화면 캡처를 못 해 어느 서비스도 확인 못 함(브라우저 도구로 화면 크기를 바꿔 찍어야 함).
- Expedia Romie 홈: 시간 예산 때문에 조사 못 함.
- Gemini 앱 자체의 여행 진입점, Google 여행(google.com/travel) 홈: 조사 못 함.
- tripplanner.ai가 iMean과 같은 회사인지: 이번에 확인 못 함.

## 2. 한국 서비스 홈의 일본/오사카 콘텐츠와 플래너 진입점

### Takeaway
2026-12-07에 직접 본 한국 OTA 홈(마이리얼트립, NOL)은 **특가·상품 판매 위주**였고, 홈에 AI 일정 생성 입력창이나 지도 일정 미리보기는 없었다. 트리플은 독립 홈이 사라지고 NOL로 넘어갔다. 한국 쪽 AI 코스 추천은 OTA 홈이 아니라 **네이버 AI 탭·네이버 지도 에이전트·카카오맵 AI 추천** 같은 검색·지도 앱 안에 있다(2차 자료).

### Cited Findings
**트리플 → NOL(야놀자)** (직접 관찰, 2026-12-07)
- triple.guide 접속 시 302로 nol.yanolja.com으로 이동 — [triple.guide](https://triple.guide/)
- NOL 홈 순서: 헤더·탭(티켓·카테고리·내주변·홈·찜·마이) → 히어로 "최대70% 겨울여행 제철할인" → 특가·쿠폰 → 프로모션 캐러셀 → 공지 "트리플 서비스 통합 안내" → 카테고리 그리드(호텔·항공·해외투어티켓 등) → 공연 순위 → 기획 묶음("뜨끈한 겨울을 즐기는 방법" = 후쿠오카 하카타 호텔 3곳) → 인기 액티비티 순위 → 특가 배너("[해외투어티켓] 서일본") → 지역별 호텔 → 기획전 → 국내/해외 도시 바로가기 → 푸터. **AI 플래너·일정·지도 진입점은 없었고, 오사카 블록도 없었다**("내주변"이 지도에 가장 가까운 진입점) — [nol.yanolja.com](https://nol.yanolja.com/)

**마이리얼트립** (직접 관찰, 2026-12-07)
- 홈 순서: 헤더("해외"/"국내" 탭, "국내숙소 역대급 할인 중!") → 히어로 문구 "최대 50% 할인, 마리특 마지막 날!" + 광고 캐러셀, 옆에 "맞춤여행" 메뉴 → 공지 "[공지][중요] 개인정보 유출 사실 안내 및 사과의 말씀" → 도시 탭("후쿠오카", 투어·티켓, 숙소 …, "최저가 보장제") → 후쿠오카 상품 순위 12개 + "어떤 기준으로 선정되나요?" → 테마 바로가기 9개 → 렌터카 → SNS 링크 → 고객센터("연중무휴 24시간")·푸터. 홈에 검색창·AI 플래너·일정 예시·지도 없음, 일본 콘텐츠는 오사카가 아니라 후쿠오카·규슈 — [myrealtrip.com](https://www.myrealtrip.com/)
- 마이리얼트립의 AI는 항공권 탐색 '럭키글라이드'(최대 6개월 가격 데이터로 대안 일정 제안)로 보도됨(2차) — [MTN 2026-06-19](https://news.mtn.co.kr/news-detail/2026061916153691219)

**클룩 한국어** — klook.com/ko 직접 가져오기 **403 차단**(2026-12-07). 업계 전반이 AI 추천 일정을 늘린다는 기사에서 하나투어·클룩이 언급됨(2차, 세부 기능은 확인 못 함) — [MTN 2026-06-19](https://news.mtn.co.kr/news-detail/2026061916153691219)

**네이버** (2차 자료)
- 네이버 지도 "플레이스 에이전트"(2026-09-17 공개): 대화로 장소를 추천받고 예약까지, 장소별 추천 이유를 답하고, 답변에 AI 안내 문구를 늘 표시 — [MTN 2026-09-17](https://news.mtn.co.kr/news-detail/2026091716322585836), [바이라인네트워크](https://byline.network/2026/09/17_naver_2/)
- 네이버 검색 AI 탭(2026-06-26 정식): "아이와 2박 3일 부산 여행 코스 짜줘" 같은 요청에 블로그·카페·플레이스를 모아 코스 추천, 예약까지 연결한다고 보도(검색 기능이지 지도 홈은 아님) — 검색 요약 기준, [한국경제](https://www.hankyung.com/article/202609171867g) 등. 개별 기사 본문은 직접 읽지 않음.

**카카오** (2차 자료, 약함)
- 카카오맵 'AI 추천' 메뉴가 여행지·맛집·숙소를 추천하고 동선을 고려한 코스를 만든다는 검색 요약만 있음. 원문 기사를 특정하지 못해 **미검증** — 검색 결과 요약(출처 URL 특정 못 함)

### Inferences
- 한국 OTA 홈은 "어디 가서 무엇을 살까"(상품·특가) 중심이라, "오사카에서 하루를 어떻게 걸을까"(동선·시간표)를 홈에서 바로 보여 주는 자리는 비어 있다(추정).
- 한국 사용자는 AI 코스 추천을 네이버·카카오 지도/검색 안에서 만나기 시작했으므로, "AI 안내 문구 표시"·"추천 이유" 같은 네이버식 신뢰 장치가 비교 기준이 될 수 있다(추정).

### Gaps
- 클룩 한국어 홈: 403으로 직접 확인 못 함.
- 마이리얼트립 "맞춤여행" 메뉴가 AI 일정인지: 홈 텍스트만으로는 알 수 없음.
- 여기어때 해외 홈, 카카오맵 AI 추천의 원문 출처: 시간 예산 때문에 조사 못 함.
- 네이버 AI 탭·플레이스 에이전트의 실제 화면(일정이 지도에 그려지는지): 기사로만 앎.

## 3. 일본 현지 서비스가 홈에서 앞세우는 루트·영감 콘텐츠

### Takeaway
일본 공식·교통 사이트는 AI 입력창 대신 **"모델 코스"**(편집팀이 만든 하루 루트)를 홈 블록과 메뉴에 둔다. Osaka Info 한국어 홈은 모델 코스를 세 곳(메뉴 "일정", 모델 코스 블록, **지역 지도 카드 "북쪽 지역/남쪽 지역"**)에 두어, 조사한 곳 중 **홈에서 지도+루트로 가장 직접 연결**하는 사례였다.

### Cited Findings
**Osaka Info 한국어(osaka-info.jp/ko)** (직접 관찰, 2026-12-07)
- 메뉴 "일정" 아래 테마 모델 코스 6개(예: "초심자 대상", "전철 여행") → 배너 → 공지 → 이벤트 캘린더 → 추천 명소 → 오사카 소개 → **"모델 코스" 블록(대표 일정 3개 + "모델 코스 더 보기")** → 정보·순위·푸터 — [osaka-info.jp/ko](https://osaka-info.jp/ko/)
- 같은 페이지의 다른 배치(새 디자인인지 모바일용인지는 추정 불가): 히어로 "관광을 즐기자." / "오사카에서" "도톤보리 거리" → "해야 할 일 찾기"(카테고리 칩 + 저장 가능한 명소 카드) → 빠른 메뉴("여행 경로", "오사카의 이동 수단") + 앱 다운로드 → **"주목의 여정": 지도 이미지가 붙은 "북쪽 지역"·"남쪽 지역" 카드 → 각 모델 코스(/modelcourse/kita/, /modelcourse/minami/)** → "여행에서 자극을 받다": 하루 예시 일정 4개(사카이 노면전차, 키타 스카이, 레트로 건물, 미나미 문화·패션 산책) — [osaka-info.jp/ko](https://osaka-info.jp/ko/)

**Osaka Metro 관광(metronine.osaka)** (직접 관찰, 2026-12-07)
- 메뉴에 路線図·**コースを作る(코스 만들기)**·イベントカレンダー → 히어로 "Osaka Metroで行く観光スポット" / "大阪旅行を楽しもう！"(검색창 없음) → 카테고리 바로가기(観光·グルメ·ショッピング·イベント) → 乗車券·路線・駅 → **"現在地周辺の駅・スポット"(현재 위치 지도 진입)** → 뉴스 → おすすめプラン(역 칩·태그가 붙은 기사 카드, 구조화된 일정은 아님) → **노선·역 주변 탐색**(역을 누르면 그 주변 장소 검색) → 특집 시리즈(My First Osaka 등) → 승차권 → 모델 코스 기사 1개("海遊館はマスト！…ちょっと贅沢な大阪観光モデルコース☆", 2024-07-26) → 푸터(FAQ, 오류 신고 링크) — [metronine.osaka](https://metronine.osaka/)
- 언어: 일본어·영어·중국어 간체/번체·**한국어**·태국어. 운영 주체 Osaka Metro(大阪市高速電気軌道株式会社)를 푸터에 표시 — [metronine.osaka](https://metronine.osaka/)

**Japan Travel by NAVITIME** — japantravel.navitime.com **403 차단**(2026-12-07). 2차 자료:
- 2023 보도자료: 장소·액티비티·교통 DB로 일정을 짜고 최신 시간표로 실행 가능성을 확인, 기능에 모델 플랜·예약 포함 — [JNTO 게시 PDF](https://asset.japan.travel/image/upload/v1695186351/pdf/NAVITIME_JAPAN_Co._LTD_20230915_1.pdf)
- 앱스토어: 루트·지도·가이드 앱, 일정 검색·공유(편집팀·사용자 일정 200개 이상이라는 지역 스토어 설명 있음, 스토어마다 다름) — [App Store](https://apps.apple.com/us/app/id686373726)
- 일본어 앱 "NAVITIME Travel": 장소를 일정에 넣으면 이동 경로·시간·요금 자동 계산, 체류·도착 시간 수정, 40개 이상 매체의 모델 코스 — [App Store](https://apps.apple.com/cm/app/%E6%97%85%E3%81%AE%E3%81%97%E3%81%8A%E3%82%8A%E4%BD%9C%E6%88%90-%E6%97%85%E8%A1%8C%E8%A8%88%E7%94%BB-navitime-travel/id1279724919?l=en-GB)

### Inferences
- 일본 공식 사이트의 모델 코스는 **"지역(키타/미나미) + 하루 + 지도"** 단위라, 우리 "오사카 하루/반나절 도보 루트"와 단위가 같다. 홈에 "키타 하루·미나미 반나절" 같은 미리 만든 루트 카드를 두면 익숙한 형식이 된다(추정).
- 공식 사이트는 운영 주체(지자체·철도회사)가 곧 신뢰 근거이고, AI 서비스처럼 데이터 출처를 따로 설명하지 않는다(관찰 범위 안에서).

### Gaps
- GO TOKYO 홈: 시간 예산 때문에 조사 못 함.
- NAVITIME 웹 홈 블록 순서: 403으로 확인 못 함(앱스토어 설명만 있음).
- Osaka Info의 두 배치가 데스크톱/모바일 차이인지 구·신 디자인인지: 텍스트로는 판단 불가.

## 4. 입력/도구 먼저 vs 영감 콘텐츠 먼저, 예시 일정, 첫 방문자 대응

### Takeaway
| 서비스 (관찰일 2026-12-07) | 홈 첫 블록 | 홈에 예시 일정 | 지도 붙은 예시 | 주요 CTA |
|---|---|---|---|---|
| Layla | 채팅 입력창+칩 | 있음(커뮤니티) | 있음(Grid/Map 전환) | Start planning |
| Stippl | 채팅 입력창+칩 | 있음(공개 일정 4개) | 확인 안 됨 | Plan a new trip |
| Mindtrip | 가치 문구(입력창 없음) | 없음 | 없음 | Set up your travel assistant |
| Wonderplan | 가치 문구 | 없음(목적지 7일 일정 링크만, 맨 아래) | 없음 | Get started—it's free |
| Trip Planner AI | 가치 문구 | 있음(커뮤니티 4개, 중간 아래) | 확인 안 됨 | Create a New Trip(Layla로 이동) |
| Wanderlog | 가치 문구("itinerary and map in one view") | 없음 | 없음 | Start planning / Get the app |
| TripGenie(KR) | 시작 질문 카드 | 없음 | 없음 | 트립지니에게 물어보기 |
| 마이리얼트립 | 특가 배너 | 없음 | 없음 | 상품 |
| NOL(구 트리플) | 특가 배너 | 없음 | 없음 | 상품 |
| Osaka Info(KO) | 배너/히어로 | 있음(모델 코스) | 있음(지역 지도 카드) | 모델 코스 더 보기 |
| metronine.osaka | 히어로 | 기사형 플랜 | 현재 위치 지도·역 주변 탐색 | (주 CTA 없음) |
(모든 행 출처: 각 절의 직접 관찰 URL)

### Cited Findings
- 첫 방문자 대응 장치로 확인된 것: 프롬프트 칩(Layla, Stippl), 시작 질문 카드(TripGenie), 작동 방식 단계(Stippl 5단계, Trip Planner AI), 짧은 설문으로 취향 파악(Mindtrip "Every trip, more you" 블록) — [layla.ai](https://layla.ai/), [stippl.io](https://www.stippl.io/), [kr.trip.com/tripgenie](https://kr.trip.com/tripgenie), [mindtrip.ai](https://mindtrip.ai/)
- 초보자용 진입: Osaka Info 메뉴 "초심자 대상" 모델 코스, metronine "My First Osaka" 시리즈 — [osaka-info.jp/ko](https://osaka-info.jp/ko/), [metronine.osaka](https://metronine.osaka/)

### Inferences
- 재방문자 화면(로그인 후 "내 여행" 등)은 이번 방법(로그인 없는 텍스트 가져오기)으로 볼 수 없었다.

### Gaps
- 재방문자용 홈 차이: 전 서비스 미확인(로그인 필요).
- 모바일 첫 화면: 미확인(위 공통 한계).

## 5. AI 결과의 신뢰를 쌓는 홈 콘텐츠 (데이터 출처, 검증 표시, 영업시간)

### Takeaway
홈에서 신뢰를 쌓는 방식은 대부분 **사람·숫자**(상담사, 크리에이터 Verified, 사용자 수, 스토어 평점, 언론 로고)였다. **데이터 출처를 홈에서 구체적으로 밝힌 곳은 Stippl(FAQ)·TripGenie(100만 곳 명소)뿐**이었고, **영업시간·휴무를 반영한다고 홈에서 말한 곳은 없었다**(2차 자료인 Google Ask Maps 발표만 "영업 여부 실시간 정보"를 언급).

### Cited Findings
- 사람 검증: Layla "A real travel advisor books every trip", 크리에이터 "Verified" 배지 — [layla.ai](https://layla.ai/)
- 숫자·평점: Stippl "Rated 4.7 by 8,000+ travellers", Wanderlog "8M+ Trips planned"·4.9/4.7, Trip Planner AI "8M+ trips planned"·"4.9 ★ average"(근거 안 밝힘) — [stippl.io](https://www.stippl.io/), [wanderlog.com](https://wanderlog.com/), [tripplanner.ai](https://tripplanner.ai/)
- 언론: Mindtrip(NYT·TechCrunch·Bloomberg 등), Wanderlog(Guardian·NYT·WIRED 등) — [mindtrip.ai](https://mindtrip.ai/), [wanderlog.com](https://wanderlog.com/)
- 데이터 출처: Stippl FAQ(200만 일정·자체 도시 가이드·붙여 넣은 내용), TripGenie "180여 개 국가·지역 100만 곳 이상 명소" — [stippl.io](https://www.stippl.io/), [kr.trip.com/tripgenie](https://kr.trip.com/tripgenie)
- 수익 구조 공개: Mindtrip 푸터 "How We Make Money" — [mindtrip.ai](https://mindtrip.ai/)
- 순위 기준 설명: 마이리얼트립 "어떤 기준으로 선정되나요?" — [myrealtrip.com](https://www.myrealtrip.com/)
- 영업 정보: Google Ask Maps가 일정에 실시간 교통·영업 여부를 붙임(2차, 홈 아님) — [Google 블로그](https://blog.google/products-and-platforms/products/maps/ask-maps-holiday-travel-features-2026/)
- AI 표시: 네이버 지도 플레이스 에이전트 답변에 AI 안내 문구 항상 표기(2차) — [MTN 2026-09-17](https://news.mtn.co.kr/news-detail/2026091716322585836)
- 신뢰를 깎는 요소 관찰: Trip Planner AI는 브랜드 혼재·푸터 © 2023과 FAQ 2025 갱신 불일치, TripGenie는 숫자 라벨만 있고 숫자가 빔 — [tripplanner.ai](https://tripplanner.ai/), [kr.trip.com/tripgenie](https://kr.trip.com/tripgenie)

### Inferences (우리가 노려 볼 빈자리, 모두 추정)
- **"휴무·영업시간을 확인한 루트"를 홈에서 말하는 AI 플래너가 없다.** 우리 결과는 이미 휴무 위반 0을 검사하므로(프로젝트 S4 기록), 이를 홈 문구·예시 카드 배지로 보여 주면 차별점이 될 수 있다.
- **홈에서 지도+타임라인이 붙은 하루 예시를 바로 보여 주는 AI 서비스가 드물다**(Layla의 Map 보기만 확인). 일본 공식 사이트의 "지역 지도 카드 → 하루 모델 코스" 형식을 AI 결과로 재현하는 "미리 만든 오사카 루트 카드 → 누르면 결과 화면" 블록이 빈자리다.
- 한국 OTA 홈은 오사카 동선 콘텐츠가 없고(관찰 당일 일본 블록은 후쿠오카), 한국어로 오사카 하루 도보 루트를 홈에서 보여 주는 곳은 Osaka Info(편집 코스, AI 아님) 정도였다.
- 숫자·평점·언론 같은 사회적 증거는 우리에게 아직 없으므로, 대신 "데이터 출처(구글 장소·영업 정보)·만드는 방법·하루 사용 한도" 같은 투명성 블록이 현실적인 신뢰 장치다.

### Gaps
- 각 서비스의 결과 화면(일정 안)에 영업시간 표시가 있는지: 홈만 보는 범위라 조사하지 않음.
- Expedia Romie, Gemini 앱, 여기어때, 카카오, GO TOKYO: 시간 예산(도구 호출 상한) 때문에 미조사.
