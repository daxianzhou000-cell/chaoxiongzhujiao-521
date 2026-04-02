import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

try:
    from docx import Document
except ImportError:
    Document = None

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

from .db import DEFAULT_DB_PATH
from .parsing import extract_question_blocks, should_keep_question_record, structure_question_block
from .repository import QuestionRepository


SUPPORTED_SUFFIXES = {".docx", ".pdf", ".txt"}

SUBJECT_KEYWORDS = [
    ("语文", ["语文", "作文", "文言文", "古诗文"]),
    ("数学", ["数学", "整式", "几何", "函数", "方程"]),
    ("英语", ["英语", "english"]),
    ("政治", ["政治", "道法", "道德与法治"]),
    ("历史", ["历史"]),
    ("地理", ["地理"]),
    ("生物", ["生物"]),
    ("物理", ["物理"]),
    ("化学", ["化学"]),
]

GRADE_PATTERNS = [
    ("一年级", [r"一年级", r"\b1年级\b"]),
    ("二年级", [r"二年级", r"\b2年级\b"]),
    ("三年级", [r"三年级", r"\b3年级\b"]),
    ("四年级", [r"四年级", r"\b4年级\b"]),
    ("五年级", [r"五年级", r"\b5年级\b"]),
    ("六年级", [r"六年级", r"\b6年级\b"]),
    ("七年级", [r"七年级", r"7年级", r"初一"]),
    ("八年级", [r"八年级", r"8年级", r"初二"]),
    ("九年级", [r"九年级", r"9年级", r"初三"]),
    ("高中", [r"高中"]),
    ("初中", [r"初中"]),
    ("小学", [r"小学"]),
]

SUBJECT_KEYWORDS_V2 = [
    ("\u8bed\u6587", ["\u8bed\u6587", "\u4f5c\u6587", "\u6587\u8a00\u6587", "\u53e4\u8bd7\u6587", "\u540d\u8457", "\u75c5\u53e5", "\u540d\u8457\u9605\u8bfb"]),
    ("\u6570\u5b66", ["\u6570\u5b66", "\u6574\u5f0f", "\u51e0\u4f55", "\u51fd\u6570", "\u65b9\u7a0b", "\u4e00\u5143\u4e00\u6b21\u65b9\u7a0b"]),
    ("\u82f1\u8bed", ["\u82f1\u8bed", "english"]),
    ("\u653f\u6cbb", ["\u653f\u6cbb", "\u9053\u6cd5", "\u9053\u5fb7\u4e0e\u6cd5\u6cbb"]),
    ("\u5386\u53f2", ["\u5386\u53f2"]),
    ("\u5730\u7406", ["\u5730\u7406"]),
    ("\u751f\u7269", ["\u751f\u7269"]),
    ("\u7269\u7406", ["\u7269\u7406"]),
    ("\u5316\u5b66", ["\u5316\u5b66"]),
]

GRADE_PATTERNS_V2 = [
    ("\u4e00\u5e74\u7ea7", [r"\u4e00\u5e74\u7ea7", r"\b1\u5e74\u7ea7\b"]),
    ("\u4e8c\u5e74\u7ea7", [r"\u4e8c\u5e74\u7ea7", r"\b2\u5e74\u7ea7\b"]),
    ("\u4e09\u5e74\u7ea7", [r"\u4e09\u5e74\u7ea7", r"\b3\u5e74\u7ea7\b"]),
    ("\u56db\u5e74\u7ea7", [r"\u56db\u5e74\u7ea7", r"\b4\u5e74\u7ea7\b"]),
    ("\u4e94\u5e74\u7ea7", [r"\u4e94\u5e74\u7ea7", r"\b5\u5e74\u7ea7\b"]),
    ("\u516d\u5e74\u7ea7", [r"\u516d\u5e74\u7ea7", r"\b6\u5e74\u7ea7\b"]),
    ("\u4e03\u5e74\u7ea7", [r"\u4e03\u5e74\u7ea7", r"7\u5e74\u7ea7", r"\u521d\u4e00", r"\u4e03\u4e0a", r"\u4e03\u4e0b"]),
    ("\u516b\u5e74\u7ea7", [r"\u516b\u5e74\u7ea7", r"8\u5e74\u7ea7", r"\u521d\u4e8c", r"\u516b\u4e0a", r"\u516b\u4e0b"]),
    ("\u4e5d\u5e74\u7ea7", [r"\u4e5d\u5e74\u7ea7", r"9\u5e74\u7ea7", r"\u521d\u4e09", r"\u4e5d\u4e0a", r"\u4e5d\u4e0b"]),
    ("\u9ad8\u4e2d", [r"\u9ad8\u4e2d"]),
    ("\u521d\u4e2d", [r"\u521d\u4e2d"]),
    ("\u5c0f\u5b66", [r"\u5c0f\u5b66"]),
]

