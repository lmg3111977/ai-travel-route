# '잘 모르는 곳' 버튼이 빈틈을 연다

결론부터 말하면 '여행 AI 루트 짜주기'는 버튼 세 개 가운데 **'잘 모르는 곳' 하나만으로 차별화할 수 있다.** 단, 조건이 붙는다. 어느 정도 알려졌는지를 데이터로 정의하고 그 근거를 화면에 보여 줘야 하며, 영업 여부를 확인해야 하고, 대표 명소와 섞어 동선을 짜야 한다. 국내외 주요 서비스 중 "덜 알려진 곳"을 명시적인 옵션으로 두고 기준까지 공개한 곳은 이번 조사에서 하나도 찾지 못했다. 대형 플랫폼의 추천은 오히려 SNS 트렌드, 검색량, 예약량, 리뷰 같은 인기 신호에 기댄다 ([바이라인네트워크](https://byline.network/?p=9004111222611742), [Skift](https://skift.com/2026/10/16/ai-travel-advice-is-less-personal-than-it-seems/)). 반면 '유명한 곳'은 ChatGPT, Google, NOL, 카카오맵이 이미 무료로 해 주는 영역이라 차별점이 되지 않는다. '예쁜 곳'은 이를 직접 재는 공개 API 신호를 이번 조사에서 찾지 못했다. 수요 쪽 근거는 분명하다. 미국 여행자의 AI 이용률은 1년 새 33%에서 56%로 올랐고, 한국은 AI 활용 의향이 98%로 조사국 중 가장 높았다. 그런데 한국의 AI 신뢰도는 20%에 그친다 ([Phocuswright](https://www.phocuswright.com/Travel-Research/Research-Updates/2026/The-fastest-shift-in-travel-behavior-just-became-the-default), [헤럴드경제](https://www.heraldk.com/article/2025072500132991455)). 따라서 이길 수 있는 길은 "더 똑똑한 AI"가 아니라 "검증되고 설명 가능한 숨은 곳 추천"이다. 1인 개발자는 이 MVP를 TourAPI, 관광 빅데이터, 카카오 API로 **지도·경로·장소 데이터 비용 거의 0원**에 만들 수 있다. 비용이 생기는 곳은 Google 평점과 영업 상태를 쓸지, 그리고 LLM 호출이다.

## 이용률은 56%로 올랐지만 신뢰는 20%대에 머문다

AI 여행 계획 시장은 숫자가 크지만 단계마다 숫자가 크게 줄어든다. 측정 대상이 서로 다른 수치를 섞으면 시장을 과대평가하게 되므로, 아래처럼 깔때기로 나눠 보는 것이 정확하다.

| 단계 | 수치 | 대상·시점 | 출처 |
|---|---|---|---|
| AI 활용 의향 | 글로벌 89%, **한국 98%** | 33개국 약 3.7만 명, 2025-04~05 | [헤럴드경제](https://www.heraldk.com/article/2025072500132991455) |
| 실제 사용(계획·예약·현지 지원) | 미국 1H25 33% → 2H25 43% → **1H26 56%** | 미국 활동 여행자, 2026-03 발표 | [Phocuswright](https://www.phocuswright.com/Travel-Research/Research-Updates/2026/The-fastest-shift-in-travel-behavior-just-became-the-default) |
| 실제 사용(계획 또는 여행 중) | APAC 64% | 34개 시장, 2026-01 | [Skift](https://skift.com/2026/04/27/64-of-apac-travelers-use-ai-to-plan-trips-booking-com-laura-houldsworth-on-what-that-means/) |
| 한국 MZ의 AI 탐색 경험 | 47%(동선 짜기 30%, 전체 일정 26%) | 2026-06 보도, 표본 미공개 | [이투데이](https://etoday.co.kr/news/view/2597102) |
| AI를 주된 계획 수단으로 사용 | 미·영 8% | 5,700명 이상, 2026-03 | [Business Wire](https://www.businesswire.com/news/home/20260414532485/en/Expedia-Group-Reveals-The-AI-Trust-Gap-Travelers-Embrace-AI-for-Planning-but-Rely-on-Trusted-Brands-to-Book) |
| AI 여행 어시스턴트 신뢰 | 글로벌 24%, **한국 20%**(완전 신뢰 2%) | 2025 | [헤럴드경제](https://www.heraldk.com/article/2025072500132991455) |
| AI에 예약을 맡기는 것이 편함 | 8% | 2026-03 | [Business Wire](https://www.businesswire.com/news/home/20260414532485/en/Expedia-Group-Reveals-The-AI-Trust-Gap-Travelers-Embrace-AI-for-Planning-but-Rely-on-Trusted-Brands-to-Book) |

한국은 의향은 가장 높으면서 의심도 가장 큰 시장이다. AI가 만든 정보를 다시 확인한다는 응답이 **한국 55%**로 글로벌 42%보다 높았다 ([헤럴드경제](https://www.heraldk.com/article/2025072500132991455)). 한국 MZ세대는 AI와 플랫폼 정보가 다르면 **68%가 검증된 이용자 기록을 따른다**고 답했다 ([이투데이](https://etoday.co.kr/news/view/2597102)). 제품 관점에서 보면, 사용자는 초안을 얻으려고 AI를 열지만 결정은 근거를 보고 내린다는 뜻이다.

"AI 여행 플래너 시장 규모"는 믿을 만한 단일 수치가 없다. 공개된 것은 Research and Markets의 "생성형 AI 여행 시장 2024~2029년 31.7억 달러 증가, CAGR 36.7%" 같은 유료 보고서 보도자료뿐이고, 이마저 기준연도 규모를 공개하지 않는다 ([GlobeNewswire](https://rss.globenewswire.com/news-release/2025/08/15/3134327/28124/en/Generative-AI-in-Travel-Market-2025-2029-to-Witness-36-7-CAGR-Lucrative-Opportunities-in-Itinerary-Generation-Customer-Support-and-Content-Creation.html)). 사업계획서에 쓰려면 정부 통계로 직접 계산하는 편이 설득력 있다. 2025년 국내여행 총지출은 **39.5조 원으로 역대 최대(+7.3%)**였고, 국내여행 경험률은 97.0%였다. 자가용 이용이 84.5%, 사전예약률이 35.4%여서 즉흥 자유여행 비중이 크다 ([뉴데일리](https://www.newdaily.co.kr/site/data/html/2026/06/30/2026063000117.html)). '잘 모르는 곳' 수요도 공식 신호가 있다. 한국관광공사는 2026 트렌드로 "Local Re-creation"을, 2027 트렌드로 "로컬 딥다이브(유명 명소 대신 지역 일상 경험)"를 2년 연속 제시했다 ([한국경제](https://www.hankyung.com/article/202512089337K), [코리안센터뉴스](https://www.koreancenter.or.kr/news/articleView.html?idxno=1446857)). 다만 실제 수요 규모는 아직 작다. 인구 15만 미만 소도시의 내국인 방문은 2023년에서 2026년 사이 **약 3.8%** 늘었을 뿐이다. 인제(+40.3%), 영월(+21.4%)처럼 개별 지역의 급증이 눈에 띌 뿐이다 ([위키트리](https://www.wikitree.co.kr/articles/1148480)). 그래서 '잘 모르는 곳'은 "이미 큰 시장"이 아니라 "커지는 틈새"로 설명하는 것이 정확하다.

## 경쟁자는 많지만 '숨은 곳' 기준을 공개한 곳은 없다

국내 대형 플랫폼의 AI는 대부분 날짜별 일정을 짜는 도구가 아니라 자기 재고 상품을 검색하고 추천하는 도구다. 가장 큰 구조 변화는 **트리플이 2026-11-03 서비스를 종료하고 NOL로 통합된 것**이다. 트리플은 2025-09 'AI 일정 추천받기'를 넣었고 평점 4.8(약 2.7만 건)이던 국내 대표 일정 앱이었다. 10월 중순부터 NOL 계정 전환과 일정 이관을 제공했다 ([App Store 트리플](https://apps.apple.com/KR/app/id1225499481)). 이 통합으로 예약과 분리된 독립 일정 도구 자리가 비었다. NOL은 회원 1,600만 명, 목표 MAU 2,000만을 내세우며 AI 일정을 "상품 탐색·구매"로 잇겠다고 밝혔다 ([비즈워치](https://news.bizwatch.co.kr/article/mobile/2026/09/16/0031)).

| 서비스 | AI 일정·추천 기능 | '숨은 곳' 기능과 기준 | 수익 모델·가격 |
|---|---|---|---|
| NOL(트리플 흡수) | AI 노리(숙소·레저 대화형 추천), AI 자동 일정 생성, '발견' 피드 | 없음. '발견'은 SNS 트렌드, 검색량, 예약량, 리뷰를 씀 ([바이라인](https://byline.network/?p=9004111222611742)) | 예약 수수료, 유료 멤버십 '토핑' ([비즈워치](https://news.bizwatch.co.kr/article/mobile/2026/09/16/0031)) |
| 마이리얼트립 | 럭키글라이드: 최대 6개월치 항공권 가격 분석(일정 생성기 아님) ([디지털데일리](https://www.ddaily.co.kr/page/view/2026020514582654756)) | 확인 안 됨 | 항공·상품 판매 |
| 하나투어 H-AI | 문장 하나로 관광지·맛집·동선 일정 생성. ChatGPT 앱과 KT에 연동 ([MTN](https://news.mtn.co.kr/news-detail/2026061916153691219), [디지털데일리](https://www.ddaily.co.kr/page/view/2026080310452718627)) | 없음. 자사 패키지를 골라 추천 | 패키지 판매 |
| 카카오 카나나(카카오맵) | 지역과 기간을 넣으면 숙소 중심으로 관광지·맛집·동선 코스 생성, 리뷰 AI 요약 ([SBS Biz](https://biz.sbs.co.kr/amp/article/20000325513)) | 'AI메이트 로컬'은 이름만 로컬이고 취향 기반 맛집 추천 ([카카오](https://www.kakaocorp.com/page/detail/11619)) | 카카오톡 예약하기 연결, 수익 구조 비공개 |
| 관광공사 AI 콕콕 | 테마와 숙박 여부를 고르면 순서형 일정 생성 ([디지털데일리](https://www.ddaily.co.kr/page/view/2026062114101509280)) | 의도된 모드 없음. 결과가 시장·식당 위주로 치우쳐 대표 명소가 빠진 것이 결함으로 지적됨 | 공공·무료 |
| Wanderlog | 협업 일정, 링크·릴스로 일정 자동 생성, 영어만 지원 ([App Store](https://apps.apple.com/us/app/wanderlog/id1476732439)) | 별도 필터 없음. 커뮤니티 가이드에 의존 | Pro 연 $31.99~59.99 |
| Layla(2026-07 Expedia 인수) | 대화형 계획에 앱 내 예약 추가, 영어만 지원 ([Skift](https://skift.com/2026/07/31/expedia-acquired-ai-trip-planner-layla-exclusive/), [App Store](https://apps.apple.com/app/id6758730467)) | 앱 소개에 언급 없음 | 월 $9.99, 연 $49.99에 예약 수수료 |
| Mindtrip | POI 1,100만 개 이상과 로컬 가이드 4만 명 이상의 인사이트, SNS 콘텐츠 가져오기 ([Business Wire](https://www.businesswire.com/news/home/20251208469469/en)) | 독립 모드는 없지만 로컬 가이드 큐레이션 DB가 가장 가까움 | 소비자 무료. Expedia·Viator 예약 연결, 관광청·호텔 대상 B2B |
| Google AI Mode / Ask Maps | Canvas 여행 플랜(미국·데스크톱 한정), Ask Maps 150여 개국 영어 출시(한국 언급 없음) ([Google](https://blog.google/products/search/agentic-plans-booking-travel-canvas-ai-mode/), [9to5Google](https://9to5google.com/2026/08/06/google-ask-maps-global/)) | 없음. Maps 리뷰·사진과 이동시간 기준 | 무료. 파트너 예약 연결 |
| ChatGPT(Expedia·Booking 앱) | 2025-10 앱 입점, 실시간 호텔·항공 재고 ([Expedia](https://www.expedia.com/newsroom/smart-trip-planning-new-expedia-app-in-chatgpt-to-plan-your-trip)) | 없음 | 무료 사용, OTA에서 예약 |
| Booking.com | "조사는 AI에서, 예약은 Booking에서" 전략, 리뷰 4억 건 ([Skift](https://skift.com/2026/11/03/booking-com-bets-it-can-close-the-trips-that-chatgpt-and-gemini-start/)) | 없음 | 예약 수수료 |
| Trip.com TripGenie | AI 경유 주문 전년 대비 약 400%, 상호작용의 약 60%가 예약 관련 ([AAP](https://www.aap.com.au/aapreleases/cision20260315ae09481)) | 없음. "현지인처럼" 질의가 많다고만 언급 | 예약 수수료 |

표에서 보듯 경쟁자들의 공통점은 **추천이 예약 재고와 인기 신호로 수렴한다**는 것이다. 숨은 명소를 전면에 내세우는 쪽은 Glimpse AI, Like A Local AI 같은 해외 인디 앱 정도이고, 이들은 LLM에 위치·비전 인식을 결합한다 ([NewsBytes](https://www.newsbytesapp.com/news/science/ai-apps-uncovering-hidden-local-gems/story)). 국내 앱 Routly는 생성 일정에 "숨은 명소"가 들어간다고 홍보하지만 별도 모드나 기준은 없고, 구독형(RoutlyAI 월 12,000원, 연 55,000원)이다 ([App Store Routly](https://apps.apple.com/kr/app/ai-%EC%97%AC%ED%96%89-%ED%94%8C%EB%9E%98%EB%84%88-routly-%EC%97%AC%ED%96%89%EA%B3%84%ED%9A%8D-%ED%8A%B8%EB%9E%98%EB%B8%94%EB%A1%9C%EA%B7%B8/id6739970950)).

정정할 사항이 하나 있다. 앞선 대화에서 "Trip Planner AI가 Layla에 합병됐다"고 말했지만, **이는 확인되지 않은 내용이다.** Expedia의 Layla 인수를 다룬 Skift와 PhocusWire 기사, Layla 앱스토어 페이지 어디에도 그런 내용이 없었다. 확인된 인수는 두 건이다. Layla가 2024년 2월 Roam Around를 인수했고 ([TechCrunch](https://techcrunch.com/2024/02/12/travel-startup-layla-acquires-flyr-backed-ai-itinerary-building-bot)), Expedia가 2026년 7월 Layla를 인수했다 ([Skift](https://skift.com/2026/07/31/expedia-acquired-ai-trip-planner-layla-exclusive/)). 순수 구독형 독립 플래너가 무료 OTA·빅테크 기능에 밀려 인수로 정리되는 흐름은 이 사례로 확인된다. 1인 개발자가 구독료로 수익을 낼 생각이라면 이 점을 염두에 둬야 한다.

## 사용자는 '유명한 곳만 나온다'와 '대표 명소가 빠졌다'에 모두 불만이다

가장 많이 기록된 실패는 환각과 오래된 정보다. 2026년 8월 미국 조사에서 AI를 써 본 여행자의 **55%가 잘못된 추천을 한 번 이상 받았다.** 유형은 가격·영업시간 오류 27%, 매진 21%, **존재하지 않는 장소 16%**, 폐업 10%였다. 이 조사는 컨시어지 회사가 수행했다는 이해관계가 있다 ([Stacker/Greetwell](https://stacker.com/stories/travel/survey-ai-hallucinated-travel-destinations-1-6-users)). 극단적인 사례로, 페루의 가짜 명소 "Sacred Canyon of Humantay"를 찾아간 관광객이 US$160을 내고 고지대에 고립됐고, 이 일은 OECD AI 사고로 등록됐다 ([OECD.AI](https://oecd.ai/en/incidents/2025-09-29-8b4f)). 여기서 중요한 점은 존재 여부(16%)보다 "지금 열려 있는가"라는 문제(영업시간·폐업·매진 합계)가 훨씬 흔하다는 것이다. 숨은 곳일수록 정보가 적어 이 위험이 커진다. 따라서 '잘 모르는 곳' 버튼에는 **영업 상태 검증이 선택이 아니라 필수**다.

두 번째 실패는 동선이다. LLM은 지도 없이 거리를 말로 추정하기 때문에 이동시간을 낙관적으로 잡는다. Perplexity가 "아주 가깝다"고 한 두 장소가 실제로는 고속도로변을 38분 걸어야 하는 거리였고, ChatGPT는 미시간 호수를 가로질러 운전하라고 제안했다 ([AFAR](https://www.afar.com/magazine/the-most-common-mistakes-ai-makes-when-planning-travel)). 그러므로 루트는 LLM이 아니라 경로 API로 계산해야 한다.

세 번째가 이 아이디어의 핵심 근거인 유명지 편향이다. Skift Research가 ChatGPT, Gemini, Claude에 반복 질의한 결과, 상위 5개 목적지가 추천의 **38%**를 차지했다. 실제 글로벌 입국객 집중도(약 40%)와 거의 같은 수준이다. 페르소나를 바꾸면 설명 문구는 바뀌었지만 추천 목적지는 거의 바뀌지 않았다 ([Skift](https://skift.com/2026/10/16/ai-travel-advice-is-less-personal-than-it-seems/)). Google AI 응답 8만 건을 분석한 결과도 같았다. 질문이 구체적일수록 추천이 소수 목적지에 더 몰렸다 ([SALT.agency](https://salt.agency/?p=18879676)). 그런데 국내에는 반대 방향의 실패가 있다. 관광공사 AI 콕콕은 '문화·역사'를 골라도 문경새재를 빠뜨리고 시장과 식당 위주로 추천했다. 추천된 시장 상점 일부는 주말 오후에 문을 닫았고, 조건을 바꿔 다시 요청해도 결과가 거의 같았다 ([디지털데일리](https://www.ddaily.co.kr/page/view/2026062114101509280)). 결국 사용자가 원하는 것은 "숨은 곳만"이 아니다. **대표 명소를 확보한 위에 근거 있는 대안을 얹는 것**이다.

네 번째는 출력 형식이다. 미국 여행자 1,015명 조사에서 **63%가 큐레이션된 10개 후보 목록**을 선호했고, AI가 짠 단일 일정을 선호한 사람은 **7%**에 그쳤다 ([Skift](https://skift.com/2026/10/16/ai-travel-advice-is-less-personal-than-it-seems/)). 이 결과는 "버튼 하나로 완성 루트 하나"라는 원래 구상에 정면으로 맞선다. 루트를 기본으로 제시하되 장소마다 2~3개 대안 카드로 바꿀 수 있게 하는 편이 맞다. 마지막으로 수익 편향 우려가 있다. 23개 모델 실험에서 스폰서 우선 지시를 받은 18개 모델이 절반 넘게 2배 이상 비싼 스폰서 항공편을 골랐다. 다만 이는 지시를 따른 결과이며 상용 서비스의 실태를 보여 주는 것은 아니다 ([View from the Wing](https://viewfromthewing.com/chatgpt-grok-and-other-ai-travel-agents-picked-1500-sponsored-flights-over-500-fares/)). 예약 재고가 없는 1인 서비스에게는 이 점이 오히려 "예약 상품과 무관한 추천"이라는 신뢰 자산이 될 수 있다.

## '잘 모르는 곳'은 리뷰 수와 지역 방문자 수로 정의할 수 있다

차별화의 실체는 "얼마나 알려졌나"를 숫자로 정의하는 데 있다. 이 신호를 주는 API는 생각보다 적다. 장소 단위로 리뷰 수와 평점을 주는 곳은 **Google Places (New)의 `userRatingCount`·`rating`(Enterprise 등급)**과 **Foursquare의 `popularity`·`stats`(Premium 등급)** 두 곳뿐이다 ([Google](https://developers.google.com/maps/documentation/places/web-service/data-fields), [Foursquare](https://docs.foursquare.com/fsq-developers-places/reference/response-fields)). 카카오 로컬과 네이버 지역검색은 평점, 리뷰 수, 영업 상태 필드가 없다 ([Kakao](https://developers.kakao.com/docs/ko/local/dev-guide), [NAVER API HUB](https://api.ncloud-docs.com/docs/naver-api-hub-search-local)). 대신 한국관광공사가 KT·SKT 모바일 데이터 기반의 **시군구 단위 방문자 수**와 외지인 비율·체류 강도를 담은 **관광 수요 강도** API를 무료로, 이용허락범위 제한 없이 제공한다 ([공공데이터포털 15101972](https://www.data.go.kr/data/15101972/openapi.do), [15151868](https://www.data.go.kr/data/15151868/openapi.do)).

| 소스 | 인기도 신호 | 영업 상태 | 저장·가공 | MVP 비용 |
|---|---|---|---|---|
| TourAPI KorService2 | 없음(등재 여부 자체가 신호) | 동기화 목록으로 삭제 추적, 운영시간은 텍스트 | **제한 없음**(이미지는 공공누리 1·3유형) | 무료 ([15101578](https://www.data.go.kr/data/15101578/openapi.do)) |
| 관광 빅데이터 | 지역 단위 방문자, 외지인 비율 | 없음 | 제한 없음 | 무료, 개발계정 1,000건 |
| Google Places (New) | `userRatingCount`(Enterprise) | `businessStatus`(Pro) | **place ID만 저장, 좌표는 30일** | Enterprise 월 1,000건 무료, 이후 1,000건당 $20 ([Pricing](https://developers.google.com/maps/billing-and-pricing/pricing)) |
| Foursquare | `popularity`(발걸음 기반, Premium) | `date_closed`(Pro) | 미확인 | Premium 1,000건당 $18.75 ([Pricing](https://foursquare.com/pricing/)) |
| 카카오 로컬·경로 | 없음 | 없음 | 약관 미확인 | 장소 검색 일 10만 건, 자동차 길찾기 일 1만 건, 대중교통·도보 일 1,000건 무료 ([쿼터](https://developers.kakao.com/docs/latest/ko/getting-started/quota)) |
| 네이버 클라우드 Maps | 없음 | 없음 | 약관 미확인 | Directions 5 월 6만 건 무료 ([ncloud](https://m.ncloud.com/product/applicationService/maps)) |

이 신호들을 조합하면 다음 구조가 나온다. TourAPI에 등재돼 공공이 검증한 장소를 뼈대로 삼는다. 그중 **Google 리뷰 수가 적고 소속 시군구의 방문자 백분위나 외지인 비율이 낮은 곳**을 '잘 모르는 곳' 후보로 고른다. 그리고 "리뷰 37건, 이 지역 방문자 하위 20%"처럼 근거를 카드에 그대로 노출한다. 이렇게 하면 경쟁자 누구도 공개하지 않는 '기준'이 곧 제품이 되고, 한국 사용자의 낮은 신뢰(20%)를 근거 표시로 정면 돌파할 수 있다. 다만 두 가지 함정이 있다. 첫째, 2026년 4월 MAU가 네이버지도 2,925만, 카카오맵 1,277만인데 구글맵은 908만이라 ([Daum/코리아중앙데일리](https://v.daum.net/v/20260825144149583)), 국내 장소의 Google 리뷰 수는 외국인과 관광지 쪽으로 치우쳐 있을 가능성이 크다. "리뷰가 적다"가 "숨어 있다"가 아니라 "구글 사용자가 안 간다"를 뜻할 수 있다는 얘기다. 이 커버리지를 정량으로 측정한 자료는 찾지 못했으므로 직접 표본을 검증해야 한다. 둘째, Google 정책은 place ID를 뺀 Places 콘텐츠의 사전 조회·캐싱·저장을 금지하고, 지도 위에 표시할 때는 Google 지도를 쓰도록 요구한다 ([Google Places Policies](https://developers.google.com/maps/documentation/places/web-service/policies)). 따라서 리뷰 수로 계산한 점수를 DB에 미리 저장하거나 카카오 지도 위에 Google 평점을 표시하는 구성은 정책과 충돌할 가능성이 크다. 점수는 요청 시점에 계산하고, Google 데이터는 지도 밖 카드에 Google 로고와 함께 보여 주는 쪽이 안전하다. 이 회색 지대는 약관 원문을 따로 검토해야 한다.

폐업 필터는 두 단계로 건다. 먼저 TourAPI 동기화 목록으로 삭제된 콘텐츠를 걸러 내고, 최종 후보 몇 곳만 Google Place Details Pro로 `businessStatus`를 조회해 `CLOSED_PERMANENTLY`와 `CLOSED_TEMPORARILY`를 뺀다 ([Google](https://developers.google.com/maps/documentation/places/web-service/data-fields)). 경로는 Google이 쓸 수 없다. 2026년 8월 기준 Google Maps는 한국에서 자동차·도보 턴바이턴 길찾기를 제공하지 않는다 ([Daum](https://v.daum.net/v/20260825144149583)). 그래서 2026-07에 새로 공개된 **카카오 대중교통·도보 경로 API**가 뚜벅이 여행에 가장 잘 맞는다 ([Kakao DevTalk](https://devtalk.kakao.com/t/api-notice-on-new-kakao-map-api-features-and-free-quota-policy/150222)).

'예쁜 곳' 버튼은 한계를 솔직히 밝혀야 한다. 조사한 API 중 "예쁨"을 직접 재는 필드는 없다. TourAPI 이미지와 분류체계, 또는 LLM의 장소 설명 분류로 대신하는 방법이 떠오르지만, 이번 조사로 검증된 방법은 아니다. MVP에서는 이 버튼을 '사진 명소' 같은 TourAPI 카테고리 기반 테마로 좁히는 편이 안전하다.

## 1인 MVP는 지도·장소 데이터 비용 0원으로 4개 화면이면 된다

SSAFY 교육생이 Vue와 FastAPI로 바이브코딩할 때 현실적인 범위는 **"한 권역 × 당일~1박 × 버튼 3개 × 근거 카드"**다. 전국을 다루려 하지 말고, 소도시 방문 증가가 확인된 인제·영월·문경 같은 권역 하나를 골라 TourAPI 데이터를 자체 DB(예: PostgreSQL)에 적재하는 것으로 시작한다. TourAPI는 15종 약 26만 건 규모이고 저장 제한이 없으므로 ([studygov.kr](https://studygov.kr/blog/13071-tourism-info-service/)) 이 단계가 가능하다. 화면은 네 개면 충분하다. 지역·기간 입력 화면, 버튼 3개 선택 화면, 카카오 지도 위 루트와 장소별 대안 카드 화면, 공유용 일정 이미지 화면이다. 백엔드 흐름은 이렇다. DB에서 후보를 고르고, 버튼별로 가중치를 바꿔 점수를 매긴다('유명한 곳'은 리뷰 수와 방문자 수 상위, '잘 모르는 곳'은 하위에 대표 명소 1곳 고정). 그다음 카카오 경로 API로 순서를 정하고, LLM은 추천 이유 문장과 TourAPI 운영시간 텍스트 파싱에만 쓴다. LLM이 장소를 지어내지 못하게 DB에 있는 장소 ID로만 답하도록 제한하는 것이 환각 16% 문제에 대한 구조적 해법이다.

비용은 Google을 어떻게 쓰느냐에 따라 갈린다. 데이터 노트의 가정(월 1,000명 × 2회 × 회당 후보 30곳)을 적용하면 다음과 같다.

| 구성 | 월 호출량 | 월 예상 비용 |
|---|---|---|
| TourAPI·관광 빅데이터·카카오 검색·경로만 사용 | 경로 약 2만 건(카카오 자동차 일 1만 건 무료 범위 안) | **0원** |
| 후보 30곳 전부 Google Enterprise(평점·리뷰 수·영업시간) | 6만 건 | **약 $1,180** |
| 최종 10곳만 Google Enterprise | 2만 건 | **약 $380** |
| 최종 10곳 `businessStatus`만 Google Pro | 2만 건 | **약 $255** |

위 수치는 Google 공식 단가(Place Details Enterprise 1,000건당 $20, 무료 1,000건 / Pro $17, 무료 5,000건)로 계산했다 ([Google Pricing](https://developers.google.com/maps/billing-and-pricing/pricing)). Google은 캐싱을 금지하므로 같은 장소를 여러 사용자가 조회해도 매번 과금된다. 그래서 첫 MVP는 **Google 없이 0원 구성으로 내고, 데모와 포트폴리오 단계에서만 Google 무료 구간(Enterprise 월 1,000건, Pro 월 5,000건) 안에서 리뷰 수를 붙이는** 순서가 맞다. 카카오는 2026-07-21부터 개발자 계정당 처음 활성화한 앱 하나만 무료 쿼터를 주므로 ([Kakao DevTalk](https://devtalk.kakao.com/t/api-notice-on-new-kakao-map-api-features-and-free-quota-policy/150222)), 개발용과 운영용 앱을 따로 만들지 말아야 한다. 대중교통·도보 경로는 일 1,000건을 넘으면 건당 10원이 붙는다. 공용 Overpass(OSM)는 상업 서비스의 백엔드로 쓰면 정책 위반이다 ([OSM Wiki](https://wiki.openstreetmap.org/wiki/Overpass_API)).

이 추정에서 빠진 비용이 있다. **LLM API 호출비와 서버·DB 호스팅비는 이번 조사 노트에 근거 자료가 없어 금액을 제시하지 않는다.** 실제 총비용은 위 표에 이 두 항목을 더한 값이다. 모델을 고를 때 공식 가격표를 따로 확인해야 한다. 수익화 쪽에서는 구독보다 숙박 제휴가 현실적이다. 국내 여행에서 사전예약 비중이 가장 높은 품목은 숙박(29.3%)이고 ([뉴데일리](https://www.newdaily.co.kr/site/data/html/2026/06/30/2026063000117.html)), AI에 결제를 맡기는 것을 신뢰한다는 한국 MZ는 22%뿐이다 ([이투데이](https://etoday.co.kr/news/view/2597102)). 장기적으로는 Mindtrip(관광청 35곳 이상)과 GuideGeek(DMO 고객 70곳 이상)처럼 지자체·관광재단에 "우리 지역 숨은 곳 루트"를 화이트라벨로 파는 B2B 경로가 가장 잘 맞는다 ([Business Wire](https://www.businesswire.com/news/home/20251208469469/en), [Wikipedia](https://en.wikipedia.org/wiki/GuideGeek)). 소도시 방문을 늘리려는 지자체의 이해와 '잘 모르는 곳' 버튼의 목적이 정확히 겹치기 때문이다.

## Conclusion

이 시장에서 남은 빈틈은 "AI가 일정을 짜 준다"는 기능이 아니다. 그 기능은 이미 무료이고 흔하다. 빈틈은 **"왜 이곳이 덜 알려졌다고 판단했는지, 지금 열려 있는지"를 증명하는 계층**이다. 대형 플랫폼은 예약 재고와 인기 신호에 묶여 있어서 이 계층을 구조적으로 만들기 어렵고, 범용 LLM은 학습 자료가 많은 곳으로 쏠린다. 1인 개발자의 약점인 예약 재고가 없다는 점은 여기서 오히려 중립성이라는 강점이 된다. 아이디어를 다듬는다면 세 버튼을 대등하게 두기보다 '잘 모르는 곳'을 간판 기능으로 세우고, '유명한 곳'은 그 루트의 닻(대표 명소 1곳)으로 흡수하는 쪽이 낫다. 출력은 단일 루트 대신 근거가 붙은 대안 카드로 바꾸는 쪽이 사용자 선호(63% 대 7%)와 맞는다.

미해결 질문도 남아 있다. 국내 장소에서 Google 리뷰 수가 '알려진 정도'를 얼마나 대표하는지, 카카오·네이버 약관이 결과 저장과 타사 데이터 결합을 어디까지 허용하는지, 그리고 NOL로 옮겨 간 트리플 사용자가 실제로 독립 일정 도구를 찾고 있는지는 확인되지 않았다. MVP의 첫 번째 실험은 기능 추가가 아니라 이 세 가지를 검증하는 것이어야 한다. 특히 한 권역의 '잘 모르는 곳' 후보 30곳을 현지 방문이나 리뷰로 직접 확인해, 점수가 실제 체감과 맞는지부터 보는 것이 좋다.
