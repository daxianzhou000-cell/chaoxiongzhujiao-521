import unittest
import uuid
from pathlib import Path

from question_bank.db import initialize_database
from question_bank.parsing import extract_all_question_blocks, question_to_record
from question_bank.repository import QuestionRepository


class QuestionBankTests(unittest.TestCase):
    def setUp(self):
        self.temp_root = Path("tests") / ".tmp"
        self.temp_root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.temp_root / f"question_bank_test_{uuid.uuid4().hex}.sqlite3"
        initialize_database(self.db_path)
        self.repository = QuestionRepository(self.db_path)
        file_record = self.repository.upsert_file(
            file_path=self.temp_root / "sample.docx",
            file_type="docx",
            file_size=123,
            modified_ns=1,
            content_hash="abc",
            parse_status="success",
        )
        sample_text = "\n".join(
            [
                "1. 下列说法正确的是",
                "A. 甲",
                "B. 乙",
                "答案：B",
                "解析：因为乙正确",
                "2. 已知 x=1，求 x+1",
                "答案：2",
                "知识点：整式",
            ]
        )
        blocks = extract_all_question_blocks(sample_text)
        records = [question_to_record(block, file_id=file_record["id"], subject="数学", grade="九年级") for block in blocks]
        self.repository.replace_questions_for_file(file_record["id"], records)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm"):
            target = Path(str(self.db_path) + suffix)
            if target.exists():
                try:
                    target.unlink()
                except PermissionError:
                    pass

    def test_extract_blocks(self):
        sample_text = "1. 第一题\n答案：A\n2. 第二题\n解析：略"
        blocks = extract_all_question_blocks(sample_text)
        self.assertEqual(2, len(blocks))
        self.assertEqual("1", blocks[0]["source_ref"])

    def test_search_questions_with_fts(self):
        payload = self.repository.search_questions(query="整式", subject="数学", page=1, page_size=10)
        self.assertEqual(1, payload["total"])
        self.assertEqual("九年级", payload["results"][0]["grade"])

    def test_search_questions_with_filters_only(self):
        payload = self.repository.search_questions(query="", subject="数学", question_type="objective", page=1, page_size=10)
        self.assertEqual(1, payload["total"])
        self.assertEqual("数学", payload["results"][0]["subject"])


if __name__ == "__main__":
    unittest.main()
