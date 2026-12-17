"""Google Places 검색·지역 확인·키 처리 테스트 (오프라인: Google 응답을 흉내 낸다).

실제 API 테스트는 test_recommender.py의 LiveGoogleTest (FOORLY_LIVE_GOOGLE=1).
"""

import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import google_map  # noqa: E402
import google_places as gp  # noqa: E402
import recommender  # noqa: E402
import regions  # noqa: E402

TOP_LEVEL = (
    "서울특별시", "부산광역시", "대구광역시", "인천광역시", "광주광역시", "대전광역시", "울산광역시",
    "세종특별자치시", "경기도", "강원특별자치도", "충청북도", "충청남도", "전북특별자치도", "전라남도",
    "경상북도", "경상남도", "제주특별자치도",
)
SECRETS = {"GOOGLE_MAPS_API_KEY": "server-secret-key", "GOOGLE_MAPS_BROWSER_KEY": "browser-key"}


def component(name, *types):
    return {"longText": name, "types": list(types)}


def political(name, comps, lat=37.5, lng=127.0):
    return {"displayName": {"text": name}, "types": ["sublocality_level_1", "political"], "formattedAddress": name,
            "location": {"latitude": lat, "longitude": lng}, "addressComponents": comps,
            "viewport": {"low": {"latitude": lat - 0.05, "longitude": lng - 0.05},
                         "high": {"latitude": lat + 0.05, "longitude": lng + 0.05}}}


GANGNAM_COMPS = [component("강남구", "sublocality_level_1", "political"),
                 component("서울특별시", "administrative_area_level_1", "political"), component("대한민국", "country")]


