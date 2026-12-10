# 일본 전국 권역 + 일관갤 핀 전량 적재 — 실행 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> 실행 방식 [제안]: 구현 세션 하나가 superpowers:executing-plans로 순서대로 하고, 각 작업의 "병렬" 표시가 있는 곳만 하위 에이전트(Agent 도구, `run_in_background:false`, 한 번에 최대 3개)를 쓴다. 이유: 작업들이 앞 작업의 파일(CSV·함수 이름)에 기대어 순서가 중요하고, 병렬 이득은 조사·CSV 채우기에서만 크다.

**Goal:** 일본 전국을 시·정·촌 단위로 빈틈없는 권역(시내/A/B 링)으로 나누고 도시 규모를 분류한 뒤, 일관갤 핀 1,915개를 단위·권역과 함께 적재한다. 새 권역·도시는 비활성이고, 오사카 권역(주 권역이 오사카)의 새 핀은 시내·근교 A 장소를 보강 뒤 오사카 서비스에 넣는다(민규 2026-12-11: 오사카 결과가 바뀌어도 됨, 기존 오사카 장소는 지문으로 보호 — 설계 14.4·16절).

**Architecture:** 공개 데이터(N03 행정경계·N02/S12 역·국세조사 인구·Wikidata)로 `seed/jp_units.csv`를 만들고, 거리 기반 시간 모델 + 시간표 확인으로 권역 CSV를 만든 뒤(DB 없음), 마이그레이션 0010(표)·0011(새 거점 city 행)과 적재 스크립트로 DB에 넣는다. 핀은 전국 KML을 단위로 배정해 `mymaps_row`에 넣고, 기존 갤러리 흐름(`resolve_google_ids` → `match_places` → `enrich_places` → `embed_texts`)을 전국용으로 넓혀 모든 핀을 `place`로 만든다(오사카 권역 근교 B 장소는 비활성).

**Tech Stack:** Python 3.11 스크립트(`backend/scripts/`), psycopg 3, PostGIS(Supabase), shapely 2 + pyshp(새 개발 의존성), pytest.

**Spec:** `docs/superpowers/specs/2026-12-11-japan-nationwide-regions-design.md`(아래 "설계 n절" = 이 문서의 절). 실행 세션은 설계 문서와 이 계획을 함께 읽는다.

## Global Constraints

- 모든 보고·문서는 한국어. 프로젝트 `CLAUDE.md`·`docs/프로젝트_규칙.md`를 먼저 읽는다.
- **실행 주체**(`docs/오케스트레이션-역할.md` 3·8절, `docs/프로젝트_규칙.md`: 구현은 워크트리 하위 세션, `.env`가 필요한 구글·DB 실행은 메인 폴더 오케스트레이터):
  - **오케스트레이터(메인 폴더 `C:\Users\lmg31\Desktop\ai여행루트`, main):** 작업 0, 13, 14, 15, 16의 DB·Voyage 실행, 17의 DB 재적재·승인 B·전체 pytest·병합, INDEX·진행판.
  - **구현 세션(워크트리 브랜치, `.env` 없음):** 작업 1~12, 16 Step 3(보강 CSV 채우기), 17 Step 1의 조사·CSV·재계산, Step 2 문서, Step 4 마무리. 자기 브랜치에 커밋하고, main 병합은 오케스트레이터. DB·구글·Voyage·gcloud·push·main 병합·전체 테스트는 하지 않는다. 시작 때 `git log -1 main`과 HEAD가 다르면 `git merge --ff-only main`. 워크트리에는 `.venv`가 없으니 `docs/운영_명령.md` "로컬 실행·테스트"대로 만든다.
  - 작업 12까지 끝나면 구현 세션은 보고하고 멈춘다 → 오케스트레이터가 병합·작업 13~. 작업 16 Step 3·17은 오케스트레이터가 새 brief로 다시 맡긴다.
