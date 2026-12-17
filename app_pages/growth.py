"""성장 전략 (마케터·PM 보기): 고객 여정 KPI · 미디어믹스 시뮬레이터 · 지표 진단 · 타깃 메시지."""

import hmac
import os

import pandas as pd
import streamlit as st

import backend
import growth
import ui

ss = st.session_state


def won(value: float | None) -> str:
    return "—" if value is None else f"₩{value:,.0f}"


ui.page_header(
    "성장 전략",
    "마케터·PM용 화면이에요. 광고 수치(CPC·CTR·전환율)는 집행 전 과제용 가정값이고, 여정 숫자는 이 세션의 실제 기록이에요.",
)
journey_tab, mix_tab, diag_tab, persona_tab, history_tab = st.tabs([
    ":material/route: 고객 여정 · KPI", ":material/campaign: 미디어믹스", ":material/troubleshoot: 지표 진단",
    ":material/groups: 타깃 · 메시지", ":material/forum: 상담 기록",
])

# 고객 여정 · KPI -------------------------------------------------------------
with journey_tab:
    stages = growth.journey_counts(ss.events, ss.inquiries)
    st.markdown(f":material/star: **북극성 지표** · {growth.NORTH_STAR}: **{stages[2]['count']}건**")
    st.markdown("고객이 FOORLY를 알게 되고 계약까지 가는 5단계예요. 단계마다 고객 심리, 행동, 볼 지표, 전략을 함께 봅니다.")
    with st.grid(5, gap="small"):
        for s in stages:
            st.metric(s["stage"], f"{s['count']:,}", border=True,
                      help=f"앞 단계 대비 {s['rate']:.0%}" if s["rate"] is not None else s["action"])
    st.dataframe(
        pd.DataFrame([{"단계": s["stage"], "고객 심리": s["mind"], "행동": s["action"], "볼 지표": s["metric"],
                       "전략": s["strategy"]} for s in stages]),
        hide_index=True,
        alt="고객 여정 5단계별 고객 심리, 행동, 지표, 전략 표",
    )
    st.markdown(":gray[인지=방문, 탐색=AI 기획 완료, 결정=견적 문의(함께 보낸 묶음 1건), 경험=업체 수락, 확인=계약 기준으로 셉니다.]")

