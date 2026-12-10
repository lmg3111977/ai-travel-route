# 디자인 기초 (foundations) — 토큰

> - 상태: 초안
> - 버전: 0.1
> - 갱신일: 2026-12-10
> - 담당: Claude(작성) · 민규(확정)
> - 관련 결정: D-003 · D-044 · D-048 · D-052 · D-059 · D-078

화면이 쓰는 색·글꼴·간격·크기·움직임 토큰을 한곳에 정리한 문서다. 값의 정본은 코드(`core/src/design-tokens.ts`)이고, 이 문서는 그 값을 옮겨 적은 것이라 코드와 다르면 코드가 맞다. 결정 내용은 `설계/결정기록.md`가 원본이다. D-항목에 없는 용도·근거는 `[제안]`, D-항목 안에서 이미 [제안]으로 적힌 것은 `[D-xxx 제안]`(예: `[D-048 제안]`)으로 표시한다([`README.md`](README.md) 문서 규칙 6). 토큰 수는 색 35 · 글꼴 1 · 글자 크기 8 · 간격 7 · 모서리 4 · 크기 7 · 움직임 5, 모두 67개다.

## 1. 목적과 단일 원본 구조

정적 지도 SVG·구글 지도(JS)는 CSS 변수를 읽지 못해서 값의 원본을 TS 모듈 한 곳에 둔다. 화면(Vue)은 같은 값을 CSS 변수로 쓰고, 테스트가 둘의 일치와 글자 대비를 자동으로 확인한다.

| 파일 | 역할 |
|---|---|
| `core/src/design-tokens.ts` | **TS 정본.** 그룹(`color`·`font`·`fontSize`·`space`·`radius`·`size`·`motion`)별 값, CSS 변수 이름을 만드는 `cssVars()`, 검증할 글자색·배경 짝 `TEXT_PAIRS`, WCAG 대비 계산 `contrastRatio()`. 정적 지도 SVG 덧그림·상세 지도(JS) 같은 지도 코드가 여기서 직접 읽는다 |
| `web-vue/src/tokens.css` | 같은 값의 CSS 변수(`:root`). 화면 파일은 색·크기 값을 직접 쓰지 않고 이 변수만 쓴다(`시각디자인` 스킬 작업 규칙) |
| `core/test/design-tokens.test.ts` | ① `tokens.css`의 변수 이름·값이 `cssVars()`와 정확히 같은지 ② WCAG 대비 계산 기준값 ③ D-059 새 토큰 3개 값과 입력·선택 테두리 3:1 ④ `TEXT_PAIRS` 전체 4.5:1 ⑤ 날짜 색 6개: 토큰 67개·대비·서로 다름 |

CSS 변수 이름 규칙: `--{그룹}-{키(kebab-case)}`. 그룹 이름은 `color` · `font` · `font-size` · `space` · `radius` · `size` · `motion`이고, `font`는 키가 `family` 하나라 `--font-family`다.

## 2. 색상 토큰 (Color)

35개. 표의 값은 `design-tokens.ts`와 `tokens.css`가 같다(대조 결과는 8절 끝). 용도 설명의 괄호는 코드 주석이다.


### 2.1 글자·구분선·바탕

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `color.ink` | `--color-ink` | `#18212b` | 본문 글자·주 버튼 바탕·출발 표시 | [제안] |
| `color.muted` | `--color-muted` | `#5a6573` | 보조 글자 | [제안] |
| `color.onDark` | `--color-on-dark` | `#ffffff` | 진한 배경 위 글자 | [제안] |
| `color.line` | `--color-line` | `#d5dce3` | 구분선 | [제안] |
| `color.lineStrong` | `--color-line-strong` | `#9aa5b1` | 입력 테두리(코드 주석)·보조 버튼 호버 테두리 | [제안] |
| `color.lineInput` | `--color-line-input` | `#848f9b` | 메인 입력칸·선택 상자 테두리(흰 바탕 3.29:1, surface 3.01:1, WCAG 1.4.11) | D-059 ⑥ |
| `color.bg` | `--color-bg` | `#ffffff` | 기본 바탕(흰색) | D-048 [D-048 제안] |
| `color.surface` | `--color-surface` | `#f3f5f7` | 보조 버튼·호버 배경 | [제안] |
| `color.disabledBg` | `--color-disabled-bg` | `#e6ebef` | 비활성 버튼·회색 자리 표시·보조 버튼 호버 | [제안] |

