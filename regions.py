"""한국 지역 이름 다루기 (API 호출 없음).

문장에서 지역을 뽑고, 시·도 이름 표기를 맞추고, 구·동 이름만 말했는지 가린다.
좌표는 두지 않는다. 좌표와 지역 확인은 모두 Google Places에서 받는다.
"""

import re

# 시·도 17곳의 공식 이름과 흔한 줄임말 (표기 정규화용)
TOP_LEVEL_REGIONS = {
    "서울": ("서울특별시", "서울시"), "부산": ("부산광역시", "부산시"), "대구": ("대구광역시", "대구시"),
    "인천": ("인천광역시", "인천시"), "광주": ("광주광역시",), "대전": ("대전광역시", "대전시"),
    "울산": ("울산광역시", "울산시"), "세종": ("세종특별자치시", "세종시"), "경기": ("경기도",),
    "강원": ("강원특별자치도", "강원도"), "충북": ("충청북도",), "충남": ("충청남도",),
    "전북": ("전북특별자치도", "전라북도"), "전남": ("전라남도",), "경북": ("경상북도",),
    "경남": ("경상남도",), "제주": ("제주특별자치도", "제주도"),
}
_ALIASES = {name: short for short, names in TOP_LEVEL_REGIONS.items() for name in names}

# 도(道)별 주요 시 이름 ('시'를 뗀 이름). 좌표는 두지 않는다. 지역 확인은 Google이 한다.
# 특례시: 수원·용인·고양·화성(경기), 창원(경남)
CITIES = {
    "경기": ("수원", "용인", "고양", "화성", "성남", "부천", "남양주", "평택", "안산", "안양", "시흥", "파주", "김포",
           "의정부", "광주", "하남", "양주", "광명", "오산", "군포", "이천", "안성", "구리", "의왕", "포천", "여주",
           "동두천", "과천"),
    "강원": ("원주", "춘천", "강릉", "동해", "속초", "삼척", "태백"),
    "충북": ("청주", "충주", "제천"),
    "충남": ("천안", "아산", "서산", "당진", "논산", "공주", "보령", "계룡"),
    "전북": ("전주", "익산", "군산", "정읍", "김제", "남원"),
    "전남": ("순천", "여수", "목포", "광양", "나주"),
    "경북": ("포항", "구미", "경산", "경주", "안동", "김천", "영주", "상주", "영천", "문경"),
    "경남": ("창원", "김해", "양산", "진주", "거제", "통영", "사천", "밀양"),
    "제주": ("제주", "서귀포"),
}
SPECIAL_CITIES = ("수원", "용인", "고양", "화성", "창원")
# 시·도별 군 이름 ('군'을 뗀 이름). 전국 82개 (군위군은 2023년 대구로 편입)
COUNTIES = {
    "부산": ("기장",), "대구": ("달성", "군위"), "인천": ("강화", "옹진"), "울산": ("울주",),
    "경기": ("가평", "양평", "연천"),
    "강원": ("홍천", "횡성", "영월", "평창", "정선", "철원", "화천", "양구", "인제", "고성", "양양"),
    "충북": ("보은", "옥천", "영동", "증평", "진천", "괴산", "음성", "단양"),
    "충남": ("금산", "부여", "서천", "청양", "홍성", "예산", "태안"),
    "전북": ("완주", "진안", "무주", "장수", "임실", "순창", "고창", "부안"),
    "전남": ("담양", "곡성", "구례", "고흥", "보성", "화순", "장흥", "강진", "해남", "영암", "무안", "함평", "영광",
           "장성", "완도", "진도", "신안"),
    "경북": ("의성", "청송", "영양", "영덕", "청도", "고령", "성주", "칠곡", "예천", "봉화", "울진", "울릉"),
    "경남": ("의령", "함안", "창녕", "고성", "남해", "하동", "산청", "함양", "거창", "합천"),
}
# 군 이름 → 그 군이 있는 시·도들 ('고성군'은 강원·경남 두 곳)
COUNTY_PROVINCES: dict[str, tuple[str, ...]] = {}
for _province, _names in COUNTIES.items():
    for _name in _names:
        COUNTY_PROVINCES[f"{_name}군"] = COUNTY_PROVINCES.get(f"{_name}군", ()) + (_province,)
