"""Country data for the pipelines (standard library only).

- country_of_title("Saudi Arabia") -> "SA"       English Wikipedia titles / names -> ISO 3166-1 alpha-2
- country_at(lat, lng) -> "PK"                   which country a coordinate falls in (countries.geojson)
- centroid("PK") -> (lat, lng)                   a point inside the country's largest polygon
- find_korean(text) -> ["US", "IR"]              countries named in Korean text (headlines)
- ko_name("SA") -> "사우디아라비아"               Korean country name, "" when unknown
"""
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# Natural Earth 110m leaves a few ISO codes as -99
_NAME_FIX = {"France": "FR", "Norway": "NO", "Kosovo": "XK", "N. Cyprus": "CY", "Somaliland": "SO"}
# tiny states missing from the 110m map
_EXTRA_POINTS = {"SG": (1.35, 103.82), "HK": (22.32, 114.17), "PS": (31.9, 35.2), "BH": (26.07, 50.55),
                 "QA": (25.3, 51.2), "MT": (35.9, 14.4), "LU": (49.8, 6.1), "MV": (3.2, 73.2), "MU": (-20.3, 57.6)}

# places the coarse 110m map leaves out or merges into a neighbour: (south, west, north, east)
_BOXES = {"PS": (31.22, 34.2, 31.6, 34.57)}  # Gaza Strip

# English names and Wikipedia titles that differ from the map's names
_EN_ALIASES = {
    "US": ["United States", "United States of America", "U.S.", "USA", "American"],
    "GB": ["United Kingdom", "UK", "Britain", "Great Britain", "England", "Scotland", "Wales", "Northern Ireland", "British"],
    "KR": ["South Korea", "Republic of Korea", "Korea", "South Korean"],
    "KP": ["North Korea", "Democratic People's Republic of Korea", "North Korean"],
    "RU": ["Russia", "Russian Federation", "Russian"],
    "CN": ["China", "People's Republic of China", "Chinese"],
    "TW": ["Taiwan", "Republic of China", "Taiwanese"],
    "IR": ["Iran", "Iranian"], "SY": ["Syria", "Syrian"], "IL": ["Israel", "Israeli"],
    "PS": ["State of Palestine", "Palestine", "Gaza Strip", "Gaza", "West Bank", "Palestinian"],
    "UA": ["Ukraine", "Ukrainian"], "TR": ["Turkey", "Türkiye", "Turkish"], "IN": ["India", "Indian"],
    "PK": ["Pakistan", "Pakistani"], "JP": ["Japan", "Japanese"], "DE": ["Germany", "German"],
    "FR": ["France", "French"], "IT": ["Italy", "Italian"], "ES": ["Spain", "Spanish"],
    "CD": ["Democratic Republic of the Congo", "DR Congo", "DRC"], "CG": ["Republic of the Congo"],
    "CI": ["Ivory Coast", "Côte d'Ivoire"], "CZ": ["Czech Republic", "Czechia"], "MM": ["Myanmar", "Burma"],
    "VN": ["Vietnam"], "LA": ["Laos"], "SZ": ["Eswatini", "Swaziland"], "MK": ["North Macedonia"],
    "BA": ["Bosnia and Herzegovina"], "TL": ["East Timor", "Timor-Leste"], "VA": ["Vatican City"],
    "CV": ["Cape Verde"], "GM": ["The Gambia", "Gambia"], "BS": ["The Bahamas", "Bahamas"],
    "SS": ["South Sudan"], "SD": ["Sudan", "Sudanese"], "YE": ["Yemen", "Yemeni", "Houthis"],
    "SA": ["Saudi Arabia", "Saudi"], "AE": ["United Arab Emirates", "UAE"], "LB": ["Lebanon", "Lebanese", "Hezbollah"],
    "AF": ["Afghanistan", "Afghan", "Taliban"], "BD": ["Bangladesh", "Bangladeshi"], "MX": ["Mexico", "Mexican"],
    "BR": ["Brazil", "Brazilian"], "AR": ["Argentina", "Argentine"], "VE": ["Venezuela", "Venezuelan"],
    "CA": ["Canada", "Canadian"], "AU": ["Australia", "Australian"], "NZ": ["New Zealand"],
    "ZA": ["South Africa", "South African"], "NG": ["Nigeria", "Nigerian"], "EG": ["Egypt", "Egyptian"],
    "CH": ["Switzerland", "Swiss"], "NL": ["Netherlands", "Dutch"], "GR": ["Greece", "Greek"],
    "PL": ["Poland", "Polish"], "SE": ["Sweden", "Swedish"], "NO": ["Norway", "Norwegian"],
    "PH": ["Philippines", "Filipino"], "ID": ["Indonesia", "Indonesian"], "TH": ["Thailand", "Thai"],
    "MD": ["Moldova", "Moldovan"], "GE": ["Georgia (country)"], "IQ": ["Iraq", "Iraqi"],
}

