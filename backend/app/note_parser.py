"""PS 입력 문장 읽기 — 후보를 고르기 전 키워드 규칙(비용 0, 결정적). 4_설계 정본 "1차 추천 규칙" PS.

정리된 note(contract.clean_note 뒤)에서 읽는다:
- range_hint: 'near'(근처만·도보권·한 동네) | 'far'(멀어도·근교·넓게) | None. 둘 다 나오면 None(모호).
- area_hint · start_hint · lodging_hint: 오사카 지명·역 사전(AREAS)의 코드(D-072 ④). 지명 뒤·앞 말로 역할을 나눈다
  ("난바에서 출발" = 출발지, "숙소가 신사이바시" = 숙소, 그 밖 = 지역). 역할마다 처음 나온 것 하나.
- must_visit_names: '꼭·반드시·무조건 … 가다/들르다', '… 필수' 앞뒤의 이름(최대 MUST_MAX개). P4가 우리 DB에서 찾는다.
- less_walking_hint: 걷기 싫음 True · 걷기 좋아함(반대 표현) False · 말 없음 None. AI 없음 대체·채점 힌트 보조용.
문장 vs 컨트롤(민규 A안, 2026-12-10): 사용자가 기본값에서 바꾼 컨트롤이 이기고, 기본값 그대로일 때만 문장 단서를 쓴다
(effective_range·effective_less_walking). rec_log에는 summary()의 코드·불린·개수만 남긴다(note 원문·이름은 남기지 않음).
"""
import re
from dataclasses import dataclass

# 오사카 주요 지명·역(D-072 ④). 코드 → 별칭(한국어·일본어·영문, 영문은 소문자로 비교). 같은 글자가 겹치면 긴 별칭이 이긴다
# ("신오사카역" ⊃ "오사카역").
AREAS: dict[str, tuple[str, ...]] = {
    "namba": ("난바", "なんば", "難波", "namba"),
    "umeda": ("우메다", "梅田", "umeda", "오사카역", "大阪駅", "기타신치", "北新地"),
    "shinsaibashi": ("신사이바시", "心斎橋", "shinsaibashi"),
    "dotonbori": ("도톤보리", "道頓堀", "dotonbori"),
    "nipponbashi": ("닛폰바시", "니혼바시", "日本橋", "덴덴타운", "でんでんタウン", "구로몬", "黒門"),
    "horie": ("호리에", "堀江", "아메리카무라", "아메무라", "アメ村"),
    "tennoji": ("텐노지", "덴노지", "天王寺", "아베노", "あべの", "하루카스"),
    "shinsekai": ("신세카이", "新世界", "츠텐카쿠", "쓰텐카쿠", "通天閣"),
    "osaka_castle": ("오사카성", "오사카 성", "大阪城", "모리노미야", "森ノ宮"),
    "kyobashi": ("교바시", "京橋"),
    "tsuruhashi": ("츠루하시", "쓰루하시", "鶴橋"),
    "nakazakicho": ("나카자키초", "나카자키쵸", "中崎町"),
    "honmachi": ("혼마치", "本町"),
    "kitahama": ("기타하마", "北浜", "나카노시마", "中之島", "요도야바시", "淀屋橋"),
    "shin_osaka": ("신오사카", "新大阪"),
    "bay": ("덴포잔", "텐포잔", "天保山", "가이유칸", "海遊館", "베이에어리어", "베이 에어리어"),
    "usj": ("유니버설", "usj", "유에스제이"),
}
AREA_NAME_KO = {code: names[0] for code, names in AREAS.items()}
# P4 출발점 대표 좌표(위도, 경도): 그 지명의 대표 역·광장(역 fixture·공개 지도 기준, 구글 캐시 좌표 아님).
# namba·umeda는 도시 출발 지점(city.start_points)이 있으면 그 값이 우선한다(recommend.start_point)
AREA_COORDS: dict[str, tuple[float, float]] = {
    "namba": (34.6664, 135.5010),         # 난바역
    "umeda": (34.7025, 135.4959),         # 오사카·우메다역
    "shinsaibashi": (34.6751, 135.5007),  # 신사이바시역
    "dotonbori": (34.6687, 135.5013),     # 도톤보리(에비스바시)
    "nipponbashi": (34.6665, 135.5065),   # 닛폰바시역
    "horie": (34.6727, 135.4961),         # 요쓰바시역(아메리카무라·호리에)
    "tennoji": (34.6466, 135.5135),       # 텐노지역
    "shinsekai": (34.6525, 135.5063),     # 츠텐카쿠
    "osaka_castle": (34.6873, 135.5262),  # 오사카성 천수각
    "kyobashi": (34.6967, 135.5340),      # 교바시역
    "tsuruhashi": (34.6655, 135.5300),    # 츠루하시역
    "nakazakicho": (34.7071, 135.5050),   # 나카자키초역
    "honmachi": (34.6823, 135.4980),      # 혼마치역
    "kitahama": (34.6920, 135.5040),      # 기타하마·요도야바시(나카노시마)
    "shin_osaka": (34.7334, 135.5001),    # 신오사카역
    "bay": (34.6545, 135.4310),           # 오사카코역(가이유칸·덴포잔)
    "usj": (34.6667, 135.4352),           # 유니버설시티역
}
MUST_MAX = 3

