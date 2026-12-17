"""FOORLY 목업 AI: 실제 LLM 대신 규칙으로 동작하는 데모용 AI.

- parse_request: 자유 문장에서 창업 조건(업종·평수·예산·스타일) 추출
- generate_plan: 조건 → 레이아웃 2안 + 예산표
- classify_inquiry: 견적·상담 문의를 REQUIREMENTS.md 규칙대로 분류
- ask: 의도 분류 + 템플릿 응답 (전처리 → 의도 분류 → 응답 생성 → 후처리)

[이후 추가] 실제 AI가 면적·예산·업종을 분석해 맞춤형 기획안을 만드는 기능.
교체 자리는 generate_plan(기획안)과 generate(응답 문장)이고, 함수 이름과 반환 형식은 유지한다.
"""

from __future__ import annotations

import re
import time
from typing import Any

PYEONG_TO_M2 = 3.3058
CONDITION_FIELDS = ["business_type", "size_pyeong", "budget_manwon", "style"]
MAX_INQUIRY_LENGTH = 2000
GUARDRAIL = (
    "AI 결과는 참고용 기획안입니다. 소방·위생·건축 법규는 전문가의 최종 확인이 필요하며, "
    "생성 이미지는 실제 시공 결과와 다를 수 있습니다."
)
# 기획서 3쪽 시장 데이터 (만 원)
MARKET_REFERENCE = {
    "source": "농림축산식품부·한국농촌경제연구원 「2024 외식업체 경영실태 조사 보고서」 표 2-29, 2-30",
    "interior": {"전체 평균": 3317.6, "카페": 4005.0, "비프랜차이즈": 3020.9},
    "kitchen": {"전체 평균": 1811.4, "카페": 2093.7, "비프랜차이즈": 1661.0},
}


def _layout(name: str, concept: str, zones: list[tuple[str, int]], flow: str, tip: str) -> dict[str, Any]:
    return {"name": name, "concept": concept, "zones": zones, "flow": flow, "tip": tip}


# 업종 5종 (기획서 4·12쪽). 업종별 정보는 여기 한 곳에만 둔다.
# equipment: 기본 설비비, furniture: 평당 가구비 (만 원), m2_per_seat: 좌석 1개당 홀 면적
BUSINESSES: dict[str, dict[str, Any]] = {
    "카페": {
        "keywords": ["카페", "커피", "디저트"],
        "guide": "바 동선과 테이크아웃 대기 공간이 핵심이에요. 15평 안팎이 가장 흔한 규모입니다.",
        "tip": "에스프레소 머신·제빙기·냉장고를 ㄱ자로 붙여 바리스타 1명이 몸을 돌려 처리하게 합니다.",
        "m2_per_seat": 1.6, "equipment": 900, "furniture": 25,
        "layouts": [
            _layout("A안 · 좌석 중심", "객석을 최대한 확보해 체류형 손님을 받는 구성",
                    [("홀(객석)", 62), ("바·주방", 23), ("창고", 7), ("화장실·기타", 8)],
                    "입구 → 주문 카운터 → 픽업대 → 객석",
                    "창가는 1~2인석, 안쪽은 4인석으로 나눠 회전율과 체류 시간을 함께 챙깁니다."),
            _layout("B안 · 테이크아웃·회전 중심", "바와 픽업 대기 공간을 넓혀 피크 시간 회전을 높이는 구성",
                    [("홀(객석)", 45), ("픽업·대기", 12), ("바·주방", 30), ("창고", 6), ("화장실·기타", 7)],
                    "입구 → 주문 → 픽업·대기 → 퇴장 (객석은 안쪽으로 분리)",
                    "주문 줄과 픽업 대기 줄을 분리해 입구 정체를 막습니다."),
        ],
    },
    "한식": {
        "keywords": ["한식", "식당", "음식점", "밥집", "국밥", "고깃집", "백반"],
        "guide": "주방 비중이 30% 이상으로 크고, 배기·배수 위치가 공사비를 좌우해요.",
        "tip": "주방은 배수·배기 공사를 줄이기 위해 기존 배관 위치 가까이에 둡니다.",
        "m2_per_seat": 1.5, "equipment": 1300, "furniture": 22,
        "layouts": [
            _layout("A안 · 홀 좌석 중심", "4인석 위주로 좌석 수를 늘리는 구성",
                    [("홀(객석)", 58), ("주방", 30), ("창고", 6), ("화장실·기타", 6)],
                    "입구 → 카운터 → 홀 / 주방 배식구 → 홀",
                    "2인석 2개를 붙여 4인석으로 쓸 수 있게 배치합니다."),
            _layout("B안 · 주방 동선 중심", "주방을 넓혀 조리 효율과 배식 속도를 높이는 구성",
                    [("홀(객석)", 50), ("주방", 38), ("창고", 7), ("화장실·기타", 5)],
                    "입고 → 보관 → 손질 → 조리 → 배식구 → 홀 / 퇴식구 분리",
                    "배식구와 퇴식구를 분리해 홀 직원 동선이 겹치지 않게 합니다."),
        ],
    },
    "분식": {
        "keywords": ["분식", "떡볶이", "김밥", "라면"],
        "guide": "포장·배달 비중이 높아 주문·포장대 동선을 먼저 잡는 것이 좋아요.",
        "tip": "튀김기·화구 위에 후드를 한 줄로 모아 배기 공사를 한 번에 처리합니다.",
        "m2_per_seat": 1.3, "equipment": 900, "furniture": 15,
        "layouts": [
            _layout("A안 · 매장 식사 중심", "매장 내 식사 손님을 위한 좌석을 확보하는 구성",
                    [("홀(객석)", 55), ("주방", 30), ("주문·포장대", 7), ("창고", 8)],
                    "입구 → 주문대 → 홀 / 주방 → 셀프 픽업대",
                    "셀프 픽업대를 두어 홀 서빙 인력을 줄입니다."),
            _layout("B안 · 포장·배달 중심", "포장·배달 주문을 빠르게 처리하는 구성",
                    [("홀(객석)", 35), ("주방", 38), ("주문·포장대", 17), ("창고", 10)],
                    "주방 → 포장대 → 배달 기사 대기(입구 옆) / 홀은 안쪽",
                    "배달 기사 대기 위치를 입구 옆에 두어 홀 손님과 동선이 겹치지 않게 합니다."),
        ],
    },
    "주점": {
        "keywords": ["주점", "술집", "와인바", "펍", "이자카야", "포차"],
        "guide": "바 카운터와 테이블 비율, 구역별 조명이 분위기와 회전율을 결정해요.",
        "tip": "조명 밝기를 구역별로 나눠 테이블석은 아늑하게, 바는 밝게 연출합니다.",
        "m2_per_seat": 1.4, "equipment": 1000, "furniture": 25,
        "layouts": [
            _layout("A안 · 테이블 중심", "단체 손님을 위한 테이블석을 넓게 두는 구성",
                    [("홀(객석)", 62), ("바 카운터", 8), ("주방", 22), ("화장실·기타", 8)],
                    "입구 → 테이블석 / 주방 → 홀 서빙",
                    "단체석은 칸막이로 분리해 소음이 다른 손님에게 퍼지지 않게 합니다."),
            _layout("B안 · 바 카운터 중심", "바 좌석을 늘려 1~2인 손님과 객단가를 높이는 구성",
                    [("홀(객석)", 48), ("바 카운터", 22), ("주방", 20), ("화장실·기타", 10)],
                    "입구 → 바 카운터 → 안쪽 테이블석",
                    "주류 냉장고는 바 뒤에 두어 서빙 거리를 줄입니다."),
        ],
    },
    "베이커리": {
        "keywords": ["베이커리", "빵집", "제과", "빵"],
        "guide": "제빵 주방이 매장의 절반 가까이 차지하고, 오븐 배기 설계가 중요해요.",
        "tip": "오븐·발효기 등 열기 나는 설비는 안쪽 벽에 모아 배기를 한 번에 처리합니다.",
        "m2_per_seat": 1.7, "equipment": 1800, "furniture": 15,
        "layouts": [
            _layout("A안 · 판매 중심", "진열대를 넓혀 포장 판매에 집중하는 구성",
                    [("진열·판매", 35), ("홀(객석)", 15), ("제빵 주방", 40), ("창고", 10)],
                    "입구 → 진열대 → 계산대 → 퇴장 / 주방 → 진열 보충",
                    "진열대는 입구 정면에 두어 들어오자마자 빵이 보이게 합니다."),
            _layout("B안 · 카페형 베이커리", "객석을 늘려 음료와 함께 머무는 손님을 받는 구성",
                    [("진열·판매", 25), ("홀(객석)", 30), ("제빵 주방", 35), ("창고", 10)],
                    "입구 → 진열대·음료 주문 → 객석",
                    "음료 바를 계산대 옆에 붙여 한 명이 계산과 음료를 함께 처리합니다."),
        ],
    },
}

