"""AI 공간 기획 화면 (조건 입력 + 기획 결과).

- 사이드바: 매장 조건 · 업체 분야 · 견적 요청함
- AI 응답 영역: st.container(height=350) 안에 대화 기록(chat_message)
- 결과 영역: 예산 차트 + 레이아웃 2안 · 인테리어 방향 · 맞춤 업체 · 내 견적 문의 (위 바로가기 메뉴로 이동)
- 입력창: st.chat_input (화면 맨 아래)
"""

import time
import uuid
from datetime import datetime

import pandas as pd
import streamlit as st

import backend
import google_places
import llm
import mock_ai
import ui
import visuals

ss = st.session_state
MAX = backend.MAX_REQUEST_VENDORS
AVATARS = {"assistant": visuals.LOGO_MARK, "user": ":material/person:"}
LIMITS = {"size_pyeong": (3, 300, 1), "budget_manwon": (100, 100000, 100)}  # (최소, 최대, 단위)
GREETING = (
    "안녕하세요, FOORLY AI 공간 기획이에요.\n\n**업종 · 면적 · 예산 · 분위기**를 알려 주시면 "
    "공간 기획안과 맞는 업체를 찾아 드려요. 아래 예시 버튼을 눌러도 됩니다."
)
FOORI_GREETING = (
    "안녕하세요, 저는 **푸리** 예요. 업체 담기와 견적 문의를 말로 시켜 보세요.\n\n"
    "예: '업체 추천해줘', '상위 3곳 담아줘', '2번 빼줘', '견적 문의해줘'"
)
FIELD_NAMES = {"business_type": "업종", "size_pyeong": "면적", "budget_manwon": "예산", "style": "스타일"}
# 결과 영역 바로가기: (메뉴 이름, 제목 앵커). 기획안이 생기면 위에 고정된 메뉴로 보여 준다
SECTIONS = [("대화", "chat"), ("예산", "budget"), ("레이아웃", "layout"), ("인테리어", "interior"),
            ("맞춤 업체", "vendors"), ("내 문의", "inquiries"), ("요청 사항", "request")]
STEPS = ["조건 입력", "기획안 확인", "업체 담기", "견적 문의"]
FOORI_QUICK = {"추천": "업체 추천해줘", "3곳 담기": "상위 3곳 담아줘", "요청함": "요청함 보여줘", "문의하기": "견적 문의해줘"}
EXAMPLES = {
    "15평 카페 기획": "15평 규모의 카페를 창업하고 싶어요. 예산은 3,000만 원이고 미니멀한 분위기를 원해요.",
    "작은 매장 주방 구성": "작은 매장에서 효율적으로 주방을 구성하고 싶어요.",
    "카페 인테리어 업체 찾기": "카페에 어울리는 인테리어 업체를 찾고 있어요.",
}


# ---------------------------------------------------------------------------
# 콜백
# ---------------------------------------------------------------------------
def conditions() -> dict:
    return {f: ss[f] for f in mock_ai.CONDITION_FIELDS}


def say(content: str, tag: str | None = None, role: str = "assistant") -> None:
    # 새 AI 답변은 한 번만 타자 치듯 보여 준다 (stream 표시는 보여 준 뒤 지운다)
    ss.messages.append({"role": role, "content": content, "tag": tag, "stream": role == "assistant"})


def typing(text: str):
    """답변을 어절 단위로 조금씩 내보낸다."""
    for word in text.split(" "):
        yield word + " "
        time.sleep(0.02)


def set_plan(plan: dict) -> None:
    """새 기획안을 저장하고 KPI 이벤트를 남긴다."""
    ss.plan, ss.plan_id, ss.layout_index, ss.cart = plan, uuid.uuid4().hex[:8], 0, []
    backend.log_event(ss.events, "ai_plan_started")
    backend.log_event(ss.events, "ai_plan_completed", plan_id=ss.plan_id)
    st.toast("기획안이 준비됐어요. 아래로 내려 예산과 레이아웃을 확인해 보세요.", icon=":material/auto_awesome:")


