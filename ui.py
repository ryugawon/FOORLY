"""여러 화면이 함께 쓰는 Streamlit 조각과 세션 동작 (업체 카드·담기·견적 문의 열기·문의 카드)."""

import base64
from pathlib import Path
from typing import Any

import streamlit as st

import backend
import mock_ai
import visuals

ss = st.session_state
MAX = backend.MAX_REQUEST_VENDORS

# 페이지 경로 (st.switch_page · st.page_link에 쓴다)
PLANNER = "app_pages/founder.py"
INSPIRATION = "app_pages/inspiration.py"
PARTNERS = "app_pages/partners.py"
MY_PAGE = "app_pages/my_page.py"
VENDOR_CENTER = "app_pages/vendor_center.py"

_LIST_NAMES = {"cart": "견적 요청함", "favorites": "관심 업체", "saved_styles": "저장한 스타일"}


def md(text: str) -> str:
    """마크다운에서 '20대~30대'처럼 ~가 두 번 나오면 취소선이 되므로 \\~로 막는다."""
    return str(text).replace("~", "\\~")


def page_header(title: str, note: str, tagline: str | None = None) -> None:
    """로고 심볼 + 제목 (+ 한 줄 소개) + 회색 안내문."""
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.image(visuals.LOGO_MARK, width=48, alt="")
        with st.container(gap=None):
            st.title(title, anchor=False)
            if tagline:
                st.markdown(tagline)
    st.markdown(f":gray[{note}]")


def custom_cursor() -> None:
    image = base64.b64encode(Path(visuals.CURSOR_IMAGE).read_bytes()).decode("ascii")
    st.html(
        f'<style>html, body, body *, iframe {{ '
        f'cursor: url("data:image/png;base64,{image}") 47 50, auto !important; '
        f'}}</style>'
    )


def record_chat_turn(question: str, answer: str, channel: str) -> bool:
    """Persist a chat turn only after the user has opted in."""
    if not ss.get("chat_history_consent", False):
        return False
    try:
        backend.record_chat_turn(ss.chat_session_id, channel, question, answer)
    except RuntimeError as err:
        st.error(f"{err} 현재 대화는 화면에 남아 있지만 영구 저장되지 않았어요.", icon=":material/error:")
        return False
    return True


def badges(labels: list[str], color: str = "gray", icon: str | None = None) -> None:
    """배지를 한 줄로 늘어놓는다."""
    with st.container(horizontal=True, gap="small"):
        for label in labels:
            st.badge(label, icon=icon, color=color)


# ---------------------------------------------------------------------------
# 담기·저장 (견적 요청함, 관심 업체, 저장한 스타일)
# ---------------------------------------------------------------------------
def toggle(list_key: str, item: str, label: str | None = None) -> None:
    """목록에 넣거나 뺀다. 견적 요청함은 최대 3곳까지."""
    items, label, where = ss[list_key], label or item, _LIST_NAMES[list_key]
    count = f" · {len(items) + (-1 if item in items else 1)}/{MAX}" if list_key == "cart" else ""
    if item in items:
        items.remove(item)
        st.toast(f"{label}을(를) {where}에서 뺐어요{count}", icon=":material/remove_circle:")
    elif list_key == "cart" and len(items) >= MAX:
        st.toast(f"견적 요청함에는 최대 {MAX}곳까지 담을 수 있어요.", icon=":material/info:")
    else:
        items.append(item)
        st.toast(f"{label}을(를) {where}에 담았어요{count}", icon=":material/check_circle:")


def cart_button(vendor_id: str, key: str, name: str | None = None, **kwargs) -> None:
    """견적 담기 버튼. name을 주면 '업체명 담기'로 짧게 쓴다 (푸리 대화용)."""
    in_cart = vendor_id in ss.cart
    st.button(
        f"{name.split()[0]} {'담김' if in_cart else '담기'}" if name else "담김" if in_cart else "견적 담기",
        icon=":material/check:" if in_cart else ":material/add_shopping_cart:",
        type="primary" if in_cart else "secondary",
        disabled=len(ss.cart) >= MAX and not in_cart,
        help=f"견적 요청함에는 최대 {MAX}곳까지 담을 수 있어요.",
        on_click=toggle, args=("cart", vendor_id, backend.get_vendor(vendor_id)["name"]), key=key, **kwargs,
    )