_ALIASES = [(a.casefold(), code) for code, names in AREAS.items() for a in names]

# 지명 바로 뒤(after)·앞(before) 말로 역할을 정한다
# 숙소 낱말: 구어체·영문("에어비앤비가 신사이바시쪽"·"난바역앞 비지니스호텔"·"namba hotel")
_LODGING_WORD = r"(?:숙소|(?:비즈니스|비지니스)?\s?호텔|hotel|호스텔|료칸|민박|에어비앤비|airbnb|숙박)"
_LODGING_AFTER = re.compile(r"\s?역?\s?(?:앞|쪽|근처|부근|주변)?\s?(?:에|에서)?\s?(?:" + _LODGING_WORD + r"|묵|머물|게스트)")
_LODGING_BEFORE = re.compile(_LODGING_WORD + r"(?:는|은|가|이)?\s?(?:는|가)?\s?$")
_START_AFTER = re.compile(r"\s?역?\s?(?:(?:에서|부터|에서부터)\s?(?:출발|시작)|출발|(?:에서\s?)?부터"
                          r"|도착(?:하자마자)?\s?(?:시작|출발))")
_START_BEFORE = re.compile(r"출발(?:지|점)?(?:는|은|이|가)?\s?$")
_AREA_NEAR_AFTER = re.compile(r"\s?역?\s?(?:근처|주변|일대)?\s?(?:위주|중심)")

_NEAR = re.compile(
    r"(?:근처|주변|부근)(?:에서)?\s?만|도보권|걸어서\s?(?:갈|다닐)\s?수\s?있는|(?<![가-힣])한\s?동네|동네\s?위주"
    r"|가까운\s?(?:곳|데)\s?(?:만|위주)|(?:근처|주변|일대)\s?(?:위주|중심)"
    r"|멀리\s?(?:는\s?)?(?:안|못|가기\s?싫|가고\s?싶지\s?않|나가기\s?싫)|이동(?:은|을)?\s?(?:적게|최소|짧게)")
_FAR = re.compile(
    r"멀어도\s?(?:괜찮|돼|되|상관|좋)|멀리(?:까지)?\s?(?:가도|나가도)\s?(?:괜찮|돼|되|좋|상관)"
    r"|멀리\s?(?:가고|나가고)\s?싶|근교|교외|외곽|(?:넓게|여기저기|이곳저곳)\s?(?:다니|다녀|돌|둘러|가|구경)")
