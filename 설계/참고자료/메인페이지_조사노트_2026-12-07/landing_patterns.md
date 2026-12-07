# 메인 페이지(홈) 구조 패턴 — AI 도구·여행 플래너 2024~2026

범위: 메인 페이지(홈)만 조사했다(결과·대기 화면은 제외). "추가 컨텐츠"는 홈에 두면서 기존 루트+지도 기능으로 이어지는 블록을 뜻한다.
모든 출처의 접속일은 **2026-12-07**이다. 출처 없는 문장은 "추정" 또는 "관찰"로 표시했다.
"[관찰]"은 WebFetch로 2026-12-07에 받은 페이지 텍스트에서 확인한 것이다. 스크린샷이 아니라 텍스트 추출이라 시각 배치(위·아래, 접힘선 위인지)는 확인하지 못했다.

## Q1. 히어로 패턴: 입력 먼저 vs 고전 마케팅 vs 도구+아래 콘텐츠 혼합

### Takeaway
2025~2026 AI 제품에서는 "깨끗한 히어로 + 떠 있는 입력창 + 예시 몇 개"가 흔한 형태가 됐다(Growth Unhinged, 2025-11). 그래도 여행 플래너 5곳 가운데 히어로에 바로 입력을 받는 곳은 Stippl과 Layla 두 곳이다. Mindtrip·Wanderlog·Wonderplan은 헤드라인과 CTA 버튼만 두는 고전형이다. 1분 안에 끝나는 단일 목적 도구에는 "입력(조건 폼)을 히어로에 두고, 아래에 예시·설명 섹션"을 붙이는 혼합형이 근거와 가장 잘 맞는다.

