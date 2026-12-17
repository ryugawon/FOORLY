"""업체 거르기·순위·추천 설명 + 대화 진행.

- 확인된 정보(verified): Google Places가 준 값만 그대로 인용한다.
- AI 평가(assessment): 확인된 정보를 근거로 한 판단이며, 그렇게 표시한다.
포트폴리오·경력·전문 분야·가격을 지어내지 않는다. 4곳이 안 되면 있는 만큼만 보여 준다.
"""

from __future__ import annotations

import logging
import math
from typing import Any

import ai_requirements as reqs
import google_places as gp
import regions

_log = logging.getLogger(__name__)
COUNT = 4
_FOOD_TYPES = {"cafe", "restaurant", "bar", "bakery", "coffee_shop", "meal_takeaway", "meal_delivery", "food",
               "korean_restaurant", "fast_food_restaurant", "dessert_shop", "pub"}
_COMMERCIAL = ["상업", "상가", "매장", "점포", "카페", "식당", "레스토랑", "commercial", "store", "shop"]
_PRICE = {"PRICE_LEVEL_FREE": 0, "PRICE_LEVEL_INEXPENSIVE": 1, "PRICE_LEVEL_MODERATE": 2,
          "PRICE_LEVEL_EXPENSIVE": 3, "PRICE_LEVEL_VERY_EXPENSIVE": 4}


def new_state() -> dict[str, Any]:
    return {"req": None, "location": None, "pool": [], "shown": [], "excluded": [], "tokens": {},
            "queries": [], "mode": {}, "origin": None}


# 검색 ------------------------------------------------------------------------------------

def build_queries(req: dict[str, Any], location: dict[str, Any]) -> list[str]:
    """지역을 넣은 검색어. 요청에 맞춘 구체적인 것부터, 넓은 것 순서."""
    terms = reqs.CATEGORIES[req.get("category") or "인테리어"]["queries"]
    where = location["label"]
    queries = []
    for extra in (req.get("business_type"), req.get("style")):
        if extra:
            queries.append(f"{where} {extra} {terms[0]}")
    queries += [f"{where} {term}" for term in terms]
    return list(dict.fromkeys(queries))


def _text(business: dict[str, Any]) -> str:
    return " ".join(filter(None, [business["name"], business.get("category"), business.get("summary"),
                                  *business.get("reviews", [])])).lower()


def relevant(business: dict[str, Any], category: str) -> bool:
    """요청 분야와 관련 있는 업체인지. 카페·식당·식료품점 자체 같은 엉뚱한 결과는 뺀다."""
    if business.get("status") == "CLOSED_PERMANENTLY":
        return False
    info = reqs.CATEGORIES[category]
    types, name = set(business.get("types") or []), business["name"].lower()
    if (business.get("primary_type") in _FOOD_TYPES or types & _FOOD_TYPES or "grocery_store" in types) \
            and not any(k in name for k in info["strong"]):
        return False
    text = _text(business)
    return any(k in text for k in info["strong"]) or bool(types & info["types"]) \
        or sum(k in name for k in info["weak"]) >= 1 and bool(types & {"general_contractor", "interior_designer"})


def gather(state: dict[str, Any], need: int) -> None:
    """후보가 need곳이 될 때까지 검색어·다음 쪽을 차례로 쓴다. 같은 업체는 한 번만."""
    req, location = state["req"], state["location"]
    category = req.get("category") or "인테리어"
    known = {b["place_id"] for b in state["pool"]}
    raw_total = 0
    for query in state["queries"]:
        token = state["tokens"].get(query, "")
        if token is None:  # 이 검색어는 끝까지 봤다
            continue
        available = [b for b in state["pool"] if b["place_id"] not in state["excluded"]]
        if len(available) >= need:
            break
        found, next_token, raw = gp.search_text(query, location, max_pages=1, page_token=token or None)
        raw_total += raw
        state["tokens"][query] = next_token
        for business in found:
            if business["place_id"] in known:
                continue
            known.add(business["place_id"])
            if gp.in_location(business, location) and relevant(business, category):
                state["pool"].append(business)
    _log.info("Google Places search: location=%r parts=%s center=(%.6f,%.6f) google_results=%d pool=%d",
              location["label"], location["parts"], location["latitude"], location["longitude"],
              raw_total, len(state["pool"]))


