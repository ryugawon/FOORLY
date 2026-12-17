"""FOORLY 백엔드: 업체 데이터·추천, 견적 문의, 이벤트·KPI, AI 상담 대화.

업체 정보는 시연용 가상 데이터다. 문의·이벤트 저장소는 호출하는 쪽(앱 세션)이 넘겨주는
리스트를 쓰므로, 나중에 DB로 바꿀 때 이 모듈만 고치면 된다.
"""

from __future__ import annotations

import html
import logging
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import google_places
import recommender
import regions

import llm
import mock_ai

_log = logging.getLogger(__name__)
VENDOR_CATEGORIES = ["인테리어", "주방설비", "가구", "간판", "조명", "브랜딩"]  # 기획서 10쪽
MAX_REQUEST_VENDORS = 3  # 기획서 10쪽: 최대 3곳 동시 요청
INQUIRY_STATUSES = ["신규", "응답", "상담", "계약"]  # 신규→응답(수락, 연락처 공개)→상담→계약
CHAT_HISTORY_RETENTION_DAYS = 90
CHAT_HISTORY_CHANNELS = {"planner", "foori", "recommendation", "quote_note"}
ALL_TYPES = mock_ai.BUSINESS_TYPES


def _p(title: str, type_: str, size: int, style: str, cost: int, note: str) -> dict[str, Any]:
    return {"title": title, "type": type_, "size": size, "style": style, "cost": cost, "note": note}


