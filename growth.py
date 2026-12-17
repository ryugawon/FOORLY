"""FOORLY 성장 전략: 고객 여정 KPI, 미디어믹스 시뮬레이션, 광고 지표 진단, 타깃 메시지.

광고 수치(CPC·CTR·전환율)는 실제 집행 전 과제용 가정값이다. 화면에서 고칠 수 있는 값은
'가정값', 나머지는 계산값으로 구분해 보여 준다. (참고: MY ZINE 미디어믹스 기획안, 데이터 리터러시 수업)
"""

from __future__ import annotations

from typing import Any

PERIOD_WEEKS = 4
DEFAULT_BUDGET = 3_000_000  # 원, VAT 별도

# 북극성 지표: 플랫폼이 만드는 가치(창업자와 업체의 연결)를 가장 잘 보여 주는 숫자 하나
NORTH_STAR = "기획안이 첨부된 견적 문의 수"

# 고객 여정 5단계 (데이터 리터러시 수업) → FOORLY에서 그 단계를 보여 주는 행동과 지표
JOURNEY = [
    {"stage": "인지", "mind": "이런 서비스가 있네?", "action": "광고·SNS·검색으로 FOORLY 방문",
     "metric": "방문 수 · 광고 CTR", "strategy": "'15평 카페 예산표 3분' 같은 후킹 메시지로 클릭을 만든다"},
    {"stage": "탐색", "mind": "나한테 맞을까?", "action": "AI 기획안 완료 · 업체 상세 조회",
     "metric": "AI 기획 완료율 · 상세 조회율", "strategy": "예산표·레이아웃 2안·포트폴리오로 USP를 바로 체감하게 한다"},
    {"stage": "결정", "mind": "문의해 볼까?", "action": "기획안 첨부 견적 문의",
     "metric": "견적 문의 전환율(CVR)", "strategy": "요청 사항 엔터 한 번 → 문의 창, 3곳 동시 비교로 문의 부담을 낮춘다"},
    {"stage": "경험", "mind": "업체 응대는 어떨까?", "action": "업체 수락 · 상담",
     "metric": "업체 응답률", "strategy": "빠른 응답 업체를 위로, 수락 즉시 연락처 전달로 기다림을 줄인다"},
    {"stage": "확인", "mind": "잘 선택했나?", "action": "계약 (후기는 2차)",
     "metric": "계약 전환율", "strategy": "계약 후 후기·재방문 관리로 다음 창업자의 신뢰를 만든다"},
]

# 유료 채널 (가상 집행). share·cpc·ctr은 가정값이고 화면에서 바꿀 수 있다.
CHANNELS = [
    {"type": "SA", "media": "네이버 검색광고", "format": "파워링크", "device": "PC/MO",
     "share": 30, "cpc": 1200, "ctr": 3.0,
     "note": "'카페 창업 비용', '소형 카페 인테리어', '식당 인테리어 견적' 등 검색 의도 타깃"},
    {"type": "DA", "media": "Meta", "format": "인스타그램 릴스", "device": "MO",
     "share": 30, "cpc": 800, "ctr": 1.2,
     "note": "30~45세 예비 외식 창업자 · '15평 카페 AI 기획 비포/애프터' 소재"},
    {"type": "Video", "media": "YouTube", "format": "쇼츠", "device": "MO",
     "share": 20, "cpc": 700, "ctr": 0.8,
     "note": "평면도 A안/B안 비교 숏폼 · 창업·인테리어 관심층"},
    {"type": "DA", "media": "Meta", "format": "리타겟팅", "device": "MO",
     "share": 20, "cpc": 600, "ctr": 1.8,
     "note": "기획안은 만들고 문의하지 않은 방문자 · '같은 조건 3곳 비교 견적' 소재"},
]

# 운영 단계: 신규 서비스라 초기엔 트래픽 위주 → 데이터가 쌓이면 전환 캠페인 비중을 키운다.
PHASES = {
    "초기 (트래픽 70 : 전환 30)": 0.3,
    "데이터 축적 후 (트래픽 40 : 전환 60)": 0.6,
}
# 가정: 전환 캠페인은 클릭이 비싸지만(+30%) 들어온 사람이 기획을 시작할 확률이 높다(+50%).
CONVERSION_CPC_UPLIFT = 0.3
CONVERSION_RATE_UPLIFT = 0.5

