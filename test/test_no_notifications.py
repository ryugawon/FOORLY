"""알림 발송(문자·카카오톡·푸시)은 2차 범위: 코드·안내·라이브러리에 들어오지 않았는지 확인한다."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_FILES = [ROOT / "app.py", ROOT / "ui.py", ROOT / "backend.py", ROOT / "mock_ai.py", *ROOT.glob("app_pages/*.py")]


class NoNotificationTest(unittest.TestCase):
    def test_no_promises_of_sending(self):
        pattern = re.compile(r"알림톡|카카오톡|카톡|푸시|문자 ?메시지|SMS|알림 발송|알림으로 알려|수락하면 알려")
        for path in APP_FILES:
            with self.subTest(file=path.name):
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")))

    def test_no_messaging_libraries(self):
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        for name in ("solapi", "twilio", "coolsms", "nhn", "kakao", "firebase", "pyfcm", "onesignal"):
            with self.subTest(library=name):
                self.assertNotIn(name, requirements)

    def test_quote_done_shows_real_count_and_my_page_link(self):
        source = (ROOT / "app_pages/founder.py").read_text(encoding="utf-8")
        self.assertIn("ss.quote_done = len(created)", source)
        self.assertIn("곳에 견적 문의가 접수됐어요", source)
        self.assertIn("마이페이지에서 진행 상황 보기", source)
        self.assertNotIn("응답 알림", source)


if __name__ == "__main__":
    unittest.main()
