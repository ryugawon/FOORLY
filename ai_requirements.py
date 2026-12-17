"""AI 요구사항 분석: 자연어 요청 → 검색 조건 + 후속 요청(더 저렴하게, 3번 교체 등) 판별.

규칙 기반으로 먼저 뽑고, OPENAI_API_KEY가 있으면 GPT가 빈 값을 채운다(서비스가 아는 값만 남김).
고객이 말하지 않은 조건은 None으로 둔다.
"""

from __future__ import annotations

import json
import re
from typing import Any

import llm
import mock_ai
import regions

FIELDS = ("location", "category", "business_type", "size_pyeong", "budget_manwon", "style", "specifics")
LABELS = {"location": "지역", "category": "업체 분야", "business_type": "매장 업종", "size_pyeong": "면적",
          "budget_manwon": "예산", "style": "선호 스타일", "specifics": "특별 요구"}

# 업체 분야: 검색어, 관련 판단 키워드, Google 장소 유형
CATEGORIES: dict[str, dict[str, Any]] = {
    "인테리어": {"queries": ["인테리어", "인테리어 업체", "실내건축"],
              "detect": ["인테리어", "interior", "실내건축", "리모델링", "시공"],
              "strong": ["인테리어", "interior", "실내건축", "리모델링", "테리어"],
              "weak": ["디자인", "design", "시공", "공간", "건축", "스튜디오"],
              "types": {"general_contractor", "interior_designer"}},
    "주방설비": {"queries": ["업소용 주방설비", "주방기기", "업소용 주방용품"],
              "detect": ["주방", "kitchen", "설비"],
              "strong": ["주방", "kitchen", "업소용", "냉장", "후드"], "weak": ["설비", "기기"],
              "types": set()},
    "가구": {"queries": ["업소용 가구", "가구"], "detect": ["가구", "furniture", "테이블", "의자"],
           "strong": ["가구", "furniture", "퍼니처", "체어"], "weak": ["의자", "테이블", "리빙"],
           "types": {"furniture_store"}},
    "조명": {"queries": ["조명"], "detect": ["조명", "lighting", "lamp", "led"],
           "strong": ["조명", "lighting", "라이팅"], "weak": ["led", "램프", "전기"],
           "types": {"lighting_store"}},
    "간판": {"queries": ["간판", "간판 제작"], "detect": ["간판", "signage", "sign"],
           "strong": ["간판", "사인", "signage"], "weak": ["광고", "현수막"], "types": set()},
    "자재": {"queries": ["인테리어 자재", "건축자재", "타일"], "detect": ["자재", "material", "타일", "tile", "목재"],
           "strong": ["자재", "타일", "tile", "목재", "material", "마감재"], "weak": ["건재", "도기"],
           "types": {"hardware_store", "home_improvement_store"}},
}
for _info in CATEGORIES.values():
    _info["keywords"] = _info["strong"] + _info["weak"]
_EN_BUSINESS = {"cafe": "카페", "coffee": "카페", "bakery": "베이커리", "pub": "주점", "bar": "주점",
                "restaurant": "식당", "식당": "식당", "레스토랑": "식당"}
_EN_STYLE = {"modern": "모던", "minimal": "미니멀", "casual": "캐주얼", "natural": "내추럴", "vintage": "빈티지",
             "industrial": "인더스트리얼", "antique": "앤티크", "retro": "복고"}
_ORDINALS = {"첫": 1, "두": 2, "세": 3, "네": 4, "first": 1, "second": 2, "third": 3, "fourth": 4,
             "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}


def empty() -> dict[str, Any]:
    return {field: None for field in FIELDS}


def _location(message: str) -> str | None:
    """문장 속 지역. 채팅·푸리와 같은 규칙을 쓴다 (regions.find_location)."""
    return regions.find_location(message)


def _category(message: str) -> str | None:
    low = message.lower()
    return next((name for name, info in CATEGORIES.items() if any(k in low for k in info["detect"])), None)


def _business_type(message: str, parsed: dict[str, Any]) -> str | None:
    if parsed.get("business_type"):
        return parsed["business_type"]
    low = message.lower()
    return next((ko for en, ko in _EN_BUSINESS.items() if re.search(rf"\b{re.escape(en)}\b", low) or en in message), None)


def _size(message: str, parsed: dict[str, Any]) -> int | None:
    if parsed.get("size_pyeong"):
        return parsed["size_pyeong"]
    match = re.search(r"(\d+(?:\.\d+)?)\s*-?\s*pyeong", message, re.I)
    if match:
        return round(float(match.group(1)))
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:sqm|m2|square meters?)", message, re.I)
    return round(float(match.group(1)) / 3.3058) if match else None


def _budget(message: str, parsed: dict[str, Any]) -> int | None:
    if parsed.get("budget_manwon"):
        return parsed["budget_manwon"]
    match = re.search(r"budget[^0-9]{0,20}([\d.,]+)\s*(million|억|만)", message, re.I)
    if not match:
        return None
    number = float(match.group(1).replace(",", ""))
    return round(number * {"million": 100, "억": 10000, "만": 1}[match.group(2).lower()])


def _style(message: str, parsed: dict[str, Any]) -> str | None:
    if parsed.get("style"):
        return parsed["style"]
    low = message.lower()
    return next((ko for en, ko in _EN_STYLE.items() if en in low), None)


