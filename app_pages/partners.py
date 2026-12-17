"""업체 찾기: FOORLY 파트너(가상 데이터, 견적 문의 가능) + 실제 업체 찾기(Google Places 검색 · Google 지도)."""

import streamlit as st

import ai_requirements
import backend
import google_map
import google_places as gp
import recommender
import ui

ss = st.session_state
SORTS = ["평점순", "리뷰 많은 순", "최소 예산 낮은 순"]
FIT_SORT = "내 기획안에 맞는 순"
REGIONS = sorted({v["region"].split()[0] for v in backend.VENDORS})

ui.page_header("업체 찾기", "인테리어 · 주방설비 · 가구 · 간판 · 조명 · 브랜딩 업체를 비교해 최대 3곳에 같은 기획안으로 견적을 받아요.")

PARTNER_VIEW, MAP_VIEW = "FOORLY 파트너", "실제 업체 찾기 · Google 지도"
MAP_COMPONENT_KEY = "partners_google_map"


@st.cache_data(ttl=300, show_spinner=False)
def search_places(region: str, category: str, keyword: str) -> dict:
    return recommender.find(region, category, keyword, limit=15)


def select_map_place(place_id: str) -> None:
    ss.map_selected_place_id = place_id


def select_map_marker() -> None:
    value = (ss.get(MAP_COMPONENT_KEY) or {}).get("marker_clicked")
    if value:
        ss.map_selected_place_id = str(value)


def map_search() -> None:
    """전국 어느 지역이든 Google Places의 실제 업체를 찾아 번호 카드와 Google 지도로 보여 준다."""
    st.markdown("지역과 업체 분야를 입력하면 **Google Places의 실제 업체**를 찾아 지도에 표시해요. "
                "예: 서울 강남구, 부산 해운대구, 제주시. 구·동 이름만 쓰면 시·도를 함께 적어 달라고 안내해요.")
    if not gp.enabled():
        st.warning("검색용 키(GOOGLE_MAPS_API_KEY)가 st.secrets에 없어 실제 업체를 검색할 수 없어요. "
                   ".streamlit/secrets.toml(배포 시 앱 Secrets)에 넣어 주세요.", icon=":material/key_off:")
        return

    with st.form("place_search_form", border=False):
        controls = st.columns([1.3, 1, 1.2], vertical_alignment="bottom")
        region = controls[0].text_input("지역", placeholder="예: 서울 강남구, 대전 유성구, 제주시", key="map_region")
        category = controls[1].selectbox("업체 분야", list(ai_requirements.CATEGORIES), key="map_category")
        keyword = controls[2].text_input("직접 검색어 (선택)", placeholder="예: 모던 카페 인테리어", key="map_keyword")
        submitted = st.form_submit_button("업체 검색", type="primary", icon=":material/search:")

    if submitted:
        ss.map_error, ss.map_result, ss.map_selected_place_id = None, None, None
        try:
            if not region.strip():
                raise ValueError("검색할 지역을 입력해 주세요.")
            with st.spinner("Google에서 실제 업체를 찾고 있어요..."):
                ss.map_result = search_places(region.strip(), category, keyword)
            businesses = ss.map_result["businesses"]
            ss.map_selected_place_id = businesses[0]["place_id"] if businesses else None
        except (RuntimeError, ValueError) as err:  # LocationError는 ValueError
            ss.map_error = str(err)

    result, selected_id = ss.get("map_result"), ss.get("map_selected_place_id")
    if ss.get("map_error"):
        st.error(ss.map_error, icon=":material/error:")
    if not result:
        if not ss.get("map_error"):
            st.info("지역과 업체 분야를 입력해 실제 업체를 검색해 보세요.", icon=":material/search:")
        return

    businesses = result["businesses"]
    st.markdown(f"**{result['location']['label']}** 안의 실제 업체 **{len(businesses)}곳** · Google Places 실시간 검색")
    st.link_button("Google 지도에서 이 검색 열기", gp.search_url(result["query"]), icon=":material/map:")
    if not businesses:
        st.info("이 지역 안에서 찾은 업체가 없어요. 분야나 검색어를 바꿔 보세요.", icon=":material/search_off:")
        return
    if not gp.browser_key():
        st.warning("지도용 키(GOOGLE_MAPS_BROWSER_KEY)가 없어 지도는 표시하지 않아요. 목록과 'Google 지도' 버튼은 쓸 수 있어요.",
                   icon=":material/map:")

    left_col, map_col = st.columns([1, 1.15], gap="medium")
    with left_col, st.container(height=600, border=False):
        for i, b in enumerate(businesses, 1):
            selected = b["place_id"] == selected_id
            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                    st.markdown(f"**{i:02d}. {ui.md(b['name'])}**")
                    if selected:
                        st.badge("지도에서 선택됨", icon=":material/location_on:", color="orange")
                facts = [f"주소: {b['address']}"]
                if b.get("category"):
                    facts.append(f"분류: {b['category']}")
                if b.get("rating"):
                    facts.append(f"Google 평점 {b['rating']} · 리뷰 {b['review_count'] or 0:,}개")
                if b.get("phone"):
                    facts.append(f"전화: {b['phone']}")
                facts.append("평당 가격: Google에 없음 · 업체별 견적으로 확인")
                st.markdown("\n".join(f"- {ui.md(f)}" for f in facts))
                with st.container(horizontal=True, gap="small"):
                    st.button("지도에서 보기", key=f"map_select_{b['place_id']}", icon=":material/location_on:",
                              type="primary" if selected else "secondary", on_click=select_map_place, args=(b["place_id"],))
                    st.link_button("Google 지도", gp.maps_url(b), icon=":material/open_in_new:")
                    st.link_button("길찾기", gp.directions_url(b), icon=":material/directions:")
    with map_col:
        google_map.render(businesses, selected_id, select_map_marker, key=MAP_COMPONENT_KEY)
    st.markdown(":gray[업체명·주소·전화·평점·좌표는 Google Places 검색 결과예요. FOORLY 파트너가 아닌 실제 업체에는 "
                "이 앱의 견적 요청을 보낼 수 없어요.]")