TOPIC_GRADE_HINTS = [
    ("\u4e03\u5e74\u7ea7", ["\u6574\u5f0f", "\u5355\u9879\u5f0f", "\u591a\u9879\u5f0f"]),
]

UNIT_MARKER_PATTERN = re.compile(r"(第[一二三四五六七八九十]+单元)")


def read_txt_file(file_path):
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            return file_path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return file_path.read_text(encoding="utf-8", errors="ignore")


def read_docx_file(file_path):
    if Document is None:
        raise RuntimeError("python-docx is required to import docx files.")
    document = Document(file_path)
    lines = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            lines.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                cell_text = " ".join(paragraph.text.strip() for paragraph in cell.paragraphs if paragraph.text.strip())
                if cell_text:
                    cells.append(cell_text)
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def read_pdf_file(file_path):
    if PdfReader is None:
        raise RuntimeError("pypdf is required to import pdf files.")
    reader = PdfReader(str(file_path))
    parts = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        if page_text.strip():
            parts.append(page_text)
    return "\n".join(parts)


def load_file_text(file_path):
    suffix = file_path.suffix.lower()
    if suffix == ".txt":
        return read_txt_file(file_path)
    if suffix == ".docx":
        return read_docx_file(file_path)
    if suffix == ".pdf":
        return read_pdf_file(file_path)
    raise RuntimeError(f"Unsupported file type: {suffix}")


def file_hash(file_path):
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_input_files(input_dir):
    root = Path(input_dir)
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            yield path


def normalize_text(value):
    return (value or "").strip()


def infer_subject_from_text(text):
    source_text = normalize_text(text).lower()
    if not source_text:
        return ""
    for subject, keywords in SUBJECT_KEYWORDS_V2:
        for keyword in keywords:
            if keyword.lower() in source_text:
                return subject
    return ""


def infer_grade_from_text(text):
    source_text = normalize_text(text)
    if not source_text:
        return ""
    for grade, patterns in GRADE_PATTERNS_V2:
        for pattern in patterns:
            if re.search(pattern, source_text, re.IGNORECASE):
                return grade
    return ""


def infer_grade_from_topic_text(text, subject=""):
    source_text = normalize_text(text)
    if not source_text:
        return ""
    if subject and subject != "数学":
        return ""
    for grade, keywords in TOPIC_GRADE_HINTS:
        if any(keyword in source_text for keyword in keywords):
            return grade
    return ""