def process_message(message: str) -> None:
    say(message, role="user")
    result = backend.chat_turn(message, conditions(), ss.plan, ss.pending_intent, ss.expecting)
    for field, value in result["conditions"].items():
        if value is not None and field in LIMITS:
            low, high, _ = LIMITS[field]
            value = min(max(int(value), low), high)
        ss[field] = value
    if result["plan_is_new"]:
        set_plan(result["plan"])
    if result["vendor_category"]:
        ss.vendor_category = result["vendor_category"]
    ss.pending_intent, ss.expecting = result["pending_intent"], result["expecting"]
    say(result["reply"], result["tag"])
    ui.record_chat_turn(message, result["reply"], "planner")


def plan_from_sidebar() -> None:
    set_plan(backend.make_plan(conditions()))
    ss.pending_intent = ss.expecting = None
    say(f"사이드바 조건으로 기획안을 만들었어요. {ss.plan['summary']}", "공간 기획")


def reset_chat() -> None:
    ss.messages, ss.pending_intent, ss.expecting = [], None, None


def save_plan() -> None:
    """지금 기획안을 마이페이지에 저장한다. 이미 저장했으면 선택한 레이아웃만 갱신한다."""
    for saved in ss.saved_plans:
        if saved["plan_id"] == ss.plan_id:
            saved["layout_index"] = ss.layout_index
            break
    else:
        ss.saved_plans.append({"plan_id": ss.plan_id, "plan": ss.plan, "layout_index": ss.layout_index,
                               "saved_at": datetime.now().strftime("%m/%d %H:%M")})
    st.toast("마이페이지에 저장했어요.", icon=":material/bookmark_added:")


def open_quote_from_note() -> None:
    note = ss.quote_note.strip()
    if note:
        ui.open_quote(note)
        say(f"요청 사항을 요약해 견적 문의 창을 열었어요.\n\n{ss.q_message}", "견적 문의")
        ui.record_chat_turn(note, ss.q_message, "quote_note")


def foori(message: str) -> None:
    """푸리에게 말하기. 담기·빼기 결과를 견적 요청함에 반영하고, 필요하면 문의 창을 연다."""
    ss.foori_messages.append({"role": "user", "content": message})
    result = backend.foori_turn(message, ss.plan, ss.cart, ss.vendor_category)
    ss.cart = result["cart"]
    ss.foori_messages.append(
        {"role": "assistant", "content": result["reply"], "tag": result["tag"], "vendors": result["vendors"],
         "places": result["places"], "map_query": result["map_query"]}
    )
    ui.record_chat_turn(message, result["reply"], "foori")
    if result["open_quote"]:
        ui.open_quote()


def progress_steps() -> None:
    """지금 어느 단계인지와 다음에 할 일을 한 줄로 보여 준다 (다음 할 일 버튼 포함)."""
    missing = backend.missing_fields(conditions())
    done = [not missing or ss.plan is not None, ss.plan is not None, bool(ss.cart) or bool(ss.inquiries),
            bool(ss.inquiries)]
    current = done.index(False) if False in done else len(STEPS)
    with st.container(horizontal=True, gap="small", vertical_alignment="center", key="steps"):
        for i, label in enumerate(STEPS):
            if i < current:
                st.badge(label, icon=":material/check_circle:", color="green")
            elif i == current:
                st.badge(label, icon=":material/radio_button_checked:", color="primary")
            else:
                st.badge(label, color="gray")
        if current == 0:
            names = ", ".join(FIELD_NAMES[f] for f in missing)
            st.markdown(f":material/arrow_forward: :primary[**{names}**]을(를) 채팅이나 사이드바로 알려 주세요")
        elif current == 1:
            st.button("기획안 만들기", type="primary", icon=":material/auto_awesome:", on_click=plan_from_sidebar,
                      key="step_plan")
        elif current == 2:
            st.button("맞춤 업체 상위 3곳 담기", type="primary", icon=":material/add_shopping_cart:",
                      on_click=foori, args=("상위 3곳 담아줘",), key="step_cart")
        elif current == 3:
            st.button(f"{len(ss.cart)}곳에 견적 문의하기", type="primary", icon=":material/send:", on_click=ui.open_quote,
                      key="step_quote")
        else:
            if st.button("문의 완료 · 마이페이지에서 진행 상황 보기", icon=":material/person:", key="step_my_page"):
                go_to_inquiries()


