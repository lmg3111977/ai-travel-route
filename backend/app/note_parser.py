"""PS 입력 문장 읽기 — 후보를 고르기 전 키워드 규칙(비용 0, 결정적). 4_설계 정본 "1차 추천 규칙" PS.

정리된 note(contract.clean_note 뒤)에서 읽는다:
- range_hint: 'near'(근처만·도보권·한 동네) | 'far'(멀어도·근교·넓게) | None. 둘 다 나오면 None(모호).
- area_hint · start_hint · lodging_hint: 그 도시 지명·역 사전(areas_for(city), 오사카 = AREAS, 도쿄 = TOKYO_AREAS)의 코드(D-072 ④). 지명 뒤·앞 말로 역할을 나눈다
  ("난바에서 출발" = 출발지, "숙소가 신사이바시" = 숙소, 그 밖 = 지역). 역할마다 처음 나온 것 하나.
- must_visit_names: '꼭·반드시·무조건 … 가다/들르다', '… 필수' 앞뒤의 이름(최대 MUST_MAX개). P4가 도시 장소 사전(PlaceNames)으로
  다시 읽어(이어진 이름은 사전에 있을 때만, must_visit) 우리 DB에서 찾는다.
- less_walking_hint: 걷기 싫음 True · 걷기 좋아함(반대 표현) False · 말 없음 None. AI 없음 대체·채점 힌트 보조용.
문장 vs 컨트롤(민규 A안, 2026-12-10): 사용자가 기본값에서 바꾼 컨트롤이 이기고, 기본값 그대로일 때만 문장 단서를 쓴다
(effective_range·effective_less_walking). rec_log에는 summary()의 코드·불린·개수만 남긴다(note 원문·이름은 남기지 않음).
"""
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache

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
# 3차 T1-2(D-060 ⑤) [제안] 도쿄 주요 거점(23구 중심 + 기치조지). 코드는 도시 사이에 겹치지 않는다(채점 hints.start가 코드만 받음).
# "도쿄" 한 단어는 넣지 않는다("도쿄 여행"이 도쿄역이 되지 않게). 도시 출발 지점(ingest_common.CITIES["tokyo"]) 4곳 포함.
# 다른 도시와 겹치는 별칭(니혼바시·日本橋 = 오사카 닛폰바시)은 여러 도시를 함께 읽을 때만 무시한다(parse의 trip_cities)
TOKYO_AREAS: dict[str, tuple[str, ...]] = {
    "shinjuku": ("신주쿠", "新宿", "shinjuku"),
    "shibuya": ("시부야", "渋谷", "shibuya"),
    "tokyo": ("도쿄역", "東京駅", "tokyo station", "마루노우치", "丸の内"),
    "asakusa": ("아사쿠사", "浅草", "asakusa", "센소지", "浅草寺"),
    "ginza": ("긴자", "銀座", "ginza", "유라쿠초", "有楽町"),
    "ueno": ("우에노", "上野", "ueno", "아메요코", "アメ横"),
    "harajuku": ("하라주쿠", "原宿", "harajuku", "오모테산도", "表参道"),
    "roppongi": ("롯폰기", "六本木", "roppongi"),
    "akihabara": ("아키하바라", "秋葉原", "akihabara", "아키바"),
    "ikebukuro": ("이케부쿠로", "池袋", "ikebukuro"),
    "odaiba": ("오다이바", "お台場", "odaiba"),
    "ebisu": ("에비스", "恵比寿", "ebisu"),
    "shimokitazawa": ("시모키타자와", "下北沢", "shimokitazawa", "시모키타"),
    "tsukiji": ("츠키지", "쓰키지", "築地", "tsukiji"),
    "ryogoku": ("료고쿠", "両国", "ryogoku"),
    "oshiage": ("오시아게", "押上", "스카이트리", "スカイツリー"),
    "nihonbashi": ("니혼바시", "日本橋", "nihonbashi"),
    "kichijoji": ("기치조지", "吉祥寺", "kichijoji"),
}
TOKYO_AREA_COORDS: dict[str, tuple[float, float]] = {  # 대표 역·광장(공개 지도 기준 대략값, 구글 값 아님)
    "shinjuku": (35.6896, 139.7006),       # 신주쿠역(도시 출발 지점과 같음)
    "shibuya": (35.6580, 139.7016),        # 시부야역
    "tokyo": (35.6812, 139.7671),          # 도쿄역
    "asakusa": (35.7148, 139.7967),        # 아사쿠사역
    "ginza": (35.6717, 139.7650),          # 긴자역
    "ueno": (35.7138, 139.7773),           # 우에노역
    "harajuku": (35.6702, 139.7027),       # 하라주쿠역
    "roppongi": (35.6628, 139.7314),       # 롯폰기역
    "akihabara": (35.6984, 139.7731),      # 아키하바라역
    "ikebukuro": (35.7295, 139.7109),      # 이케부쿠로역
    "odaiba": (35.6300, 139.7788),         # 오다이바카이힌코엔역
    "ebisu": (35.6467, 139.7101),          # 에비스역
    "shimokitazawa": (35.6616, 139.6681),  # 시모키타자와역
    "tsukiji": (35.6655, 139.7707),        # 츠키지 장외시장
    "ryogoku": (35.6962, 139.7930),        # 료고쿠역
    "oshiage": (35.7101, 139.8107),        # 오시아게역(스카이트리)
    "nihonbashi": (35.6820, 139.7740),     # 니혼바시역
    "kichijoji": (35.7033, 139.5797),      # 기치조지역
}
# D-085 일본 전국 거점 46곳(seed/cities.json): 도시당 출발 지점 1곳(대표역 등)의 이름 사전. 이름 [0] = 화면·응답에 보이는 한국어 이름
# (국립국어원 일본어 표기법, 설계/참고자료/딥리서치/reports/일본 전국 지역 묶음.md 표의 대표역 표기). 도시 이름과 같은 역은 "도쿄역"처럼
# "역"을 붙이고 별칭에도 도시 이름 낱말을 넣지 않는다("삿포로 여행"이 삿포로역 지명 단서가 되지 않게). 좌표는 city.start_points가 정본
NATIONWIDE_AREAS: dict[str, dict[str, tuple[str, ...]]] = {
    "sapporo": {"sapporo": ("삿포로역", "札幌駅", "sapporo station")},
    "hakodate": {"hakodate": ("하코다테역", "函館駅", "hakodate station")},
    "asahikawa": {"asahikawa": ("아사히카와역", "旭川駅", "asahikawa station")},
    "kushiro": {"kushiro": ("구시로역", "釧路駅", "kushiro station")},
    "obihiro": {"obihiro": ("오비히로역", "帯広駅", "obihiro station")},
    "abashiri": {"abashiri": ("아바시리역", "網走駅", "abashiri station")},
    "sendai": {"sendai": ("센다이역", "仙台駅", "sendai station")},
    "yamagata": {"yamagata": ("야마가타역", "山形駅", "yamagata station")},
    "aomori": {"aomori": ("아오모리역", "青森駅", "aomori station")},
    "morioka": {"morioka": ("모리오카역", "盛岡駅", "morioka station")},
    "akita": {"akita": ("아키타역", "秋田駅", "akita station")},
    "aizuwakamatsu": {"aizuwakamatsu": ("아이즈와카마쓰역", "会津若松駅", "aizuwakamatsu station")},
    "yokohama": {"yokohama": ("요코하마역", "横浜駅", "yokohama station")},
    "hakone": {"hakone_yumoto": ("하코네유모토역", "하코네유모토", "箱根湯本", "hakone-yumoto", "hakone yumoto")},
    "kawaguchiko": {"kawaguchiko": ("가와구치코역", "가와구치코", "河口湖", "kawaguchiko")},
    "nikko": {"tobu_nikko": ("도부닛코역", "도부닛코", "東武日光", "tobu-nikko", "tobu nikko")},
    "mito": {"mito": ("미토역", "水戸駅", "mito station")},
    "takasaki": {"takasaki": ("다카사키역", "高崎駅", "takasaki station")},
    "kusatsu": {"kusatsu_onsen": ("구사쓰온천 버스터미널", "구사쓰 온천 버스터미널", "草津温泉バスターミナル",
                                  "kusatsu onsen bus terminal")},
    "nagoya": {"nagoya": ("나고야역", "名古屋駅", "nagoya station")},
    "kanazawa": {"kanazawa": ("가나자와역", "金沢駅", "kanazawa station")},
    "toyama": {"toyama": ("도야마역", "富山駅", "toyama station")},
    "fukui": {"fukui": ("후쿠이역", "福井駅", "fukui station")},
    "nagano": {"nagano": ("나가노역", "長野駅", "nagano station")},
    "matsumoto": {"matsumoto": ("마쓰모토역", "松本駅", "matsumoto station")},
    "takayama": {"takayama": ("다카야마역", "高山駅", "takayama station")},
    "shizuoka": {"shizuoka": ("시즈오카역", "静岡駅", "shizuoka station")},
    "niigata": {"niigata": ("니가타역", "新潟駅", "niigata station")},
    "kyoto": {"kyoto": ("교토역", "京都駅", "kyoto station")},
    "hiroshima": {"hiroshima": ("히로시마역", "広島駅", "hiroshima station")},
    "okayama": {"okayama": ("오카야마역", "岡山駅", "okayama station")},
    "takamatsu": {"takamatsu": ("다카마쓰역", "高松駅", "takamatsu station")},
    "matsuyama": {"matsuyama": ("마쓰야마역", "松山駅", "matsuyama station")},
    "matsue": {"matsue": ("마쓰에역", "松江駅", "matsue station")},
    "tottori": {"tottori": ("돗토리역", "鳥取駅", "tottori station")},
    "kochi": {"kochi": ("고치역", "高知駅", "kochi station")},
    "fukuoka": {"hakata": ("하카타역", "하카타", "博多駅", "hakata")},
    "kitakyushu": {"kokura": ("고쿠라역", "고쿠라", "小倉駅", "kokura")},
    "beppu": {"beppu": ("벳푸역", "別府駅", "beppu station")},
    "kumamoto": {"kumamoto": ("구마모토역", "熊本駅", "kumamoto station")},
    "nagasaki": {"nagasaki": ("나가사키역", "長崎駅", "nagasaki station")},
    "kagoshima": {"kagoshima_chuo": ("가고시마주오역", "가고시마주오", "鹿児島中央", "kagoshima-chuo", "kagoshima chuo")},
    "miyazaki": {"miyazaki": ("미야자키역", "宮崎駅", "miyazaki station")},
    "naha": {"asahibashi": ("아사히바시역", "아사히바시", "旭橋", "asahibashi")},
    "nago": {"nago": ("나고 버스터미널", "名護バスターミナル", "nago bus terminal")},
    "ishigaki": {"ishigaki_port": ("이시가키항 리토 터미널", "이시가키항", "石垣港", "離島ターミナル", "ishigaki port")},
    # D-087 전국 권역 새 거점(scripts/gen_hub_cities.py --print-areas 출력, 출발 지점 = 권역 코드, 청사면 "○○ 시청"·"○○ 정사무소"·"○○ 촌사무소")
    "miyakojima": {"miyakojima": ("미야코지마 시청", "宮古島市役所", "miyakojima city hall")},
    "sasebo": {"sasebo": ("사세보역", "佐世保駅", "sasebo station")},
    "wakayama": {"wakayama": ("와카야마역", "和歌山駅", "wakayama station")},
    "iwaki": {"iwaki": ("이와키역", "いわき駅", "iwaki station")},
    "joetsu": {"joetsu": ("나오에쓰역", "直江津駅", "naoetsu station")},
    "ise": {"ise": ("이세시역", "伊勢市駅", "iseshi station")},
    "tsuruoka": {"tsuruoka": ("쓰루오카역", "鶴岡駅", "tsuruoka station")},
    "nobeoka": {"nobeoka": ("노베오카역", "延岡駅", "nobeoka station")},
    "hofu": {"hofu": ("호후역", "防府駅", "hofu station")},
    "kanoya": {"kanoya": ("가노야 시청", "鹿屋市役所", "kanoya city hall")},
    "hita": {"hita": ("히타역", "日田駅", "hita station")},
    "anan": {"anan": ("아난역", "阿南駅", "anan station")},
    "toyooka": {"toyooka": ("도요오카역", "豊岡駅", "toyooka station")},
    "amakusa": {"amakusa": ("아마쿠사 시청", "天草市役所", "amakusa city hall")},
    "awaji": {"awaji": ("아와지 시청", "淡路市役所", "awaji city hall")},
    "amami": {"amami": ("아마미 시청", "奄美市役所", "amami city hall")},
    "muroran": {"muroran": ("히가시무로란역", "東室蘭駅", "higashi-muroran station")},
    "maizuru": {"maizuru": ("히가시마이즈루역", "東舞鶴駅", "higashi-maizuru station")},
    "oshu": {"oshu": ("미즈사와역", "水沢駅", "mizusawa station")},
    "hamada": {"hamada": ("하마다역", "浜田駅", "hamada station")},
    "katori": {"katori": ("사와라역", "佐原駅", "sawara station")},
    "iida": {"iida": ("이나카미사토역", "伊那上郷駅", "inakamisato station")},
    "towada": {"towada": ("도와다 시청", "十和田市役所", "towada city hall")},
    "mutsu": {"mutsu": ("시모키타역", "下北駅", "shimokita station")},
    "bando": {"bando": ("반도 시청", "坂東市役所", "bando city hall")},
    "minamishimabara": {"minamishimabara": ("미나미시마바라 시청", "南島原市役所", "minamishimabara city hall")},
    "miyako": {"miyako": ("미야코역", "宮古駅", "miyako station")},
    "hitoyoshi": {"hitoyoshi": ("히토요시역", "人吉駅", "hitoyoshi station")},
    "odate": {"odate": ("오다테역", "大館駅", "odate station")},
    "gujo": {"gujo": ("구조하치만역", "郡上八幡駅", "gujo-hachiman station")},
    "wakkanai": {"wakkanai": ("왓카나이역", "稚内駅", "wakkanai station")},
    "nagato": {"nagato": ("나가토시역", "長門市駅", "nagatoshi station")},
    "tateyama": {"tateyama": ("다테야마역", "館山駅", "tateyama station")},
    "minamisoma": {"minamisoma": ("하라노마치역", "原ノ町駅", "haranomachi station")},
    "shobara": {"shobara": ("빈고쇼바라역", "備後庄原駅", "bingo-shobara station")},
    "kosai": {"kosai": ("신조하라역", "新所原駅", "shinjohara station")},
    "shimoda": {"shimoda": ("이즈큐시모다역", "伊豆急下田駅", "izukyu-shimoda station")},
    "hirado": {"hirado": ("다비라히라도구치역", "たびら平戸口駅", "tabira-hiradoguchi station")},
    "shiso": {"shiso": ("시소 시청", "宍粟市役所", "shiso city hall")},
    "uonuma": {"uonuma": ("고이데역", "小出駅", "koide station")},
    "shingu": {"shingu": ("신구역", "新宮駅", "shingu station")},
    "okawa": {"okawa": ("오카와 시청", "大川市役所", "okawa city hall")},
    "wajima": {"wajima": ("와지마 시청", "輪島市役所", "wajima city hall")},
    "nasu": {"nasu": ("구로다하라역", "黒田原駅", "kurodahara station")},
    "iki": {"iki": ("이키 시청", "壱岐市役所", "iki city hall")},
    "goto": {"goto": ("고토 시청", "五島市役所", "goto city hall")},
    "shimanto": {"shimanto": ("나카무라역", "中村駅", "nakamura station")},
    "tsushima": {"tsushima": ("쓰시마 시청", "対馬市役所", "tsushima city hall")},
    "yakushima": {"yakushima": ("야쿠시마 정사무소", "屋久島町役場", "yakushima town office")},
    "nakashibetsu": {"nakashibetsu": ("나카시베쓰 정사무소", "中標津町役場", "nakashibetsu town office")},
    "rikuzentakata": {"rikuzentakata": ("리쿠젠타카타 시청", "陸前高田市役所", "rikuzentakata city hall")},
    "monbetsu": {"monbetsu": ("몬베쓰 시청", "紋別市役所", "monbetsu city hall")},
    "nishinoomote": {"nishinoomote": ("니시노오모테 시청", "西之表市役所", "nishinoomote city hall")},
    "rumoi": {"rumoi": ("루모이 시청", "留萌市役所", "rumoi city hall")},
    "shodoshima": {"shodoshima": ("쇼도시마 정사무소", "小豆島町役場", "shodoshima town office")},
    "shinhidaka": {"shinhidaka": ("신히다카 정사무소", "新ひだか町役場", "shinhidaka town office")},
    "kutchan": {"kutchan": ("굿찬역", "倶知安駅", "kutchan station")},
    "shinkamigoto": {"shinkamigoto": ("신카미고토 정사무소", "新上五島町役場", "shinkamigoto town office")},
    "minamisanriku": {"minamisanriku": ("미나미산리쿠 정사무소", "南三陸町役場", "minamisanriku town office")},
    "hinode": {"hinode": ("히노데 정사무소", "日の出町役場", "hinode town office")},
    "yakumo": {"yakumo": ("야쿠모역", "八雲駅", "yakumo station")},
    "muroto": {"muroto": ("무로토 시청", "室戸市役所", "muroto city hall")},
    "ugo": {"ugo": ("우고 정사무소", "羽後町役場", "ugo town office")},
    "kagamino": {"kagamino": ("가가미노 정사무소", "鏡野町役場", "kagamino town office")},
    "hirao": {"hirao": ("히라오 정사무소", "平生町役場", "hirao town office")},
    "shirako": {"shirako": ("시라코 정사무소", "白子町役場", "shirako town office")},
    "tokunoshima": {"tokunoshima": ("도쿠노시마 정사무소", "徳之島町役場", "tokunoshima town office")},
    "mikasa": {"mikasa": ("미카사 시청", "三笠市役所", "mikasa city hall")},
    "china": {"china": ("지나 정사무소", "知名町役場", "china town office")},
    "hachijo": {"hachijo": ("하치조 정사무소", "八丈町役場", "hachijo town office")},
    "ikata": {"ikata": ("이카타 정사무소", "伊方町役場", "ikata town office")},
    "esashi": {"esashi": ("에사시 정사무소", "枝幸町役場", "esashi town office")},
    "esashihokkaido": {"esashihokkaido": ("에사시 정사무소", "江差町役場", "esashi town office")},
    "fukaura": {"fukaura": ("후카우라역", "深浦駅", "fukaura station")},
    "kumejima": {"kumejima": ("구메지마 정사무소", "久米島町役場", "kumejima town office")},
    "rebun": {"rebun": ("레분 정사무소", "礼文町役場", "rebun town office")},
    "kikai": {"kikai": ("기카이 정사무소", "喜界町役場", "kikai town office")},
    "ashoro": {"ashoro": ("아쇼로 정사무소", "足寄町役場", "ashoro town office")},
    "haboro": {"haboro": ("하보로 정사무소", "羽幌町役場", "haboro town office")},
    "hiroo": {"hiroo": ("히로오 정사무소", "広尾町役場", "hiroo town office")},
    "matsumae": {"matsumae": ("마쓰마에 정사무소", "松前町役場", "matsumae town office")},
    "yoshika": {"yoshika": ("요시카 정사무소", "吉賀町役場", "yoshika town office")},
    "kuzumaki": {"kuzumaki": ("구즈마키 정사무소", "葛巻町役場", "kuzumaki town office")},
    "yoron": {"yoron": ("요론 정사무소", "与論町役場", "yoron town office")},
    "shimoichi": {"shimoichi": ("시모이치 정사무소", "下市町役場", "shimoichi town office")},
    "rishirifuji": {"rishirifuji": ("리시리후지 정사무소", "利尻富士町役場", "rishirifuji town office")},
    "rausu": {"rausu": ("라우스 정사무소", "羅臼町役場", "rausu town office")},
    "kunneppu": {"kunneppu": ("군넷푸 정사무소", "訓子府町役場", "kunneppu town office")},
    "misato": {"misato": ("미사토 정사무소", "美郷町役場", "misato town office")},
    "shakotan": {"shakotan": ("샤코탄 정사무소", "積丹町役場", "shakotan town office")},
    "gokase": {"gokase": ("고카세 정사무소", "五ヶ瀬町役場", "gokase town office")},
    "yusuhara": {"yusuhara": ("유스하라 정사무소", "檮原町役場", "yusuhara town office")},
    "shimokawa": {"shimokawa": ("시모카와 정사무소", "下川町役場", "shimokawa town office")},
    "teshio": {"teshio": ("데시오 정사무소", "天塩町役場", "teshio town office")},
    "ogasawara": {"ogasawara": ("오가사와라 촌사무소", "小笠原村役場", "ogasawara village office")},
    "nishinoshima": {"nishinoshima": ("니시노시마 정사무소", "西ノ島町役場", "nishinoshima town office")},
    "niijima": {"niijima": ("니이지마 촌사무소", "新島村役場", "niijima village office")},
    "okushiri": {"okushiri": ("오쿠시리 정사무소", "奥尻町役場", "okushiri town office")},
    "minamifurano": {"minamifurano": ("미나미후라노 정사무소", "南富良野町役場", "minamifurano town office")},
    "yonaguni": {"yonaguni": ("요나구니 정사무소", "与那国町役場", "yonaguni town office")},
    "ojika": {"ojika": ("오지카 정사무소", "小値賀町役場", "ojika town office")},
    "miyake": {"miyake": ("미야케 촌사무소", "三宅村役場", "miyake village office")},
    "ama": {"ama": ("아마 정사무소", "海士町役場", "ama town office")},
    "kozushima": {"kozushima": ("고즈시마 촌사무소", "神津島村役場", "kozushima village office")},
    "himeshima": {"himeshima": ("히메시마 촌사무소", "姫島村役場", "himeshima village office")},
    "shimamaki": {"shimamaki": ("시마마키 촌사무소", "島牧村役場", "shimamaki village office")},
    "minamidaito": {"minamidaito": ("미나미다이토 촌사무소", "南大東村役場", "minamidaito village office")},
    "zamami": {"zamami": ("자마미 촌사무소", "座間味村役場", "zamami village office")},
    "iheya": {"iheya": ("이헤야 촌사무소", "伊平屋村役場", "iheya village office")},
    "tarama": {"tarama": ("다라마 촌사무소", "多良間村役場", "tarama village office")},
    "minamiaiki": {"minamiaiki": ("미나미아이키 촌사무소", "南相木村役場", "minamiaiki village office")},
    "toshima": {"toshima": ("도시마 촌사무소", "十島村役場", "toshima village office")},
    "hinoemata": {"hinoemata": ("히노에마타 촌사무소", "檜枝岐村役場", "hinoemata village office")},
    "aguni": {"aguni": ("아구니 촌사무소", "粟国村役場", "aguni village office")},
    "chibu": {"chibu": ("지부 촌사무소", "知夫村役場", "chibu village office")},
    "kitadaito": {"kitadaito": ("기타다이토 촌사무소", "北大東村役場", "kitadaito village office")},
    "mishima": {"mishima": ("미시마 촌사무소", "三島村役場", "mishima village office")},
    "awashimaura": {"awashimaura": ("아와시마우라 촌사무소", "粟島浦村役場", "awashimaura village office")},
    "tonaki": {"tonaki": ("도나키 촌사무소", "渡名喜村役場", "tonaki village office")},
    "toshimatokyo": {"toshimatokyo": ("도시마 촌사무소", "利島村役場", "toshima village office")},
    "mikurajima": {"mikurajima": ("미쿠라지마 촌사무소", "御蔵島村役場", "mikurajima village office")},
    "aogashima": {"aogashima": ("아오가시마 촌사무소", "青ヶ島村役場", "aogashima village office")},
}
# 도시 코드 → 지명 사전·대표 좌표. 사전이 없는 도시는 빈 사전(지명 단서 없음 → 도시 출발 지점만). 좌표 사전은 오사카·도쿄만
# (전국 거점은 출발 지점이 하나라 city.start_points 좌표를 쓴다)
CITY_AREAS: dict[str, dict[str, tuple[str, ...]]] = {"osaka": AREAS, "tokyo": TOKYO_AREAS, **NATIONWIDE_AREAS}
CITY_AREA_COORDS: dict[str, dict[str, tuple[float, float]]] = {"osaka": AREA_COORDS, "tokyo": TOKYO_AREA_COORDS}
# 모든 도시의 코드 → 한국어 이름(코드는 도시 사이에 겹치지 않음)
ALL_AREA_NAME_KO = {code: names[0] for areas in CITY_AREAS.values() for code, names in areas.items()}
MUST_MAX = 3


