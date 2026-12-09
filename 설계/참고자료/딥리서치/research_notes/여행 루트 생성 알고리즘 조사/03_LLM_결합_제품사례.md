# LLM과 최적화·제약 솔버 결합: 여행 일정 생성의 연구와 제품 사례 (2023~2026)

조사일 2026-12-09. 출처는 줄마다 붙였다. 출처가 초록(abstract)이나 검색 요약뿐인 수치는 그렇다고 표시했다.

## 1. 벤치마크·논문: 순수 LLM과 하이브리드의 통과율

### Takeaway
제약 많은 여행 계획에서 순수 LLM은 최종 통과율 0.6~10%, 검증기 반복(LLM-Modulo)은 20~65%, "LLM은 요청을 형식 제약으로 번역만 하고 SMT/MILP/탐색 솔버가 푸는" 방식은 TravelPlanner에서 93~98%다. 다만 더 열린 요청(ChinaTravel)에서는 하이브리드도 37%까지 떨어지고, 병목은 솔버가 아니라 "자연어 → 제약 번역"이다.

### Cited Findings
**TravelPlanner (Xie et al., ICML 2024 Spotlight)**
- 두 단계 모드에서 GPT-4-Turbo + ReAct의 최종 통과율(final pass rate)은 0.6% — [ChinaTravel 등의 인용 요약 / TravelPlanner](https://arxiv.org/html/2402.01622v4), [GitHub](https://github.com/OSU-NLP-Group/TravelPlanner)
- 정보를 다 준 단독 계획(sole-planning)에서도 GPT-4-Turbo 직접 생성은 4.4%, GPT-3.5-Turbo는 0% — [LLM-Modulo 논문 표](https://arxiv.org/html/2405.20625v1)

**LLM-Modulo (Gundawar, ... Kambhampati, 2024)**: LLM이 계획을 내고 외부 검증기(critic)들이 위반을 돌려주면 다시 생성하는 반복 구조.
- GPT-4-Turbo 4.4% → 20.6%, GPT-3.5-Turbo 0% → 5% — [arXiv 2405.20625](https://arxiv.org/html/2405.20625v1)
- 후속 인용에서는 o1-preview로 65% — [NAACL 2025 Hao et al. 검색 요약](https://aclanthology.org/2025.naacl-long.176.pdf) (모델·설정이 달라 직접 비교 불가)
- Qwen2.5-32B-Instruct로 22.2% — [검색 요약, arXiv 2506.02683](https://arxiv.org/html/2506.02683v1)
- ChinaTravel에서는 오라클 검증기를 줘도 3~5회 반복 뒤 개선이 멈춤(plateau) — [ChinaTravel](https://arxiv.org/html/2412.13682)

**LLM → SMT 형식화 (Hao et al., "LLMs Can Solve Real-World Planning Rigorously with Formal Verification Tools", NAACL 2025)**: LLM이 요청을 제약 만족 문제로 번역, 건전·완전(sound and complete) SMT 솔버(Z3)가 풀이.
- TravelPlanner 성공률 93.9%, 비교로 o1-preview는 필요한 정보를 다 줘도 약 10% — [ACL Anthology 초록](https://aclanthology.org/2025.naacl-long.176/)
- arXiv v3: 검증 세트에서 LLM에 따라 93.3%·93.9% — [arXiv 2404.11891 검색 요약](https://arxiv.org/pdf/2404.11891)
- 풀 수 없는(unsatisfiable) 요청은 unsat core로 실패 이유를 찾고 수정 제안을 내 두 데이터셋에서 평균 81.6%·91.7%를 고쳐 풀었다 — [ACL Anthology 초록](https://aclanthology.org/2025.naacl-long.176/)
- 새 국제 여행 데이터셋의 보지 못한 제약, 다른 도메인에도 zero-shot 일반화한다고 주장(수치는 초록에 없음) — 같은 출처
- ChinaTravel 부록은 SMT 기반 신경기호(neuro-symbolic) 방식이 TravelPlanner를 97%로 "사실상 해결"했다고 적음 — [ChinaTravel](https://arxiv.org/html/2412.13682)
- 검색 요약에 98.9%라는 수치도 있었으나 어느 split인지 확인 못 함 — [NAACL PDF](https://aclanthology.org/2025.naacl-long.176.pdf)

**TTG: To the Globe (EMNLP 2024 demo)**: 미세조정 LLM이 요청을 기호 형식으로 번역, MILP로 최적 일정을 풀고 자연어로 답함.
- 응답 약 5초, 자연어→기호 번역 역번역 정확 일치 약 91%, 사용자 NPS 35~40% — [arXiv 2410.16456](https://arxiv.org/html/2410.16456v1), [ACL Anthology](https://aclanthology.org/2024.emnlp-demo.25)
- 솔버(SCIP, Gurobi 등) 무관 설계 — 같은 출처
- 하지만 ChinaTravel에 적용하면 POI 22곳으로 줄인 2일 일정에도 제약 약 60만 개, Easy 세트 유효 해 18%·최종 통과 8%, 시간 제한 안에 2일 23%·3일 6%만 풂 — [ChinaTravel](https://arxiv.org/html/2412.13682)

**ChinaTravel (2024~2025)**: 중국 10개 도시, 명소 3,413·식당 4,655 등, 제약을 Python 비슷한 DSL로 써서 실행 검증.
- 순수 LLM 에이전트(ReAct, Act, LLM-modulo)는 출력은 내지만 환경 제약 통과·최종 통과가 거의 0(DeepSeek만 Easy에서 약 5~6%). 사람 요청에서 제약 만족 2.60% — [ChinaTravel](https://arxiv.org/html/2412.13682)
- NeSy Planning(LLM이 DSL로 번역 → 백트래킹 기호 탐색 + DSL 검증): FPR Easy 52.6%·Medium 37.0%, 사람 요청 37.0%(순수 신경망의 약 10배), DeepSeek 백엔드 기준 — 같은 출처
- 비용: 순수 LLM 방식은 GPT-4o로 요청당 최대 약 $2.43, NeSy는 훨씬 저렴 — 같은 출처
- 실패 원인: DSL 문법 고치기 반복 중 제약이 빠짐(단순화된 요구를 만족), "현지 음식" 같은 의미적 POI 해석(grounding) 정확도가 DeepSeek-V3 94→76%, GPT-4o 79→53%로 하락, 보지 못한 제약 조합 84%에서 구조 일치 12% — 같은 출처

**ITINERA / ItiNera (Tang et al., EMNLP 2024 Industry)**: 도시 내 하루 일정(OUIP). 이 프로젝트(오사카 하루 동선)와 가장 비슷한 구조.
- LLM 담당: 여행 글에서 POI 추출(GPT-3.5) → 요청 분해(긍정/부정/필수/유형) → (선택) 출발 POI 선택 → 최종 일정 선택·문장(GPT-4) — [arXiv 2402.07204](https://arxiv.org/html/2402.07204v5)
- 코드 담당: 임베딩 검색(text-embedding-ada-002, 긍정 유사도 − 부정 유사도), 거리 임계값 그래프로 공간 클러스터링 후 점수 합 높은 클러스터 선택, 계층적 TSP로 순서(전체는 담금질 기법, 클러스터 내부는 시작·끝 고정 LP + subtour 제거) — 같은 출처
- 영업시간·체류시간·이동시간은 모델링하지 않음(향후 과제). 하루 길이는 LLM이 요청에서 추정(최대 8시간, 기본 4시간) — 같은 출처
- 상하이 결과: 요청 POI 재현율 31.4% vs GPT-4 CoT 18.4%, 평균 우회 거리(margin) 86.0m vs 258.3m, LLM 심사 승률 POI 품질 69.8%·일정 품질 64.6%·일치 72.0% — 같은 출처
- 실서비스: 여행사 제휴 사용자 대상 배포, 사용자 464명·전문가 33명 평가, POI DB는 24시간마다 갱신, 지도는 Amap — 같은 출처
- 비용·지연·토큰 수는 보고 안 됨 — 같은 출처
- 저자들이 밝힌 동기: LLM이 만든 일정은 "돌아가는 동선, 디테일 부족, 비실용적 정보" — [ACL Anthology](https://aclanthology.org/2024.emnlp-industry.104)

**TripCraft (ACL 2025)**: 3·5·7일 1,000개 요청, 통과/실패 대신 연속 점수 5종(식사 시간, 명소 시간, 공간, 순서, 페르소나).
- 파라미터 정보를 프롬프트에 넣으면 7일 식사 시간 점수 61%→80%, 대신 상식 제약 통과율은 떨어짐 — [arXiv 2502.20508](https://arxiv.org/pdf/2502.20508), [ACL 발표 자료 검색 요약](https://aclanthology.org/2025.acl-long.834)
- 반복되는 실패: POI 방문이 출발 시각을 넘김, 식사 시간이 일반 식사 시간과 어긋남 — 같은 출처(발표 슬라이드 검색 요약)

**그 밖의 2025~2026 작업 (검색 요약 수준)**
- ATLAS: Gemini-2.5-Pro로 TravelPlanner 테스트 FPR 35% — [검색 요약](https://aclanthology.org/2025.naacl-long.176.pdf)
- HiMAP-Travel(계층적 멀티에이전트, 2026), LRPLAN(EMNLP 2025 Findings) 등 멀티에이전트 순수 LLM 계열이 계속 나옴 — [HiMAP-Travel](https://arxiv.org/html/2603.04750), [LRPLAN](https://aclanthology.org/2025.findings-emnlp.440.pdf) (수치 미확인)
- TRIP-PAL: LLM + 자동 계획기(automated planner) 결합으로 보장 있는 여행 계획 — [ar5iv 2406.10196](https://ar5iv.labs.arxiv.org/html/2406.10196) (수치 미확인)

### Inferences
- 통과율 차이는 "모델 크기"보다 "누가 제약을 지키는가"에서 온다. 순수 LLM 최고 모델(o1-preview ~10%, Gemini-2.5-Pro ATLAS 35%)보다 LLM 번역 + 솔버(93~97%)가 훨씬 높다.
- 그러나 하이브리드의 성능은 형식화 범위가 좁고 깔끔할 때만 나온다(TravelPlanner). 열린 요청·의미적 장소(ChinaTravel)에서는 번역 단계가 무너진다. → 작은 서비스는 "자유 자연어 → 임의 제약"을 하지 말고, 고정 스키마(날짜·시간대·필수 장소·카테고리·속도)만 LLM이나 폼으로 채우게 하는 편이 안전하다.
- MILP 전체 최적화(TTG)는 후보가 많으면 폭발한다. ITINERA처럼 "검색으로 후보 축소 → 클러스터 → 소규모 TSP"가 도시 하루 일정에 현실적이다(이 프로젝트의 후보 20곳·하루 4~6곳 규모면 정확 해법도 가능).
- ITINERA는 이 프로젝트와 거의 같은 분업(LLM은 고르기·문장, 코드는 공간 순서)인데 영업시간을 다루지 않았다. 영업시간·이동시간을 넣으면 TSP가 아니라 시간창 있는 오리엔티어링(OPTW) 형태가 된다.

### Gaps
- Hao et al.의 사용 LLM, 요청당 실행 시간·비용은 PDF 본문을 읽지 못해 확인 못 함(PDF 텍스트 추출 도구 없음).
- TravelAgent(2024) 논문은 이번 검색에서 원문 확인 못 함.
- TripCraft의 모델별 전체 표는 확인 못 함.

## 2. LLM이 못하는 부분과 코드로 넘길 부분

### Takeaway
공간 추론(동선), 시간 산술(영업시간·체류·이동 합산), 여러 제약 동시 만족은 LLM이 일관되게 틀리는 영역이고, 연구 하이브리드들은 모두 이 셋을 코드/솔버로 옮겼다. LLM에 남긴 것은 요청 해석, 후보 선택·점수, 설명 문장이다.

### Cited Findings
- LLM 일정은 돌아가는 동선·비실용 정보가 많음, 공간 최적화 결합 시 평균 우회 거리 258.3m → 86.0m — [ITINERA](https://arxiv.org/html/2402.07204v5)
- 저자들도 LLM의 제한된 공간 추론·실시간 판단을 한계로 명시 — 같은 출처
- 시간 실패: 출발 시각 이후 방문, 비정상 식사 시간 — [TripCraft](https://aclanthology.org/2025.acl-long.834)
- 대체 장소가 그 시간에 또 닫혀 있음, 한 곳을 바꿔도 뒤 일정에 전파 안 됨 — [TripTide](https://arxiv.org/html/2510.21329)
- 순수 LLM은 출력 형식(전달률)은 ~100%지만 제약 통과가 병목 — [TripTide](https://arxiv.org/html/2510.21329), [ChinaTravel](https://arxiv.org/html/2412.13682)
- 검증기 피드백만으로는 3~5회 뒤 정체 — [ChinaTravel](https://arxiv.org/html/2412.13682)
- 하이브리드에서도 LLM의 약점은 "의미 해석"(현지 음식 등)과 제약 누락 — [ChinaTravel](https://arxiv.org/html/2412.13682)
- NAVITIME도 생성 AI 답의 "시간이 모자란 무리한 계획"을 피하려고 자체 순회 경로 탐색(시각표·체류시간)으로 순서를 다시 정함 — [Response.jp](https://response.jp/article/2026/09/15/416622.html), [TravelVoice](https://www.travelvoice.jp/20260916-160522)

### Inferences
- 코드로: 순서 결정(TSP/OPTW), 영업시간·휴무 검사, 시각 계산, 이동시간 합산, 하루 시간 예산, 거리 제한, 중복 제거, 존재하지 않는 ID 거부(c01~c20 enum 같은 방식이 이 역할).
- LLM으로: 메모/요청을 구조 필드로 해석, 후보 중 고르기·순위, 장소 소개 문장. 이 프로젝트의 현재 분업(Haiku가 후보 별칭에서 고르고 코드가 Routes·영업 확인)은 연구 결과와 같은 방향이다.
- LLM-Modulo식 "생성 → 검사 → 재생성" 반복은 호출 수가 늘어 요청당 $0.001 예산과 맞지 않는다. 한 번 호출 + 코드 수리(repair)가 예산에 맞다.

### Gaps
- Haiku급 소형 모델로 측정한 여행 하이브리드 결과는 찾지 못함(연구는 GPT-4급·DeepSeek·o1 위주, 소형은 Qwen 7B·Phi-4-mini·Llama 8B 정도).

## 3. 실제 제품: 정류장 순서와 영업시간 처리

### Takeaway
공개 자료로 "LLM + 별도 경로 최적화"가 확인되는 곳은 NAVITIME Travel(순회 경로 탐색 + 영업시간 데이터)과 Wanderlog(유료 경로 최적화, 하루 단위, 영업시간 반영은 미확인)다. Google·Mindtrip·Layla·Kakao·Naver는 "동네별 묶기·동선 고려"를 말할 뿐 알고리즘은 비공개이고, 영업시간은 대부분 "사용자가 다시 확인하라"고 안내한다.

### Cited Findings
**Google (Gemini, Ask Maps, AI Mode)**
- Gemini는 Maps·Flights·Hotels의 실시간 정보로 일정을 짓고, 맞춤 경로와 "동네별로 할 일 묶기"를 한다. Personal Intelligence(선택)로 Gmail 예약과 시간·위치를 대조 — [Google 공식 블로그](https://blog.google/products-and-platforms/products/gemini/how-gemini-plans-trips/)
- 같은 글에 영업시간, 편집 흐름, Maps 저장, 모델·구조 설명은 없음 — 같은 출처
- Ask Maps(Gemini)에 짧은 나들이·장거리 여행 일정 생성이 추가됐다는 보도 — [Innovation Village](https://innovation-village.com/google-maps-ai-trip-planning/) (2차 출처)
- Search AI Mode의 Canvas가 여행 설명을 편집 가능한 일정으로 바꿈 — [2차 블로그](https://monkeyeatingmango.com/blog/google-trip-planner/) (2차 출처, 날짜·세부 불일치 있음)

**Wanderlog**
- Pro 회원 기능 "Optimize route": 하루 단위로 이동시간·연료를 가장 줄이는 순서로 재배열, 출발·도착 지정 또는 Auto-suggest, 배너에서 변경 확인·되돌리기 — [Wanderlog 도움말](https://help.wanderlog.com/hc/en-us/articles/13545624787867-Optimize-route)
- 영업시간은 장소 상세에 표시하지만 최적화가 영업시간을 쓰는지는 공식 문서에 없음 — 같은 출처, [App Store](https://apps.apple.com/us/app/wanderlog/id1476732439)
- 앱스토어 리뷰 일부는 재배열 결과가 "가끔 전혀 말이 안 된다"고 함(일화) — [App Store](https://apps.apple.com/app/id1476732439)

**NAVITIME Travel (일본)**
- 2026-09-15 "AI 회화 임포트": ChatGPT·Gemini·Claude 대화 텍스트를 붙여 넣으면 스폿을 추출해 NAVITIME 지점 데이터와 자동 대조(영업시간 포함 실재 정보 표시) — [Response.jp](https://response.jp/article/2026/09/15/416622.html), [TravelVoice](https://www.travelvoice.jp/20260916-160522)
- 시각표·역·고속도로 IC·체류시간으로 순회 경로 탐색해 대중교통/자동차별 "하루에 현실적으로 돌 수 있는" 순서를 계산, 지도·목록으로 보여 주고 체류시간·순서를 손으로 편집 가능, 무료 NAVITIME ID 필요 — 같은 출처, [travelspot](https://travelspot.jp/872486/)
- 2019년부터 챗봇 "자동 플래닝" 기능 — [NAVITIME 보도자료](https://corporate.navitime.co.jp/topics/pr/201910/08_4997.html)
- 시설 개·폐관 시각을 고려해 시간 외 방문 계획을 자동 제외한다는 설명은 제3자 해설 기사 — [CREX 해설](https://crexgroup.com/ja/travel/travel/navitime-travel-guide/) (2차 출처)
- 즉 "LLM은 장소 후보(또는 외부 대화), 자사 데이터·경로 엔진이 검증·순서"라는 분업이 공개적으로 확인되는 대표 사례.

**Mindtrip / Layla / TripAdvisor**
- Layla는 자사 페이지에서 선호와 함께 이동시간·영업시간을 고려한다고 주장(방법 비공개) — [Layla lounge](https://layla.ai/lounge/topic/creating-a-new-trip/01JS2FK3GFPNTYQBA8D81BCH2V)
- Layla 블로그 스스로 가격·가용성·영업시간은 바뀌니 예약 전 다시 확인하라고 안내 — [Layla 블로그](https://layla.ai/blog/news-and-tips/app-that-plans-trips-and-suggests-hotels)
- Trustpilot에 "쓸 만한 최종 일정을 끝내 못 받았다"는 불만과 다도시 동선 칭찬이 섞임 — [Trustpilot](https://www.trustpilot.com/review/layla.ai?page=2)
- Mindtrip: 1,100만+ POI DB 기반 채팅형, 일자별 편집 가능한 일정. 리뷰어는 영업시간·대중교통 시간은 사람이 확인해야 한다고 평가 — [localsinsider](https://localsinsider.com/apps/ai-travel-planners/), [unite.ai](https://www.unite.ai/best-ai-tools-for-travel-planning/) (2차 출처)
- TripAdvisor AI 일정 생성기의 순서·영업시간 처리에 대한 공개 자료는 찾지 못함.

**한국 (마이리얼트립, Kakao, Naver)**
- 마이리얼트립 AI 여행플래너(2023-02-23, ChatGPT 연동, 기획 이틀 만에 구현): "오사카 3박 4일"에 오전·오후·저녁 일정과 동선 맞춘 계획 제시, 상품 페이지로 연결 — [ZDNet Korea](https://zdnet.co.kr/view/?no=20230223101252), [머니투데이](https://news.mt.co.kr/mtview.php?no=2023022314592163288). 수치 경로 최적화 설명은 없음.
- 카카오맵 'AI 추천'(2024-09 '카나나 인 카카오맵'으로 개편): 여행지·명소·숙소·맛집 추천과 동선 고려 세부 코스 — [디지털데일리](https://www.ddaily.co.kr/page/view/2025050216130764497), [시대](https://www.sidae.com/article/2025121114240443696)
- 네이버 'AI 탭': 블로그·카페·네이버 플레이스 데이터를 종합해 코스 추천 → 동선 확인 → 예약·결제를 한 흐름으로 — [시대](https://www.sidae.com/article/2026092212095675512)
- 한국관광공사 'AI 콕콕 플래너': 취향·주제·일정 맞춤 코스, 체험기에서는 시장·음식점 위주 — [디지털데일리](https://www.ddaily.co.kr/page/view/2026062114101509280)
- 세 곳 모두 순서 알고리즘·영업시간 처리 공개 자료 없음.

### Inferences
- 공개적으로 영업시간을 순서 계산에 넣는다고 확인되는 곳은 NAVITIME(자사 지점 DB 보유)뿐이다. 이 프로젝트가 영업시간·휴무 위반 0을 코드로 보장하는 것은 시장에서 드문 차별점이다.
- LLM 일정 제품 다수가 "다시 확인하세요" 면책으로 영업시간 문제를 사용자에게 넘긴다.
- NAVITIME의 "외부 AI 대화 → 스폿 추출 → 자사 DB 대조 → 경로 엔진"은, LLM이 지어낸 장소를 DB 대조로 거르는 설계(이 프로젝트의 후보 별칭 enum)와 같은 생각이다.

### Gaps
- Google·Mindtrip·Layla·TripAdvisor·Kakao·Naver의 순서 결정 알고리즘(TSP 여부, 영업시간 제약 여부)은 공개 자료 없음.
- 제품별 요청당 비용·지연은 공개 자료 없음.

## 4. 여행 중 재계획 (현재 시각·위치·휴무·지연)

### Takeaway
연구는 "전체 재생성"보다 "기존 일정을 최대한 유지하는 국소 수리"가 안정적이고 저렴하다는 쪽으로 모인다. LLM 단독 수정은 최종 통과율 3~42%로 낮고, 대체 장소가 또 닫혀 있거나 변경이 뒤 일정에 전파되지 않는 실패가 반복된다. 제품 쪽 실시간 재계획 공개 사례는 거의 없다.

### Cited Findings
- TripTide(2025-10): 교통·숙소·식당·명소·기타(날씨·피로 등) 혼란을 단계/하루/전체 수준으로 넣고, 여행자 성향(재경로 허용 vs 최소 변경)을 줌. GPT-4o 최종 통과율 3/5/7일 29.37/41.98/32.54%, Qwen2.5-7B 29.98/29.12/16.27%, Phi-4-mini 18.26/5.87/3.06% — [arXiv 2510.21329](https://arxiv.org/html/2510.21329)
- TripTide 실패: 이름만 바꾸는 피상적 수정, 대체 장소도 그 시간에 휴무, 변경이 의존 일정에 전파 안 됨, 요리 종류가 바뀌는 의미 이탈, 먼 대체 장소로 공간 악화. 일정이 길수록 대응 능력 하락 — 같은 출처
- "Replan, Repair, or Edit?"(2026): TREK 기반 단일 혼란 500건·복합 혼란 200건. LLM-Z3 전체 재계획(Gemini)이 복합 혼란 성공률 최고, IPyHOPPER 계층적 수리(HTN)는 단일 혼란에서 거의 같은 성공률에 기존 일정을 훨씬 많이 보존, 수리·국소 편집은 편집 수가 적음. 비용: IPyHOPPER는 LLM 추론 0, LLM-Z3는 1회 호출, iTIMO 국소 편집 어댑터는 토큰을 훨씬 많이 씀 — [arXiv 2609.19654 초록](https://arxiv.org/abs/2609.19654) (정확한 %는 본문 미확인)
- Trip+(2026): 날씨·휴무·교통 혼란 시 분 단위 일정을 여러 턴에 걸쳐 수정하는 벤치마크, LLM 여행자 시뮬레이터로 평가 — [arXiv 2606.21169](https://arxiv.org/pdf/2606.21169) (검색 요약)
- ALAS(2025): 전체 재계획 대신 국소 보정으로 재계산 비용과 연쇄 영향을 줄이는 상태 유지 멀티 LLM 프레임워크(여행 일정이 아니라 작업장 스케줄링 등에서 검증) — [arXiv 2505.12501](https://arxiv.org/abs/2505.12501)
- 비LLM: 대중교통 지연 시 재경로로 Perth·Berlin에서 20~30분 절약 — [arXiv 2505.14193](https://arxiv.org/pdf/2505.14193)
- Hao et al.: 풀 수 없는 요청에서 unsat core로 원인과 수정 제안 — [ACL Anthology](https://aclanthology.org/2025.naacl-long.176/)

### Inferences
- 이 프로젝트 규모의 재계획은 "지금 시각·현재 위치를 시작점으로, 이미 방문한 곳은 고정, 남은 후보에서 코드로 다시 순서·영업 검사"가 맞다. LLM은 필요할 때 대체 후보 고르기에만 1회(또는 0회, 기존 후보 점수 재사용).
- 이 프로젝트의 R2 바꾸기(`/api/routes/replace`, Claude 안 부름)는 연구의 "LLM 없는 국소 수리"와 같은 방향이다. 대체 장소의 영업시간 재검사와 뒤 일정 시각 재계산(전파)을 반드시 넣어야 TripTide 실패를 피한다.
- 사용자 성향 "최소 변경 vs 재경로 허용"은 재계획 UI 옵션 후보.

### Gaps
- Google·NAVITIME 등 제품이 여행 중 지연·휴무에 일정을 자동 재조정하는지 공개 자료를 찾지 못함.
- Replan 논문의 정확한 성공률·보존율 수치는 PDF 본문 미확인.

## 5. 필수 방문지·여러 저장 루트·편집 지원 (간단히)

### Takeaway
제품들은 공통으로 "생성 후 사람이 편집"을 전제로 하고, 순서 자동 정렬은 편집된 하루 단위로 다시 돌리는 버튼 형태(Wanderlog, NAVITIME)다. 연구에서는 필수 방문지를 별도 제약으로 다룬다.

### Cited Findings
- ITINERA는 요청을 분해할 때 필수 방문(must-see) 항목을 따로 뽑음 — [ITINERA](https://arxiv.org/html/2402.07204v5)
- Wanderlog: 장소를 하루에 넣고 "Optimize route" → 출발·도착 선택 → 바뀐 점 보기·되돌리기 — [Wanderlog 도움말](https://help.wanderlog.com/hc/en-us/articles/13545624787867-Optimize-route)
- NAVITIME: 제안 일정을 지도·목록으로 보고 체류시간·방문 순서를 수동 편집 — [Response.jp](https://response.jp/article/2026/09/15/416622.html)
- Google AI Mode Canvas: 편집 가능한 일정 — [2차 블로그](https://monkeyeatingmango.com/blog/google-trip-planner/); Google은 AI Mode가 초안, Gemini가 대화, Maps가 장소 보관으로 나뉘어 있다는 평가 — 같은 출처
- Mindtrip: 일자별 편집 가능한 일정 — [unite.ai](https://www.unite.ai/best-ai-tools-for-travel-planning/) (2차 출처)
- 마이리얼트립·네이버: 일정 → 상품 예약 연결 — [ZDNet Korea](https://zdnet.co.kr/view/?no=20230223101252), [시대](https://www.sidae.com/article/2026092212095675512)

### Inferences
- "필수 장소는 고정 + 나머지만 최적화"는 OPTW의 필수 노드 제약으로 코드에서 쉽게 표현된다(LLM에 맡길 필요 없음).
- 편집 후 "다시 정렬" 버튼과 "되돌리기"가 업계 표준 패턴이다.

### Gaps
- 여러 저장 루트(버전) 관리 방식은 공개 자료에서 확인 못 함.

## 부록: 비용·지연 (요청당 약 $0.001, Haiku급 기준)

### Cited Findings
- 순수 LLM 에이전트는 GPT-4o로 요청당 최대 약 $2.43 — [ChinaTravel](https://arxiv.org/html/2412.13682)
- TTG(번역 LLM + MILP) 응답 약 5초 — [TTG](https://arxiv.org/html/2410.16456v1)
- LLM-Z3 재계획은 1회 호출, HTN 수리는 LLM 0회 — [arXiv 2609.19654](https://arxiv.org/abs/2609.19654)
- LLM-Modulo는 3~5회 반복 뒤 정체(그만큼 호출이 늘어남) — [ChinaTravel](https://arxiv.org/html/2412.13682)

### Inferences
- 예산 $0.001이면 반복형 LLM-Modulo·멀티에이전트는 제외. "LLM 1회(구조 출력으로 후보 선택) + 코드 솔버(순서·시간·영업) + 실패 시 코드 수리"만 맞는다.
- 후보 20곳·하루 4~6곳이면 순열·DP·작은 OPTW를 Python에서 밀리초 단위로 풀 수 있어 솔버 비용은 사실상 0이다(추정, 측정 아님).

### Gaps
- Haiku 가격·토큰 수 대비 요청당 비용은 이번 조사 범위에서 출처로 확인하지 않음(프로젝트의 S1b 실측: 15회 약 $0.15 = 회당 약 $0.01는 프로젝트 내부 기록).
