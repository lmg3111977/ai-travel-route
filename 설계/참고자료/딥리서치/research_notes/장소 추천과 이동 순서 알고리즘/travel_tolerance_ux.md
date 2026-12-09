# 이동 허용 정도(travel tolerance) UX와 알고리즘 제약 변환

조사일 2026-12-09. 웹 검색 약 16회(검색 요약 + 일부 원문 확인). 원문을 직접 연 것은 MDPI Tongli 논문, travelvoice NAVITIME 기사, Citymapper Walk Less 페이지 3건이고, 나머지는 검색 결과 요약에 근거한다(아래 각 줄에 표시).

## 1. 기존 제품은 이동 부담을 어떤 선택지로 받는가

### Takeaway
길찾기 앱(Google Maps, Citymapper, NAVITIME, 乗換案内)은 이동 부담을 "거리 한도"가 아니라 **경로 우선순위**(덜 걷기, 환승 적게, 계단 없음, 비 피하기)와 **걷는 속도**로 받는다. 여행 일정 앱(NAVITIME Travel, Layla, 트리플)은 **이동수단**(도보/대중교통/차)과 **여행 페이스**(빡빡/느긋)로 받는다. 확인된 범위에서 "반경 N km"나 "이동 1시간" 같은 숫자형 허용치를 메인 선택지로 둔 대표 제품은 찾지 못했다.