# 예산: 기본은 돈. '예산군'·'예산읍'·'충남 예산'일 때만 지역
MONEY_WORDS = {"예산"}
_PROVINCE_NAME = {short: names[0] for short, names in TOP_LEVEL_REGIONS.items()}  # 경기 → 경기도
# 시 이름 → 도. '시'를 붙인 이름도 함께 찾는다 (수원 · 수원시)
CITY_PROVINCE = {f"{city}시": province for province, cities in CITIES.items() for city in cities}
# 시·도 이름과 겹치는 시 (광주: 광주광역시 / 경기 광주시). 도 없이 말하면 되묻는다
SHARED_NAMES = {city for cities in CITIES.values() for city in cities if city in TOP_LEVEL_REGIONS and city != "제주"}
SHARED_NAMES |= {name[:-1] for name, provinces in COUNTY_PROVINCES.items() if len(provinces) > 1}


def county_of(token: str) -> str | None:
    """'양평' · '양평군' → '양평군'. 목록에 없으면 None."""
    name = token if token.endswith("군") else f"{token}군"
    return name if name in COUNTY_PROVINCES else None


def provinces_of(name: str) -> tuple[str, ...]:
    """시·군 이름이 속한 시·도 줄임말들. '고성' → ('강원', '경남')."""
    if city := city_of(name):
        return (CITY_PROVINCE[city],)
    if county := county_of(name):
        return COUNTY_PROVINCES[county]
    return ()


def choices(name: str) -> list[str]:
    """같은 이름의 지역 후보 (공식 이름). '광주' → ['광주광역시', '경기도 광주시'], '고성' → ['강원특별자치도 고성군', '경상남도 고성군']."""
    out = [TOP_LEVEL_REGIONS[name][0]] if name in TOP_LEVEL_REGIONS else []
    if f"{name}시" in CITY_PROVINCE:
        out.append(f"{_PROVINCE_NAME[CITY_PROVINCE[f'{name}시']]} {name}시")
    out += [f"{_PROVINCE_NAME[p]} {name}군" for p in COUNTY_PROVINCES.get(f"{name}군", ())]
    return out


def city_of(token: str) -> str | None:
    """'수원' · '수원시' → '수원시'. 목록에 없으면 None. 시·도 이름(광주·제주)은 시로 보지 않는다."""
    if token in TOP_LEVEL_REGIONS or token in _ALIASES:
        return None
    name = token if token.endswith("시") else f"{token}시"
    return name if name in CITY_PROVINCE else None
_ADMIN_SUFFIXES = ("특별자치시", "특별자치도", "특별시", "광역시", "도", "시", "군", "구", "읍", "면", "동", "가", "리")
_LOWER_SUFFIXES = ("구", "읍", "면", "동", "가", "리")  # 시·도나 시·군 없이 말하면 여러 곳일 수 있는 단위


def canon(token: str) -> str:
    """'서울특별시' → '서울'처럼 시·도 이름을 줄임말로 맞춘다. 나머지는 그대로."""
    return _ALIASES.get(token, token)


def tokens(text: str) -> list[str]:
    return [canon(token) for token in re.findall(r"[가-힣0-9]+", text or "")]


def is_admin_token(token: str, prev: str | None = None) -> bool:
    """행정구역 이름처럼 보이는 낱말인지. prev는 바로 앞 낱말(앞이 행정구역이면 '리'·'면'·'동'을 더 너그럽게 본다)."""
    token = canon(token)
    return token in TOP_LEVEL_REGIONS or token in _ALIASES or bool(city_of(token)) or _suffix_place(token, prev)


# '시·구·동…'으로 끝나지만 지역이 아닌 흔한 낱말 (낱말 끝이 이것이면 지역으로 보지 않는다)
_STOP_ENDINGS = (
    "가구", "도구", "기구", "용구", "문구", "연구", "요구", "입구", "출구", "창구", "친구",
    "활동", "운동", "행동", "이동", "작동", "감동", "연동", "변동", "공동", "노동", "충동", "진동", "가동", "출동",
    "화면", "평면", "도면", "측면", "정면", "표면", "장면", "대면", "내면", "외면", "반면", "방면", "지면", "이면",
    "단면", "전면", "냉면", "라면", "짜장면", "비빔면", "볶음면",
    "지역", "구역", "영역", "무역", "전역", "권역", "해역",
)
_TWO_CHAR_GU = {"중구", "동구", "서구", "남구", "북구"}