# 미디어믹스 시뮬레이터 ----------------------------------------------------------
with mix_tab:
    st.markdown(
        "예산과 채널별 가정값을 넣으면 4주 동안의 노출·클릭과 **견적 문의 1건당 비용**까지 계산해요. "
        "신규 서비스라 처음엔 트래픽을 모으고, 데이터가 쌓이면 전환 캠페인 비중을 키웁니다."
    )
    c1, c2 = st.columns([1, 2])
    budget = c1.number_input("4주 광고 예산 (원, VAT 별도)", min_value=100_000, max_value=100_000_000,
                             value=growth.DEFAULT_BUDGET, step=100_000, key="mix_budget")
    phase = c2.segmented_control("운영 단계", list(growth.PHASES), default=list(growth.PHASES)[0],
                                 required=True, key="mix_phase")

    st.markdown("**채널 가정값** · :gray[비중·CPC·CTR 칸을 직접 고칠 수 있어요]")
    edited = st.data_editor(
        pd.DataFrame(growth.CHANNELS)[["type", "media", "format", "share", "cpc", "ctr", "note"]],
        hide_index=True, key="mix_channels", disabled=["type", "media", "format", "note"],
        column_config={
            "type": "구분", "media": "매체", "format": "광고 형태",
            "share": st.column_config.NumberColumn("예산 비중 (%)", min_value=0, max_value=100, step=5),
            "cpc": st.column_config.NumberColumn("CPC (원)", min_value=50, step=50, format="%d"),
            "ctr": st.column_config.NumberColumn("CTR (%)", min_value=0.1, max_value=20.0, step=0.1, format="%.1f"),
            "note": "타깃 · 소재",
        },
    )
    with st.expander("퍼널 전환율 가정값 (앞 단계 대비)"):
        rates = {}
        with st.grid(5, gap="small"):
            for stage, rate in growth.FUNNEL_RATES.items():
                rates[stage] = st.number_input(stage, 0.01, 1.0, rate, 0.05, key=f"rate_{stage}")

    result = growth.simulate(int(budget), edited.to_dict("records"), growth.PHASES[phase], rates)
    if result["share_total"] != 100:
        st.warning(f"예산 비중 합계가 {result['share_total']}%예요. 100%가 되게 맞춰 주세요.", icon=":material/warning:")

    t = result["totals"]
    with st.grid(5, gap="small"):
        st.metric("노출", f"{t['impressions']:,}", border=True)
        st.metric("클릭(방문)", f"{t['clicks']:,}", border=True)
        st.metric("평균 CPC", won(t["cpc"]), border=True)
        st.metric("평균 CTR", f"{t['ctr']}%", border=True)
        st.metric("eCPM", won(t["ecpm"]), border=True)

    st.markdown("**채널별 계산 결과**")
    st.dataframe(
        pd.DataFrame([{"매체": f"{r['media']} {r['format']}", "비중": f"{r['share']}%", "비용": won(r["cost"]),
                       "노출": f"{r['impressions']:,}", "클릭": f"{r['clicks']:,}", "실제 CPC": won(r["cpc_eff"]),
                       "eCPM": won(r["ecpm"])} for r in result["rows"]]),
        hide_index=True, alt="채널별 비용, 노출, 클릭, CPC, eCPM 계산 결과",
    )

    st.markdown("**방문 → 계약 퍼널** · :gray[단계별 예상 인원과 1명(건)당 광고비]")
    funnel = result["funnel"]
    with st.grid(len(funnel), gap="small"):
        for f in funnel:
            st.metric(f["stage"], f"{f['count']:,}", border=True, help=f"1건당 {won(f['cost_per'])}")
    inquiry = next(f for f in funnel if f["stage"] == "견적 문의")
    st.info(f"견적 문의 1건당 광고비는 약 **{won(inquiry['cost_per'])}**예요. "
            "업체 쪽 수익 모델(2차)이 이 금액보다 커야 광고를 키울 수 있어요.", icon=":material/calculate:")

    st.markdown("**실제 실행과 가상 집행 구분**")
    for kind, text in growth.ORGANIC:
        color = {"실제": "green", "조건부": "orange"}.get(kind, "gray")
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            st.badge(kind, color=color)
            st.markdown(text)
    st.markdown(":gray[운영 원칙: Organic에서 반응 좋은 콘텐츠를 유료 광고 소재로 키운다.]")

# 지표 진단 ------------------------------------------------------------------
with diag_tab:
    st.markdown(
        "집행이 끝난 채널 숫자를 넣으면 **CTR · CVR(견적 문의 ÷ 클릭) · CPM**을 계산하고, 고객 여정 어느 단계가 막혔는지 알려 줘요. "
        "검색(SA)·디스플레이(DA)·영상(Video)은 기준이 달라서 광고 유형별 기준과 비교해요."
    )
    actual = st.data_editor(
        pd.DataFrame([
            {"채널": "네이버 파워링크", "구분": "SA", "노출": 15000, "클릭": 450, "비용": 900000, "견적 문의": 12},
            {"채널": "Meta 릴스", "구분": "DA", "노출": 120000, "클릭": 1500, "비용": 900000, "견적 문의": 6},
            {"채널": "YouTube 쇼츠", "구분": "Video", "노출": 90000, "클릭": 350, "비용": 600000, "견적 문의": 3},
        ]),
        hide_index=True, num_rows="dynamic", key="diag_table",
        column_config={
            "구분": st.column_config.SelectboxColumn("구분", options=list(growth.BENCHMARKS), required=True),
            **{c: st.column_config.NumberColumn(c, min_value=0, format="%d") for c in ["노출", "클릭", "비용", "견적 문의"]},
        },
    )
    for row in actual.fillna(0).to_dict("records"):
        if not row.get("채널"):
            continue
        d = growth.diagnose(row["노출"], row["클릭"], row["비용"], row["견적 문의"], row.get("구분") or "DA")
        b = d["benchmark"]
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                st.markdown(f"**{row['채널']}**")
                ui.badges([f"CTR {d['ctr']}%", f"CVR {d['cvr']}%", f"CPM {won(d['cpm'])}", f"문의당 {won(d['cpa'])}"])
            for stage, text in d["findings"]:
                st.markdown(f":primary[**{stage}**] {text}")
            st.markdown(f":gray[{row.get('구분') or 'DA'} 기준: CTR {b['ctr']}% · CVR {b['cvr']}% · CPM ₩{b['cpm']:,}]")