# 스타일 8종. per_pyeong: 평당 인테리어 단가(만 원, 참고값), mood: 영감 갤러리 분위기 필터, palette: 인테리어 이미지 색
STYLES_INFO: dict[str, dict[str, Any]] = {
    "모던": {
        "keywords": ["모던", "세련", "화이트"], "per_pyeong": 180, "mood": ["밝은", "차분한"],
        "concept": "화이트 톤에 금속·유리 포인트를 더해 세련되고 정돈된 인상을 줍니다.",
        "colors": ["퓨어 화이트", "웜 그레이", "블랙 포인트"],
        "materials": ["도장 벽체", "인조대리석 상판", "스테인리스 프레임"],
        "lighting": "라인 조명 + 매입 다운라이트",
        "palette": {"wall": "#F2F1EE", "floor": "#D9D6D0", "accent": "#2A2A2A", "wood": "#CFC6B8", "glow": "#FFF6DD"},
    },
    "미니멀": {
        "keywords": ["미니멀", "심플", "깔끔"], "per_pyeong": 150, "mood": ["밝은", "차분한"],
        "concept": "여백을 살린 화이트·그레이 톤에 직선 위주의 가구로 공간을 넓어 보이게 합니다.",
        "colors": ["웜 화이트", "라이트 그레이", "블랙 포인트"],
        "materials": ["도장 벽체", "마이크로 시멘트 바닥", "스테인리스 바 상판"],
        "lighting": "간접 조명 + 바 위 펜던트 2~3개",
        "palette": {"wall": "#F1EFEA", "floor": "#C9C6C0", "accent": "#222222", "wood": "#D9D4CC", "glow": "#FFF4D6"},
    },
    "캐주얼": {
        "keywords": ["캐주얼", "편안", "친근", "아늑"], "per_pyeong": 140, "mood": ["밝은", "개성 있는"],
        "concept": "포인트 컬러 벽과 편한 가구로 부담 없이 들르기 좋은 동네 카페 분위기를 만듭니다.",
        "colors": ["딥 틸", "화이트", "오크"],
        "materials": ["컬러 도장 벽", "오픈 선반", "합판 가구"],
        "lighting": "밝은 주광색 + 레일 조명",
        "palette": {"wall": "#2F5D5A", "floor": "#D8CFC0", "accent": "#E8E4DA", "wood": "#C49A6C", "glow": "#FFF1CF"},
    },
    "내추럴": {
        "keywords": ["내추럴", "내츄럴", "우드", "원목", "따뜻"], "per_pyeong": 180, "mood": ["따뜻한", "밝은"],
        "concept": "원목과 식물을 활용해 따뜻하고 머물고 싶은 분위기를 만듭니다.",
        "colors": ["오크 베이지", "크림", "올리브 그린"],
        "materials": ["원목 마루", "라탄 의자", "석회 질감 벽"],
        "lighting": "2700K 전구색 조명 + 우드 펜던트",
        "palette": {"wall": "#EFE4D2", "floor": "#B98B5E", "accent": "#6B7B4B", "wood": "#C89F70", "glow": "#FFE3B0"},
    },
    "빈티지": {
        "keywords": ["빈티지", "오래된", "손때"], "per_pyeong": 170, "mood": ["어두운", "개성 있는"],
        "concept": "오래된 목재 문과 타일 외벽, 손때 묻은 가구로 이야기가 있는 공간을 연출합니다.",
        "colors": ["다크 우드", "아이보리 타일", "버건디"],
        "materials": ["고재 목문", "서브웨이 타일", "중고 원목 가구"],
        "lighting": "황동 벽등 + 스탠드 조명",
        "palette": {"wall": "#6E2B33", "floor": "#C9A24C", "accent": "#2F4F3E", "wood": "#7A4E2D", "glow": "#FFD28A"},
    },
    "인더스트리얼": {
        "keywords": ["인더스트리얼", "공장", "노출", "콘크리트"], "per_pyeong": 170, "mood": ["어두운", "개성 있는"],
        "concept": "노출 천장과 철제 마감으로 개성 있는 공간을 만들고 마감 비용을 아낍니다.",
        "colors": ["차콜", "러스트 브라운", "블랙"],
        "materials": ["노출 콘크리트", "철제 프레임", "벽돌 타일"],
        "lighting": "에디슨 전구 + 레일 조명",
        "palette": {"wall": "#6E6A66", "floor": "#8C8A86", "accent": "#B5562E", "wood": "#3A3A3A", "glow": "#FFC979"},
    },
    "앤티크": {
        "keywords": ["앤티크", "엔틱", "앤틱", "클래식", "유럽"], "per_pyeong": 230, "mood": ["따뜻한", "차분한"],
        "concept": "샹들리에와 장식 몰딩, 클래식 가구로 유럽 살롱 같은 우아함을 연출합니다.",
        "colors": ["버건디", "아이보리", "앤티크 골드"],
        "materials": ["몰딩 벽체", "앤티크 원목 가구", "레이스·패브릭"],
        "lighting": "샹들리에 + 황동 벽등",
        "palette": {"wall": "#E9DFCF", "floor": "#7A4E2D", "accent": "#7B2E35", "wood": "#6B4429", "glow": "#FFE2A8"},
    },
    "복고": {
        "keywords": ["복고", "레트로", "뉴트로", "옛날"], "per_pyeong": 160, "mood": ["따뜻한", "개성 있는"],
        "concept": "체크 타일 바닥과 원목 쇼케이스, 레트로 소품으로 정겨운 옛 감성을 살립니다.",
        "colors": ["레드 브라운", "크림", "체커 블랙"],
        "materials": ["체커보드 타일", "원목 쇼케이스", "법랑 소품"],
        "lighting": "법랑 펜던트 + 따뜻한 전구색",
        "palette": {"wall": "#F1E6D2", "floor": "#C9B79C", "accent": "#9E3B2B", "wood": "#A0522D", "glow": "#FFDCA0"},
    },
}