### 2.2 강조·경로

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `color.route` | `--color-route` | `#1d5fbf` | 강조색(하나): 경로선(도보)·번호 핀·링크·포커스 | D-048 [D-048 제안] |
| `color.routeSoft` | `--color-route-soft` | `#e4edf9` | 선택·바뀐 장소 배경 | [제안] |
| `color.routeInk` | `--color-route-ink` | `#123f80` | 옅은 파랑 위 진한 파랑 글자 | [제안] |
| `color.est` | `--color-est` | `#c9661a` | 대중교통 추정 구간 선(주황) | D-044 |
| `color.estText` | `--color-est-text` | `#8f4410` | 추정 글자 | [제안] |
| `color.day2`~`day7` | `--color-day-2`~`--color-day-7` | `#0f766e` · `#9d174d` · `#4d7c0f` · `#854d0e` · `#b91c1c` · `#64748b` | P5 `[전체]` 탭 2~7일차 선·핀 색(1일차는 `color.route`). 흰 바탕 4.7~7.9:1(4.5:1 이상)·`mapBg` 4.2~7.0:1(3:1 이상), route·est·pick과 서로 구분(CIE76 ΔE 최저 31). 색만으로 구분하지 않고 "{d}일차" 글자·핀 이름이 함께 전함. `kebab`이 `day2` → `day-2`로 바꿈(숫자 앞 하이픈) | [제안] |
| `color.pick` | `--color-pick` | `#a23bc4` | 고른 지도 핀 테두리(보라). 결정기록에 D-항목 없음 — 민규 2026-12-10 지시(`CHANGELOG.md`) | [제안] |

### 2.3 테마 스티커(D-003)

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `color.sight` | `--color-sight` | `#1e5b31` | 테마 스티커 관광지 글자 | D-003 · [D-048 제안] |
| `color.sightBg` | `--color-sight-bg` | `#e2f0e6` | 테마 스티커 관광지 바탕 | D-003 · [D-048 제안] |
| `color.food` | `--color-food` | `#8a2e14` | 테마 스티커 맛집 글자 | D-003 · [D-048 제안] |
| `color.foodBg` | `--color-food-bg` | `#fbe5de` | 테마 스티커 맛집 바탕 | D-003 · [D-048 제안] |
| `color.cafe` | `--color-cafe` | `#5e3d1c` | 테마 스티커 카페 글자 | D-003 · [D-048 제안] |
| `color.cafeBg` | `--color-cafe-bg` | `#efe6da` | 테마 스티커 카페 바탕 | D-003 · [D-048 제안] |

### 2.4 경고·오류

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `color.warn` | `--color-warn` | `#6b4e00` | 경고 태그 글자(영업시간 미확인 등) | [D-048 제안] |
| `color.warnBg` | `--color-warn-bg` | `#fff1c2` | 경고 태그 바탕 | [D-048 제안] |
| `color.warnBand` | `--color-warn-band` | `#7a5a00` | 한도 안내 띠 바탕(경고 안내 상자 머리·테두리) | [제안] |
| `color.err` | `--color-err` | `#b3261e` | 오류 글자·오류 띠 바탕 | [제안] |
| `color.errBg` | `--color-err-bg` | `#fbeceb` | 오류 바탕 | [제안] |

### 2.5 지도 바탕·덮개

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `color.mapBg` | `--color-map-bg` | `#eef2f5` | 지도 바탕(이미지 밖으로 드러난 곳) | [제안] |
| `color.scrim` | `--color-scrim` | `rgba(255, 255, 255, 0.9)` | 지도 위 안내 글 바탕(흰색 90%) | [제안] |
| `color.shadow` | `--color-shadow` | `rgba(24, 33, 43, 0.25)` | 지도 위 버튼·창 그림자·창 뒤 어둡게 | [제안] |