def favorite_button(vendor_id: str, key: str) -> None:
    saved = vendor_id in ss.favorites
    st.button("", icon=":material/favorite:" if saved else ":material/heart_plus:", key=key,
              help="관심 업체에서 빼기" if saved else "관심 업체로 저장",
              on_click=toggle, args=("favorites", vendor_id, backend.get_vendor(vendor_id)["name"]))


def open_quote(note: str = "") -> None:
    """견적 문의 창을 연다(실제 창은 AI 공간 기획 화면이 띄운다). 요청 사항이 있으면 요약해 문의 내용에 채운다.

    견적 요청함이 비어 있으면 지금 분야의 맞춤 업체 상위 3곳을 담는다. 보내기는 고객이 동의 후 직접 누른다.
    """
    ss.auto_picked = not ss.cart
    ss.cart = backend.auto_cart(ss.plan, ss.cart, ss.vendor_category)
    ss.q_message = mock_ai.summarize_request(ss.plan, ss.layout_index, note)
    ss.show_quote = True


# ---------------------------------------------------------------------------
# 업체
# ---------------------------------------------------------------------------
@st.dialog("업체 상세", width="large")
def vendor_dialog(vendor_id: str) -> None:
    v = backend.get_vendor(vendor_id)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader(v["name"], anchor=False)
        if v["verified"]:
            st.badge("사업자 인증", icon=":material/verified:", color="green")
    st.markdown(f":gray[{v['category']} · {v['region']} · 평점 {v['rating']} (리뷰 {v['reviews']}건) · {v['response']}]")
    st.markdown(f"{md(v['intro'])}  \n최소 진행 예산 **{mock_ai.format_manwon(v['min_budget'])}**")
    st.markdown("**포트폴리오**")
    with st.grid(len(v["portfolio"]), gap="small"):
        for item in v["portfolio"]:
            with st.container(border=True, height="stretch"):
                st.image(visuals.portfolio_image(item, v["category"]), width="stretch",
                         alt=f"{item['title']} 포트폴리오 일러스트")
                st.markdown(f"**{item['title']}**")
                badges([item["type"], f"{item['size']}평", *([item["style"]] if item["style"] != "-" else []),
                        mock_ai.format_manwon(item["cost"])])
                st.markdown(md(item["note"]))
    st.markdown(":gray[업체·포트폴리오는 데모용 가상 데이터이고, 이미지는 일러스트예요.]")
    cart_button(vendor_id, "dlg_cart", width="stretch")


def vendor_card(v: dict[str, Any], key: str, rank: int | None = None, image: bool = True) -> None:
    """업체 카드: 포트폴리오 미리보기 + 평점 + 추천 이유(있으면) + 상세·담기·관심 버튼."""
    vid = v["id"]
    with st.container(border=True, height="stretch"):
        if image:
            st.image(visuals.portfolio_image(v["portfolio"][0], v["category"]), width="stretch",
                     alt=f"{v['name']} 대표 포트폴리오: {v['portfolio'][0]['title']}")
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.markdown(f"**{f'{rank}. ' if rank else ''}{v['name']}**")
            if v["verified"]:
                st.badge("인증", icon=":material/verified:", color="green")
        st.markdown(f":gray[{v['category']} · {v['region']} · :material/star: {v['rating']} (리뷰 {v['reviews']}건)]")
        st.markdown(md(v["intro"]))
        for reason in v.get("reasons", [])[:3]:
            st.markdown(f":green[:material/check:] {reason}")
        st.space("stretch")
        with st.container(horizontal=True, gap="small"):
            if st.button("상세 보기", icon=":material/photo_library:", key=f"{key}_detail"):
                backend.log_event(ss.events, "vendor_detail_viewed", plan_id=ss.plan_id, vendor_id=vid)
                vendor_dialog(vid)
            cart_button(vid, f"{key}_cart")
            favorite_button(vid, f"{key}_fav")