def _suffix_place(token: str, prev: str | None = None) -> bool:
    """접미사로 보는 행정구역 판단. 짧은 낱말·흔한 낱말은 뺀다 (다시·혹시·전문가·화면·가구 …)."""
    if len(token) < 2:
        return False
    after_place = bool(prev) and is_admin_token(prev)
    if token.endswith(_STOP_ENDINGS) and not (after_place and token.endswith("동")):
        return False
    last = token[-1]
    if re.search(r"\d가$", token):  # 을지로3가, 성수동1가
        return True
    if last == "구":
        return len(token) >= 3 or token in _TWO_CHAR_GU
    if last in "시군읍":
        return len(token) >= 3
    if last == "면":
        return len(token) >= 3 or after_place
    if last == "리":  # 리는 읍·면 아래에만 있다
        return bool(prev) and canon(prev).endswith(("읍", "면"))
    if last == "동":
        return True
    return False  # '도'(시·도는 이름표로 따로), '가'(숫자 없으면), 그 밖


def looks_like_region(text: str) -> bool:
    """문장에 시·도/시·군·구/읍·면·동 이름이 들어 있는지."""
    return any(is_admin_token(token) for token in tokens(text))


def needs_parent(text: str) -> bool:
    """'강남구', '정자동'처럼 구·동 이름만 말했는지 (시·도나 시·군이 없으면 True).

    같은 이름이 여러 도시에 있을 수 있어(중구·동구·정자동 …) 시·도를 되묻는다.
    역·건물 이름이나 영어 지명은 해당하지 않는다.
    """
    words = [t for t in tokens(text) if is_admin_token(t)]
    if not words:
        return False
    has_parent = any(t in TOP_LEVEL_REGIONS or city_of(t) or t.endswith(("시", "군", "도")) for t in words)
    return not has_parent and all(t.endswith(_LOWER_SUFFIXES) for t in words)


def normalize(text: str) -> str:
    """시 이름에 도를 붙여 Google이 헷갈리지 않게 한다. '수원 영통구' → '경기도 수원시 영통구'.

    도·시·도 이름을 이미 말했으면 그대로 둔다. '광주'처럼 광역시와 겹치는 이름은 바꾸지 않는다.
    """
    words = (text or "").split()
    has_province = any(canon(w) in TOP_LEVEL_REGIONS for w in words)
    out = []
    for word in words:
        city = city_of(word)
        if city and not has_province:
            out += [_PROVINCE_NAME[CITY_PROVINCE[city]], city]
            has_province = True
        elif city:
            out.append(city)
        elif (county := county_of(word)) and word not in SHARED_NAMES:
            provinces = COUNTY_PROVINCES[county]
            if not has_province and len(provinces) == 1:
                out += [_PROVINCE_NAME[provinces[0]], county]  # '양평' → '경기도 양평군'
                has_province = True
            else:
                out.append(county)
        elif word.endswith("읍") and len(COUNTY_PROVINCES.get(county_of(word[:-1]) or "", ())) == 1 and not has_province:
            county = county_of(word[:-1])  # '예산읍' → '충청남도 예산군 예산읍'
            out += [_PROVINCE_NAME[COUNTY_PROVINCES[county][0]], county, word]
            has_province = True
        elif word in SHARED_NAMES and county_of(word) and has_province:
            out.append(f"{word}군")  # '강원 고성' → '강원 고성군'
        elif word in SHARED_NAMES and any(canon(w) != word and canon(w) in CITIES and word in CITIES[canon(w)] for w in words):
            out.append(f"{word}시")  # '경기 광주' → '경기 광주시'
        else:
            out.append(word)
    return " ".join(out)


def shared_name(text: str) -> str | None:
    """'광주'처럼 광역시와 도의 시 이름이 겹치는데 어느 쪽인지 말하지 않았으면 그 이름."""
    words = [canon(w) for w in (text or "").split()]
    if any(w in TOP_LEVEL_REGIONS and w not in SHARED_NAMES for w in words):
        return None  # '강원 고성', '경기 광주'
    for word in words:
        name = word[:-1] if word.endswith("군") and word[:-1] in SHARED_NAMES and county_of(word) else word
        if name in SHARED_NAMES and (len(words) == 1 or county_of(name)):
            return name
    return None