- 강조색은 `color.route` 하나다(D-048 [D-048 제안] "강조색은 경로 파랑 하나"). `color.pick`(보라)은 지도에서 고른 핀의 테두리에만 쓴다(6절).
- 테마 스티커 색은 글자·바탕 3쌍(관광지·맛집·카페)이고 경고 태그는 1쌍이다([D-048 제안]).

## 3. 대비 기준과 검증 쌍 (Contrast)

기준은 [`접근성.md`](접근성.md) 1절이다: 글자 대비 본문 4.5:1 이상(WCAG 1.4.3), 큰 글자 3:1 이상, 글자 아닌 요소(포커스 표시·입력칸 테두리·선택 상자 테두리 등) 3:1 이상(WCAG 1.4.11). 이 가운데 코드가 자동으로 확인하는 것은 다음 둘이다.

1. `TEXT_PAIRS` 27쌍 전부 4.5:1 이상(`design-tokens.test.ts`의 `it.each(TEXT_PAIRS)`).
2. 입력·선택 테두리 `color.lineInput`이 `color.bg`·`color.surface` 위에서 3:1 이상(D-059 ⑥, 같은 파일의 "D-059 새 토큰 3개" 테스트).

링크 글자는 별도 3:1 검사 없이 `route`가 `bg`·`routeSoft`·`surface` 위에서 4.5:1 이상이어야 하는 `TEXT_PAIRS` 줄로 확인된다(더 엄격한 기준).


| # | 글자(`text`) | 배경(`bg`) | 용도 | 대비(계산) | 기준 |
|---|---|---|---|---|---|
| 1 | `ink` `#18212b` | `bg` `#ffffff` | 본문 | 16.26:1 | 4.5:1 이상 |
| 2 | `ink` `#18212b` | `surface` `#f3f5f7` | 보조 버튼 | 14.88:1 | 4.5:1 이상 |
| 3 | `ink` `#18212b` | `routeSoft` `#e4edf9` | 선택한 카드 | 13.77:1 | 4.5:1 이상 |
| 4 | `ink` `#18212b` | `mapBg` `#eef2f5` | 지도 안내 | 14.45:1 | 4.5:1 이상 |
| 5 | `muted` `#5a6573` | `bg` `#ffffff` | 보조 글자 | 5.93:1 | 4.5:1 이상 |
| 6 | `muted` `#5a6573` | `surface` `#f3f5f7` | 호버한 카드 보조 글자 | 5.42:1 | 4.5:1 이상 |
| 7 | `muted` `#5a6573` | `routeSoft` `#e4edf9` | 선택한 카드 보조 글자 | 5.02:1 | 4.5:1 이상 |
| 8 | `muted` `#5a6573` | `disabledBg` `#e6ebef` | 비활성 버튼 | 4.94:1 | 4.5:1 이상 |
| 9 | `route` `#1d5fbf` | `bg` `#ffffff` | 링크·번호 | 6.10:1 | 4.5:1 이상 |
| 10 | `route` `#1d5fbf` | `routeSoft` `#e4edf9` | 선택한 카드 링크 | 5.17:1 | 4.5:1 이상 |
| 11 | `route` `#1d5fbf` | `surface` `#f3f5f7` | 호버한 카드 링크 | 5.58:1 | 4.5:1 이상 |
| 12 | `routeInk` `#123f80` | `routeSoft` `#e4edf9` | 옅은 파랑 위 글자 | 8.68:1 | 4.5:1 이상 |
| 13 | `onDark` `#ffffff` | `route` `#1d5fbf` | 안내 띠·채운 번호(고른 지도 핀) | 6.10:1 | 4.5:1 이상 |
| 14 | `onDark` `#ffffff` | `ink` `#18212b` | 주 버튼·출발 | 16.26:1 | 4.5:1 이상 |
| 15 | `onDark` `#ffffff` | `routeInk` `#123f80` | 주 버튼 호버 | 10.25:1 | 4.5:1 이상 |
| 16 | `ink` `#18212b` | `disabledBg` `#e6ebef` | 보조 버튼 호버 | 13.55:1 | 4.5:1 이상 |
| 17 | `estText` `#8f4410` | `bg` `#ffffff` | 추정 구간 글자 | 6.99:1 | 4.5:1 이상 |
| 18 | `estText` `#8f4410` | `routeSoft` `#e4edf9` | 선택한 추정 구간 글자 | 5.92:1 | 4.5:1 이상 |
| 19 | `estText` `#8f4410` | `surface` `#f3f5f7` | 호버한 추정 구간 글자 | 6.40:1 | 4.5:1 이상 |
| 20 | `sight` `#1e5b31` | `sightBg` `#e2f0e6` | 관광지 스티커 | 6.87:1 | 4.5:1 이상 |
| 21 | `food` `#8a2e14` | `foodBg` `#fbe5de` | 맛집 스티커 | 7.00:1 | 4.5:1 이상 |
| 22 | `cafe` `#5e3d1c` | `cafeBg` `#efe6da` | 카페 스티커 | 7.87:1 | 4.5:1 이상 |
| 23 | `warn` `#6b4e00` | `warnBg` `#fff1c2` | 경고 태그 | 6.86:1 | 4.5:1 이상 |
| 24 | `onDark` `#ffffff` | `warnBand` `#7a5a00` | 한도 안내 띠 | 6.38:1 | 4.5:1 이상 |
| 25 | `err` `#b3261e` | `bg` `#ffffff` | 오류 글자 | 6.54:1 | 4.5:1 이상 |
| 26 | `err` `#b3261e` | `errBg` `#fbeceb` | 오류 바탕 글자 | 5.70:1 | 4.5:1 이상 |
| 27 | `onDark` `#ffffff` | `err` `#b3261e` | 오류 띠 | 6.54:1 | 4.5:1 이상 |
| 추가1 | `lineInput` `#848f9b` | `bg` `#ffffff` | 입력칸·선택 상자 테두리(글자 아님) | 3.29:1 | 3:1 이상(1.4.11) |
| 추가2 | `lineInput` `#848f9b` | `surface` `#f3f5f7` | 입력칸·선택 상자 테두리(글자 아님) | 3.01:1 | 3:1 이상(1.4.11) |

