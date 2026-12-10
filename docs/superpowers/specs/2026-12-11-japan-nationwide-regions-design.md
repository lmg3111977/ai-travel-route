# 일본 전국 권역 + 일관갤 핀 전량 적재 — 설계

- 날짜: 2026-12-11 · 상태: 설계 확정(실행 전) · 실행 계획: `docs/superpowers/plans/2026-12-11-japan-nationwide-regions.md` · 진행 기록: `docs/ops/전국권역_진행기록.md` · 결정: `설계/결정기록.md` D-087
- 표시: **민규 결정**(민규가 정함) · **가정**(민규 미답, 오케스트레이터 추천안으로 진행) · **[제안]**(Claude가 정한 기술 선택, 한 줄 이유) · **[추정]**(계산·조사 전 값). 숫자 뒤 [조정]은 실행 때 측정해 바꿔도 되는 값(바꾸면 진행 기록에 적음).
- 근거: `설계/결정기록.md` D-025·D-038(구글 데이터), D-072·D-073(묶음·기준 도시), D-085(전국 거점 비활성 적재), D-086(Text Search Pro), `설계/참고자료/딥리서치/reports/일본 전국 지역 묶음.md`(묶음 49개·시·군 커버리지), 같은 폴더 `research_notes/일본 전국 지역 묶음/0*.md`(시·군별 판정·추정 분).

## 1. 의도와 목표

일본 전국을 빈틈없이 **권역**으로 나누고, 민규의 구글 내 지도 갤러리(일관갤, map id `1EiQnB5tzN-QwCPq-X4FaB_MEifMj00c`) 핀 전부를 서비스 데이터로 넣는다.

- 목표 1: 일본의 모든 시·정·촌 단위가 정확히 하나의 **주 권역**에 속한다(사각형 bbox의 부정확·겹침 해소).
- 목표 2: 권역마다 **시내 / 근교 A / 근교 B** 링이 있고, 이동 범위 옵션(near·city·far)에 어떻게 연결될지 정해 둔다(실제 연결은 켜기 때).
- 목표 3: 모든 시·정·촌에 **도시 규모 분류**(공식 구분 + 인구)가 있다.
- 목표 4: 일관갤 핀 1,915개(메모 핀 '참고사항' 1개 제외)가 모두 `mymaps_row`에 단위와 함께 들어가고, 서비스 중이 아닌 도시 권역의 핀은 구글 place_id를 받아 `place` 행(보강·임베딩 포함)이 된다.
- 목표 5: 지금 서비스 중인 오사카의 추천 결과는 바뀌지 않는다.

## 2. 비목표(이번에 하지 않는 것)

- 권역·새 도시 켜기(`city.active=true`), 화면(도시·권역 선택), 계약(`contract.py` `REGIONS`) 변경 — 켜기는 별도 결정(민규 결정 4).
- 추천 코드(`backend/app/recommend.py` 등)가 링을 쓰게 바꾸는 일 — 바꾸면 오사카 결과가 바뀐다. 17절의 연결 설계만 둔다.
- 장소 세부 태그(자연·온천·역사·도시)와 권역 성격 자동 계산 — **가정**(5): 다음 작업(20절).
- 새 거점 도시의 위키보이지·Overture·역 적재 — 이번 범위는 일관갤 핀. 새 거점은 city 행만 만든다(20절 후속).
- 서비스 중인 도시(오사카) 권역의 새 핀을 `place`로 만드는 일 — 구글 후보 place_id까지만 받아 두고 켜기 때 만든다(14.4).

## 3. 정해진 것·가정·요청과 다른 점

| 구분 | 내용 |
|---|---|
| 민규 결정 1 | 일본 전체가 서비스 대상. 일관갤 핀 전부(메모 핀 1개 제외 1,915개)를 넣는다 |
| 민규 결정 2 | 권역은 핀 개수가 아니라 **땅 전체를 덮는다**. D-072 묶음(거점 + 일반 열차 편도 90분, A ≤45분 / B 45~90분, 신칸센 제외)에서 시작해, 덮이지 않은 곳 중 가장 큰 도시(인구·관광 등)를 새 거점으로 같은 규칙의 권역을 만들고 빈 곳이 없을 때까지 반복. 섬처럼 먼 곳은 새 권역 |
| 민규 결정 3 | ① 단위 = 시·군, 공개 행정경계로 핀→단위→권역을 하나로 ② 시내/A/B 링을 이동 범위에 연결 ③ 이동시간은 거리 기반 자동 + 90분 경계·섬만 시간표 조사 |
| 민규 결정 4 | 오사카 추천 결과는 바뀌면 안 된다. 새 권역·도시는 비활성으로 적재, 켜기는 별도 결정 |
| 가정 5 | 이번 범위는 권역 + 도시 규모 분류만. 장소 세부 태그·권역 성격 자동 계산은 다음 작업(민규 미답, 오케스트레이터 추천안) |
| **요청과 다른 점** [제안] | 단위를 **시(정령시는 시 하나, 도쿄 23구는 하나) + 정·촌 각각**으로 한다(郡으로 묶지 않음, 약 1,710단위 [추정]). 이유: 郡은 먼 정·촌을 한데 묶는다(예: 虻田郡에 니세코·구치안과 도야코가 함께, 吾妻郡에 구사쓰와 나카노조가 함께) — 거점이 정(町)인 하코네·구사쓰·후지카와구치코가 郡 단위면 거점 단위가 커져 링이 틀어진다. 보고서 대조용으로 郡 이름은 열로 남긴다(`gun_ja`). 결정 대기 1(21절) |
| **요청과 다른 점 2** [제안] | 오사카(서비스 중) 권역의 새 핀은 `place`를 만들지 않고 구글 후보 place_id만 받아 둔다(14.4). 이유: 민규 결정 1(핀 전부 서비스 데이터)과 결정 4(오사카 결과 무변경)가 부딪히는 곳이라 결정 4를 앞세움. 결정 대기 3 |
| **요청과 다른 점 3** [제안] | 씨앗 묶음 49개의 범위를 보고서의 시·군 목록 그대로 쓰지 않고, 새 권역과 같은 시간 모델 + 시간표 확인으로 다시 계산한다(11.1). 보고서 판정은 계수 보정과 "모델과 다르면 시간표 확인" 대상으로 쓴다. 이유: 보고서 분도 대부분 [추정]이고, 모든 권역이 같은 잣대여야 겹침·주 권역 판정이 일관된다. 결정 대기 4 |
| **요청과 다른 점 4** [제안] | 거점 점수에서 GDP를 뺀다(11.3). 이유: 시정촌 단위 공식 GDP가 전국에 고르게 없다. 인구 + 공식 도시 구분 + 민규가 고른 핀 수로 잰다 |
| 참고(장소 손실 없음) | 같은 레이어·같은 이름 핀 8쌍은 한 행이 된다(14.1). 7쌍은 같은 좌표, 1쌍(시코쿠 '뉴 레오마 월드', 184 m)은 테마파크 한 곳 안의 두 점이라 같은 장소 — 넣는 장소 수는 줄지 않는다 |

## 4. 제약