# near·far 단서는 같은 구절에 부정어가 없을 때만 쓴다(대칭). 부정 표현을 하나씩 나열하지 않고 부정어가 있으면 그 구절의 단서를
# 버린다("근교는 말고"·"근교까지 가기 싫어요"·"근처만 말고", 이중 부정 "근교는 싫진 않아요"도 컨트롤을 따름) — 잘못 넓히거나
# 좁히는 것보다 컨트롤 값이 안전하다. 구절은 문장부호·"-는데/-은데/-지만/-면서" 앞, "말고" 뒤, 문장 끝 "요 " 뒤,
# 부정 서술어+연결어미("싫고·빼고·별로고·않고·제외하고·안 가고·싫어서·별로라서·않아서") 뒤에서 나눈다("근처만 말고 | 넓게
# 다니고 싶어요" = far, "근처만 돌래요 | 사람 많은 곳은 싫어요" = near, "혼잡한 곳은 싫고 | 근교까지 넓게" = far). 아무
# "-고"·"-어서"에서나 나누지는 않는다("근교 가고 그러진 않아요"·"걸어서 갈 수 있는"이 갈라짐). 단서 자체의 부정
# ("멀리는 안 가요" = near)과 걷기 표현의 부정("걷기 싫어요")은 범위 부정이 아니라 빼고 본다. '안'·'못'은 낱말 첫 글자일
# 때만("편안한"·"연못"은 아님), '안'으로 시작하는 흔한 낱말(안전·안내·안에서·안쪽·안심)은 빼고.
_CLAUSE_SPLIT = re.compile(
    r"[.,!?~;\n]|[는은]데|지만|면서|(?<=말고)|(?<=요)\s"
    r"|(?:(?<=싫고)|(?<=빼고)|(?<=별로고)|(?<=않고)|(?<=제외하고)|(?<=안 가고)|(?<=안가고)"
    r"|(?<=싫어서)|(?<=별로라서)|(?<=별로여서)|(?<=않아서))\s+")
_NEG = re.compile(r"(?<![가-힣])(?:안(?![전내에쪽심녕])|못)|않|말고|마세|싫|빼|제외|별로")

_ADV = r"(?:너무|정말|진짜|완전|좀|많이|별로)?\s?"
_WALK_NOUN = r"걷(?:기|는\s?(?:거|게|건|걸|것))\s?(?:가|은|는|이|를|을|도)?\s?"
_NOT = r"(?:하?(?:지|진)\s?않|하?(?:지|진)\s?못)"  # 뒤에 붙는 부정
# 부정된 표현은 뜻이 뒤집힌다: "걷는 건 좋아하지 않아요" = 걷기 싫음, "걷기 별로 안 힘들어요" = 걷기 괜찮음
_WALK_POS_NOT = re.compile(_WALK_NOUN + _ADV + r"(?:안\s?(?:좋아|즐기)|(?:좋아|즐기|괜찮)" + _NOT + ")")
_WALK_NEG_NOT = re.compile(_WALK_NOUN + _ADV + r"(?:안\s?(?:싫|힘들|어렵)|(?:싫|힘들|어렵)" + _NOT + ")")
_WALK_POS = re.compile(
    _WALK_NOUN + _ADV + r"(?:좋아|좋음|괜찮|즐기|자신)"
    r"|(?:많이|오래)\s?걸어도\s?(?:괜찮|돼|되|좋|상관)|산책\s?(?:을\s?)?(?:좋아|좋음)|뚜벅이")
_WALK_NEG = re.compile(
    _WALK_NOUN + _ADV + r"(?:싫|힘들|귀찮|부담|어렵|별로|적게|최소|조금만)"
    r"|(?:덜|적게|조금만|최소한(?:으로)?|많이\s?안|많이\s?못|오래\s?못|오래\s?안)\s?(?:걷|걸)"
    r"|걷기(?:는|를)?\s?(?:적게|최소|조금)|걷지\s?않|도보\s?(?:최소|적게)"
    r"|(?:무릎|(?:(?<![가-힣])|(?<=[왼른양손두]))(?:다리|발(?:목|바닥)?|허리))(?:가|이|도)?\s?(?:아프|아파|아픈|안\s?좋|불편)"
    r"|(?:오래|많이|\d+\s?분\s?(?:이상|넘게|초과))\s?걸으면\s?(?:힘들|아프|아파|무리|지쳐|싫)"
    r"|오래\s?걷는\s?(?:거|건|게|것)(?:은|는|이)?\s?(?:무리|힘들|싫)|저질\s?체력|체력(?:이)?\s?(?:약|부족|없)"
    r"|유모차|휠체어|거동")  # '발'은 낱말 첫 글자(또는 왼·오른·양·손·두)일 때만: "출발이 불편"·"개발이 불편"은 아님