- **`DATA`** = 메인 폴더의 `C:\Users\lmg31\Desktop\ai여행루트\data`(git 제외). 이 계획의 `data/…`·`data\…`는 모두 이 절대 경로다 — 워크트리·`backend` 어디서 실행해도 이 경로를 인자로 넘긴다(워크트리 안 `data/`나 `backend\data\`가 아님).
- **진행 기록:** 작업(Task)마다 끝에 `docs/ops/전국권역_진행기록.md` 끝에 덧붙인다 — 날짜, 작업 번호, 한 일, 결과, 확인 명령 출력 요약(숫자), 커밋 해시, 문제. 이 파일은 덧붙이기만 한다.
- 실제 구글·Voyage 호출, DB 쓰기, 마이그레이션 적용, 클라우드 작업은 **승인 A(작업 13) 뒤에만**. 그 전 작업은 모두 DB·구글 없이 한다(`--dry-run`·`--offline`·시험).
- 구글: 영구 저장은 place_id만, 좌표 30일 캐시, displayName은 판정에만(D-025·D-038). 시간표 확인 출처로 구글 지도를 쓰지 않는다.
- **핀 좌표 기한:** `mymaps_row` 핀 좌표는 2027-01-10 06:36 KST에 NULL이 된다. 갤러리 구글 검색(작업 15)은 2027-01-09까지 끝낸다. 2026-12-28까지 작업 15를 시작하지 못하면 멈추고 오케스트레이터·민규에게 보고한다. KML 사본(`data/`)은 2027-01-09까지 지운다.
- Text Search Pro: 하루 `--limit` 590(쿼터 600), 월 가드 4,800(`resolve_google_ids.py` 그대로). Place Details Essentials(수동 반영)는 `--details-limit`(작업 12, 기본 50)로 하루 50건 이하. 갤러리와 D-086(`--phase others`)은 동시에 돌리지 않는다(사용량 CSV를 통째로 다시 씀, 설계 15.2).
- 하위 에이전트는 한 번에 최대 3개(`docs/claude-code-기능활용.md` 원칙 1). 나눌 묶음이 더 많으면 3개씩 차례로.
- 실행 세션이 오케스트레이터가 만든 하위 세션이면 `설계/00_INDEX.md`·진행판은 쓰지 않고 보고에 적는다(오케스트레이터가 옮김). 진행 기록·pitfalls 덧붙이기는 직접.
- 마이그레이션 번호: 이 계획의 0010·0011은 "다음 두 번호"를 뜻한다. 작업 9 Step 0에서 만들기 직전에 최신 번호를 다시 보고 정한다(설계 8.2).
- 오사카 장소 보호(설계 16절, 민규 2026-12-11로 "오사카 무변경"을 바꿈): 작업 14 앞에 `osaka_fingerprint.py --save`로 기준 파일을 만들고, DB 쓰기 단계마다 앞에서 `--save`, 뒤에서 `--compare <앞 파일> --base <기준 파일>`. 작업 전부터 있던 오사카 장소는 허용 변경(새 핀과 같은 구글 장소라 커뮤니티 픽이 된 장소의 정해진 열) 말고 같아야 하고, 다르면(종료 코드 1) 멈춘다. `--city osaka`로 `match_places`·`enrich_places`·`embed_texts`를 돌리는 것은 작업 16에서만이고(Step 2 짝짓기, Step 4 보강·임베딩), 그 오사카 보강 실행이 새 장소를 서비스에 넣는 **켜기**다(전후 비교 포함).
- 적용된 마이그레이션(0001~0009)은 고치지 않는다. 새 번호 0010·0011.
- `설계/결정기록.md`는 Edit 도구로 고치지 않는다(바이트·`open(..., newline="")`로, 바로 `git diff --stat` 줄 수 확인).
- 테스트 전·커밋 전 `테스트범위` 스킬을 부른다. 작업 중에는 관련 시험만, 전체 pytest는 오케스트레이터가 병합 직전에 한 번(작업 17 Step 3). 구현 세션 끝에 `마무리` 스킬(전체 테스트 제외).
- 커밋: 구현 세션은 자기 워크트리 브랜치에, 오케스트레이터는 main에. 이번 작업 파일만 스테이징(`git add <파일>`), `mock.log` 등 남의 변경은 건드리지 않는다. 코드·설정만 바꾼 커밋은 메시지에 `문서 영향 없음: <이유>`를 넣거나 관련 문서를 같은 커밋에 고친다. push는 민규가 요청할 때만.
- 명령은 `backend`에서 PowerShell 기준: `.venv\Scripts\python -X utf8 scripts\<이름>.py`. 시험은 `.venv\Scripts\python -m pytest tests\<파일> -q`(권한 오류면 `--basetemp <임시 폴더>`).
- 원본 자료는 `DATA\jp_open\`(git 제외)에만. 받은 자료는 `python -I`로 읽는 스크립트만 쓰고, 받은 폴더 안에서 실행하지 않는다. 받기는 작업 0 시작 확인에서 민규가 승인한 뒤에만(위임 중에도 다운로드는 묻는 항목, 오케스트레이션 역할 10절).

## Review Focus

1. **바다·부두 위 핀:** 핀이 어느 행정경계 다각형에도 안 든다 → 1 km 안 가장 가까운 단위, 그 밖은 덮어쓰기 CSV, 없으면 목록을 보이고 실패(조용히 빠지면 안 됨). 시험: 작업 2 `test_unit_at_inside_snap_and_far`, 작업 3 `test_unassigned_pin_fails_with_list`.
2. **같은 레이어·같은 이름인데 다른 곳(184 m 쌍):** 기본키 때문에 뒤 핀이 빠진다 → 100 m 넘으면 경고로 보인다. 시험: 작업 3 `test_same_name_far_apart_is_warned`.
3. **어디에도 연결 안 된 섬:** 시간 ∞ → 무한 반복·누락 없이 자기 섬 권역이 된다. 시험: 작업 5 `test_island_without_link_becomes_island_region`.
4. **오사카 권역 핀이 준비 전에 서비스에 나오면 안 됨:** 시내·근교 A 새 장소는 theme 없이 만들어 보강 전까지 추천 질의에 안 나오고(이 관문을 시험으로 지킴), 근교 B 새 장소는 `active=false`. 작업 전부터 있던 오사카 장소는 허용 변경 말고 그대로. 시험: 작업 12 `test_live_city_core_a_place_is_active_without_theme`, `test_live_city_ring_b_place_is_inactive`, `test_places_sql_hides_unenriched_places`, 작업 10 `test_compare_flags_unexpected_changes`.
5. **정령시 구·도쿄 23구·소속 미정지·북방영토:** 한 단위로 합치거나 뺀다(중복 단위·빈 코드 단위가 생기면 안 됨). 시험: 작업 2 `test_unit_code_rules`, `test_merge_units_joins_wards_and_23ku`.

---

## 파일 지도

| 파일 | 할 일 | 작업 |
|---|---|---|
| `backend/requirements-dev.txt` | `shapely>=2.0,<3`, `pyshp>=2.3,<3` 추가 | 1 |
| `backend/seed/jp_city_class.csv` | 총무성 지정도시·중핵시·시행시특례시(손으로, 출처 URL) | 1 |
| `backend/scripts/jp_geo.py` | N03 읽기·단위 합치기·점→단위·땅덩이 | 2 |
| `backend/scripts/build_jp_units.py` | `seed/jp_units.csv` 만들기 | 2 |
| `backend/scripts/import_mymaps_kml.py` | 전국 + 단위 배정으로 바꿈, 단위별 핀 수 출력 | 3 |
| `backend/scripts/parse_region_notes.py` | 보고서 노트 시·군 판정 → `seed/jp_report_judgments.csv` | 4 |
| `backend/scripts/region_model.py` | 시간 모델·보정·권역 생성(순수 함수) | 5 |
| `backend/seed/jp_links.csv` | 땅덩이 연결(조사) | 6 |
| `backend/scripts/build_regions.py` | 권역 CSV·확인 목록·검토 지도 | 7 |
| `backend/seed/jp_time_checks.csv` | 시간표 확인 결과(조사) | 7·8 |
| `backend/seed/jp_hub_names.csv`, `backend/scripts/gen_hub_cities.py` | 새 거점 이름, cities.json·0011 생성 | 9 |
| `backend/migrations/0011_jp_region_hub_cities.sql` | 새 거점 city 행(생성기 출력, 0010과 같은 커밋) | 9 |
| `backend/app/note_parser.py` | `NATIONWIDE_AREAS`에 새 거점 출발 지점 이름 | 9 |
| `backend/migrations/0010_jp_regions.sql` | 표 3개 + unit_code 열(0011과 같은 커밋) | 9 |
| `backend/scripts/load_regions.py` | DB 적재·장소 unit_code 채우기 | 10 |
| `backend/scripts/osaka_fingerprint.py` | 오사카 지문(읽기 전용, 장소별 저장·비교) | 10 |
| `backend/seed/mymaps_names.csv` | 전국 이름표(새 핀 1,859행 추가) | 11 |
| `backend/scripts/resolve_google_ids.py` | 전국 갤러리·오사카 권역 근교 B 비활성 | 12 |
| `backend/seed/<도시>_enrich_places.csv` | 도시별 보강(오사카는 접두어 없는 `seed/enrich_places.csv`) | 16 |
| `backend/tests/test_jp_regions.py` | 2·4·5·7·9·10 시험 | 2~10 |
| `backend/tests/test_ingest.py`, `test_s2b_resolve.py`, `test_multicity.py`, `test_backup.py` | 바뀐 동작 시험 | 3·9·10·12 |
| `docs/운영_명령.md`, `설계/단계/4_설계.md`, `설계/00_INDEX.md`, `docs/ops/전국권역_진행기록.md` | 문서 | 각 작업·17 |

공통 인터페이스(여러 작업이 씀):

```python
# scripts/jp_geo.py
LANDMASS_ANCHORS = {"honshu": (35.6812, 139.7671), "hokkaido": (43.0686, 141.3508),
                    "kyushu": (33.5897, 130.4207), "shikoku": (34.3503, 134.0467), "okinawa": (26.2124, 127.6792)}
NORTHERN_TERRITORIES = {"01695", "01696", "01697", "01698", "01699", "01700"}
@dataclass(frozen=True)
class N03Row: code: str | None; pref_code: int; gun_ja: str | None; city_ja: str; ward_ja: str | None; geom: BaseGeometry
@dataclass(frozen=True)
class UnitShape: code: str; pref_code: int; name_ja: str; gun_ja: str | None; geom: BaseGeometry
def station_points(path: Path) -> list[tuple[str, Point, BaseGeometry]]: ...   # N02/S12 역: (역 이름, 선의 대표점, 선)
def has_station(unit_geom: BaseGeometry, stations: STRtree) -> bool: ...        # 역 선이 다각형과 닿으면 True
def unit_code_for(code: str | None, pref_code: int, city_ja: str, ward_ja: str | None,
                  designated: dict[tuple[int, str], str]) -> str | None: ...
def iter_n03(path: Path) -> Iterator[N03Row]: ...            # 폴더·zip 안 .shp(pyshp)
def merge_units(rows: Iterable[N03Row], designated: dict[tuple[int, str], str]) -> dict[str, UnitShape]: ...
class UnitIndex:
    def __init__(self, shapes: dict[str, BaseGeometry]): ...
    def unit_at(self, lat: float, lng: float, snap_m: float = 1000) -> str | None: ...
def landmasses(shapes: dict[str, BaseGeometry], rep: dict[str, tuple[float, float]], tol_m: float = 100,
               anchors: dict[str, tuple[float, float]] = LANDMASS_ANCHORS) -> dict[str, str]: ...
def size_band(kind: str, population: int | None) -> str: ...
def load_units_csv(path: Path) -> dict[str, dict]: ...       # jp_units.csv 한 행 = dict(열 이름 그대로)
```

`seed/jp_units.csv` 열(이 순서): `code,pref_code,name_ja,name_en,gun_ja,kind,population,size_band,rep_lat,rep_lng,rep_source,has_station,landmass`.

---

### Task 0: 시작 확인·원본 복사(실행 주체: 오케스트레이터, 메인 폴더)

**Files:** Modify: `.gitattributes`(한 줄), `docs/ops/전국권역_진행기록.md`(덧붙이기) · Copy: KML → `DATA`

- [ ] **Step 0: 시작 확인(민규에게 한 번에, 채팅에 직접)** — 설계 21절 결정 대기 1(단위 크기)·3(오사카 권역 새 핀)·4(씨앗 묶음 범위)는 민규가 2026-12-11에 답했다: 1 (가) 시 + 정·촌 각각, 3 (나) 지금 장소로 만듦·오사카 결과가 바뀌어도 됨, 4 (가) 같은 시간 모델 + 시간표로 다시 계산(진행 기록 "민규 답 반영" 덩이, 이 계획·설계에 반영됨). 남은 것만 묻는다: ① 가정 5(장소 세부 태그·권역 성격 자동 계산은 다음 작업) 확인 ② 공개 자료 받기 승인(국토수치정보 N03 약 766MB·N02·S12, e-Stat 인구표, Wikidata·위키보이지 API 조회 — 모두 무료·키 없음, `DATA\jp_open\`에만, git 제외). ②의 답 없이 작업 1 Step 2~5(받기)를 시작하지 않는다. ①은 이번 작업의 입력이 아니라(설계 20절 2·3번 순서만 바꿈) 답이 늦어도 진행한다. 결정 대기 5(오사카 권역 근교 B를 지금 켤지)는 승인 A(작업 13)에서 묻는다. 답을 진행 기록에.
- [ ] **Step 1:** `git status --short`, `git log --oneline -5`로 main 상태 확인(남의 변경은 그대로 둔다). 설계 문서·이 계획·`설계/00_INDEX.md` "현재 상태"·`docs/ops/오케스트레이션_진행판.md` '작업 순서'를 읽는다. `.gitattributes`에 `docs/ops/전국권역_진행기록.md merge=union` 한 줄을 더한다(구현 세션 브랜치와 main이 같은 기록 끝에 덧붙여도 병합 충돌이 안 나게 — pitfalls 파일과 같은 방식, 덧붙이기 전용이라 안전).
- [ ] **Step 2:** KML 사본(수정 시각 유지): bash `cp -p "C:/Users/lmg31/.t3/userdata/attachments/d349f765-1c11-4710-a1f1-86a8cf83bf43-bb61cd9d-9fbc-4443-8457-baae67efe658-kml.kml" "C:/Users/lmg31/Desktop/ai여행루트/data/mymaps_jp_2026-12-11.kml"`. 첨부 파일이 없으면 멈추고 보고(민규에게 KML 다시 받기).
- [ ] **Step 3:** 확인: `python -I -c "import os,datetime;print(datetime.datetime.fromtimestamp(os.path.getmtime(r'C:\Users\lmg31\Desktop\ai여행루트\data\mymaps_jp_2026-12-11.kml')))"` → `2026-12-11 06:36`대. 다르면 `retrieved_at`이 늦춰져 기한이 바뀌므로 `(Get-Item C:\Users\lmg31\Desktop\ai여행루트\data\mymaps_jp_2026-12-11.kml).LastWriteTime = '2026-12-11 06:36:00'`로 맞춘다.
- [ ] **Step 4:** 구글 사용량 현황: `backend/seed/google_pro_usage.csv`의 이번 달(태평양 시간) 합계와 D-086(`--phase others`) 진행 상황(진행판)을 진행 기록에 적는다. 12월 갤러리 몫 = 4,800 − 그 합계 − 300. 진행판에 "갤러리 먼저·D-086과 동시 실행 금지"(설계 15.2) 줄이 없으면: 이 세션이 오케스트레이터면 직접 적고, 하위 세션이면 보고로 요청한다.
- [ ] **Step 5:** 진행 기록에 "실행 시작" 줄 → 커밋 `git add .gitattributes docs/ops/전국권역_진행기록.md; git commit -m "전국권역 실행 시작: 결정 답·KML 사본·사용량 현황, 진행 기록 union 병합"` → 구현 세션을 워크트리로 시작(brief: 읽을 것 = 설계 문서·이 계획·Step 0 답, 범위 = 작업 1~12와 그 파일, 금지 = 위 "실행 주체", 성공 기준 = 각 작업 확인 명령).

### Task 1: 공개 자료 받기·도시 구분표·의존성

**Files:** Modify: `backend/requirements-dev.txt` · Create: `backend/seed/jp_city_class.csv` · 받은 자료: `data/jp_open/`

- [ ] **Step 1: 의존성** — `requirements-dev.txt`에 `shapely>=2.0,<3  # 전국 권역: 행정경계 점→단위(스크립트 전용)`, `pyshp>=2.3,<3  # N03·N02·S12 shapefile 읽기` 두 줄 → `.venv\Scripts\python -m pip install -r requirements-dev.txt` → `.venv\Scripts\python -c "import shapely, shapefile; print(shapely.__version__, shapefile.__version__)"` 출력이 2.x·2.x. (PyPI 공식 패키지, 이름·버전·용도를 보고에 한 줄.)
- [ ] **Step 2: N03** — https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html 에서 전국 `N03-20260101_GML.zip`(약 766MB)을 `data/jp_open/`에 받는다. 페이지의 使用許諾条件이 CC_BY_4.0인지 본다. 압축을 풀어 `.shp`·`.dbf`가 있는지 본다. **없으면** 현별 압축 47개(`N03-20260101_<현코드>_GML.zip`)를 받아 `.shp`를 찾고, 그래도 없으면 2025년판(KsjTmplt-N03-2025.html)으로 같은 확인. 쓴 판·파일을 진행 기록에.
- [ ] **Step 3: N02·S12** — N02 2024년판(KsjTmplt-N02-2024.html, 역 shapefile `*_Station.shp`), S12 최신 CC BY 4.0판(2022년판 이후, KsjTmplt-S12-2022.html 또는 더 새 판) → `data/jp_open/N02/`, `data/jp_open/S12/`. 각 페이지 이용 조건 확인. 역 도형 종류를 확인해 진행 기록에(`shapefile.Reader(p).shapeTypeName` → 기대 `POLYLINE`, 설계 7절: 선의 대표점을 역 점으로).
- [ ] **Step 4: 인구** — e-Stat에서 "令和2年国勢調査 人口等基本集計" 중 시구정촌별 총인구 표(CSV)를 받아 `data/jp_open/census2020_pop.csv`(받은 표 ID·URL을 진행 기록에). 확인: 행 ≥ 1,741, 5자리 코드 열과 총인구 열이 있음.
- [ ] **Step 5: Wikidata** — SPARQL(키 없음, User-Agent는 일반 이름)로 P429(지방공공단체 코드)가 6자리인 항목 전부(종류 P31로 거르지 않음 — 정령시·중핵시가 다른 종류로만 달려 빠지는 것을 막음) 중 폐지(P576) 없는 것의 `?code ?ja ?en ?coord(P625)`를 받아 `DATA\jp_open\wikidata_muni.csv`. 예시 쿼리:
  `SELECT ?code ?ja ?en ?coord WHERE { ?i wdt:P429 ?code. FILTER(STRLEN(?code) = 6) OPTIONAL{?i wdt:P625 ?coord} OPTIONAL{?i rdfs:label ?ja FILTER(lang(?ja)="ja")} OPTIONAL{?i rdfs:label ?en FILTER(lang(?en)="en")} FILTER NOT EXISTS{?i wdt:P576 ?e} }` → 행 약 1,900(정령시 구 포함 — 구 코드는 단위와 안 맞아 쓰이지 않음). 같은 코드가 여러 행이면 좌표 있는 첫 행. 확인: 작업 2에서 단위 코드 앞 5자리와 맞춰 `wikidata_missing` ≤ 20.
- [ ] **Step 6: 도시 구분표** — 총무성 https://www.soumu.go.jp/cyukaku/ 와 지정도시 목록(총무성 "地方公共団体の区分" 페이지)에서 `backend/seed/jp_city_class.csv`(열 `code,pref_code,name_ja,kind,source_url,checked_on`, kind ∈ designated·core·special)를 손으로 만든다. 확인: designated 20행, core·special은 페이지의 현재 수와 같음(설계 시점 페이지 기준 중핵시 62·시행시특례시 23, 바뀌었으면 페이지 값).
- [ ] **Step 7:** 진행 기록에 자료 출처 표(자료·판·URL·이용 조건·받은 날) → 커밋 `requirements-dev.txt`, `seed/jp_city_class.csv`, 진행 기록(메시지에 "문서 영향 없음: 개발 의존성·시드만, 명령 문서는 작업 17").

### Task 2: 단위 표 `jp_units.csv`

**Files:** Create: `backend/scripts/jp_geo.py`, `backend/scripts/build_jp_units.py`, `backend/tests/test_jp_regions.py`, `backend/seed/jp_units.csv`(출력)

**Interfaces:** Produces 위 "공통 인터페이스" 전부 + `build_jp_units.main(argv)`.

- [ ] **Step 1: 실패하는 시험** (`tests/test_jp_regions.py`, shapely 사각형으로 작은 세계를 만듦)

```python
def test_unit_code_rules():
    d = {(27, "大阪市"): "27100"}
    assert jp_geo.unit_code_for("27102", 27, "大阪市", "北区", d) == "27100"   # 정령시 구 → 시
    assert jp_geo.unit_code_for("13101", 13, "千代田区", None, d) == "13100"   # 23구 → 하나
    assert jp_geo.unit_code_for(None, 1, "", None, d) is None                  # 소속 미정지
    assert jp_geo.unit_code_for("01695", 1, "色丹村", None, d) is None         # 북방영토
    assert jp_geo.unit_code_for("27207", 27, "高槻市", None, d) == "27207"

def test_merge_units_joins_wards_and_23ku(): ...   # 구 두 개 → 단위 하나, 면적 = 합, name_ja = "大阪市"
def test_unit_at_inside_snap_and_far(): ...        # 안 → 코드, 경계 밖 500 m → 코드(snap 1000), 5 km 밖 → None
def test_landmasses_islands_and_tolerance(): ...   # 50 m 틈 두 사각형 = 같은 덩이 "honshu"(앵커), 5 km 떨어진 섬 = "L<가장 작은 코드>"
def test_size_band():
    assert [jp_geo.size_band(k, p) for k, p in [("designated", 700_000), ("special_wards", 9_000_000),
            ("core", 150_000), ("city", 250_000), ("city", 60_000), ("city", 30_000), ("town", 20_000),
            ("city", None)]] == ["metro", "metro", "large", "large", "mid", "small", "town", "small"]
def test_has_station_with_line_stations(): ...   # 역 = LineString: 단위 안 → True, 두 단위 경계에 걸침 → 둘 다 True, 5 km 밖 → False
```

- [ ] **Step 2:** `.venv\Scripts\python -m pytest tests\test_jp_regions.py -q` → FAIL(모듈 없음).
- [ ] **Step 3: `jp_geo.py` 구현** — `iter_n03`는 pyshp로 `N03_001`(현 이름)·`N03_003`(郡)·`N03_004`(시구정촌)·`N03_005`(정령시 구)·`N03_007`(코드)을 읽고, 이 필드가 없으면 필드 목록을 넣어 `SystemExit`. 현 코드는 코드 앞 2자리(코드가 없으면 현 이름 → JIS 순서 표). `UnitIndex`는 `shapely.STRtree`, 미터↔도는 위도별 근사(경도 1도 = 111,320·cos(lat) m). `landmasses`는 다각형 조각(explode)을 `tol_m`만큼 버퍼해 닿는 조각을 union-find로 묶고, 단위는 대표점이 든 조각(없으면 가장 큰 조각)의 덩이. 앵커 점이 든 덩이에 앵커 이름.
- [ ] **Step 4: `build_jp_units.py` 구현** — CLI `--n03 <shp 경로나 폴더>... --class seed\jp_city_class.csv --pop data\jp_open\census2020_pop.csv --wikidata data\jp_open\wikidata_muni.csv --n02 <Station.shp> --out seed\jp_units.csv`. 규칙은 설계 9절(kind는 jp_city_class 우선, 23구 `special_wards`, 끝 글자 町·村, 그 밖 `city`; 대표점은 Wikidata 코드 앞 5자리, 다각형 밖이거나 없으면 `representative_point`, `rep_source` = `wikidata|polygon`). 인구 코드가 안 맞는 단위는 목록 출력 후 종료 코드 1(옛 코드 대응은 `seed/jp_unit_code_map.csv` `old_code,new_code`로 합산 — 필요할 때만 만든다). 끝에 `units=<n> kinds={…} pop_missing=<k> wikidata_missing=<k> landmasses=<m>` 출력.
- [ ] **Step 5:** 시험 PASS 확인 → 실제 실행 → 기대: `units` 1,700~1,725, `pop_missing=0`, designated 수 = jp_city_class designated 수(20), `landmass` 중 honshu·hokkaido·kyushu·shikoku·okinawa가 모두 있음. 어긋나면 원인을 진행 기록에 적고 고친다.
- [ ] **Step 6:** 커밋: `scripts/jp_geo.py`, `scripts/build_jp_units.py`, `tests/test_jp_regions.py`, `seed/jp_units.csv`, 진행 기록(땅덩이 수·섬 땅덩이 목록 상위 20개 이름·인구 포함).

### Task 3: 전국 핀 적재 스크립트(DB 없이 확인)

**Files:** Modify: `backend/scripts/import_mymaps_kml.py`, `backend/tests/test_ingest.py` · Create: `backend/seed/mymaps_unit_overrides.csv`(머리줄 `layer,name_norm,unit_code,reason`), `backend/seed/jp_unit_pins.csv`(출력)

**Interfaces:**
- Consumes: `jp_geo.iter_n03`, `merge_units`, `UnitIndex`(작업 2).
- Produces: `parse_kml(path: Path, map_id: str, index: UnitIndex, overrides: dict[tuple[str, str], str]) -> tuple[list[dict], dict]` — 행 dict에 `unit_code` 추가, stats 키 `total, skipped_layer, duplicates, far_duplicates, snapped, overridden, unassigned, rows`. `SKIP_LAYERS = ("참고사항",)`. `UPSERT_SQL`은 `ON CONFLICT (map_id, layer, name_norm) DO UPDATE SET unit_code = EXCLUDED.unit_code WHERE mymaps_row.unit_code IS NULL`(좌표는 건드리지 않음). CLI: `--kml`(기본 `DEFAULT_KML` = `C:\Users\lmg31\Desktop\ai여행루트\data\mymaps_jp_2026-12-11.kml` 절대 경로), `--map-id`(기본 D-023 지도), `--n03 <shp나 폴더>...`(기본 `DEFAULT_N03` = `…\data\jp_open\N03` 폴더 — argparse 필수가 아니라 `main`에서 경로가 없으면 SystemExit, 그래야 `parse_args([])`·`test_dry_run_flag_parses`가 그대로 통과), `--dry-run`, `--pins-out <csv>`(단위별 핀 수 `unit,pins`). `--city`는 없앤다.

- [ ] **Step 1: 시험 바꾸기** — bbox·도시 거르기를 없애는 승인된 요구 변경(D-087)이라 아래 기존 시험을 바꾼다(이유를 커밋 메시지에):
  - 지움: `test_kml_parse_filters_bbox_and_dedupes`, `test_kml_parse_tokyo_keeps_only_tokyo_pins`.
  - `test_kml_upsert_never_revives_coords`(`DO NOTHING` 단언) → 아래 `test_upsert_only_fills_missing_unit_code`로 바꾸되 `'pending'` 단언은 남긴다.
  - `test_kml_defaults_only_for_osaka` → `test_kml_defaults`(`parse_args([])`의 `kml`·`map_id`가 `DEFAULT_KML`·`DEFAULT_MAP_ID`, `--city`는 SystemExit).
  - `test_unknown_city_is_rejected` → 반복 대상에서 `kml`만 뺀다(위키보이지·Overture `--city` 단언은 그대로).
  - 새 시험:

```python
def test_kml_parse_assigns_units_and_skips_memo_layer(tmp_path): ...  # 사각형 단위 2개 세계, '참고사항' 1핀 → skipped_layer 1, 행마다 unit_code
def test_unassigned_pin_fails_with_list(tmp_path, capsys): ...         # 바다 5 km 핀 → main(--dry-run) 종료 코드 1, 출력에 핀 이름
def test_override_assigns_unit(tmp_path): ...                          # overrides로 그 핀 unit_code 지정 → overridden 1
def test_same_name_far_apart_is_warned(tmp_path, capsys): ...         # 같은 레이어·이름 184 m → far_duplicates 1, 경고 출력에 이름·거리
def test_upsert_only_fills_missing_unit_code():
    sql = " ".join(kml.UPSERT_SQL.split())
    assert "DO UPDATE SET unit_code = EXCLUDED.unit_code WHERE mymaps_row.unit_code IS NULL" in sql
    assert "lat = EXCLUDED" not in sql and "lng = EXCLUDED" not in sql
def test_pins_out_counts_per_unit(tmp_path): ...                       # unit,pins CSV
```

- [ ] **Step 2:** `pytest tests\test_ingest.py -q` → 새 시험 FAIL.
- [ ] **Step 3:** 구현(설계 14.3). 다각형 읽기는 시간이 걸리므로 `UnitIndex`를 한 번 만들어 넘긴다.
- [ ] **Step 4:** 시험 PASS → 실제 dry-run: `.venv\Scripts\python -X utf8 scripts\import_mymaps_kml.py --n03 <작업 2의 shp> --dry-run --pins-out seed\jp_unit_pins.csv` → 기대 `total 1916, skipped_layer 1, duplicates 8, rows 1907, unassigned 0`(unassigned가 있으면 지도에서 보고 overrides CSV에 넣고 다시). `far_duplicates 1`(시코쿠 184 m 쌍)을 진행 기록에.
- [ ] **Step 5:** `docs/운영_명령.md` 데이터 적재 절의 `import_mymaps_kml.py` 설명(`--city` 예시)을 새 사용법으로 고치고, "도시 고르기" 줄의 "적재 스크립트는 모두 `--city`"를 "`import_mymaps_kml.py`(전국, D-087)만 빼고"로 고친다 → 커밋(스크립트·시험·seed 2개·운영 문서·진행 기록).

### Task 4: 보고서 판정 추출(병렬 가능: 작업 5 시험 작성과 동시에)

**Files:** Create: `backend/scripts/parse_region_notes.py`, `backend/seed/jp_report_judgments.csv`(출력) · Test: `backend/tests/test_jp_regions.py`

**Interfaces:**
- Produces: `parse_minutes(basis: str) -> tuple[int, int] | None` · `parse_verdict(verdict: str, hubs_ko: dict[str, str]) -> tuple[str | None, str]`(→ (거점 city 코드, `hub|a|b|out`)) · `expand_units(label: str, pref_code: int, by_name: dict[tuple[int, str], str]) -> list[str]` · CSV 열 `unit,hub_city,ring,min_lo,min_hi,bus,source`.

- [ ] **Step 1: 시험**

```python
def test_parse_minutes():
    assert notes.parse_minutes("난바 10~15 `[추정]`") == (10, 15)
    assert notes.parse_minutes("15 `[추정]`") == (15, 15)
    assert notes.parse_minutes("능세 전철 환승, 60~85 `[추정]`") == (60, 85)
    assert notes.parse_minutes("0") == (0, 0) and notes.parse_minutes("철도 없음") is None
def test_parse_verdict():
    hubs = {"오사카": "osaka", "교토": "kyoto"}
    assert notes.parse_verdict("오사카 근교 A(커버만)", hubs) == ("osaka", "a")
    assert notes.parse_verdict("오사카 근교 B(커버만, 일부)", hubs) == ("osaka", "b")
    assert notes.parse_verdict("오사카 거점", hubs) == ("osaka", "hub")
    assert notes.parse_verdict("묶음 밖", hubs) == (None, "out")
def test_expand_units():
    by = {(27, "豊能町"): "27321", (27, "能勢町"): "27322", (27, "大阪市"): "27100"}
    assert notes.expand_units("豊能郡(豊能町·能勢町)", 27, by) == ["27321", "27322"]
    assert notes.expand_units("大阪市", 27, by) == ["27100"]
```

- [ ] **Step 2:** FAIL 확인 → 구현: `설계/참고자료/딥리서치/research_notes/일본 전국 지역 묶음/0*.md`의 "시·군 커버리지" 절 표 줄만 읽는다(현 이름 `### ○○현` 제목으로 현 코드). 거점 한국어 이름 → 코드는 `cities.json` `name_ko`(+ 미야코지마 `miyakojima`). 이름이 `jp_units.csv`에 없는 줄은 건너뛰고 수를 출력. 버스 = 근거에 `버스` 또는 `バス`.
- [ ] **Step 3:** PASS → 실행 `.venv\Scripts\python -X utf8 scripts\parse_region_notes.py --out seed\jp_report_judgments.csv` → 기대: 행 ≥ 800, 건너뜀 ≤ 60(넘으면 원인 표본 10개를 진행 기록에 적고 이름 규칙을 고친다).
- [ ] **Step 4:** 커밋(스크립트·시험·CSV·진행 기록).

### Task 5: 시간 모델과 권역 생성 알고리즘(순수 함수)

**Files:** Create: `backend/scripts/region_model.py` · Test: `backend/tests/test_jp_regions.py`

**Interfaces (Produces):**

```python
@dataclass(frozen=True)
class TimeModel: a_rail: float; v_rail: float; a_bus: float; v_bus: float     # 분, km/분
DEFAULT_MODEL = TimeModel(12.0, 1.0, 10.0, 0.55)   # [제안, 조정] 설계 10.1
@dataclass(frozen=True)
class Unit: code: str; lat: float; lng: float; landmass: str; has_station: bool; population: int | None; kind: str; pins: int
@dataclass(frozen=True)
class Link: a: str; b: str; mode: str; minutes: int                         # 단위 코드, 양방향
@dataclass(frozen=True)
class Hub: city: str; unit: str; lat: float; lng: float; point_name: str; point_source: str
@dataclass
class BuildResult: regions: list[dict]; members: list[dict]; todo: list[dict]; warnings: list[str]
def fit_model(samples: Sequence[tuple[float, bool, float]], min_n: int = 30) -> tuple[TimeModel, dict]: ...
def minutes_between(m: TimeModel, hub: Hub, target: Unit, units: dict[str, Unit], links: Sequence[Link]) -> float: ...
def hub_score(u: Unit) -> float: ...
def region_code(name_en: str, pref_en: str, taken: set[str]) -> str: ...
def build(units: dict[str, Unit], seeds: Sequence[Hub], m: TimeModel, links: Sequence[Link],
          hub_point_of: Callable[[str], Hub], name_en_of: Callable[[str], tuple[str, str]],
          overrides: dict[str, str] | None = None, checks: dict[tuple[str, str], int] | None = None,
          report: dict[tuple[str, str], str] | None = None, frozen: dict[str, str] | None = None) -> BuildResult: ...
```

규칙(설계 10·11절, 본문에 없는 결정만 적음):
- `minutes_between`: 같은 땅덩이면 `a + d/v`(대상 단위 `has_station`이면 철도식). 다른 땅덩이면 한쪽 끝이 거점 땅덩이, 다른 끝이 대상 땅덩이인 연결마다 `a(첫 구간 방식) + d(거점점, 연결 거점 쪽 단위)/v + 연결 분 + d(연결 대상 쪽 단위, 대상)/v`의 최솟값(구간 방식 = 그 구간 도착 단위 `has_station`). 연결 없으면 `math.inf`.
- `hub_score` = `log10(max(인구,1)) + {"special_wards":.5,"designated":.5,"core":.3,"special":.2,"city":.1}.get(kind,0) + 0.5*log10(1+pins)`.
- `build`: 씨앗 → 강제 거점(overrides `force_hub`, 파일 순서) → 덮이지 않은 단위 중 점수 최대(`never_hub` 제외, 그것만 남으면 경고와 함께 허용) 반복. 분 = `checks[(hub_unit, unit)]`가 있으면 그 값(basis `timetable`), 없으면 모델(basis `model`). 주 권역·링·kind는 설계 11.4~11.6. `frozen`(unit → (region, ring, minutes, basis))이 주어지면: 고정 단위는 처음부터 덮인 것으로 보고 새 거점 후보에서 뺀다. 그 단위의 주 권역 행은 넘겨받은 값 그대로 둔다(새 확인 값이 90분을 넘어도 행을 지우거나 분을 바꾸지 않음 — `minutes` CHECK 0~90). 새 결과와 다르면 `warnings`에 `frozen <unit>: <old> → <new>`, 새 확인 값이 90분 초과면 `frozen-over90 <unit>: <region> <분>`(켜기 때 처리, 설계 11.7).
- `todo`: (거점 단위, 단위)마다 `reason` — 모델 분 75~105 `boundary`, `report[(hub_city, unit)]`의 90분 안/밖(`a|b|hub` = 안, `out` = 밖)과 모델이 다르면 `disagree`, 연결을 거치고 60분 이상이면 `island`. `has_pins` = `pins > 0`. 이미 `checks`에 있는 쌍은 빼지 않고 `minutes` 칸에 그 값(파일을 덮어쓸 때 확인 결과를 잃지 않게).
- `region_code`: NFKD로 장음 부호 제거 → 소문자 → `-shi|-machi|-cho|-mura|-son|-ku` 꼬리와 a~z 밖 글자 제거. `taken`에 있으면 현 영어 이름(같은 규칙)을 붙인다.

- [ ] **Step 1: 시험** (작은 세계: 같은 위도에 50 km 간격 단위 6개, 섬 단위 1개)

```python
def test_minutes_same_land_rail_bus():      # 철도 78 km → 90.0, 버스 44 km → 90.0(DEFAULT_MODEL)
def test_minutes_via_link_and_unreachable(): # 연결 있음 = 구간 합 + 연결 분, 연결 없음 = inf
def test_fit_model_recovers_and_falls_back(): # 가짜 표본(a=8, v=1.2) → 근사 회복, 표본 10개면 DEFAULT 값 + info["fallback"]
def test_build_covers_all_and_terminates():  # 모든 단위 주 권역 정확히 1, round 0(씨앗)·1·2… 증가, 거점은 core 0분
def test_primary_prefers_smaller_minutes_then_bundle():
def test_island_without_link_becomes_island_region():   # kind == "island"
def test_checks_override_model_and_can_uncover():       # checks[(seed, u)] = 95 → u는 씨앗 권역 밖 → 새 거점
def test_overrides_force_and_never():
def test_rings():                            # 0 core, 45 a, 46 b, 90 b, 91 → 담지 않음
def test_todo_reasons():                     # 모델 80 boundary, 보고 a·모델 100 disagree, 연결 65 island
def test_region_code_slug():
    assert model.region_code("Ōita", "Ōita", set()) == "oita"
    assert model.region_code("Kutchan", "Hokkaido", set()) == "kutchan"
    assert model.region_code("Fuchū", "Hiroshima", {"fuchu"}) == "fuchuhiroshima"
    assert model.region_code("Minami-Alps-shi", "Yamanashi", set()) == "minamialps"
def test_frozen_units_keep_primary():
```

- [ ] **Step 2:** FAIL → 구현 → PASS. 커밋(모델·시험·진행 기록, "문서 영향 없음: 순수 함수, 명령은 작업 7").

### Task 6: 땅덩이 연결 조사(병렬: 하위 에이전트 지역별)

**Files:** Create: `backend/seed/jp_links.csv`(열 `unit_a,unit_b,mode,minutes,source_url,checked_on,note`)

- [ ] **Step 1:** `seed/jp_units.csv`에서 땅덩이별 단위 목록(혼슈 제외)을 뽑아 진행 기록에 붙인다(덩이 이름·단위 코드·이름·인구).
- [ ] **Step 2: 병렬 조사** — 지역 묶음 4개(홋카이도·도호쿠·간토·주부 섬 / 간사이·주고쿠·시코쿠 섬 / 규슈 섬 / 오키나와)를 하위 에이전트로(한 번에 최대 3개, 넷째는 뒤에) brief: "목표: 아래 땅덩이마다, 가장 가까운 큰 땅덩이(혼슈·규슈·시코쿠·오키나와 본섬 등)와 잇는 정기 대중교통(일반 열차·노선버스·배, 신칸센·항공 제외) 중 가장 짧은 것 1~2개를 공식 시간표(철도·버스·선박 회사 또는 지자체 공식 페이지)에서 찾아 `unit_a,unit_b,mode,minutes,source_url,checked_on,note` 행으로 돌려줘. unit_a·unit_b는 양 끝 항구·역이 있는 단위 코드(아래 표). minutes는 항구·역 사이 편도 탑승 분(가장 빠른 정기편). 구글 지도는 출처로 쓰지 마. 정기편이 없으면 행 없이 '연결 없음'과 근거. 파일은 쓰지 말고 행만 돌려줘." + 그 지역 땅덩이 표. 시코쿠·규슈·홋카이도·오키나와 본섬과 혼슈 사이도 포함(홋카이도는 일반 열차 연결 없음이 기대값).
- [ ] **Step 3:** 돌아온 행을 원문 링크로 표본 확인(지역마다 2행)한 뒤 CSV에 합친다. 확인: 섬 땅덩이 중 연결 행도 '연결 없음' 기록도 없는 것이 0.
- [ ] **Step 4:** 커밋(CSV·진행 기록 — '연결 없음' 덩이 목록 포함).

### Task 7: 권역 만들기(1차)

**Files:** Create: `backend/scripts/build_regions.py`, `backend/seed/jp_hub_overrides.csv`(머리줄 `unit,action,reason`), 출력 `backend/seed/jp_regions.csv`·`jp_region_units.csv`·`jp_time_checks.csv`·`jp_time_model.json`, `data/jp_open/regions_map.html`(git 제외)

**Interfaces:**
- Consumes: `region_model.*`(작업 5), `jp_geo.load_units_csv`, `seed/jp_unit_pins.csv`(작업 3), `seed/jp_report_judgments.csv`(작업 4), `seed/jp_links.csv`(작업 6), `seed/cities.json`.
- Produces: CSV 열은 설계 11.7. `build_regions.main(argv)` CLI `--n02 <Station.shp> --s12 <S12 shp> [--freeze-pinned]`.

- [ ] **Step 1: 시험** — `test_build_regions_cli_on_toy_inputs(tmp_path)`: 작은 CSV들로 main을 돌려 세 CSV가 생기고, 모든 단위가 `jp_region_units.csv`에 `is_primary` 1행, 씨앗 거점점이 `cities.json` 출발 지점(오사카 `umeda`, 도쿄 `tokyo`)과 같음. `test_existing_checks_survive_rewrite`: 확인 결과가 든 `jp_time_checks.csv`를 다시 써도 `minutes`·`source_url`이 남음.
- [ ] **Step 2:** FAIL → 구현. 계수: `jp_report_judgments.csv`의 (거점점, 단위 대표점) 거리·버스 여부·분 가운데로 `fit_model` → `jp_time_model.json`. 새 거점점: 단위와 닿는 S12 역 중 승하차 최대 → 단위와 닿는 N02 역 중 대표점에 가장 가까운 역 → 대표점(`office`). 역 점은 `jp_geo.station_points`(선의 대표점). `--freeze-pinned`: `jp_regions.csv`의 기존 거점을 모두 강제 거점(씨앗 다음, `force_hub`보다 먼저)으로 넣고 `jp_unit_pins.csv` 핀 단위의 지금 주 권역 행(`jp_region_units.csv`)을 `frozen`으로 넘긴다(설계 11.7). 시험 `test_freeze_pinned_keeps_all_hubs`(toy: 확인 값으로 단위가 바뀌어도 앞 거점 전부 남음, 새 거점만 더해짐, 고정 단위에 95분 확인 값 → 행 그대로·`frozen-over90` 경고·그 단위는 새 거점이 안 됨). 새 거점의 `name_en`(Wikidata)이 비면 그 단위 목록을 출력하고 종료 코드 1 → `seed/jp_unit_name_en.csv`(`code,name_en`, 세션 지식으로 로마자)에 채우고 다시(`load_units_csv` 뒤 덮어씀). 미야코지마 씨앗: 宮古島市(47214) 대표점, 이름 `宮古島市役所`. 지도 HTML: 단위 대표점을 주 권역 색 점으로, 거점은 큰 점(외부 스크립트 없이 SVG 한 장).
- [ ] **Step 3:** PASS → 실행 `.venv\Scripts\python -X utf8 scripts\build_regions.py --n02 <…> --s12 <…>` → 출력 기대: `regions=<n>`(설계 추정 약 100~180 + 섬), `units_without_primary=0`, `fit rail a=… v=… n=… mae=…`, `todo boundary=… disagree=… island=… (has_pins …)`.
- [ ] **Step 4:** 결과 점검(사람 눈 대신 숫자): 씨앗 49개 각각의 core 단위가 그 도시(예: osaka → 27100, tokyo → 13100, hakone → 箱根町 코드) / 새 권역 수와 인구 2만 미만 거점 수 / 섬 권역 수를 진행 기록에. 이상하면(예: 오사카 거점 단위가 다른 곳) 멈추고 원인 확인.
- [ ] **Step 5:** 커밋(스크립트·시험·seed CSV 4개·모델 JSON·진행 기록).

### Task 8: 시간표 확인 — 핀 있는 단위(병렬: 지역별 하위 에이전트)

**Files:** Modify: `backend/seed/jp_time_checks.csv`

- [ ] **Step 1:** `jp_time_checks.csv`에서 `has_pins=true`이고 `minutes`가 빈 행을 지역(현 코드 01~07 / 08~14·19 / 15~18·20~23 / 24~30 / 31~39 / 40~47)으로 나눈다. 수를 진행 기록에.
- [ ] **Step 2: 병렬 조사** — 하위 에이전트 지역별(6개 지역, 한 번에 최대 3개씩 두 차례) brief: "목표: 아래 각 (거점, 단위) 쌍의 일반 열차(특급 포함, 신칸센 제외)·노선버스·배 편도 최단 소요 분을 공식 시간표(철도·버스·선박 회사, 지자체 공식 교통 안내)에서 찾아 돌려줘. 출발 = 거점점(역·터미널 이름 표에 있음), 도착 = 단위 대표 역(없으면 청사 가까운 버스 정류장). 환승 대기 포함 실제 시각표 기준, 하루 중 가장 빠른 정기편. 구글 지도는 쓰지 마. 행 모양 `hub_unit,unit,minutes,mode,source_url,checked_on`, 못 찾으면 minutes 빈칸과 note. 파일은 쓰지 말고 행만." + 그 지역 표(거점 이름·거점점·단위 이름·모델 분·사유).
- [ ] **Step 3:** 돌아온 행을 표본(지역마다 3행) 원문 확인 후 CSV에 채운다. 못 찾은 행은 `minutes` 빈칸 그대로 두고 진행 기록에(모델 값 유지).
- [ ] **Step 4:** `build_regions.py` 다시 실행 → 바뀐 권역 수·바뀐 주 권역 단위 수를 진행 기록에. 다시 계산으로 새 거점이 생기면 새 (거점, 핀 있는 단위) 확인 쌍이 생길 수 있다.
- [ ] **Step 5: 반복 규칙** — `has_pins=true`이고 `minutes` 빈칸이며 **아직 조사를 맡긴 적 없는** 행이 남으면 Step 1~4를 다시 한다. 최대 3회차(이 작업 안). 3회차 뒤 남은 행과 못 찾은 행은 모델 값을 그대로 쓰고 수와 목록을 진행 기록에 남긴다(작업 17에서 다시 봄). 회차마다 맡긴 쌍 수·채운 수·못 찾은 수를 적는다.
- [ ] **Step 6:** 커밋(CSV들·진행 기록). 이 시점의 권역이 **1차 확정**(장소는 이것으로 만든다).

### Task 9: 새 거점 city 행·출발 지점 이름·마이그레이션 두 개

**Files:** Create: `backend/seed/jp_hub_names.csv`(열 `code,name_ko,start_ko,start_ja,start_en,wikivoyage_main,source`), `backend/scripts/gen_hub_cities.py`, `backend/migrations/0010_jp_regions.sql`(설계 8.1 그대로), `backend/migrations/0011_jp_region_hub_cities.sql`(생성) · Modify: `backend/seed/cities.json`, `backend/app/note_parser.py`(`NATIONWIDE_AREAS`), `backend/tests/test_multicity.py`, `backend/tests/test_jp_regions.py`, `backend/tests/test_backup.py`(`DATA_TABLES`에 `"jp_unit", "region", "region_unit"` — 새 표 분류: 데이터 보존, 개인정보·구글 유래 값 없음. 0010과 같은 커밋이어야 `test_every_migration_table_is_classified`가 깨지지 않음)

**Interfaces:**
- Produces: `hub_bbox(lat: float, lng: float, unit_bounds: tuple[float, float, float, float], designated: bool, others: Sequence[dict]) -> dict` · `city_entry(region: dict, names: dict) -> dict` · `render_sql(entries: Sequence[tuple[str, dict]]) -> str`. CLI `--write`(cities.json·0011 쓰기), 기본은 미리보기.

- [ ] **Step 0: 번호 확인** — `ls backend\migrations`와 `git log --oneline -3 -- backend/migrations`로 마지막 번호를 본다. 0009가 아니면(다른 세션이 먼저 씀) 그다음 두 번호를 쓰고, 이 작업·이후 작업의 0010·0011을 그 번호로 읽는다(진행 기록에 "0010→NNNN" 한 줄). 0010·0011은 이 작업 한 커밋에 함께 넣는다(설계 8.2).
- [ ] **Step 1: 이름표** — 새 권역(`jp_regions.csv`에서 `cities.json`에 없는 코드, 미야코지마 포함)마다 세션 지식으로 한국어 이름·출발 지점 한국어(한글과 공백만, 역이면 "○○역", 청사면 "○○ 시청"/"○○ 정사무소")·일본어·영어 소문자를 채운다. `wikivoyage_main`은 MediaWiki API(`https://en.wikivoyage.org/w/api.php?action=query&titles=<영어 이름>&redirects=1&format=json`, 키 없음)로 넘겨주기를 따라간 최종 제목, 없으면 그 현 문서 제목. 병렬 가능(지역별 하위 에이전트, 행만 돌려받음).
- [ ] **Step 2: 시험** — `test_hub_bbox_rule_and_clip`(±5 km ∩ 단위 bbox, 0.01 바깥 올림, 지정도시 ±10 km, 겹치면 가운데로 자름), `test_render_sql_matches_0009_format`(0009와 같은 줄 모양, 끝 `ON CONFLICT (code) DO NOTHING;`, `UPDATE` 없음). `test_multicity.py`: `test_nationwide_cities_are_consistent`의 `len(NEW_CITIES) == 46`을 `set(NEW_CITIES) == {r["code"] for r in csv.DictReader(open(SEED/"jp_regions.csv"))} - {"osaka", "tokyo"}`로 바꾼다(D-087로 거점이 늘어 숫자 고정 대신 권역 표와 대조 — 요구 변경, 이유를 커밋 메시지에. `NEW_CITIES`는 0009와 그 뒤 city 행 마이그레이션 전부에서 읽는다 — 작업 17에서 0012가 생겨도 같은 시험). 나머지 0009 시험은 그대로(0011이 같은 형식이라 통과해야 함). `test_jp_regions.py`(작업 10에서 옮겨 옴):
  ```python
  def test_0010_creates_tables_columns_and_rls():
      sql = (MIGRATIONS / "0010_jp_regions.sql").read_text(encoding="utf-8")
      for s in ("CREATE TABLE IF NOT EXISTS jp_unit", "CREATE TABLE IF NOT EXISTS region ", "CREATE TABLE IF NOT EXISTS region_unit",
                "ON region_unit (unit) WHERE is_primary", "CHECK (code = hub_city)", "SET LOCAL lock_timeout",
                "REVOKE ALL ON jp_unit, region, region_unit FROM anon, authenticated, service_role"):
          assert s in sql
      assert sql.count("ADD COLUMN IF NOT EXISTS unit_code") == 2 and sql.count("ENABLE ROW LEVEL SECURITY") == 3
  ```
- [ ] **Step 3:** FAIL → `gen_hub_cities.py` 구현(설계 13절) → `--write` → `note_parser.py` `NATIONWIDE_AREAS` 끝에 새 항목(`"<code>": {"<code>": ("<start_ko>", "<start_ja>", "<start_en>")}`)을 생성기 출력(`--print-areas`)대로 붙인다.
- [ ] **Step 3b: 오사카 브랜드 키 시험** — `recommend._AREA_WORDS`가 `NATIONWIDE_AREAS`를 포함해 오사카 후보의 `brand_key`(같은 가게 묶기)에 쓰이므로, `test_jp_regions.py`에 `test_new_hub_area_words_keep_osaka_brand_keys`: `app/fixtures/osaka_places.json`의 장소마다 지금 `brand_key`와, `_AREA_WORDS`에서 새 거점 출발 지점 이름(이번에 더한 `NATIONWIDE_AREAS` 항목)을 뺀 집합으로 monkeypatch한 `brand_key`가 같다. 다르면 그 출발 지점 이름을 바꾼다(역 이름 대신 "○○ 시청" 등).
- [ ] **Step 4:** 확인 `pytest tests\test_multicity.py tests\test_jp_regions.py tests\test_note_parser.py tests\test_backup.py tests\test_ingest.py -q` PASS(오사카 동일성 시험 `test_osaka_prompts_and_schemas_are_byte_identical`, 표 분류 `test_every_migration_table_is_classified`, RLS 검사 `test_schema_locks_out_data_api_roles` 포함). `.venv\Scripts\python -X utf8 scripts\apply_schema.py --dry-run` → `파일 11개`(번호가 밀렸으면 그 수), 오류 없음.
- [ ] **Step 5:** 커밋(이름표·생성기·0010·0011·cities.json·note_parser·시험·진행 기록, "문서 영향 없음"은 쓰지 말고 `docs/운영_명령.md` 도시 고르기 줄에 "권역 표 0010·새 거점 city 행 0011(D-087)" 한 줄 추가).

### Task 10: 적재 스크립트·오사카 지문

**Files:** Create: `backend/scripts/load_regions.py`, `backend/scripts/osaka_fingerprint.py` · Modify: `backend/tests/test_jp_regions.py`

**Interfaces:**
- Produces: `validate(units: dict, regions: list[dict], members: list[dict], city_codes: set[str]) -> list[str]` · `load(conn, units, regions, members) -> dict` · `backfill_places(conn, index: UnitIndex) -> dict` · `FINGERPRINT_SQL: str`(장소마다 한 행: id + 열별 md5), `CACHE_FINGERPRINT_SQL: str`(장소마다 캐시 md5) · `ALLOWED_MARK_COLS = ("is_community_pick", "lesser_known", "geom", "coord_source", "google_place_id", "name_ja", "name_en", "embedding")`(설계 16절 4번 허용 변경 열) · `compare(base: dict, before: dict, now: dict) -> dict`(키 `same, allowed, unexpected, gone, new, new_changed, city_same, cache_diff`와 목록 — 기준 파일의 장소만 판정: 앞 파일과 다른 열이 없으면 same, 기준에서 `is_community_pick` false였고 지금 true이며 앞 파일과 다른 열이 모두 `ALLOWED_MARK_COLS` 안이면 allowed(앞 단계에서 표시된 장소의 다음 단계 다시 임베딩도 여기), 그 밖에 다르면 unexpected, 지금 없으면 gone) · `osaka_fingerprint.main(argv) -> int`: `--save <csv>`(장소별 해시 파일, 출력 `osaka places=<n> city=<md5> cache=<n>`) / `--compare <앞 csv> --base <기준 csv>`(출력 `osaka base=<n> same=<n> allowed=<n> unexpected=<n> gone=<n> new=<n> new_changed=<n> city=<same|diff> cache_diff=<n>` + allowed·unexpected 목록(id·열 이름) + 새 장소 id 목록, unexpected·gone이 있거나 city가 diff면 1). 파일은 `DATA` 아래(git 제외), 해시만 담는다(구글 좌표·이름 값을 파일에 남기지 않음). 단 `is_community_pick`은 해시 옆에 참·거짓 값 열(`is_community_pick_value`)도 둔다 — 기준 파일에서 false였는지 판정해야 해서(비밀 아님).
- 0010 SQL 머리말(작업 9): 목적·적용 순서·되돌리기(설계 8.1·18절) 주석, 0008·0009 머리말 모양.

- [ ] **Step 1: 시험**

```python
def test_validate_catches_bad_rows():              # 주 권역 0개·2개, minutes 91, 없는 city, ring과 분 불일치 → 메시지
def test_load_is_one_transaction_and_replaces_members():  # FakeConn: region_unit DELETE 후 INSERT, 같은 트랜잭션
def test_backfill_uses_geom_and_gallery_join_not_cache():
    sql = " ".join(lr.BACKFILL_GALLERY_SQL.split())
    assert "mymaps_row" in sql and "place_geo_cache" not in sql
def test_fingerprint_sql_covers_served_columns_only():
    s = fp.FINGERPRINT_SQL
    assert "city = 'osaka'" in s and "unit_code" not in s and "updated_at" not in s
    for col in ("active", "theme", "is_community_pick", "lesser_known", "in_wikivoyage", "google_place_id", "geom",
                "coord_source", "origin", "merged_into", "name_ja", "name_en", "name_ko", "area", "price_band",
                "stay_min", "closed_days", "enrich_basis", "embedding", "place_text"):
        assert col in s
    c = fp.CACHE_FINGERPRINT_SQL
    assert "place_geo_cache" in c and "fetched_at" not in c
def test_compare_allows_community_mark_only():      # 기준 장소가 커뮤니티 픽이 되며 geom·coord_source·lesser_known·google_place_id·빈 name_ja가 바뀜 → allowed 1, unexpected 0
def test_compare_flags_unexpected_changes():         # 기준 장소의 theme 변경 / is_community_pick 그대로인데 geom 변경 / 표시 안 된 장소의 embedding만 변경 / 기준 장소 사라짐 → unexpected 3·gone 1, main 종료 코드 1
def test_compare_allows_reembed_after_mark():        # 기준에서 false, 앞 파일에서 이미 true인 장소의 embedding만 바뀜 → allowed
def test_compare_counts_new_places_separately():     # 기준에 없는 id(이번에 만든 장소)는 new·new_changed로만 세고 종료 코드 0
def test_saved_file_holds_hashes_only(tmp_path):     # --save 파일 열 = id·열 이름별 32자 md5 + is_community_pick_value(true/false), 좌표·이름 글자 없음
```

- [ ] **Step 2:** FAIL → 구현 → PASS. `load_regions.py` CLI: `--dry-run`(CSV 검사만, 출력 `units=… regions=… members=… primary_ok`), 기본(DB 한 트랜잭션: jp_unit·region upsert, region_unit 지우고 다시), `--backfill-places --n03 <shp>`(geom 있는 장소는 `UnitIndex`, 갤러리 장소는 `mymaps_row.unit_code` 조인, 구글 캐시만 있는 장소는 NULL로 두고 수 출력, 끝에 도시별 "city ≠ 주 권역 거점" 수).
- [ ] **Step 3:** `load_regions.py --dry-run` → `primary_ok`. (임베딩 열 이름은 `migrations/0002_place_embedding.sql`을 보고 지문 SQL에 맞춘다.)
- [ ] **Step 4:** 커밋(스크립트 2개·시험·진행 기록, `docs/운영_명령.md` 데이터 적재 절에 `load_regions`·`osaka_fingerprint`(`--save`/`--compare`, 기준 파일 뜻) 명령 한 줄씩).

### Task 11: 전국 이름표(병렬: 레이어별 하위 에이전트, 작업 3 직후부터 가능 — `parse_kml`을 씀)

**Files:** Modify: `backend/seed/mymaps_names.csv`, `backend/tests/test_s2b_resolve.py`

- [ ] **Step 1:** KML에서 새 핀 목록(레이어, name_norm, 원래 이름, 좌표 소수 3자리, 단위 이름)을 `data/names_todo_<레이어>.csv`로 뽑는다(작업 3의 `parse_kml` 재사용, 기존 48행 제외, 1,859행). 좌표는 `data/`에만(30일 기한 대상).
- [ ] **Step 2: 병렬** — 묶음 10개(간토 2개로 나눔 + 나머지 레이어 8개)를 하위 에이전트로, 한 번에 최대 3개씩 차례로 brief: "목표: 각 행(한국어 장소 이름·좌표·시정촌)의 일본어 정식 이름 `name_ja`와 영어 이름 `name_en`, 확신도 `confidence`(high|medium|low)를 일반 지식으로 채운다. 구글·웹 검색 쓰지 마(모르면 low, name_ja 빈칸). 체인점·일반 명사면 low. 결과는 `map_id,layer,name_norm,name_ja,name_en,confidence` CSV 행만 돌려줘(name_norm은 받은 값 그대로)."
- [ ] **Step 3:** 합쳐서 `mymaps_names.csv` 끝에 붙인다. 시험 바꾸기: `test_seed_names_cover_48_rows_without_coordinates` → `test_seed_names_cover_all_pins`(행 1,907, 키 유일, confidence ∈ high·medium·low, name_ja가 있으면 일본어 글자 포함 — 핀 전량 적재 D-087로 바뀐 요구, 이유를 커밋에).
- [ ] **Step 4:** PASS → 커밋(이름표·시험·진행 기록 — confidence별 수).

### Task 12: 전국 갤러리 검색 코드

**Files:** Modify: `backend/scripts/resolve_google_ids.py`, `backend/tests/test_s2b_resolve.py`

**Interfaces:**
- Consumes: DB `mymaps_row.unit_code`, `region_unit`, `region`, `city.active`(작업 9 스키마 0010).
- Produces: `NAMES_CSV = BACKEND/"seed"/"mymaps_names.csv"`, `MANUAL_CSV = BACKEND/"seed"/"mymaps_manual.csv"`(도시와 무관) · `GALLERY_SQL`(아래) · `parse_args`의 `--city`는 공용 `add_city_arg` 대신 이 스크립트 전용(`choices = sorted(CITIES) + ["all"]`, 기본 osaka), `all`은 갤러리 단계만(`others`에서 `all`이면 오류) · `--details-limit N`(기본 `DETAILS_LIMIT = 50`, 수동 반영 Place Details 실행당 상한) · `apply_manual(conn, client, names, manual_path, details_limit)`(도시 인자·이 도시 이름표 교집합 없음 — 행마다 DB의 도시·링. `names`는 전국 이름표로 남겨 수동 확정 장소에도 `name_ja`·`name_en`이 들어가게) · `place_active(live: bool, ring: str) -> bool`(= `not (live and ring == "b")`, 설계 14.4 — 새 갤러리 장소 INSERT의 `active`, 검색·수동 반영 둘 다). 서비스 중인 도시 핀을 수동 CSV로만 남기는 처리(옛 `live_city`)는 만들지 않는다(설계 21절 3 (나)). `main`의 `get_city(args.city)` 호출(수동·이름 CSV 경로, 오프라인 이름표 확인, 검색 치우침)은 전국 경로와 행마다의 `city`로 바꾼다(`--city all`에서 `get_city("all")`이 ValueError가 되지 않게).

```sql
-- GALLERY_SQL: 대기 핀 + 그 핀의 도시(단위의 주 권역 거점)·서비스 여부·링
SELECT m.map_id, m.layer, m.name_norm, m.name, m.lat, m.lng, m.unit_code, r.hub_city AS city, ci.active AS live, ru.ring
FROM mymaps_row m
JOIN region_unit ru ON ru.unit = m.unit_code AND ru.is_primary
JOIN region r ON r.code = ru.region
JOIN city ci ON ci.code = r.hub_city
WHERE m.match_status = 'pending' AND (%(city)s = 'all' OR r.hub_city = %(city)s)
ORDER BY r.round, r.code, m.layer, m.name_norm
```

`MANUAL_ROWS_SQL`(수동 결정 반영)도 같은 조인으로 `unit_code`·`city`·`live`·`ring`을 읽는다(수동 확정으로 만드는 장소에도 `unit_code`와 같은 `active` 규칙이 들어가게). 오사카 권역 행도 다른 도시와 같이 `--review`로 묻고 반영한다(설계 14.4). 새 갤러리 장소 INSERT는 지금처럼 theme을 넣지 않는다 — 보강 전까지 추천에 안 나오는 관문(설계 14.4).

- [ ] **Step 1: 시험 바꾸기·추가** — 지우는 시험(도시별 이름표·bbox 거르기를 없애는 요구 변경, D-087): `test_seed_paths_are_per_city`, `test_gallery_sql_takes_city_bbox`, `test_tokyo_offline_gallery_needs_its_own_names_csv`, `city_gallery_rows` 시험. 바꾸는 시험(같은 이유): `test_run_gallery_tokyo_without_pin_biases_to_tokyo_and_sets_city` → 행의 `city`(DB 조인 값)로 치우침·`place.city`를 정하는지로, `test_apply_manual_only_touches_this_citys_names` → `apply_manual`이 DB가 돌려준 manual 행만 건드리는지로, `test_main_gallery_dry_run_plans_only_this_citys_names` → `--city tokyo`면 `GALLERY_SQL`에 `city='tokyo'`가 넘어가고 `--city all`이면 `'all'`인지로. 새 시험:

```python
def test_names_and_manual_csv_are_national():          # --city tokyo여도 같은 두 경로
def test_gallery_sql_joins_primary_region_and_live():  # "is_primary", "ci.active AS live", "ru.ring", "%(city)s = 'all'"
def test_city_all_only_for_gallery():                  # parse_args(["--phase","others","--city","all"]) → SystemExit
def test_place_active_rule():                          # place_active(True,"b") False / (True,"a")·(True,"core")·(False,"b") True
def test_live_city_core_a_place_is_active_without_theme(tmp_path):  # live=True·ring 'a' 핀, 판정 matched → INSERT city 'osaka'·active true·
                                                        # INSERT 열에 theme 없음, 캐시 UPSERT 있음(다른 도시와 같은 흐름)
def test_live_city_ring_b_place_is_inactive(tmp_path): # live=True·ring 'b' → INSERT active false
def test_inactive_city_pin_creates_place_with_pin_city(tmp_path):  # live=False(ring 'b' 포함) → INSERT의 city = 행의 city(예 'kyoto'), unit_code = 행의 unit_code, active true
def test_holder_in_live_city_is_marked(tmp_path):      # HOLDER가 활성 도시(오사카) 장소 → MARK_COMMUNITY_SQL·캐시 UPSERT(다른 도시와 같은 규칙, 새 INSERT 없음)
def test_places_sql_hides_unenriched_places():         # app.repo.PLACES_SQL을 공백 정리해 "p.active AND p.theme IS NOT NULL" 포함 — 보강 전 갤러리 장소가
                                                        # 추천에 안 나오는 관문(설계 14.4). 이 관문을 바꾸려면 설계를 먼저 고친다
def test_mark_community_fills_missing_unit_code():     # " ".join(MARK_COMMUNITY_SQL.split())에 "unit_code = COALESCE(unit_code, %(unit_code)s)"
def test_apply_manual_respects_details_limit(tmp_path, capsys):  # accept 결정 5행·details_limit 2 → Place Details 2회, 나머지 3행 다음 실행으로(출력에 남은 수)
def test_apply_manual_uses_row_city_and_ring(tmp_path):  # 오사카 근교 B 행 accept → INSERT city 'osaka'·active false, 교토 행 → city 'kyoto'·active true
def test_usage_recorded_as_all(tmp_path):              # --city all 실행 → 사용량 CSV 도시 칸 'all'
def test_pins_without_unit_are_counted_not_searched(): # unit_code NULL 행 수 출력, 검색 0
```

- [ ] **Step 2:** FAIL → 구현(설계 14.3·14.4): INSERT의 `active` = `place_active(row.live, row.ring)`. HOLDER 처리(커뮤니티 픽 표시)는 지금 그대로 — 활성 도시 장소도 다른 도시와 같이 표시한다. 단위 없는 핀 수는 `COUNT … WHERE unit_code IS NULL`로 출력.
- [ ] **Step 3:** PASS(`pytest tests\test_s2b_resolve.py tests\test_multicity.py -q`) → `resolve_google_ids.py --phase gallery --city all --dry-run --offline`(DB·구글 없이 예상 호출 수) 출력이 이름표 행 수와 맞는지.
- [ ] **Step 4:** `docs/운영_명령.md` S2b 줄에 `--city all`, 오사카 권역 근교 B 비활성·보강 전 갤러리 장소는 추천에 안 나옴(theme 관문), 전국 이름표 설명 → 커밋(스크립트·시험·운영 문서·진행 기록).

### Task 13: 승인 A 요청(실행 주체: 오케스트레이터 — 구현 세션 작업 1~12 병합 뒤)

- [ ] **Step 0: 재조회 몫 계산(D-085 요구)** — `backend/app/jobs.py`의 지금 `JOB_REFRESH_LIMIT`·`REFRESH_AFTER_DAYS`를 읽고(D-086 작업이 바꿨을 수 있음), 오사카 권역 새 핀 수를 링별로 어림한다: Q_a = 주 권역이 오사카인 `core`·`a` 단위의 핀 수, Q_b = `b` 단위의 핀 수(작업 3 `jp_unit_pins.csv` × 작업 7 `jp_region_units.csv`). 갤러리 뒤 재조회 대상 구글 캐시 장소 수 C = 지금 캐시 장소 수(D-086 진행분 포함, 진행판·사용량 CSV로 어림) + 갤러리 새 장소 약 1,750 − Q_b(근교 B 비활성 장소의 캐시는 '안 쓰는 캐시'라 재조회하지 않음, 설계 14.4). 그중 서비스 몫 L = 지금 오사카 캐시 장소 수 + Q_a(켠 뒤 먼저 재조회). 하루 필요량 ≈ C ÷ `REFRESH_AFTER_DAYS`(장소마다 약 20일에 한 번 — `jobs.py` 주석의 "60 × 20 = 1,200곳"과 같은 식), 서비스 몫 ≈ L ÷ `REFRESH_AFTER_DAYS`가 상한보다 작은지 확인(넘으면 승인 A 전에 멈추고 보고 — 오사카 장소 좌표가 빠질 수 있음), 넘는 몫 E ≈ C − 상한 × `REFRESH_AFTER_DAYS`(0 아래면 0, 안 켠 도시 캐시가 30일 뒤 지워짐). 계산식과 값을 진행 기록에, 승인 A 문구에 숫자로.
- [ ] **Step 1:** 진행 기록에서 숫자를 모아 민규에게 한 번에 묻는다(채팅에 직접, 파일을 가리키지 않음). 문구 틀:

> **승인 A — 전국 권역 DB 적재 + 갤러리 구글 검색(무료 구간)**
> 권역 결과: 권역 N개(묶음 49 + 새 X + 섬 Y), 단위 U개 전부 주 권역 1개, 인구 2만 미만 거점 Z곳. 시간표 확인: 핀 있는 단위 쌍 K개 중 확인 K1개, 못 찾거나 남은 K2개는 모델 값.
> 할 일(전부 무료 구간, 예상 0원): ① DB 백업 1회(기존 db-backup 작업) ② 스키마 0010(새 표 3개·unit_code 열)·0011(새 거점 city 행 M개, 비활성) ③ 단위·권역 적재(뒤에 거점이 안 늘고 링·분만 바뀌는 재적재 포함) ④ 핀 1,859행 적재(단위 포함) ⑤ 기존 장소 unit_code 채우기 ⑥ 구글 Text Search Pro 약 1,860건(12월 남은 몫 P건 + 나머지 1월 1~9일, 월 가드 4,800, D-086과 번갈아) ⑦ Place Details Essentials 수동 결정분(하루 50건 이하) ⑧ 도시별 짝짓기·보강·임베딩(Voyage 약 0.3M 토큰) — 오사카 보강이 아래 '오사카 켜기'
> 오사카(민규 2026-12-11 "결과가 바뀌어도 됨"): 오사카 권역 새 핀 Q곳이 모두 장소가 됩니다. 그중 시내·근교 A Q_a곳은 ⑧ 오사카 보강 때 서비스에 들어가 '멀어도 괜찮아요'(가까운 곳은 '시내 곳곳'도) 결과가 바뀝니다. 켜기 전후로 고정 사례를 읽기만 하는 비교를 돌려 보고드리고, 앞에서 통과한 사례가 깨지면 바로 끕니다(배포 없음). 기존 오사카 장소는 새 핀과 같은 구글 장소라 커뮤니티 픽이 되는 곳만 바뀝니다(단계마다 지문 비교로 목록).
> 결정 대기 5 — 오사카 근교 B Q_b곳(거점에서 45~90분)을 지금 켤지: (가) 지금은 끈 채로 두고 켜기 때 준비 — 지금 경로 계산으로는 루트에 거의 못 들어가고 후보 자리만 차지 / (나) 지금 함께 켬 — 핀이 전부 바로 쓰이지만 far 결과 질이 떨어질 수 있음. (가)를 추천합니다. 이유: 이동 상한(완화 67.5분 ≈ 직선 22 km) 밖이라 거의 쓰이지 못하고, 켜기 뒤 설계(far = 시내 + 근교 A)와도 같습니다.
> 되돌리기: 설계 18절(부분 되돌리기 먼저 — 오사카 새 장소는 목록으로 바로 끔, 백업 복구는 핀·구글 캐시 표가 비는 최후 수단). 민규 직접 할 일: 수동 확인(--review, 1시간 상자, 오사카 권역 핀 포함).
> 매일 작업 재조회(D-085): 갤러리 뒤 재조회 대상 구글 캐시 장소 C곳 → 하루 필요 약 C/20건. 그중 서비스 몫(오사카 기존 + 새 시내·근교 A) L곳은 먼저 재조회 — 하루 약 L/20건으로 상한 60 안. 상한 60 유지 시 안 켠 도시 캐시 약 E곳은 30일 뒤 지워짐(켜기 때 다시 받음). 상한 변경은 이번에 하지 않음.
> ①~⑧ 승인하시겠습니까? 일부만이면 번호로. 결정 대기 5는 (가)/(나)로 답해 주세요.

- [ ] **Step 2:** 답을 진행 기록에. 승인 안 된 번호는 하지 않고 "결정 대기"로 보고. 결정 대기 5의 답이 없으면 (가)(근교 B는 끈 채로)로 진행하고 보고에 적는다 — 끈 채로 두는 것은 되돌릴 일이 없는 쪽이다.

### Task 14: DB 적재 실행(승인 A ①~⑤, 실행 주체: 오케스트레이터·메인 폴더)

- [ ] **Step 1:** 백업: `gcloud run jobs execute db-backup --region asia-northeast1 --project ai-travel-route-516913 --wait` → `gcloud storage ls -l gs://ai-travel-route-516913-db-backup` 새 파일(이름·크기 진행 기록). 같은 날(UTC) 주간 예약 백업이 이미 그 날짜 파일을 만들었으면 손 실행은 `object_exists`로 실패한다 → 먼저 `ls`로 오늘 파일이 있는지 보고, 있으면 그 파일을 승인 A 백업으로 기록하고 손 실행은 하지 않는다.
- [ ] **Step 2:** 지문 기준 파일: `.venv\Scripts\python -X utf8 scripts\osaka_fingerprint.py --save C:\Users\lmg31\Desktop\ai여행루트\data\osaka_fp_base.csv` → 장소 수·city 해시 기록. 이 파일의 장소가 "작업 전부터 있던 오사카 장소"다(설계 16절 4번). 이 파일은 작업 17까지 지우거나 덮어쓰지 않는다. 같이 `SELECT id FROM place WHERE origin = 'mymaps' AND city <> 'osaka'` 결과를 `C:\Users\lmg31\Desktop\ai여행루트\data\mymaps_others_base.csv`(id 한 줄씩, psycopg로 읽어 `csv.writer`로 쓰는 짧은 python)로 저장 — 안 켠 도시 되돌리기의 "이번에 만든 장소" 기준(설계 18절).
- [ ] **Step 3:** `apply_schema.py` → 0010·0011 적용, 다시 돌리면 0건.
- [ ] **Step 4:** `load_regions.py` → 출력 행 수 = `--dry-run` 값. `SELECT count(*) FROM region_unit WHERE is_primary` = 단위 수.
- [ ] **Step 5:** 적재 전 `SELECT count(*), count(*) FILTER (WHERE match_status='pending') FROM mymaps_row WHERE map_id='1EiQnB5tzN-QwCPq-X4FaB_MEifMj00c'`(설계 세션 예상 48·0, DB는 확인 안 함)를 기록 → `import_mymaps_kml.py` → 같은 질의의 행 수 = 적재 전 + 새 행(dry-run `rows` 1,907 − KML과 키가 같은 기존 행), `unit_code IS NULL` = KML에 없는 옛 행 수(예상 0, 있으면 키 목록을 진행 기록에 — 옛 행은 지우지 않음).
- [ ] **Step 6:** `load_regions.py --backfill-places --n03 <shp>` → 채운 수·NULL로 남긴 수·도시별 불일치 수를 진행 기록에.
- [ ] **Step 7:** 지문 비교: `osaka_fingerprint.py --compare C:\Users\lmg31\Desktop\ai여행루트\data\osaka_fp_base.csv --base C:\Users\lmg31\Desktop\ai여행루트\data\osaka_fp_base.csv` → `allowed=0 unexpected=0 gone=0 new=0 city=same`이어야 함(이 작업은 장소 값을 바꾸지 않고 지문에 없는 `unit_code`만 채움). 다르면 멈추고 설계 16절 5번대로 원인 확인 후 보고.
- [ ] **Step 8:** 커밋(진행 기록). INDEX "현재 상태" 전국권역 줄 갱신(작업 17 형식).

### Task 15: 갤러리 구글 검색(여러 날, 승인 A ⑥⑦, 실행 주체: 오케스트레이터·메인 폴더)

- [ ] **Step 1(매일):** D-086(`--phase others`) 실행이 돌고 있지 않은지 확인(진행판, 같은 시각 금지 — 설계 15.2) → 지문 앞 `osaka_fingerprint.py --save C:\Users\lmg31\Desktop\ai여행루트\data\osaka_fp_before.csv` → `.venv\Scripts\python -X utf8 scripts\resolve_google_ids.py --phase gallery --city all --details-limit 50` → 출력의 matched·manual·오사카 새 장소(시내·근교 A / 근교 B 비활성)·호출 수·이번 달 누계를 진행 기록에 → `osaka_fingerprint.py --compare C:\Users\lmg31\Desktop\ai여행루트\data\osaka_fp_before.csv --base C:\Users\lmg31\Desktop\ai여행루트\data\osaka_fp_base.csv` → allowed(커뮤니티 픽이 된 기존 오사카 장소 id·열)·new(오사카 새 장소 수)를 진행 기록에. unexpected·gone이 있거나 city가 diff면 멈추고 설계 16절 5번대로 확인. 12월 몫이 다 차면 가드가 멈춘다 → 1월 1일 17:00 KST 뒤 이어서. 2027-01-09에 남은 pending이 있으면 보고.
- [ ] **Step 2:** 매 실행 뒤 `seed/google_pro_usage.csv`·`seed/mymaps_manual.csv`를 커밋(메인 폴더에서만 실행).
- [ ] **Step 3: 수동 확인(민규 직접 할 일)** — 보고에 "직접 할 일: `cd C:\Users\lmg31\Desktop\ai여행루트\backend; .venv\Scripts\python -X utf8 scripts\resolve_google_ids.py --phase gallery --review` (1시간 상자, 링크 보고 y/n/place_id, 오사카 권역 핀 포함)". 결정이 생기면 다음 `--phase gallery --city all` 실행이 반영(Place Details Essentials, `--details-limit 50`이 실행당 상한, 남은 결정은 다음 날 실행이 이어 받음).
- [ ] **Step 3b:** 확인 `SELECT count(*) FROM place WHERE origin = 'mymaps' AND unit_code IS NULL` = 0(새 장소는 INSERT 때, 기존 오사카 갤러리 장소는 작업 14 Step 6에서 채움). 오사카 새 장소의 링·활성 확인: `SELECT ru.ring, p.active, count(*) FROM place p JOIN region_unit ru ON ru.unit = p.unit_code AND ru.is_primary WHERE p.city = 'osaka' AND p.origin = 'mymaps' AND p.theme IS NULL GROUP BY 1, 2` → `b`는 모두 false, `core`·`a`는 true(theme 없음이라 아직 추천에 안 나옴). 0이 아니면 `load_regions.py --backfill-places --n03 <shp>`를 다시 돌리고(승인 A ⑤ 범위) 원인을 진행 기록에.
- [ ] **Step 4:** 갤러리 대기 0이 되면(수동 미결정은 남아도 됨) KML 사본 삭제 `Remove-Item C:\Users\lmg31\Desktop\ai여행루트\data\mymaps_jp_2026-12-11.kml, C:\Users\lmg31\Desktop\ai여행루트\data\names_todo_*.csv`(이 계획이 만든 파일만) → 진행 기록. T3 첨부 원본은 우리 파일이 아니므로 민규에게 삭제를 요청(직접 할 일).

### Task 16: 도시별 짝짓기·보강·임베딩(승인 A ⑧, 실행 주체: DB·Voyage 실행은 오케스트레이터, Step 3 CSV 채우기는 구현 세션에 맡겨도 됨)

- [ ] **Step 1:** 보강할 새 갤러리 장소가 생긴 도시 목록: `SELECT p.city, c.active, count(*) FROM place p JOIN city c ON c.code = p.city WHERE p.origin = 'mymaps' AND p.active AND p.theme IS NULL GROUP BY 1, 2` → 진행 기록(오사카 근교 B 비활성 장소는 빠짐 — 설계 14.4). 순서: 오사카(Step 2·3·4, 켜기)는 다른 도시를 기다리지 않고 **오사카 권역 갤러리 검색 대기 0이 된 날 바로** 시작해, 오사카 새 장소 중 가장 먼저 검색된 장소의 캐시가 25일이 되기 전에 Step 4까지 끝낸다(설계 14.4 — theme 없는 동안 캐시는 재조회되지 않고 30일 뒤 지워져, 짝짓기는 좌표가 없어 그 장소를 못 보고 켠 뒤엔 매일 작업 몫을 넘을 수 있다). 안 켠 도시(Step 2~3b)도 같은 이유로 그 도시 갤러리 검색이 끝나면 첫 검색 뒤 25일 안에 짝짓기(Step 2)를 한다(theme 없는 캐시는 도시와 상관없이 재조회되지 않고 30일 뒤 지워짐 — 지워지면 짝짓기가 그 장소를 못 봄). 결정 대기 5에 민규가 (나)(근교 B도 지금 켬)로 답했으면 Step 2 전에 `UPDATE place SET active = true WHERE id = ANY(<작업 15 지문 new 목록 중 오사카 근교 B 장소>)`(theme 없어 아직 안 보임) → 그 장소들도 아래 오사카 흐름에 넣는다.
- [ ] **Step 2:** 도시마다 `match_places.py --city <c> --dry-run` → `match_places.py --city <c>`(수동 확인 목록은 `seed/<c>_match_decisions.csv` — 오사카는 `seed/match_decisions.csv`, 결정 규칙은 기존 S2b와 같음). 오사카는 앞뒤로 지문 `--save`/`--compare`(이 작업의 지문은 모두 작업 15와 같은 `osaka_fp_before.csv`·기준 `osaka_fp_base.csv`; 새 장소와 짝지어진 기존 장소만 allowed, unexpected면 멈춤). **오사카 쓰기 전 통과 조건**(설계 16절 6번): `--dry-run` 출력의 병합 묶음마다 기준 파일 id가 많아야 1개이고 있으면 그 id가 "남김"(묶음은 쌍을 이어 붙여 기존 장소 둘이 한 묶음이 될 수 있음), "lesser_known 바뀔 행" n = 0, "위치가 없어 비교하지 못한 활성 장소" 0(출력 없음). 하나라도 어긋나면 쓰지 않고 그 묶음·수를 보고한다(`match_places`는 도시 전체를 병합·재계산한다).
- [ ] **Step 3: 병렬** — 하위 에이전트(도시 묶음별) brief: "목표: 아래 장소(id, 한국어 핀 이름, name_ja, name_en, 시정촌)의 보강 행 `id,theme,price_band,stay_min,closed_days,name_ko,area,basis,note`를 `scripts/enrich_places.py` 첫 설명 규칙대로 채워 돌려줘. theme ∈ sight·food·cafe, name_ko = 핀 이름(설명 꼬리 제거), basis는 채운 필드마다 source|knowledge|default, 구글 영업시간·평점·주소 금지, 모르면 빈칸." 대상은 Step 2 뒤 활성·theme 없는 갤러리 장소(병합으로 꺼진 장소·오사카 근교 B 비활성 장소를 넣으면 `enrich_places`가 그 실행 전체를 되돌림). → `seed/<c>_enrich_places.csv`(오사카는 `seed/enrich_places.csv` 끝에 새 행만, 기존 행은 고치지 않음)에 합친다. 오사카 새 행은 같은 내용을 `C:\Users\lmg31\Desktop\ai여행루트\data\osaka_enrich_new.csv`(머리줄 + 새 행만)로도 써 둔다 — Step 4 실행은 이 파일로 한다(`--csv`). 이유: 기존 행을 다시 쓰지 않아 기존 오사카 장소를 건드리지 않고, 그사이 폐업(D-068)·병합으로 꺼진 기존 장소의 행 때문에 실행 전체가 되돌려지는 일도 없다.
- [ ] **Step 3b(안 켠 도시마다):** Step 3의 새 행을 `C:\Users\lmg31\Desktop\ai여행루트\data\<c>_enrich_new.csv`(머리줄 + 새 행만)로도 써 두고 그 파일로 돌린다 — `seed/<c>_enrich_places.csv`의 D-085 기존 행 중 그사이 병합·폐업으로 꺼진 장소가 있으면 전체 CSV 실행이 통째로 되돌려지고 `--dry-run`은 DB를 안 봐 미리 못 잡음. `enrich_places.py --city <c> --csv <그 파일> --dry-run` → 같은 명령에서 `--dry-run` 빼고 → `embed_texts.py --city <c> --dry-run`(대상 수·토큰) → `embed_texts.py --city <c>`. 안 켠 도시를 다 돌린 뒤 지문 `--compare`(Step 3b 시작 전 `--save`)가 unexpected 0(안 켠 도시 실행은 오사카 장소를 건드리지 않아야 함).
- [ ] **Step 4: 오사카 켜기(승인 A ⑧ — 설계 14.4·16절 6·7번)**
  0. 전제: 이 단계 동안 오사카 권역 갤러리 검색·수동 결정 반영(`apply_manual`)을 돌리지 않는다(새 오사카 장소가 생기면 아래 목록이 어긋남). `enrich_places`는 실행 끝에 그 도시의 활성·theme 없는 장소가 하나라도 남으면 실행 전체를 실패로 되돌린다(`NO_THEME_SQL`) → 3번 직전에 `SELECT id FROM place WHERE city = 'osaka' AND active AND theme IS NULL`을 다시 뽑아 `osaka_enrich_new.csv`의 id 목록과 같은지 본다. 다르면: 더 나온 id가 기준 파일에 있으면(기존 장소) 멈추고 보고, 새 장소면 Step 2 짝짓기부터 다시 거쳐 CSV에 더한 뒤 진행.
  1. 켜기 전 비교(읽기 전용): ① 장소 수 SQL — 추천 질의와 같은 조건(`active`·theme 있음·geom 또는 30일 안 캐시)의 `city='osaka'` 장소를 기준 파일 장소/새 장소(링별)·테마별로 센다 ② `.venv\Scripts\python -X utf8 scripts\eval_quality.py --db --no-ai --range far --out osaka_far_before` ③ 같은 명령 `--range city --out osaka_city_before`. (읽기 전용 확인: `ReadOnlyDbRepository` 읽기 전용 트랜잭션, rec_log는 메모리, Claude·Voyage 0회, 구글 가짜. 로컬 서버 `--env-file .env`는 쓰지 않는다.)
  2. 캐시 확인: 켤 오사카 새 장소(활성·theme 없음) 중 30일 안 구글 캐시가 없는 수. 0이 아니면 켠 뒤 매일 작업이 서비스 몫으로 받는다 — 그 수가 `JOB_REFRESH_LIMIT`를 넘으면 멈추고 보고(넘는 날은 매일 작업이 실패로 표시됨).
  3. 지문 `--save` → `enrich_places.py --city osaka --csv C:\Users\lmg31\Desktop\ai여행루트\data\osaka_enrich_new.csv --dry-run`(행 수 = 켤 새 장소 수, 오류 0) → 같은 명령에서 `--dry-run` 빼고 실행 → 바로 `embed_texts.py --city osaka --dry-run` — 대상 수가 "새로 켠 장소 수 + 이름이 채워진 허용 변경 장소 수"보다 크면 멈춤(기존 장소를 다시 임베딩하려는 것) → `embed_texts.py --city osaka` → 지문 `--compare`(unexpected·gone 0).
  4. 켠 뒤 비교: 1번의 세 가지를 `_after`로 다시. 사례별로 앞과 견줘 **앞에서 통과한 사례가 하나라도 실패**하면 바로 `UPDATE place SET active = false WHERE id = ANY(<이번에 켠 오사카 새 장소 id>)`(설계 18절, 승인 A ⑧의 되돌리기)하고 보고한다.
  5. 진행 기록: 켠 장소 수(링별·테마별), 장소 수·후보 수 평균·완화 발생률(반경·상한·장소 수)·총 이동·구간 최대의 앞뒤 값, 후보·고른 곳 중 새 장소 비율, 여러 날 사례 결과, 허용 변경 장소 목록. 민규에게 앞뒤 숫자를 보고한다(결과가 바뀐 것을 민규가 볼 수 있게).
  6. 켠 뒤에 생기는 오사카 새 장소(늦은 수동 반영·다음 갤러리 실행): 바로 theme 없는 활성 장소가 되어 다음 오사카 보강을 막으므로, 생긴 날 Step 2 오사카 짝짓기(통과 조건 포함) → 그 장소만 새 행 파일(`--csv`)로 보강 → 임베딩 → 지문 `--compare`. 근교 B 비활성 장소는 대상 아님.
- [ ] **Step 5:** 진행 기록에 도시별 장소 수·임베딩 수 → 커밋(seed CSV들·진행 기록).

### Task 17: 남은 확인·문서·마무리(실행 주체: 조사·재계산·문서·마무리는 구현 세션, DB 재적재·승인 B·전체 pytest·병합은 오케스트레이터)

- [ ] **Step 1:** 핀 없는 단위의 시간표 확인(작업 8과 같은 방법, 반복 규칙도 같음) + 작업 8에서 남은 핀 있는 쌍 → `build_regions.py --freeze-pinned`(앞 거점 전부 유지, 설계 11.7) → 경고(`frozen …`)·바뀐 링·새 거점 수를 진행 기록에. 시간이 모자라면 남은 수를 "~ 다음 차수"로 기록(D-033).
  - 새 거점이 **없으면**: `load_regions.py --dry-run` → `load_regions.py`(승인 A ③ 범위의 재적재) → 지문 `--save`/`--compare`가 unexpected·gone 0. 핀 있는 단위는 고정(설계 11.7)이라 오사카 새 장소의 링(켬/끔 기준)은 바뀌지 않는다.
  - 새 거점이 **있으면**: 적용된 0011은 다시 만들거나 고치지 않는다. 작업 9 Step 0처럼 다음 번호를 정해 `gen_hub_cities.py`가 새 거점 행만 담은 마이그레이션(예 `0012_jp_region_hub_cities_2.sql`)과 `cities.json`·`NATIONWIDE_AREAS` 추가분을 만들고 시험(`test_multicity.py` — `NEW_CITIES`가 0009 뒤 파일 전부를 읽음) 통과 후 커밋 → 민규에게 **승인 B**(새 거점 수·이름, 마이그레이션 적용 + `load_regions` 재적재, 비용 0원, 되돌리기 설계 18절)를 묻는다. 승인 전에는 DB에 넣지 않고 "결정 대기"로 보고.
- [ ] **Step 2: 문서** — `설계/단계/4_설계.md` 정본에 스키마 요약 한 줄(0010 표·`place.city` 뜻 설계 8.3·오사카 권역 새 장소 규칙 설계 14.4, D-087) · `docs/운영_명령.md` 정리(작업 3·9·10·12에서 넣은 줄 확인) · `설계/00_INDEX.md` 현재 상태 줄(권역 수·핀 적재 결과·남은 일 — 구현 세션은 보고에 적고 오케스트레이터가 고침) · 실수가 있었으면 `docs/ops/pitfalls-and-lessons.md` 끝에.
- [ ] **Step 3(구현 세션):** `마무리` 스킬(1회차 = 이번 구현 커밋 전체 리뷰, 전체 테스트 제외). 반영 후 커밋 → 보고.
- [ ] **Step 4(오케스트레이터):** 병합 직전 `테스트범위` 스킬대로 전체 `pytest -q` 한 번 → 통과 수를 진행 기록에(실패면 원인: 이번 변경/기존/환경) → main 병합.
- [ ] **Step 5:** 최종 보고(오케스트레이터 형식): 권역 수·핀 결과(장소 생성 — 오사카 권역 켬 Q_a·끔 Q_b 포함 — ·커뮤니티 픽 표시·수동·미해결)·구글 호출 수·지문 결과(허용 변경 수, unexpected 0)·오사카 켜기 전후 비교·남은 일(켜기 후속, 설계 20절).

---

## 되돌리기 요약

설계 18절. 작업 14 전에는 파일만 바뀌므로 `git revert <커밋>`으로 되돌린다. 작업 14 이후 DB는 그 절의 부분 되돌리기 SQL을 먼저(뒤 번호 먼저, region → city 순, `schema_migrations` 기록까지). 오사카 켜기(작업 16 Step 4)는 켠 장소 id 목록으로 `active = false` 한 줄이면 다음 요청부터 빠진다(배포 불필요). 기존 오사카 장소의 허용 변경(커뮤니티 픽, geom NULL)은 백업 덤프에서 그 행만 손으로 되살린다. 작업 14 Step 1 백업 복구는 최후 수단 — 백업에 `mymaps_row`·`place_geo_cache` 데이터가 없어 복구하면 핀·캐시가 빈다(핀은 KML 사본이 있는 2027-01-09까지만 다시 적재 가능).

## 병렬·하위 에이전트 지점

| 작업 | 나누는 단위 | 돌려받는 것 |
|---|---|---|
| 4 | (작업 5 시험 작성과 동시) | — |
| 6 | 지역 4개(3 + 1) | `jp_links.csv` 행 |
| 8 | 지역 6개(3 + 3), 반복 최대 3회차 | `jp_time_checks.csv` 행 |
| 9 Step 1 | 지역별(3개씩) | `jp_hub_names.csv` 행 |
| 11 | 묶음 10개(3개씩 4차례), 작업 3 뒤 | 이름표 행 |
| 16 Step 3 | 도시 묶음(3개씩) | 보강 CSV 행 |

한 번에 최대 3개(Global Constraints). 하위 에이전트는 파일을 쓰지 않고 행만 돌려준다(합치기·검증은 실행 세션). brief에는 목표·출처 규칙·행 모양·금지(구글 지도·웹 결과 저장 금지)만 넣고 이 세션의 결론은 넣지 않는다.

## 문서 갱신 지점

작업 3(운영 명령: KML 적재) · 9(운영 명령: 0011) · 10(운영 명령: load_regions·지문 `--save`/`--compare`) · 12(운영 명령: S2b `--city all`·오사카 근교 B 비활성·theme 관문) · 14·16·17(INDEX 현재 상태 — 16은 오사카 켜기 결과) · 17(4_설계 정본) · 모든 작업(진행 기록, 16은 오사카 켜기 전후 비교).
