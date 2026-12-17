"""Google Places API (New) 검색 — 서버에서만 호출한다.

키는 st.secrets에서만 읽는다.
- GOOGLE_MAPS_API_KEY: 검색(서버) 전용. 브라우저로 절대 보내지 않는다.
- GOOGLE_MAPS_BROWSER_KEY: 지도(브라우저) 전용. HTTP 리퍼러로 제한한 별도 키.
업체 정보는 저장하지 않고 검색할 때마다 Google에서 그대로 받아 온다.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache
from typing import Any

import regions

_log = logging.getLogger(__name__)
_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
MAX_PAGES = 3  # Text Search는 검색어 하나에 최대 60곳(20곳 × 3쪽)
_BUSINESS_FIELDS = (
    "id,displayName,formattedAddress,location,rating,userRatingCount,nationalPhoneNumber,"
    "internationalPhoneNumber,websiteUri,googleMapsUri,primaryType,primaryTypeDisplayName,types,"
    "addressComponents,businessStatus,editorialSummary,priceLevel,reviews"
)
_REGION_FIELDS = "id,displayName,formattedAddress,location,viewport,types,addressComponents"
# 지역 비교에 쓰는 행정구역 종류 (Google addressComponents.types)
_ADMIN_TYPES = ("administrative_area_level_1", "administrative_area_level_2", "locality",
                "sublocality_level_1", "sublocality_level_2")


class LocationError(ValueError):
    """지역을 하나로 정하지 못했을 때. kind: ambiguous / unresolved."""

    def __init__(self, message: str, kind: str = "unresolved", suggestions: list[str] | None = None):
        super().__init__(message)
        self.kind = kind
        self.suggestions = suggestions or []


def _secret(name: str) -> str | None:
    """st.secrets[name]. 파일이나 값이 없으면 None (앱은 멈추지 않고 안내 문구를 보여 준다)."""
    try:
        import streamlit as st

        value = st.secrets[name]
    except Exception:  # secrets.toml 없음, 키 없음, Streamlit 밖에서 실행
        return None
    value = str(value).strip()
    return value or None


def _key() -> str | None:
    return _secret("GOOGLE_MAPS_API_KEY")


def enabled() -> bool:
    return bool(_key())


def browser_key() -> str | None:
    """지도 표시용 브라우저 키. 검색용 서버 키(GOOGLE_MAPS_API_KEY)로 대신하지 않는다."""
    return _secret("GOOGLE_MAPS_BROWSER_KEY")


def _post(body: dict[str, Any], fields: str) -> dict[str, Any]:
    key = _key()
    if not key:
        raise RuntimeError("GOOGLE_MAPS_API_KEY가 설정되지 않았습니다.")
    request = urllib.request.Request(
        _SEARCH_URL, data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": key, "X-Goog-FieldMask": fields},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as err:
        try:
            detail = json.loads(err.read() or b"{}").get("error", {}).get("message", "")
        except (json.JSONDecodeError, AttributeError):
            detail = ""
        _log.warning("Google Places API가 HTTP %s를 반환했습니다: %s", err.code, detail[:200])
        if err.code == 429:
            raise RuntimeError("Google Places 요청 한도를 넘었어요 (HTTP 429). 잠시 후 다시 시도하거나 "
                               "Google Cloud 콘솔에서 할당량을 확인해 주세요.") from err
        if err.code in (401, 403):
            raise RuntimeError("Google 업체 검색 연결이 허용되지 않았어요 (HTTP %d). 잠시 후 다시 시도해 주세요. "
                               "계속되면 운영자가 Google Cloud에서 Places API (New) 사용 설정·결제 계정·키 제한을 "
                               "확인해야 해요." % err.code) from err
        raise RuntimeError(f"Google 업체 검색이 잠시 실패했어요 (HTTP {err.code}). 잠시 후 다시 시도해 주세요.") from err
    except urllib.error.URLError as err:
        _log.warning("Google Places API 연결 실패: %s", err.reason)
        raise RuntimeError("Google Places API에 연결할 수 없습니다. 네트워크를 확인해 주세요.") from err
    except (TimeoutError, OSError) as err:
        _log.warning("Google Places API 응답 지연: %s", type(err).__name__)
        raise RuntimeError("Google Places API 응답이 늦어요. 잠시 후 다시 시도해 주세요.") from err
    except (json.JSONDecodeError, TypeError) as err:
        raise RuntimeError("Google Places API 응답을 읽을 수 없습니다.") from err
    if not isinstance(payload, dict):
        raise RuntimeError("Google Places API 응답 형식이 올바르지 않습니다.")
    return payload


def _admin_parts(components: list[dict[str, Any]]) -> list[str]:
    """addressComponents → 비교용 행정구역 이름 (시·도는 줄임말로 정규화)."""
    parts = []
    for component in components or []:
        if any(t in _ADMIN_TYPES for t in component.get("types", [])):
            parts.append(regions.canon(component.get("longText", "")))
    return parts


def parse_business(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Google 응답 한 곳 → 화면용 딕셔너리. 좌표나 Place ID가 없으면 버린다 (지어내지 않음)."""
    try:
        location = raw["location"]
        latitude, longitude = float(location["latitude"]), float(location["longitude"])
        place_id = str(raw["id"])
    except (KeyError, TypeError, ValueError):
        return None
    reviews = [
        (review.get("text") or review.get("originalText") or {}).get("text", "")
        for review in raw.get("reviews") or []
    ]
    return {
        "place_id": place_id,
        "name": (raw.get("displayName") or {}).get("text", ""),
        "address": raw.get("formattedAddress", ""),
        "latitude": latitude,
        "longitude": longitude,
        "rating": raw.get("rating"),
        "review_count": raw.get("userRatingCount"),
        "phone": raw.get("nationalPhoneNumber"),
        "phone_international": raw.get("internationalPhoneNumber"),
        "website": raw.get("websiteUri"),
        "maps_url": raw.get("googleMapsUri"),
        "category": (raw.get("primaryTypeDisplayName") or {}).get("text"),
        "primary_type": raw.get("primaryType"),
        "types": list(raw.get("types") or []),
        "status": raw.get("businessStatus"),
        "summary": (raw.get("editorialSummary") or {}).get("text"),
        "price_level": raw.get("priceLevel"),
        "reviews": [text for text in reviews if text],
        "admin_parts": _admin_parts(raw.get("addressComponents")),
    }


