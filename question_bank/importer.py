import argparse
import hashlib
import json
import re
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
from .parsing import extract_all_question_blocks, question_to_record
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
    for subject, keywords in SUBJECT_KEYWORDS:
        for keyword in keywords:
            if keyword.lower() in source_text:
                return subject
    return ""


def infer_grade_from_text(text):
    source_text = normalize_text(text)
    if not source_text:
        return ""
    for grade, patterns in GRADE_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, source_text, re.IGNORECASE):
                return grade
    return ""


def infer_metadata_for_path(file_path, default_subject="", default_grade=""):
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
            inferred = infer_metadata_for_path(path, default_subject=subject, default_grade=grade)
            if inferred["warnings"]:
                summary["inference_warnings"].append(
                    {
                        "file": str(path),
                        "missing": inferred["warnings"],
                    }
                )
            question_blocks = extract_all_question_blocks(content_text)
            question_records = [
                question_to_record(
                    block,
                    file_id=file_record["id"],
                    subject=inferred["subject"],
                    grade=inferred["grade"],
                    chapter=chapter,
                    section=section,
                    difficulty=difficulty,
                )
                for block in question_blocks
            ]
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