- 대비 값은 `contrastRatio()`와 같은 WCAG 2 공식으로 계산한 값이다(소수 둘째 자리 반올림).
- 위 표 밖의 색 짝(예: `pick` 테두리·`est`·`route` 선과 지도 바탕)은 `TEXT_PAIRS`에 없어 자동 검증이 없다. 지도 위 경로선·핀의 바탕 지도 대비(WCAG 1.4.11, `접근성.md` 1절)는 기준이 요구하지만 이 테스트가 확인하지 않는다 — 후속 확인 대상이다 [제안].
- 새 글자색·배경 짝을 화면에 쓰면 `TEXT_PAIRS`에 한 줄을 더해야 자동 검증에 들어간다(8절).


## 4. 타이포그래피 (Typography)

### 4.1 글꼴 스택

| TS 키 | CSS 변수 | 값 | 근거 |
|---|---|---|---|
| `font.family` | `--font-family` | `system-ui, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif` | D-048 [D-048 제안] 시스템 글꼴(웹폰트 없음, 코드 주석) |

한글은 Apple SD Gothic Neo(맥·iOS)·Malgun Gothic(윈도우)이 맡는다. 웹폰트가 없어 첫 화면 전송 크기가 늘지 않는다(D-044와 같은 우려, `시각디자인` 스킬) [제안].

### 4.2 글자 크기 단계

이 단계 밖의 크기는 쓰지 않는다(코드 주석). `display`는 첫 화면 제목 하나에만 쓴다(D-059 ⑥).

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `fontSize.xs` | `--font-size-xs` | `12px` | 가장 작은 보조 글자 | [제안] |
| `fontSize.sm` | `--font-size-sm` | `13px` | 작은 글자(번호 원 안 글자·지도 안내·단계 글자 등) | [제안] |
| `fontSize.md` | `--font-size-md` | `14px` | 작은 본문(버튼 글자 등) | [제안] |
| `fontSize.base` | `--font-size-base` | `15px` | 본문(입력 글자 등) | [제안] |
| `fontSize.lg` | `--font-size-lg` | `16px` | 큰 본문 | [제안] |
| `fontSize.xl` | `--font-size-xl` | `18px` | 소제목 | [제안] |
| `fontSize.xxl` | `--font-size-xxl` | `22px` | 제목 | [제안] |
| `fontSize.display` | `--font-size-display` | `28px` | 첫 화면 제목 하나(코드 주석) | D-059 ⑥ |