# ---------------------------------------------------------------------------
# 다이얼로그
# ---------------------------------------------------------------------------
@st.dialog("견적 문의", width="large")
def quote_dialog() -> None:
    st.markdown("**받는 업체**")
    ui.badges([f"{v['name']} · {v['category']}" for v in map(backend.get_vendor, ss.cart)],
              color="primary", icon=":material/storefront:")
    if ss.get("auto_picked"):
        st.info(f"견적 요청함이 비어 있어 **{ss.vendor_category}** 맞춤 업체 상위 {len(ss.cart)}곳을 담았어요.",
                icon=":material/auto_awesome:")
    with st.container(border=True):
        st.markdown(":material/attach_file: **기획안 자동 첨부**")
        ui.badges(backend.attachment_labels(backend.plan_attachment(ss.plan, ss.layout_index)))
        st.markdown("모든 업체가 같은 조건의 기획안을 받아서 견적을 나란히 비교할 수 있어요.")

    with st.form("quote_form", border=False):
        message = st.text_area("문의 내용", height=140, max_chars=mock_ai.MAX_INQUIRY_LENGTH, key="q_message")
        c1, c2 = st.columns(2)
        name = c1.text_input("이름", placeholder="김도윤", key="q_name")
        phone = c2.text_input("휴대폰 번호", placeholder="010-1234-5678", key="q_phone")
        with st.expander("개인정보 수집·이용 안내"):
            st.markdown(
                "- 수집 항목: 이름, 휴대폰 번호\n- 이용 목적: 선택한 업체의 견적·상담 연락\n"
                "- 보유 기간: 상담 종료 후 6개월\n- 업체에는 문의를 **수락한 뒤에만** 연락처가 공개됩니다.\n\n"
                "동의하지 않으면 연락처를 저장하지 않으며 문의도 접수되지 않습니다."
            )
        consent = st.checkbox("개인정보 수집·이용에 동의합니다. (필수)", key="q_consent")
        submitted = st.form_submit_button(f"{len(ss.cart)}곳에 견적 요청하기", type="primary",
                                          icon=":material/send:", width="stretch", key="q_submit")
    if not submitted:
        return
    try:
        created = backend.submit_quote_request(ss.inquiries, list(ss.cart), message, name, phone, consent,
                                               ss.plan, ss.layout_index)
    except backend.InquiryError as err:
        st.error(str(err), icon=":material/error:")
        return
    for inquiry in created:
        backend.log_event(ss.events, "inquiry_submitted", plan_id=ss.plan_id, vendor_id=inquiry["vendor_id"])
    ss.cart = []
    names = ", ".join(i["vendor_name"] for i in created)
    say(f"{names}에 기획안을 첨부해 견적 문의를 보냈어요. 업체가 수락했는지는 마이페이지에서 확인하세요.", "견적 문의")
    ss.quote_receipt = backend.quote_receipt(created)  # 실제로 접수된 업체만
    ss.show_receipt = True  # 견적 문의 창을 닫은 다음 실행에서 완료 창을 한 번만 연다
    st.rerun()


def go_to_inquiries(group_id: str | None = None) -> None:
    """마이페이지의 '견적 문의' 탭을 열고, 방금 보낸 문의를 표시한다."""
    ss.my_page_tab = "inquiries"
    ss.just_sent = group_id
    st.switch_page(ui.MY_PAGE)


@st.dialog("견적 문의가 접수됐어요", icon=":material/check_circle:")
def receipt_dialog(receipt: dict) -> None:
    """접수 완료 창. 고객 이름·휴대폰 번호는 보여 주지 않는다."""
    st.markdown(f"**{receipt['count']}곳**에 견적 문의를 보냈어요. 업체가 수락했는지는 마이페이지에서 확인하세요.")
    st.markdown("**접수된 업체**\n" + "\n".join(f"- {name}" for name in receipt["vendors"]))
    st.markdown("**요약**\n" + "\n".join(f"- {label}: {value}" for label, value in receipt["summary"]))
    if st.button("마이페이지로 가기", type="primary", icon=":material/person:", width="stretch", key="receipt_my_page"):
        go_to_inquiries(receipt["group_id"])
    if st.button("계속 둘러보기", type="tertiary", width="stretch", key="receipt_close"):
        st.rerun()