_PARTICLE = r"(?:은|는|을|를|에서는|에서|에는|에|도|만|이랑|랑|하고)?"
# 동사 뒤에 '~만한'이 오면("꼭 가볼만한 곳"·"방문할만한"·"먹을만한") 특정 장소가 아니라 일반 표현이라 뺀다
# ("가야만한다" = 꼭 가야 한다는 막지 않음)
_MUST_VERB = r"(?:가|들르|들러|들리|넣|보|방문|먹|타)(?![가-힣]{0,2}\s?만한(?<!야만한))"
_MUST_BEFORE = re.compile(r"(?<!\S)(\S+?)" + _PARTICLE + r"\s?(?:꼭|반드시|무조건)\s?" + _MUST_VERB)
_MUST_AFTER = re.compile(r"(?:꼭|반드시|무조건)\s(?!" + _MUST_VERB + r")(\S+?)" + _PARTICLE + r"\s" + _MUST_VERB)
# 연결어미·부사격으로 끝나는 말은 장소 이름이 아니다("처음이라 꼭"·"피곤해서 꼭")
_MUST_BAD_END = re.compile(r"(?:이라|라서|해서|인데|지만|니까|이면|으면|하고|처럼|보다)$")
_MUST_REQUIRED = re.compile(r"(?<!\S)(\S+?)" + _PARTICLE + r"\s?필수")
_MUST_STOP = {"카페", "맛집", "관광지", "관광", "쇼핑", "술집", "야경", "밥", "점심", "저녁", "디저트", "거기", "여기",
              "그곳", "이곳", "여긴", "거긴", "이건", "그건", "근교", "같이", "함께", "다", "가족", "아이", "엄마", "아빠",
              "부모님", "친구", "애인", "혼자", "한번", "한 번", "라멘", "백화점", "시장", "온천",
              "맛집골목", "골목", "거리", "동네", "곳", "가게", "식당", "노포", "현지", "로컬",
              "구경", "산책", "식사", "휴식", "체크인"}
# 여러 이름을 잇는 말("오사카성이랑 구로몬 시장은 꼭"·"A와 B는 꼭"). '하고'는 뺀다("체크아웃하고"·"도착하고"는 동사)
_MUST_JOINERS = ("이랑", "랑", "와", "과")
# 이름으로 보는 낱말 = 어미·조사가 붙지 않은 맨 명사("여행이고,"·"있어서,"·"날엔,"·"유명한"·"가면"은 아님).
# 지명 끝에 오는 글자(우메다·시텐노지의 다·지, 겐로쿠엔·오모테산도·오사카만의 엔·도·만)는 넣지 않고, '엔'·'도'는
# 시간·사람 말 뒤일 때만("둘째 날엔"·"아침엔"·"나도")
_NOT_BARE = re.compile(r"(?:고|서|면|데|요|며|은|는|을|를|에|한|던|게|랑|(?:날|때|늘|일|침|녁)엔|(?:나|저|우리|너)도)$")
# 마지막 낱말이 이런 장소 종류면 앞 맨 명사와 붙여 한 이름으로("구로몬 시장"·"한큐 백화점"). "현지 시장"·"노천 온천"은 아님
_MUST_PLACE_TYPE = {"시장", "백화점", "온천", "거리", "골목"}
# 일반 꾸밈말·일반 명사 + 장소 종류("해산물 시장"·"새로운 시장")는 특정 장소가 아니다
_MUST_PLACE_MOD = {"노천", "재래", "전통", "수산", "야시장", "아침", "새벽", "해산물", "수산물", "생선", "먹거리", "음식",
                   "길거리", "로컬", "현지", "대형", "유명", "인기", "근처", "동네", "옛날", "일본", "기념품", "쇼핑", "맛집",
                   "큰", "작은", "새", "예쁜", "좋은"}