class RegionNamesTest(unittest.TestCase):
    def test_all_17_top_level_names(self):
        for name in TOP_LEVEL:
            with self.subTest(name=name):
                self.assertTrue(regions.looks_like_region(name))
                self.assertIn(regions.canon(name), regions.TOP_LEVEL_REGIONS)
                self.assertFalse(regions.needs_parent(name))

    def test_find_location(self):
        self.assertIsNone(regions.find_location("카페에 어울리는 인테리어 업체를 찾고 있어요."))
        self.assertEqual(regions.find_location("경기도 성남시 분당구 정자동 인테리어 업체 추천"), "경기도 성남시 분당구 정자동")
        self.assertEqual(regions.find_location("세종특별자치시 조치원읍 주방 설비 업체 추천"), "세종특별자치시 조치원읍")
        self.assertEqual(regions.find_location("서울 강남구에서 20평 모던 카페"), "서울 강남구")
        self.assertEqual(regions.find_location("서울 성동구 성수동1가 인테리어"), "서울 성동구 성수동1가")
        self.assertEqual(regions.find_location("제주시 애월읍 애월리 업체"), "제주시 애월읍 애월리")
        self.assertEqual(regions.find_location("강남역 근처 업체"), "강남역")
        self.assertEqual(regions.find_location("in Gangnam, Seoul please"), "Gangnam, Seoul")

    def test_city_names_with_other_meanings(self):
        not_places = ["예산 이천만 원", "예산 사천만 원", "구리 조명으로 해줘", "공주 풍 인테리어", "예산 이천 만 원"]
        places_ = {"이천 카페 인테리어 업체": "이천", "사천 업체 추천해줘": "사천", "구리시 업체": "구리시",
                   "공주 카페 업체": "공주", "구리 인창동 인테리어": "구리 인창동", "이천에서 조명 업체": "이천"}
        for text in not_places:
            with self.subTest(text=text):
                self.assertIsNone(regions.find_location(text))
        for text, want in places_.items():
            with self.subTest(text=text):
                self.assertEqual(regions.find_location(text), want)

    def test_location_and_budget_in_one_sentence(self):
        import ai_requirements as reqs
        r = reqs.analyze("이천에서 예산 이천만 원으로 카페")
        self.assertEqual((r["location"], r["budget_manwon"]), ("이천", 2000))
        self.assertEqual(regions.normalize(r["location"]), "경기도 이천시")

    def test_ordinary_words_are_not_places(self):
        for text in ("다시 추천해줘", "역시 좋네요", "혹시 업체 추천해줘", "전문가 추천해줘", "평면도 보여줘", "Google 지도 열어줘",
                     "도면 있는 업체", "잠시 기다려", "화면 보여줘", "거리 가까운 업체", "지역 업체 추천해줘",
                     "냉면 가게 인테리어 업체", "가구 업체 추천"):
            with self.subTest(text=text):
                self.assertIsNone(regions.find_location(text))

    def test_all_82_counties(self):
        self.assertEqual(sum(len(names) for names in regions.COUNTIES.values()), 82)
        self.assertEqual(regions.COUNTY_PROVINCES["고성군"], ("강원", "경남"))
        self.assertEqual(regions.COUNTY_PROVINCES["군위군"], ("대구",))
        for province, names in regions.COUNTIES.items():
            for name in names:
                with self.subTest(county=name):
                    self.assertEqual(regions.county_of(name), f"{name}군")
                    if name != "고성":
                        self.assertEqual(regions.normalize(f"{name}군"), f"{regions._PROVINCE_NAME[province]} {name}군")

    def test_yesan_is_money_unless_clearly_a_place(self):
        for text in ("예산 3천만 원 카페 업체 추천해줘", "예산에서 남는 돈", "예산에 맞는 업체 추천해줘"):
            with self.subTest(text=text):
                self.assertIsNone(regions.find_location(text))
        self.assertEqual(regions.find_location("예산군 카페 업체"), "예산군")
        self.assertEqual(regions.find_location("충남 예산 인테리어 업체"), "충남 예산")
        self.assertEqual(regions.find_location("예산읍 카페 업체"), "예산읍")
        self.assertEqual(regions.normalize("충남 예산"), "충남 예산군")
        self.assertEqual(regions.normalize("예산읍"), "충청남도 예산군 예산읍")
        import ai_requirements as reqs
        self.assertEqual(reqs.analyze("예산 3천만 원 카페 업체 추천해줘")["budget_manwon"], 3000)

    def test_county_names_with_other_meanings(self):
        for text in ("음성으로 입력할게", "목표 달성", "방음 강화", "영광이에요", "장수하는 가게"):
            with self.subTest(text=text):
                self.assertIsNone(regions.find_location(text))

    def test_bare_county_names_search_directly(self):
        self.assertEqual(regions.find_location("양평 카페 인테리어 업체 추천해줘"), "양평")
        self.assertEqual(regions.find_location("홍성 업체 추천해줘"), "홍성")
        self.assertEqual(regions.normalize("양평"), "경기도 양평군")
        self.assertEqual(regions.normalize("홍성"), "충청남도 홍성군")
        self.assertEqual(regions.find_location("양평군 카페 업체"), "양평군")
        for text in ("양평", "홍성"):
            with self.subTest(text=text), patch("recommender.gp.resolve_location", return_value={"label": "ok"}) as resolve:
                recommender.resolve(text)
                resolve.assert_called_once_with(regions.normalize(text))

    def test_goseong_asks_which_province(self):
        for text in ("고성", "고성군"):
            with self.subTest(text=text), self.assertRaises(gp.LocationError) as caught:
                recommender.resolve(text)
            self.assertEqual(caught.exception.suggestions, ["강원특별자치도 고성군", "경상남도 고성군"])
        self.assertEqual(regions.find_location("고성 카페 업체 추천해줘"), "고성")
        for text, want in (("강원 고성", "강원 고성군"), ("경남 고성", "경남 고성군")):
            with self.subTest(text=text), patch("recommender.gp.resolve_location", return_value={"label": "ok"}) as resolve:
                recommender.resolve(text)
                resolve.assert_called_once_with(want)
        self.assertEqual(regions.find_location("강원 고성 인테리어 업체"), "강원 고성")

    def test_chat_uses_the_same_parser(self):
        import backend
        for text in ("구리 조명으로 해줘", "이천에서 예산 이천만 원으로 카페", "혹시 업체 추천해줘", "예산에 맞는 업체 추천해줘",
                     "음성으로 입력할게", "양평 카페 인테리어 업체 추천해줘", "홍성 업체 추천해줘", "충남 예산 인테리어 업체"):
            with self.subTest(text=text):
                self.assertEqual(backend._region_in(text) or None, regions.find_location(text))

    def test_district_or_dong_alone_needs_province(self):
        for text in ("강남구", "중구", "정자동", "분당구 정자동", "애월읍"):
            with self.subTest(text=text):
                self.assertTrue(regions.needs_parent(text))
        for text in ("서울 강남구", "제주시", "성남시 분당구", "제주 애월읍", "강남역", "Gangnam, Seoul", "세종"):
            with self.subTest(text=text):
                self.assertFalse(regions.needs_parent(text))

    def test_every_listed_city_is_recognised_with_its_province(self):
        for province, cities in regions.CITIES.items():
            for city in cities:
                with self.subTest(city=city):
                    if city in regions.SHARED_NAMES:  # 광주: 광역시와 겹쳐 따로 확인
                        continue
                    self.assertTrue(regions.looks_like_region(city))
                    self.assertFalse(regions.needs_parent(city))
                    if city != "제주":  # '제주'는 제주특별자치도 전체
                        self.assertEqual(regions.normalize(city).split()[-1], f"{city}시")
                        self.assertEqual(regions.canon(regions.normalize(city).split()[0]), province)
        self.assertEqual(sum(len(c) for c in regions.CITIES.values()), 77)
        self.assertEqual(regions.SPECIAL_CITIES, ("수원", "용인", "고양", "화성", "창원"))

    def test_city_with_district_keeps_the_city(self):
        self.assertEqual(regions.normalize("수원 영통구"), "경기도 수원시 영통구")
        self.assertEqual(regions.normalize("창원 성산구"), "경상남도 창원시 성산구")
        self.assertFalse(regions.needs_parent(regions.normalize("수원 영통구")))
        self.assertEqual(regions.normalize("경기 수원시"), "경기 수원시")  # 이미 도가 있으면 그대로

    def test_requests_find_city_names(self):
        import ai_requirements as reqs
        self.assertEqual(reqs.analyze("수원 카페 인테리어 업체 추천해줘")["location"], "수원")
        self.assertEqual(reqs.analyze("포항에서 조명 업체")["location"], "포항")

    def test_gwangju_alone_is_ambiguous(self):
        with patch("google_places.resolve_location") as resolve:
            with self.assertRaises(gp.LocationError) as caught:
                recommender.resolve("광주")
        resolve.assert_not_called()
        self.assertEqual(caught.exception.suggestions, ["광주광역시", "경기도 광주시"])
        self.assertEqual(regions.normalize("경기 광주"), "경기 광주시")
        self.assertEqual(regions.normalize("광주광역시 동구"), "광주광역시 동구")

    def test_recommender_asks_before_calling_google(self):
        with patch("google_places.resolve_location") as resolve:
            with self.assertRaises(gp.LocationError) as caught:
                recommender.resolve("중구")
        resolve.assert_not_called()
        self.assertIn("시·도를 함께", str(caught.exception))


