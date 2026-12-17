import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import backend  # noqa: E402
import ui  # noqa: E402


class ChatHistoryTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "chat_history.sqlite3"
        self.environment = patch.dict(os.environ, {"FOORLY_CHAT_DB_PATH": str(self.database)})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def test_records_and_returns_a_question_answer_pair(self):
        record_id = backend.record_chat_turn("session-a", "planner", "질문", "답변")

        self.assertGreater(record_id, 0)
        records = backend.get_chat_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["session_id"], "session-a")
        self.assertEqual(records[0]["channel"], "planner")
        self.assertEqual(records[0]["question"], "질문")
        self.assertEqual(records[0]["answer"], "답변")
        self.assertTrue(records[0]["created_at"].endswith("+00:00"))

    def test_phone_numbers_are_masked_before_saving(self):
        backend.record_chat_turn("session-a", "foori", "제 번호는 010-1234-5678이고 매장은 02 345 6789예요",
                                 "01098765432로 연락드릴 수 있게 업체에 전할게요")
        record = backend.get_chat_records()[0]
        self.assertEqual(record["question"], "제 번호는 010-****-5678이고 매장은 02 **** 6789예요")
        self.assertEqual(record["answer"], "010-****-5432로 연락드릴 수 있게 업체에 전할게요")
        for text in ("예산 3000만 원, 30평", "2026-12-17 상담", "면적 20000000"):
            self.assertEqual(backend.mask_phone_numbers(text), text)

    def test_deletes_only_the_requested_session_records(self):
        backend.record_chat_turn("session-a", "foori", "질문 A", "답변 A")
        backend.record_chat_turn("session-b", "recommendation", "질문 B", "답변 B")

        self.assertEqual(backend.delete_chat_records("session-a"), 1)
        self.assertEqual([row["session_id"] for row in backend.get_chat_records()], ["session-b"])

    def test_expired_records_are_removed_when_history_is_read(self):
        backend.record_chat_turn("session-a", "planner", "오래된 질문", "오래된 답변")
        expired_at = (datetime.now(timezone.utc) - timedelta(days=backend.CHAT_HISTORY_RETENTION_DAYS + 1))
        connection = sqlite3.connect(self.database)
        try:
            connection.execute(
                "UPDATE chat_records SET created_at = ?",
                (expired_at.isoformat(timespec="seconds"),),
            )
            connection.commit()
        finally:
            connection.close()

        self.assertEqual(backend.get_chat_records(), [])

    def test_rejects_invalid_channel_or_empty_question(self):
        with self.assertRaises(ValueError):
            backend.record_chat_turn("session-a", "unknown", "질문", "답변")
        with self.assertRaises(ValueError):
            backend.record_chat_turn("session-a", "planner", " ", "답변")

    def test_ui_does_not_persist_without_explicit_consent(self):
        state = {"chat_history_consent": False}
        with patch.object(ui, "ss", state), patch.object(backend, "record_chat_turn") as record:
            self.assertFalse(ui.record_chat_turn("질문", "답변", "planner"))
        record.assert_not_called()


if __name__ == "__main__":
    unittest.main()