VENDORS: list[dict[str, Any]] = [
    # 인테리어
    {
        "id": "v-int-01", "name": "모노폼 인테리어", "category": "인테리어",
        "business_types": ["카페", "베이커리"], "styles": ["미니멀", "모던"],
        "region": "서울 성동구", "min_budget": 1500, "rating": 4.8, "reviews": 62,
        "response": "평균 2시간 내 응답", "verified": True,
        "intro": "15~30평 소형 카페를 주로 시공하는 F&B 전문 스튜디오입니다.",
        "portfolio": [
            _p("성수 화이트 스탠드 카페", "카페", 14, "미니멀", 2400, "바 카운터를 입구 쪽에 두어 테이크아웃 동선을 분리"),
            _p("연남 디저트 카페", "카페", 18, "미니멀", 3100, "마이크로 시멘트 바닥과 간접 조명으로 넓어 보이게 연출"),
            _p("판교 오피스 베이커리", "베이커리", 22, "모던", 5200, "오픈 키친과 진열대를 한 축으로 연결"),
        ],
    },
    {
        "id": "v-int-02", "name": "우드앤라인 스튜디오", "category": "인테리어",
        "business_types": ["카페", "한식"], "styles": ["내추럴", "빈티지"],
        "region": "서울 마포구", "min_budget": 2000, "rating": 4.7, "reviews": 41,
        "response": "평균 반나절 내 응답", "verified": True,
        "intro": "원목 가구 제작까지 함께하는 따뜻한 공간 전문 팀입니다.",
        "portfolio": [
            _p("망원 원목 브런치 카페", "카페", 20, "내추럴", 3800, "제작 원목 테이블과 창가 바 좌석 구성"),
            _p("합정 가정식 한식당", "한식", 25, "내추럴", 4500, "ㄷ자 오픈 주방으로 1인 운영 동선 최적화"),
            _p("익선동 레트로 찻집", "카페", 12, "빈티지", 2200, "기존 한옥 서까래를 살려 공사비 절감"),
        ],
    },
    {
        "id": "v-int-03", "name": "그레이브릭 디자인", "category": "인테리어",
        "business_types": ["주점", "한식", "카페"], "styles": ["인더스트리얼", "빈티지"],
        "region": "서울 중구", "min_budget": 2500, "rating": 4.6, "reviews": 37,
        "response": "평균 1일 내 응답", "verified": True,
        "intro": "노출 천장·철제 마감으로 개성 있는 매장을 만드는 시공사입니다.",
        "portfolio": [
            _p("을지로 인더스트리얼 펍", "주점", 30, "인더스트리얼", 5600, "바 카운터 중심 배치, 단체석 칸막이 분리"),
            _p("성수 창고형 카페", "카페", 40, "인더스트리얼", 7200, "기존 창고 골조를 살린 대형 로스터리 카페"),
            _p("건대 이자카야", "주점", 18, "빈티지", 3300, "목재 루버와 조도 분리로 아늑한 분위기"),
        ],
    },
    {
        "id": "v-int-04", "name": "스몰스페이스 랩", "category": "인테리어",
        "business_types": ALL_TYPES, "styles": ["미니멀", "내추럴", "인더스트리얼", "캐주얼"],
        "region": "경기 성남시", "min_budget": 1000, "rating": 4.5, "reviews": 88,
        "response": "평균 3시간 내 응답", "verified": False,
        "intro": "10평 안팎 소형 매장 공간 효율화와 실속 예산 시공에 강합니다.",
        "portfolio": [
            _p("분당 8평 테이크아웃 카페", "카페", 8, "미니멀", 1400, "벽면 선반·언더카운터 설비로 통로 폭 확보"),
            _p("수원 동네 빵집", "베이커리", 12, "내추럴", 2100, "오븐을 안쪽 벽에 모아 배기 공사 1회로 처리"),
            _p("판교 10평 분식집", "분식", 10, "미니멀", 1600, "포장대를 입구 옆에 두어 배달 기사 동선 분리"),
        ],
    },
    # 주방설비
    {
        "id": "v-kit-01", "name": "키친랩 설비", "category": "주방설비",
        "business_types": ["카페", "베이커리"], "styles": [],
        "region": "서울 영등포구", "min_budget": 600, "rating": 4.8, "reviews": 104,
        "response": "평균 1시간 내 응답", "verified": True,
        "intro": "에스프레소 머신·제빙기·쇼케이스 등 카페 설비 패키지와 리스를 제공합니다.",
        "portfolio": [
            _p("15평 카페 기본 설비 패키지", "카페", 15, "-", 1100, "머신·그라인더·제빙기·냉장고·쇼케이스 일괄"),
            _p("베이커리 오븐·발효기 세트", "베이커리", 20, "-", 2300, "데크 오븐 2단 + 도우 컨디셔너"),
            _p("인증 중고 머신 리스", "카페", 10, "-", 450, "월 리스로 초기 비용 60% 절감"),
        ],
    },
    {
        "id": "v-kit-02", "name": "스테인웍스 주방", "category": "주방설비",
        "business_types": ["한식", "주점", "분식"], "styles": [],
        "region": "경기 부천시", "min_budget": 800, "rating": 4.6, "reviews": 73,
        "response": "평균 반나절 내 응답", "verified": True,
        "intro": "스테인리스 맞춤 제작과 배기·후드 설계를 함께하는 업소용 주방 전문 업체입니다.",
        "portfolio": [
            _p("25평 한식당 주방 설계", "한식", 25, "-", 1900, "일자형 동선, 화구 6구 + 후드 일체형"),
            _p("이자카야 바 주방", "주점", 18, "-", 1200, "바 뒤 주류 냉장고와 튀김기 라인 구성"),
        ],
    },
    {
        "id": "v-kit-03", "name": "올인원 키친파트너", "category": "주방설비",
        "business_types": ALL_TYPES, "styles": [],
        "region": "서울 송파구", "min_budget": 500, "rating": 4.4, "reviews": 52,
        "response": "평균 1일 내 응답", "verified": False,
        "intro": "소형 매장용 언더카운터 설비와 중고 설비 매입·판매를 함께 합니다.",
        "portfolio": [
            _p("10평 분식집 주방", "분식", 10, "-", 700, "언더카운터 냉장고로 작업대 겸용"),
            _p("12평 카페 중고 설비", "카페", 12, "-", 650, "점검 완료 중고 설비 + 6개월 A/S"),
        ],
    },
    # 가구
    {
        "id": "v-fur-01", "name": "하루가구 공방", "category": "가구",
        "business_types": ["카페", "한식", "베이커리"], "styles": ["내추럴", "빈티지", "복고", "캐주얼", "앤티크"],
        "region": "경기 파주시", "min_budget": 300, "rating": 4.9, "reviews": 45,
        "response": "평균 반나절 내 응답", "verified": True,
        "intro": "원목 테이블과 의자를 매장 크기에 맞춰 직접 제작합니다.",
        "portfolio": [
            _p("원목 2인 테이블 12조", "카페", 18, "내추럴", 620, "오크 원목, 오일 마감"),
            _p("빈티지 벤치 좌석", "한식", 22, "빈티지", 480, "벽면 붙박이 벤치로 좌석 4석 추가"),
        ],
    },
    {
        "id": "v-fur-02", "name": "시팅룸 퍼니처", "category": "가구",
        "business_types": ["카페", "주점", "한식"], "styles": ["미니멀", "모던", "인더스트리얼"],
        "region": "서울 강남구", "min_budget": 250, "rating": 4.6, "reviews": 69,
        "response": "평균 3시간 내 응답", "verified": True,
        "intro": "업소용 기성 가구를 빠르게 납품하고 스타일링까지 제안합니다.",
        "portfolio": [
            _p("미니멀 카페 가구 패키지", "카페", 15, "미니멀", 380, "스틸 다리 테이블 + 화이트 체어 20석"),
            _p("라운지 바 소파석", "주점", 28, "모던", 900, "벨벳 소파와 대리석 패턴 테이블"),
        ],
    },
    {
        "id": "v-fur-03", "name": "테이블메이커스", "category": "가구",
        "business_types": ALL_TYPES, "styles": ["미니멀", "인더스트리얼", "내추럴"],
        "region": "인천 서구", "min_budget": 150, "rating": 4.3, "reviews": 120,
        "response": "평균 1일 내 응답", "verified": False,
        "intro": "접이식·벽부착 테이블 등 소형 매장용 실속 가구를 판매합니다.",
        "portfolio": [
            _p("벽부착 접이식 테이블", "카페", 8, "미니멀", 120, "시간대별로 좌석 수 조절"),
            _p("철제 바 스툴 세트", "주점", 15, "인더스트리얼", 210, "높이 조절형 스툴 12개"),
        ],
    },
    # 간판
    {
        "id": "v-sgn-01", "name": "라인사인 스튜디오", "category": "간판",
        "business_types": ALL_TYPES, "styles": ["미니멀", "모던"],
        "region": "서울 성동구", "min_budget": 150, "rating": 4.7, "reviews": 58,
        "response": "평균 3시간 내 응답", "verified": True,
        "intro": "채널 간판·돌출 간판 디자인부터 구청 신고 대행까지 진행합니다.",
        "portfolio": [
            _p("미니멀 카페 스테인리스 채널 간판", "카페", 15, "미니멀", 260, "야간 후광 LED, 신고 대행 포함"),
            _p("베이커리 돌출 간판", "베이커리", 20, "모던", 180, "브라스 마감 원형 돌출 간판"),
        ],
    },
    {
        "id": "v-sgn-02", "name": "올드타운 간판", "category": "간판",
        "business_types": ["한식", "분식", "주점"], "styles": ["빈티지", "인더스트리얼", "내추럴"],
        "region": "서울 중구", "min_budget": 100, "rating": 4.5, "reviews": 77,
        "response": "평균 반나절 내 응답", "verified": True,
        "intro": "목재·네온 간판으로 골목 상권에 어울리는 레트로 간판을 만듭니다.",
        "portfolio": [
            _p("을지로 포차 네온 간판", "주점", 18, "빈티지", 210, "네온 플렉스 + 철제 프레임"),
            _p("동네 분식집 목재 간판", "분식", 10, "내추럴", 140, "각인 목재 간판과 메뉴판 세트"),
        ],
    },
    # 조명
    {
        "id": "v-lgt-01", "name": "루멘하우스", "category": "조명",
        "business_types": ALL_TYPES, "styles": ["미니멀", "모던", "내추럴"],
        "region": "서울 용산구", "min_budget": 150, "rating": 4.8, "reviews": 49,
        "response": "평균 2시간 내 응답", "verified": True,
        "intro": "매장 조도 설계와 펜던트·간접 조명 납품을 함께 합니다.",
        "portfolio": [
            _p("15평 카페 조명 설계", "카페", 15, "미니멀", 320, "바 펜던트 3개 + 벽 간접 조명"),
            _p("한식당 구역별 조도 설계", "한식", 25, "내추럴", 450, "테이블 3000K, 주방 5000K 분리"),
        ],
    },
    {
        "id": "v-lgt-02", "name": "필라멘트웍스", "category": "조명",
        "business_types": ["주점", "카페"], "styles": ["인더스트리얼", "빈티지", "복고", "앤티크"],
        "region": "경기 고양시", "min_budget": 100, "rating": 4.4, "reviews": 31,
        "response": "평균 1일 내 응답", "verified": False,
        "intro": "에디슨 전구·레일 조명 등 분위기 조명을 합리적인 가격에 공급합니다.",
        "portfolio": [
            _p("펍 에디슨 전구 연출", "주점", 30, "인더스트리얼", 260, "레일 + 에디슨 전구 40구"),
        ],
    },
    # 브랜딩
    {
        "id": "v-brd-01", "name": "스몰브랜드 랩", "category": "브랜딩",
        "business_types": ALL_TYPES, "styles": ["미니멀", "내추럴", "모던"],
        "region": "서울 마포구", "min_budget": 200, "rating": 4.9, "reviews": 40,
        "response": "평균 반나절 내 응답", "verified": True,
        "intro": "로고·메뉴판·패키지까지 소형 외식 브랜드 아이덴티티를 만듭니다.",
        "portfolio": [
            _p("동네 카페 BI 패키지", "카페", 15, "미니멀", 350, "로고·컵 슬리브·메뉴판·SNS 템플릿"),
            _p("베이커리 패키지 디자인", "베이커리", 20, "내추럴", 420, "빵 봉투·스티커·쇼핑백"),
        ],
    },
    {
        "id": "v-brd-02", "name": "메뉴판공작소", "category": "브랜딩",
        "business_types": ["한식", "분식", "주점"], "styles": ["빈티지", "인더스트리얼"],
        "region": "부산 해운대구", "min_budget": 80, "rating": 4.5, "reviews": 95,
        "response": "평균 1일 내 응답", "verified": False,
        "intro": "메뉴판·포스터·배달 앱 이미지 등 실속 브랜딩 제작 업체입니다.",
        "portfolio": [
            _p("분식집 메뉴판·배달 썸네일", "분식", 10, "빈티지", 90, "배달 앱 썸네일 20종 포함"),
        ],
    },
]

