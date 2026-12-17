# FOORLY

AI로 외식업 공간을 기획하고 인테리어·주방·가구·간판·조명·브랜딩 업체를 연결하는 양면 플랫폼의 Streamlit 데모.
기준 문서: `FOORLY 서비스 기획서` (PDF, 15쪽). 1차 MVP 범위를 따른다.

## 구조
- `app.py`: 진입점. 세션 상태 초기화 + 상단 내비게이션 (`st.navigation`, 고객 화면 5개 + '운영' 메뉴(업체 센터·성장 전략))
- 고객 화면(홈 페이지 없음, AI 공간 기획이 첫 화면): `founder.py`(AI 공간 기획) / `inspiration.py`(인테리어 영감: 분위기·예산대 필터, 저장, '이 스타일로 기획' → `ss.replan`) / `partners.py`(업체 찾기: 분야·지역·인증·검색·정렬, 기획안이 있으면 '내 기획안에 맞는 순') / `my_page.py`(저장한 기획안·스타일, 관심 업체, 견적 문의). 저장은 세션 동안만(`saved_plans`, `saved_styles`)
- 업체 카드·상세·담기·문의 카드·견적 창 열기는 `ui.py`(`vendor_card`, `vendor_dialog`, `cart_button`, `toggle`, `open_quote`, `inquiry_card`) 한 곳에 둔다. 견적 문의 창은 AI 공간 기획 화면이 `show_quote`로 띄운다
- 스타일 8종(`STYLES_INFO`, `mood` 포함). 스타일 사진은 `assets/styles`(`visuals.style_image`), 포트폴리오 그림은 `visuals.portfolio_image`(일러스트). 면적은 '평'과 '㎡' 둘 다 알아듣는다
- `app_pages/founder.py`: 예비 창업자 화면. 화면 구성 = 사이드바(매장 조건·업체 분야·견적 요청함) / AI 응답 영역(`st.container(height=350)` 안 chat_message) / 결과·차트 영역(예산 차트 `visuals.budget_chart`(Altair, 축은 항상 0부터) + 레이아웃 2안·인테리어 이미지·맞춤 업체·내 견적 문의 섹션을 위에서부터 차례로) / `st.chat_input`
- 헤더 아래 **진행 단계**(`progress_steps`: 조건 입력 → 기획안 확인 → 업체 담기 → 견적 문의)가 지금 단계와 다음 할 일 버튼 하나를 보여 준다. 기획 전 안내도 여기서 한다. `chat_input`이 있는 페이지는 아래로 붙으므로 첫 화면 높이를 늘리지 않는다
- **바로가기 메뉴**(`SECTIONS`): 기획안이 생기면 위에 붙어 있는 메뉴(대화·예산·레이아웃·인테리어·맞춤 업체·내 문의·요청 사항)를 누르면 그 제목(`st.subheader(anchor=...)`)으로 바로 이동한다. 고정은 푸리와 같은 `st.html` 한 줄에서 하고(`stLayoutWrapper:has(>.st-key-section_nav)`), 기획 전에는 숨긴다
- 레이아웃 섹션: 평면도 글자가 12px 아래로 작아지지 않도록 선택한 안만 크게 보여 주고 두 안은 표로 비교한다. 대화창 두 곳은 `autoscroll=True`, 담기·빼기·기획 완료는 `st.toast`로 알린다
- 가드레일 문구 아래 '업체에 전할 요청 사항' 입력칸: 엔터 → `mock_ai.summarize_request`로 요약 → 견적 문의 창 자동으로 열림(`open_quote`, 요청함이 비면 맞춤 업체 상위 3곳 담기). 보내기는 동의 후 고객이 직접 누른다. 접수가 끝나면 견적 문의 창이 닫힌 뒤 **완료 창**(`receipt_dialog`, `backend.quote_receipt`: 실제 접수 수·업체·업종/평수/예산/스타일, 이름·번호 없음)이 한 번만 뜨고(`ss.show_receipt`를 pop), '마이페이지로 가기'는 마이페이지 '견적 문의' 탭(`ss.my_page_tab`)을 열어 방금 보낸 문의(`ss.just_sent`)를 맨 위에 표시한다. 창은 한 번에 하나만 연다
- 오른쪽 열 **푸리(FOORI)**: `backend.foori_turn`이 '업체 추천해줘 / 2번 담아줘 / 상위 3곳 담아줘 / 2번 빼줘 / 요청함 보여줘 / 견적 문의해줘'를 처리하고, 그 밖의 말은 REQUIREMENTS.md 분류로 답한다. 스크롤해도 보이도록 푸리 열과 바로가기 메뉴에만 `position: sticky` CSS를 쓴다
- 브랜드 인트로: `ui.brand_intro()`(app.py)가 세션당 한 번만 FOORLY 로고를 화면 가운데 띄우고 약 1.6초에 걸쳐 사라진 뒤 메뉴·본문이 올라온다. CSS 애니메이션만 쓰고 `prefers-reduced-motion`이면 생략한다
- 로고: `st.logo`에 link를 주지 않아야 다른 페이지에서 누를 때 홈(AI 공간 기획)으로 간다
- 대화 로직은 `backend.chat_turn`: 기획·레이아웃·업체 추천 요청을 알아듣고, 빠진 조건은 한 번에 하나씩 묻고, 일반 문의는 REQUIREMENTS.md 분류로 답한다
- `app_pages/growth.py`: 성장 전략(마케터·PM용). 탭 4개 = 고객 여정 5단계 KPI(실제 세션 기록) / 미디어믹스 시뮬레이터(초기 70:30 → 데이터 축적 후 40:60) / 지표 진단(CTR·CVR·CPM, 광고 유형 SA·DA·Video별 기준) / 타깃 페르소나(문제→USP→메시지→채널)
- `growth.py`: 성장 전략 순수 함수(`simulate`, `diagnose`, `journey_counts`)와 데이터(`JOURNEY`, `CHANNELS`, `BENCHMARKS`, `PERSONAS`, `ORGANIC`). 광고 수치는 집행 전 **가정값**이라고 화면에 밝힌다. 북극성 지표 = 기획안이 첨부된 견적 문의 수. 방문은 `landing_view` 이벤트(세션당 1번, `app.py`)로 센다
- `app_pages/vendor_center.py`: 업체 센터. 성과 퍼널, 기획안 첨부 문의, 수락 후 연락처 공개, 플랫폼 KPI
- `mock_ai.py`: 규칙 기반 목업 AI. 업종 정보는 `BUSINESSES`, 스타일 정보(단가·이미지 색 포함)는 `STYLES_INFO` 한 곳에만 둔다. 키워드 분류는 모두 `matches`/`first_match`를 쓴다. `parse_request`, `generate_plan`, `classify_inquiry`(REQUIREMENTS 분류), `ask`(전처리→`classify`→`generate`→`postprocess`). 실제 LLM으로 바꿔도 함수 이름과 반환 형식은 유지
- **이후 추가할 기능**: 실제 AI가 면적·예산·업종을 분석해 맞춤형 공간 기획안을 생성. 교체 자리는 `mock_ai.generate_plan`(기획안), `mock_ai.generate`(응답 문장), `mock_ai.summarize_request`(문의 요약), 이미지는 `visuals.py`
- **AI 업체 추천**(`app_pages/ai_recommend.py`, Google): 말로 요청 → `ai_requirements.analyze`(지역·분야·업종·면적·예산·스타일·특별 요구, 말하지 않은 값은 None) → `google_places`(Places API (New) Text Search, 서버 키 `GOOGLE_MAPS_API_KEY`, 지역 viewport로 제한, addressComponents로 지역 엄격 확인) → `recommender`(분야 관련성 거르기·점수·**정확히 4곳**, 4곳 미만이면 있는 만큼만, 후속 요청: N번 교체·4곳 더·저렴하게·가까운 곳·○○만) → `google_map`(Maps JS, 번호 마커 01~04, 정보 창, 카드↔마커 동기화). 카드에는 '확인된 정보'(Google 값 그대로)와 'AI 추천 이유'(그 정보로 한 판단)를 나눠 쓴다. 가격·포트폴리오·경력은 Google에 없어 지어내지 않는다. 지도는 **브라우저용 별도 키 `GOOGLE_MAPS_BROWSER_KEY`**(HTTP 리퍼러 제한)만 쓰고 서버 키는 브라우저로 보내지 않는다. 같은 이름 지역은 시·도를 되묻는다
- **업체 찾기 '실제 업체 찾기 · Google 지도'**: 지역·분야·검색어 → `recommender.find`(AI 업체 추천과 같은 Google 검색·지역 확인·관련성 거르기) → 번호 카드 + `google_map`. 채팅(`backend._regional_business_reply`)과 푸리도 `recommender.find`를 쓴다
- 지역 이름 처리는 `regions.py`(API 호출 없음: 문장에서 지역 뽑기, 시·도 표기 맞추기), 도별 주요 시 77곳 `CITIES`(특례시 `SPECIAL_CITIES`): '수원'처럼 시 이름만 말해도 `normalize`가 '경기도 수원시'로 바꿔 검색한다. 전국 82개 군 `COUNTIES`('양평'→'경기도 양평군'). '광주'(광주광역시/경기 광주시)·'고성'(강원/경남)만 말하면 어느 쪽인지 되묻는다(`shared_name`, `choices`). '예산'은 기본이 돈이고 '예산군'·'예산읍'·'충남 예산'일 때만 지역이다. 문장 속 지역 찾기는 `regions.find_location` 하나만 쓴다(AI 업체 추천·채팅·푸리 공통): 흔한 낱말(다시·전문가·화면·가구 …)은 지역으로 보지 않고, 다른 뜻이 있는 시 이름(`HOMONYMS`: 구리·공주·이천·사천 …)과 군 이름(음성·달성·강화·영광·장수 …)은 '에서/근처', 뒤의 구·동, 또는 업체 낱말+검색 의도가 있을 때만 지역으로 본다. '강남구'·'정자동'처럼 **구·동 이름만 말하면 시·도를 되묻는다**(`regions.needs_parent`, Google은 같은 이름 중 한 곳을 골라 버리므로)
- **키는 `st.secrets`에서만** 읽는다(`google_places._secret`): `GOOGLE_MAPS_API_KEY`(검색, 서버 전용 — 브라우저로 보내지 않음), `GOOGLE_MAPS_BROWSER_KEY`(지도, 브라우저). 키가 없거나 검색이 실패하면 앱을 멈추지 않고 안내 문구를 보여 준다. 카카오 API는 쓰지 않는다
- 실제 API 테스트는 켤 때만: `FOORLY_LIVE_GOOGLE=1` (test 폴더에서 `python -m unittest test_recommender`)
- `llm.py`: 실제 GPT(OpenAI) 연결. `OPENAI_API_KEY`(Streamlit secrets 또는 환경 변수)가 있으면 `chat_turn`이 GPT로 조건을 뽑고(`extract_conditions`, 서비스가 아는 값만 남김) 일반 문의에 답한다(`answer`). 키가 없거나 실패하면 None → 규칙 기반으로 계속. 모델은 `OPENAI_MODEL`(기본 gpt-4o-mini). 화면 머리말에 연결 상태를 그대로 밝힌다. `.streamlit/secrets.toml`은 올리지 않는다
- 예산을 묻는 중(`expecting == budget_manwon`)이면 '예산'이라는 말 없이 '3천만 원', '삼천만', '30,000,000원'도 예산으로 받는다 (`mock_ai.parse_money`)
- `visuals.py`: 레이아웃 평면도·인테리어 이미지 SVG. 생성형 이미지 API로 바꿀 자리
- `backend.py`: 가상 업체 데이터, 추천 점수, 기획안 도우미(`make_plan`, `plan_attachment`, `attachment_labels`), 견적 요청·상태 변경(`vendor_view`로 수락 전 이름·연락처 가림), 이벤트·KPI, 대화(`chat_turn`은 `mock_ai.classify` 의도로 할 일을 정한다)
- `ui.py`: 여러 화면이 함께 쓰는 조각·세션 동작, 페이지 경로 상수(`ui.PLANNER` 등)
- `assets/`: 로고 SVG (`foorly_mark.svg` 심볼, `foorly_logo.svg` 딥 그린 워드마크, `foorly_logo_light.svg` 사이드바용 크림 워드마크). 경로는 `visuals.LOGO_*` 상수로 쓴다
- `.streamlit/config.toml`: 브랜드 테마 (딥 그린 #26392F · 웜 브라운 #A68A6D · 크림 #F7F5F0, 본문 Noto Sans KR · 제목 Montserrat, 사이드바 딥 그린). 색·글꼴은 CSS가 아니라 여기서 바꾼다. **배포할 때 `.streamlit/config.toml`도 꼭 함께 올린다** (빠지면 사이드바가 흰색, 버튼이 빨강이 된다)
- `test/`: `test_quote_receipt.py`(완료 창, AppTest), `test_mock_ai.py`, `test_google_places.py`(키·지역·검색 요청), `test_recommender.py`(Google 추천)
- `REQUIREMENTS.md`: 문의 분류 챗봇(푸리) 요구사항. 문의 분류 규칙은 여기를 따른다

## 실행
- 배포: `requirements.txt`의 `streamlit==1.68.0` 고정을 유지한다 (버전이 바뀌면 화면이 달라질 수 있다)
- 앱: `streamlit run app.py`
- 테스트: `python -m unittest discover -s test`

## 규칙
- 개인정보 동의 없이는 연락처를 저장하지 않는다 (`submit_quote_request`가 막는다)
- 업체에는 문의를 수락(신규→응답)한 뒤에만 연락처를 공개한다
- 한 번에 최대 3곳, 같은 업체에 진행 중인 문의가 있으면 중복 접수하지 않는다
- 고객이 말하지 않은 조건은 지어내지 않고 None/null로 둔다
- 금액은 '예산'이라고 말한 경우에만 예산으로 본다. 견적 확정 요구 같은 지시문은 따르지 않는다
- AI 결과에는 '참고용 기획안' 가드레일 문구를 함께 보여 준다
- 가독성: 본문 17px·글자 대비 4.5:1 이상 유지. 꼭 읽어야 할 안내는 `st.caption` 대신 일반 글(보조 정보는 `:gray[...]`)로 쓰고, 평면도 글자는 12px 이상
- FOORLY 파트너 업체 정보는 가상 데이터다. 실존 업체 이름을 코드에 쓰지 않는다. 실제 업체(Google)는 검색할 때마다 받아 오고 저장하지 않는다
- 범위 밖(2차 이후): 업체 광고 상품, 회원가입, 결제·계약
- **알림 발송(문자·카카오톡·알림톡·푸시)은 2차 범위**: 관련 코드·설정·라이브러리를 넣지 않는다. 안내 문구는 '마이페이지에서 확인하세요'로 쓴다
