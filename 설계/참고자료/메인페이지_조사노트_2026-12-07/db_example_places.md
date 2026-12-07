# 시안 v3 예시 루트 장소 — DB 읽기 전용 조회 결과 (2026-12-07)

Supabase `place` 표를 읽기 전용 트랜잭션(`SET TRANSACTION READ ONLY`)으로 조회했다. 구글에서 받은 값(이름·좌표·경로)은 적지 않았다(D-025·D-038). `name_ko`는 우리 출처 값이다(mymaps = 커뮤니티 추천 지도(D-034)의 핀 이름, wikivoyage = 위키보이지).

## 전체 집계 (활성 장소)

- 활성 장소 124곳 · 요일 휴무(`closed_days`) 값이 있는 곳 1곳 · 머무는 시간(`stay_min`) 값이 있는 곳 48곳

## 시안에 쓴 장소

| id | name_ko | theme | area | stay_min | 출처(origin) | stay_min 근거 |
|---|---|---|---|---|---|---|
| pl_mm_46f20b37986fc2a5 | 난바 야사카 신사 | sight | 난바 | 20 | mymaps | knowledge |
| pl_mm_02d3214d52fda390 | 센니치마에 도구야스지 상점가 | sight | 난바 | 45 | mymaps | knowledge |
| pl_mm_3fbf44f80fdb40ce | 쿠로몬시장 | food | 닛폰바시 | 60 | mymaps | knowledge |
| pl_mm_ce20e2d0fe977d2d | 도톤보리 | sight | 난바 | 60 | mymaps | knowledge |
| pl_mm_ebf0e36b75b57b2f | 츠유노텐 신사(오하츠텐진) | sight | 우메다 | 20 | mymaps | knowledge |
| pl_wv_d755736278def328 | 하나다코 | food | 키타 | 20 | wikivoyage | knowledge |
| pl_wv_e9e186b6da7642bc | 우메다 공중정원 | sight | 키타 | 90 | wikivoyage | knowledge |
| pl_mm_ac8e33f05af20212 | 헵파이브 관람차 | sight | 우메다 | 30 | mymaps | knowledge |

- stay_min 근거: `knowledge` = Claude 일반 지식으로 채운 추정(S2b 보강), 빈칸 = 출처 값 또는 기본값.
- 예시의 방문 순서는 Claude가 손으로 고른 것이며, 실제 서비스는 이동이 짧은 순으로 코드가 정한다(`backend/app/routing.py`).