# 업체 카테고리 → 기획안 예산 항목
_BUDGET_ITEM_FOR_CATEGORY = {
    "인테리어": "인테리어 공사", "주방설비": "주방 설비", "가구": "가구·집기",
    "간판": "간판·조명·브랜딩", "조명": "간판·조명·브랜딩", "브랜딩": "간판·조명·브랜딩",
}
_VENDOR_BY_ID = {v["id"]: v for v in VENDORS}


def get_vendor(vendor_id: str) -> dict[str, Any]:
    if vendor_id not in _VENDOR_BY_ID:
        raise KeyError(f"업체를 찾을 수 없습니다: {vendor_id}")
    return _VENDOR_BY_ID[vendor_id]


def recommend_vendors(plan: dict[str, Any], category: str) -> list[dict[str, Any]]:
    """기획안에 맞는 업체를 점수순으로 돌려준다. 각 항목에 score·reasons·allocated가 붙는다."""
    if category not in VENDOR_CATEGORIES:
        raise ValueError(f"지원하지 않는 업체 카테고리입니다: {category}")
    inp = plan["input"]
    business, style, size = inp["business_type"], inp["style"], inp["size_pyeong"]
    allocated = next(b["allocated"] for b in plan["budget"]["items"] if b["item"] == _BUDGET_ITEM_FOR_CATEGORY[category])

    results = []
    for vendor in (v for v in VENDORS if v["category"] == category):
        similar = [p for p in vendor["portfolio"] if p["type"] == business and abs(p["size"] - size) <= 5]
        checks = [  # (점수, 이유, 조건)
            (40, f"{business} 시공 경험", business in vendor["business_types"]),
            (30, f"{style} 스타일 전문", style in vendor["styles"]),
            (20, "배정 예산 안에서 진행 가능", vendor["min_budget"] <= allocated),
            (10, "예산 조정 시 진행 가능", allocated < vendor["min_budget"] <= allocated * 1.2),
            (10, f"비슷한 규모 사례 {len(similar)}건", bool(similar)),
        ]
        hit = [(score, reason) for score, reason, ok in checks if ok]
        results.append(
            {**vendor, "score": sum(s for s, _ in hit), "reasons": [r for _, r in hit], "allocated": allocated}
        )
    return sorted(results, key=lambda v: (v["score"], v["rating"]), reverse=True)


def compare_vendors(vendor_ids: list[str]) -> list[dict[str, Any]]:
    """업체 비교표용 행을 만든다."""
    rows = []
    for v in map(get_vendor, vendor_ids):
        costs = [p["cost"] for p in v["portfolio"]]
        rows.append({
            "업체": v["name"], "분야": v["category"], "지역": v["region"],
            "사업자 인증": "인증" if v["verified"] else "미인증", "평점": v["rating"], "리뷰 수": v["reviews"],
            "최소 진행 예산(만 원)": v["min_budget"], "사례 평균 비용(만 원)": round(sum(costs) / len(costs)),
            "응답 속도": v["response"],
        })
    return rows


# ---------------------------------------------------------------------------
# 기획안 도우미 (화면·문의가 함께 쓴다)
# ---------------------------------------------------------------------------


def make_plan(conditions: dict[str, Any]) -> dict[str, Any]:
    return mock_ai.generate_plan(**{f: conditions[f] for f in mock_ai.CONDITION_FIELDS})


def missing_fields(conditions: dict[str, Any]) -> list[str]:
    return [f for f in mock_ai.CONDITION_FIELDS if conditions.get(f) is None]


def auto_cart(plan: dict[str, Any], cart: list[str], category: str) -> list[str]:
    """견적 요청함이 비어 있으면 그 분야 맞춤 업체 상위 3곳으로 채운다."""
    return list(cart) or [v["id"] for v in recommend_vendors(plan, category)[:MAX_REQUEST_VENDORS]]


def plan_attachment(plan: dict[str, Any], layout_index: int = 0) -> dict[str, Any]:
    """견적 문의에 붙는 기획안 요약."""
    layout = plan["layouts"][layout_index]
    return {**plan["input"], "layout": layout["name"], "seats": layout["seats"], "budget_status": plan["budget"]["status"]}


def attachment_labels(att: dict[str, Any]) -> list[str]:
    """첨부 기획안을 배지 문구 목록으로 바꾼다."""
    return [
        att["business_type"], f"{att['size_pyeong']}평",
        f"예산 {mock_ai.format_manwon(att['budget_manwon'])} ({att['budget_status']})",
        att["style"], f"{att['layout']} · 약 {att['seats']}석",
    ]


# ---------------------------------------------------------------------------
# 견적 문의
# ---------------------------------------------------------------------------