# 타깃 · 메시지 --------------------------------------------------------------
with persona_tab:
    st.markdown("고객 분석이 모든 단계의 출발점이에요. 세그먼트마다 **문제 → USP → 광고 메시지 → 채널**을 한 줄로 잇습니다.")
    with st.grid(3, gap="medium"):
        for p in growth.PERSONAS:
            with st.container(border=True, height="stretch"):
                st.markdown(f"**{p['name']}**")
                st.markdown(f":gray[{ui.md(p['who'])}]")
                st.markdown(f":material/sentiment_dissatisfied: **문제** {ui.md(p['pain'])}")
                st.markdown(f":material/verified: **USP** {ui.md(p['usp'])}")
                st.markdown(f":material/campaign: **메시지** \"{ui.md(p['message'])}\"")
                st.markdown(f":material/ads_click: **채널** {ui.md(p['channels'])}")

with history_tab:
    st.markdown(
        "저장에 동의한 고객의 질문과 AI 답변만 표시합니다. 기록에는 고객이 입력한 개인정보가 포함될 수 있으니 "
        "운영 목적으로만 열람하고 외부에 공유하지 마세요."
    )
    st.caption("기록은 90일 후 자동 삭제되며, 최근 100건까지 표시합니다.")
    admin_password = os.environ.get("FOORLY_ADMIN_PASSWORD", "")
    if not admin_password:
        st.error("운영자 조회를 사용하려면 서버 환경변수 `FOORLY_ADMIN_PASSWORD`를 설정해 주세요.")
    elif ss.get("chat_admin_authenticated"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown("**운영자 인증됨**")
            if st.button("로그아웃", key="chat_history_admin_logout"):
                ss.chat_admin_authenticated = False
                st.rerun()
        try:
            records = backend.get_chat_records(limit=100)
        except RuntimeError as err:
            st.error(str(err), icon=":material/error:")
        else:
            if not records:
                st.info("저장된 상담 기록이 없습니다.", icon=":material/forum:")
            else:
                channel_labels = {
                    "planner": "AI 공간 기획",
                    "foori": "푸리",
                    "recommendation": "AI 업체 추천",
                    "quote_note": "견적 요청 사항",
                }
                for record in records:
                    with st.container(border=True):
                        st.markdown(
                            f"**{channel_labels[record['channel']]}** · "
                            f":gray[{record['created_at']}]"
                        )
                        st.markdown("**질문**")
                        st.text(record["question"])
                        st.markdown("**답변**")
                        st.text(record["answer"])
    else:
        with st.form("chat_history_admin_login"):
            entered_password = st.text_input(
                "운영자 비밀번호",
                type="password",
                key="chat_history_admin_password",
            )
            submitted = st.form_submit_button("기록 보기", type="primary")
        if submitted:
            if hmac.compare_digest(entered_password.encode("utf-8"), admin_password.encode("utf-8")):
                ss.chat_admin_authenticated = True
                st.rerun()
            else:
                st.error("비밀번호가 올바르지 않습니다.")