# 순위·설명 --------------------------------------------------------------------------------

def _distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def evaluate(business: dict[str, Any], req: dict[str, Any], mode: dict[str, Any], origin: dict | None) -> dict[str, Any]:
    """점수와 근거. verified = Google 정보 인용, assessment = 그 근거로 한 AI 판단."""
    text, name = _text(business), business["name"].lower()
    info = reqs.CATEGORIES[req.get("category") or "인테리어"]
    verified, score = [], 0.0

    def where(term: str) -> str:
        if term in name:
            return "업체명"
        if business.get("category") and term in business["category"].lower():
            return "Google 분류"
        if business.get("summary") and term in business["summary"].lower():
            return "Google 소개글"
        return "Google 리뷰"

    hits = [k for k in info["strong"] if k in text]
    weak = [k for k in info["weak"] if k in text]
    if hits:
        score += 30
        verified.append(f"{where(hits[0])}에 '{hits[0]}' 표시")
    elif weak:
        score += 8
        verified.append(f"{where(weak[0])}에 '{weak[0]}' 표시")
    if set(business.get("types") or []) & info["types"]:
        score += 10
    if business.get("category"):
        verified.append(f"Google 분류: {business['category']}")
    matched_terms = []
    for term, weight in ((req.get("business_type"), 20), (req.get("style"), 8)):
        if term and term.lower() in text:
            score += weight
            matched_terms.append(term)
            verified.append(f"{where(term.lower())}에 '{term}' 언급")
    for spec in req.get("specifics") or []:
        words = [w for w in spec.lower().split() if len(w) > 1]
        if words and all(w in text for w in words):
            score += 12
            matched_terms.append(spec)
            verified.append(f"'{spec}' 관련 단어가 업체 정보에 있음")
    commercial = [c for c in _COMMERCIAL if c in text]
    if commercial:
        score += 6
    rating, count = business.get("rating"), business.get("review_count") or 0
    if rating:
        confidence = min(1.0, math.log10(count + 1) / 2)
        score += rating / 5 * 25 * confidence
        verified.append(f"Google 평점 {rating} (리뷰 {count:,}개)")
    if business.get("phone"):
        score += 2
    if business.get("website"):
        score += 2
        verified.append("웹사이트 등록됨")
    distance = None
    if origin:
        distance = _distance_km((origin["latitude"], origin["longitude"]), (business["latitude"], business["longitude"]))
        verified.append(f"기준 위치({origin['label']})에서 직선 약 {distance:.1f}km")
        if mode.get("closer"):
            score += max(0.0, 30 - distance * 6)
    price = _PRICE.get(business.get("price_level") or "")
    if mode.get("affordable") and price is not None:
        score += (4 - price) * 5
        verified.append(f"Google 가격대 {price}/4")

    # AI 평가: 확인된 근거만으로 판단한다
    parts = []
    if matched_terms:
        parts.append(f"업체 정보에서 {', '.join(repr(t) for t in matched_terms)} 관련 근거가 확인돼 요청과 잘 맞는 편이에요")
    elif hits:
        parts.append(f"요청한 {req.get('category') or '인테리어'} 분야 업체로 확인돼요. 다만 "
                     f"{req.get('business_type') or '요청 업종'}·스타일 경험은 Google 정보에 없어 포트폴리오로 직접 확인해야 해요")
    else:
        parts.append("Google 분류상 관련 업체지만 구체적인 근거는 적어요")
    if rating and count >= 20:
        parts.append(f"리뷰 {count:,}개 기준 평점 {rating}로 평가가 안정적이에요")
    elif rating:
        parts.append(f"평점 {rating}이지만 리뷰가 {count}개뿐이라 참고만 하세요")
    else:
        parts.append("Google 평점이 아직 없어요")
    return {**business, "score": round(score, 1), "verified": verified, "assessment": ". ".join(parts) + ".",
            "distance_km": distance}