- 구글: 영구 저장은 place_id만, 좌표는 30일 캐시, displayName은 판정에만 쓰고 버림(D-025·D-038). Text Search Pro 월 무료 5,000(태평양 시간 월), 사용량 가드 4,800에서 멈춤, SearchText 하루 600(`resolve_google_ids.py`). Place Details Essentials 월 무료 10,000.
- 일관갤 핀 좌표: `mymaps_row.lat·lng`는 `retrieved_at`(KML 파일 수정 시각) + 30일에 매일 작업이 NULL로 만든다(`jobs.py` `NULL_PINS_SQL`). 이번 KML 수정 시각 2026-12-11 06:36 KST → **핀 좌표는 2027-01-10 06:36 KST에 사라진다.** 핀 좌표가 필요한 일(단위 배정, 구글 갤러리 검색)은 그 전에 끝낸다. KML 원본은 `data/`(git 제외)에 두고 2027-01-09까지 지운다.
- 실제 구글·Voyage 호출, DB 쓰기, 마이그레이션 적용, 클라우드 작업은 민규 승인 후(`docs/운영_명령.md`). 승인은 한 번에 묶는다(15.3).
- 범위는 줄이지 않는다(D-016). 날짜는 목표일 뿐(D-033) — 단, 위 핀 좌표 기한은 데이터 규칙(D-025·D-038)에서 나온 하드 기한이다.
- 적용된 마이그레이션은 고치지 않고 다음 번호를 더한다(지금 0001~0009).
- 실행 주체(`docs/오케스트레이션-역할.md`): 코드·CSV·조사는 구현 세션(워크트리, `.env` 없음), 구글·DB·Voyage 실행과 병합은 메인 폴더의 오케스트레이터. 원본 자료와 KML 사본은 메인 폴더 `data/`(절대 경로)에 하나만 둔다. 나눔은 계획 Global Constraints.

## 5. 검토한 방안과 선택

| 방안 | 내용 | 장점 | 단점 |
|---|---|---|---|
| A. 민규 방식(선택) | 묶음 49개에서 시작, 덮이지 않은 단위 중 가장 큰 곳을 거점으로 90분 권역을 반복해 땅 전체를 덮음 | 빈틈 없음, 거점이 "가장 큰 도시"라 설명 쉬움, 묶음 규칙(D-072) 그대로 | 작은 거점 권역이 많이 생김(추정 11절), 경계 판정에 시간표 조사 필요 |
| B. 거점에 가장 가까운 곳 붙이기 | 묶음 49개만 두고 모든 단위를 가장 가까운 거점에 붙임 | 권역 수 49개로 고정 | 90분을 넘는 단위가 생김(하루 90분 규칙 D-072 ② 위반), 섬·먼 곳이 엉뚱한 권역에 |
| C. bbox 넓히기 | 지금 도시 bbox를 키워 핀을 담음 | 코드 변경 최소 | 사각형 겹침·누락 그대로, 땅 전체를 덮지 못함, 바다·이웃 현 포함 |

- 선택 A. 이유: 민규 결정 2 그대로이고, B·C는 90분 규칙과 "빈틈 없음"을 동시에 지키지 못한다.

## 6. 용어

- **단위(unit):** 시(정령시는 구를 합쳐 시 하나), 도쿄 23구(하나, 코드 `13100`), 정·촌. 코드는 全国地方公共団体コード 5자리(검사 숫자 없음). 북방영토 6촌(`01695`~`01700`)과 소속 미정지(코드 없음)는 뺀다.
- **권역(region):** 거점 도시 하나 + 그 거점에서 편도 90분 안 단위들. 권역 코드 = 거점 도시의 city 코드.
- **링:** `core`(거점 단위 자신) · `a`(0 < 추정 분 ≤ 45) · `b`(45 < 분 ≤ 90).
- **주 권역(primary):** 단위가 속하는 하나의 권역. 여러 권역의 90분 안에 들면 나머지는 겹침(보조) 행으로 남는다.
- **땅덩이(landmass):** 행정경계 다각형이 땅으로 이어진 묶음(혼슈·홋카이도·규슈·시코쿠·오키나와 본섬과 그 밖 섬들).
- **연결(link):** 땅덩이 사이를 잇는 철도·도로 다리·해저터널·배 노선. 시간표로 분을 정한다.

## 7. 데이터 출처·라이선스(2026-12-11 공식 페이지 확인)

| 자료 | 쓰는 곳 | 판 | 조건 |
|---|---|---|---|
| 국토수치정보 행정구역 N03 | 단위 다각형·코드·郡 이름 | 2026년판(기준일 2026-01-01, `N03-20260101_GML.zip` 766MB, 없으면 2025년판) | CC BY 4.0, 출처·가공 표시 |
| 국토수치정보 철도 N02 | 단위 안 역 유무, 거점 역 | 2024년판 | CC BY 4.0(2020년 이후분). 역은 점이 아니라 **선**(승강장 구간) 데이터 → 역 위치 = 선의 대표점(`representative_point`), 역 유무 = 선이 단위 다각형과 닿음 |
| 국토수치정보 역별 승하차객 S12 | 새 거점 대표역(승하차 최대) | 2022년판 이후 | CC BY 4.0(옛 3.1판은 비상업이라 쓰지 않음). N02와 같은 선 데이터(위치는 선의 대표점). JR 규슈 상위 300역 밖·JR 홋카이도/동일본 무인역은 값 없음 |
| e-Stat 令和2年 국세조사 인구 | 단위 인구 | 2020 | 정부표준이용규약 2.0(CC BY 4.0 호환), 출처 표시 |
| 총무성 지정도시·중핵시·시행시특례시 목록 | 시 구분 | 실행 때 최신 | 정부 웹 콘텐츠(정부표준이용규약) |
| Wikidata(P429 단체 코드·P625 좌표·영어 이름) | 단위 대표점·영어 이름 | 실행 때 | CC0 |

- 쓰지 않는 것: 국토수치정보 P34(시구정촌 청사) — 비상업 조건. GDP — 시정촌 단위 공식 값이 전국에 고르게 없다(거점 점수에서 뺌).
- 원본은 `data/jp_open/`(git 제외). 출처 고지(국토수치정보·e-Stat)는 켜기 때 `/attributions`에 더한다(20절). 저장소에는 가공한 작은 CSV만 넣는다.

## 8. 데이터 모델

### 8.1 마이그레이션 `0010_jp_regions.sql` [제안]

