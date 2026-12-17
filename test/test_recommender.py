"""AI 업체 추천(Google Places) 테스트.

오프라인 테스트는 Google 응답을 흉내 낸다. 실제 API 테스트는 FOORLY_LIVE_GOOGLE=1 일 때만 돈다.
"""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ai_requirements as reqs  # noqa: E402
import google_places as gp  # noqa: E402
import recommender  # noqa: E402

GANGNAM = {"parts": ["강남구", "서울"], "label": "서울특별시 강남구", "latitude": 37.4966, "longitude": 127.0629,
           "viewport": {"low": {"latitude": 37.45, "longitude": 127.0}, "high": {"latitude": 37.53, "longitude": 127.12}},
           "source": "test", "query": "서울 강남구"}


def biz(pid, name, parts=("강남구", "서울"), types=("general_contractor",), rating=None, count=None, **extra):
    return {"place_id": pid, "name": name, "address": f"서울특별시 강남구 {pid}", "latitude": 37.5, "longitude": 127.03,
            "rating": rating, "review_count": count, "phone": None, "phone_international": None, "website": None,
            "maps_url": f"https://maps.google.com/?cid={pid}", "category": extra.pop("category", "종합 건설업자"),
            "primary_type": types[0], "types": list(types), "status": "OPERATIONAL", "summary": None,
            "price_level": None, "reviews": [], "admin_parts": list(parts), **extra}


class RequirementTest(unittest.TestCase):
    def test_korean_request(self):
        r = reqs.analyze("서울 강남구에서 20평 모던 카페 인테리어 업체 4곳 추천해줘, 예산 5천만 원")
        self.assertEqual((r["location"], r["category"], r["business_type"], r["size_pyeong"], r["budget_manwon"], r["style"]),
                         ("서울 강남구", "인테리어", "카페", 20, 5000, "모던"))

    def test_english_request(self):
        r = reqs.analyze("Recommend 4 interior design companies in Gangnam, Seoul that specialize in "
                         "modern cafe interiors for a 20-pyeong space.")
        self.assertEqual((r["location"], r["category"], r["business_type"], r["size_pyeong"], r["style"]),
                         ("Gangnam, Seoul", "인테리어", "카페", 20, "모던"))
        self.assertEqual(r["specifics"], ["modern cafe interiors"])

    def test_unsaid_values_stay_none(self):
        r = reqs.analyze("부산 해운대구 주방설비 업체")
        self.assertIsNone(r["budget_manwon"])
        self.assertIsNone(r["size_pyeong"])
        self.assertIsNone(r["style"])

    def test_common_words_are_not_places(self):
        self.assertEqual(reqs.analyze("대구 수성구 가구 업체")["location"], "대구 수성구")

    def test_followups(self):
        self.assertEqual(reqs.followup("3번 바꿔줘"), {"action": "replace", "index": 3})
        self.assertEqual(reqs.followup("Replace the third recommendation"), {"action": "replace", "index": 3})
        self.assertEqual(reqs.followup("4곳 더 찾아줘")["action"], "more")
        self.assertEqual(reqs.followup("Find four more companies")["action"], "more")
        self.assertEqual(reqs.followup("더 저렴한 곳 추천해줘")["action"], "affordable")
        self.assertEqual(reqs.followup("강남역에서 가까운 곳"), {"action": "closer", "origin": "강남역"})
        self.assertEqual(reqs.followup("카페 인테리어 전문만 보여줘"), {"action": "only", "term": "카페 인테리어"})

    def test_merge_keeps_previous_requirements(self):
        merged = reqs.merge({**reqs.empty(), "location": "서울 강남구", "style": "모던"}, {**reqs.empty(), "budget_manwon": 3000})
        self.assertEqual((merged["location"], merged["style"], merged["budget_manwon"]), ("서울 강남구", "모던", 3000))


class FilterRankTest(unittest.TestCase):
    def test_wrong_region_and_unrelated_businesses_are_removed(self):
        cafe = biz("c", "까치화방 카페", types=("cafe",), category="카페")
        other = biz("o", "중구인테리어", parts=("중구", "서울"))
        good = biz("g", "공간인테리어")
        self.assertFalse(recommender.relevant(cafe, "인테리어"))
        self.assertFalse(gp.in_location(other, GANGNAM))
        self.assertTrue(gp.in_location(good, GANGNAM) and recommender.relevant(good, "인테리어"))

    def test_reasons_cite_only_retrieved_information(self):
        req = {**reqs.empty(), "category": "인테리어", "business_type": "카페"}
        b = recommender.evaluate(biz("a", "카페인테리어랩", rating=4.8, count=120), req, {}, None)
        self.assertIn("업체명에 '인테리어' 표시", b["verified"])
        self.assertIn("Google 평점 4.8 (리뷰 120개)", b["verified"])
        plain = recommender.evaluate(biz("b", "한빛인테리어"), req, {}, None)
        self.assertIn("Google 정보에 없어", plain["assessment"])
        self.assertIn("평점이 아직 없어요", plain["assessment"])