def ranked(state: dict[str, Any]) -> list[dict[str, Any]]:
    mode, origin, req = state["mode"], state["origin"], state["req"]
    scored = [evaluate(b, req, mode, origin) for b in state["pool"] if b["place_id"] not in state["excluded"]]
    only = mode.get("only")
    if only:
        words = [w for w in only.lower().split() if len(w) > 1]
        scored = [b for b in scored if all(w in _text(b) for w in words)]
    key = (lambda b: (b["distance_km"], -b["score"])) if mode.get("closer") and origin else (lambda b: -b["score"])
    return sorted(scored, key=key)


def pick(state: dict[str, Any], keep: list[str] | None = None) -> list[dict[str, Any]]:
    """keep 자리는 그대로 두고 빈자리를 순위대로 채운다."""
    order = ranked(state)
    by_id = {b["place_id"]: b for b in order}
    slots = [by_id.get(pid) if pid else None for pid in (keep or [])][:COUNT]
    slots += [None] * (COUNT - len(slots))
    used = {b["place_id"] for b in slots if b}
    rest = iter(b for b in order if b["place_id"] not in used)
    filled = [slot or next(rest, None) for slot in slots]
    result = [b for b in filled if b]
    state["shown"] = [b["place_id"] for b in result]
    return result


# 대화 한 턴 ------------------------------------------------------------------------------

def _short(name: str) -> str:
    """'강원특별자치도 고성군' → '강원 고성', '광주광역시' → '광주광역시'."""
    parts = name.split()
    return f"{regions.canon(parts[0])} {parts[1][:-1]}" if len(parts) == 2 else name


def resolve(text: str) -> dict[str, Any]:
    """Google로 지역을 확인한다. '중구'·'정자동'처럼 구·동 이름만 말하면 같은 이름이 여러 도시에
    있을 수 있어 시·도를 먼저 묻는다 (Google은 그중 한 곳을 골라 버린다)."""
    if shared := regions.shared_name(text):
        options = regions.choices(shared)
        raise gp.LocationError(f"'{shared}'은(는) {', '.join(options)} 두 곳이 있어요. 어느 쪽인지 말씀해 주세요. "
                               f"예: {' 또는 '.join(_short(o) for o in options)}", "ambiguous", options)
    text = regions.normalize(text)
    if regions.needs_parent(text):
        raise gp.LocationError(f"'{text}'은(는) 여러 도시에 같은 이름이 있을 수 있어요. "
                               f"시·도를 함께 말씀해 주세요. 예: 서울 {text}", "ambiguous")
    return gp.resolve_location(text)


def find(region: str, category: str = "인테리어", keyword: str = "", limit: int = 15) -> dict[str, Any]:
    """지역 + 분야로 실제 업체를 찾아 관련성 순으로 돌려준다 (업체 찾기 지도·채팅·푸리가 함께 씀).

    반환: location, businesses(점수·근거 포함), query. 지역을 못 정하면 LocationError, API 실패는 RuntimeError.
    """
    location = resolve(region)
    req = {**reqs.empty(), "location": region, "category": category}
    state = {**new_state(), "req": req, "location": location}
    state["queries"] = ([f"{location['label']} {keyword.strip()}"] if keyword.strip() else []) + build_queries(req, location)
    gather(state, limit)
    businesses = ranked(state)[:limit]
    return {"location": location, "businesses": businesses, "query": state["queries"][0]}


def _missing_note(req: dict[str, Any]) -> str:
    notes = []
    if req.get("budget_manwon") or req.get("size_pyeong"):
        notes.append("예산·면적에 맞는지는 Google 정보로 판단할 수 없어 견적으로 확인해야 해요")
    notes.append("가격(평당 단가)은 Google에 없어서 보여 드리지 않아요")
    return " · ".join(notes)


def handle(message: str, state: dict[str, Any] | None) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    """(답변 마크다운, 새 상태, 추천 업체 최대 4곳). 지역·API 오류는 답변으로 알린다."""
    state = dict(state or new_state())
    try:
        return _handle(message, state)
    except (gp.LocationError, RuntimeError) as err:
        return f"업체를 찾지 못했어요. {err}", state, list(state.get("current") or [])