```sql
SET LOCAL lock_timeout = '5s';  -- 0001~0009와 같게: 열 추가·외래 키가 place·mymaps_row·city에 짧은 잠금을 잡는다
CREATE TABLE IF NOT EXISTS jp_unit (
    code        text PRIMARY KEY CHECK (code ~ '^[0-9]{5}$'),
    pref_code   smallint NOT NULL CHECK (pref_code BETWEEN 1 AND 47),
    name_ja     text NOT NULL,
    name_en     text,                 -- Wikidata 영어 이름(새 거점 코드 만들 때)
    gun_ja      text,                 -- 정·촌의 郡 이름(보고서 시·군 단위 대조용)
    kind        text NOT NULL CHECK (kind IN ('special_wards','designated','core','special','city','town','village')),
    population  integer CHECK (population >= 0),
    size_band   text NOT NULL CHECK (size_band IN ('metro','large','mid','small','town')),
    rep_lat     double precision NOT NULL,
    rep_lng     double precision NOT NULL,   -- 대표점(Wikidata P625 = 대개 청사, 없으면 경계 안 한 점)
    has_station boolean NOT NULL,
    landmass    text NOT NULL
);
CREATE TABLE IF NOT EXISTS region (
    code       text PRIMARY KEY,
    hub_city   text NOT NULL UNIQUE REFERENCES city(code),
    hub_unit   text NOT NULL REFERENCES jp_unit(code),
    kind       text NOT NULL CHECK (kind IN ('bundle','new','island')),
    round      smallint NOT NULL CHECK (round >= 0),   -- 묶음 0, 새 권역은 만든 순서 1~
    hub_score  real,                                    -- 새 권역 거점 점수(묶음은 NULL)
    CHECK (code = hub_city)
);
CREATE TABLE IF NOT EXISTS region_unit (
    region     text NOT NULL REFERENCES region(code),
    unit       text NOT NULL REFERENCES jp_unit(code),
    ring       text NOT NULL CHECK (ring IN ('core','a','b')),
    minutes    smallint NOT NULL CHECK (minutes BETWEEN 0 AND 90),
    basis      text NOT NULL CHECK (basis IN ('model','timetable')),
    is_primary boolean NOT NULL,
    PRIMARY KEY (region, unit)
);
CREATE UNIQUE INDEX IF NOT EXISTS region_unit_one_primary ON region_unit (unit) WHERE is_primary;
ALTER TABLE place      ADD COLUMN IF NOT EXISTS unit_code text REFERENCES jp_unit(code);
ALTER TABLE mymaps_row ADD COLUMN IF NOT EXISTS unit_code text REFERENCES jp_unit(code);
ALTER TABLE jp_unit ENABLE ROW LEVEL SECURITY;
ALTER TABLE region ENABLE ROW LEVEL SECURITY;
ALTER TABLE region_unit ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON jp_unit, region, region_unit FROM anon, authenticated, service_role;  -- 0003·0006과 같게: Data API 롤은 못 봄
```

- [제안] 다각형은 DB에 넣지 않는다. 이유: 지금 서버는 다각형을 쓰지 않고, 배정은 적재 스크립트가 `data/`의 N03로 한 번 하면 되며 DB(무료 500MB, 지금 40MB)를 아낀다.
- [제안] `region.active` 열은 두지 않는다. 이유: 서비스 여부는 이미 `city.active`가 가르고, 서버는 region 표를 읽지 않는다. 켜기 때 필요하면 그때 더한다.
- 백업(`backend/backup/backup.py`): 새 표 3개는 데이터까지 담는 표(개인정보·구글 유래 값 없음) → `tests/test_backup.py` `DATA_TABLES`에 더한다.
- 되돌리기(머리말 주석에 적음): `ALTER TABLE mymaps_row DROP COLUMN unit_code; ALTER TABLE place DROP COLUMN unit_code; DROP TABLE region_unit, region, jp_unit; DELETE FROM schema_migrations WHERE version = 10;`(적용 기록을 지우지 않으면 `apply_schema.py`가 다시 적용하지 않는다). 0011도 되돌릴 때는 18절 순서대로 0011 먼저.

### 8.2 마이그레이션 `0011_jp_region_hub_cities.sql` [제안]

- 새 거점(새 권역 + 보류였던 미야코지마)의 `city` 행을 0009와 같은 모양으로 비활성(`active=false`) 삽입, `ON CONFLICT (code) DO NOTHING`. 값은 `backend/seed/cities.json`에 같은 순서로 더한다(`tests/test_multicity.py`가 0009 뒤 파일을 함께 읽어 대조).
- 스크립트(`gen_hub_cities.py`)가 만든다. 사람이 손으로 쓰지 않는다.
- **번호** [제안]: 0010·0011은 같은 작업·같은 커밋에서 만든다. 만들기 직전에 `backend/migrations/`와 main 최신 커밋의 마지막 번호를 다시 본다 — 다른 세션이 먼저 0010을 썼으면 그다음 두 번호를 쓰고 이 문서·계획의 번호를 그 값으로 읽는다. 이유: `apply_schema.py`는 이미 적용된 가장 큰 번호보다 앞 번호 파일을 거절한다.
- **적용 뒤 거점이 더 생기면**(11.7 고정 모드 재계산): 적용된 0011은 다시 만들거나 고치지 않는다. 새 거점 행만 다음 번호(0012~)로 만들고, 적용은 따로 승인(15.3 승인 B).

### 8.3 `place.city`의 뜻

- 이번부터 `place.city` = **그 장소가 속한 단위의 주 권역 거점 도시**(새로 만드는 장소). 예: 우지(宇治市) 핀 → 주 권역이 교토면 `city='kyoto'`.
- 기존 장소(위키보이지·Overture·오사카 갤러리)의 `city`는 바꾸지 않는다(오사카 무변경 + 기존 적재 규칙 유지). `unit_code`만 채우고, `city`와 단위의 주 권역이 다른 장소 수를 도시별로 진행 기록에 남긴다(켜기 때 정리).

## 9. 단위 만들기(`jp_unit`)

1. N03 다각형을 읽어 코드별로 합친다. 정령시의 구 다각형(N03_005에 구 이름)은 그 시 코드로, 도쿄 특별구(`13101`~`13123`)는 `13100`으로 합친다. 코드가 빈 다각형(소속 미정지)과 북방영토 6촌은 버린다.
2. 정령시 코드는 총무성 지정도시 목록(`seed/jp_city_class.csv`)에서 현 코드 + 시 이름(N03_004)으로 찾는다.
3. `kind`: 23구 `special_wards`, 지정도시 `designated`, 중핵시 `core`, 시행시특례시 `special`, 그 밖의 시 `city`, 町 `town`, 村 `village`(N03_004 끝 글자 시·町·村, 총무성 목록 우선).
4. `population`: 2020 국세조사. N03 2026 코드와 안 맞는 코드는 0건이어야 한다(있으면 `seed/jp_unit_code_map.csv`로 옛 코드→새 코드 합산).
5. 대표점: Wikidata P625(P429 앞 5자리로 대조). 없거나 그 단위 다각형 밖이면 다각형 안 한 점(shapely `representative_point`).
6. `has_station`: N02 역(선)이 단위 다각형과 하나라도 닿으면 true(경계에 걸친 역은 양쪽 단위 모두 true).
7. `landmass`: 다각형 조각을 100 m [조정] 안에서 서로 닿으면 한 덩이로 묶고(union-find), 단위는 대표점이 든 조각의 덩이를 갖는다. 이름: 도쿄역 덩이 `honshu`, 삿포로역 `hokkaido`, 하카타역 `kyushu`, 다카마쓰역 `shikoku`, 나하 `okinawa`, 그 밖은 `L` + 그 덩이 단위 코드 중 가장 작은 것.

## 10. 이동시간 판정

### 10.1 거리 기반 추정(모델)