def infer_grade_from_repository_context(repository, file_path, subject="", content_text=""):
    if repository is None:
        return ""

    resolved_path = Path(file_path)
    file_name = resolved_path.name
    unit_match = UNIT_MARKER_PATTERN.search(file_name)
    unit_marker = unit_match.group(1) if unit_match else ""
    parent_dir = str(resolved_path.parent)
    subject = normalize_text(subject)
    content_text = normalize_text(content_text)

    scores = Counter()
    for peer in repository.list_files():
        peer_path = Path(peer["file_path"])
        if peer_path == resolved_path:
            continue
        if str(peer_path.parent) != parent_dir:
            continue

        peer_grade = infer_grade_from_text(peer["filename"])
        if not peer_grade:
            continue

        score = 1
        if unit_marker and unit_marker in peer["filename"]:
            score += 4
        if subject and subject in peer["filename"]:
            score += 2
        if any(keyword in file_name for keyword in ("期中", "期末", "试卷", "试题")) and any(
            keyword in peer["filename"] for keyword in ("期中", "期末", "试卷", "试题")
        ):
            score += 2
        if "知识记诵手册" in file_name and "知识记诵手册" not in peer["filename"]:
            score += 2

        scores[peer_grade] += score

    if scores:
        top_two = scores.most_common(2)
        if len(top_two) == 1 or top_two[0][1] >= top_two[1][1] + 2:
            return top_two[0][0]

    return infer_grade_from_topic_text(content_text or file_name, subject=subject)


def infer_metadata_for_path(file_path, default_subject="", default_grade="", content_text="", repository=None):
    resolved_path = Path(file_path)
    file_name = resolved_path.name
    directory_parts = list(resolved_path.parent.parts)

    subject = normalize_text(default_subject) or infer_subject_from_text(file_name)
    grade = normalize_text(default_grade) or infer_grade_from_text(file_name)

    if not subject:
        for part in reversed(directory_parts):
            subject = infer_subject_from_text(part)
            if subject:
                break

    if not grade:
        for part in reversed(directory_parts):
            grade = infer_grade_from_text(part)
            if grade:
                break

    content_source = normalize_text(content_text)
    if content_source:
        if not subject:
            subject = infer_subject_from_text(content_source)
        if not grade:
            grade = infer_grade_from_text(content_source)

    if not grade:
        grade = infer_grade_from_topic_text(content_source or file_name, subject=subject)

    if not grade:
        grade = infer_grade_from_repository_context(
            repository,
            resolved_path,
            subject=subject,
            content_text=content_source,
        )

    warnings = []
    if not subject:
        warnings.append("subject")
    if not grade:
        warnings.append("grade")

    return {
        "subject": subject,
        "grade": grade,
        "warnings": warnings,
        "source_path": str(resolved_path),
    }


def build_metadata_hint_text(blocks, limit=6):
    snippets = []
    for block in blocks[:limit]:
        raw = normalize_text(block.get("raw_content", ""))
        if raw:
            snippets.append(raw[:300])
    return "\n".join(snippets)


def refresh_missing_metadata(repository):
    refreshed = {"files_touched": 0, "questions_subject_filled": 0, "questions_grade_filled": 0}
    for file_record in repository.list_files():
        needs_refresh = repository.file_needs_metadata_refresh(file_record["id"]) or repository.file_blocks_need_metadata_refresh(
            file_record["id"]
        )
        if not needs_refresh:
            continue
        blocks = repository.list_question_blocks_for_file(file_record["id"])
        metadata = infer_metadata_for_path(
            file_record["file_path"],
            content_text=build_metadata_hint_text(blocks),
            repository=repository,
        )
        if not metadata["subject"] and not metadata["grade"]:
            continue
        summary = repository.fill_missing_metadata(file_record["id"], subject=metadata["subject"], grade=metadata["grade"])
        if summary["questions_subject_filled"] or summary["questions_grade_filled"]:
            refreshed["files_touched"] += 1
            refreshed["questions_subject_filled"] += summary["questions_subject_filled"]
            refreshed["questions_grade_filled"] += summary["questions_grade_filled"]
    return refreshed