# 도시 이름이 흔한 낱말과 같은 경우 (구리=금속, 공주, 이천·사천=숫자, 양산=우산, 진주=보석, 청주=술 …)
HOMONYMS = {"구리", "공주", "이천", "사천", "양주", "양산", "진주", "화성", "청주", "구미", "경주", "광명", "상주",
            "영주", "용인", "오산", "동해", "안성"}
_LOC_PARTICLE = re.compile(r"(에서는|에서|에는|에|쪽|근처|주변|부근)$")
_PARTICLE = re.compile(r"(에서는|에서|에는|으로|로|에|의|은|는|이|가|을|를|쪽|근처|주변|부근)$")
_NEAR_WORDS = {"근처", "주변", "부근", "지역", "쪽", "일대", "인근"}
_STYLE_NEXT = re.compile(r"^(풍|스타일|느낌|컨셉|콘셉트|톤|색|빛|분위기|무드|테마)")
_NUMBER_NEXT = re.compile(r"^(만|천|백|억|원)")
_BUSINESS_NEXT = re.compile(r"^(카페|식당|매장|가게|업체|인테리어|주방|가구|조명|간판|자재|베이커리|주점|분식|한식|음식점)")
_INTENT = re.compile(r"업체|추천|찾아|알려|소개|검색|어디")
_ENGLISH = re.compile(r"\b(?:in|near|around|at)\s+((?:[A-Z][\w'-]*)(?:(?:,\s*|\s+)[A-Z][\w'-]*)*)")


def _strip(word: str) -> str:
    base = _PARTICLE.sub("", word)
    return base if len(base) >= 2 else word


def _homonym_is_place(word: str, base: str, nxt: str | None, message: str, prev: str | None = None) -> bool:
    """'구리'·'공주'·'음성'·'장수'처럼 다른 뜻도 있는 시·군 이름은 지역이라는 단서가 있을 때만 지역으로 본다."""
    if nxt and (_STYLE_NEXT.match(nxt) or _NUMBER_NEXT.match(nxt)):
        return False  # '공주 풍', '이천 만 원'
    if prev and canon(prev) in provinces_of(base):
        return True  # '충남 예산', '강원 고성'
    if base in MONEY_WORDS:
        return False  # '예산'은 기본이 돈: '예산에서 남는 돈', '예산에 맞는 업체'
    if word != base and _LOC_PARTICLE.search(word):
        return True  # '이천에서', '구리 근처'
    if nxt and (_strip(nxt) in _NEAR_WORDS or (is_admin_token(_strip(nxt)) and not city_of(_strip(nxt)))):
        return True  # '구리 근처', '구리 인창동'
    return bool(nxt and _BUSINESS_NEXT.match(nxt) and _INTENT.search(message))  # '공주 카페 업체', '사천 업체 추천'


def find_location(message: str) -> str | None:
    """문장에서 지역(시·도/시·군·구/읍·면·동, '○○역', 영어 'in Gangnam, Seoul')을 찾는다. 없으면 None.

    이어진 지역 낱말만 모은다: '서울 강남구에서 20평' → '서울 강남구'. 조사는 뗀다.
    """
    english = _ENGLISH.search(message or "")
    if english:
        return english.group(1).strip(" ,")
    words = re.findall(r"[가-힣A-Za-z0-9]+", message or "")
    run: list[str] = []
    for i, word in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else None
        prev = run[-1] if run else None
        found = None
        for cand in dict.fromkeys([word, _strip(word)]):  # 낱말 그대로 먼저 ('성수동1가'의 '가'는 조사가 아님)
            if cand in HOMONYMS or (county_of(cand) and not cand.endswith("군")):
                hit = _homonym_is_place(word, cand, nxt, message, prev)
            elif cand.endswith("역"):
                hit = len(cand) >= 3 and not cand.endswith(_STOP_ENDINGS)
            else:
                hit = is_admin_token(cand, prev)
            if hit:
                found = cand
                break
        if found:
            run.append(found)
        elif run:
            break
    return " ".join(run) or None