# 인테리어 영감에서 '이 스타일로 기획'을 누르고 왔으면, 조건이 다 있을 때 바로 새 기획안을 만든다
if ss.pop("replan", False) and not backend.missing_fields(conditions()):
    plan_from_sidebar()

# ---------------------------------------------------------------------------
# 사이드바 (설정·필터)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("매장 조건", anchor=False)
    st.markdown("대화에서 말한 조건이 자동으로 채워져요. 직접 고쳐도 됩니다.")
    st.selectbox("업종", mock_ai.BUSINESS_TYPES, placeholder="선택", key="business_type", persist_state="session")
    for field, label, example in [("size_pyeong", "매장 면적 (평)", 15), ("budget_manwon", "공간 투자 예산 (만 원)", 3000)]:
        low, high, step = LIMITS[field]
        st.number_input(label, min_value=low, max_value=high, step=step, placeholder=f"예: {example}",
                        key=field, persist_state="session")
    st.selectbox("선호 스타일", mock_ai.STYLES, placeholder="선택", key="style", persist_state="session")
    st.button("이 조건으로 기획하기", type="primary", icon=":material/auto_awesome:", width="stretch",
              disabled=bool(backend.missing_fields(conditions())), on_click=plan_from_sidebar, key="sidebar_plan")
    if missing := backend.missing_fields(conditions()):
        st.markdown(f"남은 조건: **{', '.join(FIELD_NAMES[f] for f in missing)}**")

    st.space("small")
    st.subheader("업체 찾기", anchor=False)
    st.selectbox("업체 분야", backend.VENDOR_CATEGORIES, key="vendor_category", persist_state="session")

    st.space("small")
    st.subheader(f"견적 요청함 {len(ss.cart)}/{MAX}", anchor=False)
    st.markdown("\n".join(f"- {backend.get_vendor(v)['name']}" for v in ss.cart)
                or "아직 비어 있어요. **맞춤 업체**나 **업체 찾기**에서 '견적 담기'를 눌러 주세요.")
    st.button("견적 문의하기", icon=":material/send:", disabled=not ss.cart or ss.plan is None, width="stretch",
              on_click=ui.open_quote, key="open_quote", help="기획안이 있어야 문의할 수 있어요." if ss.plan is None else None)
    if ss.favorites:
        st.markdown(f":material/favorite: 관심 업체 {len(ss.favorites)}곳")
    st.button("대화 지우기", icon=":material/delete_sweep:", on_click=reset_chat, width="stretch", key="reset_chat")