def directions_url(business: dict[str, Any]) -> str:
    query = urllib.parse.urlencode({
        "api": 1, "destination": f"{business['name']} {business['address']}".strip(),
        "destination_place_id": business["place_id"],
    })
    return f"https://www.google.com/maps/dir/?{query}"


def maps_url(business: dict[str, Any]) -> str:
    """Google이 준 googleMapsUri를 우선 쓰고, 없으면 Place ID로 연다."""
    if business.get("maps_url"):
        return business["maps_url"]
    query = urllib.parse.urlencode({"api": 1, "query": business["name"], "query_place_id": business["place_id"]})
    return f"https://www.google.com/maps/search/?{query}"


def search_url(query: str) -> str:
    """Google 지도에서 같은 검색어로 찾아보는 링크."""
    return "https://www.google.com/maps/search/?" + urllib.parse.urlencode({"api": 1, "query": query})


def call_url(business: dict[str, Any]) -> str | None:
    number = business.get("phone_international") or business.get("phone")
    digits = "".join(ch for ch in number or "" if ch.isdigit() or ch == "+")
    return f"tel:{digits}" if digits else None


# 지역 확인 --------------------------------------------------------------------------------

@lru_cache(maxsize=256)
def _resolve_cached(text: str) -> tuple:
    payload = _post({"textQuery": text, "languageCode": "ko", "regionCode": "KR", "pageSize": 5},
                    ",".join(f"places.{f}" for f in _REGION_FIELDS.split(",")))
    found = payload.get("places") or []
    political = [p for p in found if "political" in (p.get("types") or [])]
    if political:
        options = {}
        for p in political:
            parts = tuple(_admin_parts(p.get("addressComponents")))
            if parts:
                options.setdefault(frozenset(parts), p)
        # 더 넓은 지역이 더 좁은 지역을 포함하면(예: 서울 ⊃ 서울 강남구) 같은 후보로 본다
        keys = list(options)
        distinct = [k for k in keys if not any(k < other for other in keys)]
        if len(distinct) > 1:
            labels = [options[k].get("formattedAddress") or options[k]["displayName"]["text"] for k in distinct]
            raise LocationError(f"'{text}'이(가) 여러 곳에 있어요: {', '.join(labels[:5])}. 시·도를 함께 말씀해 주세요.",
                                "ambiguous", labels)
        chosen = political[0]  # Google이 가장 잘 맞는다고 본 지역
        source = "Google 지역 검색"
    elif found:
        chosen = found[0]  # 역·건물 같은 장소: 그 장소가 있는 시·군·구 안에서 찾는다
        source = f"Google 장소 검색 ({(chosen.get('displayName') or {}).get('text', '')})"
    else:
        raise LocationError(f"'{text}'을(를) Google에서 찾지 못했어요. 시·군·구나 동 이름으로 말씀해 주세요.")
    parts = _admin_parts(chosen.get("addressComponents"))
    if not parts:
        raise LocationError(f"'{text}'의 행정구역을 확인할 수 없어요. 더 구체적인 지역을 말씀해 주세요.")
    if source != "Google 지역 검색":
        # 장소라면 시·도 + 시·군·구까지만 (너무 좁으면 업체가 없다)
        components = chosen.get("addressComponents") or []
        keep = ("administrative_area_level_1", "locality", "sublocality_level_1")
        parts = [regions.canon(c["longText"]) for c in components if any(t in keep for t in c.get("types", []))]
    location = chosen.get("location") or {}
    viewport = chosen.get("viewport")
    try:
        center = (float(location["latitude"]), float(location["longitude"]))
    except (KeyError, TypeError, ValueError) as err:
        raise LocationError(f"'{text}'의 좌표를 Google이 주지 않았어요.") from err
    names = [c["longText"] for c in reversed(chosen.get("addressComponents") or [])
             if any(t in _ADMIN_TYPES for t in c.get("types", []))]
    label = " ".join(dict.fromkeys(names)) or text
    return (tuple(parts), label, center, json.dumps(viewport) if viewport else "", source)