- 거리: 거점점(10.4)에서 단위 대표점까지 직선(대원) km.
- 같은 땅덩이: `분 = a_mode + d / v_mode`. 단위에 역이 있으면(`has_station`) 철도식, 없으면 버스식(D-072 ⑤ 일반 열차 기준, 철도 없는 곳은 노선버스 — 보고서 정의).
- 다른 땅덩이: **연결 한 번만** 거친다 [제안]: `분 = a + d(거점점, 연결 출발 단위)/v + 연결 분 + d(연결 도착 단위, 대상 단위)/v`(연결 양 끝이 거점·대상 자신이면 그 거리 0). 연결이 없으면 도달 못 함(∞). 이유: 다리·해저터널을 땅처럼 합치면 바다를 가로지르는 직선(예: 히로시마→마쓰야마)을 실제보다 훨씬 짧게 잰다.
- 계수 보정: 보고서 노트의 시·군 판정(추정 분, 약 840단위)에서 단위 코드·묶음 거점·분(범위면 가운데)·버스 여부를 뽑아(`seed/jp_report_judgments.csv`), 철도·버스 따로 최소제곱으로 `a`·`v`를 맞춘다. 표본이 30쌍 미만이거나 `v`가 0.4~2.0 km/분 밖이면 기본값 [제안, 조정]: 철도 `a=12, v=1.0`(90분 ≈ 78 km), 버스 `a=10, v=0.55`(90분 ≈ 44 km). 결과는 `seed/jp_time_model.json`(계수·표본 수·평균 절대 오차).
- 보고서 노트 값 자체가 대부분 [추정]이라 계수도 근사다. 그래서 아래 10.3의 시간표 확인을 둔다.

### 10.2 연결(`seed/jp_links.csv`)

- 열: `unit_a, unit_b, mode(rail|road|ferry), minutes, source_url, checked_on, note`. 양방향.
- 만드는 법: 9절 7번의 땅덩이 중 혼슈가 아닌 것마다(홋카이도·규슈·시코쿠·오키나와 포함) 가장 짧은 대중교통 연결을 시간표로 찾는다. 예 [추정, 실행 때 확인]: 혼슈↔규슈 관문(시모노세키↔고쿠라, rail), 혼슈↔시코쿠 세토대교(구라시키 고지마↔사카이데, rail), 아와지 섬(아카시↔아와지 고속버스, road), 우노항↔나오시마(ferry), 다카마쓰↔쇼도시마(ferry), 미야지마구치↔미야지마는 같은 단위(하쓰카이치시)라 연결 불필요. 혼슈↔홋카이도는 일반 열차 연결이 없다(세이칸 터널은 신칸센만) → 넣지 않는다.
- 연결이 없는 땅덩이(정기편 없음·90분 밖 등)는 그대로 두면 알고리즘이 스스로 새 권역을 만든다(섬 규칙, 11.4).

### 10.3 시간표 확인(`seed/jp_time_checks.csv`)

- 대상(민규 결정 3 ③): ① 추정 75~105분 [조정]인 (거점, 단위) 쌍(90분 경계) ② 보고서 판정과 모델이 90분 안/밖을 다르게 본 쌍 ③ 연결을 거치는 쌍 중 추정 60분 이상(섬). 45분 경계(A/B 구분)는 모델 값만 쓴다(민규 결정 범위 밖, 켜기 때 다시 봄).
- 순서: **핀이 있는 단위부터**(갤러리 적재 전에 끝냄), 핀 없는 단위는 그다음(시간이 모자라면 `~`로 다음 차수, D-033).
- 열: `hub_unit, unit, est_min, reason(boundary|disagree|island), has_pins, minutes, mode, source_url, checked_on`. `minutes`가 빈 행은 아직 안 본 것. 출처는 철도·버스·배 회사 공식 시간표(또는 공식 노선 안내) — 구글 지도는 쓰지 않는다(구글 호출이 아니어도 구글 콘텐츠).
- 확인한 값은 그 (거점, 단위)의 모델 값을 덮고 `basis='timetable'`.

### 10.4 거점점

- 묶음 49개: `cities.json`의 출발 지점 — 오사카 `umeda`(보고서 대표역 오사카역), 도쿄 `tokyo`(도쿄역), 나머지는 하나뿐인 출발 지점. 미야코지마는 宮古島市 대표점(시청, 보고서 "平良").
- 새 거점: 그 단위와 닿는 S12 역(선) 중 승하차가 가장 많은 역 → 없으면 그 단위와 닿는 N02 역 중 대표점에 가장 가까운 역 → 역이 없으면 대표점(버스 거점). 역의 점은 선의 대표점(7절). `seed/jp_regions.csv`에 `hub_lat, hub_lng, hub_point_name_ja, hub_point_source(s12|n02|office)`.

## 11. 권역 생성 알고리즘(`build_regions.py`, DB 없이 CSV만)

### 11.1 씨앗

- D-072 묶음 49개(48개 city 행 + 미야코지마). 거점 단위 = 거점점이 든 단위. 씨앗 권역의 범위도 보고서 목록이 아니라 **같은 모델로 계산**한다(보고서는 보정·대조용). `kind='bundle'`, `round=0`.

### 11.2 덮기

- 권역 R은 `분(R, u) ≤ 90`인 모든 단위 u를 담는다(이미 다른 권역에 든 단위도 겹침으로 담음). 거점 단위는 0분 `core`.

### 11.3 반복(새 거점)

```
covered = 씨앗 권역들이 담은 단위
round = 0
while 덮이지 않은 단위가 있다:
    round += 1
    h = 덮이지 않은 단위 중 score 최대(같으면 코드가 작은 것) — 강제 거점이 남았으면 그것 먼저
    새 권역 R(h) 만들기(거점점 10.4), 11.2대로 덮기
    covered |= R(h)가 담은 단위
```

- **점수** [제안]: `score = log10(인구) + 구분 가산 + 0.5 × log10(1 + 그 단위의 일관갤 핀 수)`. 구분 가산: 23구·지정도시 0.5, 중핵시 0.3, 시행시특례시 0.2, 그 밖의 시 0.1, 정·촌 0. 이유: 민규 "가장 큰 도시(인구·GDP·관광명소 등)" — 인구가 중심, 공식 구분이 도시 기능을 보태고, 관광은 민규가 직접 고른 핀 수로 잰다(GDP는 7절대로 뺌). 인구 0·없음은 `log10(1)=0`.
- **종료:** 매 회 거점 단위 자신(0분)이 덮이므로 회수 ≤ 단위 수. 끝나면 모든 단위가 어떤 권역에 든다.
- **강제·금지 목록** `seed/jp_hub_overrides.csv`(`unit, action(force_hub|never_hub), reason`, 처음엔 머리줄만): 민규가 권역 결과를 보고 바꾸고 싶을 때만 쓴다. `never_hub` 단위가 끝까지 덮이지 않으면 거점이 되고 경고를 낸다(종료 보장).

### 11.4 섬

- 연결(10.2)이 없거나 연결해도 90분 밖인 섬 단위는 11.3에서 저절로 새 권역의 거점이 되거나 같은 섬 거점 권역에 든다. 거점 단위의 땅덩이가 혼슈·홋카이도·규슈·시코쿠·오키나와가 아니면 `kind='island'`, 그 밖 새 권역은 `kind='new'`.

### 11.5 주 권역(겹침 처리)

- 거점 단위는 자기 권역이 주 권역.
- 그 밖 단위는 담은 권역 중 `분`이 가장 작은 권역. 같으면 `round`가 작은 쪽(묶음 우선), 그래도 같으면 권역 코드 순.
- 나머지는 `is_primary=false` 행으로 남긴다(켜기 때 "멀어도 괜찮아요"의 겹친 근교, D-072 "한 도시가 두 묶음의 근교가 될 수 있다").

### 11.6 링

