"""입점 업체 센터: 기획안이 첨부된 견적 문의를 받고, 노출→문의 성과를 확인한다."""

import streamlit as st

import backend
import ui
import visuals

ss = st.session_state
# 상태별 (배지 색, 다음 단계 버튼 문구, 버튼 아이콘)
STATUS_UI = {
    "신규": ("orange", "수락하고 연락처 보기", ":material/lock_open:"),
    "응답": ("blue", "상담 시작", ":material/forum:"),
    "상담": ("violet", "계약 완료", ":material/handshake:"),
    "계약": ("green", None, None),
}
FUNNEL_COLORS = [(visuals.GREEN, "#FFFFFF"), ("#5E7A6A", "#FFFFFF"), ("#C9B79C", "#1F2A24"), (visuals.BROWN, "#1F2A24")]


def advance(inquiry_id: str) -> None:
    backend.advance_inquiry(next(i for i in ss.inquiries if i["id"] == inquiry_id))


def account_label(vendor_id: str) -> str:
    vendor = backend.get_vendor(vendor_id)
    new = sum(i["vendor_id"] == vendor_id and i["status"] == "신규" for i in ss.inquiries)
    return f"{vendor['name']} ({vendor['category']})" + (f" · 신규 문의 {new}건" if new else "")


def pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


ui.page_header("업체 센터", "입점 업체 화면(데모)이에요. 창업자 화면에서 보낸 견적 문의가 여기로 들어옵니다.")

# 문의가 들어온 업체를 목록 맨 앞에 둔다.
with_inquiries = list(dict.fromkeys(i["vendor_id"] for i in reversed(ss.inquiries)))
vendor_ids = with_inquiries + [v["id"] for v in backend.VENDORS if v["id"] not in with_inquiries]
vendor_id = st.selectbox("업체 계정", vendor_ids, format_func=account_label, key="vc_vendor")

# 성과 퍼널 --------------------------------------------------------------------
st.header("성과 대시보드", divider="gray", anchor=False)
funnel = backend.vendor_funnel(ss.events, ss.inquiries, vendor_id)
with st.grid(4):
    prev = None
    for label, value in funnel.items():
        st.metric(label, f"{value:,}", border=True, help=f"이전 단계 대비 {value / prev:.0%}" if prev else None)
        prev = value
if not any(funnel.values()):
    st.info("아직 성과 기록이 없어요. 'AI 공간 기획' 화면에서 기획안을 만들면 이 업체가 노출되면서 퍼널이 채워져요.",
            icon=":material/query_stats:")
else:
    st.echarts_chart(
        {
            "tooltip": {"trigger": "item", "formatter": "{b}: {c}"},
            "series": [{
                "type": "funnel", "sort": "none", "minSize": "20%",
                "label": {"show": True, "position": "inside", "formatter": "{b} {c}"},
                "data": [
                    {"name": k, "value": v, "itemStyle": {"color": fill},
                     "label": {"color": text, "textBorderWidth": 0, "fontWeight": "bold"}}
                    for (k, v), (fill, text) in zip(funnel.items(), FUNNEL_COLORS)
                ],
            }],
        },
        height=240,
        alt=f"{backend.get_vendor(vendor_id)['name']} 퍼널: " + ", ".join(f"{k} {v}" for k, v in funnel.items()),
    )
st.markdown(":gray[노출: 창업자 화면에 업체 카드가 보인 횟수 · 상세 조회: '상세 보기'를 연 횟수]")

# 견적 문의 --------------------------------------------------------------------
st.header("견적 문의", divider="gray", anchor=False)
mine = [i for i in reversed(ss.inquiries) if i["vendor_id"] == vendor_id]
if not mine:
    st.info("아직 들어온 문의가 없어요. 'AI 공간 기획' 화면에서 이 업체를 견적 요청함에 담아 문의를 보내 보세요.",
            icon=":material/inbox:")
for inquiry in mine:
    cls = inquiry["classification"]
    color, next_label, next_icon = STATUS_UI[inquiry["status"]]
    name, contact = backend.vendor_view(inquiry)
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{name}** 님의 문의 · {inquiry['created_at']}")
            st.badge(inquiry["status"], icon=":material/flag:", color=color)
            st.badge(f"분류: {cls['category']}", icon=":material/label:", color="gray")
            if cls["needs_human"]:
                st.badge("담당자 확인", icon=":material/support_agent:", color="orange")
        st.markdown(":material/attach_file: **첨부 기획안**")
        ui.badges(backend.attachment_labels(inquiry["plan"]))
        st.markdown(inquiry["message"])
        with st.container(horizontal=True, vertical_alignment="center"):
            if inquiry["contact_shared"]:
                st.markdown(f":material/call: **연락처** {contact}")
            else:
                st.markdown(f":material/lock: **연락처** {contact} · 문의를 수락하면 공개됩니다.")
            if next_label:
                st.button(next_label, icon=next_icon, type="primary", on_click=advance, args=(inquiry["id"],),
                          key=f"adv_{inquiry['id']}")

# 플랫폼 KPI -------------------------------------------------------------------
st.header("플랫폼 핵심 KPI (운영자 보기)", divider="gray", anchor=False)
kpi = backend.platform_kpis(ss.events)
with st.grid(3):
    st.metric("AI 기획 완료율", pct(kpi["plan_completion_rate"]), border=True,
              help=f"ai_plan_completed {kpi['ai_plan_completed']} ÷ ai_plan_started {kpi['ai_plan_started']}")
    st.metric("업체 상세 조회율", pct(kpi["detail_view_rate"]), border=True, help="상세 조회한 기획 ÷ 완료된 기획")
    st.metric("견적 문의 전환율", pct(kpi["inquiry_conversion_rate"]), border=True, help="문의 제출한 기획 ÷ 상세 조회한 기획")
st.markdown(":gray[이 데모는 현재 브라우저 세션의 기록만 집계해요. KPI 정의는 기획서 15쪽을 따릅니다.]")