main_col, foori_col = st.columns([2.1, 1], gap="medium")
with main_col:
    # ---------------------------------------------------------------------------
    # AI 응답 영역 (대화 기록)
    # ---------------------------------------------------------------------------
    ui.page_header(
        "AI 공간 기획",
        (f"AI: GPT 연결됨 ({llm.model_name()}) · 실존 업체는 Google Places 검색" if llm.enabled() else
         "데모: 규칙 기반 AI가 답해요 (OPENAI_API_KEY를 넣으면 GPT로 대화) · 실존 업체는 Google Places 검색"),
        "조건을 말하거나 왼쪽에서 고르면 :primary[**레이아웃 · 예산 · 인테리어 방향**]을 정리해 드려요",
    )
    if ss.plan is not None:  # 기획 전에는 첫 화면 높이를 늘리지 않도록 메뉴를 숨긴다
        with st.container(key="section_nav"):
            st.markdown(":gray[바로가기]&nbsp;&nbsp;" + " ".join(f"[{name}](#{anchor})" for name, anchor in SECTIONS))
    progress_steps()
    if ss.plan is not None:
        st.subheader("AI 대화", anchor="chat")
    with st.container(height=350, key="chat_area", autoscroll=True):
        for msg in [{"role": "assistant", "content": GREETING}, *ss.messages]:
            with st.chat_message(msg["role"], avatar=AVATARS[msg["role"]]):
                if msg.get("tag"):
                    st.badge(msg["tag"], icon=":material/label:", color="primary")
                if msg.pop("stream", False):
                    st.write_stream(typing(ui.md(msg["content"])))
                else:
                    st.markdown(ui.md(msg["content"]))

    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        st.markdown("**예시로 물어보기**")
        for i, (label, text) in enumerate(EXAMPLES.items()):
            st.button(label, icon=":material/chat:", on_click=process_message, args=(text,), key=f"example_{i}")

    # ---------------------------------------------------------------------------
    # 결과·차트 영역
    # ---------------------------------------------------------------------------
    plan = ss.plan
    if plan is not None:  # 기획 전에는 위 단계 표시가 다음 할 일을 안내한다
        inp, budget, layouts = plan["input"], plan["budget"], plan["layouts"]
        selected = layouts[ss.layout_index]

        st.subheader(f"예산 배분 · {inp['business_type']} {inp['size_pyeong']}평 · {inp['style']}", anchor="budget")
        with st.grid(4):
            st.metric("입력 예산", mock_ai.format_manwon(inp["budget_manwon"]), border=True)
            st.metric("예상 총비용", mock_ai.format_manwon(budget["estimated_total"]), border=True)
            st.metric("예산 상태", {"여유": "▲ 여유", "적정": "● 적정", "빠듯": "▼ 빠듯"}[budget["status"]], border=True)
            st.metric("예상 좌석", f"약 {selected['seats']}석", border=True, help=f"{selected['name']} 기준")
        if budget["status"] == "빠듯":
            st.warning(budget["message"], icon=":material/warning:")
        else:
            st.success(budget["message"], icon=":material/check_circle:")
        st.markdown("**항목별 예산** · :gray[베이지는 업계 단가 기준 예상, 초록은 내 예산을 나눈 금액이에요]")
        st.altair_chart(
            visuals.budget_chart(budget["items"]),
            alt=f"항목별 예상 비용과 내 예산 배분 비교, 예산 상태 {budget['status']}",
        )
        for tip in budget["saving_tips"]:
            st.markdown(f":material/savings: {ui.md(tip)}")
        ref = mock_ai.MARKET_REFERENCE
        st.markdown(f":gray[업계 참고: 개업 시 평균 인테리어 {ref['interior']['전체 평균']:,.0f}만 원, "
                    f"주방 관련 {ref['kitchen']['전체 평균']:,.0f}만 원 (출처: {ref['source']})]")

        # 예전 탭 4개를 위에서부터 차례로 놓고, 바로가기 메뉴로 각 제목까지 한 번에 이동한다
        st.subheader("레이아웃 2안", anchor="layout")
        st.segmented_control("진행할 레이아웃", options=list(range(len(layouts))), format_func=lambda i: layouts[i]["name"],
                             key="layout_index", required=True, persist_state="session")
        # 평면도 글자가 작아지지 않도록 선택한 안을 크게 보여 주고, 두 안은 표로 비교한다
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{selected['name']}**")
                st.badge("선택", icon=":material/check:", color="primary")
            st.markdown(selected["concept"])
            st.image(visuals.floor_plan_svg(selected), width="stretch",
                     alt=f"{selected['name']} 평면도: " + ", ".join(f"{z['zone']} {z['pyeong']}평" for z in selected["zones"]))
            st.markdown(f":material/route: **동선** {ui.md(selected['flow'])}")
            st.markdown("**배치 팁**" + "".join(f"\n- {ui.md(tip)}" for tip in selected["tips"]))
        st.markdown("**두 안 비교** · :gray[위에서 안을 바꾸면 평면도가 바뀌어요]")
        st.dataframe(
            pd.DataFrame([{"안": l["name"], "예상 좌석": f"약 {l['seats']}석", "콘셉트": l["concept"]}
                          for l in layouts]),
            hide_index=True, alt="레이아웃 두 안의 좌석과 콘셉트 비교",
        )

        st.subheader("인테리어 이미지", anchor="interior")
        guide = plan["style_guide"]
        photo_col, text_col = st.columns([1, 1.4], gap="medium", vertical_alignment="center")
        photo_col.image(visuals.style_image(guide["name"]), width="stretch", alt=f"{guide['name']} 스타일 카페 참고 사진")
        with text_col:
            st.markdown(ui.md(f"**{guide['name']} 스타일** · {guide['concept']}"))
            st.markdown(f"**컬러** {' · '.join(guide['colors'])}  \n**소재** {' · '.join(guide['materials'])}  \n"
                        f"**조명** {ui.md(guide['lighting'])}")
            st.markdown(":gray[왼쪽은 스타일 참고 사진, 아래는 내 매장 조건으로 그린 일러스트예요.]")
        with st.grid(2, gap="medium"):
            for image in visuals.interior_images(plan):
                st.image(image["svg"], caption=image["title"], width="stretch", alt=image["alt"])
        st.markdown(":gray[데모에서는 생성형 이미지 대신 일러스트로 보여 드려요.]")

        st.subheader(f"맞춤 업체 · {ss.vendor_category}", anchor="vendors")
        vendors = backend.recommend_vendors(plan, ss.vendor_category)
        st.markdown(
            f"**{ss.vendor_category}** 업체를 내 조건에 잘 맞는 순서로 보여 드려요. "
            f"(배정 예산 약 {mock_ai.format_manwon(vendors[0]['allocated'])})  \n"
            f"마음에 드는 곳을 **최대 {MAX}곳** 담으면 같은 조건으로 견적을 비교할 수 있어요. "
            "오른쪽 **푸리**에게 '1번 담아줘'라고 말해도 돼요."
        )
        with st.grid(3, gap="medium"):
            for rank, v in enumerate(vendors, start=1):
                if (ss.plan_id, v["id"]) not in ss.impressions:
                    ss.impressions.add((ss.plan_id, v["id"]))
                    backend.log_event(ss.events, "vendor_impression", plan_id=ss.plan_id, vendor_id=v["id"])
                ui.vendor_card(v, f"rec_{v['id']}", rank=rank, image=False)
        if len(ss.cart) >= 2:
            st.markdown("**같은 조건 비교**")
            st.dataframe(pd.DataFrame(backend.compare_vendors(ss.cart)), hide_index=True,
                         alt="견적 요청함에 담은 업체의 인증, 평점, 최소 예산, 사례 평균 비용 비교")

        st.subheader(f"내 견적 문의 ({len(ss.inquiries)})", anchor="inquiries")
        if not ss.inquiries:
            st.markdown("아직 보낸 견적 문의가 없어요. 업체를 담은 뒤 사이드바의 **견적 문의하기**를 눌러 주세요.")
        for inquiry in reversed(ss.inquiries):
            ui.inquiry_card(inquiry)

        st.subheader("저장 · 요청 사항", anchor="request")
        plan_md = mock_ai.plan_to_markdown(plan, ss.layout_index)
        with st.container(horizontal=True):
            st.download_button("기획안 저장 (.md)", data=plan_md, mime="text/markdown", icon=":material/download:",
                               file_name=f"foorly_plan_{inp['business_type']}_{inp['size_pyeong']}평.md")
            saved = any(p["plan_id"] == ss.plan_id for p in ss.saved_plans)
            st.button("마이페이지에 저장됨" if saved else "마이페이지에 저장", key="save_plan", on_click=save_plan,
                      icon=":material/bookmark_added:" if saved else ":material/bookmark_add:",
                      type="primary" if not saved else "secondary")
            with st.popover("공유하기", icon=":material/share:"):
                st.markdown("오른쪽 위 복사 버튼으로 복사해 공유해 보세요.")
                st.code(plan_md, language="markdown")
        st.markdown(f":gray[:material/gavel: {plan['guardrail']}]")
        with st.form("note_form", border=False, clear_on_submit=True):
            st.text_input(
                "업체에 전할 요청 사항",
                placeholder="예: 3월 오픈 목표라 공사 기간이 짧았으면 해요. 주방은 기존 배관을 살리고 싶어요.",
                max_chars=mock_ai.MAX_INQUIRY_LENGTH,
                key="quote_note",
                help="엔터를 누르면 AI가 요약해서 견적 문의 창을 바로 열어요.",
            )
            st.form_submit_button("요약해서 견적 문의하기", icon=":material/send:", on_click=open_quote_from_note,
                                  key="note_submit")