- `core` = 거점 단위, `a` = 0 < 분 ≤ 45, `b` = 45 < 분 ≤ 90. 분은 반올림 정수, 시간표 값이 있으면 그 값.

### 11.7 결과물과 고정 규칙

- `seed/jp_regions.csv`(`code, name_ko, hub_unit, hub_lat, hub_lng, hub_point_name_ja, hub_point_source, kind, round, hub_score`), `seed/jp_region_units.csv`(`region, unit, ring, minutes, basis, is_primary`), `seed/jp_time_checks.csv`(10.3), 검토용 지도 `data/jp_open/regions_map.html`(git 제외, 단위 대표점을 권역 색으로).
- 새 권역 코드 [제안]: 거점 단위 영어 이름(Wikidata)을 소문자 a~z만 남겨(장음 부호·하이픈·`-shi/-machi/-cho/-mura/-son` 꼬리 제거) 만든다. 기존 city 코드·출발 지점 코드와 겹치면 현 영어 이름을 붙인다(예: `fuchuhiroshima`). 시험이 `[a-z]+`와 겹침 없음을 검사한다(`test_multicity.py`).
- **장소가 생긴 뒤의 고정** [제안]: 갤러리 적재(14절)가 끝난 단위는 주 권역을 고정한다. 핀 없는 단위의 시간표 확인을 나중에 반영해 새 거점이 생겨도, 장소가 있는 단위의 주 권역은 바꾸지 않고 바뀌어야 할 단위 목록만 진행 기록에 남긴다(장소 옮기기는 켜기 때). 이유: 장소의 `city`·보강 CSV·임베딩이 도시별이라 옮기면 연쇄 작업이 생긴다.
- 고정 모드(`build_regions.py --freeze-pinned`)에서는 1차 확정 거점을 **모두 강제 거점**으로 둔다 → 거점은 빠지지 않고 새 거점만 더해진다(빠진 거점의 city 행·장소 처리 문제가 생기지 않음). 고정 단위는 덮인 것으로 보고 새 거점 후보에서 빼며, 그 주 권역 행은 앞 값 그대로 둔다. 나중 시간표 값이 90분을 넘어도 행은 그대로 두고 목록(`frozen-over90`)만 남긴다(켜기 때 처리). 새 거점이 생기면 8.2 "적용 뒤 거점이 더 생기면"대로 다음 번호 마이그레이션 + 승인 B.

### 11.8 규모 추정 [추정]

- Wikidata 시정촌 좌표(1,677단위)로 직선 거리만 써서 돌린 거친 모의(섬 분리·시간표 없음): 90분을 직선 45 km로 보면 새 거점 126(합계 175), 60 km면 67(합계 116), 75 km면 40(합계 89). 그중 인구 2만 미만 거점이 18~52곳.
- 같은 모의에서 핀 1,916개 중 씨앗 49개 거점의 90분(직선 45~75 km) 안: 1,496~1,815개.
- 결론 [추정]: 권역은 **약 100~180개, 섬 권역을 따로 세면 그보다 수십 개 더**. 실제 수는 보정 계수와 섬 연결에 달려 실행 때 정해진다.

## 12. 도시 규모 분류

- 모든 단위에 `kind`(9절 3번)와 `population`, 그리고 [제안] `size_band`:
  - `metro`: 23구·지정도시
  - `large`: 중핵시·시행시특례시, 또는 인구 20만 이상인 그 밖의 시
  - `mid`: 그 밖의 시 중 인구 5만 이상
  - `small`: 그 밖의 시 중 인구 5만 미만
  - `town`: 정·촌
- 이유: 공식 구분(지정도시 인구 50만·중핵시 20만 기준)을 따르고 그 밖은 인구로 나눈다. 권역의 규모는 거점 단위의 `size_band`로 읽는다(따로 저장하지 않음).

## 13. 새 거점의 city 행

- `place.city` 외래키 때문에 새 권역마다 city 행이 필요하다(비활성). 값:
  - `code` = 권역 코드(11.7), `name_ko` = 거점 단위 한국어 이름(세션 지식, `seed/jp_hub_names.csv`).
  - `start_points` = `{<code>: 거점점}`(10.4), 출발 지점 한국어 이름은 `backend/app/note_parser.py` `NATIONWIDE_AREAS`에 기존 46곳과 같은 모양으로 더한다(`(역 이름 한국어, 일본어, 영어 소문자)`, 역이 없으면 "○○ 시청"·"○○ 정사무소").
  - `bbox` = D-085 규칙: 거점점 둘레 ±5 km(지정도시 ±10 km)와 거점 단위 다각형 bbox의 겹친 부분을 0.01도 바깥으로 올림. 다른 도시 bbox와 겹치면 나중 도시 쪽 변을 두 bbox 사이 가운데로 자른다(시험이 겹침 없음 검사).
  - `wikivoyage_main` = MediaWiki API로 확인한 영어 위키보이지 문서 제목(넘겨주기를 따라간 최종 제목, 없으면 그 현 문서), `stations_fixture` = `<code>_stations.json`, `seed_prefix` = `<code>_`, `source` = 출처 메모.
- 이번에는 이 도시들의 위키보이지·Overture·역을 적재하지 않는다(2절).

## 14. 핀 적재 흐름

### 14.1 KML 현황(2026-12-11 읽기 전용 분석)

- 장소표 1,916개 = 메모 핀 1(레이어 '참고사항') + 1,915. 모두 점(Point).
- 같은 레이어·같은 이름 8쌍(7쌍은 같은 좌표, 1쌍은 184 m 떨어짐) → `mymaps_row` 기본키(map_id, layer, name_norm)로 한 행이 된다. **고유 1,907곳.**
- 이미 DB에 있는 핀: 오사카 48행(오사카 bbox 안 핀 48개가 모두 `seed/mymaps_names.csv`에 있음 → 오사카 bbox 안 새 핀 0). 새로 넣을 핀 **1,859곳**.
- 좌표 범위 북위 24.06~45.52·동경 122.93~145.19(모두 일본 안).

### 14.2 흐름