class KeyHandlingTest(unittest.TestCase):
    def test_keys_come_from_st_secrets(self):
        with patch("streamlit.secrets", SECRETS):
            self.assertTrue(gp.enabled())
            self.assertEqual(gp.browser_key(), "browser-key")

    def test_missing_keys_return_none_without_crashing(self):
        with patch("streamlit.secrets", {}):
            self.assertFalse(gp.enabled())
            self.assertIsNone(gp.browser_key())

    def test_browser_key_never_falls_back_to_server_key(self):
        with patch("streamlit.secrets", {"GOOGLE_MAPS_API_KEY": "server-secret-key"}):
            self.assertIsNone(gp.browser_key())

    def test_map_component_never_receives_server_key(self):
        business = {"place_id": "p1", "name": "업체", "address": "서울", "latitude": 37.5, "longitude": 127.0,
                    "rating": None, "review_count": None, "maps_url": None}
        with patch("streamlit.secrets", SECRETS), patch("google_map._GOOGLE_MAP") as rendered:
            google_map.render([business], "p1", lambda: None)
        sent = json.dumps(rendered.call_args.kwargs["data"], ensure_ascii=False)
        self.assertIn("browser-key", sent)
        self.assertNotIn("server-secret-key", sent)

    def test_server_key_goes_in_header_not_url(self):
        response = io.BytesIO(json.dumps({"places": []}).encode())
        with patch("streamlit.secrets", SECRETS), patch("google_places.urllib.request.urlopen", return_value=response) as urlopen:
            gp._post({"textQuery": "x"}, "places.id")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("X-goog-api-key"), "server-secret-key")
        self.assertNotIn("server-secret-key", request.full_url)