# ---------------------------------------------------------------------------
# 푸리(FOORI): 오른쪽에 고정, 스크롤해도 따라온다
# ---------------------------------------------------------------------------
with foori_col, st.container(key="foori", border=True):
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.image(visuals.LOGO_MARK, width=36, alt="")
        with st.container(gap=None):
            st.markdown("**FOORI 푸리**")
            st.markdown(":gray[업체 담기 · 견적 문의 도우미]")
    with st.container(height=360, key="foori_chat", autoscroll=True):
        for i, msg in enumerate([{"role": "assistant", "content": FOORI_GREETING}, *ss.foori_messages]):
            with st.chat_message(msg["role"], avatar=AVATARS[msg["role"]]):
                if msg.get("tag"):
                    st.badge(msg["tag"], icon=":material/label:", color="primary")
                st.markdown(ui.md(msg["content"]))
                for place in msg.get("places", []):
                    with st.container(border=True):
                        st.markdown(f"**{place['name']}**  \n{place['address']}"
                                    + (f"  \n:material/call: {place['phone']}" if place.get("phone") else ""))
                        st.link_button("Google 지도", google_places.maps_url(place), icon=":material/open_in_new:")
                for vid in msg.get("vendors", []):
                    ui.cart_button(vid, f"foori_cart_{i}_{vid}", name=backend.get_vendor(vid)["name"])
    with st.container(horizontal=True, gap="small"):
        for i, (label, text) in enumerate(FOORI_QUICK.items()):
            st.button(label, on_click=foori, args=(text,), key=f"foori_q_{i}",
                      disabled=ss.plan is None and label != "요청함", help="기획안을 먼저 만들어 주세요." if ss.plan is None else None)
    st.chat_input("예: 2번 담아줘", key="foori_text", max_chars=mock_ai.MAX_INQUIRY_LENGTH,
                  on_submit=lambda: foori(ss.foori_text or ""))
