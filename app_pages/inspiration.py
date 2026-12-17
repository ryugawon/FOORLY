"""인테리어 영감: 스타일 갤러리 + 분위기·예산 필터 + 저장 / 이 스타일로 기획."""

import streamlit as st

import mock_ai
import ui
import visuals

ss = st.session_state
MOODS = sorted({m for info in mock_ai.STYLES_INFO.values() for m in info["mood"]})
PRICE_TIERS = {"전체": (0, 10_000), "합리적 (평당 170만 원 이하)": (0, 170), "프리미엄 (평당 170만 원 초과)": (171, 10_000)}


def plan_with_style(style: str) -> None:
    """스타일을 매장 조건에 넣고 AI 공간 기획으로 간다. 다른 조건이 다 있으면 거기서 바로 새 기획안을 만든다."""
    ss.style, ss.replan = style, True


ui.page_header("인테리어 영감", "스타일마다 색 · 소재 · 조명과 평당 참고 단가를 정리했어요. 마음에 들면 저장하거나 바로 기획해 보세요.")

with st.container(horizontal=True, gap="medium", vertical_alignment="bottom"):
    moods = st.pills("분위기", MOODS, selection_mode="multi", key="insp_mood")
    tier = st.segmented_control("예산대", list(PRICE_TIERS), default="전체", key="insp_tier", required=True)
    saved_only = st.toggle("저장한 스타일만", key="insp_saved")

low, high = PRICE_TIERS[tier]
styles = [
    name for name, info in mock_ai.STYLES_INFO.items()
    if low <= info["per_pyeong"] <= high
    and (not moods or set(moods) & set(info["mood"]))
    and (not saved_only or name in ss.saved_styles)
]
st.markdown(f"**{len(styles)}개** 스타일" + (f" · 저장 {len(ss.saved_styles)}개" if ss.saved_styles else ""))

if not styles:
    st.info("조건에 맞는 스타일이 없어요. 필터를 하나 풀어 보세요.", icon=":material/filter_alt_off:")

with st.grid(4, gap="medium"):
    for style in styles:
        info = mock_ai.STYLES_INFO[style]
        saved = style in ss.saved_styles
        with st.container(border=True, height="stretch"):
            st.image(visuals.style_image(style), width="stretch", alt=f"{style} 스타일 카페 참고 사진")
            with st.container(horizontal=True, vertical_alignment="center"):
                st.subheader(style, anchor=False)
            st.markdown(f":gray[평당 약 {info['per_pyeong']}만 원]")
            ui.badges(info["mood"], color="primary")
            st.markdown(ui.md(info["concept"]))
            with st.expander("색 · 소재 · 조명"):
                st.markdown(f"**컬러** {' · '.join(info['colors'])}  \n**소재** {' · '.join(info['materials'])}  \n"
                            f"**조명** {ui.md(info['lighting'])}")
            st.space("stretch")
            with st.container(horizontal=True, gap="small"):
                if st.button("이 스타일로 기획", type="primary", icon=":material/auto_awesome:", key=f"plan_{style}",
                             on_click=plan_with_style, args=(style,)):
                    st.switch_page(ui.PLANNER)
                st.button("저장됨" if saved else "저장", key=f"save_{style}",
                          icon=":material/bookmark_added:" if saved else ":material/bookmark_add:",
                          on_click=ui.toggle, args=("saved_styles", style))
            if st.button("이 분위기 업체 지도로 찾기", icon=":material/map:", key=f"map_{style}", type="tertiary"):
                ss.map_style, ss.partner_view = style, "실제 업체 찾기 · Google 지도"
                ss.map_keyword = f"{style} 인테리어"
                st.switch_page(ui.PARTNERS)

st.markdown(":gray[사진은 스타일 참고용이에요. 평당 단가는 인테리어 공사만의 업계 참고값이에요. 실제 견적은 현장 상태와 자재에 따라 달라져요.]")
ui.demo_notice()
