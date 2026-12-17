"""FOORLY: AI 기반 외식업 공간 기획 및 업체 연결 플랫폼 (데모). 실행: streamlit run app.py"""

import uuid

import streamlit as st

import backend
import mock_ai
import ui
import visuals

st.set_page_config(page_icon=visuals.LOGO_MARK, layout="wide")
st.logo(visuals.LOGO_LIGHT, icon_image=visuals.LOGO_MARK, size="large")
ui.custom_cursor()

# 여러 화면이 함께 쓰는 세션 상태. 매장 조건(CONDITION_FIELDS)은 고객이 말하기 전까지 비워 둔다.
defaults = {
    "plan": None, "plan_id": None, "layout_index": 0,
    "messages": [], "foori_messages": [], "pending_intent": None, "expecting": None,  # 대화 기록, 조건을 묻는 중인 요청, 다음 질문
    "chat_history_consent": False, "chat_history_delete_confirm": False,
    "chat_admin_authenticated": False,
    "inquiries": [], "events": [], "impressions": set(), "cart": [], "favorites": [],
    "saved_plans": [], "saved_styles": [],  # 마이페이지 (회원가입이 없어 세션 동안만 보관)
    "vendor_category": "인테리어",
    **dict.fromkeys(mock_ai.CONDITION_FIELDS),
}
for key, value in defaults.items():
    st.session_state.setdefault(key, value)
if "chat_session_id" not in st.session_state:
    st.session_state.chat_session_id = uuid.uuid4().hex
if "landed" not in st.session_state:  # 고객 여정 '인지' 단계: 세션당 방문 1회
    st.session_state.landed = True
    backend.log_event(st.session_state.events, "landing_view")

ui.brand_intro()  # 첫 접속에만 로고 인트로


def delete_current_chat_records() -> None:
    ss = st.session_state
    try:
        deleted = backend.delete_chat_records(ss.chat_session_id)
    except RuntimeError as err:
        ss.chat_history_delete_error = str(err)
    else:
        ss.chat_history_delete_notice = f"이 세션의 상담 기록 {deleted}건을 삭제했어요."
    ss.chat_history_delete_confirm = False


with st.sidebar:
    st.markdown("#### 상담 대화 기록")
    st.checkbox("질문·답변 저장에 동의합니다", key="chat_history_consent")
    st.caption(
        "동의한 대화만 서버에 저장되며, 전화번호는 끝 4자리만 남기고 가립니다. 운영자 비밀번호 설정 후 운영 페이지에서 조회할 수 있으며, "
        "저장 내용은 90일 후 자동 삭제됩니다. 동의를 끄면 이후 대화는 저장되지 않습니다."
    )
    with st.expander("이 세션의 기록 삭제"):
        st.checkbox("이 세션의 저장 기록을 삭제합니다", key="chat_history_delete_confirm")
        st.button(
            "기록 삭제",
            key="delete_own_chat_records",
            disabled=not st.session_state.chat_history_delete_confirm,
            on_click=delete_current_chat_records,
        )
    if message := st.session_state.pop("chat_history_delete_error", None):
        st.error(message)
    if message := st.session_state.pop("chat_history_delete_notice", None):
        st.success(message)

# 고객 화면 4개를 앞에 두고, 업체·운영자 화면은 '운영' 메뉴로 묶는다
st.navigation(
    {
        "": [
            st.Page("app_pages/founder.py", title="AI 공간 기획", icon=":material/design_services:", default=True,
                    help="매장 조건을 말하거나 고르면 레이아웃·예산·인테리어 방향을 정리하고 맞춤 업체를 추천합니다."),
            st.Page("app_pages/inspiration.py", title="인테리어 영감", icon=":material/palette:",
                    help="스타일 7종의 색·소재·조명과 평당 참고 단가를 봅니다."),
            st.Page("app_pages/partners.py", title="업체 찾기", icon=":material/storefront:",
                    help="분야·지역·인증으로 업체를 걸러 포트폴리오를 비교하고 견적 요청함에 담습니다."),
            st.Page("app_pages/ai_recommend.py", title="AI 업체 추천", icon=":material/travel_explore:",
                    help="만들고 싶은 공간을 말하면 Google의 실제 업체 4곳을 비교·추천하고 지도에 보여 줍니다."),
            st.Page("app_pages/my_page.py", title="마이페이지", icon=":material/person:",
                    help="저장한 기획안·스타일, 관심 업체, 보낸 견적 문의를 봅니다."),
        ],
        "운영": [
            st.Page("app_pages/vendor_center.py", title="업체 센터", icon=":material/store:",
                    help="입점 업체 화면. 기획안이 첨부된 견적 문의를 받고, 수락 후 연락처를 확인하며 성과를 봅니다."),
            st.Page("app_pages/growth.py", title="성장 전략", icon=":material/trending_up:",
                    help="마케터·PM 화면. 고객 여정 KPI, 광고 미디어믹스 시뮬레이터, 지표 진단, 타깃별 메시지를 봅니다."),
        ],
    },
    position="top",
).run()