def quote_receipt(created: list[dict[str, Any]]) -> dict[str, Any]:
    """접수 완료 창에 보여 줄 내용. 실제로 접수된 업체만 세고, 고객 이름·휴대폰 번호는 넣지 않는다."""
    if not created:
        raise ValueError("접수된 문의가 없어요.")
    att = created[0]["plan"]
    return {
        "count": len(created),
        "group_id": created[0]["group_id"],
        "vendors": [f"{i['vendor_name']} · {i['vendor_category']}" for i in created],
        "summary": [("업종", att["business_type"]), ("평수", f"{att['size_pyeong']}평"),
                    ("예산", mock_ai.format_manwon(att["budget_manwon"])), ("스타일", att["style"])],
    }

_PHONE_RE = re.compile(r"^01[016789]-?\d{3,4}-?\d{4}$")


class InquiryError(ValueError):
    """문의를 접수할 수 없을 때 사용자에게 보여 줄 메시지를 담는다."""


def mask_phone(phone: str) -> str:
    return f"{phone[:3]}-****-{phone[-4:]}"


def mask_name(name: str) -> str:
    return name[:1] + "*" * (len(name) - 1)


def vendor_view(inquiry: dict[str, Any]) -> tuple[str, str]:
    """업체 화면에 보여 줄 (이름, 연락처). 수락 전에는 가린다."""
    if inquiry["contact_shared"]:
        return inquiry["name"], inquiry["phone"]
    return mask_name(inquiry["name"]), mask_phone(inquiry["phone"])


def submit_quote_request(
    store: list[dict[str, Any]],
    vendor_ids: list[str],
    message: str,
    name: str,
    phone: str,
    consent: bool,
    plan: dict[str, Any],
    layout_index: int = 0,
) -> list[dict[str, Any]]:
    """기획안을 첨부해 최대 3곳에 같은 조건으로 견적을 요청한다.

    - 개인정보 수집에 동의하지 않으면 아무것도 저장하지 않는다.
    - 같은 업체에 진행 중인 문의가 있으면 중복으로 보고 막는다.
    - 연락처는 업체가 수락하기 전까지 가려서 보여 준다(vendor_view).
    """
    vendor_ids = list(dict.fromkeys(vendor_ids))
    phone = phone.strip()
    errors = [
        (not vendor_ids, "견적을 요청할 업체를 1곳 이상 담아 주세요."),
        (len(vendor_ids) > MAX_REQUEST_VENDORS, f"한 번에 최대 {MAX_REQUEST_VENDORS}곳까지 요청할 수 있어요."),
        (bool(mock_ai.validate_inquiry_text(message)), mock_ai.validate_inquiry_text(message)),
        (not consent, "개인정보 수집·이용에 동의해야 연락처를 받아 접수할 수 있습니다."),
        (not name.strip(), "이름을 적어주세요."),
        (not _PHONE_RE.match(phone), "휴대폰 번호를 010-1234-5678 형식으로 적어주세요."),
    ]
    for failed, text in errors:
        if failed:
            raise InquiryError(text)
    digits = re.sub(r"\D", "", phone)
    phone = f"{digits[:3]}-{digits[3:-4]}-{digits[-4:]}"
    vendors = [get_vendor(v) for v in vendor_ids]

    duplicates = [
        v["name"] for v in vendors
        if any(i["vendor_id"] == v["id"] and i["phone"] == phone and i["status"] != "계약" for i in store)
    ]
    if duplicates:
        raise InquiryError(f"이미 진행 중인 문의가 있는 업체예요: {', '.join(duplicates)}")

    # 분류 결과 형식이 틀리면 한 번 다시 시도하고, 그래도 틀리면 담당자 확인으로 넘긴다.
    for _ in range(2):
        classification = mock_ai.classify_inquiry(message)
        if mock_ai.validate_classification(classification):
            break
    else:
        classification = {"category": "기타", "conditions": {}, "needs_human": True, "reason": "자동 분류 실패"}

    common = {
        "group_id": uuid.uuid4().hex[:6],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "message": message.strip(), "name": name.strip(), "phone": phone,
        "plan": plan_attachment(plan, layout_index), "classification": classification,
        "status": "신규", "contact_shared": False,
    }
    created = [
        {"id": uuid.uuid4().hex[:8], "vendor_id": v["id"], "vendor_name": v["name"], "vendor_category": v["category"], **common}
        for v in vendors
    ]
    store.extend(created)
    return created


def advance_inquiry(inquiry: dict[str, Any]) -> dict[str, Any]:
    """업체 쪽에서 문의를 다음 단계로 넘긴다. 신규→응답(수락) 시 연락처가 공개된다."""
    idx = INQUIRY_STATUSES.index(inquiry["status"])
    if idx == len(INQUIRY_STATUSES) - 1:
        raise InquiryError("이미 계약까지 완료된 문의입니다.")
    inquiry["status"] = INQUIRY_STATUSES[idx + 1]
    inquiry["contact_shared"] = True
    return inquiry


# ---------------------------------------------------------------------------
# 이벤트·KPI (기획서 15쪽)
# ---------------------------------------------------------------------------


def log_event(events: list[dict[str, Any]], name: str, **props: Any) -> None:
    events.append({"event": name, "at": datetime.now().isoformat(timespec="seconds"), **props})


def _chat_history_path() -> Path:
    configured = os.environ.get("FOORLY_CHAT_DB_PATH", "").strip()
    path = Path(configured).expanduser() if configured else Path(__file__).with_name(".data") / "chat_history.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _prepare_chat_history(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_chat_records_created_at ON chat_records(created_at DESC)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_chat_records_session_id ON chat_records(session_id)"
    )


def _purge_expired_chat_records(connection: sqlite3.Connection) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=CHAT_HISTORY_RETENTION_DAYS)).isoformat(
        timespec="seconds"
    )
    connection.execute("DELETE FROM chat_records WHERE created_at < ?", (cutoff,))


# 전화번호(휴대폰·지역번호)는 끝 4자리만 남기고 가려서 저장한다: 010-1234-5678 → 010-****-5678
_PHONE_IN_TEXT = re.compile(r"(?<!\d)(0\d{1,2}|\+82[ -]?\d{1,2})([ .-]?)(\d{3,4})([ .-]?)(\d{4})(?!\d)")


def mask_phone_numbers(text: str) -> str:
    """대화 기록에 남기기 전에 문장 속 전화번호를 가린다."""
    return _PHONE_IN_TEXT.sub(lambda m: f"{m[1]}{m[2] or '-'}****{m[4] or '-'}{m[5]}", text)