1. KML을 `data/`로 수정 시각을 지켜 복사(`retrieved_at` = 2026-12-11 06:36 KST).
2. `import_mymaps_kml.py`(전국으로 바꿈, 14.3): '참고사항' 레이어 건너뜀 → 핀마다 N03로 단위 배정 → `mymaps_row` 넣기(새 행 `pending` + `unit_code`), 기존 행은 `unit_code`만 채움(좌표는 되살리지 않음, D-038).
3. 이름 CSV: 새 핀마다 `name_ja`·`name_en`·`confidence`를 Claude Code 세션(구독)이 핀 이름(한국어)·좌표·단위 이름으로 채워 전국 한 파일 `backend/seed/mymaps_names.csv`에 더한다(지금 오사카 48행이 있는 파일, 형식 그대로).
4. `resolve_google_ids.py --phase gallery --city all`(14.3): 핀의 단위 → 주 권역 → 거점 도시를 DB에서 읽어, 서비스 중이 아닌 도시 핀은 지금처럼 `place`(origin mymaps, geom NULL, 구글 캐시 30일)를 만들고(새 장소의 `unit_code` = 핀의 단위), 서비스 중인 도시 핀은 14.4대로. 이미 있는 안 켠 도시 장소가 같은 place_id를 가지면 기존 S2b 규칙(`MARK_COMMUNITY_SQL`: 커뮤니티 픽 표시, geom NULL·구글 캐시 좌표로)대로 바뀐다 — 서비스 영향 없음, 수를 진행 기록에. D-086(`--phase others`)과 동시에 돌리지 않는다(15.2).
5. 수동 확인 행(100 m 초과·이름 다름·애매·결과 없음)은 민규가 `--review`(1시간 상자, 구글 지도 링크를 보고 y/n/place_id)로 정한다 — 화면을 보는 사람 일이라 민규 직접 할 일. 결정은 다음 `--phase gallery` 실행 때 반영(Place Details Essentials, 실행마다 `--details-limit` 기본 50건까지). 후보 place_id가 CSV에 남아 있어 핀 좌표 기한(2027-01-10) 뒤에도 결정할 수 있다(후보 없음 행만 기한 영향).
6. 도시마다 `match_places.py --city <c>`(짝짓기·병합·lesser_known) → `enrich_places.py --city <c>`(세션이 채운 `seed/<c>_enrich_places.csv`: theme·price_band·stay_min·closed_days·name_ko·area·basis, name_ko는 핀 이름 기준) → `embed_texts.py --city <c>`(Voyage).
7. `load_regions.py --backfill-places`(갤러리 검색 전, 핀 적재 직후): 기존 장소(geom 있는 것은 N03로, 갤러리 장소는 `mymaps_row.unit_code`로) `place.unit_code` 채우기. 4번이 새로 만드는 장소는 만들 때 `unit_code`가 들어가고, 4번이 커뮤니티 픽으로 바꾸는 기존 장소는 비어 있을 때만 핀의 단위로 채운다. 구글 캐시 좌표로는 배정하지 않는다(구글 좌표 유래 값을 영구 저장하지 않기 위해, 해당 장소는 NULL로 두고 수를 남김).

### 14.3 코드 바꾸는 곳 [제안]

- `import_mymaps_kml.py`: `--city`·bbox 거르기를 없애고 전국 + 단위 배정으로 바꾼다(옛 방식은 남기지 않음). 다각형 밖 핀은 1 km [조정] 안 가장 가까운 단위, 그 밖은 `seed/mymaps_unit_overrides.csv`(`layer, name_norm, unit_code, reason`)로 정하고 없으면 배정 안 됨 목록을 출력하고 실패 코드로 끝난다. 같은 레이어·이름인데 100 m 넘게 떨어진 핀은 경고로 보여 준다(뒤 핀은 기본키 때문에 빠짐 — 1쌍 184 m, 진행 기록에 남김).
- `resolve_google_ids.py`:
  - 이름·수동 CSV를 도시별에서 **전국 한 파일**로(`seed/mymaps_names.csv`·`seed/mymaps_manual.csv`, 지금 오사카 파일 이름 그대로 — 도시 접두어 경로는 없앰).
  - 갤러리 행의 도시를 이름 CSV가 아니라 DB(`mymaps_row.unit_code` → `region_unit` 주 권역 → `region.hub_city`)에서 정한다. `--city all`(갤러리 단계만)은 모든 도시, `--city <c>`는 그 도시만. 단위가 없는 핀은 건너뛰고 수를 출력. `--city`는 공용 `add_city_arg`(선택지 = `cities.json`) 대신 이 스크립트 전용 인자로 `all`을 더하고, `main`의 `get_city(args.city)` 호출(이름·수동 CSV 경로, 검색 치우침)은 전국 경로·행마다의 도시로 바꾼다.
  - 서비스 중인 도시(14.4) 처리, 사용량 CSV의 도시 칸은 `--city all`이면 `all`.
  - 수동 결정 반영(`apply_manual`)에 실행당 Place Details 상한 `--details-limit`(기본 50 [제안])을 둔다. 이유: 지금은 `--limit`이 Text Search만 세고 수동 반영은 상한이 없다. 매일 작업이 구글 위치 하루 몫 150 중 80을 쓰고(`jobs.py`) 남은 70을 손 실행·D-081 지도 고르기가 나눠 쓰므로 그보다 작게.
  - 새 갤러리 장소 INSERT에 `unit_code`, 커뮤니티 픽 UPDATE에 `unit_code = COALESCE(unit_code, 핀의 단위)`.
- 나머지 스크립트(`match_places`·`enrich_places`·`embed_texts`)는 그대로 도시별로 돈다.

### 14.4 서비스 중인 도시(오사카) 권역의 핀

- 주 권역이 오사카인 단위(예: 고베·사카이·니시노미야, 나라·와카야마 등 [추정] 약 70~130곳)의 새 핀과, 검색 결과 place_id를 **서비스 중인 도시의 기존 장소**가 이미 가진 핀은 `place`를 만들거나 고치지 않는다.
- 대신 `mymaps_row.match_status='manual'`, `seed/mymaps_manual.csv`에 `reason='live_city'`, `candidate_place_id`(판정이 맞으면 그 place_id, 아니면 판정 후보), `decision` 빈칸으로 적는다. 구글 위치 캐시(`place_geo_cache`)도 쓰지 않는다(장소가 없으니 붙일 곳이 없고, 좌표를 남기지 않음 — 시험). 핀 좌표는 다른 행처럼 NULL이 된다.
- 이유: 오사카 "멀어도 괜찮아요"는 `city='osaka'` 활성 장소 전체라 새 장소가 바로 결과에 들어가고, 기존 장소를 갤러리 장소로 바꾸면 `is_community_pick`·`lesser_known`·좌표가 바뀐다. place_id는 영구 저장 가능 값이라 지금 받아 두면, 켜기 때 `decision=accept`만 채워 `apply_manual`(Place Details Essentials 1건씩)로 만들 수 있다 — 핀 좌표가 사라진 뒤에도.
- `--review`는 `live_city` 행을 묻지 않는다(켜기 때 처리).

## 15. 구글·외부 호출 비용과 쿼터

### 15.1 호출 수 [추정]

| 호출 | 수 | 무료 구간 | 비고 |
|---|---|---|---|
| Text Search Pro(갤러리) | 1,859 + 다시 찾기 ≤10% | 월 5,000(가드 4,800) | 하루 590(`--limit` 기본) |
| Place Details Essentials(수동 결정 반영) | ≤ 약 450(오사카 때 수동 비율로 어림) | 월 10,000 | 하루 ≤50 [제안](`--details-limit`, 14.3 — 구글 위치 하루 몫 150 중 매일 작업 80, 남은 70을 D-081 등과 나눔) |
| Voyage 임베딩 | 장소 약 1,750 × 약 150토큰 ≈ 0.3M 토큰 | 무료 토큰 안 [추정] | 기존과 같은 모델 |
| Wikidata SPARQL·MediaWiki API·국토수치정보·e-Stat 받기 | 수 회 | 무료·키 없음 | 구글 아님 |

- 예상 비용 0원. 사용량 가드(4,800)가 유료 구간 전에 멈춘다.

### 15.2 월 배분

