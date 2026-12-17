"""견적 요청 후 완료 창: 실제 접수 수, 업체·요약, 이름·번호 숨김, 한 번만 열림, 마이페이지 '견적 문의' 탭으로 이동."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

import backend  # noqa: E402
import mock_ai  # noqa: E402

NAME, PHONE = "김도윤", "010-1234-5678"
NOTIFY_WORDS = ("문자", "카카오톡", "카톡", "알림톡", "푸시")


def plan() -> dict:
    return mock_ai.generate_plan(business_type="카페", size_pyeong=30, budget_manwon=5000, style="인더스트리얼")


class QuoteReceiptDataTest(unittest.TestCase):
    def test_counts_only_created_inquiries_and_hides_contact(self):
        created = backend.submit_quote_request([], ["v-int-01", "v-int-03"], "첨부한 기획안으로 견적 받고 싶어요",
                                               NAME, PHONE, True, plan())
        receipt = backend.quote_receipt(created)
        self.assertEqual(receipt["count"], 2)
        self.assertEqual(len(receipt["vendors"]), 2)
        self.assertEqual([label for label, _ in receipt["summary"]], ["업종", "평수", "예산", "스타일"])
        self.assertIn(("평수", "30평"), receipt["summary"])
        text = str(receipt)
        self.assertNotIn(NAME, text)
        self.assertNotIn("1234-5678", text)

    def test_no_receipt_without_inquiries(self):
        with self.assertRaises(ValueError):
            backend.quote_receipt([])


class QuoteReceiptFlowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"FOORLY_CHAT_DB_PATH": str(Path(temp.name) / "chat.sqlite3")})
        env.start()
        self.addCleanup(env.stop)
        cwd = os.getcwd()
        os.chdir(ROOT)
        self.addCleanup(os.chdir, cwd)
        self.at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
        self.at.run()
        for key, value in dict(business_type="카페", size_pyeong=30, budget_manwon=5000, style="인더스트리얼").items():
            self.at.session_state[key] = value
        self.at.run()
        self.at.button(key="sidebar_plan").click().run()
        self.at.button(key="step_cart").click().run()  # 맞춤 업체 상위 3곳
        self.at.button(key="step_quote").click().run()  # 견적 문의 창

    def submit(self, name=NAME, phone=PHONE, consent=True):
        at = self.at
        at.text_input(key="q_name").input(name)
        at.text_input(key="q_phone").input(phone)
        if consent:
            at.checkbox(key="q_consent").check()
        at.button(key="q_submit").click().run()
        self.assertEqual(list(at.exception), [])

    def all_text(self) -> str:
        at = self.at
        parts = [m.value for m in at.markdown] + [b.label for b in at.button]
        return "\n".join(parts)

    def test_receipt_opens_once_after_quote_window_closes(self):
        self.submit()
        at = self.at
        # 견적 문의 창은 닫혔고(입력칸 없음) 완료 창만 열려 있다
        self.assertEqual([t.key for t in at.text_area if t.key == "q_message"], [])
        text = self.all_text()
        self.assertIn("**3곳**에 견적 문의를 보냈어요. 업체가 수락했는지는 마이페이지에서 확인하세요.", text)
        for vendor_id in ["v-int-01", "v-int-03", "v-int-04"]:
            self.assertIn(backend.get_vendor(vendor_id)["name"], text)
        for line in ("업종: 카페", "평수: 30평", "예산: 5,000만 원", "스타일: 인더스트리얼"):
            self.assertIn(line, text)
        self.assertNotIn(NAME, text)
        self.assertNotIn("1234-5678", text)
        for word in NOTIFY_WORDS:
            self.assertNotIn(word, text)
        self.assertEqual({"마이페이지로 가기", "계속 둘러보기"} - {b.label for b in at.button}, set())
        # 예전 화면 안내(N곳에 견적 문의가 접수됐어요)는 없다
        self.assertNotIn("곳에 견적 문의가 접수됐어요", "\n".join(s.value for s in at.success))

        at.button(key="receipt_close").click().run()  # 계속 둘러보기: 창만 닫기
        self.assertNotIn("receipt_my_page", [b.key for b in at.button])
        at.run()  # 다시 실행해도 다시 열리지 않는다
        self.assertNotIn("receipt_my_page", [b.key for b in at.button])

    def test_my_page_button_opens_inquiries_tab_with_new_inquiry_first(self):
        self.submit()
        at = self.at
        group = at.session_state["quote_receipt"]["group_id"]
        at.button(key="receipt_my_page").click().run()
        self.assertEqual(list(at.exception), [])
        self.assertNotIn("receipt_my_page", [b.key for b in at.button])  # 마이페이지에서 다시 뜨지 않는다
        tabs = at.tabs
        self.assertTrue(tabs[3].label.startswith(":material/mail: 견적 문의 (3)"))
        newest = [i for i in reversed(at.session_state["inquiries"])][0]
        self.assertEqual(newest["group_id"], group)
        texts = [m.value for m in at.markdown]
        self.assertEqual(sum("방금 보낸 문의" in v for v in texts), 3)  # 방금 보낸 3건에 표시
        first_card = next(v for v in texts if v.startswith("**") and " · " in v)  # 맨 위 문의 카드
        self.assertIn(first_card.split("**")[1], at.session_state["quote_receipt"]["vendors"][-1])
        self.assertEqual(list(at.exception), [])

    def test_failed_submit_shows_error_and_no_receipt(self):
        self.submit(consent=False)
        at = self.at
        self.assertIn("개인정보 수집·이용에 동의해야", "\n".join(e.value for e in at.error))
        self.assertNotIn("receipt_my_page", [b.key for b in at.button])
        self.assertFalse(at.session_state["inquiries"] if "inquiries" in at.session_state else [])


if __name__ == "__main__":
    unittest.main()