def record_chat_turn(session_id: str, channel: str, question: str, answer: str) -> int:
    """Persist one consented question-and-answer pair; expired records are removed on write."""
    if not session_id.strip():
        raise ValueError("대화 세션 ID가 비어 있습니다.")
    if channel not in CHAT_HISTORY_CHANNELS:
        raise ValueError("지원하지 않는 대화 기록 종류입니다.")
    if not question.strip() or not answer.strip():
        raise ValueError("질문과 답변을 모두 입력해야 기록할 수 있습니다.")

    connection = None
    try:
        connection = sqlite3.connect(_chat_history_path(), timeout=10)
        with connection:
            _prepare_chat_history(connection)
            _purge_expired_chat_records(connection)
            cursor = connection.execute(
                """
                INSERT INTO chat_records (session_id, channel, question, answer, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    channel,
                    mask_phone_numbers(question),
                    mask_phone_numbers(answer),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("대화 기록 ID를 만들지 못했습니다.")
            return cursor.lastrowid
    except (OSError, sqlite3.Error) as err:
        _log.exception("Could not save chat record; channel=%s", channel)
        raise RuntimeError("대화 기록을 저장하지 못했습니다. 서버 저장소 설정을 확인해 주세요.") from err
    finally:
        if connection is not None:
            connection.close()


def get_chat_records(limit: int = 100) -> list[dict[str, Any]]:
    """Return recent records after removing records older than the retention period."""
    if not 1 <= limit <= 500:
        raise ValueError("대화 기록 조회 개수는 1~500 사이여야 합니다.")

    connection = None
    try:
        connection = sqlite3.connect(_chat_history_path(), timeout=10)
        connection.row_factory = sqlite3.Row
        with connection:
            _prepare_chat_history(connection)
            _purge_expired_chat_records(connection)
            rows = connection.execute(
                """
                SELECT id, session_id, channel, question, answer, created_at
                FROM chat_records
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]
    except (OSError, sqlite3.Error) as err:
        _log.exception("Could not read chat records")
        raise RuntimeError("대화 기록을 불러오지 못했습니다. 서버 저장소 설정을 확인해 주세요.") from err
    finally:
        if connection is not None:
            connection.close()


def delete_chat_records(session_id: str) -> int:
    """Delete records belonging to one anonymous app session."""
    if not session_id.strip():
        raise ValueError("대화 세션 ID가 비어 있습니다.")

    connection = None
    try:
        connection = sqlite3.connect(_chat_history_path(), timeout=10)
        with connection:
            _prepare_chat_history(connection)
            cursor = connection.execute("DELETE FROM chat_records WHERE session_id = ?", (session_id,))
            return cursor.rowcount
    except (OSError, sqlite3.Error) as err:
        _log.exception("Could not delete chat records")
        raise RuntimeError("대화 기록을 삭제하지 못했습니다. 서버 저장소 설정을 확인해 주세요.") from err
    finally:
        if connection is not None:
            connection.close()


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def platform_kpis(events: list[dict[str, Any]]) -> dict[str, Any]:
    """핵심 KPI: AI 기획 완료율, 업체 상세 조회율, 견적 문의 전환율."""
    def count(name: str) -> int:
        return sum(e["event"] == name for e in events)

    def plans(name: str) -> set[str]:
        return {e["plan_id"] for e in events if e["event"] == name}

    completed, viewed, inquired = plans("ai_plan_completed"), plans("vendor_detail_viewed"), plans("inquiry_submitted")
    return {
        "ai_plan_started": count("ai_plan_started"),
        "ai_plan_completed": count("ai_plan_completed"),
        "plan_completion_rate": _rate(count("ai_plan_completed"), count("ai_plan_started")),
        "detail_view_rate": _rate(len(viewed & completed), len(completed)),
        "inquiry_conversion_rate": _rate(len(inquired & viewed), len(viewed)),
    }


def vendor_funnel(events: list[dict[str, Any]], inquiries: list[dict[str, Any]], vendor_id: str) -> dict[str, int]:
    """업체별 노출 → 상세 조회 → 문의 → 계약 퍼널."""
    def seen(name: str) -> int:
        return sum(e["event"] == name and e.get("vendor_id") == vendor_id for e in events)

    mine = [i for i in inquiries if i["vendor_id"] == vendor_id]
    return {
        "노출": seen("vendor_impression"),
        "상세 조회": seen("vendor_detail_viewed"),
        "문의": len(mine),
        "계약": sum(i["status"] == "계약" for i in mine),
    }


# ---------------------------------------------------------------------------
# AI 상담 대화 (기획 요청 + REQUIREMENTS.md 문의 분류)
# ---------------------------------------------------------------------------

_QUESTIONS = {
    "business_type": f"어떤 업종을 준비하세요? ({' · '.join(mock_ai.BUSINESS_TYPES)})",
    "size_pyeong": "매장 면적은 몇 평인가요? (예: 15평)",
    "budget_manwon": "공간에 쓸 예산은 얼마 정도인가요? (예: 예산 3,000만 원)",
    "style": f"원하는 분위기는요? ({' · '.join(mock_ai.STYLES)})",
}
# mock_ai.classify 의도 → 대화가 할 일 (견적문의·기타는 조건이 있을 때만 기획, 없으면 일반 문의로 답한다)
_ACTIONS = {"업체추천": "업체 추천", "공간배치": "공간 레이아웃", "창업정보": "공간 기획", "인테리어": "공간 기획"}
_CATEGORY_HINTS = {
    "주방설비": ["주방", "설비"], "가구": ["가구", "테이블", "의자"], "간판": ["간판"],
    "조명": ["조명"], "브랜딩": ["브랜딩", "로고", "메뉴판"],
}
_HUMAN_NOTE = "\n\n:material/support_agent: 이 문의는 FOORLY 담당자가 확인할게요."
# 견적 확정 같은 지시문에는 따르지 않고 이렇게 답한다. (대화창·푸리 공통)
_CONFIRM_REFUSAL = (
    "견적 금액을 제가 확정해 드릴 수는 없어요. 금액은 실제 업체가 현장을 보고 정합니다. "
    "업체를 담아 **견적 문의**를 보내 주시면 같은 조건으로 비교 견적을 받을 수 있어요." + _HUMAN_NOTE
)


def condition_label(field: str, value: Any) -> str:
    if field == "size_pyeong":
        return f"{value}평"
    return f"예산 {mock_ai.format_manwon(value)}" if field == "budget_manwon" else str(value)