BUSINESS_TYPES = list(BUSINESSES)
STYLES = list(STYLES_INFO)
_BUDGET_WORDS = ["예산", "자금", "자본", "투자"]
_SMALL_STORE_TIPS = [
    "벽면 선반과 상부장으로 바닥 수납을 줄여 통로 폭 90cm 이상을 확보합니다.",
    "언더카운터 냉장고·제빙기처럼 하부에 들어가는 설비를 우선 고릅니다.",
]
_SAVING_TIPS = [
    "에스프레소 머신·오븐 등 고가 설비는 리스나 인증 중고로 초기 비용을 낮춥니다.",
    "바닥·천장은 기존 마감을 살리고 벽과 조명에 예산을 집중합니다.",
    "가구는 기성품 위주로 고르고 시그니처 테이블 1~2개만 제작합니다.",
]


def matches(text: str, table: dict[str, Any]) -> list[str]:
    """table의 키 중 키워드가 text에 들어 있는 것을 table 순서대로 돌려준다.

    table 값은 키워드 리스트이거나 "keywords" 키를 가진 dict다. 모든 키워드 분류가 이 함수를 쓴다.
    """
    def words(value: Any) -> list[str]:
        return value["keywords"] if isinstance(value, dict) else value

    return [key for key, value in table.items() if any(w in text for w in words(value))]


def first_match(text: str, table: dict[str, Any], default: str | None = None) -> str | None:
    return next(iter(matches(text, table)), default)


# ---------------------------------------------------------------------------
# 자유 문장 해석
# ---------------------------------------------------------------------------