# 푸리 열을 화면에 붙여 둔다 (Streamlit에 고정 패널 기능이 없어 이 한 줄만 CSS를 쓴다)
# 바로가기 메뉴도 위에 붙여 두고, 메뉴로 이동한 제목이 메뉴에 가려지지 않게 여백을 둔다
st.html('<style>[data-testid="stColumn"]:has(.st-key-foori){position:sticky;top:4rem;align-self:flex-start;z-index:2}'
        '[data-testid="stLayoutWrapper"]:has(>.st-key-section_nav){position:sticky;top:3.75rem;z-index:3;'
        'background:rgba(247,245,240,.92);backdrop-filter:blur(8px);padding:.6rem 0;border-bottom:1px solid #E4DDD0}'
        # 바로가기 링크를 알약 모양 탭으로: 평소엔 흰 바탕·얇은 테두리, 올리면 딥 그린
        '.st-key-section_nav p{white-space:nowrap;overflow-x:auto;scrollbar-width:none;margin:0}'
        '.st-key-section_nav a{display:inline-block;margin:0 .1rem;padding:.22rem .7rem;border:1px solid #D9D1C3;'
        'border-radius:999px;background:#FFF;color:#26392F!important;text-decoration:none!important;font-weight:600;'
        'font-size:.88rem;transition:background .15s,color .15s,border-color .15s}'
        '.st-key-section_nav a:hover{background:#26392F;border-color:#26392F;color:#F7F5F0!important}'
        'h3[id]{scroll-margin-top:8rem}'
        # 창 제목은 낱말 단위로 줄바꿈 (휴대폰에서 '접수됐어 / 요'처럼 끊기지 않게)
        '[role="dialog"] h2, [role="dialog"] h2 p{word-break:keep-all;overflow-wrap:anywhere}</style>')

if ss.pop("show_quote", False):  # 창은 한 번에 하나만: 견적 문의 창이 우선
    quote_dialog()
elif ss.pop("show_receipt", False) and ss.get("quote_receipt"):
    receipt_dialog(ss.quote_receipt)

# ---------------------------------------------------------------------------
# 입력창 (화면 맨 아래에 고정)
# ---------------------------------------------------------------------------
st.chat_input("예: 15평 카페, 예산 3,000만 원, 미니멀한 분위기", key="chat_text",
              max_chars=mock_ai.MAX_INQUIRY_LENGTH, on_submit=lambda: process_message(ss.chat_text or ""))
