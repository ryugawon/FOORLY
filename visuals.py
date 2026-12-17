"""FOORLY 시각화: 레이아웃 평면도와 스타일별 인테리어 이미지(SVG).

기획서 10쪽의 '이미지 생성(스타일별 인테리어)' 단계를 데모에서는 SVG 일러스트로 대신한다.
실제 서비스에서는 이 모듈을 생성형 이미지 API 호출로 바꾸면 된다.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any

import altair as alt
import pandas as pd

import mock_ai

ASSETS = Path(__file__).resolve().parent / "assets"
LOGO_MARK = str(ASSETS / "foorly_mark.svg")  # 심볼 (딥 그린)
LOGO_LIGHT = str(ASSETS / "foorly_logo_light.svg")  # 심볼+워드마크 (크림, 어두운 사이드바용)
LOGO_DARK = str(ASSETS / "foorly_logo.svg")  # 심볼+워드마크 (딥 그린)
CURSOR_IMAGE = str(ASSETS / "foorly_dot.png")

# 브랜드 색 (기획서 표지·카드 색)
GREEN = "#26392F"
BROWN = "#A68A6D"
CREAM = "#F7F5F0"

# 구역별 (채움색, 글자색, 매장 안쪽 여부). 목록에 없는 구역은 입구 쪽 베이지로 그린다.
_ZONES = {
    "홀(객석)": ("#EFE6DA", GREEN, False),
    "주방": (GREEN, "#FFFFFF", True),
    "바·주방": (GREEN, "#FFFFFF", True),
    "제빵 주방": (GREEN, "#FFFFFF", True),
    "창고": (BROWN, "#FFFFFF", True),
    "화장실·기타": ("#C9B79C", GREEN, True),
    "바 카운터": ("#5E7A6A", "#FFFFFF", False),
}
_DEFAULT_ZONE = ("#D8C7AE", GREEN, False)

_FONT = "font-family=\"'Noto Sans KR', 'Malgun Gothic', sans-serif\""


def budget_chart(items: list[dict[str, Any]]) -> alt.Chart:
    """항목별 '업계 단가 기준 예상'과 '내 예산 배분' 가로 막대. 축은 항상 0부터 시작한다."""
    series = {"estimated": "업계 단가 기준 예상", "allocated": "내 예산 배분"}
    data = pd.DataFrame(items).melt(id_vars="item", value_vars=list(series), var_name="구분", value_name="만 원")
    data["구분"] = data["구분"].map(series)
    order = list(series.values())
    return alt.Chart(data).mark_bar(cornerRadiusEnd=3).encode(
        y=alt.Y("item:N", title=None, sort=[i["item"] for i in items], axis=alt.Axis(labelFontSize=13)),
        yOffset=alt.YOffset("구분:N", sort=order),
        x=alt.X("만 원:Q", scale=alt.Scale(zero=True), axis=alt.Axis(labelExpr="format(datum.value, ',')", labelFontSize=12)),
        color=alt.Color("구분:N", sort=order, scale=alt.Scale(domain=order, range=["#C9B79C", GREEN]),
                        legend=alt.Legend(orient="bottom", title=None, labelFontSize=13)),
        tooltip=["item:N", "구분:N", alt.Tooltip("만 원:Q", format=",")],
    ).properties(height=320)


def _svg(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">{body}</svg>'
    )


# ---------------------------------------------------------------------------
# 레이아웃 평면도
# ---------------------------------------------------------------------------


def floor_plan_svg(layout: dict[str, Any], width: int = 440, height: int = 320) -> str:
    """구역 비율대로 나눈 평면도. 위쪽이 매장 안쪽, 아래쪽 가운데가 입구다."""
    pad, label_h = 16, 26
    x0, y0 = pad, pad
    w, h = width - pad * 2, height - pad * 2 - label_h
    back = [z for z in layout["zones"] if _ZONES.get(z["zone"], _DEFAULT_ZONE)[2]]
    front = [z for z in layout["zones"] if z not in back]
    total = sum(z["ratio"] for z in layout["zones"])
    back_h = h * sum(z["ratio"] for z in back) / total if back else 0

    parts = [f'<rect width="{width}" height="{height}" fill="{CREAM}"/>']

    def band(zones: list[dict[str, Any]], top: float, band_h: float) -> None:
        band_total = sum(z["ratio"] for z in zones)
        x = x0
        for z in zones:
            zw = w * z["ratio"] / band_total
            fill, text, _ = _ZONES.get(z["zone"], _DEFAULT_ZONE)
            parts.append(
                f'<rect x="{x:.1f}" y="{top:.1f}" width="{zw:.1f}" height="{band_h:.1f}" '
                f'fill="{fill}" stroke="#FFFFFF" stroke-width="2"/>'
            )
            cx, cy = x + zw / 2, top + band_h / 2
            if "홀" in z["zone"]:  # 테이블을 그리고, 이름은 동선 화살표를 피해 오른쪽 아래에 둔다
                cx, cy = (x0 + w / 2 + x + zw) / 2 + 4, top + band_h * 0.7
                parts.append(_tables(x, top, zw, band_h, layout["seats"], (cx, cy)))
            # 폭이 모자라면 '·' 기준으로 줄을 나누고, 구역 폭에 맞춰 글자 크기를 정한다 (12~18px)
            lines = [z["zone"]]
            if len(z["zone"]) * 16 > zw - 8 and "·" in z["zone"]:
                lines = z["zone"].split("·")
            longest = max(len(line) for line in lines)
            size = max(12, min(18, int((zw - 8) / longest)))
            gap = size + 3
            first_y = cy - (len(lines) - 1) * gap / 2 - 2
            for i, line in enumerate(lines):
                parts.append(
                    f'<text x="{cx:.1f}" y="{first_y + i * gap:.1f}" text-anchor="middle" font-size="{size}" '
                    f'font-weight="700" fill="{text}" {_FONT}>{escape(line)}</text>'
                )
            parts.append(
                f'<text x="{cx:.1f}" y="{first_y + len(lines) * gap:.1f}" text-anchor="middle" '
                f'font-size="{max(12, size - 2)}" font-weight="500" fill="{text}" {_FONT}>{z["pyeong"]}평</text>'
            )
            x += zw

    if back:
        band(back, y0, back_h)
    band(front, y0 + back_h, h - back_h)

    # 외벽과 입구
    door_w = 56
    door_x = x0 + w / 2 - door_w / 2
    bottom = y0 + h
    parts.append(f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="none" stroke="{GREEN}" stroke-width="4"/>')
    parts.append(f'<line x1="{door_x}" y1="{bottom}" x2="{door_x + door_w}" y2="{bottom}" stroke="{CREAM}" stroke-width="6"/>')
    parts.append(
        f'<text x="{x0 + w / 2}" y="{bottom + 18}" text-anchor="middle" font-size="15" '
        f'font-weight="700" fill="{BROWN}" {_FONT}>▲ 입구</text>'
    )
    # 동선 화살표
    fy = y0 + back_h + (h - back_h) * 0.35
    parts.append(
        '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">'
        f'<path d="M0,0 L8,4 L0,8 z" fill="{BROWN}"/></marker></defs>'
        f'<path d="M{x0 + w / 2},{bottom - 4} L{x0 + w / 2},{fy} L{x0 + w * 0.2},{fy}" fill="none" '
        f'stroke="{BROWN}" stroke-width="2.5" stroke-dasharray="6 4" marker-end="url(#arrow)"/>'
    )
    return _svg(width, height, "".join(parts))


def _tables(x: float, y: float, w: float, h: float, seats: int, label: tuple[float, float]) -> str:
    """홀 구역 안에 2인 테이블을 격자로 그린다. 이름표 자리(label)는 비워 둔다."""
    n = max(1, min(seats // 2, 24))
    cell = 26
    cols = max(1, int((w - 16) // cell))
    rows = max(1, int((h - 40) // cell))
    out = []
    count = 0
    for r in range(rows):
        for c in range(cols):
            if count >= n:
                break
            tx = x + 10 + c * cell
            ty = y + 8 + r * cell
            if abs(ty + 7 - label[1]) < 30 and abs(tx + 7 - label[0]) < 50:
                continue
            out.append(f'<rect x="{tx:.1f}" y="{ty:.1f}" width="14" height="14" rx="3" fill="{BROWN}" opacity="0.55"/>')
            count += 1
    return "".join(out)


# ---------------------------------------------------------------------------
# 스타일별 인테리어 이미지 4장
# ---------------------------------------------------------------------------


def _room_base(p: dict[str, str], w: int, h: int) -> str:
    horizon = h * 0.62
    return (
        f'<rect width="{w}" height="{h}" fill="{p["wall"]}"/>'
        f'<polygon points="0,{h} {w},{h} {w * 0.85},{horizon} {w * 0.15},{horizon}" fill="{p["floor"]}"/>'
        f'<polygon points="0,{h} {w * 0.15},{horizon} 0,{horizon}" fill="{p["wall"]}" opacity="0.6"/>'
    )


def _pendant(x: float, p: dict[str, str], drop: float = 60) -> str:
    return (
        f'<line x1="{x}" y1="0" x2="{x}" y2="{drop}" stroke="{p["accent"]}" stroke-width="2"/>'
        f'<circle cx="{x}" cy="{drop + 14}" r="26" fill="{p["glow"]}" opacity="0.35"/>'
        f'<path d="M{x - 14},{drop + 14} Q{x},{drop - 6} {x + 14},{drop + 14} z" fill="{p["accent"]}"/>'
    )


def _table(x: float, y: float, p: dict[str, str], scale: float = 1.0) -> str:
    tw, th = 70 * scale, 8 * scale
    leg = 40 * scale
    return (
        f'<rect x="{x}" y="{y}" width="{tw}" height="{th}" rx="2" fill="{p["wood"]}"/>'
        f'<rect x="{x + tw / 2 - 3}" y="{y + th}" width="6" height="{leg}" fill="{p["accent"]}"/>'
        f'<rect x="{x + tw / 2 - 18 * scale}" y="{y + th + leg}" width="{36 * scale}" height="4" fill="{p["accent"]}"/>'
    )


def _chair(x: float, y: float, p: dict[str, str], scale: float = 1.0) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{6 * scale}" height="{50 * scale}" fill="{p["accent"]}"/>'
        f'<rect x="{x}" y="{y + 26 * scale}" width="{30 * scale}" height="{6 * scale}" fill="{p["accent"]}"/>'
        f'<rect x="{x + 24 * scale}" y="{y + 32 * scale}" width="{5 * scale}" height="{20 * scale}" fill="{p["accent"]}"/>'
    )


def _plant(x: float, y: float, p: dict[str, str]) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="26" height="30" rx="4" fill="{p["wood"]}"/>'
        f'<ellipse cx="{x + 6}" cy="{y - 14}" rx="10" ry="20" fill="#5E7A4A" transform="rotate(-20 {x + 6} {y - 14})"/>'
        f'<ellipse cx="{x + 20}" cy="{y - 18}" rx="10" ry="22" fill="#6E8B55" transform="rotate(18 {x + 20} {y - 18})"/>'
    )


def _hall_scene(style: str, p: dict[str, str], w: int, h: int) -> str:
    body = _room_base(p, w, h)
    body += f'<rect x="{w * 0.08}" y="{h * 0.14}" width="{w * 0.34}" height="{h * 0.36}" fill="#DCE6EA" stroke="{p["accent"]}" stroke-width="4"/>'
    body += f'<line x1="{w * 0.25}" y1="{h * 0.14}" x2="{w * 0.25}" y2="{h * 0.5}" stroke="{p["accent"]}" stroke-width="3"/>'
    if style == "인더스트리얼":
        for i in range(6):
            body += f'<line x1="{w * 0.5}" y1="{h * 0.1 + i * 16}" x2="{w}" y2="{h * 0.1 + i * 16}" stroke="#5A5652" stroke-width="2"/>'
    for i, x in enumerate([w * 0.2, w * 0.48, w * 0.74]):
        body += _pendant(x, p, 40 + (i % 2) * 14)
        body += _table(x - 35, h * 0.68, p, 0.9)
        body += _chair(x - 56, h * 0.66, p, 0.8)
    if style in ("내추럴", "빈티지"):
        body += _plant(w * 0.88, h * 0.72, p)
    return body


def _counter_scene(style: str, p: dict[str, str], w: int, h: int) -> str:
    body = _room_base(p, w, h)
    for i in range(3):
        y = h * 0.18 + i * 34
        body += f'<rect x="{w * 0.15}" y="{y}" width="{w * 0.7}" height="5" fill="{p["wood"]}"/>'
        for j in range(7):
            body += f'<rect x="{w * 0.18 + j * 38}" y="{y - 18}" width="14" height="18" rx="2" fill="{p["accent"]}" opacity="0.7"/>'
    body += f'<rect x="{w * 0.08}" y="{h * 0.6}" width="{w * 0.84}" height="{h * 0.32}" fill="{p["wood"]}"/>'
    body += f'<rect x="{w * 0.06}" y="{h * 0.57}" width="{w * 0.88}" height="12" fill="{p["accent"]}"/>'
    body += f'<rect x="{w * 0.22}" y="{h * 0.44}" width="60" height="44" rx="4" fill="#9AA0A6"/>'
    body += f'<rect x="{w * 0.6}" y="{h * 0.47}" width="34" height="34" rx="3" fill="{p["glow"]}" opacity="0.9"/>'
    for x in (w * 0.3, w * 0.5, w * 0.7):
        body += _pendant(x, p, 30)
    return body


def _seat_scene(style: str, p: dict[str, str], w: int, h: int) -> str:
    body = _room_base(p, w, h)
    body += f'<rect x="{w * 0.36}" y="{h * 0.12}" width="{w * 0.28}" height="{h * 0.3}" fill="{p["glow"]}" stroke="{p["wood"]}" stroke-width="6"/>'
    body += f'<circle cx="{w * 0.5}" cy="{h * 0.27}" r="{h * 0.08}" fill="{p["accent"]}" opacity="0.5"/>'
    body += _table(w * 0.36, h * 0.6, p, 1.6)
    body += _chair(w * 0.2, h * 0.5, p, 1.3)
    body += f'<g transform="translate({w * 1.6} 0) scale(-1 1)">{_chair(w * 0.68, h * 0.5, p, 1.3)}</g>'
    body += f'<circle cx="{w * 0.48}" cy="{h * 0.57}" r="7" fill="#FFFFFF"/><circle cx="{w * 0.56}" cy="{h * 0.57}" r="6" fill="{p["accent"]}"/>'
    if style in ("내추럴", "빈티지", "미니멀"):
        body += _plant(w * 0.08, h * 0.72, p)
    return body


def _moodboard_scene(p: dict[str, str], w: int, h: int, guide: dict[str, Any]) -> str:
    body = f'<rect width="{w}" height="{h}" fill="{CREAM}"/>'
    swatches = [("벽", p["wall"]), ("바닥", p["floor"]), ("포인트", p["accent"]), ("가구", p["wood"])]
    sw = (w - 50) / 4
    for i, (name, color) in enumerate(swatches):
        x = 10 + i * (sw + 10)
        body += f'<rect x="{x}" y="16" width="{sw}" height="{h * 0.42}" rx="8" fill="{color}" stroke="#D6CFC3"/>'
        body += f'<text x="{x + sw / 2}" y="{h * 0.42 + 34}" text-anchor="middle" font-size="15" font-weight="700" fill="{GREEN}" {_FONT}>{name}</text>'
    y = h * 0.42 + 60
    for i, material in enumerate(guide["materials"]):
        body += (
            f'<text x="16" y="{y + i * 22}" font-size="16" fill="{GREEN}" {_FONT}>· {escape(material)}</text>'
        )
    body += f'<circle cx="{w - 50}" cy="{h - 52}" r="30" fill="{p["glow"]}"/>'
    body += f'<text x="{w - 50}" y="{h - 48}" text-anchor="middle" font-size="14" font-weight="700" fill="{GREEN}" {_FONT}>조명</text>'
    return body


def interior_images(plan: dict[str, Any], width: int = 420, height: int = 270) -> list[dict[str, str]]:
    """스타일별 인테리어 이미지 4장 (홀 전경, 카운터, 좌석, 소재 무드보드)."""
    style, business = plan["input"]["style"], plan["input"]["business_type"]
    p = mock_ai.STYLES_INFO[style]["palette"]
    guide = plan["style_guide"]
    counter = {"주점": "바 카운터", "베이커리": "진열·계산대", "한식": "카운터·배식구", "분식": "주문·포장대"}.get(business, "주문 카운터·바")
    scenes = [
        ("홀 전경", _hall_scene(style, p, width, height), f"{business} 홀 전경: 창가와 펜던트 조명 아래 테이블 배치"),
        (counter, _counter_scene(style, p, width, height), f"{counter}: 벽 선반과 {guide['materials'][-1]} 마감"),
        ("좌석 디테일", _seat_scene(style, p, width, height), "2인 좌석 디테일과 벽 장식"),
        ("소재·컬러 무드보드", _moodboard_scene(p, width, height, guide), f"색과 소재: {', '.join(guide['materials'])}"),
    ]
    return [{"title": t, "svg": _svg(width, height, body), "alt": f"{style} 스타일 {alt}"} for t, body, alt in scenes]


_SCENES = {"hall": _hall_scene, "counter": _counter_scene, "seat": _seat_scene}
# 업체 분야별 포트폴리오 그림: 주방설비는 카운터, 가구는 좌석, 나머지는 홀 전경
_CATEGORY_SCENE = {"주방설비": "counter", "가구": "seat"}


def style_cover(style: str, width: int = 420, height: int = 270, scene: str = "hall") -> str:
    """기획안 없이 스타일만으로 그리는 대표 이미지 (홈·영감 갤러리용)."""
    return _svg(width, height, _SCENES[scene](style, mock_ai.STYLES_INFO[style]["palette"], width, height))


def portfolio_image(item: dict[str, Any], category: str, width: int = 420, height: int = 250) -> str:
    """업체 포트폴리오 한 건의 일러스트. 스타일이 없는 분야(주방설비 등)는 미니멀 색으로 그린다."""
    style = item["style"] if item["style"] in mock_ai.STYLES_INFO else "미니멀"
    return style_cover(style, width, height, _CATEGORY_SCENE.get(category, "hall"))


# ---------------------------------------------------------------------------
# 사진 느낌 렌더 (원근 · 빛 · 그림자). 스타일 대표 이미지에 쓴다. 생성형 이미지 API로 바꿀 자리
# ---------------------------------------------------------------------------
def _shade(hex_color: str, factor: float) -> str:
    """색을 밝게(>1)·어둡게(<1) 바꾼다."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{max(0, min(255, round(c * factor))):02X}" for c in (r, g, b))