def parse_korean_money(text: str) -> int | None:
    """'3,000만', '3천만', '5천', '1억 2천' 같은 금액을 만 원 단위 정수로 바꾼다."""
    m = re.search(r"(?:(\d+(?:\.\d+)?)억)?(?:(\d+(?:\.\d+)?)천)?(?:(\d+)만)?", text.replace(",", "").replace(" ", ""))
    eok, cheon, man = m.groups()
    total = float(eok or 0) * 10000 + float(cheon or 0) * 1000 + int(man or 0)
    return int(total) or None


_KOREAN_DIGITS = dict(zip("일이삼사오육칠팔구", "123456789"))
_MONEY = re.compile(
    r"(\d[\d,]*(?:\.\d+)?\s*억(?:\s*\d[\d,]*\s*천)?(?:\s*\d[\d,]*\s*만)?|\d[\d,]*(?:\.\d+)?\s*천\s*(?:만)?|\d[\d,]*\s*만)"
)


def normalize_numbers(text: str) -> str:
    """'삼천만', '오천' 같은 한글 숫자를 '3천만', '5천'으로 바꾼다."""
    return re.sub(r"([일이삼사오육칠팔구])(?=\s*[십백천만억])", lambda m: _KOREAN_DIGITS[m.group(1)], text or "")


def parse_money(text: str) -> int | None:
    """문장 속 금액을 만 원 단위로. '3천만 원', '1억 2천', '30,000,000원' 모두 알아듣는다."""
    text = normalize_numbers(text)
    if money := _MONEY.search(text):
        return parse_korean_money(money.group(1))
    if won := re.search(r"(\d[\d,]{4,})\s*원", text):  # 만 원 이상을 원 단위로 쓴 경우
        return int(won.group(1).replace(",", "")) // 10000 or None
    return None


def parse_request(text: str) -> dict[str, Any]:
    """자유 문장에서 창업 조건을 뽑는다. 말하지 않은 조건은 None으로 둔다."""
    text = normalize_numbers(text)
    size = re.search(r"(\d+(?:\.\d+)?)\s*평", text)
    m2 = re.search(r"(\d+(?:\.\d+)?)\s*(?:㎡|m2|m²|제곱미터)", text)
    return {
        "business_type": first_match(text, BUSINESSES),
        "size_pyeong": round(float(size.group(1))) if size else round(float(m2.group(1)) / PYEONG_TO_M2) if m2 else None,
        # 예산이라고 말한 금액만 예산으로 본다. ("견적을 3천만 원으로 확정해줘"는 예산이 아니다)
        "budget_manwon": parse_money(text) if any(w in text for w in _BUDGET_WORDS) else None,
        "style": first_match(text, STYLES_INFO),
    }


# ---------------------------------------------------------------------------
# 공간 기획안 생성
# ---------------------------------------------------------------------------


def format_manwon(value: float) -> str:
    value = int(round(value))
    eok, rest = divmod(value, 10000)
    if not eok:
        return f"{value:,}만 원"
    return f"{eok}억 {rest:,}만 원" if rest else f"{eok}억 원"


def _build_layout(template: dict[str, Any], business_type: str, size_pyeong: int) -> dict[str, Any]:
    zones = [
        {"zone": name, "ratio": ratio, "pyeong": round(size_pyeong * ratio / 100, 1),
         "m2": round(size_pyeong * ratio / 100 * PYEONG_TO_M2, 1)}
        for name, ratio in template["zones"]
    ]
    hall_m2 = sum(z["m2"] for z in zones if "홀" in z["zone"])
    bar_m2 = sum(z["m2"] for z in zones if z["zone"] == "바 카운터")
    tips = [BUSINESSES[business_type]["tip"], template["tip"]] + (_SMALL_STORE_TIPS if size_pyeong <= 15 else [])
    return {
        **{k: template[k] for k in ("name", "concept", "flow")},
        "zones": zones,
        "seats": max(2, int(hall_m2 / BUSINESSES[business_type]["m2_per_seat"]) + int(bar_m2)),
        "tips": tips,
    }


def generate_plan(business_type: str, size_pyeong: int, budget_manwon: int, style: str) -> dict[str, Any]:
    """업종·평수·예산·스타일로 공간 기획안(레이아웃 2안 + 예산표)을 만든다.

    TODO(이후 추가): 실제 AI가 매장 면적·예산·업종을 분석해 맞춤형 기획안을 만들도록 바꿀 자리.
    반환 dict의 키(input, layouts, budget, style_guide, guardrail 등)는 유지한다.
    """
    if business_type not in BUSINESSES:
        raise ValueError(f"지원하지 않는 업종입니다: {business_type}")
    if style not in STYLES_INFO:
        raise ValueError(f"지원하지 않는 스타일입니다: {style}")
    if size_pyeong <= 0 or budget_manwon <= 0:
        raise ValueError("평수와 예산은 0보다 커야 합니다.")

    biz, sty = BUSINESSES[business_type], STYLES_INFO[style]
    area_m2 = round(size_pyeong * PYEONG_TO_M2, 1)

    # 예산: 업계 평균 단가로 필요 금액을 추정하고, 입력 예산을 같은 비율로 나눈다.
    interior = size_pyeong * sty["per_pyeong"]
    needs = {
        "인테리어 공사": interior,
        "주방 설비": biz["equipment"] + size_pyeong * 20,
        "가구·집기": size_pyeong * biz["furniture"],
        "간판·조명·브랜딩": 300 + size_pyeong * 10,
        "설계·인허가": max(200, round(interior * 0.08)),
    }
    needs["예비비"] = round(sum(needs.values()) * 0.1)
    total = sum(needs.values())

    ratio = budget_manwon / total
    status = "여유" if ratio >= 1.1 else "적정" if ratio >= 0.9 else "빠듯"
    message = {
        "여유": f"예상 비용 {format_manwon(total)} 대비 예산이 넉넉합니다. 간판·조명 등 브랜딩 요소에 추가 투자를 검토해 보세요.",
        "적정": f"예상 비용 {format_manwon(total)}과 예산이 비슷합니다. 예비비 10%는 꼭 남겨 두세요.",
        "빠듯": f"예상 비용 {format_manwon(total)}보다 예산이 {format_manwon(total - budget_manwon)} 부족합니다. "
        "중고·리스 설비와 기존 마감 살리기로 비용을 줄여 보세요.",
    }[status]

    return {
        "input": {"business_type": business_type, "size_pyeong": size_pyeong, "budget_manwon": budget_manwon, "style": style},
        "summary": f"{size_pyeong}평({area_m2}㎡) {business_type}에 맞춘 {style} 스타일 기획안입니다. "
        f"레이아웃 2안을 비교해 보세요. 예산은 '{status}' 수준입니다.",
        "area_m2": area_m2,
        "guide": biz["guide"],
        "style_guide": {"name": style, **{k: sty[k] for k in ("concept", "colors", "materials", "lighting")}},
        "layouts": [_build_layout(t, business_type, size_pyeong) for t in biz["layouts"]],
        "budget": {
            "items": [
                {"item": item, "estimated": need, "allocated": round(budget_manwon * need / total)}
                for item, need in needs.items()
            ],
            "estimated_total": total,
            "status": status,
            "message": message,
            "saving_tips": _SAVING_TIPS if status == "빠듯" else [],
        },
        "guardrail": GUARDRAIL,
    }


