# 여행 지역 묶음(거점 도시 + 근교)의 제품 구조·데이터 모델·UI 조사

조사일 2026-12-09. 표기: "확인"은 출처 페이지에서 직접 본 내용, "[추론]"은 조사자의 판단이다. 검색 요약 도구를 거친 내용은 원문 링크를 함께 적었다.

## 1. 제품들은 여행지를 어떻게 묶는가 (거점 도시 페이지에 근교가 들어가는가)

### Takeaway
확인된 제품들은 모두 지역(Kansai/Kinki)과 도시(Osaka·Kyoto·Nara·Kobe)를 **따로 된 단위**로 두고, 이 둘을 "Day trips from Osaka"나 "Kyoto & Nara Day Tour from Osaka" 같은 **관계·상품 묶음**으로 잇는다. 오사카 도시 페이지 자체에 교토를 합쳐 넣은 사례는 확인하지 못했다.

### Cited Findings
- Expedia는 "Kansai Region"/"Kinki Region"을 지역 페이지(dx6048151)로 따로 두고, 그 아래 숙소 지역으로 Namba·Umeda·Shimogyo Ward 같은 동네를 나열한다 — [Expedia Kansai Region](https://www.expedia.com/Kansai-Region.dx6048151), [Expedia Kinki Region](https://www.expedia.com/Kinki-Region.dx6048151)
- Booking.com에는 지역 단위 숙소 페이지 "region/jp/kinki"가 있고, 교토 구(시모교·히가시야마) 숙소까지 그 안에 나온다(내부 `dest_type` 값은 공개 문서가 없어 확인 못 함) — [Booking.com Kinki](https://www.booking.com/accommodation/region/jp/kinki.en-gb.html)
- Booking.com·Agoda·Klook·Rakuten은 "Day trips from Osaka"를 **도시 페이지와 별도인 기사**로 둔다. Klook 글은 "오사카에서 갈 수 있는 당일치기 22곳, 9개 도시(나라·교토·고베 등)"를 다룬다고 소개한다 — [Booking.com 기사](https://www.booking.com/articles/day-trips-from-osaka.en-gb.html), [Agoda 가이드](https://www.agoda.com/travel-guides/japan/osaka/travel-japan-osaka-day-trips-getaways/), [Klook 블로그](https://www.klook.com/blog/day-trips-from-osaka/)(본문은 403으로 직접 열지 못하고 검색 요약으로만 봄), [Rakuten Travel](https://travel.rakuten.com/contents/usa/en-us/guide/day-trips-from-osaka/)
- Wikivoyage Kansai 문서의 구조: 부현 7개(효고·교토·미에·나라·오사카·시가·와카야마) / 도시 9개(히코네·히메지·이세·고베·교토·나라·오사카·오쓰·와카야마) / "Other destinations" 8개(아리마 온천·기노사키·아와지섬·구마노 고도·비와호·히에이산·고야산·이가/고카). 교토·오사카·고베는 "30분 거리"라 숙소 거점은 한 곳만 고르라고 하고, 나라는 큰 도시에서 "easy day-tripping distance"라고 쓴다 — [Wikivoyage Kansai](https://en.wikivoyage.org/wiki/Kansai)
- 오사카 공식 관광 사이트(한국어)는 "간사이 주변" 페이지에서 6개 지역(효고 고베·히메지 / 교토 "오사카에서 1시간 미만" / 미에 / 나라 "오사카 도심부에서 단 30분" / 시가 / 와카야마 고야산 "난바에서 약 1시간 반")을 오사카와 따로 소개한다 — [OSAKA-INFO 간사이 주변](https://osaka-info.jp/ko/information/around-kansai/)
- 일본정부관광국(JNTO) 한국어 사이트에 교토·나라·오사카를 묶은 "간사이 트리오" 일정이 있다(다일 일정) — [japan.travel/ko](https://www.japan.travel/ko/itineraries/the-kansai-trio-kyoto-nara-and-osaka/)
- Wanderlog에는 "Osaka, Kyoto, Nara, Kobe" 묶음 가이드가 사용자 가이드로 있고, Osaka Prefecture 가이드 모음이 있다(공식 "day trips" 구획은 확인 못 함) — [Wanderlog 묶음 가이드](https://wanderlog.com/view/dzvrbiqnlb/osaka-kyoto-nara-kobe-guide), [Wanderlog Osaka Prefecture](https://wanderlog.com/guides/86650/osaka-prefecture-itineraries-and-travel-guides)
- 트리플 앱 설명: "235개의 도시 해외여행 가이드", 장소를 고르면 동선·일정을 짜 주고 홈에서 "AI 일정 추천받기"를 고를 수 있다. 오사카와 교토가 한 단위인지는 공개 페이지로 확인 못 함 — [App Store 트리플](https://apps.apple.com/kr/app/트리플-최저가-예약부터-여행계획까지/id1225499481)
- 마이리얼트립은 "[나라/교토] 1일 코스로 교토/나라를 한방에" 같은 상품 단위로 묶고, "교토/오사카/고베/나라 가족여행 프라이빗 1일 맞춤 투어"도 있다(도시 페이지 구조는 확인 못 함) — [마이리얼트립 상품 6501](https://www.myrealtrip.com/offers/6501), [마이리얼트립 상품 9811](https://www.myrealtrip.com/offers/9811)
- Google 지도에는 "Day trips"라는 이름의 구획을 확인하지 못했다. 공식 도움말은 Explore 탭이 "주변" 추천을 주고 시간대·날씨에 따라 바뀐다고만 설명한다 — [Google 지도 도움말 Explore](https://support.google.com/maps/answer/10014587?hl=en)

### Inferences
- [추론] 업계 공통 패턴은 "도시 = 독립 목적지, 지역 = 상위 묶음, 근교 = 도시에 딸린 관계(day trip from X)"다. 오사카 페이지에 교토 장소를 섞지 않고 "근교" 칸·기사·상품으로 연결한다.
- [추론] 묶음의 크기는 목적마다 다르다. 숙소(Booking·Expedia)는 행정 지역 Kinki(7부현), 관광 안내(Wikivoyage·OSAKA-INFO)는 "도시 + 근교 명소", 투어 상품은 "하루에 갈 수 있는 2~3곳". 우리 "멀어도 괜찮아요"는 셋째(하루 반경) 정의가 맞다.

### Gaps
- 트리플·네이버 여행·Airbnb 체험·Agoda의 도시/지역 페이지 구조(오사카 안에 교토가 들어가는지)는 앱 안이나 로그인 화면이라 공개 자료로 확인하지 못했다. 앱을 직접 열어 보는 확인이 필요하다.
- Google Travel의 "Things to do" 도시 묶음은 공식 문서를 찾지 못했다.

## 2. 데이터 모델 패턴 (계층, "근교" 관계, 경계 다각형 vs 이동시간)

### Takeaway
대형 여행 데이터는 **여러 부모를 허용하는 지역 계층 + 지역마다 경계 다각형(GeoJSON)** 을 쓰고, 그중 Expedia는 행정구역과 별개인 "multi_city_vicinity"(여러 도시 생활권) 유형을 둔다. 우리 "지역 묶음"은 이 유형과 가장 닮았다.

### Cited Findings
- Expedia Rapid Geography API의 지역 유형: high_level_region, province_state, multi_city_vicinity, city, neighborhood, point_of_interest 등. 지역은 부모가 여럿일 수 있고(예: 국경 도시), descendants는 바로 아래 단계만 담는다. 대부분의 지역에 GeoJSON `bounding_polygon`(경도·위도 순)이 있고, 점 유형(POI·역·공항)은 다각형이 없다 — [Expedia Rapid Geography](https://developers.expediagroup.com/rapid/lodging/geography/about-geography-api)
- Tripadvisor: Content API의 장소 상세는 `ancestors` 배열에 각 상위 지역의 이름·`level`(City/Region/Country)·location_id를 담는다(공식 레퍼런스 원문은 못 보고 OpenAPI 발췌로 확인). 파트너용 Terra API의 Geo Details는 `hierarchy.ancestors`를 가장 넓은 단위부터 바로 위 부모 순으로 준다 — [apis.io Tripadvisor Location Details](https://apis.io/apis/tripadvisor/tripadvisor-location-details-api/), [Tripadvisor Terra Geo Details](https://docs.terra.tripadvisor.com/reference/geoget)
- Google Places(New) 유형: `administrative_area_level_1`(일본에서는 도도부현), `locality`(시) 같은 지리 유형과 `colloquial_area`, `sublocality_level_1~5` 같은 추가 유형이 있다. 우리 장소의 place_id로 시·부현 이름을 얻을 수 있다 — [Place Types (New)](https://developers.google.com/maps/documentation/places/web-service/place-types)
- 일본 행정 경계 공개 데이터: 국토수치정보(国土数値情報) "행정구역 N03"은 도도부현·군·시정촌·정령지정도시 구 이름과 지방공공단체 코드를 담고, 최신판은 2024-01-01 기준이다. 무료이며 Shapefile·GML·GeoJSON으로 받는다(전국 GeoJSON은 500MB 이상) — [N03 제품 사양서 v4.1](https://nlftp.mlit.go.jp/ksj/gml/product_spec/KS-PS-N03-v4_1.pdf), [국토교통성 국토수치정보 안내](https://www.mlit.go.jp/tochi_fudousan_kensetsugyo/chirikukannjoho/tochi_fudousan_kensetsugyo_tk17_000001_00028.html)
- 관광 쪽 공식 광역 단위: 관광청 등록 "광역연계 DMO"는 전국 10곳이고, 간사이관광본부의 구역은 후쿠이·미에·시가·교토·오사카·효고·나라·와카야마·돗토리·도쿠시마 10부현이다(2026-11-16 기준 목록). 다른 광역 DMO(세토우치 등)와 구역이 겹친다 — [관광청 등록 DMO 목록 PDF](https://www.mlit.go.jp/kankocho/content/002046496.pdf), [관광청 자료](https://www.mlit.go.jp/kankocho/content/001905476.pdf)

### Inferences
- [추론] 공식 관광 광역 단위(10부현)는 하루 여행 반경으로 너무 넓다. 행정 경계(N03)는 "어느 도시에 속하나"를 정하는 데만 쓰고, 묶음 자체는 우리가 정의한 목록(Expedia의 multi_city_vicinity처럼)으로 두는 편이 맞다.
- [추론] 현재 규모(장소 150곳, 도시 몇 개)에서는 다각형·이동시간 등시선(isochrone)을 만들 필요가 없다. 권장 최소 모델:
  - `region`(묶음) 표: id, 이름(예: 간사이), 국가.
  - `region_city`(묶음–도시, 여러 대 여러): region_id, city_id, `role`(hub / nearby), 거점에서 대표 이동시간(분, 직접 조사한 값).
  - `place.city_id`는 그대로 두고, 도시 판정은 Places의 locality 또는 N03 코드로 한 번 정한다.
  - "멀어도 괜찮아요" = 선택한 거점 도시가 hub인 묶음의 nearby 도시까지 후보 범위를 넓힘.
- [추론] 부모를 여럿 허용하면(예: 고베가 "간사이"와 다른 묶음에 동시에) 도쿄권(가마쿠라·요코하마·닛코)으로 넓힐 때도 같은 표로 된다.

### Gaps
- 이동시간 등시선을 실제 여행 제품이 묶음 정의에 쓰는 공개 사례는 찾지 못했다.
- 관광청 "관광권(観光圏)" 인정 지역 목록은 이번 검색에서 원문을 찾지 못했다.

## 3. 하루 루트: 한 도시로 묶을까, 도시를 넘나들게 할까

### Takeaway
시장에는 **오사카 출발로 교토+나라를 하루에 묶는 상품이 흔하다**. 다만 차량 이동 포함 단체 투어이고 후기에서 "빡빡하다"는 평이 나온다. 대중교통 자유여행 루트라면 "하루 한 근교 도시"가 기본이고, 두 도시 조합은 예외로 두는 편이 안전하다 [추론].

### Cited Findings
- Klook에는 오사카 출발 "Kyoto and Nara Full-Day" 류 상품이 여럿 있다: 기요미즈데라·후시미이나리·나라공원 1일 투어, 아라시야마·긴카쿠지·나라공원 투어("from Osaka/Kyoto") 등 — [Klook 83084](https://www.klook.com/en-US/activity/83084-kiyomizu-dera-fushimi-inari-shrine-nara-park-one-day-walking-tour-osaka-kyoto/), [Klook 3217](https://www.klook.com/en-US/activity/3217-arashiyama-nara-todai-ji-day-tour-osaka/), [Klook 141139](https://www.klook.com/en-US/activity/141139-kyoto-fushimi-inari-nara-park-arashiyama-day-trip-from-osaka/), [Klook 627](https://www.klook.com/activity/627-kyoto-nara-day-tour/?aid=67119)
- 같은 상품 후기 요약에 "일정이 조금 빡빡하다", 교토 손님을 태우러 1시간 운전하고 나서 시작한다는 내용이 있다(검색 요약을 통해 본 후기 내용, 원문 후기 직접 확인은 못 함) — [Klook 3217](https://www.klook.com/en-US/activity/3217-arashiyama-nara-todai-ji-day-tour-osaka/)
- 마이리얼트립 "[나라/교토] 1일 코스" 프라이빗 투어도 오사카 출발·하차 조건으로 교토+나라를 하루에 묶는다 — [마이리얼트립 6501](https://www.myrealtrip.com/offers/6501)
- 이동시간 참고: 오사카 도심→나라 약 30분, 오사카→교토 1시간 미만, 난바→고야산 약 1시간 반 — [OSAKA-INFO](https://osaka-info.jp/ko/information/around-kansai/); Wikivoyage는 교토·오사카·고베가 약 30분 거리라고 쓴다 — [Wikivoyage Kansai](https://en.wikivoyage.org/wiki/Kansai)

### Inferences
- [추론] 우리 루트는 3~7곳·대중교통 자유여행이므로 권장안: 루트 하나는 "거점 도시 + 근교 도시 최대 1곳"(오사카만 / 오사카→나라 / 나라만 등)까지 허용하고, 교토+나라처럼 근교 2곳 조합은 사용자가 글로 분명히 요청할 때만. 근교로 가는 이동은 한 번(왕복)으로 몰아 루트 중간에 오가지 않게 한다.
- [추론] "멀어도 괜찮아요"를 "묶음 안 도시 하나를 골라 그 도시 안에서만 루트"로 하면 구현이 가장 단순하지만, 상품 근거(교토+나라 투어 다수)와 "멀어도 괜찮다"는 사용자 의도에 비해 너무 좁다. 반대로 제한 없이 섞으면 왕복 이동이 하루 시간을 잡아먹는다.

### Gaps
- 자유여행자(대중교통) 기준 하루 2개 도시 루트의 만족도·완주율 데이터는 찾지 못했다.

## 4. "근교 포함"을 어떻게 이름 붙이는가 (UI 문구)

### Takeaway
제품들은 "Day trips from Osaka", "근교", "간사이 주변", "Osaka/Kyoto 출발" 같은 **거점 기준 표현**을 쓴다. 근교 범위를 이름(간사이)보다 실제 도시 이름으로 보여 주는 경우가 많다.

### Cited Findings
- 영문: "Day trips from Osaka"(Booking.com·Klook·Rakuten·Agoda 기사 제목), Agoda는 "Osaka Day Trips & Magical Getaways" — [Booking.com](https://www.booking.com/articles/day-trips-from-osaka.en-gb.html), [Agoda](https://www.agoda.com/travel-guides/japan/osaka/travel-japan-osaka-day-trips-getaways/)
- 상품 제목: "Day Tour from Osaka/Kyoto", "(Departure from Osaka/Kyoto)" — [Klook 3217](https://www.klook.com/en-CA/activity/3217-arashiyama-nara-todai-ji-day-tour-osaka/), [Klook 156219](https://www.klook.com/activity/156219-kinkaku-ji-kiyomizu-dera-byodo-in-temple-tour-from-osaka-kyoto/?aid=17620)
- 한국어: 오사카 공식 사이트 "간사이 주변"(지역별 "오사카에서 1시간 미만" 같은 소요 시간 표기), 트립닷컴 한국어 블로그 "오사카 근교", 트립스토어 "오사카 근교 여행 1시간 이내 당일치기" — [OSAKA-INFO](https://osaka-info.jp/ko/information/around-kansai/), [kr.trip.com 오사카 근교](https://kr.trip.com/blog/osaka-suburb/), [트립스토어](https://www.tripstore.kr/blog/%EC%98%A4%EC%82%AC%EC%B9%B4-%EA%B7%BC%EA%B5%90-%EC%97%AC%ED%96%89-1%EC%8B%9C%EA%B0%84-%EC%9D%B4%EB%82%B4-%EC%B5%9C%EA%B3%A0%EC%9D%98-%EB%8B%B9%EC%9D%BC%EC%B9%98%EA%B8%B0-%EC%BD%94%EC%8A%A4-%EC%B6%94%EC%B2%9C)

### Inferences
- [추론] 한국 사용자에게는 "근교"와 "당일치기"가 가장 익숙한 단어다. "멀어도 괜찮아요"를 고르면 보조 문구로 범위를 도시 이름과 시간으로 보여 주는 안: "교토·나라·고베까지 (편도 1시간 안팎)". "간사이"만 쓰면 범위가 모호하다(행정 Kinki 7부현, 관광 DMO 10부현과 혼동).
- [추론] 결과 화면에서 근교 도시가 들어간 루트는 "오사카 → 나라 당일치기"처럼 도시 이동을 제목에 드러내고, 도시 간 이동 구간의 시간을 따로 보여 주는 편이 기대를 맞춘다.

### Gaps
- 트리플·네이버 여행이 앱 안에서 근교를 부르는 정확한 문구는 확인하지 못했다.
