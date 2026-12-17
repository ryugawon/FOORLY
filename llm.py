"""실제 GPT 연결 (OpenAI). 키가 없거나 호출에 실패하면 None을 돌려주고, 화면은 규칙 기반 목업으로 계속 동작한다.

키 설정 (둘 중 하나):
- Streamlit Cloud: 앱 Settings → Secrets 에 `OPENAI_API_KEY = "sk-..."` (선택: `OPENAI_MODEL = "gpt-4o-mini"`)
- 내 컴퓨터: `.streamlit/secrets.toml` 에 같은 내용 (깃허브에 올리지 않는다) 또는 환경 변수 OPENAI_API_KEY
"""

import json
import logging
import os
from typing import Any

import mock_ai

DEFAULT_MODEL = "gpt-4o-mini"
_log = logging.getLogger(__name__)

_EXTRACT_PROMPT = f"""너는 외식업 공간 기획 서비스 FOORLY의 조건 추출기다. 고객의 말에서 아래 4가지를 JSON으로 뽑아라.
- business_type: {mock_ai.BUSINESS_TYPES} 중 하나. 가장 가까운 것을 고르고, 말하지 않았으면 null
- size_pyeong: 매장 면적(평, 정수). ㎡로 말하면 3.3058로 나눠 반올림. 말하지 않았으면 null
- budget_manwon: 공간 투자 예산(만 원, 정수). 예: "3천만 원"=3000, "1억 2천"=12000, "삼천"=3000, "5000만원"=5000
- style: {mock_ai.STYLES} 중 하나. 분위기 설명이면 가장 가까운 것, 말하지 않았으면 null
규칙: 고객이 말하지 않은 조건은 절대 지어내지 말고 null. 금액은 고객이 쓸 수 있는 돈(예산·자금)을 말할 때나
지금 예산을 묻는 중일 때만 예산으로 본다. "견적을 얼마로 확정해줘" 같은 요구는 예산이 아니다.
반드시 {{"business_type":..., "size_pyeong":..., "budget_manwon":..., "style":...}} 형태의 JSON만 답한다."""

_ANSWER_PROMPT = f"""너는 외식업 창업자를 돕는 FOORLY의 공간 기획 상담 AI다. 한국어로 3~5문장, 친절하고 구체적으로 답한다.
- 인테리어·주방·가구·간판·조명·예산·동선에 대한 일반적인 조언을 한다.
- 견적 금액을 확정하거나 보장하지 않는다. 금액은 참고용 범위로만 말한다.
- 소방·위생·건축 법규는 전문가 최종 확인이 필요하다고 덧붙인다.
- 실존 업체 이름을 추천하지 않는다. 업체는 FOORLY의 '맞춤 업체'나 '업체 찾기'를 안내한다.
- 기획안을 만들려면 업종·면적·예산·스타일이 필요하다고 안내할 수 있다. 스타일 종류: {mock_ai.STYLES}"""


def _setting(name: str) -> str | None:
    """Streamlit secrets → 환경 변수 순서로 찾는다."""
    try:
        import streamlit as st

        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:  # secrets 파일이 없거나 Streamlit 밖(테스트)에서 부를 때
        pass
    return os.environ.get(name)


def enabled() -> bool:
    return bool(_setting("OPENAI_API_KEY"))


def model_name() -> str:
    return _setting("OPENAI_MODEL") or DEFAULT_MODEL


def _chat(system: str, user: str, json_mode: bool = False) -> str | None:
    if not enabled():
        return None
    try:
        from openai import OpenAI

        client = OpenAI(api_key=_setting("OPENAI_API_KEY"), timeout=20)
        response = client.chat.completions.create(
            model=model_name(),
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0 if json_mode else 0.5,
            **({"response_format": {"type": "json_object"}} if json_mode else {}),
        )
        return response.choices[0].message.content
    except Exception as err:  # 키 오류·네트워크 오류·패키지 없음 → 규칙 기반으로 계속
        _log.warning("GPT 호출 실패, 규칙 기반으로 처리: %s", err)
        return None


def extract_conditions(message: str, expecting: str | None = None) -> dict[str, Any] | None:
    """GPT로 조건을 뽑고, 서비스가 아는 값만 남긴다. 실패하면 None."""
    asking = f"(지금 고객에게 '{expecting}'을(를) 묻는 중이다)\n" if expecting else ""
    raw = _chat(_EXTRACT_PROMPT, asking + message, json_mode=True)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    out: dict[str, Any] = dict.fromkeys(mock_ai.CONDITION_FIELDS)
    business, style = data.get("business_type"), data.get("style")
    out["business_type"] = business if business in mock_ai.BUSINESSES else mock_ai.first_match(str(business or ""), mock_ai.BUSINESSES)
    out["style"] = style if style in mock_ai.STYLES_INFO else mock_ai.first_match(str(style or ""), mock_ai.STYLES_INFO)
    for field, (low, high) in {"size_pyeong": (1, 1000), "budget_manwon": (1, 1_000_000)}.items():
        try:
            value = round(float(data.get(field)))
            out[field] = value if low <= value <= high else None
        except (TypeError, ValueError):
            out[field] = None
    return out


def answer(message: str, context: str = "") -> str | None:
    """일반 문의에 대한 GPT 답변. 실패하면 None."""
    return _chat(_ANSWER_PROMPT, (f"[현재 기획안] {context}\n\n" if context else "") + message)
