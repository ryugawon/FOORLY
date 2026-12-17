"""Google Maps JavaScript 지도 (번호 마커 01~04, 정보 창, 카드↔마커 동기화).

브라우저에는 GOOGLE_MAPS_BROWSER_KEY(HTTP 리퍼러로 제한한 별도 키)만 보낸다. 서버 키는 쓰지 않는다.
"""

from collections.abc import Callable
from typing import Any

import streamlit as st

import google_places as gp

_HTML = """
<section class="gmap-shell" aria-label="추천 업체 위치 지도">
  <div class="gmap-canvas" role="application" aria-label="추천 업체 위치 지도"></div>
  <p class="gmap-status" aria-live="polite"></p>
</section>
"""

_CSS = """
.gmap-shell { overflow: hidden; border: 1px solid var(--st-border-color); border-radius: 1rem;
  background: var(--st-secondary-background-color); }
.gmap-canvas { width: 100%; height: 560px; }
.gmap-status { margin: 0; padding: .5rem .85rem; color: var(--st-gray-text-color); font: 500 .9rem var(--st-font); }
@media (max-width: 680px) { .gmap-canvas { height: 400px; } }
"""

_JS = """
export default function(component) {
  const { data, parentElement, setTriggerValue } = component;
  const canvas = parentElement.querySelector(".gmap-canvas");
  const status = parentElement.querySelector(".gmap-status");
  if (!canvas || !status) return;
  if (!data.browserKey) {
    status.textContent = "지도를 표시하려면 GOOGLE_MAPS_BROWSER_KEY(브라우저용 키)를 설정해 주세요.";
    return;
  }
  const places = Array.isArray(data.places) ? data.places : [];

  const load = (key) => {
    if (window.google && window.google.maps && window.google.maps.Map) return Promise.resolve(window.google);
    if (!window.__foorlyGmapsPromise) {
      window.__foorlyGmapsPromise = new Promise((resolve, reject) => {
        window.__foorlyGmapsReady = () => resolve(window.google);
        window.gm_authFailure = () => {
          status.textContent = "Google 지도 키 인증에 실패했어요. 브라우저 키의 Maps JavaScript API 사용 설정과 허용 도메인을 확인해 주세요.";
        };
        const s = document.createElement("script");
        s.src = "https://maps.googleapis.com/maps/api/js?key=" + encodeURIComponent(key) +
                "&language=ko&region=KR&loading=async&callback=__foorlyGmapsReady";
        s.async = true;
        s.onerror = () => reject(new Error("Google 지도 스크립트를 불러오지 못했어요."));
        document.head.appendChild(s);
      });
    }
    return window.__foorlyGmapsPromise;
  };

  const link = (label, href) => {
    const a = document.createElement("a");
    a.textContent = label; a.href = href; a.target = "_blank"; a.rel = "noopener";
    a.style.cssText = "margin-right:10px;color:#26392F;font-weight:600";
    return a;
  };
  const infoContent = (p) => {
    const box = document.createElement("div");
    box.style.cssText = "font:14px/1.5 sans-serif;max-width:260px;color:#1f2a24";
    const title = document.createElement("strong");
    title.textContent = p.number + ". " + p.name;
    const addr = document.createElement("div");
    addr.textContent = p.address || "";
    box.append(title, addr);
    if (p.rating) {
      const r = document.createElement("div");
      r.textContent = "Google 평점 " + p.rating + (p.review_count ? " (리뷰 " + p.review_count + "개)" : "");
      box.append(r);
    }
    const links = document.createElement("div");
    links.style.marginTop = "6px";
    if (p.maps_url) links.append(link("Google 지도", p.maps_url));
    if (p.directions_url) links.append(link("길찾기", p.directions_url));
    box.append(links);
    return box;
  };

  status.textContent = "Google 지도를 불러오는 중이에요.";
  load(data.browserKey).then((google) => {
    if (!canvas.__map) {
      canvas.__map = new google.maps.Map(canvas, { center: { lat: 37.5665, lng: 126.978 }, zoom: 12,
        mapTypeControl: false, streetViewControl: false, fullscreenControl: true });
      canvas.__info = new google.maps.InfoWindow();
      canvas.__markers = {};
    }
    const map = canvas.__map, info = canvas.__info;
    Object.values(canvas.__markers).forEach((m) => m.setMap(null));
    canvas.__markers = {};
    const bounds = new google.maps.LatLngBounds();
    places.forEach((p) => {
      const position = { lat: Number(p.latitude), lng: Number(p.longitude) };
      const selected = String(p.place_id) === String(data.selectedId || "");
      const marker = new google.maps.Marker({
        map, position, title: p.number + ". " + p.name, zIndex: selected ? 1000 : 10,
        label: { text: p.number, color: "#ffffff", fontWeight: "700", fontSize: "13px" },
        icon: { path: google.maps.SymbolPath.CIRCLE, scale: selected ? 19 : 16, fillOpacity: 1,
                fillColor: selected ? "#A68A6D" : "#26392F", strokeColor: "#ffffff", strokeWeight: 2 },
      });
      marker.addListener("click", () => {
        info.setContent(infoContent(p));
        info.open({ map, anchor: marker });
        setTriggerValue("marker_clicked", String(p.place_id));
      });
      canvas.__markers[p.place_id] = marker;
      bounds.extend(position);
    });
    const datasetKey = places.map((p) => p.place_id).join("|");
    const selectedId = String(data.selectedId || "");
    if (places.length && canvas.__datasetKey !== datasetKey) {
      if (places.length > 1) map.fitBounds(bounds, 60);
      else { map.setCenter(bounds.getCenter()); map.setZoom(16); }
    }
    const chosen = places.find((p) => String(p.place_id) === selectedId);
    if (chosen && (canvas.__selectedId !== selectedId || canvas.__datasetKey !== datasetKey)) {
      const marker = canvas.__markers[chosen.place_id];
      map.panTo(marker.getPosition());
      info.setContent(infoContent(chosen));
      info.open({ map, anchor: marker });
    }
    canvas.__datasetKey = datasetKey;
    canvas.__selectedId = selectedId;
    window.__foorlyGmapState = { markers: places.map((p) => p.number), selected: selectedId,
      center: map.getCenter() && map.getCenter().toJSON() };
    status.textContent = places.length
      ? "번호 마커를 누르면 같은 번호 카드가 강조돼요."
      : "추천 업체가 생기면 지도에 표시돼요.";
  }).catch((e) => { status.textContent = e.message || "Google 지도를 불러오지 못했어요."; });
}
"""

_GOOGLE_MAP = st.components.v2.component("foorly_google_map", html=_HTML, css=_CSS, js=_JS)


def render(businesses: list[dict[str, Any]], selected_id: str | None, on_marker: Callable[[], None],
           key: str = "foorly_google_map") -> Any:
    """추천 업체를 번호 마커로 띄운다. 브라우저 키만 넘기고, 업체는 화면에 필요한 값만 보낸다."""
    data = [{
        "number": f"{i:02d}", "place_id": b["place_id"], "name": b["name"], "address": b["address"],
        "latitude": b["latitude"], "longitude": b["longitude"], "rating": b.get("rating"),
        "review_count": b.get("review_count"), "maps_url": gp.maps_url(b), "directions_url": gp.directions_url(b),
    } for i, b in enumerate(businesses, 1)]
    return _GOOGLE_MAP(key=key, data={"places": data, "selectedId": selected_id, "browserKey": gp.browser_key()},
                       width="stretch", height=610, on_marker_clicked_change=on_marker)