- 12월 남은 몫 = 4,800 − 실행 시점 이번 달 누계(`seed/google_pro_usage.csv`) − 다시 찾기 여유 300 [조정]. D-086 "그 밖의 장소"(약 2,779건)도 같은 몫·하루 600을 나눠 쓴다.
- **갤러리 먼저** [제안]: 갤러리는 핀 좌표 기한(2027-01-10)이 있고 D-086은 기한이 없다. 실행 세션은 12월 남은 날에 갤러리를 먼저 돌리고, 12월 몫이 모자라면 1월 1일 17:00 KST(태평양 시간 월 시작) 이후 2027-01-09까지 남은 갤러리를 끝낸다. 이 순서는 오케스트레이터가 진행판에 적는다(실행 세션이 하위 세션이면 보고로 요청).
- **동시 실행 금지:** 갤러리와 D-086(`--phase others`)을 같은 시각에 돌리지 않는다. 이유: 사용량 CSV(`seed/google_pro_usage.csv`)를 실행마다 통째로 다시 쓰므로 두 실행이 겹치면 한쪽 기록이 사라져 가드가 적게 센다. 하루 600 쿼터도 나눠 쓴다.
- 2026-12-28까지 갤러리 검색을 시작하지 못하면 멈추고 보고한다(기한 위험).

### 15.3 승인 지점(한 번에 묶음)

- **시작 확인**(실행 시작 때 한 번, 오케스트레이터가 묻음): 21절 결정 대기 1·3·4의 답과 공개 자료 받기(N03 약 766MB 등, 무료·키 없음) 승인. 위임 중에도 다운로드는 묻는 항목이고, 결정 1·3·4는 작업 2·12·7의 입력이라 먼저 받는다.
- **승인 A**(권역 결과 확인 + DB·구글·Voyage 전부): 권역 표·지도·요약을 보이고 한 번에 묻는다. 항목: DB 백업 1회(기존 `db-backup` 작업 손으로 실행), 0010·0011 적용, `load_regions`, 핀 적재, `place.unit_code` 채우기, 갤러리 Text Search Pro·Place Details Essentials, `match_places`·`enrich_places`·`embed_texts`. 비용 0원 예상(무료 구간), 되돌리기 18절.
- 민규가 일부만 승인하면 승인된 것까지만 하고 나머지는 "결정 대기"로 남긴다.
- **승인 B**(필요할 때만): 핀 없는 단위의 시간표 확인을 반영한 재계산(11.7 고정 모드)에서 새 거점이 생겼을 때, 다음 번호 마이그레이션(새 거점 city 행)·`load_regions` 재적재를 묻는다. 새 거점이 없고 링·분만 바뀌면 `load_regions` 재적재는 승인 A ③ 범위다.
- 승인과 별개로 민규 직접 할 일: 갤러리 수동 확인(`--review`, 1시간 상자 여러 번, 14.2 5번).

## 16. 오사카 무변경 보장

1. 서버 코드(`backend/app/`)는 `note_parser.py`의 `NATIONWIDE_AREAS`에 비활성 새 도시 항목을 더하는 것 말고 바꾸지 않는다(오사카 사전·프롬프트 동일성 시험 `test_osaka_prompts_and_schemas_are_byte_identical` 등 유지). 이 항목은 `recommend.py` `_AREA_WORDS`(같은 가게 묶기 `brand_key`)에도 들어가므로, 오사카 fixture 장소의 `brand_key`가 새 이름을 빼고 계산한 값과 같은지 시험한다(계획 작업 9).
2. `city` 행 `osaka`는 그대로(0011은 `INSERT … ON CONFLICT DO NOTHING`, UPDATE 없음 — 시험).
3. 오사카 권역 새 핀은 `place`를 만들거나 고치지 않는다(14.4, 시험).
4. 오사카(서비스 중인 도시) 기존 장소의 `city`·`active`·`theme`·`is_community_pick`·`lesser_known`·`geom`·이름·임베딩은 이번 작업이 바꾸지 않는다. `unit_code`만 더한다. (안 켠 도시의 기존 장소는 14.2 4번의 커뮤니티 픽 표시로 바뀔 수 있다 — 서비스 영향 없음.)
5. **지문 검사:** `scripts/osaka_fingerprint.py`(읽기 전용)가 `city='osaka'` 장소 전부(활성·비활성)의 (id, active, theme, is_community_pick, lesser_known, in_wikivoyage, google_place_id, geom, coord_source, origin, merged_into, name_ja, name_en, name_ko, area, price_band, stay_min, closed_days, enrich_basis, 임베딩 값·모델 해시)와 그 장소의 `place_text`(place_id, source, lang, body 해시) md5·행 수, `city` 행 `osaka`, 그리고 따로 그 장소들의 `place_geo_cache`(google_place_id, lat, lng — `fetched_at` 제외) md5를 출력. 캐시 값은 매일 작업이 재조회·만료로 바꿀 수 있어 따로 낸다. DB 쓰기 단계마다 앞뒤 값이 같아야 한다. 다르면 멈추고, 그사이 매일 작업(D-068 폐업 처리)이 바꾼 것인지 `place_check`·`updated_at`으로 가린다.
6. `match_places`·`enrich_places`·`embed_texts`는 `--city osaka`로 돌리지 않는다.

## 17. 이동 범위 연결(켜기 때 적용할 설계)

| 이동 범위(`RANGES`) | 지금(오사카) | 켜기 뒤 [제안] |
|---|---|---|
| near(한 동네 위주) | 출발점 둘레 1.5~2 km | 같음 — 단, 후보를 그 권역 `core` 단위 장소로 한정 |
| city(시내 곳곳, 기본) | 출발점 둘레 3~6 km(`RADIUS_M`) | 같음 — `core` 단위 장소로 한정 |
| far(멀어도 괜찮아요) | 도시 전체(`city='osaka'`) | `core` + 링 `a` 단위(겹침 행 포함), 근교는 하루 1곳(D-072 ③) |
| 링 `b` | — | 그 단위를 기준 도시로 고를 때만(D-072 ③·D-073) |

- 계약 `REGIONS`의 `kansai`↔권역 `osaka`, `kanto`↔`tokyo` 대응과 새 권역의 계약 코드는 켜기 때 정한다.
- 켜기 때 할 일은 20절.

## 18. 되돌리기

| 단계 | 되돌리는 법 |
|---|---|
| 순서 | 0011 → 0010(뒤 번호 먼저). `region.hub_city`가 `city`를 가리키므로 city 행보다 region 행을 먼저 지운다 |
| 0011 | `DELETE FROM region_unit; DELETE FROM region;` 뒤, 그 도시 장소·역이 없을 때만 `DELETE FROM city WHERE code IN (…)`(머리말 주석에 목록) → `DELETE FROM schema_migrations WHERE version = 11` |
| 0010 | 머리말 주석의 DROP 문(장소·핀의 `unit_code` 열 먼저) → `DELETE FROM schema_migrations WHERE version = 10` |
| `load_regions` | `UPDATE mymaps_row SET unit_code = NULL; UPDATE place SET unit_code = NULL;` 뒤 `DELETE FROM region_unit; DELETE FROM region; DELETE FROM jp_unit;`(두 `unit_code` 열이 `jp_unit`을 가리켜 먼저 비워야 지워짐. 다시 적재·채우기 가능 — 핀 `unit_code`는 KML 재적재로 다시 채움, 2027-01-09까지) |
| 핀 적재 | 새 행만: `DELETE FROM mymaps_row WHERE map_id = '<id>' AND retrieved_at = '<이번 KML 시각>' AND match_status = 'pending'` — 오사카 48행은 옛 `retrieved_at`이라 남음 |
| 갤러리 장소 | `place`는 지우지 않는다(D-040 병합 규칙). 이번에 만든 장소는 `origin='mymaps' AND city <> 'osaka'`이고 비활성 도시라 서비스 영향 없음. 필요하면 `active=false` |
| 구글 호출 | 되돌릴 수 없음(무료 구간 안, 가드) |
| 전체(최후 수단) | 승인 A 직전 `db-backup` 덤프로 복구(`docs/운영_명령.md` "정기 DB 백업" 복구 절차). **주의:** 백업은 `mymaps_row`·`place_geo_cache`·`rec_log`·`rate_limit`·`feedback`을 구조만 담는다(`backup.py` `EXCLUDED_DATA`) → 복구하면 이 표들이 비어 핀 행(오사카 48행 포함)·구글 캐시가 사라진다. 핀은 KML 사본이 있는 동안(2027-01-09까지)만 다시 적재할 수 있고, 캐시는 매일 작업·재검색으로 다시 받는다. 그래서 위 줄들의 부분 되돌리기를 먼저 쓴다 |