if ss.get("partner_view_pick") not in (None, PARTNER_VIEW, MAP_VIEW):  # 예전 이름이 세션에 남아 있으면 지운다
    ss.pop("partner_view_pick")
view = st.segmented_control("보기", [PARTNER_VIEW, MAP_VIEW], default=ss.pop("partner_view", None) or ss.get("partner_view_pick") or MAP_VIEW,
                            key="partner_view_pick", required=True, label_visibility="collapsed")
if view == MAP_VIEW:
    map_search()
    ui.demo_notice()
    st.stop()

# 견적 요청함 ------------------------------------------------------------------------
with st.container(border=True, horizontal=True, vertical_alignment="center", gap="medium"):
    st.markdown(f"**견적 요청함 {len(ss.cart)}/{ui.MAX}**")
    ui.badges([backend.get_vendor(v)["name"] for v in ss.cart] or ["아직 비어 있어요"],
              color="primary" if ss.cart else "gray")
    st.space("stretch")
    if ss.plan is None:
        st.markdown(":gray[견적 문의에는 기획안이 첨부돼요]")
        if st.button("기획안 먼저 만들기", icon=":material/auto_awesome:", key="partners_plan"):
            st.switch_page(ui.PLANNER)
    elif st.button("견적 문의하기", type="primary", icon=":material/send:", disabled=not ss.cart, key="partners_quote"):
        ui.open_quote()
        st.switch_page(ui.PLANNER)

# 필터 ---------------------------------------------------------------------------------
counts = {c: sum(v["category"] == c for v in backend.VENDORS) for c in backend.VENDOR_CATEGORIES}
categories = st.pills("분야", backend.VENDOR_CATEGORIES, selection_mode="multi", key="partner_categories",
                      format_func=lambda c: f"{c} {counts[c]}")
with st.container(horizontal=True, gap="medium", vertical_alignment="bottom"):
    query = st.text_input("검색", placeholder="업체명 · 소개 · 포트폴리오 (예: 성수, 오픈 키친)", key="partner_query")
    region = st.selectbox("지역", ["전체", *REGIONS], key="partner_region")
    sort = st.selectbox("정렬", ([FIT_SORT] if ss.plan else []) + SORTS, key="partner_sort")
    verified_only = st.toggle("인증 업체만", key="partner_verified")


def searchable(v: dict) -> str:
    return " ".join([v["name"], v["intro"], v["region"], *(p["title"] + p["note"] for p in v["portfolio"])])


vendors = [
    v for v in backend.VENDORS
    if (not categories or v["category"] in categories)
    and (region == "전체" or v["region"].startswith(region))
    and (not verified_only or v["verified"])
    and (not query.strip() or query.strip().lower() in searchable(v).lower())
]
if sort == FIT_SORT:
    # 기획안 기준 점수·추천 이유를 붙이고 점수순으로 정렬한다 (분야마다 배정 예산이 달라 분야별로 계산)
    scored = {r["id"]: r for c in {v["category"] for v in vendors} for r in backend.recommend_vendors(ss.plan, c)}
    vendors = sorted((scored[v["id"]] for v in vendors), key=lambda v: -v["score"])
else:
    key = {"평점순": lambda v: (-v["rating"], -v["reviews"]), "리뷰 많은 순": lambda v: -v["reviews"],
           "최소 예산 낮은 순": lambda v: v["min_budget"]}[sort]
    vendors.sort(key=key)

st.markdown(f"**{len(vendors)}곳**" + (f" · {ss.plan['input']['business_type']} {ss.plan['input']['size_pyeong']}평 "
                                       "기획안 기준 추천 이유를 함께 보여 드려요" if sort == FIT_SORT else ""))
if not vendors:
    st.info("조건에 맞는 업체가 없어요. 검색어를 지우거나 필터를 줄여 보세요.", icon=":material/search_off:")
with st.grid(3, gap="medium"):
    for v in vendors:
        ui.vendor_card(v, f"partner_{v['id']}")
ui.demo_notice()