def _handle(message: str, state: dict[str, Any]) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    action = reqs.followup(message) if state.get("location") and state.get("current") is not None else None
    previous = [b for b in (state.get("current") or [])]

    if action is None:
        new = reqs.analyze(message)
        merged = reqs.merge(state.get("req"), new)
        if not merged.get("category"):
            merged["category"] = "인테리어"
        if not merged.get("location"):
            state["req"] = merged
            return ("어느 지역 업체를 찾을까요? 예: 서울 강남구, 부산 해운대구, 제주시 (전국 가능)", state, previous)
        location_changed = merged["location"] != (state.get("req") or {}).get("location")
        changed = location_changed or any(merged.get(f) != (state.get("req") or {}).get(f) for f in reqs.FIELDS)
        state["req"] = merged
        if location_changed or not state.get("location"):
            state["location"] = resolve(merged["location"])
        if changed:
            state.update(pool=[], excluded=[], tokens={}, mode={}, origin=None,
                         queries=build_queries(merged, state["location"]))
        gather(state, COUNT)
        result = pick(state)
        intro = f"**{state['location']['label']}**에서 요청에 맞는 실제 업체를 Google Places로 찾아 비교했어요."
    elif action["action"] == "replace":
        index = action["index"]
        if index > len(state["shown"]):
            return (f"{index}번 추천이 없어요. 지금 {len(state['shown'])}곳을 보여 드리고 있어요.", state, previous)
        state["excluded"] = [*state["excluded"], state["shown"][index - 1]]
        gather(state, COUNT)
        keep = [pid if i != index - 1 else None for i, pid in enumerate(state["shown"])]
        result = pick(state, keep)
        intro = f"{index:02d}번을 다른 업체로 바꿨어요. 나머지 추천은 그대로예요."
    elif action["action"] == "more":
        state["excluded"] = [*state["excluded"], *state["shown"]]
        gather(state, COUNT)
        result = pick(state)
        intro = "앞에서 보여 드린 곳을 빼고 새 업체를 찾았어요. 이전 조건은 그대로예요."
    elif action["action"] == "affordable":
        state["mode"] = {**state["mode"], "affordable": True}
        result = pick(state)
        has_price = any(b.get("price_level") for b in state["pool"])
        intro = ("Google 가격대 정보가 있는 곳은 저렴한 순으로 반영했어요." if has_price else
                 "Google Places에는 이 업체들의 가격 정보가 없어서 더 저렴한 곳을 가려낼 수 없어요. "
                 "실제 비용은 견적을 받아 비교해 주세요. 순위는 그대로예요.")
    elif action["action"] == "closer":
        if not action.get("origin"):
            return ("기준 위치를 알려 주세요. 예: '강남역에서 가까운 곳', '역삼동 근처로'", state, previous)
        state["origin"] = resolve(action["origin"])
        state["mode"] = {**state["mode"], "closer": True}
        result = pick(state)
        intro = f"**{state['origin']['label']}**에서 가까운 순으로 다시 골랐어요. 찾는 지역은 그대로예요."
    else:  # only
        state["mode"] = {**state["mode"], "only": action["term"]}
        gather(state, COUNT * 3)
        result = pick(state)
        intro = f"업체 정보에 '{action['term']}' 관련 단어가 확인된 곳만 남겼어요."

    state["current"] = result
    lines = [intro]
    if not result:
        lines.append("조건에 맞는 실제 업체를 찾지 못했어요. 지역을 넓히거나 조건을 줄여 보세요. 없는 업체를 만들어 채우지 않아요.")
    elif len(result) < COUNT:
        lines.append(f"조건에 맞는 업체가 **{len(result)}곳**뿐이라 그만큼만 보여 드려요. 4곳을 채우려고 업체를 지어내지 않아요.")
    for i, b in enumerate(result, 1):
        lines.append(f"\n**{i:02d}. {b['name']}** — {b['assessment']}")
    lines.append(f"\n:gray[{_missing_note(state['req'])}. 다듬기 예: '3번 바꿔줘', '4곳 더', '더 저렴한 곳', "
                 "'강남역에서 가까운 곳', '카페 인테리어 전문만 보여줘']")
    return "\n".join(lines), state, result
