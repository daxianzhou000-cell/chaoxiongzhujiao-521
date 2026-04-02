import unittest
import uuid
from pathlib import Path

from question_bank.db import initialize_database
from question_bank.importer import infer_metadata_for_path, refresh_missing_metadata
from question_bank.parsing import (
    extract_all_question_blocks,
    extract_question_blocks,
    should_keep_question_record,
    split_question_fields,
    structure_question_block,
)
from question_bank.repository import QuestionRepository
from question_bank.text_utils import normalize_math_text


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
        blocks = extract_question_blocks(sample_text, subject="语文", grade="九年级")
        stored_blocks = self.repository.replace_question_blocks_for_file(file_record["id"], blocks)
        records = [
            structure_question_block(
                block,
                file_id=file_record["id"],
                subject="语文",
                grade="九年级",
                block_id=block["id"],
            )
            for block in stored_blocks
        ]
        self.repository.replace_questions_for_file(file_record["id"], records)
        self.file_id = file_record["id"]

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

    def test_extract_blocks_stops_at_section_boundary(self):
        sample_text = "\n".join(
            [
                "4. 第四题的题干",
                "第⑧段这样写有什么作用？",
                "二、现代文阅读（17分）",
                "阅读下面选文，完成下面小题。",
                "材料一",
                "5. 选文的中心论点是什么？",
                "6. 选文第①段引用名言有何妙处？",
                "答案：略",
            ]
        )
        blocks = extract_all_question_blocks(sample_text)
        self.assertEqual(2, len(blocks))
        self.assertNotIn("二、现代文阅读（17分）", blocks[0]["content"])
        self.assertIn("阅读下面选文，完成下面小题。", blocks[1]["content"])
        self.assertIn("材料一", blocks[1]["content"])
        self.assertIn("5. 选文的中心论点是什么？", blocks[1]["content"])
        self.assertIn("6. 选文第①段引用名言有何妙处？", blocks[1]["content"])

    def test_extract_blocks_groups_numbered_reading_section_title(self):
        sample_text = "\n".join(
            [
                "一、阅读下文，完成问题。",
                "1. 第一问是什么？",
                "2. 第二问是什么？",
                "3. 第三问是什么？",
                "4. 第四问是什么？",
                "二、基础积累",
                "5. 下列说法正确的一项是（ )",
            ]
        )
        blocks = extract_all_question_blocks(sample_text)
        self.assertEqual(2, len(blocks))
        self.assertIn("一、阅读下文，完成问题。", blocks[0]["content"])
        self.assertIn("1. 第一问是什么？", blocks[0]["content"])
        self.assertIn("4. 第四问是什么？", blocks[0]["content"])
        self.assertIn("5. 下列说法正确的一项是（ )", blocks[1]["content"])

    def test_extract_question_blocks_keeps_block_metadata(self):
        sample_text = "\n".join(
            [
                "一、阅读下文，完成问题。",
                "材料一",
                "1. 第一问是什么？",
                "2. 第二问是什么？",
                "二、基础积累",
                "3. 下列说法正确的一项是（ )",
            ]
        )
        blocks = extract_question_blocks(sample_text, subject="语文", grade="九年级")
        self.assertEqual(2, len(blocks))
        self.assertEqual("reading_group", blocks[0]["block_type"])
        self.assertEqual("1", blocks[0]["source_ref_start"])
        self.assertEqual("2", blocks[0]["source_ref_end"])
        self.assertIn("一、阅读下文，完成问题。", blocks[0]["raw_content"])

    def test_search_questions_with_fts(self):
        payload = self.repository.search_questions(query="整式", subject="语文", page=1, page_size=10)
        self.assertEqual(1, payload["total"])
        self.assertEqual("九年级", payload["results"][0]["grade"])

    def test_search_questions_with_filters_only(self):
        payload = self.repository.search_questions(query="", subject="语文", question_type="objective", page=1, page_size=10)
        self.assertEqual(1, payload["total"])
        self.assertEqual("语文", payload["results"][0]["subject"])

    def test_question_record_can_trace_back_to_block(self):
        stored_blocks = self.repository.list_question_blocks_for_file(self.file_id)
        self.assertTrue(stored_blocks)
        payload = self.repository.search_questions(query="整式", subject="语文", page=1, page_size=10)
        self.assertEqual(1, payload["total"])
        question = payload["results"][0]
        self.assertTrue(question["block_id"])
        block = next(block for block in stored_blocks if block["id"] == question["block_id"])
        self.assertIn("2. 已知 x=1，求 x+1", block["raw_content"])

    def test_infer_metadata_prefers_filename(self):
        inferred = infer_metadata_for_path(Path("data") / "九年级下学期期中语文试题.docx")
        self.assertEqual("语文", inferred["subject"])
        self.assertEqual("九年级", inferred["grade"])

    def test_infer_metadata_uses_directory_when_filename_missing(self):
        inferred = infer_metadata_for_path(Path("data") / "初中" / "数学" / "综合测试.docx")
        self.assertEqual("数学", inferred["subject"])
        self.assertEqual("初中", inferred["grade"])

    def test_infer_metadata_can_use_block_content_keywords(self):
        inferred = infer_metadata_for_path(
            Path("data") / "专题资料.docx",
            content_text="九年级下册语文 修改病句专项训练",
        )
        self.assertEqual("语文", inferred["subject"])
        self.assertEqual("九年级", inferred["grade"])

    def test_infer_metadata_can_use_repository_context_for_grade(self):
        peer = self.repository.upsert_file(
            file_path=self.temp_root / "第一单元 群文阅读-九年级语文下册.docx",
            file_type="docx",
            file_size=123,
            modified_ns=9,
            content_hash="peer-grade",
            parse_status="success",
        )
        self.repository.replace_question_blocks_for_file(
            peer["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "语文",
                    "grade": "九年级",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 示例",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        inferred = infer_metadata_for_path(
            self.temp_root / "第一单元（知识记诵手册）（原卷版）.docx",
            repository=self.repository,
            content_text="鲁迅 契诃夫",
        )
        self.assertEqual("九年级", inferred["grade"])

    def test_infer_metadata_can_use_topic_hint_for_math_grade(self):
        inferred = infer_metadata_for_path(
            Path("data") / "讲义2.1 整式.docx",
            default_subject="数学",
            content_text="整式 单项式 多项式",
        )
        self.assertEqual("七年级", inferred["grade"])

    def test_infer_metadata_keeps_cli_defaults_first(self):
        inferred = infer_metadata_for_path(
            Path("data") / "九年级下学期期中语文试题.docx",
            default_subject="历史",
            default_grade="高中",
        )
        self.assertEqual("历史", inferred["subject"])
        self.assertEqual("高中", inferred["grade"])

    def test_search_questions_matches_subject_metadata(self):
        payload = self.repository.search_questions(query="语文", page=1, page_size=10)
        self.assertEqual(2, payload["total"])

    def test_refresh_missing_metadata_backfills_existing_records(self):
        file_record = self.repository.upsert_file(
            file_path=self.temp_root / "初三 语文专题.docx",
            file_type="docx",
            file_size=123,
            modified_ns=8,
            content_hash="meta-refresh",
            parse_status="success",
        )
        blocks = self.repository.replace_question_blocks_for_file(
            file_record["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "",
                    "grade": "",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "修改病句专项训练\n1. 下列句子没有语病的一项是（ ）",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        records = [structure_question_block(block, file_id=file_record["id"], block_id=block["id"]) for block in blocks]
        self.repository.replace_questions_for_file(file_record["id"], records)

        summary = refresh_missing_metadata(self.repository)
        self.assertGreaterEqual(summary["files_touched"], 1)
        payload = self.repository.search_questions(query="九年级语文", page=1, page_size=20)
        self.assertTrue(any(item["file_id"] == file_record["id"] for item in payload["results"]))

    def test_refresh_missing_metadata_can_fill_grade_from_context(self):
        peer = self.repository.upsert_file(
            file_path=self.temp_root / "第一单元 群文阅读-九年级语文下册.docx",
            file_type="docx",
            file_size=123,
            modified_ns=10,
            content_hash="peer-grade-2",
            parse_status="success",
        )
        peer_blocks = self.repository.replace_question_blocks_for_file(
            peer["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "语文",
                    "grade": "九年级",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 示例",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        peer_records = [structure_question_block(block, file_id=peer["id"], subject="语文", grade="九年级", block_id=block["id"]) for block in peer_blocks]
        self.repository.replace_questions_for_file(peer["id"], peer_records)

        target = self.repository.upsert_file(
            file_path=self.temp_root / "第一单元（知识记诵手册）（原卷版）.docx",
            file_type="docx",
            file_size=123,
            modified_ns=11,
            content_hash="target-grade",
            parse_status="success",
        )
        target_blocks = self.repository.replace_question_blocks_for_file(
            target["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "语文",
                    "grade": "",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 鲁迅",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        target_records = [structure_question_block(block, file_id=target["id"], subject="语文", grade="", block_id=block["id"]) for block in target_blocks]
        self.repository.replace_questions_for_file(target["id"], target_records)
        summary = refresh_missing_metadata(self.repository)
        self.assertGreaterEqual(summary["questions_grade_filled"], 1)

    def test_extract_structured_query_splits_grade_subject_and_keyword(self):
        parsed = self.repository._extract_structured_query("初三病句")
        self.assertEqual("九年级", parsed["grade"])
        self.assertEqual("", parsed["subject"])
        self.assertEqual("病句", parsed["query"])
        self.assertIn("初三", parsed["grade_variants"])

    def test_extract_structured_query_supports_semester_aliases(self):
        parsed = self.repository._extract_structured_query("九下语文")
        self.assertEqual("九年级", parsed["grade"])
        self.assertEqual("语文", parsed["subject"])
        self.assertEqual("", parsed["query"])
        self.assertIn("九下", parsed["grade_variants"])

    def test_search_questions_matches_combined_subject_grade_query(self):
        payload = self.repository.search_questions(query="九年级语文", page=1, page_size=10)
        self.assertEqual(2, payload["total"])
        self.assertEqual("语文", payload["results"][0]["subject"])
        self.assertEqual("九年级", payload["results"][0]["grade"])

    def test_search_questions_matches_reading_query_via_blocks(self):
        reading_file = self.repository.upsert_file(
            file_path=self.temp_root / "reading_sample.docx",
            file_type="docx",
            file_size=123,
            modified_ns=4,
            content_hash="reading",
            parse_status="success",
        )
        reading_blocks = self.repository.replace_question_blocks_for_file(
            reading_file["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "reading_group",
                    "subject": "语文",
                    "grade": "九年级",
                    "source_ref_start": "5",
                    "source_ref_end": "8",
                    "raw_content": "阅读下面材料，完成小题。\n材料一\n5. 第一问\n6. 第二问",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        reading_records = [
            structure_question_block(
                block,
                file_id=reading_file["id"],
                subject="语文",
                grade="九年级",
                block_id=block["id"],
            )
            for block in reading_blocks
        ]
        self.repository.replace_questions_for_file(reading_file["id"], reading_records)

        payload = self.repository.search_questions(query="阅读题", page=1, page_size=10)
        self.assertGreaterEqual(payload["total"], 1)
        self.assertTrue(payload["results"][0]["block_id"])
        self.assertIn("阅读", payload["results"][0]["raw_content"])

    def test_search_questions_uses_filename_for_structured_query(self):
        file_record = self.repository.upsert_file(
            file_path=self.temp_root / "初三 修改病句专题.docx",
            file_type="docx",
            file_size=123,
            modified_ns=5,
            content_hash="grammar",
            parse_status="success",
        )
        blocks = self.repository.replace_question_blocks_for_file(
            file_record["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "",
                    "grade": "",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 下列句子没有语病的一项是（ ）\nA. ...\nB. ...",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        records = [structure_question_block(block, file_id=file_record["id"], block_id=block["id"]) for block in blocks]
        self.repository.replace_questions_for_file(file_record["id"], records)

        payload = self.repository.search_questions(query="初三病句", page=1, page_size=20)
        self.assertGreaterEqual(payload["total"], 1)
        self.assertTrue(any(item["file_id"] == file_record["id"] for item in payload["results"]))

    def test_search_questions_relaxes_missing_grade_filter_when_keyword_can_match(self):
        file_record = self.repository.upsert_file(
            file_path=self.temp_root / "讲义2.1 整式.docx",
            file_type="docx",
            file_size=123,
            modified_ns=6,
            content_hash="algebra",
            parse_status="success",
        )
        blocks = self.repository.replace_question_blocks_for_file(
            file_record["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "数学",
                    "grade": "",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 整式的概念是什么？\n答案：略",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        records = [structure_question_block(block, file_id=file_record["id"], subject="数学", block_id=block["id"]) for block in blocks]
        self.repository.replace_questions_for_file(file_record["id"], records)

        payload = self.repository.search_questions(query="七年级整式", page=1, page_size=20)
        self.assertGreaterEqual(payload["total"], 1)
        self.assertTrue(any("整式" in (item.get("raw_content") or item.get("stem") or "") for item in payload["results"]))

    def test_search_questions_uses_semester_alias_in_filename(self):
        file_record = self.repository.upsert_file(
            file_path=self.temp_root / "九下语文期中试题.docx",
            file_type="docx",
            file_size=123,
            modified_ns=7,
            content_hash="semester",
            parse_status="success",
        )
        blocks = self.repository.replace_question_blocks_for_file(
            file_record["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "",
                    "grade": "",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 下列说法正确的一项是（ ）\nA. ...\nB. ...",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        records = [structure_question_block(block, file_id=file_record["id"], block_id=block["id"]) for block in blocks]
        self.repository.replace_questions_for_file(file_record["id"], records)

        payload = self.repository.search_questions(query="九下语文", page=1, page_size=20)
        self.assertGreaterEqual(payload["total"], 1)
        self.assertTrue(any(item["file_id"] == file_record["id"] for item in payload["results"]))

    def test_search_questions_matches_filename_context(self):
        file_record = self.repository.upsert_file(
            file_path=self.temp_root / "讲义2.1 整式.docx",
            file_type="docx",
            file_size=123,
            modified_ns=2,
            content_hash="def",
            parse_status="success",
        )
        blocks = self.repository.replace_question_blocks_for_file(
            file_record["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "数学",
                    "grade": "",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 已知 x=1，求 x+1\n答案：2",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        records = [
            structure_question_block(block, file_id=file_record["id"], subject="数学", block_id=block["id"])
            for block in blocks
        ]
        self.repository.replace_questions_for_file(file_record["id"], records)
        payload = self.repository.search_questions(query="整式", page=1, page_size=20)
        self.assertGreaterEqual(payload["total"], 2)

    def test_search_questions_clusters_cross_file_duplicates(self):
        duplicate_file = self.repository.upsert_file(
            file_path=self.temp_root / "duplicate_sample.docx",
            file_type="docx",
            file_size=123,
            modified_ns=3,
            content_hash="ghi",
            parse_status="success",
        )
        duplicate_blocks = self.repository.replace_question_blocks_for_file(
            duplicate_file["id"],
            [
                {
                    "block_index": 0,
                    "block_type": "question",
                    "subject": "语文",
                    "grade": "九年级",
                    "source_ref_start": "1",
                    "source_ref_end": "1",
                    "raw_content": "1. 下列说法正确的是\nA. 甲\nB. 乙\n答案：B\n解析：因为乙正确",
                    "parse_status": "success",
                    "parse_error": "",
                }
            ],
        )
        duplicate_records = [
            structure_question_block(
                block,
                file_id=duplicate_file["id"],
                subject="语文",
                grade="九年级",
                block_id=block["id"],
            )
            for block in duplicate_blocks
        ]
        self.repository.replace_questions_for_file(duplicate_file["id"], duplicate_records)

        payload = self.repository.search_questions(query="语文", page=1, page_size=10)
        self.assertEqual(2, payload["total"])
        clustered = next(item for item in payload["results"] if item["source_count"] == 2)
        self.assertEqual(2, len(clustered["sources"]))
        self.assertEqual(2, len({source["file_id"] for source in clustered["sources"]}))

    def test_infer_display_bucket_uses_filename_and_stem(self):
        reading_bucket = self.repository._infer_display_bucket_v2(
            {
                "filename": "第四单元 群文阅读.docx",
                "knowledge_point": "",
                "stem": "阅读下面材料，完成小题。",
                "question_type": "unknown",
            }
        )
        sentence_bucket = self.repository._infer_display_bucket_v2(
            {
                "filename": "专题三 辨析、修改病句.docx",
                "knowledge_point": "",
                "stem": "下列句子中没有语病的一项是（ ）",
                "question_type": "objective",
            }
        )
        self.assertEqual(("reading", "阅读"), reading_bucket)
        self.assertEqual(("sentence", "病句"), sentence_bucket)

    def test_infer_display_bucket_marks_classic_and_practice(self):
        classic_bucket = self.repository._infer_display_bucket_v2(
            {
                "filename": "卷8-九年级语文下册综合检测必刷卷.docx",
                "knowledge_point": "",
                "stem": "7. 阅读《鲁滨逊漂流记》情节，回答问题。",
                "question_type": "unknown",
            }
        )
        practice_bucket = self.repository._infer_display_bucket_v2(
            {
                "filename": "九年级语文试题.docx",
                "knowledge_point": "",
                "stem": "三、综合性学习（共8分）",
                "question_type": "unknown",
            }
        )
        self.assertEqual(("classic", "名著"), classic_bucket)
        self.assertEqual(("practice", "综合实践"), practice_bucket)

    def test_expand_query_terms_supports_synonyms(self):
        self.assertEqual(
            ["病句", "修改病句", "辨析病句", "语病"],
            self.repository._expand_query_terms("病句"),
        )
        self.assertEqual(
            ["文言文", "文言", "古诗文"],
            self.repository._expand_query_terms("文言文"),
        )

    def test_split_question_fields_extracts_inline_answer_and_analysis(self):
        fields = split_question_fields(
            [
                "1. 下列说法正确的一项是（?)",
                "A. 甲",
                "B. 乙",
                "【答案】B",
                "【解析】B项表述正确。故选B。",
            ]
        )
        self.assertIn("1. 下列说法正确的一项是（?)", fields["stem"])
        self.assertIn("A. 甲", fields["stem"])
        self.assertEqual("B", fields["answer"])
        self.assertIn("B项表述正确。故选B。", fields["analysis"])

    def test_split_question_fields_handles_answer_only_choice_line(self):
        fields = split_question_fields(["8.C"])
        self.assertEqual("", fields["stem"])
        self.assertEqual("C", fields["answer"])

    def test_split_question_fields_removes_inline_parse_tail(self):
        fields = split_question_fields(
            [
                "3. 下列各句中，加点词语使用不恰当的一项是(?)",
                "A. 示例一",
                "B. 示例二",
                "故答案为：B",
                "解析：B项搭配不当。",
            ]
        )
        self.assertIn("3. 下列各句中，加点词语使用不恰当的一项是(?)", fields["stem"])
        self.assertEqual("B", fields["answer"])
        self.assertIn("B项搭配不当。", fields["analysis"])

    def test_should_drop_empty_stem_answer_fragment(self):
        self.assertFalse(should_keep_question_record({"stem": "", "answer": "C", "analysis": ""}))

    def test_should_drop_number_only_shell(self):
        self.assertFalse(should_keep_question_record({"stem": "8.", "answer": "B", "analysis": "说明文字"}))

    def test_should_keep_normal_short_question(self):
        self.assertTrue(should_keep_question_record({"stem": "1. 求值：2+2=?", "answer": "4", "analysis": ""}))

    def test_should_drop_number_with_fragment_word(self):
        for stem in ("15. 故", "12.\n故", "8. 答", "9. 解析"):
            self.assertFalse(should_keep_question_record({"stem": stem, "answer": "", "analysis": ""}), msg=stem)

    def test_should_drop_teaching_plan_material(self):
        self.assertFalse(
            should_keep_question_record(
                {
                    "stem": "(1)初步感知\n教师活动：教师组织学生思考。\n学生活动：学生回答问题。\n设计意图：体现学生主体地位。",
                    "answer": "",
                    "analysis": "",
                }
            )
        )

    def test_should_keep_real_question_with_material(self):
        self.assertTrue(
            should_keep_question_record(
                {
                    "stem": "阅读下面材料，完成下面小题。\n1. 下列说法正确的一项是(?)\nA. 甲\nB. 乙",
                    "answer": "B",
                    "analysis": "",
                }
            )
        )


    def test_normalize_math_text_restores_common_power_forms(self):
        normalized = normalize_math_text("x2+2xy+2, a3b, (x+1)2, 9×103a2b3c")
        self.assertIn("x²+2xy+2", normalized)
        self.assertIn("a³b", normalized)
        self.assertIn("(x+1)²", normalized)
        self.assertIn("9×103a²b³c", normalized)

    def test_normalize_math_text_keeps_root_readable(self):
        normalized = normalize_math_text("sqrt(x+1) + 根号(a) + √b")
        self.assertIn("√(x+1)", normalized)
        self.assertIn("√(a)", normalized)
        self.assertIn("√b", normalized)


if __name__ == "__main__":
    unittest.main()