# Korean names (first word) and the words Korean headlines use for each country
KO = {
    "KR": "한국 대한민국 韓 서울 부산", "KP": "북한 北 김정은 평양 조선중앙",
    "US": "미국 美 트럼프 백악관 워싱턴 뉴욕 로스앤젤레스 캘리포니아 텍사스 플로리다 시카고 펜타곤 연준 월가",
    "CN": "중국 中 시진핑 베이징 상하이 홍콩", "JP": "일본 日 도쿄 오사카", "RU": "러시아 露 푸틴 모스크바 크렘린",
    "UA": "우크라이나 우크라 젤렌스키 키이우 크림반도 크림대교", "TW": "대만 타이베이", "IL": "이스라엘 네타냐후 텔아비브 예루살렘",
    "PS": "팔레스타인 가자지구 하마스", "IR": "이란 테헤란 하메네이 호르무즈", "IQ": "이라크 바그다드", "SY": "시리아 다마스쿠스",
    "LB": "레바논 헤즈볼라 베이루트", "YE": "예멘 후티", "SA": "사우디아라비아 사우디 리야드", "AE": "아랍에미리트 UAE 두바이 아부다비",
    "QA": "카타르 도하", "TR": "튀르키예 터키 에르도안 이스탄불 앙카라", "EG": "이집트 카이로", "GB": "영국 英 런던",
    "FR": "프랑스 佛 파리 마크롱", "DE": "독일 獨 베를린", "IT": "이탈리아 로마", "ES": "스페인 마드리드", "PT": "포르투갈",
    "NL": "네덜란드", "BE": "벨기에 브뤼셀", "CH": "스위스", "AT": "오스트리아", "PL": "폴란드", "HU": "헝가리", "GR": "그리스 아테네",
    "SE": "스웨덴", "NO": "노르웨이", "FI": "핀란드", "DK": "덴마크", "IE": "아일랜드", "RO": "루마니아", "BG": "불가리아",
    "RS": "세르비아", "AL": "알바니아", "HR": "크로아티아", "CZ": "체코", "SK": "슬로바키아", "BY": "벨라루스", "MD": "몰도바",
    "GE": "조지아", "AM": "아르메니아", "AZ": "아제르바이잔", "KZ": "카자흐스탄", "UZ": "우즈베키스탄", "IN": "인도 印 모디 뉴델리 뭄바이",
    "PK": "파키스탄", "AF": "아프가니스탄 탈레반", "BD": "방글라데시 방글라", "LK": "스리랑카", "NP": "네팔", "MM": "미얀마",
    "TH": "태국 방콕", "VN": "베트남 하노이", "KH": "캄보디아", "LA": "라오스", "MY": "말레이시아", "SG": "싱가포르",
    "ID": "인도네시아 자카르타", "PH": "필리핀 마닐라", "MN": "몽골", "AU": "호주 시드니", "NZ": "뉴질랜드", "CA": "캐나다",
    "MX": "멕시코", "BR": "브라질", "AR": "아르헨티나", "CL": "칠레", "PE": "페루", "CO": "콜롬비아", "VE": "베네수엘라",
    "CU": "쿠바", "EC": "에콰도르", "HT": "아이티", "SV": "엘살바도르", "ZA": "남아공 남아프리카공화국", "NG": "나이지리아",
    "KE": "케냐", "ET": "에티오피아", "SD": "수단", "SS": "남수단", "SO": "소말리아", "CD": "콩고민주공화국 민주콩고",
    "CG": "콩고", "LY": "리비아", "TN": "튀니지", "DZ": "알제리", "MA": "모로코", "NE": "니제르", "ML": "말리공화국",
    "ZW": "짐바브웨", "GH": "가나공화국", "SN": "세네갈", "UG": "우간다", "TZ": "탄자니아", "MZ": "모잠비크", "AO": "앙골라",
}
# two-country abbreviations used in Korean headlines
KO_PAIRS = {"한미": ["KR", "US"], "한중": ["KR", "CN"], "한일": ["KR", "JP"], "미중": ["US", "CN"], "북미": ["KP", "US"],
            "북러": ["KP", "RU"], "중러": ["CN", "RU"], "미러": ["US", "RU"], "러우": ["RU", "UA"], "북중": ["KP", "CN"],
            "미일": ["US", "JP"], "한러": ["KR", "RU"]}