def _photo_scene(style: str, p: dict[str, str], w: int, h: int) -> str:
    uid = f"s{abs(hash((style, w, h))) % 10**6}"
    wall, floor, accent, wood, glow = p["wall"], p["floor"], p["accent"], p["wood"], p["glow"]
    # 원근: 뒷벽 사각형(bx0..bx1, by0..by1), 소실점은 가운데
    bx0, bx1, by0, by1 = w * 0.22, w * 0.78, h * 0.16, h * 0.62
    d = f'''<defs>
<linearGradient id="{uid}wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{_shade(wall, 0.9)}"/><stop offset="1" stop-color="{_shade(wall, 1.05)}"/></linearGradient>
<linearGradient id="{uid}side" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{_shade(wall, 0.62)}"/><stop offset="1" stop-color="{_shade(wall, 0.88)}"/></linearGradient>
<linearGradient id="{uid}sideR" x1="1" y1="0" x2="0" y2="0"><stop offset="0" stop-color="{_shade(wall, 0.7)}"/><stop offset="1" stop-color="{_shade(wall, 0.92)}"/></linearGradient>
<linearGradient id="{uid}floor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{_shade(floor, 0.82)}"/><stop offset="1" stop-color="{_shade(floor, 1.08)}"/></linearGradient>
<linearGradient id="{uid}ceil" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{_shade(wall, 0.7)}"/><stop offset="1" stop-color="{_shade(wall, 0.95)}"/></linearGradient>
<linearGradient id="{uid}sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#CFE3EE"/><stop offset="1" stop-color="#F4F1E6"/></linearGradient>
<linearGradient id="{uid}beam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFBEA" stop-opacity=".55"/><stop offset="1" stop-color="#FFFBEA" stop-opacity="0"/></linearGradient>
<radialGradient id="{uid}glow"><stop offset="0" stop-color="{glow}" stop-opacity=".95"/><stop offset="1" stop-color="{glow}" stop-opacity="0"/></radialGradient>
<radialGradient id="{uid}vig" cx=".5" cy=".5" r=".75"><stop offset=".6" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".35"/></radialGradient>
<filter id="{uid}blur"><feGaussianBlur stdDeviation="{w * 0.012:.1f}"/></filter>
<filter id="{uid}soft"><feGaussianBlur stdDeviation="2"/></filter>
</defs>'''
    # 방: 천장 · 좌우 벽 · 바닥 · 뒷벽
    body = d
    body += f'<polygon points="0,0 {w},0 {bx1},{by0} {bx0},{by0}" fill="url(#{uid}ceil)"/>'
    body += f'<polygon points="0,0 {bx0},{by0} {bx0},{by1} 0,{h}" fill="url(#{uid}side)"/>'
    body += f'<polygon points="{w},0 {bx1},{by0} {bx1},{by1} {w},{h}" fill="url(#{uid}sideR)"/>'
    body += f'<polygon points="0,{h} {bx0},{by1} {bx1},{by1} {w},{h}" fill="url(#{uid}floor)"/>'
    body += f'<rect x="{bx0}" y="{by0}" width="{bx1 - bx0}" height="{by1 - by0}" fill="url(#{uid}wall)"/>'
    # 바닥 결: 마루·타일 줄을 소실점으로 모은다
    vx = w / 2
    for i in range(1, 12):
        x = i * w / 12
        bxp = bx0 + (bx1 - bx0) * i / 12
        body += f'<line x1="{bxp:.1f}" y1="{by1:.1f}" x2="{x:.1f}" y2="{h}" stroke="{_shade(floor, 0.75)}" stroke-width="1" opacity=".45"/>'
    for t in (0.18, 0.4, 0.68):
        y = by1 + (h - by1) * t
        body += f'<line x1="0" y1="{y:.1f}" x2="{w}" y2="{y:.1f}" stroke="{_shade(floor, 0.8)}" stroke-width="1" opacity=".25"/>'
    # 스타일별 벽 마감
    if style == "인더스트리얼":
        for r in range(9):
            y = by0 + r * (by1 - by0) / 9
            off = 0 if r % 2 else (bx1 - bx0) / 14
            for c in range(8):
                x = bx0 + off + c * (bx1 - bx0) / 7
                body += f'<rect x="{x:.1f}" y="{y:.1f}" width="{(bx1 - bx0) / 7 - 3:.1f}" height="{(by1 - by0) / 9 - 3:.1f}" fill="{_shade(accent, 0.85 + (r * c % 3) * 0.06)}" opacity=".55"/>'
        body += f'<line x1="0" y1="{h * 0.05}" x2="{w}" y2="{h * 0.05}" stroke="#2B2B2B" stroke-width="6"/>'
    elif style in ("빈티지", "복고"):
        body += f'<rect x="{bx0}" y="{by0 + (by1 - by0) * 0.62}" width="{bx1 - bx0}" height="{(by1 - by0) * 0.38}" fill="{wood}" opacity=".85"/>'
        for i in range(14):
            x = bx0 + i * (bx1 - bx0) / 14
            body += f'<line x1="{x:.1f}" y1="{by0 + (by1 - by0) * 0.62:.1f}" x2="{x:.1f}" y2="{by1}" stroke="{_shade(wood, 0.7)}" stroke-width="1.5"/>'
    elif style in ("내추럴", "캐주얼"):
        for i in range(10):
            x = bx1 - (bx1 - bx0) * 0.32 + i * (bx1 - bx0) * 0.032
            body += f'<rect x="{x:.1f}" y="{by0}" width="{(bx1 - bx0) * 0.026:.1f}" height="{by1 - by0}" fill="{_shade(wood, 0.9 + (i % 3) * 0.06)}"/>'
    elif style == "모던":
        body += f'<rect x="{bx0}" y="{by0}" width="{bx1 - bx0}" height="{by1 - by0}" fill="{_shade(wall, 1.15)}" opacity=".35"/>'
        body += f'<line x1="{bx0}" y1="{by0 + 6}" x2="{bx1}" y2="{by0 + 6}" stroke="{glow}" stroke-width="3" filter="url(#{uid}soft)"/>'
    # 창과 들어오는 빛
    wx0, wx1, wy0, wy1 = bx0 + (bx1 - bx0) * 0.08, bx0 + (bx1 - bx0) * 0.52, by0 + (by1 - by0) * 0.12, by0 + (by1 - by0) * 0.78
    body += f'<rect x="{wx0}" y="{wy0}" width="{wx1 - wx0}" height="{wy1 - wy0}" fill="url(#{uid}sky)"/>'
    body += f'<rect x="{wx0 + 8}" y="{wy0 + (wy1 - wy0) * 0.55}" width="{(wx1 - wx0) * 0.5}" height="{(wy1 - wy0) * 0.45}" fill="#9DB59A" opacity=".55" filter="url(#{uid}soft)"/>'
    frame = "#1E1E1E" if style in ("미니멀", "인더스트리얼", "모던") else _shade(wood, 0.75)
    body += f'<rect x="{wx0}" y="{wy0}" width="{wx1 - wx0}" height="{wy1 - wy0}" fill="none" stroke="{frame}" stroke-width="5"/>'
    body += f'<line x1="{(wx0 + wx1) / 2}" y1="{wy0}" x2="{(wx0 + wx1) / 2}" y2="{wy1}" stroke="{frame}" stroke-width="3"/>'
    body += (f'<polygon points="{wx0},{wy1} {wx1},{wy1} {wx1 + w * 0.12},{h} {wx0 - w * 0.18},{h}" '
             f'fill="url(#{uid}beam)" filter="url(#{uid}blur)"/>')
    # 펜던트 조명 (빛 번짐 포함)
    for i, fx in enumerate((0.34, 0.5, 0.66)):
        x, drop = w * fx, h * (0.2 + 0.03 * (i % 2))
        body += f'<line x1="{x}" y1="{h * 0.02 + abs(fx - 0.5) * h * 0.1}" x2="{x}" y2="{drop}" stroke="#222" stroke-width="1.2"/>'
        body += f'<circle cx="{x}" cy="{drop + h * 0.03}" r="{w * 0.09}" fill="url(#{uid}glow)"/>'
        body += f'<path d="M{x - w * 0.025},{drop + h * 0.03} Q{x},{drop - h * 0.01} {x + w * 0.025},{drop + h * 0.03} Z" fill="{accent if style != "미니멀" else "#1E1E1E"}"/>'
        body += f'<ellipse cx="{x}" cy="{drop + h * 0.032}" rx="{w * 0.014}" ry="{h * 0.007}" fill="#FFF8E1"/>'
    # 테이블·의자 (앞쪽일수록 크게, 바닥 그림자)
    for fx, fy, s in ((0.3, 0.72, 0.8), (0.62, 0.72, 0.8), (0.2, 0.9, 1.15), (0.72, 0.9, 1.15)):
        x, y, tw = w * fx, h * fy, w * 0.13 * s
        body += f'<ellipse cx="{x}" cy="{y + h * 0.008}" rx="{tw * 0.75}" ry="{tw * 0.14}" fill="#000" opacity=".22" filter="url(#{uid}soft)"/>'
        for cx in (x - tw * 0.62, x + tw * 0.62):  # 의자
            body += f'<rect x="{cx - tw * 0.13}" y="{y - tw * 0.55}" width="{tw * 0.26}" height="{tw * 0.36}" rx="{tw * 0.04}" fill="{_shade(accent, 0.9)}"/>'
            body += f'<rect x="{cx - tw * 0.16}" y="{y - tw * 0.22}" width="{tw * 0.32}" height="{tw * 0.07}" fill="{_shade(accent, 1.1)}"/>'
            body += f'<line x1="{cx - tw * 0.12}" y1="{y - tw * 0.15}" x2="{cx - tw * 0.14}" y2="{y}" stroke="{_shade(accent, 0.6)}" stroke-width="{max(1.5, tw * 0.025):.1f}"/>'
            body += f'<line x1="{cx + tw * 0.12}" y1="{y - tw * 0.15}" x2="{cx + tw * 0.14}" y2="{y}" stroke="{_shade(accent, 0.6)}" stroke-width="{max(1.5, tw * 0.025):.1f}"/>'
        top = "#EDE9E2" if style == "모던" else wood
        body += f'<ellipse cx="{x}" cy="{y - tw * 0.38}" rx="{tw * 0.5}" ry="{tw * 0.12}" fill="{_shade(top, 1.08)}"/>'
        body += f'<ellipse cx="{x}" cy="{y - tw * 0.36}" rx="{tw * 0.5}" ry="{tw * 0.12}" fill="none" stroke="{_shade(top, 0.75)}" stroke-width="1.5"/>'
        body += f'<rect x="{x - tw * 0.03}" y="{y - tw * 0.36}" width="{tw * 0.06}" height="{tw * 0.36}" fill="{_shade(top, 0.6)}"/>'
        body += f'<circle cx="{x - tw * 0.12}" cy="{y - tw * 0.42}" r="{tw * 0.05}" fill="#FFFFFF"/>'
    # 화분
    if style in ("내추럴", "캐주얼", "빈티지", "복고", "미니멀"):
        px, py = w * 0.9, h * 0.86
        body += f'<ellipse cx="{px}" cy="{py + 4}" rx="{w * 0.04}" ry="{h * 0.012}" fill="#000" opacity=".25" filter="url(#{uid}soft)"/>'
        body += f'<path d="M{px - w * 0.03},{py - h * 0.08} L{px + w * 0.03},{py - h * 0.08} L{px + w * 0.024},{py} L{px - w * 0.024},{py} Z" fill="{_shade(wood, 0.85) if style != "미니멀" else "#E8E6E1"}"/>'
        for a, l in ((-35, 0.2), (-10, 0.26), (15, 0.24), (40, 0.18), (-55, 0.14)):
            body += (f'<ellipse cx="{px}" cy="{py - h * 0.08 - h * l / 2}" rx="{w * 0.014}" ry="{h * l / 2}" '
                     f'fill="{"#4F6B3F" if a % 2 else "#6C8A52"}" transform="rotate({a} {px} {py - h * 0.08})"/>')
    # 비네팅 + 살짝 따뜻한 색감 (사진 느낌)
    body += f'<rect width="{w}" height="{h}" fill="{glow}" opacity=".06"/>'
    body += f'<rect width="{w}" height="{h}" fill="url(#{uid}vig)"/>'
    return body


_SCENES["hall"] = _photo_scene


# 스타일 참고 사진 (assets/styles/*.jpg). 고객이 준 참고 이미지를 잘라 쓴다. 저작권이 확인된 사진으로 파일만 바꾸면 된다
STYLE_PHOTOS = {"모던": "modern", "미니멀": "minimal", "캐주얼": "casual", "내추럴": "natural",
                "빈티지": "vintage", "인더스트리얼": "industrial", "앤티크": "antique", "복고": "retro"}


def style_image(style: str, labeled: bool = False) -> str:
    """스타일 대표 이미지: 사진이 있으면 사진 경로(labeled=True면 이름 띠가 들어간 사진), 없으면 일러스트."""
    name = STYLE_PHOTOS.get(style)
    path = ASSETS / "styles" / f"{name}{'_label' if labeled else ''}.jpg"
    return str(path) if name and path.exists() else style_cover(style)