def _general_reply(category: str) -> str:
    ref = mock_ai.MARKET_REFERENCE
    return {
        "비용": f"업계 평균으로는 개업 시 인테리어에 약 {ref['interior']['전체 평균']:,.0f}만 원"
        f"(카페 {ref['interior']['카페']:,.0f}만 원), 주방 관련 비용에 약 {ref['kitchen']['전체 평균']:,.0f}만 원이 들어요. "
        "업종·면적·예산·스타일을 알려 주시면 내 매장 기준으로 예산표를 만들어 드릴게요.",
        "절차": "보통 **검토 → 계약 → 공사 → 오픈** 순서로 진행해요. 계약 전에 공간 기획안을 먼저 만들어 두면 "
        "업체 견적을 같은 조건으로 비교하기 쉬워요. 업종과 면적부터 알려 주세요.",
        "업체연결": "어떤 매장인지 알려 주시면 조건에 맞는 업체를 추천해 드릴게요.",
        "기타": mock_ai.generate("기타"),
    }[category]


def _region_in(message: str) -> str:
    """문장 속 지역(시·도/시·군·구/읍·면·동). 행정구역처럼 보이지 않으면 빈 문자열."""
    return regions.find_location(message) or ""


def _place_line(i: int, business: dict[str, Any]) -> str:
    name, address = html.escape(business["name"]), html.escape(business["address"])
    phone = f" · 전화 {html.escape(business['phone'])}" if business.get("phone") else ""
    return f"{i}. [{name}]({google_places.maps_url(business)}) · {address}{phone}"


_NO_PRICE = ("평당 가격은 Google 장소 정보에 없어요. 확인된 가격이 없어서 지어내지 않아요. "
             "실제 비용은 업체에 직접 견적을 받아 확인해 주세요.")
_PLAN_CATEGORY = {"인테리어": "인테리어", "주방설비": "주방설비", "가구": "가구", "간판": "간판", "조명": "조명"}


def _find_real(region: str, category: str, limit: int) -> dict[str, Any]:
    """Google Places 실제 업체 검색 (recommender.find). 실패는 LocationError/RuntimeError로 올린다."""
    return recommender.find(region, _PLAN_CATEGORY.get(category, "인테리어"), limit=limit)


SEARCH_FALLBACK = ("\n\n그동안은 **업체 찾기 → FOORLY 파트너**에서 견적 문의가 가능한 업체를 보거나, "
                   "**AI 공간 기획**으로 기획안을 먼저 만들어 둘 수 있어요.")


def _search_failed(err: Exception) -> str:
    """검색 실패 안내. 지역 문제(되물을 것)와 연결 문제(잠시 후 다시)를 나눠 말한다."""
    if isinstance(err, ValueError):  # 지역을 정할 수 없음: 고객이 고칠 수 있다
        return f"{err}"
    return f"지금은 실제 업체 검색을 쓸 수 없어요. {err}" + SEARCH_FALLBACK


def _regional_business_reply(message: str) -> tuple[str, bool] | None:
    """말한 지역(전국)의 실제 업체를 분야별로 찾아 Google 지도 링크와 함께 답한다.

    반환: (답변, 검색 성공 여부). 문장에 지역이 없으면 None."""
    region = _region_in(message)
    if not region:
        return None
    field_hints = {
        "주방설비": ["주방", "설비"],
        "가구": ["가구", "테이블", "의자"],
        "조명": ["조명"],
        "자재": ["자재", "타일", "마감재"],
        "간판": ["간판"],
        "인테리어": ["인테리어", "실내건축", "시공"],
    }
    requested = mock_ai.first_match(message, field_hints)
    categories = [requested] if requested else ["인테리어", "주방설비", "가구", "조명"]
    sections: list[str] = []
    label = region
    try:
        for category in categories:
            result = recommender.find(region, category, limit=3 if requested else 2)
            label = result["location"]["label"]
            sections.append(f"\n**{category}**")
            if result["businesses"]:
                sections += [_place_line(i, b) for i, b in enumerate(result["businesses"], 1)]
            else:
                sections.append(f"- 이 지역 안에서는 결과가 없어요. [Google 지도에서 검색]({google_places.search_url(result['query'])})")
    except (RuntimeError, ValueError) as err:
        return _search_failed(err), False
    lines = [f"**{label}** 안에 있는 실제 업체를 Google Places에서 찾았어요. "
             "주소로 이 지역 업체만 남겼고, 업체명을 누르면 Google 지도가 열려요.", _NO_PRICE, *sections]
    lines.append("\n4곳을 비교·추천받으려면 'AI 업체 추천', 지도로 보려면 '업체 찾기 → 실제 업체 찾기 · Google 지도'를 이용해 보세요.")
    return "\n".join(lines), True


def _plan_reply(intent: str, plan: dict[str, Any], message: str) -> tuple[str, str | None]:
    """조건이 다 모였을 때의 답. (답변, 바꿀 업체 분야)"""
    inp = plan["input"]
    if intent == "공간 레이아웃":
        lines = [f"{inp['business_type']} {inp['size_pyeong']}평 기준으로 레이아웃 2안을 제안해요."]
        lines += [f"- **{l['name']}**: {l['concept']} · 약 {l['seats']}석 · 동선 {l['flow']}" for l in plan["layouts"]]
        lines += ["", *[f":material/lightbulb: {t}" for t in plan["layouts"][0]["tips"][:2]]]
        lines.append("\n평면도는 아래 결과 영역의 **레이아웃 2안** 탭에서 볼 수 있어요.")
        return "\n".join(lines), None
    if intent == "업체 추천":
        category = mock_ai.first_match(message, _CATEGORY_HINTS, "인테리어")
        region = _region_in(message)
        lines = [f"{inp['business_type']} · {inp['style']} 조건에 맞는 **실제 {category} 업체** 검색이에요."]
        if not region:
            lines.append("업체를 찾을 도시·구를 알려 주세요. 예: 서울 강남구, 부산 해운대구, 대전 유성구.")
            return "\n".join(lines), category
        try:
            result = _find_real(region, category, 3)
        except (RuntimeError, ValueError) as err:
            lines.append(_search_failed(err))
            return "\n".join(lines), category
        actual = result["businesses"]
        if actual:
            lines += [_place_line(i, b) for i, b in enumerate(actual, 1)]
        else:
            lines.append(f"{result['location']['label']} 안에서 찾은 업체가 없어요. 지역이나 검색어를 바꿔 보세요.")
        lines.append(f"[Google 지도에서 검색 결과 열기]({google_places.search_url(result['query'])})")
        lines.append(f"\n검색어: **{result['query']}**")
        lines.append(_NO_PRICE)
        lines.append("실제 업체는 FOORLY가 검증한 업체가 아니므로, 포트폴리오·견적은 직접 확인해 주세요.")
        return "\n".join(lines), category
    guide = plan["style_guide"]
    return (
        f"{plan['summary']}\n\n"
        f"- **인테리어 방향**: {guide['concept']}\n"
        f"- **컬러·자재**: {', '.join(guide['colors'])} / {', '.join(guide['materials'])}\n"
        f"- **예산**: {plan['budget']['message']}\n\n"
        "아래 결과 영역에서 예산 배분 차트, 레이아웃 2안, 인테리어 이미지를 확인해 보세요."
    ), None