# 방문 → 계약 단계별 전환율 가정값 (앞 단계 대비)
FUNNEL_RATES = {
    "AI 기획 시작": 0.35,
    "AI 기획 완료": 0.70,
    "업체 상세 조회": 0.50,
    "견적 문의": 0.20,
    "계약": 0.15,
}

# 진단 기준 (과제용 벤치마크, 광고 유형별). CVR = 견적 문의 ÷ 클릭.
# 검색광고는 의도가 분명해 CTR·CPM이 높고, 영상은 노출이 싸지만 클릭이 적다.
BENCHMARKS = {
    "SA": {"ctr": 2.5, "cvr": 1.5, "cpm": 50000},
    "DA": {"ctr": 1.0, "cvr": 0.8, "cpm": 10000},
    "Video": {"ctr": 0.7, "cvr": 0.6, "cpm": 7000},
}

# 실제·가상 구분 (기획안의 '실제 실행 / 가상 Paid' 구분을 따른다)
ORGANIC = [
    ("실제", "인스타그램 '오늘의 평면도' 시리즈: 매주 업종 하나를 골라 A안/B안 평면도 카드뉴스"),
    ("실제", "창업 커뮤니티 후기 콘텐츠: '15평 카페 예산 3천, AI 예산표로 줄인 항목' 글"),
    ("실제", "기획안 공유 링크: 저장·공유한 기획안이 새 방문을 데려오는 바이럴 루프"),
    ("조건부", "입점 업체 포트폴리오 리그램 (업체 동의 필요)"),
    ("가상", "Meta·YouTube·네이버 유료 광고 (위 미디어믹스)"),
    ("가상 확장", "창업 박람회 부스 QR, 창업 교육 기관 제휴, 인테리어 크리에이터 협업"),
]

# 타깃 세그먼트 → 니즈 → USP → 메시지 (수업: 고객 분석이 모든 단계의 출발점)
PERSONAS = [
    {"name": "첫 창업 카페 준비생", "who": "20대 후반~30대 · 10~20평 · 예산 3~5천만 원",
     "pain": "인테리어 비용 감이 없고, 업체마다 견적 기준이 달라 비교가 안 된다",
     "usp": "3분 만에 예산표와 레이아웃 2안, 같은 조건으로 3곳 비교 견적",
     "message": "15평 카페, 인테리어 얼마 들까? 3분이면 예산표가 나와요",
     "channels": "인스타그램 릴스 · 네이버 '카페 창업 비용'"},
    {"name": "업종 전환·매장 이전 자영업자", "who": "40~50대 · 한식·분식 · 운영하며 준비",
     "pain": "가게 보느라 시간이 없고, 처음 보는 업체를 믿기 어렵다",
     "usp": "사업자 인증 업체에 기획안을 첨부해 한 번에 문의, 수락한 업체만 연락",
     "message": "가게 이전, 업체 3곳에 같은 기획안으로 한 번에 견적 받으세요",
     "channels": "네이버 '식당 인테리어 견적' · 지역 자영업자 커뮤니티"},
    {"name": "개인 브랜드 지향 창업자", "who": "30대 · 베이커리·주점 · 분위기가 곧 경쟁력",
     "pain": "원하는 분위기를 말로 설명하기 어렵고, 시안 받는 데 돈이 든다",
     "usp": "스타일별 인테리어 이미지와 소재·컬러 무드보드를 바로 확인",
     "message": "말로 설명하기 어려운 분위기, 무드보드로 먼저 보여 주세요",
     "channels": "유튜브 쇼츠 · 인스타그램 릴스"},
]


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def simulate(budget: int, channels: list[dict[str, Any]], conversion_share: float,
             funnel_rates: dict[str, float] | None = None) -> dict[str, Any]:
    """예산·채널 가정값으로 노출·클릭·퍼널·단계별 비용을 계산한다."""
    funnel_rates = funnel_rates or FUNNEL_RATES
    cpc_factor = 1 + CONVERSION_CPC_UPLIFT * conversion_share
    rows = []
    for ch in channels:
        cost = budget * ch["share"] / 100
        cpc = ch["cpc"] * cpc_factor
        clicks = _safe_div(cost, cpc)
        impressions = _safe_div(clicks, ch["ctr"] / 100)
        rows.append({**ch, "cost": round(cost), "cpc_eff": round(cpc), "clicks": round(clicks),
                     "impressions": round(impressions), "ecpm": round(_safe_div(cost, impressions) * 1000)})

    cost = sum(r["cost"] for r in rows)
    clicks = sum(r["clicks"] for r in rows)
    impressions = sum(r["impressions"] for r in rows)
    totals = {"cost": cost, "clicks": clicks, "impressions": impressions,
              "cpc": round(_safe_div(cost, clicks)), "ctr": round(_safe_div(clicks, impressions) * 100, 2),
              "ecpm": round(_safe_div(cost, impressions) * 1000)}

    # 방문(=클릭) → 계약. 전환 캠페인 비중만큼 기획 시작률이 올라간다.
    funnel = {"방문": float(clicks)}
    prev = float(clicks)
    for i, (stage, rate) in enumerate(funnel_rates.items()):
        if i == 0:
            rate = min(rate * (1 + CONVERSION_RATE_UPLIFT * conversion_share), 1.0)
        prev *= rate
        funnel[stage] = prev
    stages = [{"stage": s, "count": round(n), "cost_per": round(_safe_div(cost, n)) if n >= 1 else None}
              for s, n in funnel.items()]
    return {"rows": rows, "totals": totals, "funnel": stages, "share_total": sum(ch["share"] for ch in channels)}