### Cited Findings
- Google Maps 대중교통 길찾기 Options의 경로 선택지: "Best route", "Fewest transfers", "Least walking", 그리고 "Wheelchair accessible"(한 번에 하나의 우선순위 선택). 휠체어 옵션은 2018년 런던·뉴욕·도쿄·멕시코시티·보스턴·시드니에서 시작 — [Google Support: Accessibility in Google Maps](https://support.google.com/gmm/answer/3139292?hl=en), [Google Blog 2018](https://blog.google/products/maps/introducing-wheelchair-accessible-routes-transit-navigation/) (검색 요약 근거, 원문 미확인)
- Citymapper "Walk Less": 여행 입력 후 탭하는 버튼. 문구는 "Find the route with the least walking, ranked by duration of outdoor walk". 비·더위·습도 때 실외 도보를 줄이는 용도로 설명. Routing Powers는 "우선순위별 필터 묶음" — [Citymapper: Routing Power – WALK LESS](https://content.citymapper.com/i/2548/routing-power-walk-less) (원문 확인)
- Citymapper "Step-free": 누구에게나 무료, 이동 시간보다 단순함을 우선하고 이동 약자 기준으로 도보 시간을 조정 — [Citymapper: Step-free routing](https://citymapper.com/news/2262/step-free-routing) (검색 요약 근거). 과거 "Cold Safe"(도보 최소화) 기능도 있었음 — [Citymapper: Cold Safe](https://citymapper.com/news/1084/minimize-walking-time-with-cold-safe)
- NAVITIME: 2024년 도보 경로에 "坂道が少ないルート"(언덕이 적은 길) 추가 — [Impress Watch](https://www.watch.impress.co.jp/docs/news/1615130.html). 乗換NAVITIME에는 붐비지 않는 "各駅停車でゆっくりルート"도 있었음 — [Impress Watch 이미지 페이지](https://www.watch.impress.co.jp/img/ipw/docs/1374/098/html/1_o.png.html) (검색 요약 근거)
- ジョルダン乗換案内: 앱이 사용자의 걷는 속도를 약 1분 걸어서 측정하고, 도보·환승 시간을 포함한 "移動総時間"을 개인화. 설정 위치는 "検索設定 → 検索条件 → 乗換時間" 탭 — [newscast.jp 보도자료](https://newscast.jp/news/5847358) (검색 요약 근거). "ゆっくり/少し急いで" 같은 프리셋 라벨이 있는지는 확인 못 함.
- ANA tabicube(경로 검색): 도보 이동 시간을 3단계로 조정 가능 — [ANA](https://www.ana.co.jp/ja/jp/guide/prepare/tabicube/accessibility/) (검색 요약 근거, 단계 라벨 미확인)
- NAVITIME Travel AI 여행 플랜(2025-02): 선택 항목은 여행 일정("日帰り"/"1泊2日"), 지역, **이동수단 "公共交通機関"·"車"·"自転車"·"徒歩"**(수단별 플랜 비교 가능), 여행 목적. AI가 "各スポットの位置関係や移動手段を考慮した効率的なルート"를 만듦. 거리·시간 숫자 제약은 기사에 없음 — [travelvoice 2025-02-28](https://www.travelvoice.jp/20250228-157255) (원문 확인)
- NAVITIME Travel(2026-09): ChatGPT 등 대화 텍스트를 붙여 넣으면 스팟을 추출해 공공교통/차 각각에 맞춘 "1日で現実的にまわりきれる" 플랜을 자동 제안, 체류 시간·순서 수동 편집 가능 — [travelvoice 2026-09-16](https://www.travelvoice.jp/20260916-160522) (검색 요약 근거)
- Layla: 프롬프트에 "pace (packed vs slow)"를 넣으라고 안내하고, 페이스에 맞춰 일정 길이를 조정한다고 주장. 지도에 정류장 간 실제 도보 시간을 표시 — [Layla blog: how to plan a trip with AI 2026](https://layla.ai/blog/news-and-tips/how-to-plan-a-trip-with-ai-2026), [Layla vs Mindtrip](https://layla.ai/blog/news-and-tips/layla-vs-mindtrip-trip-planning-ai) (Layla 자사 마케팅 글)
- Layla는 Mindtrip이 페이스를 이해하지 못한다고 주장 — 같은 Layla 비교 글(경쟁사 주장, 독립 확인 못 함)
- Wanderlog: 지도에 장소 간 거리·운전 시간 표시, 경로 최적화가 이동 시간을 줄이도록 순서를 재배치. 페이스나 이동 허용치 설정은 찾지 못함 — [wanderlog.com](https://wanderlog.com), [App Store](https://apps.apple.com/sg/app/id1476732439) (검색 요약 근거)
- 트리플: "갈 곳만 선택하면 동선과 일정이 뚝딱", 홈에서 "AI 일정 추천받기" 진입 — [App Store 트리플](https://apps.apple.com/KR/app/id1225499481). 이동수단·도보 허용치 선택 여부는 확인 못 함.
- 놀유니버스(트리플 포함) AI 컨시어지: "얼리 체크인 가능한 호텔만" 같은 조건을 말로 더하면 일정을 다시 구성, 지도 기반 루트 화면 — [ZDNet Korea 2025-07](https://zdnet.co.kr/view/?no=20250708162003)
- 트립닷컴 한국어 가이드: AI 일정을 "이동 강도를 조절하면서" 수정하라고 조언; 다른 가이드는 "하루 주요 일정 2개" 같은 조건을 주면 "이동 부담이 적고 쉬는 시간이 있는 일정"이 된다고 설명 — [Trip.com 가이드](https://kr.trip.com/guide/info/ai-travel.html), [tilnote](https://tilnote.io/pages/69fa00fb9e1522c1a6b3d659) (검색 요약 근거)

### Inferences
- 업계 표준 어휘는 세 갈래다: (a) **덜 걷기**(Least walking / Walk Less / 歩きが少ない), (b) **이동수단**(도보·대중교통·차), (c) **페이스**(빡빡/느긋). "근거리/상관없음/1시간"은 이 중 어느 것과도 정확히 겹치지 않는 새 축이라 사용자가 처음 보는 개념일 수 있다.
- 숫자 시간 한도를 메인 선택지로 쓰는 제품이 안 보이는 것은, 숫자를 주면 "합계냐 구간당이냐"를 설명해야 하고 실제 결과가 숫자를 넘으면 신뢰가 깨지기 때문으로 보인다(추론, 출처 없음).

### Gaps
- 카카오맵·네이버 지도의 대중교통 옵션 라벨(예: "최소 도보", "최소 환승"), 마이리얼트립 AI 일정, Klook/KKday 일정, TripAdvisor trip builder, Google의 Gemini 기반 trip planning, 오사카 공식 관광 플래너의 선택지는 이번 조사에서 확인하지 못했다(검색 호출 한도).
- 트리플 AI 일정의 실제 입력 항목(동행·스타일·이동수단 여부)은 앱 화면 확인 필요.

## 2. 어떤 차원이 중요하고, 관광객이 이해하기 쉬운가

### Takeaway
학술 근거로는 **걷는 거리**가 관광지 선택의 가장 큰 억제 요인이고, 사람이 실제로 받아들이는 도보 거리는 흔히 쓰이는 400 m/800 m 기준보다 넓게 흩어진다. 관광객용 실증 "허용 미터 수" 단일 값은 찾지 못했다. 이해하기 쉬운 축은 "걷기 많이/적게"와 "한 동네 안/여러 동네"이고, 합계 시간·구간당 시간은 설명이 필요하다.

### Cited Findings
- 중국 퉁리 고진(0.83 km², 명소 24곳) 관광객 272명, 관측 1,444건 다중정지 선택 모델: 도보 거리 계수 β_d = −0.0051/m(t = −25.5)로 핵심 억제 요인. 이미 방문한 곳은 −808 m 가치, 체크인 명소 하나 추가는 +229 m 가치, 리뷰 점수 1 단위는 +48 m. 보행 환경 개선(β_d × 0.9)으로 1인당 방문 수 5.27 → 5.39(+2.3%) — [Mao et al. 2021, Sustainability 13(23):12990](https://mdpi.com/2071-1050/13/23/12990) (원문 확인; 본문과 표의 부호 불일치 있음)
- 같은 계열 연구: 관광객 명소 선택에서 도보 거리가 가장 중요한 변수이고 중심부 명소를 선호 — [MDPI Sustainability 17(12):5311](https://mdpi.com/2071-1050/17/12/5311) (검색 요약 근거)
- 관광객 보행은 주민 보행과 유의하게 달라서 주민 데이터로 대체하기 어렵다 — [IJTC 2018 editorial](https://dx.doi.org/10.1108/IJTC-09-2018-098) (검색 요약 근거)
- 400 m(버스)·800 m(철도) 도보권은 선진국의 "기본 계획 목표"(관례)이며 측정된 허용치가 아님. 몬트리올 자료: 버스 도보 85퍼센타일 약 524 m, 통근철도 약 1,259 m. 퍼스에서는 역까지 800 m보다 훨씬 많이 걸음 — [El-Geneidy et al., Transportation (Springer)](https://link.springer.com/doi/10.1007/s11116-011-9341-1), [JTLU](https://jtlu.org/index.php/jtlu/article/view/11/39) (검색 요약 근거)
- 고령자: 산호세에서 인지 도보 시간 5분 증가당 대중교통 이용 빈도가 비운전자 5%, 운전자 25% 감소(버펄로에서는 유의하지 않음) — [PMC3538606](https://pmc.ncbi.nlm.nih.gov/articles/PMC3538606) (검색 요약 근거)
- 폴란드 산업유산 사례: 앵커 지점 반경 1,500 m, "15분 이내 도보"를 방법론상 기준으로 사용(실측 허용치 아님) — [Naramski & Herman, Silesian Univ. Tech.](https://managementpapers.polsl.pl/wp-content/uploads/2025/12/234-Naramski-Herman.pdf) (검색 요약 근거)
- Citymapper Step-free는 이동 약자용으로 도보 시간을 따로 조정 — [Citymapper](https://citymapper.com/news/2262/step-free-routing)

### Inferences
- 차원별 이해도(추론):
  - **걷기 많이/적게**: 가장 직관적(Google·Citymapper가 쓰는 말). "걷기 싫다"는 사용자 불만과 바로 맞는다.
  - **반경/한 동네**: "난바·도톤보리 근처만"처럼 지명으로 이해된다. 오사카는 미나미/키타/오사카성/USJ/신세카이 등 권역이 뚜렷해 "한 권역 안"이 설명하기 쉽다.
  - **구간당 최대 이동**: "한 번에 20분 넘게 안 타기"는 이해되지만 숫자 선택이 부담.
  - **하루 합계 이동 시간**: 체감과 어긋나기 쉽다(머무르다 들르는 서비스 특성상 사용자가 합계를 재지 않음).
  - **환승 횟수·택시 허용**: 길찾기 단계의 문제라 장소 추천 화면 메인 컨트롤로는 과함.
- 퉁리 수치를 그대로 쓰면 "명소 하나 더 = 약 230 m 더 걸을 가치"라는 감각 정도만 참고 가능(작은 고진, 중국 관광객 대상이라 오사카 도시 관광에 바로 옮기기 어렵다).

### Gaps
- 한국인 일본 여행자의 도보 허용치·"많이 걸어서 힘들었다" 같은 불만 비율을 다룬 한국관광공사·JNTO 조사 수치는 찾지 못했다.
- 가족(아이 동반)·고령 관광객의 일일 도보 거리 실측치(예: 하루 걸음 수) 출처 미확보.

## 3. 각 선택지를 어떻게 제약·가중치로 바꾸고, 후보가 모자라면 어떻게 하는가

### Takeaway
학계의 관광 일정 문제(TTDP, 오리엔티어링 문제)는 **시간 예산을 하드 제약**으로 두고 점수(만족도)를 최대화하는 것이 표준이다. 제품들은 대개 이동 선호를 **우선순위(가중치) 정렬**로 처리한다(Citymapper: 실외 도보 시간 순 정렬). 후보 부족 시 처리 방식(fallback 문구)에 대한 공개 자료는 찾지 못했다.

### Cited Findings
- TTDP의 가장 널리 쓰이는 모델은 오리엔티어링 문제: 시간 한도 안에 출발점으로 돌아오며 방문 점수 합을 최대화. 시간 예산은 하드 제약 — [Ruiz-Meza & Montoya-Torres 2022, Operations Research Perspectives (DOAJ)](https://doaj.org/article/0a77a455f7294612b5d4aa7f2aa6cf53), [CEUR-WS Vol-3219](https://ceur-ws.org/Vol-3219/paper4.pdf) (검색 요약 근거)
- 개인화 투어 추천은 "사용자 만족 최대화 + 사용자 시간 예산 준수"로 정식화; POI 간 거리·운영 시간이 경험을 좌우 — [PMC9146821](https://pmc.ncbi.nlm.nih.gov/articles/PMC9146821/) (검색 요약 근거)
- Citymapper Walk Less는 후보 경로를 실외 도보 시간 순으로 정렬(하드 컷이 아닌 정렬) — [Citymapper](https://content.citymapper.com/i/2548/routing-power-walk-less)
- Google Maps는 우선순위 하나를 고르게 함("Best route"/"Fewest transfers"/"Least walking") — [Google Support](https://support.google.com/gmm/answer/3139292?hl=en) (검색 요약 근거)
- 도보 거리 효용을 선형 비용(−0.0051/m)으로 두는 이산선택 모델 사례 — [Mao et al. 2021](https://mdpi.com/2071-1050/13/23/12990)

### Inferences
- 선택지 → 제약 변환 [제안, 추론]:
  - **근거리(한 동네 위주)**: 하드 반경(예: 첫 장소 또는 사용자가 말한 지역 중심에서 도보·짧은 이동권, 약 1.5–2 km) + 구간당 이동 상한(예: 도보 약 15분 또는 전철 한두 정거장) + 도보 비용 가중치 높게. 반경은 지명 권역(미나미/키타 등)으로 잡는 편이 설명이 쉽다.
  - **1시간 정도**: 하드 제약보다는 "하루 동안 장소 사이 이동 합계 약 1시간"을 **목표 범위(소프트 제약)**로 두고, 넘으면 벌점. 구간당 상한(예: 30분)을 보조 하드 제약으로.
  - **이동거리 상관없음**: 거리 제약 없음, 이동 비용 가중치만 낮게(순서 정렬은 여전히 이동 최소화).
  - **걷기 싫음(별도 축 또는 근거리에 포함)**: 도보 구간 비용 가중치 상향 + 도보 구간 상한(예: 약 10분/800 m), 전철·택시 구간 허용. 400/800 m는 관례값이라 근거로 단정하지 말 것.
- 후보 부족 처리 [제안]: 하드 제약을 단계적으로 완화(반경 확대 → 구간 상한 완화 → 장소 수 감소, 단 최소 3곳 유지)하고 결과 화면에 "근거리 조건으로 3곳만 찾았어요" / "조건보다 조금 먼 곳 1곳을 넣었어요"처럼 완화 사실을 알린다. 제품 근거 없음, 일반적인 제약 완화 패턴.
- 이 서비스는 시간표가 아니므로 오리엔티어링의 시간 예산을 "체류 시간 포함 하루"가 아니라 **이동 부분만의 예산**으로 쓰는 것이 맞다(체류 시간을 모름).

### Gaps
- 실제 여행 앱이 조건 때문에 후보가 모자랄 때 쓰는 문구·완화 순서에 대한 공개 사례를 찾지 못했다.
- 반경·구간 상한의 구체 수치를 오사카 관광객 데이터로 검증한 자료 없음(위 수치는 모두 제안값).

## 4. "1시간"은 하루 합계인가 구간당인가 — 모호성과 다른 제품의 표현

### Takeaway
확인한 제품 중 "1시간"처럼 시간 숫자를 이동 허용치로 내건 사례를 찾지 못했다. 길찾기 앱의 시간은 항상 **한 구간(A→B)** 기준이고, 일정 앱의 시간은 **하루가 다 들어가는지**(NAVITIME "1日で現実的にまわりきれる") 기준이라, 같은 "1시간"을 사용자마다 다르게 읽을 위험이 크다.

### Cited Findings
- 乗換案内의 개인화는 도보·환승 시간을 포함한 한 경로의 "移動総時間" 기준 — [newscast.jp](https://newscast.jp/news/5847358) (검색 요약 근거)
- NAVITIME Travel 2026은 하루 단위 "現実的にまわりきれる"를 기준으로 플랜을 제안(숫자 한도 노출 없음) — [travelvoice 2026-09-16](https://www.travelvoice.jp/20260916-160522) (검색 요약 근거)
- Citymapper는 숫자 대신 "Walk Less"라는 우선순위 라벨 사용 — [Citymapper](https://content.citymapper.com/i/2548/routing-power-walk-less)
- 대중교통 계획 기준도 시간보다 거리 관례(400/800 m)로 표현되며, 이는 한 구간(집→정류장) 기준 — [Springer Transportation](https://link.springer.com/doi/10.1007/s11116-011-9341-1) (검색 요약 근거)

### Inferences
- "1시간"을 그대로 쓰면 해석이 세 갈래로 갈린다(추론): ① 하루 이동 합계 1시간 ② 한 번 이동 최대 1시간 ③ 숙소에서 1시간 거리까지(교토·나라·고베 당일치기 포함 여부). 오사카에서 ③은 교토·나라까지 포함해 결과를 크게 바꾼다.
- 라벨 제안 [제안]: 숫자를 쓰려면 단위를 붙인다 — "이동 합쳐 1시간 정도" 또는 "한 번에 30분 이내". 숫자 없이 쓰려면 "한 동네 위주 / 오사카 시내 곳곳 / 멀어도 괜찮아요(교토·나라 포함)"처럼 **범위를 지명으로** 표현하는 편이 모호성이 적다. "걷기 적게"는 Google·Citymapper와 같은 말이라 별도 토글로 두기 쉽다.
- 기본값 [제안]: 사용자가 말하지 않으면 중간값(시내 곳곳, 이동 최소화 정렬)이 무난하다. 근거리 기본값은 후보 부족을 자주 일으킬 수 있다(추론).
- 자유 문장 입력과 충돌 처리: 문장에 "난바 근처만", "걷기 싫어" 같은 말이 있으면 버튼보다 문장을 우선하거나 버튼을 자동 선택해 보여주는 방식이 일관성에 유리하다(추론, 출처 없음).

### Gaps
- "1시간" 같은 시간 숫자 라벨에 대한 사용자 해석을 실험한 UX 연구는 찾지 못했다. 소규모 사용자 테스트(5초 테스트나 설문 한 문항)로 확인할 가치가 있다.