## 19. 위험·확인 못 한 것

- 이동시간 모델은 보고서의 [추정] 분으로 보정해 근사다. 90분 경계·섬만 시간표로 확인하고, 45분 경계(A/B)는 모델 값이다.
- N03 2026 압축 파일 안 형식(shp·GeoJSON 포함 여부)은 받아 봐야 안다(페이지에는 GML 압축만 표시). 없으면 현별 압축이나 2025년판을 쓴다(계획 1번 작업).
- 작은 거점 권역이 많이 생긴다(11.8). 서비스 노출은 켜기 때 민규가 정한다.
- 핀 좌표 기한(2027-01-10)을 넘기면 갤러리 검색이 핀 근처 힌트를 잃어 대부분 수동 확인으로 간다.
- GetPlace 일일 쿼터(150 [제안])가 콘솔에 실제로 걸렸는지는 확인 못 했다 — Place Details 수동 반영을 하루 50건 이하(`--details-limit`)로 나눈다.
- 역 없는 단위는 전부 버스식으로 잰다. 실제로는 가까운 역까지 열차 + 버스인 경우가 많아 분을 실제보다 길게 잴 수 있다(→ 새 거점이 실제보다 많이 생김). 75~105분 경계 확인(10.3)이 역 없는 단위에도 똑같이 걸려 핀 있는 단위는 시간표로 바로잡힌다.
- N02·S12 역은 선 데이터라 받은 뒤 도형 종류(LineString)를 확인한다(점이면 그대로 씀).
- KML 문서 이름이 "관동 이외 갤러리"인데 간토 레이어가 428개 있다. 같은 지도(map id 같음)로 보고 그대로 넣는다.

## 20. 후속 작업(이번 범위 밖)

1. 켜기(민규 결정 필요): 권역·링을 추천 코드에 연결(17절), 오사카 권역 `live_city` 핀 반영(`resolve_google_ids.py`에 서비스 중 도시 반영을 허용하는 옵션 추가 → `decision=accept` → `apply_manual` → `--city osaka` 짝짓기·보강·임베딩), 기존 장소 `city`와 주 권역이 다른 장소 정리, 계약 `REGIONS` 갱신, `/attributions`에 국토수치정보·e-Stat 출처.
2. 장소 세부 태그(자연·온천·역사·도시) 분류 — 가정 5.
3. 권역 성격 자동 계산 — 권역 안 장소 분류 비율, 온천은 OSM 등 오픈 데이터로 권역 단위 집계(가정 5).
4. 새 거점 도시의 위키보이지·Overture·역 적재(D-085 방식).
5. 45분 경계(A/B) 시간표 확인, 핀 없는 단위의 남은 90분 경계 확인.
6. 매일 작업 구글 위치 재조회 상한(`JOB_REFRESH_LIMIT`) 변경 — D-085는 "전국 구글 매칭 전에 안 켠 도시 캐시 장소 수로 이 상한을 다시 계산한다"고 정했다. 계산은 이번 계획(승인 A 전, 계획 작업 13)에서 하고 승인 A에 숫자로 보인다: 갤러리 캐시 장소가 약 1,750곳 늘면 하루 필요량이 상한을 넘을 수 있고, 넘는 몫은 안 켠 도시 캐시가 30일 뒤 지워지는 것으로 끝난다(서비스 중인 도시가 먼저라 오사카 영향 없음, 켜기 때 다시 받음). 상한 값 자체를 바꾸는 코드 변경은 이번 범위 밖(오케스트레이터·D-086 작업과 함께 정함).

## 21. 결정 대기

1. **단위 크기(요청과 다름):** 시·군(郡으로 묶음, 약 1,160단위) 대신 시 + 정·촌 각각(약 1,710단위)으로 한다. 지금 정해야 하는 이유: 단위 표·권역 배정의 바탕이라 실행 첫 단계에서 고정된다. 선택지: (가) 시 + 정·촌 — 郡이 먼 곳을 묶는 문제 없음, 보고서 대조는 `gun_ja` 열로 / (나) 시·군 — 보고서와 같은 단위, 거점이 정인 하코네·구사쓰·가와구치코와 郡 안 먼 정이 한 단위가 됨. (가)를 추천합니다. 이유: 같은 郡 안에서도 90분 판정이 갈리는 곳이 많고, 나중에 郡으로 묶는 것은 열 하나로 되지만 반대는 다시 계산해야 한다.
2. **가정 5(오케스트레이터 보유):** 장소 세부 태그·권역 성격 계산을 다음 작업으로 미룬 것. 민규가 답하면 20절 2·3번 순서를 바꾼다.
3. **오사카 권역 새 핀(요청과 다른 점 2):** 고베·나라 등 주 권역이 오사카인 곳의 새 핀(약 70~130곳 [추정])은 지금 장소로 만들지 않고 구글 후보 place_id만 받아 둔다. 지금 정해야 하는 이유: 갤러리 검색(작업 15) 때 이 핀을 어떻게 처리할지가 코드(작업 12)에 들어간다. 선택지: (가) 후보만 받아 두고 켜기 때 장소로 — 오사카 결과 무변경, 그동안 이 핀들은 추천에 안 나옴 / (나) 지금 장소로 만듦 — 핀은 바로 쓰이지만 오사카 "멀어도 괜찮아요" 결과가 바뀜(민규 결정 4와 충돌). (가)를 추천합니다. 이유: 결정 4를 지키면서 place_id는 남아 켜기 때 구글 검색 없이 만들 수 있다.
4. **씨앗 묶음 범위 계산(요청과 다른 점 3):** 묶음 49개의 범위를 보고서 목록 대신 같은 모델 + 시간표로 다시 계산한다. 지금 정해야 하는 이유: 권역 생성(작업 7)의 입력 규칙이다. 선택지: (가) 모델 + 시간표로 다시 계산 — 모든 권역이 같은 잣대, 보고서와 다른 곳은 시간표로 확인 / (나) 보고서 목록을 씨앗 범위로 고정 — 보고서와 같음, 단 보고서의 [추정] 분과 새 권역의 모델 분이 섞여 겹침 판정이 들쭉날쭉. (가)를 추천합니다. 이유: 보고서와 모델이 다른 쌍은 어차피 시간표 확인 대상이라, 확인된 값으로 정해진다.