_MUST_ADJ_END = re.compile(r"(?:운|된|쁜|은|는|진|한|던|ㄴ)$")  # "새로운"·"오래된" 같은 꾸밈말
# 함께 가는 사람("부모님이랑 오사카성은 꼭")은 이름이 아니다
# '들'(친구들·아이들)·'님'(어머님·선생님)으로 끝나는 말도 사람(_companion)
_MUST_COMPANION = {"부모님", "가족", "엄마", "아빠", "친구", "남자친구", "여자친구", "남친", "여친", "아내", "남편", "와이프",
                   "아이", "애들", "동생", "남동생", "여동생", "언니", "누나", "형", "오빠", "할머니", "할아버지", "부부",
                   "커플", "혼자", "같이", "함께", "부모", "어머니", "아버지", "아들", "딸", "동료", "직장동료", "회사동료",
                   "조카", "손주", "아기", "애기", "사촌", "이모", "고모", "삼촌", "외삼촌", "일행", "지인", "연인", "신랑",
                   "신부", "선배", "후배", "장모", "장인", "시어머니", "시아버지", "시부모", "처가", "시댁", "자녀", "애인"}
_MUST_SEG_END = re.compile(r"[.!?\n。！？]")
MUST_PHRASE_WORDS = 4  # 소개 옮겨 적기 검사에서 뺄 꼭 갈 곳 이름 부분(표시 앞 맨 명사 낱말 수, recommend.echoes_note)
MUST_PHRASE_CHARS = 20  # [제안] 그 이름 부분의 공백 뺀 글자 상한. 넘으면 빼지 않는다(띄어쓰기 없는 주입 문장이 이름에 붙은 경우)
_LIST_SEP = re.compile(r"[,，、·/]")
# 지명 역할 제외(부정 구절): 지명 바로 뒤 짧은 범위에 걸린 제외 표현("난바 말고"·"도톤보리는 … 패스"·"오사카성은 … 빼고")
# '패스'는 승차권("주유패스"·"주유 패스"·"1일 패스로")이 아닐 때만(낱말 첫머리 또는 조사 바로 뒤 — "도톤보리는패스"),
# '안 가'는 "안 가본·가 본 곳"(가 보지 않은 곳)이 아닐 때만
_PLACE_NEG = re.compile(r"말고|빼고|제외|(?:(?<![가-힣])|(?<=[는은도만]))(?<!일 )(?<!데이 )(?<!주유 )(?<!간사이 )"
                        r"(?<!어메이징 )패스(?![로를권가이은는도])|(?<![가-힣])안\s?가(?!\s?(?:본|봤|보))|싫")
_PLACE_NEG_SPLIT = re.compile(r"[.,!?~;\n]|[는은건인던]데|지만|면서|(?<=말고)|(?<=빼고)|(?<=요)\s")
PLACE_NEG_WINDOW = 14  # [제안] 지명 끝에서 이 글자 수 안의 제외 표현만 그 지명에 걸린 것으로 본다


@dataclass(frozen=True)
class NoteHints:
    range_hint: str | None = None
    area_hint: str | None = None
    start_hint: str | None = None
    lodging_hint: str | None = None
    must_visit_names: tuple[str, ...] = ()
    less_walking_hint: bool | None = None
    areas: tuple[str, ...] = ()  # 나온 지명 코드 전부(역할 무관, 처음 나온 순). near를 쓸지 판단용, summary에는 넣지 않음

    def summary(self) -> dict:
        """rec_log.meta용: 코드·불린·개수만(note 원문·꼭 갈 곳 이름은 남기지 않음)."""
        return {"range": self.range_hint, "area": self.area_hint, "start": self.start_hint,
                "lodging": self.lodging_hint, "must_visit": len(self.must_visit_names),
                "less_walking": self.less_walking_hint}


def _areas(text: str) -> list[tuple[int, int, str]]:
    """겹치지 않는 지명 (시작, 끝, 코드), 앞에서부터. 겹치면 앞에서 시작한 것, 같은 자리면 긴 것("신오사카역" ⊃ "오사카역")."""
    found = sorted(((m.start(), -len(alias), code) for alias, code in _ALIASES
                    for m in re.finditer(re.escape(alias), text)))
    taken: list[tuple[int, int, str]] = []
    for s, neg_len, code in found:
        if not taken or s >= taken[-1][1]:
            taken.append((s, s - neg_len, code))
    return taken