용도 칸 중 `display` 외는 코드에서 확인한 대표 사용처이며 [제안] 해석이다. 코드 주석이 설명하는 것은 "이 밖의 크기는 쓰지 않는다"와 `display`뿐이다.

### 4.3 줄 높이·굵기·고정폭 숫자

- 줄 높이·굵기는 토큰이 없다. 화면 파일 CSS에 개별 값으로 들어 있다(예: 번호 원 `font-weight: 800`, 단계 글자 `line-height: 1.35`). 토큰으로 올릴지는 정해지지 않았다 [제안].
- 고정폭 숫자(`tabular-nums`)는 원칙 5(`01_브리프_원칙.md` 2절, 소요시간 숫자는 [제안])의 기준이다. 코드에서는 `web-vue/src/App.vue`에 2곳 있고, 토큰은 없다.
- 한 줄 한글 40자 안팎은 `시각디자인` 스킬 [제안]이다. 글자 단위로 확인하는 장치는 없다.


## 5. 간격·모서리·크기·배치 토큰

### 5.1 간격 (`--space-*`)

| TS 키 | CSS 변수 | 값 | 근거 |
|---|---|---|---|
| `space.xxs` | `--space-xxs` | `2px` | [제안] |
| `space.xs` | `--space-xs` | `4px` | [제안] |
| `space.sm` | `--space-sm` | `8px` | [제안] |
| `space.md` | `--space-md` | `12px` | [제안] |
| `space.lg` | `--space-lg` | `16px` | [제안] |
| `space.xl` | `--space-xl` | `20px` | [제안] |
| `space.xxl` | `--space-xxl` | `24px` | [제안] |

### 5.2 모서리 (`--radius-*`)

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `radius.sm` | `--radius-sm` | `4px` | 작은 요소(지도 안내 글 상자 등) | [제안] |
| `radius.md` | `--radius-md` | `8px` | 버튼·입력칸·카드 | [제안] |
| `radius.lg` | `--radius-lg` | `12px` | 창(대화상자)·결과 지도 둥근 틀 | D-078 ② |
| `radius.pill` | `--radius-pill` | `999px` | 알약 모양(타임라인 이동 구간 선 끝) | [제안] |

### 5.3 크기·배치 (`--size-*`)

터치 영역, 결과 화면 시간표 칸, 타임라인 노선 칸, 가운데 열, 광고·기능용 빈 자리를 한 그룹으로 둔다(코드 주석).

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `size.touch` | `--size-touch` | `44px` | 누르는 곳 최소 크기 | [제안] — 프로젝트 기준 44px(`접근성.md` 1절) |
| `size.panel` | `--size-panel` | `400px` | 데스크톱 결과 화면 시간표 칸 폭(왼쪽) | D-078 ① |
| `size.rail` | `--size-rail` | `32px` | 타임라인 노선 칸 폭·번호 원 지름 | D-048 ⑦ [제안] |
| `size.line` | `--size-line` | `4px` | 타임라인 이동 구간 선 굵기·대기 단계 위쪽 선 굵기 | [제안] |
| `size.col` | `--size-col` | `640px` | 메인·대기 화면 가운데 열 폭 | D-059 ⑥ |
| `size.adSide` | `--size-ad-side` | `300px` | 결과 지도 오른쪽 세로 칸 폭(광고 300×600·300×250 자리, 지금 빈칸) | D-078 ④ |
| `size.adBanner` | `--size-ad-banner` | `90px` | 결과 지도 아래 띠 높이(광고 728×90 자리, 지금 빈칸) | D-078 ④ |