def import_paths(
    input_paths,
    db_path=None,
    subject="",
    grade="",
    chapter="",
    section="",
    difficulty="",
    rebuild_index=False,
):
    repository = QuestionRepository(db_path or DEFAULT_DB_PATH)
    summary = {
        "imported_files": 0,
        "skipped_files": 0,
        "failed_files": 0,
        "imported_questions": 0,
        "errors": [],
        "inference_warnings": [],
    }

    for file_path in input_paths:
        path = Path(file_path)
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue

        stat = path.stat()
        content_hash = file_hash(path)
        existing = repository.get_file_by_path(path)
        if (
            existing
            and existing["content_hash"] == content_hash
            and int(existing["modified_ns"]) == int(stat.st_mtime_ns)
            and existing["parse_status"] == "success"
            and not repository.file_needs_metadata_refresh(existing["id"])
        ):
            summary["skipped_files"] += 1
            continue

        file_record = repository.upsert_file(
            file_path=path,
            file_type=path.suffix.lower().lstrip("."),
            file_size=stat.st_size,
            modified_ns=stat.st_mtime_ns,
            content_hash=content_hash,
        )
        try:
            content_text = load_file_text(path)
            question_blocks = extract_question_blocks(
                content_text,
                subject="",
                grade="",
            )
            inferred = infer_metadata_for_path(
                path,
                default_subject=subject,
                default_grade=grade,
                content_text=build_metadata_hint_text(question_blocks),
                repository=repository,
            )
            if inferred["warnings"]:
                summary["inference_warnings"].append(
                    {
                        "file": str(path),
                        "missing": inferred["warnings"],
                    }
                )
            for block in question_blocks:
                if inferred["subject"] and not block.get("subject"):
                    block["subject"] = inferred["subject"]
                if inferred["grade"] and not block.get("grade"):
                    block["grade"] = inferred["grade"]
            stored_blocks = repository.replace_question_blocks_for_file(file_record["id"], question_blocks)
            question_records = []
            for block in stored_blocks:
                try:
                    question_record = structure_question_block(
                        block,
                        file_id=file_record["id"],
                        subject=inferred["subject"],
                        grade=inferred["grade"],
                        chapter=chapter,
                        section=section,
                        difficulty=difficulty,
                        block_id=block["id"],
                    )
                    repository.mark_question_block_status(block["id"], "success", "")
                    question_records.append(question_record)
                except Exception as exc:
                    repository.mark_question_block_status(block["id"], "failed", str(exc))
            question_records = [record for record in question_records if should_keep_question_record(record)]
            repository.replace_questions_for_file(file_record["id"], question_records)
            repository.mark_file_status(file_record["id"], "success", "")
            summary["imported_files"] += 1
            summary["imported_questions"] += len(question_records)
        except Exception as exc:
            repository.mark_file_status(file_record["id"], "failed", str(exc))
            summary["failed_files"] += 1
            summary["errors"].append({"file": str(path), "error": str(exc)})

    if rebuild_index:
        repository.rebuild_index()
    refresh_summary = refresh_missing_metadata(repository)
    summary.update(refresh_summary)
    return summary


def build_argument_parser():
    parser = argparse.ArgumentParser(description="Import question files into SQLite question bank.")
    parser.add_argument("--input-dir", required=True, help="Directory containing docx/pdf/txt files.")
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH), help="SQLite database path.")
    parser.add_argument("--subject", default="", help="Default subject for imported questions.")
    parser.add_argument("--grade", default="", help="Default grade for imported questions.")
    parser.add_argument("--chapter", default="", help="Default chapter for imported questions.")
    parser.add_argument("--section", default="", help="Default section for imported questions.")
    parser.add_argument("--difficulty", default="", help="Default difficulty for imported questions.")
    parser.add_argument("--rebuild-index", action="store_true", help="Rebuild the FTS index after import.")
    return parser


def main():
    parser = build_argument_parser()
    args = parser.parse_args()
    paths = list(iter_input_files(args.input_dir))
    summary = import_paths(
        paths,
        db_path=args.db_path,
        subject=args.subject,
        grade=args.grade,
        chapter=args.chapter,
        section=args.section,
        difficulty=args.difficulty,
        rebuild_index=args.rebuild_index,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