def _blank(text: str, pattern: re.Pattern) -> tuple[str, bool]:
    """pattern이 맞은 곳을 공백으로 지운 글과 맞았는지."""
    found = False

    def sub(m: re.Match) -> str:
        nonlocal found
        found = True
        return " " * len(m.group(0))
    return pattern.sub(sub, text), found


def _clauses(text: str) -> list[tuple[int, int]]:
    """구절 (시작, 끝) — _CLAUSE_SPLIT에서 나눈다."""
    spans, s = [], 0
    for m in _CLAUSE_SPLIT.finditer(text):
        spans.append((s, m.start()))
        s = m.end()
    return [*spans, (s, len(text))]


def _negated(text: str, s: int, e: int, cue: list[tuple[int, int]], walk: list[tuple[int, int]]) -> bool:
    """구절 text[s:e]에서 단서(cue)·걷기 표현(walk)을 지운 나머지에 부정어가 있는지."""
    seg = list(text[s:e])
    for a, b in cue + walk:
        seg[a - s:b - s] = " " * (b - a)
    return bool(_NEG.search("".join(seg)))


def _range(text: str, areas: list[tuple[int, int, str]]) -> str | None:
    near = far = False
    for s, e in _clauses(text):
        walk = [m.span() for p in (_WALK_POS_NOT, _WALK_NEG_NOT, _WALK_POS, _WALK_NEG) for m in p.finditer(text, s, e)]
        near_cue = [m.span() for m in _NEAR.finditer(text, s, e)] + [
            (a, m.end()) for _, a, _ in areas if s <= a <= e and (m := _AREA_NEAR_AFTER.match(text, a, e))]
        far_cue = [m.span() for m in _FAR.finditer(text, s, e)]
        near = near or bool(near_cue) and not _negated(text, s, e, near_cue, walk)
        far = far or bool(far_cue) and not _negated(text, s, e, far_cue, walk)
    return None if near == far else "near" if near else "far"


def _less_walking(text: str) -> bool | None:
    rest, neg = _blank(text, _WALK_POS_NOT)   # 부정된 '좋아함' = 싫음
    rest, pos = _blank(rest, _WALK_NEG_NOT)   # 부정된 '싫음' = 괜찮음
    rest, pos2 = _blank(rest, _WALK_POS)
    pos = pos or pos2
    neg = neg or bool(_WALK_NEG.search(rest))
    if pos and neg:
        return None  # "걷는 건 좋아하는데 다리가 아파" 같은 모호한 문장은 컨트롤을 따른다
    return False if pos else True if neg else None


def _companion(word: str) -> bool:
    return word in _MUST_COMPANION or len(word) >= 2 and word[-1] in "들님"


def _noun(word: str) -> bool:
    """이름이 될 수 있는 낱말(일반어·사람·표시 낱말·쉼표 붙은 말 아님, 2자 이상). 어미·조사 검사는 하지 않는다."""
    return (len(word) >= 2 and word not in _MUST_STOP and not _companion(word) and not _LIST_SEP.search(word)
            and word not in ("필수", "반드시", "무조건"))  # "A 필수, B 필수"의 앞 표시 낱말은 이름이 아님


def _bare(word: str) -> bool:
    return _noun(word) and not _NOT_BARE.search(word)


def _has_batchim(ch: str) -> bool:
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _join_stem(word: str) -> str | None:
    """'오사카성이랑'·'난바랑'·'가이유칸과' → 앞 이름. '이랑'은 받침 뒤, '랑'은 모음 뒤라 '마루이랑'은 '마루이'.
    잇는 말 앞에는 조사가 오지 않으므로 맨 명사 검사(_NOT_BARE) 없이 본다('가와고에랑'). '형이랑'은 '형'(1자)이라 아님."""
    for j in _MUST_JOINERS:
        if word.endswith(j):
            stem = word[:-len(j)]
            if j == "이랑" and stem and "가" <= stem[-1] <= "힣" and not _has_batchim(stem[-1]):
                stem = word[:-1]  # 모음 뒤 '랑'
            return stem if _noun(stem) or stem in _MUST_PLACE_TYPE else None  # "구로몬 시장이랑"은 다음 바퀴에서 붙임
    return None