def resolve_location(text: str) -> dict[str, Any]:
    """지역 이름을 Google로 확인한다. 실패하면 LocationError (전국으로 넓히지 않는다)."""
    text = " ".join((text or "").split())
    if not text:
        raise LocationError("어느 지역 업체를 찾을까요? 예: 서울 강남구, 부산 해운대구, 제주시")
    parts, label, center, viewport, source = _resolve_cached(text)
    return {"parts": list(parts), "label": label, "latitude": center[0], "longitude": center[1],
            "viewport": json.loads(viewport) if viewport else None, "source": source, "query": text}


def in_location(business: dict[str, Any], location: dict[str, Any]) -> bool:
    """업체 주소의 행정구역(Google addressComponents)이 고른 지역을 모두 포함하는지."""
    have = set(business.get("admin_parts") or [])
    return bool(location["parts"]) and all(part in have for part in location["parts"])


# 업체 검색 --------------------------------------------------------------------------------

def search_text(query: str, location: dict[str, Any], max_pages: int = 2, page_token: str | None = None) -> tuple[list[dict[str, Any]], str | None, int]:
    """한 검색어로 업체를 찾는다. (업체 목록, 다음 쪽 토큰, Google 응답 수)

    지역의 viewport가 있으면 그 사각형 안으로 제한(locationRestriction)한다.
    """
    body: dict[str, Any] = {"textQuery": query, "languageCode": "ko", "regionCode": "KR", "pageSize": 20}
    if location.get("viewport"):
        body["locationRestriction"] = {"rectangle": location["viewport"]}
    else:
        body["locationBias"] = {"circle": {"center": {"latitude": location["latitude"],
                                                      "longitude": location["longitude"]}, "radius": 20000.0}}
    results: list[dict[str, Any]] = []
    raw_count = 0
    token = page_token
    for _ in range(max(1, min(max_pages, MAX_PAGES))):
        page_body = {**body, **({"pageToken": token} if token else {})}
        payload = _post(page_body, ",".join(f"places.{f}" for f in _BUSINESS_FIELDS.split(",")) + ",nextPageToken")
        raw = payload.get("places") or []
        raw_count += len(raw)
        results += [b for b in (parse_business(p) for p in raw) if b]
        token = payload.get("nextPageToken")
        if not token:
            break
    return results, token, raw_count