def run(messages, pool):
    """Google 검색을 흉내 내고 대화를 차례로 진행한다."""
    pages = {"calls": 0}

    def fake_search(query, location, max_pages=2, page_token=None):
        pages["calls"] += 1
        return (pool if pages["calls"] == 1 else []), None, len(pool)

    state, outputs = None, []
    with patch("recommender.resolve", return_value=GANGNAM), patch("google_places.search_text", side_effect=fake_search):
        for message in messages:
            reply, state, result = recommender.handle(message, state)
            outputs.append((reply, [b["place_id"] for b in result]))
    return outputs, state


class ConversationTest(unittest.TestCase):
    pool = [biz(f"p{i}", f"인테리어{i}", rating=4.0 + i / 10, count=10 * i) for i in range(1, 10)]

    def test_exactly_four_when_available(self):
        outputs, _ = run(["서울 강남구 카페 인테리어 업체 추천"], self.pool)
        self.assertEqual(len(outputs[0][1]), 4)
        self.assertEqual(len(set(outputs[0][1])), 4)

    def test_fewer_than_four_are_not_padded(self):
        outputs, _ = run(["서울 강남구 인테리어 업체"], self.pool[:2])
        self.assertEqual(len(outputs[0][1]), 2)
        self.assertIn("2곳", outputs[0][0])

    def test_replace_third_keeps_others(self):
        outputs, _ = run(["서울 강남구 인테리어 업체", "3번 바꿔줘"], self.pool)
        first, second = outputs[0][1], outputs[1][1]
        self.assertEqual([first[0], first[1], first[3]], [second[0], second[1], second[3]])
        self.assertNotEqual(first[2], second[2])

    def test_four_more_excludes_previous(self):
        outputs, state = run(["서울 강남구 인테리어 업체", "4곳 더"], self.pool)
        self.assertFalse(set(outputs[0][1]) & set(outputs[1][1]))
        self.assertEqual(state["req"]["location"], "서울 강남구")

    def test_affordable_without_price_data_says_so(self):
        outputs, _ = run(["서울 강남구 인테리어 업체", "더 저렴한 곳"], self.pool)
        self.assertIn("가격 정보가 없어서", outputs[1][0])
        self.assertEqual(outputs[0][1], outputs[1][1])

    def test_missing_location_asks(self):
        reply, state, result = recommender.handle("카페 인테리어 업체 추천해줘", None)
        self.assertIn("어느 지역", reply)
        self.assertEqual(result, [])

    def test_location_errors_are_explained(self):
        with patch("recommender.resolve", side_effect=gp.LocationError("'중구'은(는) 여러 곳에 있어요")):
            reply, _, result = recommender.handle("중구 인테리어 업체", None)
        self.assertIn("여러 곳", reply)
        self.assertEqual(result, [])


class LinkTest(unittest.TestCase):
    def test_links_use_place_data(self):
        b = biz("ChIJabc", "공간인테리어", phone_international="+82 2-0000-0000")
        self.assertIn("destination_place_id=ChIJabc", gp.directions_url(b))
        self.assertEqual(gp.maps_url(b), "https://maps.google.com/?cid=ChIJabc")
        self.assertEqual(gp.call_url(b), "tel:+82200000000")
        self.assertIsNone(gp.call_url(biz("x", "번호없음")))

    def test_parse_drops_results_without_id_or_coordinates(self):
        self.assertIsNone(gp.parse_business({"displayName": {"text": "좌표 없음"}, "id": "a"}))
        parsed = gp.parse_business({"id": "a", "displayName": {"text": "업체"}, "location": {"latitude": 37.1, "longitude": 127.1},
                                    "addressComponents": [{"longText": "서울특별시", "types": ["administrative_area_level_1"]}]})
        self.assertEqual((parsed["place_id"], parsed["admin_parts"]), ("a", ["서울"]))


@unittest.skipUnless(os.environ.get("FOORLY_LIVE_GOOGLE") == "1" and gp.enabled(), "FOORLY_LIVE_GOOGLE=1 과 Google 키가 필요")
class LiveGoogleTest(unittest.TestCase):
    def test_real_recommendations_in_several_regions(self):
        for message in ("서울 강남구 20평 모던 카페 인테리어 업체 추천해줘", "대전 유성구 카페 인테리어 업체",
                        "제주시 조명 업체 추천", "대구 수성구 가구 업체"):
            with self.subTest(message=message):
                reply, state, result = recommender.handle(message, None)
                self.assertEqual(len(result), 4, reply)
                for b in result:
                    self.assertTrue(b["place_id"].startswith("ChIJ") or len(b["place_id"]) > 10)
                    self.assertTrue(gp.in_location(b, state["location"]))
                    self.assertTrue(-90 <= b["latitude"] <= 90 and -180 <= b["longitude"] <= 180)


if __name__ == "__main__":
    unittest.main()