def _specifics(message: str) -> list[str] | None:
    found = [m.strip() for m in re.findall(r"([가-힣A-Za-z ]{2,20}?)\s*전문", message)]
    found += [m.strip() for m in re.findall(r"speciali[sz]\w*\s+in\s+([\w\s-]{3,40}?)(?:\s+for\b|\s+in\b|[,.]|$)", message, re.I)]
    cleaned = []
    for item in found:
        item = re.sub(r"^(?:(?:이|그|저|좀|꼭|주로|요즘|최근)\s+)+", "", item).strip()
        if item and item not in cleaned:
            cleaned.append(item)
    return cleaned or None


def _gpt_fill(message: str, result: dict[str, Any]) -> dict[str, Any]:
    """GPT가 연결돼 있으면 빈 값만 채운다. 서비스가 아는 값만 받는다."""
    if not llm.enabled():
        return result
    system = ("사용자 요청에서 업체 검색 조건을 JSON으로 뽑아라. 키: location(한국 지역명, 한국어), "
              f"category({', '.join(CATEGORIES)} 중 하나), business_type, size_pyeong(정수, 평), budget_manwon(정수, 만 원), "
              f"style({', '.join(mock_ai.STYLES_INFO)} 중 하나), specifics(문자열 배열). 말하지 않은 값은 null. 지어내지 마라.")
    raw = llm._chat(system, message, json_mode=True)
    try:
        data = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return result
    checks = {
        "location": lambda v: isinstance(v, str) and 1 < len(v) < 40,
        "category": lambda v: v in CATEGORIES,
        "business_type": lambda v: isinstance(v, str) and 0 < len(v) < 15,
        "size_pyeong": lambda v: isinstance(v, int) and 1 <= v <= 1000,
        "budget_manwon": lambda v: isinstance(v, int) and 10 <= v <= 1000000,
        "style": lambda v: v in mock_ai.STYLES_INFO,
        "specifics": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    }
    for field, ok in checks.items():
        if result.get(field) is None and data.get(field) is not None and ok(data[field]):
            result[field] = data[field]
    return result


def analyze(message: str) -> dict[str, Any]:
    """자연어 요청 → 조건 딕셔너리 (말하지 않은 값은 None)."""
    parsed = mock_ai.parse_request(message)
    result = {
        "location": _location(message),
        "category": _category(message),
        "business_type": _business_type(message, parsed),
        "size_pyeong": _size(message, parsed),
        "budget_manwon": _budget(message, parsed),
        "style": _style(message, parsed),
        "specifics": _specifics(message),
    }
    return _gpt_fill(message, result)


def merge(previous: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    """이전 조건을 지키고, 새로 말한 값만 바꾼다."""
    merged = dict(previous or empty())
    for field in FIELDS:
        if new.get(field) is not None:
            merged[field] = new[field]
    return merged


def followup(message: str) -> dict[str, Any] | None:
    """이전 추천을 다듬는 요청인지. 반환 예: {"action": "replace", "index": 3}."""
    low = message.lower()
    rank = re.search(r"(\d)\s*번(?:째)?", message) or re.search(r"(첫|두|세|네)\s*번째", message) \
        or re.search(r"\b(first|second|third|fourth|1st|2nd|3rd|4th)\b", low)
    if rank and re.search(r"바꿔|교체|대신|다른|빼|replace|swap|change", low):
        value = rank.group(1)
        index = int(value) if value.isdigit() else _ORDINALS[value]
        if 1 <= index <= 4:
            return {"action": "replace", "index": index}
    if re.search(r"(?:4|네)\s*곳\s*더|더\s*(?:찾아|보여|추천)|다른\s*(?:4|네)\s*곳|\bfour more\b|\bmore (?:companies|businesses|options)\b|\b4 more\b", low):
        return {"action": "more"}
    if re.search(r"저렴|싼\s*곳|싸게|가성비|affordable|cheaper|budget[- ]friendly|less expensive", low):
        return {"action": "affordable"}
    if re.search(r"가까운|가깝|closer|nearer|near me|my location|내\s*위치", low):
        origin = _location(message)
        return {"action": "closer", "origin": origin}
    only = re.search(r"([가-힣A-Za-z ]{2,20}?)\s*(?:전문(?:\s*업체)?)?\s*만\s*(?:보여|추천|찾아)", message) \
        or re.search(r"\bonly\s+([\w\s-]{3,40}?)\s+(?:specialists?|companies|businesses)\b", low) \
        or re.search(r"\bshow only\s+([\w\s-]{3,40})", low)
    if only:
        return {"action": "only", "term": only.group(1).strip()}
    return None


def summary(req: dict[str, Any]) -> list[tuple[str, str]]:
    """화면에 보여 줄 (항목, 값). 말하지 않은 값은 '말하지 않음'."""
    out = []
    for field in FIELDS:
        value = req.get(field)
        if value is None:
            shown = "말하지 않음"
        elif field == "size_pyeong":
            shown = f"{value}평"
        elif field == "budget_manwon":
            shown = f"{value:,}만 원"
        elif field == "specifics":
            shown = ", ".join(value)
        else:
            shown = str(value)
        out.append((LABELS[field], shown))
    return out
