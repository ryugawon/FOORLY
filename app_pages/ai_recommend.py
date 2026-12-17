"""AI 업체 추천: 말로 요청 → 조건 분석 → Google Places 실제 업체 검색 → 비교·순위 → 4곳 추천 + Google 지도."""

import streamlit as st

import ai_requirements
import google_map
import google_places as gp
import recommender
import ui

ss = st.session_state
ss.setdefault("rec_messages", [])
ss.setdefault("rec_state", recommender.new_state())
ss.setdefault("rec_results", [])
ss.setdefault("rec_selected", None)
MAP_KEY = "foorly_google_map"


def on_marker() -> None:
    value = (ss.get(MAP_KEY) or {}).get("marker_clicked")
    if value:
        ss.rec_selected = str(value)


def select(place_id: str) -> None:
    ss.rec_selected = place_id


def ask(message: str) -> None:
    ss.rec_messages.append({"role": "user", "content": message})
    with st.spinner("요청을 분석하고 Google에서 실제 업체를 찾아 비교하고 있어요..."):
        reply, ss.rec_state, ss.rec_results = recommender.handle(message, ss.rec_state)
    ss.rec_messages.append({"role": "assistant", "content": reply})
    ui.record_chat_turn(message, reply, "recommendation")
    ss.rec_selected = ss.rec_results[0]["place_id"] if ss.rec_results else None


ui.page_header("AI 업체 추천", "만들고 싶은 공간을 말하면 Google의 실제 업체 중 4곳을 골라 이유와 함께 지도에 보여 드려요.")
if not gp.enabled():
    st.warning("검색용 키(GOOGLE_MAPS_API_KEY)가 st.secrets에 없어 실제 업체를 검색할 수 없어요. "
               ".streamlit/secrets.toml(배포 시 앱 Secrets)에 넣어 주세요.", icon=":material/key_off:")
elif not gp.browser_key():
    st.info("지도용 키(GOOGLE_MAPS_BROWSER_KEY)가 없어 지도는 표시하지 않아요. 추천 카드와 'Google 지도' 버튼은 쓸 수 있어요.",
            icon=":material/map:")

if prompt := st.chat_input("예: 서울 강남구에 20평 모던 카페를 열어요. 카페 인테리어 업체 4곳 추천해줘"):
    ask(prompt)

with st.container(height=230, border=True, autoscroll=True):
    if not ss.rec_messages:
        st.markdown("어떤 공간을 만들고 싶은지 편하게 말씀해 주세요. **지역·업체 분야·업종·면적·예산·스타일·특별 요구**를 알아듣고, "
                    "Google Places의 실제 업체만 비교해 추천해요.")
        examples = ["서울 강남구 20평 모던 카페 인테리어 업체 추천해줘", "부산 해운대구 식당 주방설비 업체",
                    "제주시 카페 조명 업체 4곳", "대전 유성구 카페 인테리어 업체"]
        with st.container(horizontal=True, gap="small"):
            for i, example in enumerate(examples):
                if st.button(example, key=f"rec_example_{i}", type="tertiary"):
                    ask(example)
                    st.rerun()
    for m in ss.rec_messages:
        with st.chat_message(m["role"]):
            st.markdown(ui.md(m["content"]))

req = ss.rec_state.get("req")
if req:
    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        st.markdown("**AI가 이해한 조건**")
        for label, value in ai_requirements.summary(req):
            st.badge(f"{label}: {value}", color="gray" if value == "말하지 않음" else "primary")

results = ss.rec_results
if results:
    cards, map_col = st.columns([1.1, 1], gap="medium")
    with cards:
        with st.container(height=610, border=False):
            for i, b in enumerate(results, 1):
                selected = b["place_id"] == ss.rec_selected
                with st.container(border=True, key=f"rec_card_{i}"):
                    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                        st.markdown(f"### {i:02d}")
                        st.markdown(f"**{b['name']}**")
                        if selected:
                            st.badge("지도에서 선택됨", icon=":material/location_on:", color="orange")
                    st.markdown("**확인된 정보** :gray[(Google Places)]")
                    facts = [f"주소: {b['address']}"]
                    if b.get("category"):
                        facts.append(f"분류: {b['category']}")
                    facts.append(f"Google 평점: {b['rating']} · 리뷰 {b['review_count'] or 0:,}개" if b.get("rating")
                                 else "Google 평점: 아직 없음")
                    facts.append(f"전화: {b['phone']}" if b.get("phone") else "전화: Google에 등록되지 않음")
                    facts.append(f"웹사이트: {b['website']}" if b.get("website") else "웹사이트: Google에 등록되지 않음")
                    st.markdown("\n".join(f"- {ui.md(f)}" for f in facts))
                    st.markdown(f"**AI 추천 이유** :gray[(확인된 정보로 판단한 평가)]  \n{b['assessment']}")
                    if b["verified"]:
                        st.markdown(":gray[근거: " + " · ".join(ui.md(v) for v in b["verified"]) + "]")
                    with st.container(horizontal=True, gap="small"):
                        st.button("지도에서 보기", key=f"rec_sel_{b['place_id']}", icon=":material/my_location:",
                                  type="primary" if selected else "secondary", on_click=select, args=(b["place_id"],))
                        st.link_button("Google 지도", gp.maps_url(b), icon=":material/map:")
                        st.link_button("길찾기", gp.directions_url(b), icon=":material/directions:")
                        if b.get("website"):
                            st.link_button("웹사이트", b["website"], icon=":material/language:")
                        if call := gp.call_url(b):
                            st.link_button("전화하기", call, icon=":material/call:")
    with map_col:
        google_map.render(results, ss.rec_selected, on_marker, key=MAP_KEY)
    st.markdown(":gray[업체 정보·평점·좌표는 Google Places에서 받은 그대로예요. 포트폴리오·경력·가격은 Google에 없어 보여 드리지 않으며, "
                "'AI 추천 이유'는 위 정보를 바탕으로 한 판단이에요. 이 업체들은 FOORLY 파트너가 아니라 앱에서 견적 문의를 보낼 수 없어요.]")