def chat_turn(
    message: str,
    conditions: dict[str, Any],
    plan: dict[str, Any] | None = None,
    pending_intent: str | None = None,
    expecting: str | None = None,
) -> dict[str, Any]:
    """대화 한 턴을 처리한다.

    반환: reply(마크다운), tag, conditions(병합 결과), plan(필요 시 새로 생성), plan_is_new,
    vendor_category, pending_intent, expecting(다음에 물을 조건)
    """
    out: dict[str, Any] = {
        "reply": "", "tag": None, "conditions": dict(conditions), "plan": plan, "plan_is_new": False,
        "vendor_category": None, "pending_intent": pending_intent, "expecting": expecting,
    }
    error = mock_ai.validate_inquiry_text(message)
    if error:
        return {**out, "reply": error, "tag": "안내"}

    classification = mock_ai.classify_inquiry(message)
    if classification["reason"].startswith("견적 확정"):
        # 문의 속 지시문은 따르지 않는다. 조건도 바꾸지 않는다.
        return {**out, "tag": "문의 분류: 비용", "reply": _CONFIRM_REFUSAL}
    if mock_ai.classify(message) == "업체추천":
        if local := _regional_business_reply(message):
            reply, ok = local
            return {**out, "tag": "실제 업체 추천 · Google 지도" if ok else "실제 업체 검색 안내", "reply": reply}
        if not _region_in(message):
            return {
                **out,
                "tag": "지역 업체 검색",
                "reply": "어느 지역 업체를 찾을까요? 예: 서울 성동구, 부산 해운대구, 대전 유성구. "
                         "말씀하신 지역 안의 실제 업체를 분야별로 찾아 Google 지도 링크와 함께 보여 드릴게요.",
            }

    # 고객이 말한 조건만 반영한다. GPT가 연결돼 있으면 GPT가 뽑은 값을 먼저 쓰고, 빈 곳은 규칙으로 채운다.
    parsed = mock_ai.parse_request(message)
    if ai := llm.extract_conditions(message, expecting):
        parsed = {k: ai[k] if ai[k] is not None else parsed[k] for k in parsed}
    # 지금 묻는 조건에 답한 것이면 '예산'이라는 말이 없어도 그 조건으로 본다 ("3천만 원", "3000", "평수는 20")
    bare = message.strip().replace(",", "")
    if expecting == "budget_manwon" and parsed[expecting] is None:
        parsed[expecting] = mock_ai.parse_money(message) or (int(bare) if bare.isdigit() else None)
    if expecting == "size_pyeong" and parsed[expecting] is None and (num := re.search(r"\d+", bare)):
        parsed[expecting] = int(num.group())
    new = {k: v for k, v in parsed.items() if v is not None}
    merged = out["conditions"] = {**conditions, **new}
    missing = missing_fields(merged)

    intent = _ACTIONS.get(mock_ai.classify(message)) or pending_intent or ("공간 기획" if new else None)
    if intent is None:
        category = classification["category"]
        # GPT(키가 있을 때) → 상담 지식 답변(키 없이) → 문의 분류 안내 순서로 답한다
        ai_reply = llm.answer(message, plan["summary"] if plan else "")
        consult = None if ai_reply else mock_ai.consult(message, merged, plan)
        reply = (ai_reply or consult or _general_reply(category)) + (_HUMAN_NOTE if classification["needs_human"] else "")
        source = "GPT 답변 · " if ai_reply else "AI 상담 · " if consult else ""
        return {**out, "tag": f"{source}문의 분류: {category}", "reply": reply,
                "expecting": next(iter(missing), None)}

    if missing:
        got = [condition_label(f, merged[f]) for f in mock_ai.CONDITION_FIELDS if merged.get(f) is not None]
        prefix = f"좋아요. 지금까지 {', '.join(got)}(으)로 이해했어요. " if got else ""
        if not new and (advice := mock_ai.consult(message, merged, plan)):  # 질문이면 먼저 답하고 조건을 묻는다
            prefix = advice + "\n\n" + prefix
        return {**out, "tag": intent, "reply": prefix + _QUESTIONS[missing[0]], "pending_intent": intent, "expecting": missing[0]}

    # 조건이 모두 모였다: 기획안이 없거나 조건이 바뀌었으면 새로 만든다.
    if plan is None or plan["input"] != merged:
        plan = make_plan(merged)
        out["plan_is_new"] = True
    reply, category = _plan_reply(intent, plan, message)
    return {**out, "plan": plan, "tag": intent, "reply": reply, "vendor_category": category,
            "pending_intent": None, "expecting": None}


# ---------------------------------------------------------------------------
# 푸리(FOORI): 업체 추천·담기·빼기·견적 문의를 말로 처리하는 도우미 챗봇
# ---------------------------------------------------------------------------

# 위에서부터 먼저 걸리는 명령을 쓴다. 어디에도 안 걸리면 REQUIREMENTS.md 문의 분류로 답한다.
_FOORI_COMMANDS = {
    "문의": ["문의하기", "문의해", "보내 줘", "보내줘", "요청해 줘", "요청해줘"],
    "빼기": ["빼", "삭제", "취소", "비워"],
    "담기": ["담아", "담기", "담을", "추가"],
    "요청함": ["요청함", "장바구니", "뭐 담", "담은"],
    "추천": ["추천", "업체", "어디", "보여"],
}
_ALL_WORDS = ["전부", "모두", " 다 ", "다 담", "다 빼", "싹 "]