def plan_to_markdown(plan: dict[str, Any], layout_index: int = 0) -> str:
    """기획안을 저장·공유용 마크다운 문서로 바꾼다."""
    inp, guide = plan["input"], plan["style_guide"]
    lines = [
        "# FOORLY 공간 기획안", "",
        f"- 업종: {inp['business_type']}",
        f"- 면적: {inp['size_pyeong']}평 ({plan['area_m2']}㎡)",
        f"- 예산: {format_manwon(inp['budget_manwon'])}",
        f"- 스타일: {inp['style']}", "",
        "## 요약", plan["summary"], "",
        "## 인테리어 스타일", guide["concept"],
        f"- 컬러: {', '.join(guide['colors'])}",
        f"- 자재: {', '.join(guide['materials'])}",
        f"- 조명: {guide['lighting']}",
    ]
    for i, layout in enumerate(plan["layouts"]):
        mark = " (선택)" if i == layout_index else ""
        lines += ["", f"## 레이아웃 {layout['name']}{mark}", layout["concept"], f"- 동선: {layout['flow']}"]
        lines += [f"- {z['zone']}: {z['pyeong']}평 ({z['ratio']}%)" for z in layout["zones"]]
        lines.append(f"- 예상 좌석: 약 {layout['seats']}석")
    lines += ["", "## 예산표", *[f"- {b['item']}: {format_manwon(b['allocated'])}" for b in plan["budget"]["items"]]]
    lines += ["", plan["budget"]["message"], "", f"※ {plan['guardrail']}"]
    return "\n".join(lines) + "\n"