def _list_head(words: list[str], i: int) -> bool:
    """words[i]가 목록의 한 항목인지: 그 앞(맨 명사 덩어리 앞)이 문장 처음이거나 목록 잇는 말이어야 한다
    ("숙소는 난바, 오사카성은 꼭"의 '난바'는 구절이라 아님). 숫자가 든 말("3박4일")도 아님."""
    if re.search(r"\d", words[i]):
        return False
    k = i
    while k > 0 and _bare(words[k - 1]):
        k -= 1
    return k == 0 or words[k - 1] in (",", "및", "그리고") or _join_stem(words[k - 1]) is not None


def _place_merge(word: str) -> bool:
    """장소 종류 낱말 앞에 붙여 한 이름으로 볼 말인지("구로몬"·"한큐"는 예, "해산물"·"새로운"은 아님)."""
    return _bare(word) and word not in _MUST_PLACE_MOD and not _MUST_ADJ_END.search(word)


def _names_before(prefix: str, last: str) -> list[str]:
    """꼭 갈 곳 표시 바로 앞 이름 last와, 그 앞에 '이랑·랑·와·과'(낱말 끝)나 '쉼표·및·그리고'로 이어진 맨 명사 이름들
    (문장 안에서만, 앞→뒤 순). 장소 종류 낱말(시장 등)은 앞 맨 명사와 붙이고, 함께 가는 사람은 뺀다."""
    words = re.sub(r"\s*[,，、·/]\s*", " , ", _MUST_SEG_END.split(prefix)[-1]).split()
    names, item = [], last
    while True:
        if item in _MUST_PLACE_TYPE and words and _place_merge(words[-1]):
            item = f"{words.pop()} {item}"
        names.append(item)
        if words and words[-1] in (",", "및", "그리고") and len(words) >= 2 \
                and (_bare(words[-2]) or words[-2] in _MUST_PLACE_TYPE) and _list_head(words, len(words) - 2):
            words.pop()
            item = words.pop()
        elif words and (stem := _join_stem(words[-1])):
            words.pop()
            item = stem
        else:
            break
    return [n for n in reversed(names) if not _companion(n)]


def _must_found(note: str) -> list[tuple[str, str]]:
    """(이름, 이름 부분) 문장 순서. 이름 부분 = 표시 바로 앞 이름이면 그 앞에 이어진 맨 명사까지(합계 최대
    MUST_PHRASE_WORDS낱말, "우메다 스카이 빌딩 공중정원"), 그 밖에는 이름 자체. 이름이 아닌 말(짧음·일반어·연결어미)은 뺀다."""
    found = []
    for pat in (_MUST_BEFORE, _MUST_REQUIRED):
        for m in pat.finditer(note):
            prefix, last = note[:m.start(1)], m.group(1).strip(",.!?~·")
            *head, last = _LIST_SEP.split(last)  # 띄어쓰기 없는 목록 "오사카성,도톤보리는 꼭"
            prefix += "".join(f" {h} ," for h in head)
            names = _names_before(prefix, last)
            run, words = [last], _MUST_SEG_END.split(prefix)[-1].split()
            while words and len(run) < MUST_PHRASE_WORDS and _bare(words[-1]):
                run.insert(0, words.pop())
            own = names and (names[-1] == last or names[-1].endswith(" " + last))  # 마지막이 사람이면 앞 이름에 붙이지 않음
            found += [(m.start(1), k, n, " ".join(run) if own and k == len(names) - 1 else n)
                      for k, n in enumerate(names)]
    found += [(m.start(1), 0, n, n) for m in _MUST_AFTER.finditer(note) for n in [m.group(1).strip(",.!?~·")]]
    return [(n, ph) for _, _, n, ph in sorted(found)
            if len(n) >= 2 and n not in _MUST_STOP and not _MUST_BAD_END.search(n)]


def must_phrases(note: str) -> list[str]:
    """꼭 갈 곳 이름 부분(_must_found). 소개가 메모의 장소 이름을 그대로 써도 '메모 옮겨 적기'로 보지 않게
    recommend.echoes_note가 뺀다(ps-5 실제 확인: '우메다 스카이 빌딩 공중정원은 꼭'). 꼭 갈 곳으로 읽은 이름만이라
    어미·조사가 붙은 말(주입 문장)은 빠져나가지 않는다."""
    return [ph for _, ph in _must_found(note) if len(ph.replace(" ", "")) <= MUST_PHRASE_CHARS]