def diagnose(impressions: float, clicks: float, cost: float, conversions: float,
             channel_type: str = "DA") -> dict[str, Any]:
    """실제 집행 결과로 CTR·CVR·CPM을 계산하고, 광고 유형 기준으로 어느 여정 단계가 막혔는지 진단한다."""
    b = BENCHMARKS.get(channel_type, BENCHMARKS["DA"])
    ctr = _safe_div(clicks, impressions) * 100
    cvr = _safe_div(conversions, clicks) * 100
    cpm = _safe_div(cost, impressions) * 1000
    findings = []
    if impressions and ctr < b["ctr"] * 0.7:
        findings.append(("인지", "CTR이 낮아요. 소재·후킹 문구를 바꾸거나 타깃을 다시 좁혀 보세요."))
    if clicks and cvr < b["cvr"] * 0.7:
        if ctr >= b["ctr"]:
            findings.append(("탐색·결정", "클릭은 되는데 문의로 안 이어져요. 광고 약속과 첫 화면이 맞는지, "
                                       "예시 버튼·문의 CTA가 잘 보이는지 점검하세요."))
        else:
            findings.append(("탐색·결정", "CVR도 낮아요. 소재를 바꾼 뒤 랜딩까지 함께 점검하세요."))
    if impressions and cpm > b["cpm"] * 1.3:
        findings.append(("인지", "CPM이 비싸요. 타깃이 너무 좁거나 경쟁이 몰린 시간대일 수 있어요. 타깃 확장·시간대 조정을 검토하세요."))
    if not findings:
        findings.append(("확장", "지표가 기준 안에 있어요. 성과 좋은 소재에 예산을 더 실어 보세요."))
    return {"ctr": round(ctr, 2), "cvr": round(cvr, 2), "cpm": round(cpm), "benchmark": b,
            "cpa": round(_safe_div(cost, conversions)) if conversions else None, "findings": findings}


def journey_counts(events: list[dict[str, Any]], inquiries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """앱 이벤트로 여정 5단계 숫자를 센다. 같은 기획안·문의 묶음은 한 번만 센다."""
    def count(name: str) -> int:
        return sum(e["event"] == name for e in events)

    def groups(status_ok) -> int:
        return len({i["group_id"] for i in inquiries if status_ok(i["status"])})

    counts = [
        count("landing_view"),                 # 인지: 방문
        count("ai_plan_completed"),            # 탐색: AI 기획 완료
        groups(lambda s: True),                # 결정: 견적 문의 (한 번에 보낸 묶음 기준)
        groups(lambda s: s != "신규"),         # 경험: 업체가 수락한 문의
        groups(lambda s: s == "계약"),         # 확인: 계약
    ]
    return [
        {**stage, "count": n, "rate": _safe_div(n, prev) if prev else None}
        for stage, n, prev in zip(JOURNEY, counts, [None, *counts])
    ]