def areas_for(city: str = "osaka") -> dict[str, tuple[str, ...]]:
    """그 도시의 지명 사전(오사카 = AREAS 그대로). 모르는 도시는 빈 사전."""
    return CITY_AREAS.get(city, {})


def area_coords_for(city: str = "osaka") -> dict[str, tuple[float, float]]:
    """그 도시 지명의 대표 좌표(오사카 = AREA_COORDS 그대로). 모르는 도시는 빈 사전."""
    return CITY_AREA_COORDS.get(city, {})


def _alias_list(areas: dict[str, tuple[str, ...]]) -> list[tuple[str, str]]:
    return [(a.casefold(), code) for code, names in areas.items() for a in names]


_CITY_ALIASES = {city: _alias_list(areas) for city, areas in CITY_AREAS.items()}


@lru_cache(maxsize=32)
def _trip_aliases(city: str, trip_cities: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """그 도시 별칭 중 같은 여행의 다른 도시 별칭과 같거나 서로 포함되는 것을 뺀다(어느 도시 지명인지 모름 → 지명 단서 없음).
    다른 도시가 없으면 그 도시 별칭 그대로."""
    others = [a for o in trip_cities if o != city for a, _ in _CITY_ALIASES.get(o, ())]
    return tuple((a, code) for a, code in _CITY_ALIASES.get(city, ()) if not any(a in b or b in a for b in others))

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
    _WALK_NOUN + _ADV + r"(?:싫|힘들|귀찮|부담|어렵|별로)"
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
# 표시 앞 이름에 '이랑·랑·와·과'(낱말 끝)나 '쉼표·및·그리고'로 이어진 앞 이름("도톤보리랑 츠텐카쿠는 꼭"). '하고'는
# 뺀다("체크아웃하고"·"도착하고"는 동사). 이어진 이름은 장소 사전(PlaceNames)에 똑같이 있을 때만 읽는다
_MUST_JOINERS = ("이랑", "랑", "와", "과")
_LIST_WORDS = (",", "및", "그리고")
_LIST_SEP = re.compile(r"[,，、·/]")
_MUST_SEG_END = re.compile(r"[.!?\n。！？]")
MUST_PHRASE_WORDS = 4  # 사전 이름 한 개가 걸칠 수 있는 낱말 수, 소개 옮겨 적기 예외 이름 부분의 낱말 상한(recommend.echoes_note)
MUST_PHRASE_CHARS = 20  # [제안] 그 이름 부분의 공백 뺀 글자 상한(넘으면 예외로 빼지 않음)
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


def _areas(text: str, city: str = "osaka", trip_cities: tuple[str, ...] = ()) -> list[tuple[int, int, str]]:
    """겹치지 않는 지명 (시작, 끝, 코드), 앞에서부터. 겹치면 앞에서 시작한 것, 같은 자리면 긴 것("신오사카역" ⊃ "오사카역")."""
    found = sorted(((m.start(), -len(alias), code) for alias, code in _trip_aliases(city, trip_cities)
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


class PlaceNames:
    """그 도시 장소 사전: 우리 DB 장소의 한글·현지어 이름(norm = recommend.norm_name, 공백·구두점 뺌·대소문자 무시).
    꼭 갈 곳 표시 바로 앞 이름 밖으로 이어 읽는 이름과 소개 옮겨 적기 예외는 이 사전에 맞을 때만 인정한다
    (낱말 모양 규칙은 "타코야끼랑"·"숙소는 난바,"·"가모가와" 같은 반례가 끝없이 나와서, 2026-12-10)."""

    def __init__(self, names: Iterable[str | None], norm: Callable[[str], str]):
        self._norm = norm
        self._names = {n for n in (norm(x) for x in names if x) if n}

    def exact(self, text: str) -> bool:
        """사전 이름과 똑같은지("쿠로몬 시장" = 쿠로몬시장, "구로몬 시장"은 아님)."""
        return self._norm(text) in self._names

    def part(self, word: str) -> bool:
        """사전 이름 어딘가에 들어 있는 2자 이상 말인지("공중정원" ⊂ 우메다 공중정원)."""
        n = self._norm(word)
        return len(n) >= 2 and any(n in x for x in self._names)


def _has_batchim(ch: str) -> bool:
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _join_stem(word: str) -> str | None:
    """'오사카성이랑'·'난바랑'·'가이유칸과' → 앞 말. '이랑'은 받침 뒤, '랑'은 모음 뒤라 '마루이랑'은 '마루이'."""
    for j in _MUST_JOINERS:
        if word.endswith(j) and len(word) > len(j):
            if j == "이랑" and not _has_batchim(word[-3]) and "가" <= word[-3] <= "힣":
                return word[:-1]  # 모음 뒤 '랑'
            return word[:-len(j)]
    return None


def _exact_run(words: list[str], last: str, places: PlaceNames) -> str | None:
    """words 끝에 이어진 낱말(목록 잇는 말 전까지)과 last를 붙인 가장 긴 사전 이름(최대 MUST_PHRASE_WORDS낱말,
    "유니버설 스튜디오 재팬"). 쓴 낱말은 words에서 뺀다."""
    k = 0
    while k < min(len(words), MUST_PHRASE_WORDS - 1) and words[-1 - k] not in _LIST_WORDS:
        k += 1
    for n in range(k, -1, -1):
        name = " ".join([*words[len(words) - n:], last])
        if places.exact(name):
            del words[len(words) - n:]
            return name
    return None


def _earlier_names(words: list[str], places: PlaceNames) -> list[str]:
    """표시 앞 이름보다 앞에 잇는 말·목록으로 이어진 사전 이름들(앞→뒤 순). 사전에 없는 말이 나오면 거기서 멈춘다."""
    out: list[str] = []
    listed = False  # 쉼표·및·그리고로 이었는지
    while words:
        if words[-1] in _LIST_WORDS:
            if len(words) < 2 or words[-2] in _LIST_WORDS:
                break
            rest, last, listed = words[:-2], words[-2], True
        elif stem := _join_stem(words[-1]):
            rest, last = words[:-1], stem
        else:
            break
        name = _exact_run(rest, last, places)
        if name is None:
            break
        out.append(name)
        words = rest
    # 쉼표 목록이 이름 아닌 낱말 뒤에서 시작하면 그 구절의 말(숙소·출발지)이라 목록 전체를 버린다
    # ("숙소는 신세카이랑 도톤보리, 오사카성은 꼭" → 오사카성만)
    if listed and words and words[-1] not in _LIST_WORDS and _join_stem(words[-1]) is None:
        return []
    return out[::-1]


def _name_phrase(words: list[str], last: str, places: PlaceNames) -> str | None:
    """소개 옮겨 적기 예외로 뺄 이름 부분: last와 그 앞에 이어진, 모두 사전 이름 어딘가에 든 낱말들("우메다 스카이 빌딩
    공중정원", 최대 MUST_PHRASE_WORDS낱말·MUST_PHRASE_CHARS자). last가 사전에 없으면 없음(주입 문장 덩어리)."""
    if not places.part(last):
        return None
    run = [last]
    for w in reversed(words):
        if len(run) >= MUST_PHRASE_WORDS or not places.part(w):
            break
        run.insert(0, w)
    phrase = " ".join(run)
    return phrase if len(phrase.replace(" ", "")) <= MUST_PHRASE_CHARS else None


def _must_found(note: str, places: PlaceNames | None) -> list[tuple[str, str | None]]:
    """(이름, 소개 옮겨 적기 예외 이름 부분) 문장 순서. 표시 바로 앞 이름(조사 뗌)은 사전 없이도 읽고(사전에 없으면 P4가
    임베딩으로 찾음), 사전이 있으면 그 앞 낱말과 붙인 사전 이름("쿠로몬 시장")을 쓰며 잇는 말·목록으로 이어진 사전 이름도
    더한다. 띄어쓰기 없는 목록("오사카성,도톤보리는 꼭")도 같다. 짧은 말·일반어·연결어미는 이름이 아니다."""
    found = []
    for pat in (_MUST_BEFORE, _MUST_REQUIRED):
        for m in pat.finditer(note):
            *head, last = _split_list(m.group(1).strip(",.!?~·"), places)
            prefix = _MUST_SEG_END.split(note[:m.start(1)])[-1] + "".join(f" {h} ," for h in head)
            words = re.sub(r"\s*[,，、·/]\s*", " , ", prefix).split()
            if places is None:
                found.append((m.start(1), 1, last, None))
                continue
            name = _exact_run(words, last, places)
            phrase = name or _name_phrase(words, last, places)
            # 앞 이름은 표시 앞 이름에 바로 이어질 때만("오사카성이랑 구로몬 시장은 꼭"은 '구로몬'에서 끊겨 오사카성도 아님 —
            # 사이 낱말을 건너뛰면 "오사카성이랑 비슷한 곳은 꼭"이 오사카성이 된다)
            found += [(m.start(1), 0, n, n) for n in _earlier_names(words, places)]
            found.append((m.start(1), 1, name or last, phrase))
    for m in _MUST_AFTER.finditer(note):
        if note.startswith(("이랑", "랑", "하고"), m.end(1)):  # "꼭 남편이랑 가" = 함께 가는 사람
            continue
        *head, last = _split_list(m.group(1).strip(",.!?~·"), places)  # "꼭 오사카성,도톤보리 가"
        found += [(m.start(1), 0, h, h) for h in head if places and places.exact(h)]
        found.append((m.start(1), 1, last, last if places and places.part(last) else None))
    return [(n, ph) for _, _, n, ph in sorted(found, key=lambda f: f[:2])
            if len(n) >= 2 and n not in _MUST_STOP and not _MUST_BAD_END.search(n)]


def _must_kept(note: str | None, places: PlaceNames | None) -> dict[str, str | None]:
    """{이름: 이름 부분} 문장에 나온 순서대로(패턴 순서가 아니라) 최대 MUST_MAX개 — 뒤 이름이 앞 이름을 밀어내지 않게."""
    kept: dict[str, str | None] = {}
    for name, phrase in _must_found(note or "", places):
        if name not in kept and len(kept) < MUST_MAX:
            kept[name] = phrase
    return kept


def _split_list(token: str, places: PlaceNames | None) -> list[str]:
    """띄어쓰기 없는 목록("오사카성,도톤보리")을 나눈다. 통째로 사전 이름이면("신사이바시·아메리카무라") 나누지 않는다."""
    return [token] if places and places.exact(token) else _LIST_SEP.split(token)


def must_phrases(note: str | None, places: PlaceNames) -> list[str]:
    """꼭 갈 곳으로 남은 이름의 이름 부분. 소개가 메모의 장소 이름을 그대로 써도 '메모 옮겨 적기'로 보지 않게
    recommend.echoes_note가 뺀다(ps-5 실제 확인: '우메다 스카이 빌딩 공중정원은 꼭')."""
    return [ph for ph in _must_kept(note, places).values() if ph]


def must_visit(note: str | None, places: PlaceNames | None = None) -> tuple[str, ...]:
    """꼭 갈 곳 이름(최대 MUST_MAX). places(그 도시 장소 사전)가 없으면 표시 바로 앞 이름만."""
    return tuple(_must_kept(note, places))


def _place_negated(text: str, e: int, nxt: int) -> bool:
    """지명(끝 e) 뒤, 다음 지명(nxt)·구절 끝·PLACE_NEG_WINDOW 안에 제외 표현이 있는지(걷기 표현 속 '싫'은 빼고)."""
    end = min(nxt, e + PLACE_NEG_WINDOW, len(text))
    if m := _PLACE_NEG_SPLIT.search(text, e, end):
        end = m.end() if m.start() == m.end() else m.start()
    seg = text[e:end]
    for p in (_WALK_POS_NOT, _WALK_NEG_NOT, _WALK_POS, _WALK_NEG):
        seg = _blank(seg, p)[0]
    return bool(_PLACE_NEG.search(seg))


def parse(note: str | None, city: str = "osaka", trip_cities: Iterable[str] = ()) -> NoteHints:
    """정리된 note → 단서. note가 없으면 모두 비어 있음(PS 전과 같은 동작). city: 지명 사전을 고를 도시(3차 T1-2, 기본 오사카).
    trip_cities: 같은 여행의 도시들(여러 날 여러 묶음) — 다른 도시와 겹치는 별칭은 어느 도시인지 몰라 읽지 않는다."""
    if not note:
        return NoteHints()
    text = note.casefold()  # 영문 별칭 비교용(한글·일본어는 그대로)
    areas = _areas(text, city, tuple(trip_cities))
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
                     lodging_hint=roles.get("lodging"), must_visit_names=must_visit(note),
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
