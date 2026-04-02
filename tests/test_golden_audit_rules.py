import unittest

from tests.golden_audit import detect_block_issues, detect_record_issues


class GoldenAuditRuleTests(unittest.TestCase):
    def test_detects_answer_only_choice(self):
        sample = {"category": "语文试卷坏例集中样本", "filename": "sample.docx"}
        row = {"stem": "8.C", "question_type": "unknown"}
        issues = detect_record_issues(sample, row)
        self.assertIn("answer_only_choice", issues)
        self.assertIn("too_short", issues)

    def test_detects_answer_explanation_as_stem(self):
        sample = {"category": "语文阅读解析版", "filename": "sample.docx"}
        row = {"stem": "7.A\n故答案为：B", "question_type": "objective"}
        issues = detect_record_issues(sample, row)
        self.assertIn("answer_explanation_as_stem", issues)

    def test_detects_non_question_material(self):
        sample = {"category": "数学非题目型材料", "filename": "sample.docx"}
        row = {"stem": "(1)总结归纳\n教师活动：教师给出相关重要结论。", "question_type": "unknown"}
        issues = detect_record_issues(sample, row)
        self.assertIn("non_question_material", issues)

    def test_detects_reading_group_missing_prompt_on_block(self):
        sample = {"category": "群文阅读解析版", "filename": "sample.docx"}
        row = {
            "raw_content": "5. 文章最后一段中“坚定的支撑”指的是什么？请结合文章内容说明理由。",
            "block_type": "reading_group",
            "source_ref_start": "5",
            "source_ref_end": "5",
        }
        issues = detect_block_issues(sample, row)
        self.assertIn("reading_group_missing_prompt", issues)

    def test_detects_cross_section_concat_on_block(self):
        sample = {"category": "语文阅读原卷", "filename": "sample.docx"}
        row = {
            "raw_content": "一、阅读下面材料，完成题目。\n1. 第一问\n二、基础积累\n2. 第二问",
            "block_type": "reading_group",
            "source_ref_start": "1",
            "source_ref_end": "2",
        }
        issues = detect_block_issues(sample, row)
        self.assertIn("cross_section_concat", issues)


if __name__ == "__main__":
    unittest.main()
