"""마이페이지: 저장한 기획안 · 저장한 스타일 · 관심 업체 · 보낸 견적 문의 (이번 접속 동안 보관)."""

import streamlit as st

import backend
import mock_ai
import ui
import visuals

ss = st.session_state


def open_plan(saved: dict) -> None:
    """저장한 기획안을 지금 기획안으로 다시 연다. 사이드바 조건도 그 기획안 값으로 맞춘다."""
    ss.plan, ss.plan_id, ss.layout_index = saved["plan"], saved["plan_id"], saved["layout_index"]
    for field in mock_ai.CONDITION_FIELDS:
        ss[field] = saved["plan"]["input"][field]


def remove_plan(plan_id: str) -> None:
    ss.saved_plans = [p for p in ss.saved_plans if p["plan_id"] != plan_id]
    st.toast("저장한 기획안을 지웠어요.", icon=":material/delete:")


ui.page_header("마이페이지", "회원가입 없는 데모라 이번 접속(세션) 동안만 보관돼요. 기획안은 .md 파일로 내려받아 두세요.")

TAB_LABELS = [
    f":material/bookmark: 저장한 기획안 ({len(ss.saved_plans)})",
    f":material/palette: 저장한 스타일 ({len(ss.saved_styles)})",
    f":material/favorite: 관심 업체 ({len(ss.favorites)})",
    f":material/mail: 견적 문의 ({len(ss.inquiries)})",
]
# 접수 완료 창의 '마이페이지로 가기'로 왔으면 '견적 문의' 탭을 바로 연다 (한 번만)
open_inquiries = ss.pop("my_page_tab", None) == "inquiries"
just_sent = ss.pop("just_sent", None)
plans_tab, styles_tab, vendors_tab, inquiries_tab = st.tabs(TAB_LABELS, default=TAB_LABELS[3] if open_inquiries else None)

with plans_tab:
    if not ss.saved_plans:
        st.info("저장한 기획안이 없어요. AI 공간 기획 결과 아래 '마이페이지에 저장'을 눌러 보세요.", icon=":material/bookmark_add:")
        if st.button("기획 시작하기", type="primary", icon=":material/arrow_forward:", key="my_start"):
            st.switch_page(ui.PLANNER)
    with st.grid(2, gap="medium"):
        for saved in reversed(ss.saved_plans):
            plan = saved["plan"]
            inp, layout, budget = plan["input"], plan["layouts"][saved["layout_index"]], plan["budget"]
            with st.container(border=True, height="stretch"):
                st.image(visuals.floor_plan_svg(layout), width="stretch",
                         alt=f"{layout['name']} 평면도: " + ", ".join(f"{z['zone']} {z['pyeong']}평" for z in layout["zones"]))
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**{inp['business_type']} {inp['size_pyeong']}평 · {inp['style']}**")
                    if saved["plan_id"] == ss.plan_id:
                        st.badge("지금 보는 기획안", color="primary")
                ui.badges([layout["name"], f"약 {layout['seats']}석", f"예산 {mock_ai.format_manwon(inp['budget_manwon'])}",
                           f"예상 {mock_ai.format_manwon(budget['estimated_total'])} · {budget['status']}"])
                st.markdown(f":gray[{saved['saved_at']} 저장]")
                with st.container(horizontal=True, gap="small"):
                    if st.button("열기", type="primary", icon=":material/open_in_new:", key=f"open_{saved['plan_id']}",
                                 on_click=open_plan, args=(saved,)):
                        st.switch_page(ui.PLANNER)
                    st.download_button("내려받기 (.md)", data=mock_ai.plan_to_markdown(plan, saved["layout_index"]),
                                       file_name=f"foorly_plan_{inp['business_type']}_{inp['size_pyeong']}평.md",
                                       mime="text/markdown", icon=":material/download:", key=f"dl_{saved['plan_id']}")
                    st.button("지우기", icon=":material/delete:", key=f"rm_{saved['plan_id']}",
                              on_click=remove_plan, args=(saved["plan_id"],))

with styles_tab:
    if not ss.saved_styles:
        st.info("저장한 스타일이 없어요. 인테리어 영감에서 마음에 드는 스타일을 저장해 보세요.", icon=":material/palette:")
        st.page_link(ui.INSPIRATION, label="인테리어 영감 보러 가기", icon=":material/arrow_forward:")
    with st.grid(3, gap="medium"):
        for style in ss.saved_styles:
            info = mock_ai.STYLES_INFO[style]
            with st.container(border=True, height="stretch"):
                st.image(visuals.style_image(style), width="stretch", alt=f"{style} 스타일 카페 참고 사진")
                st.markdown(f"**{style}** · :gray[평당 약 {info['per_pyeong']}만 원]")
                st.markdown(info["concept"])
                st.button("저장 취소", icon=":material/bookmark_remove:", key=f"unsave_{style}",
                          on_click=ui.toggle, args=("saved_styles", style))

with vendors_tab:
    if not ss.favorites:
        st.info("관심 업체가 없어요. 업체 카드의 하트를 눌러 저장해 보세요.", icon=":material/favorite:")
        st.page_link(ui.PARTNERS, label="업체 찾기로 가기", icon=":material/arrow_forward:")
    with st.grid(3, gap="medium"):
        for vid in ss.favorites:
            ui.vendor_card(backend.get_vendor(vid), f"my_{vid}")

with inquiries_tab:
    if not ss.inquiries:
        st.info("보낸 견적 문의가 없어요. 기획안을 만들고 업체를 담은 뒤 문의해 보세요.", icon=":material/mail:")
    # 최신순: 방금 보낸 문의가 맨 위에 온다
    for inquiry in sorted(reversed(ss.inquiries), key=lambda i: i["group_id"] != just_sent):
        ui.inquiry_card(inquiry, fresh=bool(just_sent) and inquiry["group_id"] == just_sent)
    if ss.inquiries:
        st.markdown(":gray[데모에서는 '업체 센터' 화면에서 업체 입장으로 문의를 수락해 볼 수 있어요. 진행 상황은 이 화면에서 확인하세요.]")
ui.demo_notice()