# ---------------------------------------------------------------------------
# 견적 문의
# ---------------------------------------------------------------------------
def inquiry_card(inquiry: dict[str, Any], fresh: bool = False) -> None:
    """보낸 견적 문의 한 건: 업체, 진행 상태(신규→응답→상담→계약), 연락처 전달 여부. fresh면 '방금 보낸 문의' 표시."""
    current = backend.INQUIRY_STATUSES.index(inquiry["status"])
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            if fresh:
                st.badge("방금 보낸 문의", icon=":material/fiber_new:", color="green")
            st.markdown(f"**{inquiry['vendor_name']}** · {inquiry['vendor_category']}")
            for i, status in enumerate(backend.INQUIRY_STATUSES):
                if i == current:
                    st.badge(f"{status} (현재)", icon=":material/radio_button_checked:", color="primary")
                else:
                    st.badge(status, icon=":material/check:" if i < current else None,
                             color="green" if i < current else "gray")
        note = "업체가 수락해 연락처가 전달되었어요." if inquiry["contact_shared"] else "업체가 수락하면 연락처가 전달돼요."
        st.markdown(f":gray[{inquiry['created_at']} · {inquiry['plan']['layout']} 기획안 첨부] · {note}")


def demo_notice() -> None:
    """페이지 맨 아래 공통 안내: 무엇이 데모인지 밝힌다."""
    st.divider()
    st.markdown(":gray[FOORLY 데모 · 대화는 OPENAI_API_KEY가 있으면 GPT, 없으면 규칙 기반으로 답해요. 기획안 계산은 규칙 기반이에요. "
                "업체·포트폴리오는 가상 데이터, 이미지는 일러스트, 금액은 참고용 추정치예요.]")


# ---------------------------------------------------------------------------
# 브랜드 인트로: 첫 접속에만 FOORLY 로고를 화면 가운데 보여 주고 부드럽게 사라진 뒤 화면이 올라온다
# ---------------------------------------------------------------------------
_INTRO_MARK = (  # 로고 심볼 (assets/foorly_logo_light.svg와 같은 도형)
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 86 100"><g stroke-linejoin="round">'
    '<polygon points="8,95 8,30 58,5 70,12 22,37 22,88" fill="#F3EEE4" stroke="#F3EEE4" stroke-width="3"/>'
    '<polygon points="30,66 30,49 60,34 66,39 38,53 38,62" fill="#F3EEE4" stroke="#F3EEE4" stroke-width="3"/>'
    '<polygon points="60,34 80,45 80,95 66,87 66,39" fill="#C9B79C" stroke="#C9B79C" stroke-width="3"/></g></svg>'
)
_INTRO_CSS = """<style>
.foorly-intro{position:fixed;inset:0;z-index:1000000;display:flex;align-items:center;justify-content:center;
  gap:clamp(.8rem,2.5vw,1.8rem);background:#26392F;animation:foorly-out 1.6s cubic-bezier(.4,0,.2,1) 1s forwards}
.foorly-intro img{width:clamp(56px,11vw,128px);height:auto}
.foorly-intro span{font-family:Montserrat,'Noto Sans KR',sans-serif;font-weight:800;color:#F3EEE4;
  font-size:clamp(3.2rem,13vw,9.5rem);letter-spacing:.04em;line-height:1}
.foorly-intro>*{animation:foorly-in .7s ease-out both}
/* 인트로가 사라질 때 메뉴·사이드바·본문이 살짝 올라오며 나타난다 (인트로가 든 블록은 제외) */
header[data-testid="stHeader"],[data-testid="stSidebar"],
[data-testid="stVerticalBlock"]:has(.foorly-intro)>*:not(:has(.foorly-intro)){animation:foorly-rise .9s ease-out 1.9s both}
@keyframes foorly-in{from{opacity:0}to{opacity:1}}
@keyframes foorly-out{to{opacity:0;visibility:hidden}}
@keyframes foorly-rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){.foorly-intro{display:none}
  header[data-testid="stHeader"],[data-testid="stSidebar"],[data-testid="stVerticalBlock"]>*{animation:none!important}}
</style>"""


def brand_intro() -> None:
    """세션당 한 번만 인트로를 띄운다 (페이지를 옮겨 다녀도 반복하지 않는다). 자바스크립트 없이 CSS 애니메이션만 쓴다."""
    if ss.get("intro_done"):
        return
    ss.intro_done = True
    mark = "data:image/svg+xml;base64," + base64.b64encode(_INTRO_MARK.encode()).decode()  # st.html은 인라인 svg를 지워서 이미지로 넣는다
    st.html(f'{_INTRO_CSS}<div class="foorly-intro" role="img" aria-label="FOORLY">'
            f'<img src="{mark}" alt=""><span>FOORLY</span></div>')
