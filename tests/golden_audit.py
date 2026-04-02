import json
import re
import sqlite3
from pathlib import Path

from question_bank.parsing import should_keep_question_record, structure_question_block


MANIFEST_PATH = Path(__file__).with_name("golden_samples.json")
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "question_bank.sqlite3"

ANSWER_ONLY_CHOICE_PATTERN = re.compile(r"^\s*\d+\.[A-DＡ-Ｄ]\s*$")
NUMBER_ONLY_PATTERN = re.compile(r"^\s*(?:\d+\.)\s*$")
READING_PROMPT_PATTERN = re.compile(r"(阅读下面|阅读下文|阅读材料|现代文阅读|文言文阅读)")
CHOICE_MARKER_PATTERN = re.compile(r"(A[\.、\s]|B[\.、\s]|C[\.、\s]|D[\.、\s]|（A）|（B）|（C）|（D）)")
SECTION_TITLE_LINE_PATTERN = re.compile(r"(?m)^[一二三四五六七八九十]+、")
ANSWER_PREFIX_PATTERN = re.compile(r"^\s*(?:答案|参考答案|【答案】|解析|【解析】)")


def load_manifest(manifest_path=MANIFEST_PATH):
    return json.loads(Path(manifest_path).read_text(encoding="utf-8"))


def contains_choice_options(text):
    return bool(CHOICE_MARKER_PATTERN.search(text or ""))


def is_reading_sample(sample):
    category = sample.get("category", "")
    filename = sample.get("filename", "")
    return "阅读" in category or "群文" in filename or "语文" in filename


def detect_record_issues(sample, row):
    stem = (row["stem"] or "").strip()
    issues = []
    if not stem:
        issues.append("empty_stem")
        return issues

    if NUMBER_ONLY_PATTERN.match(stem):
        issues.append("number_only")
    if len(stem) <= 5:
        issues.append("too_short")
    if ANSWER_ONLY_CHOICE_PATTERN.match(stem):
        issues.append("answer_only_choice")
    if stem.startswith(("答案", "参考答案", "解析", "【解析】", "【答案】")):
        issues.append("answer_or_analysis_only")
    if "故答案为" in stem or "故选" in stem:
        issues.append("answer_explanation_as_stem")
    if "K知识参考答案" in stem:
        issues.append("answer_residue_in_stem")

    if row["question_type"] == "objective":
        has_choice_shape = any(token in stem for token in ("的一项", "正确的是", "错误的是", "有误的一项", "没有语病", "有语病"))
        is_reading_group = bool(READING_PROMPT_PATTERN.search(stem))
        if has_choice_shape and not is_reading_group and not contains_choice_options(stem):
            issues.append("objective_missing_options")

    if is_reading_sample(sample):
        short_subquestion = len(stem) < 60 and any(token in stem for token in ("选文", "文章", "材料"))
        missing_prompt = not READING_PROMPT_PATTERN.search(stem)
        if short_subquestion and missing_prompt:
            issues.append("reading_fragment_without_material")

    if "数学非题目型材料" in sample["category"]:
        if not any(token in stem for token in ("A.", "B.", "C.", "D.", "求", "已知", "解", "填空", "单项选", "多项选", "整式")):
            issues.append("non_question_material")

    return issues


def detect_block_issues(sample, row):
    raw_content = (row["raw_content"] or "").strip()
    issues = []
    if not raw_content:
        issues.append("empty_block")
        return issues

    if NUMBER_ONLY_PATTERN.match(raw_content) or ANSWER_ONLY_CHOICE_PATTERN.match(raw_content):
        issues.append("block_answer_shell")

    lines = [line.strip() for line in raw_content.splitlines() if line.strip()]
    if lines and all(ANSWER_PREFIX_PATTERN.match(line) for line in lines[: min(2, len(lines))]):
        issues.append("block_answer_shell")

    if row["block_type"] == "reading_group":
        if not READING_PROMPT_PATTERN.search(raw_content):
            issues.append("reading_group_missing_prompt")
        if len(lines) < 3:
            issues.append("reading_group_too_short")
        if len(SECTION_TITLE_LINE_PATTERN.findall(raw_content)) > 1:
            issues.append("cross_section_concat")
        if row["source_ref_start"] and row["source_ref_end"] and row["source_ref_start"] == row["source_ref_end"]:
            if any(token in raw_content for token in ("选文", "文章", "材料")) and not READING_PROMPT_PATTERN.search(raw_content):
                issues.append("reading_group_missing_prompt")
    elif is_reading_sample(sample):
        short_subquestion = len(raw_content) < 80 and any(token in raw_content for token in ("选文", "文章", "材料"))
        missing_prompt = not READING_PROMPT_PATTERN.search(raw_content)
        if short_subquestion and missing_prompt:
            issues.append("reading_fragment_block")

    if "数学非题目型材料" in sample["category"]:
        if not any(token in raw_content for token in ("A.", "B.", "C.", "D.", "求", "已知", "解", "填空", "整式")):
            issues.append("non_question_material_block")

    return issues