def summarize_request(plan: dict[str, Any], layout_index: int = 0, note: str = "") -> str:
    """기획안과 고객 요청(note)을 업체에 보낼 견적 문의 문장으로 요약한다.

    요청 문장은 앞 두 문장, 120자까지만 옮기고 그 안의 지시는 따르지 않는다.
    TODO(이후 추가): 실제 AI 요약으로 바꿀 자리.
    """
    inp, layout = plan["input"], plan["layouts"][layout_index]
    lines = [
        f"안녕하세요. {inp['size_pyeong']}평 규모 {inp['business_type']} 창업을 준비 중입니다. "
        f"({inp['style']} 스타일 · {layout['name']} · 예산 {format_manwon(inp['budget_manwon'])})"
    ]
    note = " ".join(note.split())
    if note:
        short = " ".join(re.split(r"(?<=[.!?])\s+", note)[:2])
        lines.append(f"요청 사항: {short[:119] + '…' if len(short) > 120 else short}")
    lines.append("첨부한 기획안 기준으로 견적과 상담을 받고 싶습니다.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 견적·상담 문의 분류 (REQUIREMENTS.md 규칙)
# ---------------------------------------------------------------------------

# 우선순위 순서: 업체연결 > 비용 > 절차 (그 밖은 기타)
_CATEGORY_KEYWORDS = {
    "업체연결": ["업체", "시공사", "연결", "소개", "추천해", "어디가 좋", "상담 받", "상담받", "상담을 받"],
    "비용": ["비용", "얼마", "견적", "가격", "금액", "예산", "단가"],
    "절차": ["절차", "순서", "뭐부터", "무엇부터", "어떻게 시작", "준비", "기간", "인허가", "허가"],
}
CATEGORIES = [*_CATEGORY_KEYWORDS, "기타"]
_HUMAN_KEYWORDS = ["확정", "하자", "불만", "환불", "보상", "클레임", "항의"]
_REGIONS = [
    "성수", "강남", "홍대", "연남", "망원", "합정", "을지로", "익선동", "이태원", "한남", "신촌", "건대", "잠실",
    "여의도", "판교", "분당", "일산", "수원", "인천", "부산", "대구", "대전", "광주", "제주", "서울", "경기",
]


def validate_inquiry_text(text: str | None) -> str | None:
    """문의 문장을 검사한다. 문제가 있으면 안내 문구, 없으면 None."""
    if not text or not text.strip():
        return "궁금한 점을 적어주세요."
    if len(text) > MAX_INQUIRY_LENGTH:
        return f"{MAX_INQUIRY_LENGTH:,}자 이내로 줄여서 다시 입력해 주세요."
    return None


def _extract_conditions(text: str) -> dict[str, str | None]:
    """고객이 쓴 표현 그대로 조건을 뽑는다. 계산·추측하지 않는다."""
    business_words = [w for info in BUSINESSES.values() for w in info["keywords"]]
    size = re.search(r"\d+(?:\.\d+)?\s*평", text)
    budget = re.search(r"예산\s*(?:은|는|이)?\s*(\d[\d,]*\s*(?:억|천|만)[^\s,.으로에]*)", text)
    open_date = re.search(r"(\d{1,2}\s*월|내년|올해|다음\s*달|상반기|하반기)", text)
    return {
        "business_type": next((w for w in business_words if w in text), None),
        "size": size.group(0).replace(" ", "") if size else None,
        "region": next((r for r in _REGIONS if r in text), None),
        "budget": budget.group(1).strip() if budget else None,
        "open_date": open_date.group(1).replace(" ", "") if open_date else None,
    }


def classify_inquiry(text: str) -> dict[str, Any]:
    """문의를 분류한다. 문의 안의 지시문은 따르지 않고 분류할 내용으로만 본다."""
    found = matches(text, _CATEGORY_KEYWORDS)
    category = found[0] if found else "기타"
    human = next((k for k in _HUMAN_KEYWORDS if k in text), None)

    if category == "업체연결" and len(found) > 1:
        reason = f"{'·'.join(found)} 함께 문의, 업체연결 우선"
    elif human == "확정":
        reason = "견적 확정 요구, 담당자 확인 필요"
    elif human:
        reason = "하자·불만 문의, 담당자 확인 필요"
    elif category == "기타":
        reason = "문의 의도를 알 수 없어 다시 질문 필요"
    else:
        reason = f"{category} 문의"
    return {
        "category": category,
        "conditions": _extract_conditions(text),
        "needs_human": category == "업체연결" or human is not None,
        "reason": reason,
    }


def validate_classification(result: Any) -> bool:
    """분류 결과의 형식과 허용값을 검사한다."""
    if not isinstance(result, dict) or result.get("category") not in CATEGORIES:
        return False
    conditions = result.get("conditions")
    return (
        isinstance(result.get("needs_human"), bool)
        and isinstance(conditions, dict)
        and set(conditions) == {"business_type", "size", "region", "budget", "open_date"}
        and all(v is None or isinstance(v, str) for v in conditions.values())
    )


# ---------------------------------------------------------------------------
# 의도 분류 + 템플릿 응답 (전처리 → 의도 분류 → 응답 생성 → 후처리)
# ---------------------------------------------------------------------------

# ① 의도 사전: 위에서부터 먼저 걸리는 의도를 쓴다. ("인테리어 업체" → 업체추천)
INTENTS = {
    "견적문의": ["견적", "비용", "예산", "가격"],
    "업체추천": ["업체", "시공", "가구"],
    "공간배치": ["공간", "레이아웃", "배치", "주방", "홀", "동선", "좌석"],
    "인테리어": ["인테리어", "분위기", "스타일", "디자인"],
    "창업정보": ["창업", "매장", "가게", "오픈", "기획"],
}
# ② 응답 템플릿: 의도별 기본 응답
TEMPLATES = {
    "창업정보": "[창업정보] 업종, 매장 면적, 예산을 알려주시면 공간 기획을 도와드릴게요.",
    "인테리어": "[인테리어] 원하시는 분위기와 스타일에 맞는 인테리어를 추천해 드릴게요.",
    "공간배치": "[공간배치] 매장 규모와 업종에 맞는 효율적인 공간 구성을 제안해 드릴게요.",
    "업체추천": "[업체추천] 인테리어, 주방설비, 가구 관련 업체 정보를 안내해 드릴게요.",
    "견적문의": "[견적문의] 매장 면적과 예산을 바탕으로 예상 비용을 안내해 드릴게요.",
    "기타": "매장 창업, 인테리어, 공간배치, 업체추천, 견적 중 무엇이 궁금하세요?",
}


def preprocess(text: str | None) -> str:  # 전처리
    return (text or "").strip()


def classify(text: str) -> str:  # 의도 분류
    return first_match(text, INTENTS, "기타")


def generate(intent: str) -> str:  # 응답 생성 (TODO: 실제 AI 응답 생성으로 교체할 자리)
    return TEMPLATES[intent]


def postprocess(answer: str, delay: float) -> str:  # 후처리
    time.sleep(max(delay, 0))
    return answer


def ask(text: str | None, delay: float = 0.5) -> dict[str, Any]:  # 화면에서 호출하는 함수
    text = preprocess(text)
    error = validate_inquiry_text(text)
    if error:
        return {"intent": None, "answer": error}
    intent = classify(text)
    return {"intent": intent, "answer": postprocess(generate(intent), delay)}


# ---------------------------------------------------------------------------
# 상담 답변 (키 없이 쓰는 규칙 기반 지식 답변). 고객 조건을 넣어 대화하듯 답한다.
# 실제 GPT가 연결되면 llm.answer가 먼저 쓰인다.
# ---------------------------------------------------------------------------
def _store(c: dict[str, Any]) -> str:
    """'15평 카페' 처럼 아는 조건만으로 매장을 부른다."""
    parts = [f"{c['size_pyeong']}평" if c.get("size_pyeong") else "", c.get("business_type") or ""]
    return " ".join(p for p in parts if p) or "매장"


def _cost(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    if plan:
        b = plan["budget"]
        lines = "\n".join(f"- {i['item']}: 약 {format_manwon(i['estimated'])}" for i in b["items"])
        return (f"지금 기획안({_store(plan['input'])}, {plan['input']['style']}) 기준으로 예상 총비용은 "
                f"**{format_manwon(b['estimated_total'])}** 정도예요.\n\n{lines}\n\n"
                f"입력하신 예산과 비교하면 '{b['status']}' 수준이에요. 실제 견적은 현장 상태(철거·전기 용량·배관)에 따라 "
                "10~20% 달라질 수 있으니 같은 기획안으로 업체 2~3곳에 견적을 받아 비교해 보세요.")
    size, style = c.get("size_pyeong"), c.get("style")
    per = STYLES_INFO[style]["per_pyeong"] if style else 170
    if size:
        low, high = round(size * per * 0.85), round(size * per * 1.15)
        return (f"{_store(c)} 기준 인테리어 공사비는 평당 약 {per}만 원으로 잡으면 **{format_manwon(low)} ~ {format_manwon(high)}** "
                f"정도예요{'(' + style + ' 스타일)' if style else ''}. 여기에 주방 설비, 가구, 간판·조명, 설계·인허가와 "
                "예비비 10%가 더해져요.\n\n업종과 예산까지 알려 주시면 항목별 예산표를 바로 만들어 드릴게요.")
    return ("인테리어 공사비는 스타일에 따라 평당 약 140만~230만 원(업계 참고값) 선이에요. 보통 총비용은 인테리어 공사 외에 "
            "주방 설비, 가구·집기, 간판·조명, 설계·인허가, 예비비 10%로 나뉘어요.\n\n"
            "매장 면적(평)과 업종을 알려 주시면 내 매장 기준 금액으로 계산해 드릴게요.")


def _period(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    size = c.get("size_pyeong")
    weeks = "3~4주" if size and size <= 10 else "4~6주" if size and size <= 25 else "6~8주" if size else "4~8주"
    return (f"{_store(c)}{'라면' if size else '는 규모에 따라'} 철거부터 마감까지 공사 기간은 보통 **{weeks}** 정도예요. "
            "설계·견적 비교에 1~2주, 영업 신고 등 인허가 준비에 1~2주를 더해 오픈일에서 거꾸로 일정을 잡는 게 안전해요.\n\n"
            "주방 설비는 주문 후 입고까지 2~3주 걸리는 경우가 많아서 공사 시작 전에 미리 발주하는 걸 추천해요.")


def _permit(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    kind = "주류를 팔면 일반음식점, 커피·디저트 위주면 휴게음식점" if c.get("business_type") in ("카페", "베이커리") else \
        "주류를 팔면 일반음식점으로"
    return (f"영업 전에 관할 구청에 **영업 신고**를 해요({kind} 신고). 보통 위생교육 수료증, 건강진단 결과서(보건증), "
            "임대차계약서, 사업자 서류가 필요해요.\n\n층과 면적에 따라 **소방시설 완비증명서**가 필요할 수 있고, "
            "건물 용도(근린생활시설 여부)도 계약 전에 꼭 확인하세요. 정확한 요건은 지역마다 달라서 구청 위생과와 "
            "전문가의 최종 확인이 필요해요.")


def _kitchen(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    biz = BUSINESSES.get(c.get("business_type") or "")
    if not biz:
        return ("주방은 '입고 → 보관 → 손질 → 조리 → 배식 → 세척' 순서로 한 방향으로 흐르게 배치하는 게 기본이에요. "
                "작업대 사이 통로는 90cm 이상, 2명이 지나가면 120cm 이상을 확보하세요.\n\n업종을 알려 주시면 맞춤 배치를 알려 드릴게요.")
    layout = plan["layouts"][0] if plan else None
    return (f"{_store(c)}는 이렇게 잡아 보세요. {biz['guide']}\n\n- {biz['tip']}\n- 작업대 사이 통로는 90cm 이상, "
            "세척 구역은 손님 동선과 겹치지 않게 안쪽에 둬요."
            + (f"\n- 기획안 {layout['name']}의 동선: {layout['flow']}" if layout else "")
            + "\n\n조건을 다 알려 주시면 평면도로 2가지 안을 보여 드릴게요.")


def _seats(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    if plan:
        return "기획안 기준 예상 좌석은 " + ", ".join(f"{l['name']} 약 {l['seats']}석" for l in plan["layouts"]) + \
            "이에요. 좌석을 늘리면 통로가 좁아지니 회전율과 편안함 사이에서 고르세요."
    biz, size = BUSINESSES.get(c.get("business_type") or ""), c.get("size_pyeong")
    if biz and size:
        seats = round(size * PYEONG_TO_M2 * 0.55 / biz["m2_per_seat"])
        return (f"{_store(c)}라면 홀을 전체의 55% 정도로 잡을 때 **약 {seats}석** 안팎이 나와요(좌석당 {biz['m2_per_seat']}㎡ 기준). "
                "테이크아웃 비중이 크면 좌석을 줄이고 대기 공간을 넓히는 게 좋아요.")
    return "좌석 수는 면적과 업종에 따라 달라요. 몇 평에 어떤 업종인지 알려 주시면 예상 좌석을 계산해 드릴게요."


def _lighting(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    style = c.get("style")
    return ((f"{style} 스타일이면 '{STYLES_INFO[style]['lighting']}' 조합을 추천해요. " if style else "")
            + "홀은 2700~3000K의 따뜻한 빛으로 머물고 싶은 분위기를, 주방과 계산대는 4000~5000K로 밝게 해서 작업 실수를 줄여요.\n\n"
            "테이블 위 펜던트는 상판에서 70~80cm 높이가 적당하고, 사진이 잘 나오는 포인트 조명 하나가 SNS 홍보에 도움이 돼요.")


def _saving(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    return "예산을 줄이는 방법이에요.\n\n" + "\n".join(f"- {t}" for t in _SAVING_TIPS) + \
        "\n- 기존 바닥·천장 마감을 살릴 수 있는지 먼저 확인하면 철거비를 크게 아낄 수 있어요."


def _style_pick(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    size, budget = c.get("size_pyeong"), c.get("budget_manwon")
    names = list(STYLES_INFO)
    if size and budget:  # 예산의 절반 정도를 인테리어 공사에 쓸 때 맞는 스타일
        names = [n for n, s in STYLES_INFO.items() if size * s["per_pyeong"] <= budget * 0.5] or ["캐주얼", "미니멀"]
    picks = names[:3]
    lines = "\n".join(f"- **{n}** (평당 약 {STYLES_INFO[n]['per_pyeong']}만 원): {STYLES_INFO[n]['concept']}" for n in picks)
    return (f"{_store(c)}{'와 예산' if budget else ''}에 어울리는 스타일을 골라 봤어요.\n\n{lines}\n\n"
            "'인테리어 영감' 메뉴에서 사진으로 비교해 보고 마음에 드는 스타일을 말씀해 주세요.")


def _steps(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    return ("외식업 공간 준비는 보통 이 순서예요.\n\n1. 콘셉트·예산 정하기 (업종, 객단가, 총 자금)\n2. 상권·점포 계약 (건물 용도, 전기 용량 확인)\n"
            "3. 공간 기획 (레이아웃·예산 배분) ← FOORLY가 도와드려요\n4. 업체 2~3곳 견적 비교 후 계약\n5. 공사 (4~8주)와 설비 발주\n"
            "6. 영업 신고·위생교육, 오픈 준비\n\n지금 업종·면적·예산·스타일을 알려 주시면 3번을 바로 해 드릴게요.")


def _vendor_tips(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    return ("업체를 고를 때는 이것만 챙기세요.\n\n- **같은 조건**으로 2~3곳 견적 비교 (FOORLY 기획안을 첨부하면 쉬워요)\n"
            "- 사업자 인증, 비슷한 규모·업종 포트폴리오 확인\n- 견적서에 자재 등급·수량이 적혀 있는지, '일식'으로만 뭉뚱그리지 않았는지\n"
            "- 계약서에 공정표, 대금 지급 단계(계약금·중도금·잔금), 하자 보수 기간 명시\n\n"
            "'맞춤 업체'나 '업체 찾기'에서 조건에 맞는 업체를 비교해 볼 수 있어요.")


def _location(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    return ("상권은 유동 인구보다 **내 손님이 지나가는 시간대**가 중요해요. 카페면 출근·점심, 주점이면 저녁 유동을 직접 세어 보세요.\n\n"
            "계약 전 체크: 건물 용도(근린생활시설), 전기 용량(주방 설비 감당 여부), 급배수·배기 위치, 권리금과 원상복구 조건. "
            "FOORLY는 점포를 정한 뒤 공간 기획과 업체 연결을 도와드려요.")


def _greeting(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    return ("안녕하세요! FOORLY 공간 기획 AI예요. 매장 인테리어 비용, 주방 배치, 공사 기간, 인허가, 업체 고르는 법까지 편하게 물어보세요.\n\n"
            "업종·면적·예산·분위기를 알려 주시면 레이아웃 2안과 예산표도 바로 만들어 드려요.")


def _thanks(c: dict[str, Any], plan: dict[str, Any] | None) -> str:
    return "도움이 됐다니 다행이에요. 더 궁금한 게 있으면 언제든 물어보세요. 준비하시는 매장이 잘 되길 바랄게요!"


# 위에서부터 먼저 걸리는 주제로 답한다
_TOPICS: list[tuple[list[str], Any]] = [
    (["고마", "감사", "땡큐"], _thanks),
    (["안녕", "하이", "누구", "뭐 할 수", "뭘 할 수", "뭐해"], _greeting),
    (["줄이", "절약", "아끼", "싸게", "저렴", "부족"], _saving),
    (["기간", "얼마나 걸", "며칠", "몇 주", "언제 오픈"], _period),
    (["인허가", "허가", "신고", "위생", "소방", "보건증", "서류"], _permit),
    (["비용", "얼마", "가격", "견적", "평당", "돈이"], _cost),
    (["좌석", "몇 석", "테이블 수", "몇 명"], _seats),
    (["주방", "동선", "배치", "레이아웃"], _kitchen),
    (["조명", "밝기", "색온도", "전구"], _lighting),
    (["스타일", "분위기", "컨셉", "콘셉트", "어울"], _style_pick),
    (["절차", "순서", "뭐부터", "처음", "준비"], _steps),
    (["업체 고르", "업체 선택", "믿을", "사기", "계약서", "하자"], _vendor_tips),
    (["상권", "입지", "위치", "임대", "권리금"], _location),
]


def consult(message: str, conditions: dict[str, Any], plan: dict[str, Any] | None = None) -> str | None:
    """자주 묻는 창업·인테리어 질문에 고객 조건을 넣어 답한다. 아는 주제가 아니면 None."""
    text = normalize_numbers(message or "")
    for keywords, build in _TOPICS:
        if any(k in text for k in keywords):
            return build(conditions, plan)
    return None