# words that contain a country word but mean something else
KO_FALSE = ["인도적", "인도주의", "인도양", "달러", "국빈", "빈소", "빈곤"]

_features = None
_title_map = None
_ko_terms = None


def _load():
    global _features
    if _features is None:
        data = json.load(open(os.path.join(ROOT, "countries.geojson"), encoding="utf-8"))
        feats = []
        for f in data["features"]:
            p = f["properties"]
            code = p.get("ISO_A2")
            if not code or code == "-99":
                code = _NAME_FIX.get(p.get("NAME"))
            if not code:
                continue
            g = f["geometry"]
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            rings = [poly[0] for poly in polys]
            names = {p.get(k) for k in ("NAME", "NAME_LONG", "ADMIN", "SOVEREIGNT", "FORMAL_EN") if p.get(k)}
            feats.append((code, rings, names))
        _features = feats
    return _features


def centroid(code):
    """A point near the middle of the country's largest polygon (bounding-box centre), or None."""
    for c, rings, _ in _load():
        if c == code:
            ring = max(rings, key=len)
            xs = [pt[0] for pt in ring]
            ys = [pt[1] for pt in ring]
            return ((min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2)
    return _EXTRA_POINTS.get(code)


def _inside(lng, lat, ring):
    hit = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            hit = not hit
        j = i
    return hit


def _km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def country_at(lat, lng, max_km=400):
    """ISO code of the country containing the point; coastal points just outside the coarse map
    fall back to the nearest border vertex within max_km."""
    for code, (s, w, n, e) in _BOXES.items():
        if s <= lat <= n and w <= lng <= e:
            return code
    for code, rings, _ in _load():
        if any(_inside(lng, lat, r) for r in rings):
            return code
    best, best_d = None, max_km
    for code, rings, _ in _load():
        for r in rings:
            for pt in r[:: max(1, len(r) // 200)]:
                d = _km((lat, lng), (pt[1], pt[0]))
                if d < best_d:
                    best, best_d = code, d
    for code, pt in _EXTRA_POINTS.items():
        if _km((lat, lng), pt) < min(best_d, 60):
            best = code
    return best


def country_of_title(title):
    """English name / Wikipedia article title -> ISO code (exact match, case-insensitive), or None."""
    global _title_map
    if _title_map is None:
        m = {}
        for code, _, names in _load():
            for n in names:
                m.setdefault(n.lower(), code)
        for code, names in _EN_ALIASES.items():
            for n in names:
                m[n.lower()] = code
        _title_map = m
    return _title_map.get((title or "").strip().lower())


_ko_names = None


def ko_name(code):
    """Korean country name: the headline word list first, then the full table (Korean locale data)."""
    global _ko_names
    words = KO.get(code)
    if words:
        return words.split()[0]
    if _ko_names is None:
        _ko_names = json.load(open(os.path.join(HERE, "country_names_ko.json"), encoding="utf-8"))
    return _ko_names.get(code, "")


def find_korean(text):
    """Countries named in a Korean headline, in order of appearance."""
    global _ko_terms
    if _ko_terms is None:
        terms = [(w, [c]) for c, s in KO.items() for w in s.split()] + [(k, v) for k, v in KO_PAIRS.items()]
        _ko_terms = sorted(terms, key=lambda t: -len(t[0]))
    t = text
    for w in KO_FALSE:
        t = t.replace(w, " " * len(w))
    hits = []
    for term, codes in _ko_terms:
        for m in re.finditer(re.escape(term), t):
            hits.append((m.start(), codes))
            t = t[:m.start()] + " " * len(term) + t[m.end():]
    out = []
    for _, codes in sorted(hits):
        for c in codes:
            if c not in out:
                out.append(c)
    return out