### Cited Findings
- [의견·업계 분석] 화면들이 비슷해지고 있다는 진단: 깨끗한 히어로, 떠 있는 입력창, 몇 개의 "try this" 제안. 저자는 Canva·Notion·Vercel·Lovable·Airtable 등 40개 넘는 AI 프롬프트 여정을 추적했다. 이 모델은 사용자 입력이 핵심인 AI 제품에 맞고 모든 SaaS에 맞는 것은 아니라고 했다. 대부분의 사용자는 무엇을 물을지 모른다는 경고도 있다. — [Growth Unhinged "The new UX era", 2025-11-19, 일부 유료](https://www.growthunhinged.com/p/the-new-ux-era)
- [가이드] Hero-with-input은 써 보는 것 자체가 가장 좋은 설명인 제품(AI 생성기·사이트 진단·검색)에 맞는다. 방문자의 입력이 곧 데모다. 권장: 필드 하나 + 버튼 하나, 결과를 말하는 버튼 문구, 현실적인 placeholder, 제출 뒤에 무슨 일이 일어나는지 밝히기. 경고: "긴 프롬프트를 입력한 뒤 예고 없이 계정을 요구하면 함정처럼 느껴진다." — [SaaSFrame Hero with Input 패턴(날짜 없음)](https://www.saasframe.io/patterns/hero-input)
- [관찰] **Stippl**: 헤드라인 "Plan with AI. Travel together." 히어로에 "Ask Stippl" 입력창이 있고 예시는 "Family road trip through Italy, 10 days". 마지막 CTA 섹션 "Your next trip starts here."에 같은 입력창을 한 번 더 둔다. — [stippl.io](https://www.stippl.io/)
- [관찰] **Layla**: 헤드라인 "AI travel agent that plans and books." 채팅 인사 "Hi, I'm Layla. What kind of trip would you like?"와 "Start planning" 버튼이 있다. 칩은 "Create a new trip", "Inspire me where to go", "Plan a road trip", "Plan a last-minute escape". 실제 타이핑 필드가 있는지는 텍스트로 확인하지 못했다. — [layla.ai](https://layla.ai/)
- [관찰] **Mindtrip**: 헤드라인 "Travel that gets you." 히어로에 입력창이 없고 CTA는 "Set up your travel assistant"/"Get started"다. 예시 문구 칩("Foodie spots, but kid-friendly", "Street food over fine dining" 등)은 히어로가 아니라 아래 기능 섹션의 그림 요소로 쓴다. — [mindtrip.ai](https://mindtrip.ai/)
- [관찰] **Wanderlog**: 헤드라인 "One app for all your travel planning needs". 입력 없이 "Start planning"·"Get the app" CTA만 있다. — [wanderlog.com](https://wanderlog.com/)
- [관찰] **Wonderplan**: 헤드라인 "Craft Unforgettable Itineraries with AI Trip Planner". 입력 없이 CTA "Get started—it's free" 하나만 있다. — [wonderplan.ai](https://wonderplan.ai/)
- [관찰·실패] Perplexity와 Lovable은 로그아웃 홈을 받지 못했다(Perplexity는 "Perplexity" 글자만 받음, Lovable은 403). 이 둘의 홈 구조는 이번 조사에서 확인되지 않았다. — [perplexity.ai](https://www.perplexity.ai/), [lovable.dev](https://lovable.dev/)
- [의견] Replit은 처음 온 사용자에게 입력 칸 3개의 빈칸 채우기(Mad Libs식) 형태를 쓴다는 보도. — [Demand Curve newsletter 270(검색 요약으로만 확인, 원문 미확인)](https://www.demandcurve.com/newsletters/growth-newsletter-270)

### Inferences
- [추정] 입력 먼저 쓰는 곳(Stippl·Layla)은 자유 문장 입력형 제품이다. 우리처럼 구조화된 조건(날짜·반일/종일·출발점·예산·동행·테마)을 받는 제품에는 Replit식 "몇 칸만 채우기"나 축약 폼이 더 가까운 선례다.
- [추정] 계정 요구 경고(SaaSFrame)는 우리에게 반대 방향의 장점이다. 로그인 없이 바로 결과가 나오므로 히어로 근처에 "로그인 없이 1분" 같은 문구로 제출 뒤 동작을 밝히면 된다.
- [추정] 하루 15회 전역 상한이 있으니, 입력을 히어로에 두면 상한 도달 시 안내를 히어로 안에서 보여야 한다. 이 상한 안내 방식은 이번 조사 범위 밖이다.

### Gaps
- ChatGPT·Perplexity·v0·Lovable·Google(Ask Maps/Gemini 여행 계획)·Trip.com TripGenie의 로그아웃 홈 구조는 받지 못해 확인하지 못했다.
- 히어로 형태별 전환율을 비교한 정량 연구는 찾지 못했다.

## Q2. 강한 랜딩 페이지의 섹션 순서와 섹션 수

### Takeaway
관찰한 여행 플래너 홈은 섹션 수가 크게 다르다. Wonderplan은 4개(히어로·기능·CTA 띠·FAQ)이고 Stippl은 13개다. 공통 뼈대는 "히어로 → 제품 모습/기능 → 신뢰(평점·언론·수치) → FAQ 또는 마지막 CTA → 푸터"다. 작은 단일 기능 도구라면 섹션 4~6개 안팎이 선례에 맞는다(추정).

### Cited Findings
- [관찰] **Wonderplan**(4개+푸터): 히어로 → "Everything you need for planning your trip"(기능 4개, 각각 이미지) → CTA 띠 "Try Now" → FAQ 5문항 → 푸터(일본·태국 등 "7-day itineraries" 인기 목적지 링크). 샘플 일정 섹션, how it works, 후기는 없다. — [wonderplan.ai](https://wonderplan.ai/)
- [관찰] **Mindtrip**(8개+푸터): 히어로 → "Learns your style." → "Works for you." → "Keeps you one step ahead."(가격 알림·비 예보 대안 예시 화면) → 기능 카드 4개 → "Shaped by real experience."(가이드 출처) → 후기 5개 → 언론 로고 → 마지막 CTA "Every trip, more you." FAQ는 없다. 같은 CTA 문구를 섹션마다 반복한다. — [mindtrip.ai](https://mindtrip.ai/)
- [관찰] **Wanderlog**(8개, 뒷부분 미확인): 히어로 → "Your itinerary and your map in one view"(일정+지도 스크린샷) → 후기(별점) → 기능 6개 → 언론+수치(8M+ trips, 4.9 App Store) → 앱 설치 → 기능 탭 캐러셀 → 마지막 CTA. 페이지 텍스트가 136k자라 앞 100k자만 읽었고, FAQ·푸터는 확인하지 못했다. — [wanderlog.com](https://wanderlog.com/)
- [관찰] **Stippl**(13개+푸터): 히어로(입력) → "Popular right now"(목적지 카드) → 도시 가이드 → 5단계 how it works(단계마다 AI 프롬프트 예시) → 기능 목록 → 커뮤니티 일정 "Someone already planned your dream trip."(복사 가능) → 수치 → 후기 → 예약 파트너 → 개발 뉴스 → B2B → FAQ 6문항 → 마지막 CTA(입력창 반복). — [stippl.io](https://www.stippl.io/)
- [관찰] **Layla**(4개+푸터): 히어로(채팅+칩) → 사람 상담사 소개 → "Discover."(커뮤니티 일정 카드, 그리드/지도 보기) → "A real travel advisor books every trip." → 뉴스레터. FAQ는 푸터 링크로만 있다. — [layla.ai](https://layla.ai/)
- [가이드] NN/g의 홈페이지 5원칙: ① 홈으로 가기 쉽게 ② 누구이고 무엇을 하는지(왼쪽 위 로고, 무엇을 하는지 말하는 짧은 tagline, 쉬운 말로 된 value proposition, "What Sets Us Apart" 같은 차별점 섹션) ③ 예시로 콘텐츠 보여 주기 ④ 행동 유도(구체적 링크 문구, top task의 CTA를 가장 눈에 띄게, 강조끼리 경쟁 금지) ⑤ 단순하게(관례적 레이아웃, 모션 최소화, 헤드라인 애니메이션 금지, 팝업·스플래시 금지). — [NN/g "Homepage Design: 5 Fundamental Principles", 2024-03-15](https://www.nngroup.com/articles/homepage-design-principles/)

### Inferences
- [추정] 우리 제품에 맞는 최소 순서는 "히어로(한 줄 설명 + 조건 폼 또는 그쪽으로 가는 CTA) → 예시 루트 미리보기 → 3단계 설명 → 데이터 출처·한계(신뢰) → FAQ → 푸터"이고, 5~6개 섹션이면 선례 범위 안이다.
- [추정] 후기·언론 로고·평점 수치는 우리에게 아직 없다. 만들어 넣으면 안 되니(Q6) 신뢰 섹션은 "어디서 온 장소 데이터인지, 무엇을 저장하지 않는지" 같은 사실로 채우는 편이 맞다.
- [관찰→추정] Wonderplan 푸터의 "Japan 7-day itinerary" 링크처럼 목적지·코스별 진입 링크는 작은 서비스도 쓰는 형태다. 우리에게는 "난바 출발 반나절 먹방" 같은 프리셋 링크로 바꿀 수 있다.

### Gaps
- 유틸리티와 SaaS의 평균 섹션 수를 센 통계는 찾지 못했다. 위 숫자는 5개 사이트의 관찰뿐이다.

## Q3. "말하지 말고 보여 줘라": 실제 샘플 결과, 인터랙티브 데모, 예시 칩

### Takeaway
NN/g는 일반 카테고리 링크 대신 실제 콘텐츠 예시를 보여 주라고 권한다. SaaSFrame(2026-11)은 빈 입력창 대신 실제 예시를 먼저 보이라고 한다. 여행 플래너 중 Wanderlog(일정+지도 한 화면), Stippl·Layla(커뮤니티 일정 카드), Mindtrip(예시 알림 화면)이 결과물 모습을 홈에 보여 준다. 우리에게는 "미리 만든 예시 루트 1개(번호 핀·노선도 타임라인·정적 지도) + 조건을 채운 채로 폼을 여는 프리셋 칩"이 근거에 맞고 비용도 없다.

### Cited Findings
- [가이드] 일반 카테고리 링크만 두지 말고 실제 제공물의 구체적 예시를 큐레이션해 보여 주라(예: "Product Spotlight" 링크 대신 추천 상품 자체). 핵심 제공물을 잘못 보이게 하는 시즌·프로모션 콘텐츠에 기대지 말라. — [NN/g 5원칙, 2024-03-15](https://www.nngroup.com/articles/homepage-design-principles/)
- [가이드] "a blank box gives no hint of what to type." 예시는 카테고리가 아니라 완전한 요청 문장으로 쓰고 한 번에 3~4개를 보여라. placeholder는 "Ask anything" 대신 예상 형식의 샘플 프롬프트로 써라. AI가 정확한 값 하나를 필요로 하면 자유 입력 대신 필드나 선택지를 써라. 경험칙: "add one real example before adding any setting." — [SaaSFrame "Prompt Input Design: UX Patterns From 10 AI Products", 2026-11-27](https://www.saasframe.io/md/blog/prompt-input-design-ai-ux)
- [데이터] 같은 글의 수치(2026-11 기준): 30개 제품의 프롬프트 입력 화면 67개 가운데 제안(suggestions)을 붙인 것은 8개 화면, 8개 제품뿐이다. 빈 상자가 아직 다수다. Firecrawl은 입력창 아래 예시 쿼리 4개와 "5 free daily runs" 카운터를 둔다. — [SaaSFrame, 2026-11-27](https://www.saasframe.io/md/blog/prompt-input-design-ai-ux)
- [관찰] Wanderlog 두 번째 섹션 "Your itinerary and your map in one view"는 일정과 지도를 한 화면에 둔 제품 스크린샷이다. — [wanderlog.com](https://wanderlog.com/)
- [관찰] Stippl "Someone already planned your dream trip."는 필터 탭(City·Road trip 등)과 복사 가능한 실제 일정 카드를 둔다. how it works 5단계마다 AI 프롬프트 예시가 붙는다. — [stippl.io](https://www.stippl.io/)
- [관찰] Layla "Discover." 섹션은 일정 카드(기간·제목·목적지·1인 가격)를 그리드/지도 보기로 보여 준다. — [layla.ai](https://layla.ai/)
- [관찰] Mindtrip은 실제 기능 결과처럼 생긴 예시(가격 하락 알림, 비 예보 때 실내 대안 메시지)를 섹션 그림으로 쓴다. — [mindtrip.ai](https://mindtrip.ai/)
- [의견] "Shuffle"이나 "Surprise me" 아이콘으로 탐색을 유도하는 사례(Riff, Leap). — [Growth Unhinged 관련 요약(LinkedIn 경유, 원문 미확인)](https://www.growthunhinged.com/p/the-new-ux-era)

### Inferences
- [추정] 예시 루트는 미리 렌더링한 정적 데이터(빌드 때 고정한 JSON + 정적 이미지)로 만들면 방문자마다 Claude·구글 호출이 없어 비용 제약에 맞는다. 단 구글 정책상 경로·장소 정보를 저장하지 않으니(프로젝트 규칙 D-025) 예시 지도는 구글 Static Map을 방문 때 그리거나 구글이 아닌 그림(노선도 스타일 도식)으로 만들어야 한다. 이 정책 해석은 확인이 필요하다.
- [추정] 프리셋 칩은 자유 문장보다 "조건 묶음"(예: "난바 출발·반나절·먹방·혼자")으로 만들고, 누르면 폼을 그 값으로 채워 여는 편이 SaaSFrame의 "정확한 값은 필드로" 지침과 맞다. 칩을 눌러도 AI를 바로 부르지 않으니 상한을 쓰지 않는다.
- [추정] 칩은 3~4개(SaaSFrame 권장)면 충분하다.

### Gaps
- 홈에 샘플 결과를 보여 줄 때의 전환율 효과를 측정한 공개 A/B 데이터는 찾지 못했다.

## Q4. UX 연구(NN/g·Baymard·web.dev·Smashing)가 말하는 홈·접힘선·스크롤·가치 제안

### Takeaway
NN/g 시선 추적(2018 데이터, 오래된 자료) 결과: 보는 시간의 57%가 접힘선 위, 74%가 첫 두 화면에 몰린다. 사용자는 스크롤하지만 첫 화면이 가치 있어 보일 때만 한다. 그래서 첫 화면에 "무엇을 하는 곳인지 + 핵심 행동"을 두고, 아래에 더 있다는 신호를 줘야 한다.

### Cited Findings
- [연구] 2018 NN/g 시선 추적(참가자 120명, 고정점 13만 개 이상, 1920×1080): 시선 시간의 57%가 접힘선 위(2010년 80%에서 감소), 74%가 첫 두 화면, 약 81%가 첫 세 화면. 페이지 위 20%에 42% 이상. 접힘선 위 시간의 65% 이상이 뷰포트 위쪽 절반. 권고: 우선순위 높은 목표와 주요 CTA는 접힘선 위에 두고, 미니멀 디자인의 "가짜 바닥(false floor)"을 피하고, 잘린 텍스트 등으로 아래 내용이 있음을 알려라. — [NN/g "Scrolling and Attention", 2018-04-15(2024 이전 자료)](https://www.nngroup.com/articles/scrolling-and-attention/)
- [가이드] 무엇을 하는 곳인지 한눈에 전하지 못하면 잠재 고객이 떠난다. tagline은 회사가 무엇을 하는지 말해야 하고 일반적인 환영 문구를 대신해야 한다. value proposition은 보통 서술형 tagline과 히어로 콘텐츠로 전한다. — [NN/g 5원칙, 2024-03-15](https://www.nngroup.com/articles/homepage-design-principles/)
- [가이드] 모션 최소화(자동 재생 영상 피하기, 줄이기 옵션 제공), 로고·tagline·헤드라인을 애니메이션하지 않고 즉시 로드. 팝업·스플래시는 법적으로 필요할 때만. — [NN/g 5원칙, 2024-03-15](https://www.nngroup.com/articles/homepage-design-principles/)
- [의견] 접힘선 위 콘텐츠의 두 임무는 가치 제안을 명확히 설명하는 것과 아래에 가치 있는 내용이 더 있다는 신호를 주는 것. — [CXL "Mastering above the fold"(날짜 미확인)](https://cxl.com/blog/above-the-fold/)

### Inferences
- [추정] 이미 정한 디자인 방향(흰 배경, 장식 모션 없음)은 NN/g 5원칙의 "단순하게·모션 최소화"와 맞는다. 다만 미니멀 화면은 가짜 바닥 위험이 있으니 첫 화면 아래 끝에 다음 섹션(예시 루트)의 윗부분이 살짝 보이게 하는 것이 근거 있는 조치다.
- [추정] 모바일 첫 화면은 높이가 작아 전체 조건 폼(7가지 입력)이 다 들어가지 않을 가능성이 높다. 첫 화면에는 tagline + 핵심 2~3칸(또는 프리셋 칩) + 시작 버튼을 두고, 나머지 조건은 펼치는 형태가 57%/74% 수치와 맞는다.

### Gaps
- Baymard·web.dev·Smashing의 2024~2026 홈/랜딩 관련 1차 자료는 이번 호출 한도 안에서 찾지 못했다. web.dev의 성능 지표(LCP 등)와 홈 구성의 관계도 확인하지 못했다.
- NN/g의 2024년 이후 스크롤 재측정 자료는 찾지 못했다.

## Q5. 모바일 우선 랜딩 패턴(고정 CTA, 엄지 닿는 입력, 짧은 히어로)

### Takeaway
엄지 영역(thumb zone) 개념과 "아래쪽 고정 CTA" 권장은 흔하지만, 근거는 대부분 2016년 Smashing 글과 업체 블로그다. 위 고정과 아래 고정 중 어느 쪽이 나은지는 테스트로 정하라는 반론도 있다. 이 질문에 대한 2024~2026 1차 연구는 찾지 못했다.

### Cited Findings
- [가이드, 2016년·오래됨] 엄지 영역은 한 손 사용 때 가장 편하게 닿는 영역이다(Steven Hoober 연구에서 나온 개념). — [Smashing Magazine "The Thumb Zone", 2016-09](https://www.smashingmagazine.com/2016/09/the-thumb-zone-designing-for-mobile-users)
- [의견] 아래 고정이 맞을 때도 있고 위 고정이 맞을 때도 있으니 테스트해야 한다. — [Conversion Sciences(날짜 미확인)](https://conversionsciences.com/mobile-call-to-action-buttons-best-guidelines-for-placement-copy-design/2/)
- [의견] 모바일 아래 고정 바는 행동 버튼을 엄지 가까이 두지만 읽는 공간을 차지한다. — [AB Tasty "mobile stick to scroll"(날짜 미확인)](https://www.abtasty.com/blog/mobile-stick-to-scroll/)
- [근거 부족] "아래 자연 영역 정확도 96%, 위쪽 61%"라는 수치가 검색 요약에 나왔지만 1차 연구로 추적되지 않아 쓰지 않는다. — (출처 확인 실패)
- [관찰] Stippl은 페이지 마지막에 히어로와 같은 입력창을 다시 둔다. Mindtrip은 섹션마다 같은 CTA를 반복한다. 길게 스크롤한 사용자가 위로 돌아가지 않아도 되게 하는 방식이다(목적 해석은 추정). — [stippl.io](https://www.stippl.io/), [mindtrip.ai](https://mindtrip.ai/)

### Inferences
- [추정] 고정 CTA보다 "섹션 끝마다 같은 시작 버튼 반복 + 마지막에 폼 또는 시작 버튼 한 번 더"가 읽는 공간을 덜 먹으면서 관찰한 사례와 맞는다. 고정 바를 쓴다면 히어로의 시작 버튼이 화면 밖으로 나간 뒤에만 보이게 하는 방식이 절충안이다.

### Gaps
- NN/g·Baymard의 모바일 고정 CTA 관련 2024~2026 자료는 찾지 못했다. 모바일 화면에서 각 경쟁 사이트의 첫 화면이 실제로 어떻게 보이는지는 텍스트 추출이라 확인하지 못했다(브라우저로 375px 캡처 필요).

## Q6. 피할 것(일반적인 AI 랜딩 클리셰)

### Takeaway
보라색 그라데이션·빛 번짐, 어디에나 쓰는 벤토 그리드, "Your AI copilot for X" 헤드라인이 "다 똑같은 AI 사이트"의 표시로 자주 지적된다. 다만 근거는 디자인 에이전시·커뮤니티 의견이고 측정 연구는 없다. 가짜 후기는 NN/g의 "실제 콘텐츠" 원칙과 우리 규칙(지어내지 않기)에 모두 어긋난다.

### Cited Findings
- [의견] 보라색 그라데이션이 신뢰에 부담이 됐고, 보는 즉시 "generic AI sauce"로 거른다는 커뮤니티 의견. — [Indie Hackers "The AI purple problem"(날짜 미확인)](https://www.indiehackers.com/post/the-ai-purple-problem-why-every-ai-brand-looks-the-same-6cb0aa2a02)
- [의견] 공통 특징으로 보라색 빛, 벤토 그리드, "Your AI copilot for X" 헤드라인을 꼽는다. 원인 일부를 장르를 평균 내는 AI 이미지·UI 도구에서 찾는다. — [Ebaq Design "Why AI startups look the same"(날짜 미확인, 에이전시)](https://www.ebaqdesign.com/blog/why-ai-startups-look-the-same)
- [반론] 벤토 그리드를 좋은 레이아웃으로 보는 글도 있다. — [DEV Community "The anatomy of a high-converting AI SaaS landing page"(날짜 미확인)](https://dev.to/thekitbase/the-anatomy-of-a-high-converting-ai-saas-landing-page-with-real-examples-5hj6)
- [의견] 잘되는 사이트는 색 때문이 아니라 복잡한 기술을 몇 초 안에 이해되고 믿을 만하게 만들기 때문이다. — [Veza Digital "Best AI Startup Website Design Examples (2026)"](https://www.vezadigital.com/post/best-ai-website-design-examples)
- [의견] 프롬프트 제품에서 화려한 애니메이션, 창의적인 제안, 영리한 빈 화면을 그 자체로 쓰지 말라("Cool ≠ Useful"). — [Growth Unhinged, 2025-11-19](https://www.growthunhinged.com/p/the-new-ux-era)
- [가이드] 일반 스톡 사진 대신 사업을 보여 주는 정보성 이미지를 쓰고, 헤드라인 애니메이션은 쓰지 말라. — [NN/g 5원칙, 2024-03-15](https://www.nngroup.com/articles/homepage-design-principles/)
- [관찰] 관찰한 여행 플래너 대부분이 후기·평점·언론 로고·사용자 수(Wanderlog 8M+ trips, Stippl 1.5M+ travelers)를 신뢰 장치로 쓴다. — [wanderlog.com](https://wanderlog.com/), [stippl.io](https://www.stippl.io/)

### Inferences
- [추정] 우리는 사용자 수·후기가 없으니 이 신뢰 장치를 흉내 내지 말고 빼는 것이 맞다. 대신 사실로 확인되는 것(오사카 장소 수, 데이터 출처, 로그인 없음·무료, 하루 생성 한도)을 쓴다.
- [추정] 이미 정한 방향(흰 배경, 파랑 강조 하나, 장식 모션 없음, 사진 없음)은 위 클리셰 목록과 겹치지 않는다. 피할 남은 함정은 "AI가 ~을 해 드립니다" 식의 일반 헤드라인이다. NN/g 원칙대로 무엇을 하는지(예: 오사카 하루 동선을 1분 안에) 말하는 tagline이 낫다.

### Gaps
- 클리셰가 전환율에 미치는 영향을 측정한 연구는 찾지 못했다.

## (범위 추가) 홈의 "추가 컨텐츠": 루트+지도 기능으로 이어지는 블록 후보

### Takeaway
관찰한 사이트들에서 기존 기능으로 이어지는 홈 블록은 세 종류다. ① 결과물 모습 미리보기(Wanderlog의 일정+지도, Mindtrip의 예시 화면) ② 누르면 바로 시작하는 프리셋·완성 일정 카드(Stippl·Layla 커뮤니티 일정, Wonderplan 목적지별 7일 일정 링크, Layla 칩) ③ 단계 설명에 실제 입력 예시를 붙이기(Stippl how it works). 셋 다 방문자마다 AI를 부르지 않게 만들 수 있다.

### Cited Findings
- [관찰] Wanderlog "Your itinerary and your map in one view" — 일정과 지도를 같은 그림에 보여 준다. — [wanderlog.com](https://wanderlog.com/)
- [관찰] Stippl "Popular right now" 목적지 카드, "Someone already planned your dream trip." 복사 가능한 일정 카드, how it works 단계별 프롬프트 예시. — [stippl.io](https://www.stippl.io/)
- [관찰] Layla 히어로 칩 4개와 "Discover." 일정 카드(그리드/지도 보기 전환). — [layla.ai](https://layla.ai/)
- [관찰] Wonderplan 푸터 "Most Popular Destinations"의 국가별 7일 일정 링크(Japan 포함). — [wonderplan.ai](https://wonderplan.ai/)
- [가이드] 예시는 카테고리가 아니라 완전한 요청으로, 한 번에 3~4개. — [SaaSFrame, 2026-11-27](https://www.saasframe.io/md/blog/prompt-input-design-ai-ux)

### Inferences
- [추정] 우리 홈에 맞는 블록 후보(모두 방문자당 AI 호출 0):
  1. 예시 루트 미리보기 1개: 미리 만든 결과(번호 장소 + 노선도 타임라인 + 지도 그림)와 "이 조건으로 만들어 보기" 버튼(폼을 같은 조건으로 채움).
  2. 프리셋 칩 3~4개: 조건 묶음(출발점·반일/종일·테마·동행)을 폼에 채우기만 하고 생성은 사용자가 누른다.
  3. 3단계 설명: "조건 고르기 → 1분 기다리기(스트림) → 지도·시간표로 받기". 단계마다 실제 화면 조각을 붙인다.
- [추정] 지도 그림을 홈에 구글 정적 지도로 그리면 방문마다 Static Maps 무료 구간을 쓰고, 구글 결과를 저장하지 않는다는 프로젝트 규칙과도 따져 봐야 한다. 구글이 아닌 노선도 도식으로 그리면 두 문제를 모두 피한다. 이 판단은 프로젝트 규칙 해석이 필요하므로 결정할 일이다.

### Gaps
- 프리셋에서 폼을 미리 채우는 방식의 효과를 다룬 연구는 찾지 못했다.
- 경쟁 사이트의 일정 카드가 누르면 AI를 새로 부르는지 저장된 일정을 여는지는 확인하지 못했다.