- `size.rail`·`size.line`의 용도는 코드(`web-vue/src/App.vue` 타임라인·단계 CSS)에서 확인한 사용처이고, 두 토큰의 이름·값 자체를 정한 D-항목은 확인하지 못했다. D-048 ⑦은 세로 타임라인 형태를 정한 결정이다.
- 폭 1100px 이하에서는 오른쪽 세로 칸을 접고, 640px 이하(휴대폰)는 지도를 위·시간표를 아래로 둔다(D-078 세부 [제안]). 이 값들은 토큰이 아니다.
- 한 줄 요약: 터치 44px · 시간표 칸 400px · 가운데 열 640px · 노선 칸·번호 원 32px · 선 4px · 광고 칸 300px · 광고 띠 90px.


## 6. 지도 시각 언어 토큰 & 열린 질문 5번

### 6.1 지도에 쓰는 토큰

지도 전용 토큰 그룹은 없다. 정적 지도 SVG 덧그림(`StaticMap.vue`·`static-map.ts`)과 상세 지도(JS, `map-renderer.ts`)는 위 2절 색 토큰을 `design-tokens.ts`에서 직접 읽는다. 아래 표 외에 출발 핀 바탕 `color.ink`·글자 `color.onDark`은 정적 지도 SVG와 상세 지도가, "추정" 배지 글자 `color.estText`는 상세 지도가 읽는다.

| 지도 요소 | 쓰는 토큰 | 값 | 근거 |
|---|---|---|---|
| 도보 경로선·핀 기본 테두리 | `color.route` | `#1d5fbf` | D-044 · D-048 ⑫ |
| 여러 날 `[전체]` 지도 2~7일차 경로선·핀 테두리 | `color.day2`~`day7` | `#0f766e` · `#9d174d` · `#4d7c0f` · `#854d0e` · `#b91c1c` · `#64748b` | P5 [제안](2.2절) |
| 대중교통 추정 구간 선 | `color.est` | `#c9661a` | D-044 |
| 고른 지도 핀 테두리 | `color.pick` | `#a23bc4` | [제안](민규 2026-12-10, `CHANGELOG.md`) |
| 핀 안쪽 바탕 | `color.bg` | `#ffffff` | [제안] |
| 지도 바탕(이미지 밖) | `color.mapBg` | `#eef2f5` | [제안] |
| 지도 위 안내 글 바탕·버튼 그림자 | `color.scrim` · `color.shadow` | `rgba(255, 255, 255, 0.9)` · `rgba(24, 33, 43, 0.25)` | [제안] |
| 지도 틀 모서리 | `radius.lg` | `12px` | D-078 ② |
| 지도 이동·확대 움직임 | `motion.focus` · `motion.easing` | `800ms` · `linear` | [제안](7절) |

- 핀 지름 28px·선 투명도 0.85·장소 확대 줌 16 상당(4배 상한)·구간 여백 80px·처음 보기 여백 48px은 토큰이 아니다. `core`의 지도 코드(`static-map.ts`·`map-zoom.ts`)와 `StaticMap.vue`에 있고 `모션.md` M4에 서술돼 있다. 줌·여백 토큰은 `design-tokens.ts`·`tokens.css` 어디에도 없다.
- 정적 지도 URL(`staticMapUrl()`)은 고정 `style=feature:poi|visibility:off`로 바탕 이미지만 요청하고 토큰을 읽지 않는다. 핀·선 색은 그 위에 얹는 SVG 덧그림과 상세 지도가 토큰에서 읽는다(1절).

### 6.2 열린 질문 5번(지도 핀 색 통일 여부)의 구현 현황

`README.md` 열린 질문 5번은 "지도 핀 색(파란 원 / 흰 원+파란 테두리 / 테마 색)"이다. 아직 민규가 정하지 않았고, 이 문서도 정하지 않는다(미확정이라 취소선을 긋지 않는다).