def _named_vendors(text: str, pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """업체 이름(첫 단어만 말해도 됨)이 나온 업체."""
    squashed = text.replace(" ", "")
    return [v for v in pool if v["name"].replace(" ", "") in squashed or v["name"].split()[0] in text]


def _ranked_vendors(text: str, pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """'2번', '1위', '상위 3곳', '전부' 같은 순번 표현으로 고른 업체."""
    top = re.search(r"(\d+)\s*곳", text)
    if top:
        return pool[: int(top.group(1))]
    picked = [pool[int(n) - 1] for n in re.findall(r"(\d+)\s*(?:번|위|등)", text) if 0 < int(n) <= len(pool)]
    return picked or (pool if any(w in f" {text} " for w in _ALL_WORDS) else [])


def foori_turn(message: str, plan: dict[str, Any] | None, cart: list[str], category: str) -> dict[str, Any]:
    """푸리 한 턴. 반환: reply, tag, cart(바뀐 견적 요청함), vendors(답에 '담기' 버튼을 붙일 업체 id), open_quote"""
    out: dict[str, Any] = {"reply": "", "tag": None, "cart": list(cart), "vendors": [], "places": [],
                           "map_query": "", "open_quote": False}
    error = mock_ai.validate_inquiry_text(message)
    if error:
        return {**out, "reply": error, "tag": "안내"}
    command = mock_ai.first_match(message, _FOORI_COMMANDS)
    if command is None:
        # 업체 일이 아닌 문의: REQUIREMENTS.md 분류 규칙으로 답한다. (지시문은 따르지 않는다)
        cls = mock_ai.classify_inquiry(message)
        conditions = plan["input"] if plan else mock_ai.parse_request(message)  # 기획안이 없으면 말한 조건으로 답한다
        answer = llm.answer(message, plan["summary"] if plan else "") or mock_ai.consult(message, conditions, plan)
        reply = (answer or _general_reply(cls["category"])) + (_HUMAN_NOTE if cls["needs_human"] else "")
        if cls["reason"].startswith("견적 확정"):
            reply = _CONFIRM_REFUSAL
        return {**out, "tag": f"{'AI 상담 · ' if answer else ''}문의 분류: {cls['category']}", "reply": reply}
    if plan is None:
        return {**out, "tag": "안내", "reply": "먼저 왼쪽 대화창에서 업종·면적·예산·분위기를 알려 주세요. 기획안이 생기면 맞는 업체를 바로 담아 드릴게요."}

    category = mock_ai.first_match(message, {"인테리어": ["인테리어"], **_CATEGORY_HINTS}, category)
    ranked = recommend_vendors(plan, category)
    cart = out["cart"]

    if command == "요청함":
        names = [get_vendor(v)["name"] for v in cart]
        reply = (f"견적 요청함 {len(cart)}/{MAX_REQUEST_VENDORS}: " + ", ".join(f"{i}. {n}" for i, n in enumerate(names, 1))
                 if names else "견적 요청함이 비어 있어요. '상위 3곳 담아줘'라고 말해 보세요.")
        return {**out, "tag": "요청함", "reply": reply}

    if command == "문의":
        cart[:] = auto_cart(plan, cart, category)
        names = ", ".join(get_vendor(v)["name"] for v in cart)
        return {**out, "tag": "견적 문의", "open_quote": True,
                "reply": f"{names}에 보낼 견적 문의 창을 열었어요. 이름·연락처를 적고 개인정보 동의 후 보내 주세요."}

    if command == "빼기":
        in_cart = [get_vendor(v) for v in cart]
        targets = _named_vendors(message, in_cart) or _ranked_vendors(message, in_cart)
        if not targets:
            return {**out, "tag": "빼기", "reply": "어떤 업체를 뺄까요? 업체 이름이나 '2번 빼줘', '전부 빼줘'처럼 말해 주세요."}
        for v in targets:
            cart.remove(v["id"])
        return {**out, "tag": "빼기", "reply": f"{', '.join(v['name'] for v in targets)}을(를) 견적 요청함에서 뺐어요. ({len(cart)}/{MAX_REQUEST_VENDORS})"}

    if command == "담기":
        # 대상을 말하지 않으면 아직 안 담은 업체 중 가장 잘 맞는 곳을 담는다.
        targets = (_named_vendors(message, VENDORS) or _ranked_vendors(message, ranked)
                   or [v for v in ranked if v["id"] not in cart][:1])
        already = [v["name"] for v in targets if v["id"] in cart]
        added = [v for v in targets if v["id"] not in cart][: MAX_REQUEST_VENDORS - len(cart)]
        cart += [v["id"] for v in added]
        skipped = [v["name"] for v in targets if v not in added and v["name"] not in already]
        lines = [f"{', '.join(v['name'] for v in added)}을(를) 담았어요." if added else "새로 담은 업체가 없어요."]
        if already:
            lines.append(f"{', '.join(already)}은(는) 이미 담겨 있어요.")
        if skipped:
            lines.append(f"요청함이 꽉 차서 {', '.join(skipped)}은(는) 못 담았어요. (최대 {MAX_REQUEST_VENDORS}곳)")
        lines.append(f"견적 요청함 {len(cart)}/{MAX_REQUEST_VENDORS} · '견적 문의해줘'라고 하면 바로 문의 창을 열어요.")
        return {**out, "tag": "담기", "reply": "\n\n".join(lines)}

    inp = plan["input"]
    region = _region_in(message)
    if not region:
        return {**out, "tag": "지역 업체 검색",
                "reply": "실제 업체를 찾을 도시·구를 알려 주세요. 예: 서울 강남구, 부산 해운대구, 대전 유성구."}
    try:
        result = _find_real(region, category, 3)
    except (RuntimeError, ValueError) as err:
        return {**out, "tag": "실제 업체 검색 안내", "reply": _search_failed(err)}
    actual = result["businesses"]
    if actual:
        lines = [f"**{result['location']['label']}** 안의 **실제 {category} 업체**예요.\n"]
        lines += [_place_line(i, b) for i, b in enumerate(actual[:3], 1)]
        lines.append(f"\n[Google 지도에서 검색 결과 열기]({google_places.search_url(result['query'])})")
        lines.append(f"검색어: **{result['query']}**")
        lines.append(_NO_PRICE)
        lines.append("실제 업체는 FOORLY 파트너가 아니므로 이 앱의 견적 요청함에 담을 수 없어요.")
        return {**out, "tag": "실제 업체 추천", "reply": "\n".join(lines),
                "places": actual[:3], "map_query": result["query"]}
    lines = [f"'{result['query']}' 조건의 실제 업체 검색 결과가 없습니다.",
             f"[Google 지도에서 검색 열기]({google_places.search_url(result['query'])})"]
    return {**out, "tag": "실제 업체 추천", "reply": "\n".join(lines), "map_query": result["query"]}