def _must_visit(note: str) -> tuple[str, ...]:
    """문장에 나온 순서대로(패턴 순서가 아니라) 최대 MUST_MAX개 — 뒤 이름이 앞 이름을 밀어내지 않게.
    표시 앞에 여러 이름이 이어지면 모두(_names_before)."""
    names: list[str] = []
    for name, _ in _must_found(note):
        if name not in names:
            names.append(name)
    return tuple(names[:MUST_MAX])


def _place_negated(text: str, e: int, nxt: int) -> bool:
    """지명(끝 e) 뒤, 다음 지명(nxt)·구절 끝·PLACE_NEG_WINDOW 안에 제외 표현이 있는지(걷기 표현 속 '싫'은 빼고)."""
    end = min(nxt, e + PLACE_NEG_WINDOW, len(text))
    if m := _PLACE_NEG_SPLIT.search(text, e, end):
        end = m.end() if m.start() == m.end() else m.start()
    seg = text[e:end]
    for p in (_WALK_POS_NOT, _WALK_NEG_NOT, _WALK_POS, _WALK_NEG):
        seg = _blank(seg, p)[0]
    return bool(_PLACE_NEG.search(seg))


def parse(note: str | None) -> NoteHints:
    """정리된 note → 단서. note가 없으면 모두 비어 있음(PS 전과 같은 동작)."""
    if not note:
        return NoteHints()
    text = note.casefold()  # 영문 별칭 비교용(한글·일본어는 그대로)
    areas = _areas(text)
    roles: dict[str, str] = {}
    for n, (s, e, code) in enumerate(areas):
        # 제외한 지명("난바 말고 텐노지")은 역할로 쓰지 않는다(areas에는 남김 — effective_range는 보수적으로 컨트롤)
        if _place_negated(text, e, areas[n + 1][0] if n + 1 < len(areas) else len(text)):
            continue
        before = text[max(0, s - 12):s]
        if _LODGING_AFTER.match(text, e) or _LODGING_BEFORE.search(before):
            role = "lodging"
        elif _START_AFTER.match(text, e) or _START_BEFORE.search(before):
            role = "start"
        else:
            role = "area"
        roles.setdefault(role, code)
    return NoteHints(range_hint=_range(text, areas), area_hint=roles.get("area"), start_hint=roles.get("start"),
                     lodging_hint=roles.get("lodging"), must_visit_names=_must_visit(note),
                     less_walking_hint=_less_walking(text), areas=tuple(dict.fromkeys(c for _, _, c in areas)))


def effective_range(control: str, hints: NoteHints, start_point: str | None = None) -> str:
    """A안: 이동 범위 컨트롤이 기본값('city')일 때만 문장의 near·far를 쓴다.
    near는 출발점 둘레 반경이라, 문장에 출발점이 아닌 지명이 하나라도 있으면(지역·출발지·숙소, 가지 않겠다는 곳도 포함 —
    보수적으로 컨트롤) 쓰지 않는다("난바에서 출발, 우메다 근처만"·"난바랑 우메다 근처만"이면 우메다가 빠지는 반대 결과가 됨).
    P4: 문장에 출발지가 없으면 숙소·near 지역이 출발점이 되므로(recommend.note_start) "우메다 위주로"·"숙소가 신사이바시라
    그 근처 위주로"는 그 지역 둘레 near가 된다."""
    if control != "city" or hints.range_hint not in ("near", "far"):
        return control
    if hints.range_hint == "near" and any(code != start_point for code in hints.areas):
        return control
    return hints.range_hint


def effective_less_walking(control: bool, keyword: bool | None, llm: bool | None = None) -> bool:
    """A안: 걷기 적게 컨트롤이 켜져 있으면 그대로(True). 꺼져(기본값) 있으면 문장 단서 — 채점 힌트(llm)가 있으면 그것,
    없으면 키워드 규칙. 단서가 없으면 False."""
    if control:
        return True
    return bool(llm if llm is not None else keyword)