- **지금 구현(`web-vue/src/StaticMap.vue`에서 확인):** 번호 핀은 흰 원(`color.bg`)에 도보색(`color.route`) 3px 테두리이고, 고른 핀은 테두리가 `color.pick`(보라)이며 지름이 2px 커진다(반지름 12.5 → 13.5, 단위 보정 `u` 곱). 테마 색(관광지·맛집·카페)은 핀에 쓰지 않는다.
- **출처별 다름([`01_브리프_원칙.md`](01_브리프_원칙.md) 2.2):** D-052 방법 [D-052 제안]은 "파란 원", 시안 v2 5번·D-048 ⑫는 "흰 원 + 파란 테두리(노선도형)", `5_구현계획.md` V6 줄 [제안]과 `시각디자인` 스킬 [제안]은 "테마 색을 핀에". 지금 구현은 이 중 "흰 원 + 파란 테두리"에 가깝고, 고른 핀 보라 테두리는 어느 출처에도 없던 민규 2026-12-10 지시다.
- **남은 결정:** 핀 색을 테마 색으로 통일할지, 지금 모양을 확정할지는 민규 결정이다. 이 문서는 결정이 나면 6.1 표와 이 절만 고친다 [제안].


## 7. 모션 토큰 요약

토큰은 아래 5개다. 규칙·reduced-motion 대체는 [`모션.md`](모션.md)가 맡는다(M4 지도 이동·확대, 3절 reduced-motion 대체 규칙).

| TS 키 | CSS 변수 | 값 | 용도 | 근거 |
|---|---|---|---|---|
| `motion.focus` | `--motion-focus` | `800ms` | 카드·지도 번호·위치 초기화로 정적 지도 시점이 바뀔 때의 이동 시간 | [제안] |
| `motion.easing` | `--motion-easing` | `linear` | 같은 이동의 곡선(처음부터 끝까지 일정 속도, 상세 지도와 같음) | [제안] |
| `motion.fly` | `--motion-fly` | `600ms` | M8 확정 값 칩이 보정 패널에서 해당 구간 줄로 날아가는 시간(두 번째 칩은 80ms 늦게 출발) | 3-UI-A [제안] |
| `motion.settle` | `--motion-settle` | `240ms` | M8 칩이 닿은 뒤 값 교체 크로스페이드·강조 깜박임, 다음 구간으로 넘어가는 시간, M9 배너 높이 접힘 | 3-UI-A [제안] |
| `motion.flyEasing` | `--motion-fly-easing` | `cubic-bezier(0.2, 0, 0, 1)` | M8 칩 이동과 M9 접힘의 곡선(처음에 빠르고 끝에 부드럽게 멈춤) | 3-UI-A [제안] |

`모션.md` M1·M2·M3·M5·M6·M7의 시간·곡선은 아직 토큰이 아니다(`design-tokens.ts`의 움직임 토큰은 `motion.focus`·`motion.easing`과 M8·M9용 `motion.fly`·`motion.settle`·`motion.flyEasing`). 손으로 끌기·휠·핀치는 토큰과 무관하게 즉시 반영된다.

## 8. 토큰 변경·추가 절차

1. `core/src/design-tokens.ts`에서 값을 고치거나 키를 더한다(그룹 이름과 키가 CSS 변수 이름을 정한다). 글자색·배경 짝을 새로 쓰면 `TEXT_PAIRS`에도 더한다.
2. `web-vue/src/tokens.css`의 `:root`에 같은 이름·값을 맞춘다. 화면 파일에는 값을 직접 쓰지 않는다.
3. `core/test/design-tokens.test.ts`를 돌린다(`cd core` → `npm test`). 변수 이름·값 일치와 `TEXT_PAIRS` 대비 4.5:1이 자동으로 확인된다. 새 3:1 규칙이 필요하면 테스트를 더한다.
4. 이 문서(`foundations.md`)의 표와 3절 대비 표를 맞추고, 머리말 갱신일·버전과 [`README.md`](README.md) 표 줄, [`CHANGELOG.md`](CHANGELOG.md)에 한 줄을 적는다.

토큰 값이 제품 결정(방향·색·글꼴·기기)에 걸리면 먼저 민규가 정하고 `설계/결정기록.md`에 D-항목을 남긴 뒤 이 순서를 밟는다(`시각디자인` 스킬 작업 규칙).

### 대조 결과 (2026-12-10 작성 시점)

`design-tokens.ts`와 `tokens.css`의 변수 67개(P5 날짜별 색 6개 포함, 2026-12-10 구현)는 이름·값이 모두 같고(두 파일 직접 대조), 이 문서 표의 값과도 같다. 두 파일 사이 불일치는 없었다.