class ErrorTest(unittest.TestCase):
    def test_no_key_is_a_clear_error(self):
        with patch("streamlit.secrets", {}):
            with self.assertRaisesRegex(RuntimeError, "GOOGLE_MAPS_API_KEY"):
                gp._post({"textQuery": "x"}, "places.id")

    def test_http_errors_become_messages(self):
        for code, text in ((429, "요청 한도"), (403, "HTTP 403")):
            error = urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b'{"error": {"message": "m"}}'))
            with self.subTest(code=code), patch("streamlit.secrets", SECRETS), \
                    patch("google_places.urllib.request.urlopen", side_effect=error):
                with self.assertRaisesRegex(RuntimeError, text):
                    gp._post({"textQuery": "x"}, "places.id")

    def test_timeout_becomes_message(self):
        with patch("streamlit.secrets", SECRETS), patch("google_places.urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaisesRegex(RuntimeError, "늦어요"):
                gp._post({"textQuery": "x"}, "places.id")

    def test_page_errors_are_shown_as_replies(self):
        with patch("recommender.resolve", side_effect=RuntimeError("Google Places 요청 한도를 넘었어요")):
            reply, _, result = recommender.handle("서울 강남구 인테리어 업체", None)
        self.assertIn("요청 한도", reply)
        self.assertEqual(result, [])


class LocationTest(unittest.TestCase):
    def setUp(self):
        gp._resolve_cached.cache_clear()

    def test_political_result_gives_parts_viewport_and_center(self):
        with patch("google_places._post", return_value={"places": [political("강남구", GANGNAM_COMPS, 37.49, 127.06)]}):
            loc = gp.resolve_location("서울 강남구")
        self.assertEqual(loc["parts"], ["강남구", "서울"])
        self.assertEqual(loc["label"], "서울특별시 강남구")
        self.assertEqual((loc["latitude"], loc["longitude"]), (37.49, 127.06))
        self.assertIn("low", loc["viewport"])

    def test_two_different_places_are_ambiguous(self):
        other = [component("광주시", "locality", "political"), component("경기도", "administrative_area_level_1", "political")]
        city = [component("광주광역시", "administrative_area_level_1", "political")]
        with patch("google_places._post", return_value={"places": [political("광주광역시", city), political("광주시", other)]}):
            with self.assertRaises(gp.LocationError) as caught:
                gp.resolve_location("광주")
        self.assertEqual(caught.exception.kind, "ambiguous")

    def test_landmark_uses_its_district(self):
        station = {"displayName": {"text": "강남역"}, "types": ["subway_station"], "location": {"latitude": 37.498, "longitude": 127.028},
                   "addressComponents": [component("역삼동", "sublocality_level_2", "political"), *GANGNAM_COMPS]}
        with patch("google_places._post", return_value={"places": [station]}):
            loc = gp.resolve_location("강남역")
        self.assertEqual(loc["parts"], ["강남구", "서울"])
        self.assertIn("강남역", loc["source"])

    def test_nothing_found_stops_with_message(self):
        with patch("google_places._post", return_value={}):
            with self.assertRaises(gp.LocationError):
                gp.resolve_location("없는동네시")

    def test_neighbouring_districts_are_rejected(self):
        location = {"parts": ["강남구", "서울"]}
        self.assertTrue(gp.in_location({"admin_parts": ["역삼동", "강남구", "서울"]}, location))
        self.assertFalse(gp.in_location({"admin_parts": ["서초구", "서울"]}, location))
        self.assertFalse(gp.in_location({"admin_parts": ["강남구", "부산"]}, location))
        self.assertFalse(gp.in_location({"admin_parts": []}, location))


class SearchRequestTest(unittest.TestCase):
    location = {"parts": ["강남구", "서울"], "latitude": 37.5, "longitude": 127.0,
                "viewport": {"low": {"latitude": 37.4, "longitude": 126.9}, "high": {"latitude": 37.6, "longitude": 127.1}}}

    def test_search_is_restricted_to_viewport_and_follows_pages(self):
        raw = {"id": "a", "displayName": {"text": "업체"}, "location": {"latitude": 37.5, "longitude": 127.0}}
        pages = [{"places": [raw], "nextPageToken": "T2"}, {"places": [{**raw, "id": "b"}]}]
        with patch("google_places._post", side_effect=pages) as post:
            found, token, count = gp.search_text("서울 강남구 인테리어", self.location, max_pages=3)
        first, second = post.call_args_list[0].args[0], post.call_args_list[1].args[0]
        self.assertEqual(first["locationRestriction"], {"rectangle": self.location["viewport"]})
        self.assertEqual((first["languageCode"], first["regionCode"]), ("ko", "KR"))
        self.assertEqual(second["pageToken"], "T2")
        self.assertEqual(([b["place_id"] for b in found], token, count), (["a", "b"], None, 2))
        self.assertTrue(all(f.startswith("places.") or f == "nextPageToken" for f in post.call_args_list[0].args[1].split(",")))


if __name__ == "__main__":
    unittest.main()