def classify_missing_question_reason(block_row):
    if block_row["parse_status"] == "failed":
        return "structure_failed"

    block_payload = {
        "id": block_row["id"],
        "block_type": block_row["block_type"],
        "subject": block_row["subject"],
        "grade": block_row["grade"],
        "source_ref_start": block_row["source_ref_start"],
        "source_ref_end": block_row["source_ref_end"],
        "source_ref": block_row["source_ref_start"],
        "raw_content": block_row["raw_content"],
    }
    structured = structure_question_block(
        block_payload,
        file_id=block_row["file_id"],
        subject=block_row["subject"],
        grade=block_row["grade"],
        block_id=block_row["id"],
    )
    if not should_keep_question_record(structured):
        return "filtered"
    return "other"


def audit_sample(conn, sample):
    file_row = conn.execute("SELECT id, filename FROM files WHERE filename = ?", (sample["filename"],)).fetchone()
    if not file_row:
        return {
            "filename": sample["filename"],
            "category": sample["category"],
            "block_count": 0,
            "question_count": 0,
            "missing_file": True,
            "block_bad_examples": [],
            "question_bad_examples": [],
            "missing_question_blocks": [],
        }

    block_rows = conn.execute(
        """
        SELECT *
        FROM question_blocks
        WHERE file_id = ?
        ORDER BY block_index, id
        """,
        (file_row["id"],),
    ).fetchall()
    question_rows = conn.execute(
        """
        SELECT id, block_id, source_ref, question_type, stem, answer, analysis
        FROM questions
        WHERE file_id = ?
        ORDER BY id
        """,
        (file_row["id"],),
    ).fetchall()

    linked_block_ids = {row["block_id"] for row in question_rows if row["block_id"]}

    block_bad_examples = []
    for row in block_rows:
        issues = detect_block_issues(sample, row)
        if issues:
            block_bad_examples.append(
                {
                    "id": row["id"],
                    "block_index": row["block_index"],
                    "block_type": row["block_type"],
                    "issues": issues,
                    "raw_preview": (row["raw_content"] or "")[:260],
                }
            )

    question_bad_examples = []
    for row in question_rows:
        issues = detect_record_issues(sample, row)
        if issues:
            question_bad_examples.append(
                {
                    "id": row["id"],
                    "block_id": row["block_id"],
                    "source_ref": row["source_ref"],
                    "question_type": row["question_type"],
                    "issues": issues,
                    "stem_preview": (row["stem"] or "")[:260],
                }
            )

    missing_question_blocks = []
    for row in block_rows:
        if row["id"] in linked_block_ids:
            continue
        missing_question_blocks.append(
            {
                "id": row["id"],
                "block_index": row["block_index"],
                "block_type": row["block_type"],
                "reason": classify_missing_question_reason(row),
                "parse_status": row["parse_status"],
                "parse_error": row["parse_error"],
                "raw_preview": (row["raw_content"] or "")[:260],
            }
        )

    return {
        "filename": file_row["filename"],
        "category": sample["category"],
        "notes": sample.get("notes", ""),
        "block_count": len(block_rows),
        "question_count": len(question_rows),
        "missing_file": False,
        "block_bad_examples": block_bad_examples[:8],
        "question_bad_examples": question_bad_examples[:8],
        "missing_question_blocks": missing_question_blocks[:8],
    }


def summarize_issues(samples, key):
    issue_summary = {}
    for sample in samples:
        for bad in sample[key]:
            for issue in bad["issues"]:
                issue_summary[issue] = issue_summary.get(issue, 0) + 1
    return dict(sorted(issue_summary.items(), key=lambda item: (-item[1], item[0])))


def summarize_missing_reasons(samples):
    reason_summary = {}
    for sample in samples:
        for missing in sample["missing_question_blocks"]:
            reason = missing["reason"]
            reason_summary[reason] = reason_summary.get(reason, 0) + 1
    return dict(sorted(reason_summary.items(), key=lambda item: (-item[1], item[0])))


def audit_database(db_path=DEFAULT_DB_PATH, manifest_path=MANIFEST_PATH):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        manifest = load_manifest(manifest_path)
        samples = [audit_sample(conn, sample) for sample in manifest]
        return {
            "db_path": str(Path(db_path).resolve()),
            "samples": samples,
            "block_issue_summary": summarize_issues(samples, "block_bad_examples"),
            "question_issue_summary": summarize_issues(samples, "question_bad_examples"),
            "missing_question_reason_summary": summarize_missing_reasons(samples),
        }
    finally:
        conn.close()
