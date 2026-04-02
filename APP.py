import base64
import html
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from collections import Counter
from copy import deepcopy
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

import streamlit as st
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.shape import InlineShape
from docx.shared import Emu, Inches, Pt
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn

try:
    from PIL import Image
except ImportError:
    Image = None

try:
    from docx import Document
except ImportError:
    Document = None

from question_bank.db import DEFAULT_DB_PATH
from question_bank.exporter import build_docx_from_question_ids
from question_bank.importer import import_paths
from question_bank.repository import QuestionRepository
from question_bank.text_utils import normalize_math_text


st.set_page_config(page_title="\u8d85\u718a\u52a9\u6559", layout="wide")

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
SYNC_CONFIG_PATH = PROJECT_ROOT / "sync_config.json"
TEMP_IMAGE_DIR = Path(tempfile.gettempdir()) / "superbear_figures"
SEARCH_INDEX_PATH = PROJECT_ROOT / "search_index.sqlite3"
QUESTION_BANK_DB_PATH = Path(os.environ.get("PUDDING_QUESTION_DB", str(DEFAULT_DB_PATH)))
SHARED_SEARCH_API_URL = os.environ.get("PUDDING_SHARED_SEARCH_URL", "http://127.0.0.1:8765")
SUCCESS_MESSAGE = "\u2728 \u8d44\u6599\u5df2\u5b58\u5165\u8d85\u718a\u8d44\u6599\u5e93\uff01"
SYNC_SUCCESS_TEMPLATE = "\u2728 \u5df2\u4ece\u540c\u6b65\u6587\u4ef6\u5939\u5bfc\u5165 {imported} \u4e2a\u6587\u4ef6\uff0c\u8df3\u8fc7 {skipped} \u4e2a\u91cd\u590d\u6587\u4ef6\u3002"
UPLOAD_TYPES = ["pdf", "docx", "pptx", "txt", "png", "jpg", "jpeg", "webp"]
SEARCHABLE_TYPES = [".txt", ".docx"]

LABEL_APP = "\u8d85\u718a\u52a9\u6559"
LABEL_PROFILE = "\u4e2a\u4eba\u4e2d\u5fc3"
LABEL_HISTORY = "\u5386\u53f2\u6587\u6863"
LABEL_THEME = "\u4e3b\u9898\u8bbe\u7f6e"
LABEL_COLOR = "\u989c\u8272"
LABEL_BG_BUTTON = "\U0001f353\U0001f43b \u81ea\u5b9a\u4e49\u80cc\u666f"
LABEL_BG_UPLOAD = "\u4e0a\u4f20\u81ea\u5b9a\u4e49\u80cc\u666f\u56fe\u7247"
LABEL_SEARCH_PLACEHOLDER = "\u641c\u7d22\u8bb2\u4e49\u3001\u77e5\u8bc6\u70b9..."
LABEL_UPDATE_BUTTON = "\U0001f353\U0001f43b \u8d44\u6599\u66f4\u65b0"
LABEL_UPLOAD = "\u8bf7\u9009\u62e9\u8981\u5bfc\u5165\u7684\u6587\u4ef6\u8d44\u6599..."
LABEL_SYNC_FOLDER = "\u540c\u6b65\u8d44\u6599\u5e93\u6587\u4ef6\u5939"
LABEL_SYNC_HINT = "\u4f8b\u5982\uff1aD:\\\u767e\u5ea6\u7f51\u76d8\\\u5e03\u4e01\u52a9\u6559\u8d44\u6599"
LABEL_SYNC_BUTTON = "\U0001f504 \u626b\u63cf\u5e76\u5bfc\u5165\u540c\u6b65\u6587\u4ef6\u5939"
LABEL_SYNC_NOTE = "\u5efa\u8bae\u628a\u767e\u5ea6\u7f51\u76d8\u540c\u6b65\u76d8\u6307\u5411\u8fd9\u4e2a\u6587\u4ef6\u5939\uff0c\u5c31\u4e0d\u7528\u518d\u9010\u4e2a\u4e0b\u8f7d\u4e0a\u4f20\u4e86\u3002"
LABEL_GRADE = "\u5e74\u7ea7"
LABEL_SUBJECT = "\u79d1\u76ee"
LABEL_QUESTION_TYPE = "\u9898\u578b"
LABEL_KNOWLEDGE_POINT = "\u77e5\u8bc6\u70b9"
LABEL_DOCS = "\u76f8\u5173\u6587\u6863"
LABEL_EXTRACT = "\u81ea\u7531\u63d0\u53d6"
LABEL_EMPTY_DOCS = "\u6682\u65e0\u8bb2\u4e49"
LABEL_DOC_ITEM_ICON = "\U0001f4da"
LABEL_GENERATE_ARCHIVE = "\u5f00\u59cb\u5f52\u6863\u5e76\u751f\u6210\u7b54\u6848"
LABEL_DOWNLOAD_ARCHIVE = "\u4e0b\u8f7d\u7cbe\u9009\u8bb2\u4e49"
LABEL_RESULTS_TITLE = "\u68c0\u7d22\u7ed3\u679c"
LABEL_RELATED_RESULTS = "\u76f8\u5173\u6587\u6863\u4e0b\u8f7d"
LABEL_EXTRACT_RESULTS = "\u81ea\u7531\u63d0\u53d6\u6a21\u5f0f"
LABEL_DOWNLOAD_FULL = "\u76f4\u63a5\u4e0b\u8f7d\u5168\u6848"
LABEL_NO_RELATED_DOCS = "\u6682\u65e0\u53ef\u76f4\u63a5\u4e0b\u8f7d\u7684\u539f\u59cb\u6587\u6863\u3002"
LABEL_NO_MATCH = "\u672a\u627e\u5230\u5339\u914d\u5185\u5bb9\uff0c\u8bf7\u5c1d\u8bd5\u5176\u4ed6\u5173\u952e\u8bcd\u3002"
LABEL_NO_SELECTION = "\u8bf7\u5148\u52fe\u9009\u60f3\u8981\u5f52\u6863\u7684\u9898\u76ee\u3002"
LABEL_DOCX_MISSING = "\u5f53\u524d\u73af\u5883\u672a\u5b89\u88c5 python-docx\uff0c\u6682\u65f6\u65e0\u6cd5\u8bfb\u53d6\u6216\u5bfc\u51fa docx \u6587\u4ef6\u3002"
LABEL_READ_ERROR = "\u90e8\u5206\u6587\u6863\u8bfb\u53d6\u5931\u8d25\uff0c\u5df2\u4e3a\u60a8\u8df3\u8fc7\u5f02\u5e38\u6587\u4ef6\u3002"
LABEL_ARCHIVE_READY = "\u2728 \u7cbe\u9009\u8bb2\u4e49\u5df2\u751f\u6210\uff0c\u53ef\u4e0b\u8f7d\u65b0\u6587\u6863\u3002"
LABEL_ANSWER_SECTION = "\u53c2\u8003\u7b54\u6848"
LABEL_ARCHIVE_PREVIEW = "\u7cbe\u9009\u9898\u76ee"
LABEL_FULL_PREVIEW = "\u9898\u76ee\u5b8c\u6574\u9884\u89c8"
LABEL_ARCHIVE_BOOK_TITLE = "\u8d85\u718a\u52a9\u6559-\u7cbe\u9009\u4e60\u9898\u96c6"
LABEL_LOAD_MORE = "\u52a0\u8f7d\u66f4\u591a"
CHECKBOX_LABEL = "\u5f52\u6863"
CARD_PICK_LABEL = "\u52fe\u9009\u6b64\u9898"
SELECTED_DOC_TEMPLATE = "\u2728 \u5df2\u9009\u4e2d\uff1a{file_name}\uff0c\u51c6\u5907\u4e3a\u60a8\u68c0\u7d22\u77e5\u8bc6\u70b9\u3002"
RESULT_FROM_TEMPLATE = "\u6765\u81ea {file_name} \u7684\u76f8\u5173\u5185\u5bb9"
ARCHIVE_FILENAME = "\u7cbe\u9009\u8bb2\u4e49.docx"
RESULT_BUCKET_FILTER_OPTIONS = ["全部", "阅读", "作文", "古诗文", "名著", "病句", "语言运用", "综合实践", "选择", "填空", "解答", "其他"]
DISPLAY_BUCKET_LABELS = {
    "reading": "阅读",
    "writing": "作文",
    "classical": "古诗文",
    "classic": "名著",
    "sentence": "病句",
    "language": "语言运用",
    "practice": "综合实践",
    "objective": "选择",
    "fill_blank": "填空",
    "subjective": "解答",
    "other": "其他",
}
ERROR_DATA_DIR = "`data` \u5f53\u524d\u662f\u6587\u4ef6\uff0c\u4e0d\u662f\u6587\u4ef6\u5939\uff0c\u6682\u65f6\u65e0\u6cd5\u5b58\u50a8\u4e0a\u4f20\u8d44\u6599\u3002"
ERROR_SYNC_FOLDER_REQUIRED = "\u8bf7\u5148\u586b\u5199\u8981\u540c\u6b65\u7684\u8d44\u6599\u6587\u4ef6\u5939\u8def\u5f84\u3002"
ERROR_SYNC_FOLDER_NOT_FOUND = "\u627e\u4e0d\u5230\u8fd9\u4e2a\u540c\u6b65\u6587\u4ef6\u5939\uff0c\u8bf7\u786e\u8ba4\u8def\u5f84\u662f\u5426\u6b63\u786e\u3002"
ERROR_SYNC_FOLDER_NOT_DIR = "\u586b\u5199\u7684\u540c\u6b65\u8def\u5f84\u4e0d\u662f\u6587\u4ef6\u5939\uff0c\u6682\u65f6\u65e0\u6cd5\u626b\u63cf\u3002"
ERROR_SYNC_NO_FILES = "\u8fd9\u4e2a\u540c\u6b65\u6587\u4ef6\u5939\u91cc\u6682\u65e0\u53ef\u5bfc\u5165\u7684\u8d44\u6599\u6587\u4ef6\u3002"
ERROR_SYNC_IMPORT = "\u540c\u6b65\u5bfc\u5165\u8fc7\u7a0b\u4e2d\u9047\u5230\u95ee\u9898\uff1a{message}"
EMU_PER_INCH = 914400
POINTS_PER_INCH = 72
PREVIEW_MAX_WIDTH_PX = 320
PREVIEW_MIN_WIDTH_PX = 12
EXPORT_MAX_WIDTH_INCHES = 5.6
EXPORT_MIN_WIDTH_INCHES = 0.22
MAX_SNIPPETS_PER_DOCUMENT = 4

QUESTION_START_PATTERN = re.compile(r"^\s*(?:\d+[\.、\s\)]|\(\d+\)|\uff08\d+\uff09)")
OPTION_MARKER_PATTERN = re.compile(r"(?<![A-Z])([A-D\uff21-\uff24])(?:[.\u3002\u3001:\uff1a]|\)|\uff09)")
STOP_MARKER_PATTERN = re.compile(
    r"^\s*(?:\u89e3\u6790|\u7b54\u6848|\u91cd\u70b9|\u96be\u70b9|\u91cd\u70b9/\u96be\u70b9)"
)
K_ATTRIBUTE_PATTERN = re.compile(r"^\s*K[\u2014\-]")
SPECIAL_PREFIX_PATTERN = re.compile(r"^[|\u2022\u00b7\u25aa\u25c6\u25c7\u25cb\u25cf\u203b]+")
BLANK_FILL_PATTERN = re.compile(r"_{3,}")
NUMBER_PREFIX_PATTERN = re.compile(r"^(\s*(?:\d+[\.、\s\)]|\(\d+\)|\uff08\d+\uff09))")
FIGURE_TOKEN_PATTERN = re.compile(r"(\[FIG:(\d+)\])")
FIGURE_PLACEHOLDER_PATTERN = re.compile(r"\[FIG(?::(\d+))?\]")

SUPERSCRIPT_UNICODE_MAP = {
    "\u2070": "0",
    "\u00b9": "1",
    "\u00b2": "2",
    "\u00b3": "3",
    "\u2074": "4",
    "\u2075": "5",
    "\u2076": "6",
    "\u2077": "7",
    "\u2078": "8",
    "\u2079": "9",
    "\u207a": "+",
    "\u207b": "-",
    "\u207c": "=",
    "\u207d": "(",
    "\u207e": ")",
    "\u207f": "n",
    "\u2071": "i",
}

SUBSCRIPT_UNICODE_MAP = {
    "\u2080": "0",
    "\u2081": "1",
    "\u2082": "2",
    "\u2083": "3",
    "\u2084": "4",
    "\u2085": "5",
    "\u2086": "6",
    "\u2087": "7",
    "\u2088": "8",
    "\u2089": "9",
    "\u208a": "+",
    "\u208b": "-",
    "\u208c": "=",
    "\u208d": "(",
    "\u208e": ")",
    "\u2090": "a",
    "\u2091": "e",
    "\u2092": "o",
    "\u2093": "x",
    "\u2095": "h",
    "\u2096": "k",
    "\u2097": "l",
    "\u2098": "m",
    "\u2099": "n",
    "\u209a": "p",
    "\u209b": "s",
    "\u209c": "t",
}

SPECIAL_SYMBOL_MAP = {
    "\u00d7": "*",
    "\u00f7": "/",
    "\u2248": "~=",
    "\u2264": "<=",
    "\u2265": ">=",
}

DISPLAY_SUPERSCRIPT_MAP = {
    "0": "\u2070",
    "1": "\u00b9",
    "2": "\u00b2",
    "3": "\u00b3",
    "4": "\u2074",
    "5": "\u2075",
    "6": "\u2076",
    "7": "\u2077",
    "8": "\u2078",
    "9": "\u2079",
    "+": "\u207a",
    "-": "\u207b",
    "=": "\u207c",
    "(": "\u207d",
    ")": "\u207e",
    "n": "\u207f",
    "i": "\u2071",
}

DISPLAY_SUBSCRIPT_MAP = {
    "0": "\u2080",
    "1": "\u2081",
    "2": "\u2082",
    "3": "\u2083",
    "4": "\u2084",
    "5": "\u2085",
    "6": "\u2086",
    "7": "\u2087",
    "8": "\u2088",
    "9": "\u2089",
    "+": "\u208a",
    "-": "\u208b",
    "=": "\u208c",
    "(": "\u208d",
    ")": "\u208e",
    "a": "\u2090",
    "e": "\u2091",
    "o": "\u2092",
    "x": "\u2093",
    "h": "\u2095",
    "k": "\u2096",
    "l": "\u2097",
    "m": "\u2098",
    "n": "\u2099",
    "p": "\u209a",
    "s": "\u209b",
    "t": "\u209c",
}


def init_state():
    saved_sync_folder = load_sync_folder()
    defaults = {
        "searched": False,
        "query": "",
        "update_open": False,
        "theme_color": "#FF7FA2",
        "bg_image": None,
        "show_bg_uploader": False,
        "upload_notice": "",
        "upload_error": "",
        "last_saved_upload_id": "",
        "selected_document": "",
        "result_mode": LABEL_DOCS,
        "visible_extract_count": 8,
        "search_results": [],
        "search_errors": [],
        "archive_content": "",
        "generated_answers": "",
        "archive_bytes": b"",
        "sync_folder": saved_sync_folder,
        "search_index_ready": False,
        "search_index_status": "",
        "search_backend_status": "",
        "search_backend_shared": False,
        "search_results_detailed": False,
        "extract_results": [],
        "extract_errors": [],
        "extract_source_label": "",
        "extract_source_labels": [],
        "filter_subject": "",
        "filter_grade": "",
        "filter_question_type": "",
        "filter_knowledge_point": "",
        "result_bucket_filter": "全部",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def import_files_into_question_bank(file_paths):
    try:
        return import_paths(file_paths, db_path=QUESTION_BANK_DB_PATH, rebuild_index=True)
    except Exception as exc:
        return {"errors": [{"file": "", "error": str(exc)}]}


def format_question_result(item, index):
    raw_text = (item.get("raw_content") or item.get("stem") or "").strip()
    stem_text = (item.get("stem") or raw_text).strip()
    lines = [line for line in raw_text.splitlines() if line.strip()]
    snippet = clean_result_preview_text(item.get("snippet") or raw_text[:180])
    sources = item.get("sources") or []
    source_count = int(item.get("source_count") or max(len(sources), 1))
    display_bucket = item.get("display_bucket", "")
    display_bucket_label = DISPLAY_BUCKET_LABELS.get(display_bucket, item.get("display_bucket_label", "") or "其他")
    return {
        "id": f"question-{item.get('block_id', item.get('question_id', item.get('id', index)))}",
        "question_id": item.get("question_id", item.get("id")),
        "block_id": item.get("block_id", item.get("id")),
        "file_name": item.get("file_name") or item.get("filename", ""),
        "content": clean_result_preview_text(raw_text),
        "lines": lines or ([stem_text] if stem_text else []),
        "line_items": [{"text": line, "images": []} for line in (lines or ([stem_text] if stem_text else []))],
        "image_paths": [],
        "image_specs": [],
        "source_path": item.get("source_path") or item.get("file_path", ""),
        "char_count": len(stem_text.replace("\n", "")),
        "score": item.get("score", 0),
        "snippet": snippet,
        "shared_summary": False,
        "subject": item.get("subject", ""),
        "grade": item.get("grade", ""),
        "question_type": item.get("question_type", ""),
        "knowledge_point": item.get("knowledge_point", ""),
        "answer": item.get("answer", ""),
        "analysis": item.get("analysis", ""),
        "source_ref": item.get("source_ref", ""),
        "raw_content": raw_text,
        "dedup_hash": item.get("dedup_hash", ""),
        "source_count": source_count,
        "sources": sources,
        "display_bucket": display_bucket,
        "display_bucket_label": display_bucket_label,
    }


def clean_result_preview_text(text):
    cleaned_lines = []
    pending_blank = False
    for raw_line in (text or "").replace("\r\n", "\n").splitlines():
        line = raw_line.strip()
        line = SPECIAL_PREFIX_PATTERN.sub("", line).strip()
        line = re.sub(r"\s+", " ", line)
        line = re.sub(r"[·•|]{2,}", " ", line).strip()
        if not line:
            if cleaned_lines:
                pending_blank = True
            continue
        if pending_blank:
            cleaned_lines.append("")
            pending_blank = False
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines).strip()


def get_source_selector_key(item, scope="search"):
    return f"{scope}_source_choice_{item['id']}"


def resolve_item_with_selected_source(item, scope="search"):
    sources = item.get("sources") or []
    if not sources:
        return item

    selector_key = get_source_selector_key(item, scope=scope)
    selected_question_id = st.session_state.get(selector_key, item.get("question_id"))
    selected_source = next(
        (source for source in sources if source.get("question_id") == selected_question_id),
        None,
    )
    if selected_source is None:
        selected_source = sources[0]
        st.session_state[selector_key] = selected_source.get("question_id")

    resolved_item = dict(item)
    resolved_item["question_id"] = selected_source.get("question_id", item.get("question_id"))
    resolved_item["file_name"] = selected_source.get("file_name", item.get("file_name", ""))
    resolved_item["source_path"] = selected_source.get("source_path", item.get("source_path", ""))
    resolved_item["source_ref"] = selected_source.get("source_ref", item.get("source_ref", ""))
    resolved_item["selected_source_question_id"] = resolved_item["question_id"]
    return resolved_item


def render_source_selector(item, scope="search"):
    sources = item.get("sources") or []
    if len(sources) <= 1:
        return resolve_item_with_selected_source(item, scope=scope)

    selector_key = get_source_selector_key(item, scope=scope)
    options = [source.get("question_id") for source in sources if source.get("question_id")]
    labels = {
        source.get("question_id"): (
            f"{source.get('file_name') or '未知来源'}"
            + (f" · 题号 {source.get('source_ref')}" if source.get("source_ref") else "")
        )
        for source in sources
        if source.get("question_id")
    }
    if selector_key not in st.session_state and options:
        st.session_state[selector_key] = options[0]
    st.selectbox(
        "来源",
        options,
        key=selector_key,
        format_func=lambda value: labels.get(value, str(value)),
        label_visibility="collapsed",
    )
    return resolve_item_with_selected_source(item, scope=scope)


def query_question_bank_locally(query, limit=24):
    repository = QuestionRepository(QUESTION_BANK_DB_PATH)
    payload = repository.search_questions(
        query=query,
        subject=st.session_state.get("filter_subject", "").strip(),
        grade=st.session_state.get("filter_grade", "").strip(),
        question_type=st.session_state.get("filter_question_type", "").strip(),
        knowledge_point=st.session_state.get("filter_knowledge_point", "").strip(),
        page=1,
        page_size=limit,
    )
    return [format_question_result(item, index) for index, item in enumerate(payload["results"])]


@st.cache_data(show_spinner=False)
def load_question_filter_options(db_path_text):
    repository = QuestionRepository(Path(db_path_text))
    return repository.get_filter_options()


def clear_library_caches():
    st.cache_data.clear()


def get_allowed_suffixes(file_types):
    return {suffix if str(suffix).startswith(".") else f".{str(suffix).lower()}" for suffix in file_types}


def get_search_index_connection():
    connection = sqlite3.connect(SEARCH_INDEX_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def get_library_snapshot():
    library_dir = get_active_library_dir()
    if library_dir is None:
        return "", None
    file_entries = get_library_file_entries(SEARCHABLE_TYPES)
    snapshot_parts = []
    for path in file_entries:
        try:
            file_stat = path.stat()
        except OSError:
            continue
        snapshot_parts.append(f"{path}|{file_stat.st_mtime_ns}|{file_stat.st_size}")
    snapshot_text = "\n".join(snapshot_parts)
    return sha256(snapshot_text.encode("utf-8")).hexdigest(), library_dir


def ensure_search_index_tables():
    with get_search_index_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS indexed_documents (
                file_path TEXT PRIMARY KEY,
                relative_name TEXT NOT NULL,
                suffix TEXT NOT NULL,
                modified_ns INTEGER NOT NULL,
                file_size INTEGER NOT NULL,
                content_text TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_indexed_documents_relative_name
            ON indexed_documents(relative_name)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS index_meta (
                meta_key TEXT PRIMARY KEY,
                meta_value TEXT NOT NULL
            )
            """
        )


@st.cache_data(show_spinner=False)
def get_library_file_entries_cached(library_dir_text, allowed_suffixes):
    library_dir = Path(library_dir_text)
    suffixes = {suffix.lower() for suffix in allowed_suffixes}
    return sorted(
        [str(path) for path in library_dir.rglob("*") if path.is_file() and path.suffix.lower() in suffixes],
        key=str.lower,
    )


def handle_search():
    query = st.session_state.query.strip()
    has_filters = any(
        st.session_state.get(key, "").strip()
        for key in ("filter_subject", "filter_grade", "filter_question_type", "filter_knowledge_point")
    )
    st.session_state.archive_content = ""
    st.session_state.generated_answers = ""
    st.session_state.archive_bytes = b""
    st.session_state.visible_extract_count = 8
    st.session_state.extract_results = []
    st.session_state.extract_errors = []
    st.session_state.extract_source_label = ""
    st.session_state.extract_source_labels = []
    st.session_state.result_bucket_filter = "全部"
    if not query and not has_filters:
        st.session_state.searched = False
        st.session_state.search_results = []
        st.session_state.search_errors = []
        st.session_state.search_results_detailed = False
        return
    st.session_state.searched = True
    st.session_state.result_mode = LABEL_DOCS
    results, errors = search_documents(query)
    st.session_state.search_results = results
    st.session_state.search_errors = errors
    st.session_state.search_results_detailed = all(not item.get("shared_summary", False) for item in results)


def hex_to_rgb(hex_color):
    value = hex_color.lstrip("#")
    if len(value) != 6:
        return (255, 127, 162)
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def hex_to_hsl(hex_color):
    r, g, b = hex_to_rgb(hex_color)
    r /= 255
    g /= 255
    b /= 255
    max_c = max(r, g, b)
    min_c = min(r, g, b)
    l = (max_c + min_c) / 2
    if max_c == min_c:
        h = 0
        s = 0
    else:
        d = max_c - min_c
        s = d / (2 - max_c - min_c) if l > 0.5 else d / (max_c + min_c)
        if max_c == r:
            h = (g - b) / d + (6 if g < b else 0)
        elif max_c == g:
            h = (b - r) / d + 2
        else:
            h = (r - g) / d + 4
        h /= 6
    return h, s, l


def hsl_to_hex(h, s, l):
    if s == 0:
        r = g = b = l
    else:
        def hue_to_rgb(p, q, t):
            if t < 0:
                t += 1
            if t > 1:
                t -= 1
            if t < 1 / 6:
                return p + (q - p) * 6 * t
            if t < 1 / 2:
                return q
            if t < 2 / 3:
                return p + (q - p) * (2 / 3 - t) * 6
            return p

        q = l * (1 + s) if l < 0.5 else l + s - l * s
        p = 2 * l - q
        r = hue_to_rgb(p, q, h + 1 / 3)
        g = hue_to_rgb(p, q, h)
        b = hue_to_rgb(p, q, h - 1 / 3)
    return f"#{int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}"


def mix_with_white(hex_color, white_ratio=0.85):
    r, g, b = hex_to_rgb(hex_color)
    r = int(r * (1 - white_ratio) + 255 * white_ratio)
    g = int(g * (1 - white_ratio) + 255 * white_ratio)
    b = int(b * (1 - white_ratio) + 255 * white_ratio)
    return f"#{r:02X}{g:02X}{b:02X}"


def build_theme():
    accent = st.session_state.theme_color
    h, s, l = hex_to_hsl(accent)
    bg_hex = hsl_to_hex(h, min(max(s, 0.1), 0.2), 0.95)
    shadow_hex = hsl_to_hex(h, min(1.0, max(s, 0.5)), max(0.2, min(l - 0.2, 0.45)))
    accent_rgb = hex_to_rgb(accent)
    shadow_rgb = hex_to_rgb(shadow_hex)
    glow_rgba = f"rgba({accent_rgb[0]}, {accent_rgb[1]}, {accent_rgb[2]}, 0.25)"
    shadow_rgba = f"rgba({shadow_rgb[0]}, {shadow_rgb[1]}, {shadow_rgb[2]}, 0.35)"
    veil_hex = mix_with_white(accent, 0.85)
    veil_rgb = hex_to_rgb(veil_hex)
    veil_rgba = f"rgba({veil_rgb[0]}, {veil_rgb[1]}, {veil_rgb[2]}, 0.7)"
    return accent, bg_hex, glow_rgba, shadow_rgba, veil_rgba


def build_background_style():
    bg_style = ""
    bg_text_style = ""
    if st.session_state.bg_image:
        bg = st.session_state.bg_image
        bg_style = (
            f"background-image: url('data:{bg['mime']};base64,{bg['data']}');"
            "background-size: cover;"
            "background-position: center;"
            "background-repeat: no-repeat;"
        )
        bg_text_style = """
        .stApp h1,
        .stApp h2,
        .stApp h3,
        .stApp h4,
        .stApp p,
        .stApp label,
        .stApp .stMarkdown,
        .stApp .stMarkdown span,
        .stApp .stMarkdown p,
        .stApp .stSelectbox label,
        .stApp .stTextInput label {
            background: var(--theme-veil);
            padding: 2px 6px;
            border-radius: 8px;
            display: inline-block;
        }
        """
    return bg_style, bg_text_style


def render_styles():
    accent, bg_hex, glow_rgba, shadow_rgba, veil_rgba = build_theme()
    bg_style, bg_text_style = build_background_style()
    css = """
    <style>
        :root {
            --theme-color: ACCENT_COLOR;
            --theme-bg-fallback: ACCENT_BG;
            --theme-shadow: ACCENT_SHADOW;
            --theme-glow: ACCENT_GLOW;
            --theme-veil: ACCENT_VEIL;
            --theme-bg: color-mix(in srgb, var(--theme-color) 40%, white);
            --input-bg: color-mix(in srgb, var(--theme-color) 0%, white);
            --result-bg: color-mix(in srgb, var(--theme-color) 7%, white);
            --result-bg-strong: color-mix(in srgb, var(--theme-color) 12%, white);
        }
        .stApp {
            background-color: var(--theme-bg-fallback);
            background-color: var(--theme-bg);
            BG_STYLE
        }
        .title-wrap {
            text-align: center;
            margin-top: 6px;
            margin-bottom: 6px;
        }
        .cute-title {
            font-size: 56px;
            font-weight: 800;
            color: var(--theme-color);
            text-shadow: 0 0 6px var(--theme-shadow), 0 0 10px var(--input-bg);
            letter-spacing: 2px;
        }
        .notice-wrap {
            max-width: 760px;
            margin: 10px auto 0 auto;
        }
        .search-wrap {
            width: 33vw;
            min-width: 320px;
            margin: 0 auto;
        }
        .search-box {
            padding-bottom: 8px !important;
            overflow: visible !important;
        }
        .stTextInput,
        .stTextInput > div,
        .stTextInput > div > div {
            background: transparent !important;
            border: none !important;
            box-shadow: none !important;
            overflow: visible !important;
        }
        .stTextInput > div > div > input {
            border: 4px solid var(--theme-color) !important;
            border-radius: 28px !important;
            box-sizing: border-box !important;
            padding: 8px 20px !important;
            height: 64px !important;
            font-size: 18px !important;
            line-height: 1.5 !important;
            width: 100% !important;
            background: var(--input-bg) !important;
            outline: none !important;
            margin-bottom: 6px !important;
            box-shadow: 0 0 10px var(--theme-glow) !important;
        }
        .search-btn button {
            height: 64px;
            border-radius: 28px;
            background: var(--input-bg);
            border: 3px solid var(--theme-color);
            font-size: 30px;
            font-weight: 700;
            color: var(--theme-color);
            width: 100%;
            line-height: 64px;
            box-shadow: 0 0 8px var(--theme-glow);
        }
        .update-btn {
            text-align: center;
            margin-top: 30px;
        }
        .update-btn button {
            width: 85%;
            height: 56px;
            border-radius: 18px;
            background: var(--input-bg);
            border: 2px solid var(--theme-color);
            font-size: 18px;
            font-weight: 700;
            color: var(--theme-color);
            box-shadow: 0 0 10px var(--theme-glow);
        }
        .uploader-wrap {
            margin-top: 12px;
            text-align: center;
        }
        .card-btn {
            border-radius: 18px;
            padding: 16px 18px;
            background: linear-gradient(135deg, color-mix(in srgb, var(--theme-color) 10%, white), color-mix(in srgb, var(--theme-color) 4%, white));
            border: 2px solid var(--theme-color);
            font-size: 18px;
            font-weight: 700;
            display: flex;
            align-items: center;
            gap: 10px;
        }
        .card-btn span {
            font-size: 22px;
        }
        .top-search {
            margin: 4px auto 8px auto;
        }
        .sidebar-uploader,
        .uploader-wrap {
            display: flex;
            justify-content: center;
        }
        .sidebar-uploader .stFileUploader,
        .uploader-wrap .stFileUploader {
            width: 85% !important;
            max-width: 520px;
        }
        .sidebar-uploader .stFileUploader [data-testid="stFileUploaderDropzone"],
        .uploader-wrap .stFileUploader [data-testid="stFileUploaderDropzone"] {
            border: 2px solid var(--theme-color) !important;
            border-radius: 16px !important;
            background: color-mix(in srgb, var(--theme-color) 6%, white) !important;
            box-shadow: 0 0 10px var(--theme-glow) !important;
            padding: 12px !important;
        }
        [data-testid="stSidebar"] .stButton button {
            color: var(--theme-color) !important;
            border: 2px solid var(--theme-color) !important;
            background: color-mix(in srgb, var(--theme-color) 6%, white) !important;
            box-shadow: 0 0 8px var(--theme-glow) !important;
        }
        [data-testid="stSidebar"] .doc-empty {
            color: var(--theme-color);
            opacity: 0.8;
            font-weight: 600;
            padding: 6px 4px 2px 4px;
        }
        [data-testid="stSidebar"] .doc-list-label {
            color: var(--theme-color);
            font-weight: 700;
            margin: 8px 0 6px 0;
        }
        .result-section {
            max-width: 980px;
            margin: 18px auto 0 auto;
        }
        .result-card {
            border: 2px solid var(--theme-color);
            border-radius: 18px;
            background: linear-gradient(135deg, var(--result-bg), var(--result-bg-strong));
            padding: 18px 20px 0 20px;
            margin-bottom: 14px;
            box-shadow: 0 0 12px var(--theme-glow);
            overflow: hidden;
        }
        .result-card-title {
            color: var(--theme-color);
            font-size: 18px;
            font-weight: 800;
            margin-bottom: 10px;
            line-height: 1.45;
            letter-spacing: 0.01em;
        }
        .result-card-body {
            color: #4d3b3b;
            font-size: 15px;
            line-height: 1.8;
            min-height: 0;
            max-height: 320px;
            overflow-y: auto;
            padding: 4px 6px 6px 0;
            white-space: pre-wrap;
            word-wrap: break-word;
            font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
        }
        .result-card-body::-webkit-scrollbar {
            width: 10px;
        }
        .result-card-body::-webkit-scrollbar-thumb {
            background: color-mix(in srgb, var(--theme-color) 42%, white);
            border-radius: 999px;
        }
        .result-card-line {
            margin-bottom: 10px;
            word-break: break-word;
            white-space: pre-wrap;
            word-wrap: break-word;
            line-height: 1.8;
        }
        .result-card-line sup,
        .result-card-line sub {
            font-size: 0.8em;
            line-height: 0;
        }
        .result-card-gap {
            height: 8px;
        }
        .result-card-shell {
            border: 2px solid var(--theme-color);
            border-radius: 18px;
            background: linear-gradient(135deg, var(--result-bg), var(--result-bg-strong));
            padding: 16px 18px;
            margin-bottom: 14px;
            box-shadow: 0 0 12px var(--theme-glow);
        }
        .result-card-shell [data-testid="stVerticalBlockBorderWrapper"] {
            border: none !important;
            box-shadow: none !important;
            background: transparent !important;
        }
        .result-card-shell [data-testid="column"] {
            align-self: start;
        }
        .result-card-body img {
            display: block;
            max-width: min(100%, 360px);
            width: auto;
            height: auto;
            margin: 10px 0;
            border-radius: 14px;
            background: rgba(255, 255, 255, 0.75);
            padding: 6px;
            box-shadow: 0 4px 14px rgba(214, 123, 153, 0.18);
        }
        .fig-token {
            font-weight: 800;
            color: var(--theme-color);
            background: color-mix(in srgb, var(--theme-color) 10%, white);
            padding: 0 6px;
            border-radius: 999px;
        }
        .result-check-inline {
            padding-top: 40px;
        }
        .result-check-inline [data-testid="stCheckbox"] {
            display: flex;
            justify-content: center;
        }
        .archive-wrap {
            max-width: 980px;
            margin: 18px auto 24px auto;
        }
        .archive-wrap .stButton button,
        .archive-wrap .stDownloadButton button {
            border: 2px solid var(--theme-color) !important;
            color: var(--theme-color) !important;
            background: var(--input-bg) !important;
            box-shadow: 0 0 8px var(--theme-glow) !important;
        }
        .archive-wrap [data-testid="stCheckbox"] label,
        .archive-wrap [data-testid="stCheckbox"] span {
            color: var(--theme-color) !important;
            font-weight: 700;
        }
        .archive-wrap .result-check-inline [data-testid="stCheckbox"] label {
            min-height: auto !important;
        }
        .archive-wrap [data-testid="stCheckbox"] input {
            accent-color: var(--theme-color);
        }
        .mode-wrap {
            max-width: 980px;
            margin: 14px auto 12px auto;
        }
        .mode-wrap .stButton button {
            min-height: 104px !important;
            border-radius: 32px !important;
            border: 3px solid #f3a8bf !important;
            background: #FFF5F7 !important;
            color: var(--theme-color) !important;
            font-size: 26px !important;
            font-weight: 800 !important;
            box-shadow: 0 10px 24px rgba(255, 182, 193, 0.24) !important;
            transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease !important;
        }
        .mode-wrap .stButton button:hover {
            transform: translateY(-2px);
            border-color: var(--theme-color) !important;
            box-shadow: 0 14px 26px var(--theme-glow) !important;
        }
        .mode-wrap .stButton button[kind="primary"] {
            border-width: 5px !important;
            border-color: color-mix(in srgb, var(--theme-color) 85%, #d46b8c) !important;
            box-shadow: 0 0 0 4px color-mix(in srgb, var(--theme-color) 18%, white), 0 16px 28px var(--theme-glow) !important;
            background: linear-gradient(135deg, #FFF8FA, color-mix(in srgb, var(--theme-color) 10%, white)) !important;
        }
        BG_TEXT_STYLE
    </style>
    """
    css = css.replace("ACCENT_COLOR", accent)
    css = css.replace("ACCENT_BG", bg_hex)
    css = css.replace("ACCENT_SHADOW", shadow_rgba)
    css = css.replace("ACCENT_GLOW", glow_rgba)
    css = css.replace("ACCENT_VEIL", veil_rgba)
    css = css.replace("BG_STYLE", bg_style)
    css = css.replace("BG_TEXT_STYLE", bg_text_style)
    st.markdown(css, unsafe_allow_html=True)


def ensure_data_dir():
    if DATA_DIR.exists():
        if DATA_DIR.is_dir():
            return True, ""
        return False, ERROR_DATA_DIR
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return True, ""


def ensure_temp_image_dir():
    TEMP_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    return TEMP_IMAGE_DIR


def load_sync_folder():
    if not SYNC_CONFIG_PATH.exists():
        return ""
    try:
        payload = json.loads(SYNC_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(payload.get("sync_folder", "")).strip()


def save_sync_folder(folder_path):
    payload = {"sync_folder": folder_path.strip()}
    SYNC_CONFIG_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def get_file_hash(file_path):
    digest = sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_unique_target_path(target_path):
    if not target_path.exists():
        return target_path
    index = 1
    while True:
        candidate = target_path.with_name(f"{target_path.stem}_{index}{target_path.suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def import_file_to_library(source_path):
    target_path = DATA_DIR / source_path.name
    if target_path.exists():
        if target_path.stat().st_size == source_path.stat().st_size and get_file_hash(target_path) == get_file_hash(source_path):
            return "skipped", target_path
        target_path = make_unique_target_path(target_path)
    shutil.copy2(source_path, target_path)
    return "imported", target_path


def build_library_hash_index():
    index = {}
    allowed_suffixes = {f".{suffix.lower()}" for suffix in UPLOAD_TYPES}
    for entry in DATA_DIR.iterdir():
        if not entry.is_file() or entry.suffix.lower() not in allowed_suffixes:
            continue
        try:
            file_hash = get_file_hash(entry)
        except OSError:
            continue
        index.setdefault(file_hash, entry.name)
    return index


def sync_library_folder():
    folder_text = st.session_state.sync_folder.strip()
    if not folder_text:
        st.session_state.upload_error = ERROR_SYNC_FOLDER_REQUIRED
        st.session_state.upload_notice = ""
        return

    source_dir = Path(folder_text).expanduser()
    if not source_dir.exists():
        st.session_state.upload_error = ERROR_SYNC_FOLDER_NOT_FOUND
        st.session_state.upload_notice = ""
        return
    if not source_dir.is_dir():
        st.session_state.upload_error = ERROR_SYNC_FOLDER_NOT_DIR
        st.session_state.upload_notice = ""
        return

    ok, error_message = ensure_data_dir()
    if not ok:
        st.session_state.upload_error = error_message
        st.session_state.upload_notice = ""
        return

    save_sync_folder(folder_text)

    allowed_suffixes = {f".{suffix.lower()}" for suffix in UPLOAD_TYPES}
    source_files = sorted(
        [path for path in source_dir.rglob("*") if path.is_file() and path.suffix.lower() in allowed_suffixes],
        key=lambda path: str(path).lower(),
    )
    if not source_files:
        st.session_state.upload_error = ERROR_SYNC_NO_FILES
        st.session_state.upload_notice = ""
        return

    imported_count = 0
    skipped_count = 0
    imported_paths = []
    known_hashes = build_library_hash_index()
    try:
        for source_path in source_files:
            source_hash = get_file_hash(source_path)
            if source_hash in known_hashes:
                skipped_count += 1
                continue
            status, imported_path = import_file_to_library(source_path)
            if status == "imported":
                imported_count += 1
                known_hashes[source_hash] = source_path.name
                imported_paths.append(imported_path)
            else:
                skipped_count += 1
    except Exception as exc:
        st.session_state.upload_error = ERROR_SYNC_IMPORT.format(message=str(exc))
        st.session_state.upload_notice = ""
        return

    st.session_state.upload_error = ""
    st.session_state.upload_notice = SYNC_SUCCESS_TEMPLATE.format(imported=imported_count, skipped=skipped_count)
    clear_library_caches()
    if imported_paths:
        import_files_into_question_bank(imported_paths)
    try:
        ensure_search_index_ready(force=True)
    except Exception:
        pass


def save_uploaded_file(uploaded_file):
    upload_id = f"{uploaded_file.name}:{uploaded_file.size}"
    if st.session_state.last_saved_upload_id == upload_id:
        return

    ok, error_message = ensure_data_dir()
    if not ok:
        st.session_state.upload_error = error_message
        st.session_state.upload_notice = ""
        return

    target_path = DATA_DIR / Path(uploaded_file.name).name
    target_path.write_bytes(uploaded_file.getbuffer())
    st.session_state.last_saved_upload_id = upload_id
    st.session_state.upload_error = ""
    st.session_state.upload_notice = SUCCESS_MESSAGE
    clear_library_caches()
    import_files_into_question_bank([target_path])
    try:
        ensure_search_index_ready(force=True)
    except Exception:
        pass


def get_active_library_dir():
    ok, _ = ensure_data_dir()
    if ok:
        return DATA_DIR
    return None


def get_library_file_entries(file_types=None):
    library_dir = get_active_library_dir()
    if library_dir is None:
        return []
    suffixes = get_allowed_suffixes(file_types or UPLOAD_TYPES)
    return [Path(path_text) for path_text in get_library_file_entries_cached(str(library_dir.resolve()), tuple(sorted(suffixes)))]


def get_library_files():
    library_dir = get_active_library_dir()
    if library_dir is None:
        return []
    entries = []
    for path in get_library_file_entries():
        try:
            entries.append(str(path.relative_to(library_dir)))
        except ValueError:
            entries.append(path.name)
    return entries


def read_txt_file(file_path):
    for encoding in ("utf-8", "utf-8-sig", "gbk"):
        try:
            return file_path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return file_path.read_text(encoding="utf-8", errors="ignore")


def convert_script_text(text, mapping, fallback_prefix):
    if not text:
        return ""
    compact = "".join(mapping.get(char, char) for char in text)
    if len(compact) == 1:
        return f"{fallback_prefix}{compact}"
    return f"{fallback_prefix}({compact})"


def convert_inline_unicode_scripts(text):
    converted = []
    for char in text:
        if char in SUPERSCRIPT_UNICODE_MAP:
            converted.append(f"^{SUPERSCRIPT_UNICODE_MAP[char]}")
        elif char in SUBSCRIPT_UNICODE_MAP:
            converted.append(f"_{SUBSCRIPT_UNICODE_MAP[char]}")
        else:
            converted.append(char)
    return "".join(converted)


def prettify_math_expression(text):
    pretty = re.sub(r"sqrt\(", "\u221a(", text)

    def replace_super(match):
        token = match.group(1)
        return "".join(DISPLAY_SUPERSCRIPT_MAP.get(char, f"^{char}") for char in token)

    def replace_sub(match):
        token = match.group(1)
        return "".join(DISPLAY_SUBSCRIPT_MAP.get(char, f"_{char}") for char in token)

    pretty = re.sub(r"\^([0-9ni+\-=()])", replace_super, pretty)
    pretty = re.sub(r"_([0-9a-z+\-=()])", replace_sub, pretty)
    pretty = re.sub(r"\^\(([^)]+)\)", lambda match: "^(" + match.group(1) + ")", pretty)
    pretty = re.sub(r"\s{2,}", " ", pretty)
    return pretty


def normalize_math_expression(text):
    normalized = text
    for source, target in SPECIAL_SYMBOL_MAP.items():
        normalized = normalized.replace(source, target)
    normalized = re.sub(r"√\s*\(([^)]+)\)", r"sqrt(\1)", normalized)
    normalized = re.sub(r"√\s*([A-Za-z0-9_]+)", r"sqrt(\1)", normalized)
    return normalized


def normalize_math_expression(text):
    normalized = text
    for source, target in SPECIAL_SYMBOL_MAP.items():
        normalized = normalized.replace(source, target)
    normalized = re.sub(r"\u221a\s*\(([^)]+)\)", r"sqrt(\1)", normalized)
    normalized = re.sub(r"\u221a\s*([A-Za-z0-9_]+)", r"sqrt(\1)", normalized)
    normalized = normalized.replace("\u03c0", "π")
    return normalized


def build_inline_shape_paths(document, source_stem):
    if Document is None:
        return []
    ensure_temp_image_dir()
    image_paths = []
    for index, shape in enumerate(document.inline_shapes):
        try:
            blip = shape._inline.graphic.graphicData.pic.blipFill.blip
            rel_id = blip.embed
            image_part = document.part.related_parts[rel_id]
            content_type = getattr(image_part, "content_type", "image/png")
            extension = "." + content_type.split("/")[-1].split("+")[0]
            if extension == ".jpeg":
                extension = ".jpg"
            target_path = TEMP_IMAGE_DIR / f"{source_stem}_{index}{extension}"
            if not target_path.exists():
                target_path.write_bytes(image_part.blob)
            image_paths.append(str(target_path))
        except Exception:
            image_paths.append("")
    return image_paths


def normalize_math_expression(text):
    normalized = text
    for source, target in SPECIAL_SYMBOL_MAP.items():
        normalized = normalized.replace(source, target)
    normalized = re.sub(r"\u221a\s*\(([^)]+)\)", r"sqrt(\1)", normalized)
    normalized = re.sub(r"\u221a\s*([A-Za-z0-9_]+)", r"sqrt(\1)", normalized)
    normalized = normalized.replace(chr(960), "\u03c0")
    return normalized


def extract_run_content(run, image_context=None):
    chunks = []
    for child in run.element.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "t":
            chunks.append(child.text or "")
        elif tag == "tab":
            chunks.append(" ")
        elif tag == "br":
            chunks.append("\n")
        elif tag == "noBreakHyphen":
            chunks.append("-")
        elif tag == "sym":
            char_code = child.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}char")
            if char_code:
                try:
                    chunks.append(chr(int(char_code, 16)))
                except ValueError:
                    chunks.append("")
        elif tag in {"drawing", "pict", "object"}:
            if image_context is not None:
                token_index = image_context["cursor"]
                image_context["cursor"] += 1
                chunks.append(f"[FIG:{token_index}]")
            else:
                chunks.append("[FIG]")
    if chunks:
        return "".join(chunks)
    return run.text or ""


def render_run_text(run, image_context=None):
    text = extract_run_content(run, image_context=image_context)
    if not text:
        return ""
    if getattr(run.font, "superscript", False):
        return convert_script_text(text, {}, "^")
    if getattr(run.font, "subscript", False):
        return convert_script_text(text, {}, "_")
    return convert_inline_unicode_scripts(text)


def paragraph_to_text(paragraph, image_context=None):
    parts = []
    buffered_text = []
    buffered_mode = None

    def flush_buffer():
        nonlocal buffered_text, buffered_mode
        if not buffered_text:
            return
        token = "".join(buffered_text)
        if buffered_mode == "sup":
            parts.append(convert_script_text(token, {}, "^"))
        elif buffered_mode == "sub":
            parts.append(convert_script_text(token, {}, "_"))
        else:
            parts.append(convert_inline_unicode_scripts(token))
        buffered_text = []
        buffered_mode = None

    for run in paragraph.runs:
        text = extract_run_content(run, image_context=image_context)
        if not text:
            continue
        current_mode = "plain"
        if getattr(run.font, "superscript", False):
            current_mode = "sup"
        elif getattr(run.font, "subscript", False):
            current_mode = "sub"
        if current_mode != buffered_mode:
            flush_buffer()
            buffered_mode = current_mode
        buffered_text.append(text)

    flush_buffer()
    normalized = normalize_math_expression("".join(parts).strip())
    return prettify_math_expression(normalized)


def iter_block_items(parent):
    parent_element = parent.element.body if hasattr(parent, "element") else parent._tc
    for child in parent_element.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, parent)
        elif tag == "tbl":
            yield Table(child, parent)


def iter_docx_text_blocks(document, image_context=None):
    for block in iter_block_items(document):
        if isinstance(block, Paragraph):
            text = paragraph_to_text(block, image_context=image_context)
            for part in text.split("\n"):
                yield part
            continue
        row_texts = []
        for row in block.rows:
            cell_lines = []
            for cell in row.cells:
                paragraph_lines = []
                for paragraph in cell.paragraphs:
                    text = paragraph_to_text(paragraph, image_context=image_context)
                    paragraph_lines.extend(text.split("\n"))
                if paragraph_lines:
                    cell_lines.append(" / ".join(paragraph_lines))
            if cell_lines:
                row_texts.append(" | ".join(cell_lines))
        for row_text in row_texts:
            yield row_text


def read_docx_file(file_path):
    if Document is None:
        raise RuntimeError(LABEL_DOCX_MISSING)
    try:
        document = Document(file_path)
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc

    image_context = {"paths": build_inline_shape_paths(document, file_path.stem), "cursor": 0}
    parts = []
    try:
        for block_text in iter_docx_text_blocks(document, image_context=image_context):
            parts.append(block_text)
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc
    return "\n".join(parts), image_context["paths"]


def normalize_math_expression(text):
    normalized = text
    for source, target in SPECIAL_SYMBOL_MAP.items():
        normalized = normalized.replace(source, target)
    normalized = re.sub(r"\u221a\s*\(([^)]+)\)", r"sqrt(\1)", normalized)
    normalized = re.sub(r"\u221a\s*([A-Za-z0-9_]+)", r"sqrt(\1)", normalized)
    normalized = normalized.replace(chr(960), "\u03c0")
    return normalized


def save_related_image(document, rel_id, image_context):
    if not rel_id:
        return None
    if rel_id in image_context["rel_to_index"]:
        return image_context["rel_to_index"][rel_id]
    try:
        image_part = document.part.related_parts[rel_id]
        content_type = getattr(image_part, "content_type", "image/png")
        extension = "." + content_type.split("/")[-1].split("+")[0]
        if extension == ".jpeg":
            extension = ".jpg"
        target_index = len(image_context["paths"])
        target_path = TEMP_IMAGE_DIR / f"{image_context['source_stem']}_{target_index}{extension}"
        target_path.write_bytes(image_part.blob)
        stored_path = str(target_path)
        size_info = deepcopy(image_context["size_lookup"].get(rel_id, {"width_emu": None, "height_emu": None}))
        if extension.lower() in {".wmf", ".x-wmf", ".emf", ".x-emf"}:
            stored_path, scale_x, scale_y = convert_vector_image_to_png(target_path)
            if size_info["width_emu"]:
                size_info["width_emu"] = max(1, round(size_info["width_emu"] * scale_x))
            if size_info["height_emu"]:
                size_info["height_emu"] = max(1, round(size_info["height_emu"] * scale_y))
        image_context["paths"].append(stored_path)
        image_context["sizes"].append(size_info)
        image_context["rel_to_index"][rel_id] = target_index
        return target_index
    except Exception:
        return None


def convert_vector_image_to_png(source_path):
    source = Path(source_path)
    target = source.with_suffix(".png")
    if target.exists() and target.stat().st_size > 0:
        return str(target), 1.0, 1.0
    source_text = str(source).replace("'", "''")
    target_text = str(target).replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Drawing; "
        f"$src = '{source_text}'; "
        f"$dst = '{target_text}'; "
        "$img = [System.Drawing.Image]::FromFile($src); "
        "$bmp = New-Object System.Drawing.Bitmap([Math]::Max($img.Width * 4, 160), [Math]::Max($img.Height * 4, 160)); "
        "$graphics = [System.Drawing.Graphics]::FromImage($bmp); "
        "$graphics.Clear([System.Drawing.Color]::White); "
        "$graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic; "
        "$graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality; "
        "$graphics.DrawImage($img, 0, 0, $bmp.Width, $bmp.Height); "
        "$left = $bmp.Width; "
        "$top = $bmp.Height; "
        "$right = -1; "
        "$bottom = -1; "
        "for ($x = 0; $x -lt $bmp.Width; $x++) { "
        "  for ($y = 0; $y -lt $bmp.Height; $y++) { "
        "    $pixel = $bmp.GetPixel($x, $y); "
        "    if ($pixel.A -gt 0 -and ($pixel.R -lt 250 -or $pixel.G -lt 250 -or $pixel.B -lt 250)) { "
        "      if ($x -lt $left) { $left = $x }; "
        "      if ($y -lt $top) { $top = $y }; "
        "      if ($x -gt $right) { $right = $x }; "
        "      if ($y -gt $bottom) { $bottom = $y }; "
        "    } "
        "  } "
        "} "
        "if ($right -ge $left -and $bottom -ge $top) { "
        "  $rect = New-Object System.Drawing.Rectangle($left, $top, $right - $left + 1, $bottom - $top + 1); "
        "  $cropped = $bmp.Clone($rect, $bmp.PixelFormat); "
        "  $cropped.Save($dst, [System.Drawing.Imaging.ImageFormat]::Png); "
        "  Write-Output ($bmp.Width.ToString() + '|' + $bmp.Height.ToString() + '|' + $cropped.Width.ToString() + '|' + $cropped.Height.ToString()); "
        "  $cropped.Dispose(); "
        "} else { "
        "  $bmp.Save($dst, [System.Drawing.Imaging.ImageFormat]::Png); "
        "  Write-Output ($bmp.Width.ToString() + '|' + $bmp.Height.ToString() + '|' + $bmp.Width.ToString() + '|' + $bmp.Height.ToString()); "
        "} "
        "$graphics.Dispose(); "
        "$bmp.Dispose(); "
        "$img.Dispose();"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0 and target.exists():
        try:
            original_width, original_height, cropped_width, cropped_height = (
                int(part) for part in result.stdout.strip().split("|")[-4:]
            )
            scale_x = cropped_width / original_width if original_width else 1.0
            scale_y = cropped_height / original_height if original_height else 1.0
            return str(target), scale_x, scale_y
        except Exception:
            return str(target), 1.0, 1.0
    return str(source), 1.0, 1.0


def extract_image_index_from_element(element, document, image_context):
    for node in element.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag == "blip":
            rel_id = next((value for key, value in node.attrib.items() if key.rsplit("}", 1)[-1] == "embed"), None)
            if rel_id:
                return save_related_image(document, rel_id, image_context)
        if tag == "imagedata":
            rel_id = next((value for key, value in node.attrib.items() if key.rsplit("}", 1)[-1] == "id"), None)
            if rel_id:
                return save_related_image(document, rel_id, image_context)
    return None


def extract_image_dimensions_emu(element):
    for node in element.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in {"extent", "ext"}:
            width_value = next((value for key, value in node.attrib.items() if key.rsplit("}", 1)[-1] == "cx"), None)
            height_value = next((value for key, value in node.attrib.items() if key.rsplit("}", 1)[-1] == "cy"), None)
            if width_value and height_value:
                try:
                    return int(width_value), int(height_value)
                except ValueError:
                    return None, None
        style_value = node.attrib.get("style", "")
        if style_value:
            width_match = re.search(r"width:([0-9.]+)(pt|in|cm|mm|px)", style_value, re.IGNORECASE)
            height_match = re.search(r"height:([0-9.]+)(pt|in|cm|mm|px)", style_value, re.IGNORECASE)
            if width_match and height_match:
                width_emu = convert_length_to_emu(width_match.group(1), width_match.group(2))
                height_emu = convert_length_to_emu(height_match.group(1), height_match.group(2))
                if width_emu and height_emu:
                    return width_emu, height_emu
    return None, None


def convert_length_to_emu(raw_value, unit):
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return None
    unit_name = (unit or "").lower()
    if unit_name == "pt":
        return round(value / POINTS_PER_INCH * EMU_PER_INCH)
    if unit_name == "in":
        return round(value * EMU_PER_INCH)
    if unit_name == "cm":
        return round(value / 2.54 * EMU_PER_INCH)
    if unit_name == "mm":
        return round(value / 25.4 * EMU_PER_INCH)
    if unit_name == "px":
        return round(value / 96 * EMU_PER_INCH)
    return None


def extract_rel_id_from_inline_shape(shape):
    for node in shape._inline.iter():
        if node.tag.rsplit("}", 1)[-1] == "blip":
            rel_id = next((value for key, value in node.attrib.items() if key.rsplit("}", 1)[-1] == "embed"), None)
            if rel_id:
                return rel_id
    return None


def collect_inline_shape_sizes(document):
    size_lookup = {}
    for shape in document.inline_shapes:
        if not isinstance(shape, InlineShape):
            continue
        rel_id = extract_rel_id_from_inline_shape(shape)
        if not rel_id:
            continue
        size_lookup[rel_id] = {"width_emu": int(shape.width), "height_emu": int(shape.height)}
    return size_lookup


def update_image_size(image_context, image_index, width_emu, height_emu):
    if image_index is None:
        return
    if not (0 <= image_index < len(image_context["sizes"])):
        return
    current = image_context["sizes"][image_index]
    if current["width_emu"] is None and width_emu:
        current["width_emu"] = width_emu
    if current["height_emu"] is None and height_emu:
        current["height_emu"] = height_emu


def get_preview_image_width(image_index, image_specs, image_paths=None):
    if image_index is None or not (0 <= image_index < len(image_specs)):
        return PREVIEW_MIN_WIDTH_PX
    width_emu = image_specs[image_index].get("width_emu")
    if not width_emu:
        image_path = image_paths[image_index] if image_paths and 0 <= image_index < len(image_paths) else ""
        if image_path and Image is not None:
            try:
                with Image.open(image_path) as image:
                    width_px, _ = image.size
                return max(PREVIEW_MIN_WIDTH_PX, min(PREVIEW_MAX_WIDTH_PX, round(width_px / 12)))
            except Exception:
                return 72
        return 72
    width_px = round(width_emu / EMU_PER_INCH * 96)
    return max(PREVIEW_MIN_WIDTH_PX, min(PREVIEW_MAX_WIDTH_PX, width_px))


def get_export_image_width_inches(image_index, image_specs):
    if image_index is None or not (0 <= image_index < len(image_specs)):
        return EXPORT_MIN_WIDTH_INCHES
    width_emu = image_specs[image_index].get("width_emu")
    if not width_emu:
        return 0.9
    width_inches = width_emu / EMU_PER_INCH
    return max(EXPORT_MIN_WIDTH_INCHES, min(EXPORT_MAX_WIDTH_INCHES, width_inches))


def get_export_image_dimensions(image_index, image_specs):
    if image_index is None or not (0 <= image_index < len(image_specs)):
        return None, None
    width_emu = image_specs[image_index].get("width_emu")
    height_emu = image_specs[image_index].get("height_emu")
    if not width_emu or not height_emu:
        return None, None
    return Emu(width_emu), Emu(height_emu)


def get_fallback_image_dimensions(image_path):
    if Image is None:
        return None, None
    try:
        with Image.open(image_path) as image:
            width_px, height_px = image.size
    except Exception:
        return None, None
    if width_px <= 0 or height_px <= 0:
        return None, None
    width_inches = min(EXPORT_MAX_WIDTH_INCHES, max(EXPORT_MIN_WIDTH_INCHES, width_px / 220))
    height_inches = width_inches * (height_px / width_px)
    return Emu(round(width_inches * EMU_PER_INCH)), Emu(round(height_inches * EMU_PER_INCH))


def extract_run_content(run, document=None, image_context=None):
    chunks = []
    embedded_images = []
    for child in run.element.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "t":
            chunks.append(child.text or "")
        elif tag == "tab":
            chunks.append(" ")
        elif tag == "br":
            chunks.append("\n")
        elif tag == "noBreakHyphen":
            chunks.append("-")
        elif tag == "sym":
            char_code = child.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}char")
            if char_code:
                try:
                    chunks.append(chr(int(char_code, 16)))
                except ValueError:
                    chunks.append("")
        elif tag in {"drawing", "pict", "object"}:
            image_index = None
            if image_context is not None and document is not None:
                image_index = extract_image_index_from_element(child, document, image_context)
                width_emu, height_emu = extract_image_dimensions_emu(child)
                update_image_size(image_context, image_index, width_emu, height_emu)
            if image_index is None:
                chunks.append("[FIG]")
                embedded_images.append({"image_index": None, "position": len(chunks) - 1})
            else:
                chunks.append(f"[FIG:{image_index}]")
                embedded_images.append({"image_index": image_index, "position": len(chunks) - 1})
    if chunks:
        return "".join(chunks), embedded_images
    return run.text or "", embedded_images


def paragraph_to_text(paragraph, document=None, image_context=None):
    parts = []
    buffered_text = []
    buffered_mode = None
    line_images = []

    def flush_buffer():
        nonlocal buffered_text, buffered_mode
        if not buffered_text:
            return
        token = "".join(buffered_text)
        if buffered_mode == "sup":
            parts.append(convert_script_text(token, {}, "^"))
        elif buffered_mode == "sub":
            parts.append(convert_script_text(token, {}, "_"))
        else:
            parts.append(convert_inline_unicode_scripts(token))
        buffered_text = []
        buffered_mode = None

    for run in paragraph.runs:
        text, embedded_images = extract_run_content(run, document=document, image_context=image_context)
        if not text:
            continue
        line_images.extend(embedded_images)
        current_mode = "plain"
        if getattr(run.font, "superscript", False):
            current_mode = "sup"
        elif getattr(run.font, "subscript", False):
            current_mode = "sub"
        if current_mode != buffered_mode:
            flush_buffer()
            buffered_mode = current_mode
        buffered_text.append(text)

    flush_buffer()
    normalized = normalize_math_expression("".join(parts).strip())
    return prettify_math_expression(normalized), line_images


def iter_docx_text_blocks(document, image_context=None):
    for block in iter_block_items(document):
        if isinstance(block, Paragraph):
            text, line_images = paragraph_to_text(block, document=document, image_context=image_context)
            parts = text.split("\n")
            for index, part in enumerate(parts):
                yield {"text": part, "images": deepcopy(line_images) if index == 0 else []}
            continue
        row_texts = []
        for row in block.rows:
            cell_lines = []
            for cell in row.cells:
                paragraph_lines = []
                for paragraph in cell.paragraphs:
                    text, _ = paragraph_to_text(paragraph, document=document, image_context=image_context)
                    paragraph_lines.extend(text.split("\n"))
                if paragraph_lines:
                    cell_lines.append(" / ".join(paragraph_lines))
            if cell_lines:
                row_texts.append(" | ".join(cell_lines))
        for row_text in row_texts:
            yield {"text": row_text, "images": []}


def read_docx_file(file_path):
    if Document is None:
        raise RuntimeError(LABEL_DOCX_MISSING)
    try:
        document = Document(file_path)
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc

    ensure_temp_image_dir()
    image_context = {
        "paths": [],
        "sizes": [],
        "size_lookup": collect_inline_shape_sizes(document),
        "rel_to_index": {},
        "source_stem": file_path.stem,
    }
    parts = []
    try:
        for block in iter_docx_text_blocks(document, image_context=image_context):
            parts.append(block)
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc
    return parts, image_context["paths"], image_context["sizes"]


@st.cache_data(show_spinner=False)
def load_searchable_file_content(path_text, suffix_text, modified_ns, file_size):
    del modified_ns, file_size
    file_path = Path(path_text)
    if suffix_text == ".txt":
        return read_txt_file(file_path), [], []
    if suffix_text == ".docx":
        return read_docx_file(file_path)
    raise RuntimeError(f"暂不支持读取 {file_path.suffix} 文件")


def flatten_content_for_index(content):
    if isinstance(content, list):
        return "\n".join(block.get("text", "") for block in content if block.get("text", ""))
    return str(content)


def read_index_meta(connection, meta_key, default_value=""):
    row = connection.execute(
        "SELECT meta_value FROM index_meta WHERE meta_key = ?",
        (meta_key,),
    ).fetchone()
    if row is None:
        return default_value
    return row["meta_value"]


def write_index_meta(connection, meta_key, meta_value):
    connection.execute(
        """
        INSERT INTO index_meta(meta_key, meta_value)
        VALUES (?, ?)
        ON CONFLICT(meta_key) DO UPDATE SET meta_value = excluded.meta_value
        """,
        (meta_key, str(meta_value)),
    )


def upsert_indexed_document(connection, file_path, library_dir):
    file_stat = file_path.stat()
    content, _, _ = load_searchable_file_content(
        str(file_path),
        file_path.suffix.lower(),
        file_stat.st_mtime_ns,
        file_stat.st_size,
    )
    try:
        relative_name = str(file_path.relative_to(library_dir))
    except ValueError:
        relative_name = file_path.name
    connection.execute("DELETE FROM indexed_documents WHERE file_path = ?", (str(file_path),))
    connection.execute(
        """
        INSERT INTO indexed_documents (
            file_path,
            relative_name,
            suffix,
            modified_ns,
            file_size,
            content_text
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            str(file_path),
            relative_name,
            file_path.suffix.lower(),
            int(file_stat.st_mtime_ns),
            int(file_stat.st_size),
            flatten_content_for_index(content),
        ),
    )


def refresh_search_index():
    library_dir = get_active_library_dir()
    if library_dir is None:
        ok, error_message = ensure_data_dir()
        if not ok:
            raise RuntimeError(error_message)
        library_dir = DATA_DIR

    ensure_search_index_tables()
    current_files = get_library_file_entries(SEARCHABLE_TYPES)
    current_map = {str(path): path for path in current_files}

    with get_search_index_connection() as connection:
        indexed_rows = connection.execute(
            "SELECT file_path, modified_ns, file_size FROM indexed_documents"
        ).fetchall()
        indexed_map = {row["file_path"]: row for row in indexed_rows}

        stale_paths = [path_text for path_text in indexed_map if path_text not in current_map]
        if stale_paths:
            connection.executemany("DELETE FROM indexed_documents WHERE file_path = ?", [(path_text,) for path_text in stale_paths])

        for path_text, file_path in current_map.items():
            file_stat = file_path.stat()
            indexed_row = indexed_map.get(path_text)
            if indexed_row and indexed_row["modified_ns"] == int(file_stat.st_mtime_ns) and indexed_row["file_size"] == int(file_stat.st_size):
                continue
            upsert_indexed_document(connection, file_path, library_dir)

        snapshot_parts = []
        for file_path in current_files:
            try:
                file_stat = file_path.stat()
            except OSError:
                continue
            snapshot_parts.append(f"{file_path}|{file_stat.st_mtime_ns}|{file_stat.st_size}")
        snapshot_value = sha256("\n".join(snapshot_parts).encode("utf-8")).hexdigest()
        write_index_meta(connection, "library_snapshot", snapshot_value)
        write_index_meta(connection, "document_count", len(current_files))
    st.session_state.search_index_ready = True
    st.session_state.search_index_status = f"已建立 {len(current_files)} 份资料的检索索引"


def ensure_search_index_ready(force=False):
    current_snapshot, library_dir = get_library_snapshot()
    if library_dir is None:
        st.session_state.search_index_ready = False
        st.session_state.search_index_status = ""
        return

    ensure_search_index_tables()
    stored_snapshot = ""
    with get_search_index_connection() as connection:
        stored_snapshot = read_index_meta(connection, "library_snapshot", "")

    if force or not current_snapshot or stored_snapshot != current_snapshot:
        refresh_search_index()
        return

    st.session_state.search_index_ready = True
    with get_search_index_connection() as connection:
        indexed_count = read_index_meta(connection, "document_count", "0")
    st.session_state.search_index_status = f"已加载 {indexed_count} 份资料的检索索引"


def query_indexed_documents(query, limit=24):
    query_text = query.strip()
    if not query_text:
        return []

    ensure_search_index_ready()
    query_lower = query_text.lower()
    with get_search_index_connection() as connection:
        rows = connection.execute(
            """
            SELECT file_path, relative_name, content_text
            FROM indexed_documents
            WHERE instr(lower(relative_name), ?) > 0
               OR instr(lower(content_text), ?) > 0
            """,
            (query_lower, query_lower),
        ).fetchall()

    scored_rows = []
    for row in rows:
        relative_name = row["relative_name"]
        content_text = row["content_text"] or ""
        file_name_bonus = 5000 if query_lower in relative_name.lower() else 0
        occurrence_count = content_text.lower().count(query_lower)
        first_index = content_text.lower().find(query_lower)
        start_bonus = max(0, 800 - first_index) if first_index != -1 else 0
        score = file_name_bonus + occurrence_count * 1000 + start_bonus
        scored_rows.append(
            {
                "file_path": row["file_path"],
                "relative_name": relative_name,
                "score": score,
            }
        )
    scored_rows.sort(key=lambda item: (item["score"], item["relative_name"]), reverse=True)
    return scored_rows[:limit]


def fetch_shared_search_candidates(query, limit=24):
    query_text = query.strip()
    has_filters = any(
        st.session_state.get(key, "").strip()
        for key in ("filter_subject", "filter_grade", "filter_question_type", "filter_knowledge_point")
    )
    if not query_text and not has_filters:
        return []

    request_url = f"{SHARED_SEARCH_API_URL.rstrip('/')}/search?q={quote(query_text)}&limit={limit}"
    try:
        with urlopen(request_url, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except URLError as exc:
        raise RuntimeError(f"共享检索服务不可用：{exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"共享检索服务返回异常：{exc}") from exc

    if not payload.get("ok", False):
        raise RuntimeError(payload.get("error", "共享检索服务未成功返回结果"))

    candidates = []
    for item in payload.get("results", []):
        source_path = item.get("source_path", "")
        if not source_path:
            continue
        candidates.append(
            {
                "file_path": source_path,
                "relative_name": item.get("file_name", Path(source_path).name),
                "score": item.get("score", 0),
                "snippet": item.get("snippet", ""),
            }
        )
    return candidates


def get_search_candidates(query):
    errors = []
    try:
        candidates = fetch_shared_search_candidates(query)
        st.session_state.search_backend_status = "当前搜索：共享检索服务"
        st.session_state.search_backend_shared = True
        return candidates, errors
    except Exception as exc:
        errors.append(str(exc))

    try:
        candidates = query_indexed_documents(query)
        st.session_state.search_backend_status = "当前搜索：本地索引回退"
        st.session_state.search_backend_shared = False
        return candidates, errors
    except Exception as exc:
        errors.append(str(exc))

    st.session_state.search_backend_status = "当前搜索：不可用"
    st.session_state.search_backend_shared = False
    return [], errors


def build_summary_results(candidates):
    results = []
    for index, candidate in enumerate(candidates):
        snippet = (candidate.get("snippet") or "").strip()
        lines = [snippet] if snippet else []
        results.append(
            {
                "id": f"summary-{index}",
                "file_name": candidate.get("relative_name", Path(candidate["file_path"]).name),
                "content": snippet,
                "lines": lines,
                "line_items": [{"text": snippet, "images": []}] if snippet else [],
                "image_paths": [],
                "image_specs": [],
                "source_path": candidate["file_path"],
                "char_count": len(snippet.replace("\n", "")),
                "score": candidate.get("score", 0),
                "snippet": snippet,
                "shared_summary": True,
            }
        )
    return results


def select_best_snippets(snippets, query, max_count=MAX_SNIPPETS_PER_DOCUMENT):
    ranked = []
    for snippet in snippets:
        ranked.append(
            {
                "snippet": snippet,
                "score": compute_result_score(snippet["content"], query),
            }
        )
    ranked.sort(
        key=lambda item: (
            item["score"],
            -len(item["snippet"]["content"]),
        ),
        reverse=True,
    )
    return [item["snippet"] for item in ranked[:max_count]]


def build_detailed_results(query, candidates):
    library_dir = get_active_library_dir()
    if library_dir is None:
        ok, error_message = ensure_data_dir()
        if not ok:
            return [], [error_message]
        library_dir = DATA_DIR

    results = []
    errors = []
    query_lower = query.lower()
    for candidate in candidates:
        file_path = Path(candidate["file_path"])
        if not file_path.exists() or not file_path.is_file():
            continue
        try:
            file_stat = file_path.stat()
            content, image_paths, image_specs = load_searchable_file_content(
                str(file_path),
                file_path.suffix.lower(),
                file_stat.st_mtime_ns,
                file_stat.st_size,
            )
        except Exception as exc:
            errors.append(f"{file_path.name}: {exc}")
            continue

        if query_lower in file_path.name.lower():
            snippets = extract_all_question_blocks(content)
        else:
            snippets = extract_matching_questions(content, query)
        snippets = select_best_snippets(snippets, query)

        for index, snippet in enumerate(snippets):
            try:
                relative_name = str(file_path.relative_to(library_dir))
            except ValueError:
                relative_name = file_path.name
            results.append(
                {
                    "id": f"{relative_name}-{index}",
                    "file_name": relative_name,
                    "content": snippet["content"],
                    "lines": snippet["lines"],
                    "line_items": snippet.get("line_items", []),
                    "image_paths": image_paths,
                    "image_specs": image_specs,
                    "source_path": str(file_path),
                    "char_count": len(snippet["content"].replace("\n", "")),
                    "score": candidate["score"] + compute_result_score(snippet["content"], query),
                    "shared_summary": False,
                }
            )
    results.sort(key=lambda item: item["score"], reverse=True)
    return results, errors


def normalize_line_text(line):
    normalized = line.replace("\u3000", " ")
    normalized = normalized.replace("\uff0e", ".").replace("\uff09", ")")
    normalized = re.sub(r"[ \t]+", " ", normalized).strip()
    normalized = SPECIAL_PREFIX_PATTERN.sub("", normalized).strip()
    return normalized


def build_line_records(content):
    records = []
    if isinstance(content, list):
        for block in content:
            raw_line = block.get("text", "")
            records.append(
                {
                    "raw": raw_line.rstrip(),
                    "normalized": normalize_line_text(raw_line),
                    "images": deepcopy(block.get("images", [])),
                }
            )
    else:
        for raw_line in content.splitlines():
            records.append(
                {
                    "raw": raw_line.rstrip(),
                    "normalized": normalize_line_text(raw_line),
                    "images": [],
                }
            )
    while records and not records[0]["normalized"]:
        records.pop(0)
    while records and not records[-1]["normalized"]:
        records.pop()
    return records


def is_question_start(line):
    return bool(line and QUESTION_START_PATTERN.match(line))


def extract_question_number(line):
    if not line:
        return ""
    number_match = re.match(r"^\s*(?:\(|\uff08)?(\d+)", line)
    if number_match:
        return number_match.group(1)
    return ""


def join_record_lines(records):
    lines = [record["normalized"] for record in records]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def capture_atomic_block(records, hit_index):
    start_index = None
    for index in range(hit_index, -1, -1):
        if is_question_start(records[index]["normalized"]):
            start_index = index
            break
    if start_index is None:
        return None

    end_index = len(records)
    for index in range(start_index + 1, len(records)):
        if is_question_start(records[index]["normalized"]):
            end_index = index
            break

    block_records = records[start_index:end_index]
    content = join_record_lines(block_records)
    if not content:
        return None
    return {
        "start_index": start_index,
        "end_index": end_index,
        "content": content,
        "lines": [record["normalized"] for record in block_records],
        "line_items": [
            {
                "text": record["normalized"],
                "images": deepcopy(record.get("images", [])),
            }
            for record in block_records
        ],
        "main_number": extract_question_number(block_records[0]["normalized"]),
    }


def extract_all_question_blocks(content):
    records = build_line_records(content)
    blocks = []
    for index, record in enumerate(records):
        if not is_question_start(record["normalized"]):
            continue
        block = capture_atomic_block(records, index)
        if block:
            blocks.append(block)
    return blocks


def extract_matching_questions(content, query):
    records = build_line_records(content)
    if not records:
        return []

    query_lower = query.lower()
    matches = []
    seen_ranges = set()
    for index, record in enumerate(records):
        if query_lower not in record["normalized"].lower():
            continue
        block = capture_atomic_block(records, index)
        if not block:
            continue
        block_range = (block["start_index"], block["end_index"])
        if block_range in seen_ranges:
            continue
        seen_ranges.add(block_range)
        matches.append(block)
    return matches


def compute_result_score(text, query):
    query_lower = query.lower()
    text_lower = text.lower()
    occurrence_count = text_lower.count(query_lower)
    start_bonus = 0
    first_index = text_lower.find(query_lower)
    if first_index != -1:
        start_bonus = max(0, 400 - first_index)
    return occurrence_count * 1000 + start_bonus - len(text)


def image_path_to_data_uri(image_path):
    path = Path(image_path)
    if not path.exists():
        return ""
    mime_type = mimetypes.guess_type(path.name)[0] or "image/png"
    data = base64.b64encode(path.read_bytes()).decode("utf-8")
    return f"data:{mime_type};base64,{data}"


def format_math_markup_to_html(text):
    escaped = html.escape(normalize_math_text(text))
    escaped = re.sub(r"\^\(([^)]+)\)", r"<sup>\1</sup>", escaped)
    escaped = re.sub(r"_\(([^)]+)\)", r"<sub>\1</sub>", escaped)
    escaped = re.sub(r"\^([A-Za-z0-9+\-=])", r"<sup>\1</sup>", escaped)
    escaped = re.sub(r"_([A-Za-z0-9+\-=])", r"<sub>\1</sub>", escaped)
    return escaped


def replace_figure_placeholders_with_html(text, image_paths):
    html_parts = []
    last_index = 0
    for match in FIGURE_PLACEHOLDER_PATTERN.finditer(text):
        html_parts.append(format_math_markup_to_html(text[last_index:match.start()]))
        image_index = int(match.group(1)) if match.group(1) is not None else None
        image_path = image_paths[image_index] if image_index is not None and 0 <= image_index < len(image_paths) else ""
        if image_path:
            data_uri = image_path_to_data_uri(image_path)
            if data_uri:
                html_parts.append(f'<img src="{data_uri}" alt="figure" />')
            else:
                html_parts.append('<strong class="fig-token">[FIG]</strong>')
        else:
            html_parts.append('<strong class="fig-token">[FIG]</strong>')
        last_index = match.end()
    html_parts.append(format_math_markup_to_html(text[last_index:]))
    return "".join(html_parts)


def build_card_body_html(item):
    html_lines = []
    for line in item["lines"]:
        if not line:
            html_lines.append('<div class="result-card-gap"></div>')
            continue
        html_lines.append(
            f'<div class="result-card-line">{replace_figure_placeholders_with_html(line, item.get("image_paths", []))}</div>'
        )
    return "".join(html_lines)


def render_text_segment(text):
    if not text:
        return
    rendered = format_math_markup_to_html(text)
    if not rendered.strip():
        return
    st.markdown(f'<div class="result-card-line">{rendered}</div>', unsafe_allow_html=True)


def render_inline_figure(image_index, image_paths, image_specs):
    image_path = image_paths[image_index] if image_index is not None and 0 <= image_index < len(image_paths) else ""
    if image_path and Path(image_path).exists():
        st.image(image_path, width=get_preview_image_width(image_index, image_specs, image_paths=image_paths))
    else:
        st.markdown('<div class="result-card-line"><strong class="fig-token">[FIG]</strong></div>', unsafe_allow_html=True)


def render_line_item(line_item, image_paths, image_specs):
    text = line_item.get("text", "")
    last_index = 0
    rendered_any = False
    for match in FIGURE_PLACEHOLDER_PATTERN.finditer(text):
        render_text_segment(text[last_index:match.start()])
        image_index = int(match.group(1)) if match.group(1) is not None else None
        render_inline_figure(image_index, image_paths, image_specs)
        last_index = match.end()
        rendered_any = True
    tail = text[last_index:]
    if tail or not rendered_any:
        render_text_segment(tail)


def normalize_line_items_for_display(line_items):
    normalized = []
    pending_gap = False

    for line_item in line_items:
        text = line_item.get("text", "")
        images = line_item.get("images", [])
        is_empty = not text.strip() and not images
        if is_empty:
            if normalized:
                pending_gap = True
            continue
        if pending_gap:
            normalized.append({"text": "", "images": []})
            pending_gap = False
        normalized.append(line_item)

    return normalized


def render_result_card(item):
    item = resolve_item_with_selected_source(item, scope="extract")
    st.markdown('<div class="result-card-shell">', unsafe_allow_html=True)
    container = st.container(border=True)
    with container:
        check_col, content_col = st.columns([0.7, 15], gap="small", vertical_alignment="top")
        with check_col:
            st.markdown('<div class="result-check-inline">', unsafe_allow_html=True)
            st.checkbox(
                CARD_PICK_LABEL,
                key=f"archive_pick_{item['id']}",
                label_visibility="collapsed",
            )
            st.markdown("</div>", unsafe_allow_html=True)
        with content_col:
            st.markdown(
                f'<div class="result-card-title">{RESULT_FROM_TEMPLATE.format(file_name=item["file_name"])}</div>',
                unsafe_allow_html=True,
            )
            if int(item.get("source_count") or 1) > 1:
                st.caption(f"当前题共 {item['source_count']} 个来源，可切换导出来源。")
                item = render_source_selector(item, scope="extract")
            st.markdown('<div class="result-card-body">', unsafe_allow_html=True)
            line_items = item.get("line_items") or [{"text": line, "images": []} for line in item.get("lines", [])]
            line_items = normalize_line_items_for_display(line_items)
            for line_item in line_items:
                if not line_item.get("text", "").strip() and not line_item.get("images"):
                    st.markdown('<div class="result-card-gap"></div>', unsafe_allow_html=True)
                    continue
                render_line_item(line_item, item.get("image_paths", []), item.get("image_specs", []))
            st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)


def add_line_to_document(paragraph, line, image_paths, image_specs):
    line = normalize_math_text(line)
    last_index = 0
    for match in FIGURE_PLACEHOLDER_PATTERN.finditer(line):
        text_segment = line[last_index:match.start()]
        if text_segment:
            style_export_run(paragraph.add_run(text_segment))
        image_index = int(match.group(1)) if match.group(1) is not None else None
        image_path = image_paths[image_index] if image_index is not None and 0 <= image_index < len(image_paths) else ""
        if image_path and Path(image_path).exists():
            picture_run = paragraph.add_run()
            width_emu, height_emu = get_export_image_dimensions(image_index, image_specs)
            if width_emu is None or height_emu is None:
                width_emu, height_emu = get_fallback_image_dimensions(image_path)
            if width_emu is not None and height_emu is not None:
                picture_run.add_picture(image_path, width=width_emu, height=height_emu)
            else:
                picture_run.add_picture(image_path)
        else:
            fallback_run = paragraph.add_run("[FIG]")
            style_export_run(fallback_run, bold=True)
        last_index = match.end()
    if last_index < len(line):
        style_export_run(paragraph.add_run(line[last_index:]))


def add_question_block_to_document(document, lines, image_paths, image_specs):
    for line in lines:
        paragraph = document.add_paragraph()
        match = NUMBER_PREFIX_PATTERN.match(line)
        if match:
            prefix = match.group(1)
            remainder = line[len(prefix):].lstrip()
            prefix_run = paragraph.add_run(prefix)
            prefix_run.bold = True
            if remainder:
                paragraph.add_run(" ")
                add_line_to_document(paragraph, remainder, image_paths, image_specs)
            continue
        add_line_to_document(paragraph, line, image_paths, image_specs)


def strip_number_prefix(line):
    match = NUMBER_PREFIX_PATTERN.match(line)
    if not match:
        return line.strip()
    return line[len(match.group(1)):].lstrip()


def normalize_lines_for_export(lines):
    normalized = []
    pending_gap = False

    for raw_line in lines:
        line = normalize_math_text(raw_line).rstrip()
        if not line.strip():
            if normalized:
                pending_gap = True
            continue
        if pending_gap:
            normalized.append("")
            pending_gap = False
        normalized.append(line)

    return normalized


def classify_question_layout(item):
    text = "\n".join(item.get("lines", []))
    compact_text = text.replace(" ", "")

    if re.search(r"(^|\n)\s*[A-DＡ-Ｄ][\.．、]", text) or re.search(r"[A-DＡ-Ｄ][\.．、]\s*\S+", text):
        return "objective"
    if "____" in text or "___" in text or "＿" in text or "填空" in compact_text:
        return "fill_blank"
    if any(keyword in compact_text for keyword in ("解答", "计算", "证明", "说明理由", "作图", "求值", "求证", "化简求值")):
        return "subjective"
    return "objective"


def set_export_paragraph_style(paragraph, space_after_pt=4):
    paragraph.paragraph_format.space_before = 0
    paragraph.paragraph_format.space_after = Inches(space_after_pt / 72)
    paragraph.paragraph_format.line_spacing = 1.2
    paragraph.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT


def style_export_run(run, *, bold=False, font_size=11):
    run.bold = bold
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(font_size)


def add_answer_space(document, line_count):
    for _ in range(line_count):
        paragraph = document.add_paragraph()
        set_export_paragraph_style(paragraph, space_after_pt=0)
        paragraph.add_run(" ")


def classify_question_layout(item):
    text = "\n".join(item.get("lines", []))
    compact_text = text.replace(" ", "")

    if re.search(r"(^|\n)\s*[A-D][\.\)]", text) or re.search(r"[A-D][\.\)]\s*\S+", text):
        return "objective"
    if "____" in text or "___" in text or "\uff3f" in text or "\u586b\u7a7a" in compact_text:
        return "fill_blank"
    if any(
        keyword in compact_text
        for keyword in (
            "\u89e3\u7b54",
            "\u8ba1\u7b97",
            "\u8bc1\u660e",
            "\u8bf4\u660e\u7406\u7531",
            "\u4f5c\u56fe",
            "\u6c42\u503c",
            "\u6c42\u8bc1",
            "\u5316\u7b80\u6c42\u503c",
        )
    ):
        return "subjective"
    return "objective"


def add_renumbered_question_block(document, item, new_number):
    lines = normalize_lines_for_export(item["lines"])
    if not lines:
        return

    layout = classify_question_layout(item)
    first_line = strip_number_prefix(lines[0])
    first_paragraph = document.add_paragraph()
    set_export_paragraph_style(first_paragraph)
    prefix_run = first_paragraph.add_run(f"{new_number}.")
    style_export_run(prefix_run, bold=True)
    if first_line:
        style_export_run(first_paragraph.add_run(" "))
        add_line_to_document(first_paragraph, first_line, item.get("image_paths", []), item.get("image_specs", []))

    for line in lines[1:]:
        paragraph = document.add_paragraph()
        set_export_paragraph_style(paragraph)
        add_line_to_document(paragraph, line, item.get("image_paths", []), item.get("image_specs", []))

    if layout == "subjective":
        add_answer_space(document, 4)
    else:
        add_answer_space(document, 1)


def search_documents(query):
    indexed_candidates, errors = get_search_candidates(query)
    if not indexed_candidates and errors:
        return [], errors
    if st.session_state.search_backend_shared:
        return build_summary_results(indexed_candidates), errors
    results, detail_errors = build_detailed_results(query, indexed_candidates)
    return results, errors + detail_errors


def build_archive_document(selected_items):
    if Document is None:
        raise RuntimeError(LABEL_DOCX_MISSING)

    document = Document()
    document.add_heading(LABEL_ARCHIVE_BOOK_TITLE, level=1)
    document.add_paragraph(f"{LABEL_RESULTS_TITLE}: {st.session_state.query.strip()}")
    document.add_paragraph(f"Date: {date.today().isoformat()}")
    for index, item in enumerate(selected_items, start=1):
        add_renumbered_question_block(document, item, index)
    document.add_heading(LABEL_ANSWER_SECTION, level=2)
    answer_sections = [block for block in st.session_state.generated_answers.split("\n\n") if block.strip()]
    for index, answer_block in enumerate(answer_sections, start=1):
        if not answer_block.strip():
            continue
        for line in answer_block.strip().splitlines():
            document.add_paragraph(line)
        if index < len(answer_sections):
            document.add_paragraph("")
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def generate_reference_answers(selected_items):
    answer_blocks = []
    for index, item in enumerate(selected_items, start=1):
        answer_blocks.append(
            (
                f"{index}.\n"
                "\u3010\u89e3\u9898\u7ebf\u7d22\u3011\u5148\u5b9a\u4f4d\u9898\u5e72\u4e2d\u7684\u5173\u952e\u6982\u5ff5\u548c\u5df2\u77e5\u6761\u4ef6\u3002\n"
                "\u3010\u7b54\u9898\u6a21\u677f\u3011\u6309\u201c\u5df2\u77e5\u6761\u4ef6 \u2192 \u6240\u7528\u65b9\u6cd5 \u2192 \u8ba1\u7b97\u7ed3\u679c\u201d\u7ec4\u7ec7\u6b65\u9aa4\u3002\n"
                "\u3010AI \u5360\u4f4d\u63d0\u793a\u3011\u8bf7\u6839\u636e\u8fd9\u9053\u9898\u751f\u6210\u5b8c\u6574\u53c2\u8003\u7b54\u6848\u548c\u6613\u9519\u70b9\u63d0\u793a\u3002"
            )
        )
    return "\n\n".join(answer_blocks)


def get_selected_results():
    selected = []
    for item in st.session_state.extract_results:
        checkbox_key = f"archive_pick_{item['id']}"
        if st.session_state.get(checkbox_key, False):
            selected.append(resolve_item_with_selected_source(item, scope="extract"))
    return selected


def get_related_documents():
    related_files = []
    seen_paths = set()
    for item in st.session_state.search_results:
        source_path = Path(item.get("source_path", ""))
        if not source_path.exists() or not source_path.is_file():
            continue
        source_key = str(source_path.resolve())
        if source_key in seen_paths:
            continue
        seen_paths.add(source_key)
        related_files.append(source_path)
    return related_files


def merge_extract_results(existing_items, new_items):
    merged = list(existing_items)
    seen_keys = {
        (
            item.get("source_path", ""),
            item.get("content", ""),
        )
        for item in existing_items
    }
    for item in new_items:
        item_key = (item.get("source_path", ""), item.get("content", ""))
        if item_key in seen_keys:
            continue
        merged.append(item)
        seen_keys.add(item_key)
    return merged


def clear_extract_selection():
    st.session_state.extract_results = []
    st.session_state.extract_errors = []
    st.session_state.extract_source_label = ""
    st.session_state.extract_source_labels = []
    st.session_state.visible_extract_count = 8
    st.session_state.search_results_detailed = False


def count_extract_results_for_source(source_path):
    source_text = str(source_path or "")
    if not source_text:
        return 0
    return sum(1 for item in st.session_state.extract_results if item.get("source_path", "") == source_text)


def load_detailed_results_for_current_query():
    query = st.session_state.query.strip()
    if not query:
        return
    candidates = []
    for item in st.session_state.search_results:
        source_path = item.get("source_path", "")
        if not source_path:
            continue
        candidates.append(
            {
                "file_path": source_path,
                "relative_name": item.get("file_name", Path(source_path).name),
                "score": item.get("score", 0),
                "snippet": item.get("snippet", ""),
            }
        )
    results, errors = build_detailed_results(query, candidates)
    st.session_state.extract_results = merge_extract_results(st.session_state.extract_results, results)
    st.session_state.extract_errors = errors
    st.session_state.extract_source_label = "当前搜索结果"
    source_labels = list(st.session_state.extract_source_labels)
    if "当前搜索结果" not in source_labels:
        source_labels.append("当前搜索结果")
    st.session_state.extract_source_labels = source_labels
    st.session_state.search_results_detailed = True
    st.session_state.result_mode = LABEL_EXTRACT


def load_detailed_results_for_item(item):
    query = st.session_state.query.strip()
    if not query:
        return
    source_path = item.get("source_path", "")
    if not source_path:
        return
    candidate = {
        "file_path": source_path,
        "relative_name": item.get("file_name", Path(source_path).name),
        "score": item.get("score", 0),
        "snippet": item.get("snippet", ""),
    }
    results, errors = build_detailed_results(query, [candidate])
    source_label = item.get("file_name", Path(source_path).name)
    st.session_state.extract_results = merge_extract_results(st.session_state.extract_results, results)
    st.session_state.extract_errors = errors
    st.session_state.extract_source_label = source_label
    source_labels = list(st.session_state.extract_source_labels)
    if source_label not in source_labels:
        source_labels.append(source_label)
    st.session_state.extract_source_labels = source_labels
    st.session_state.search_results_detailed = True
    st.session_state.result_mode = LABEL_EXTRACT


def ensure_extract_results_ready():
    if st.session_state.extract_results:
        return
    if not st.session_state.search_results:
        return
    load_detailed_results_for_current_query()


def render_notice():
    if st.session_state.search_index_status:
        st.caption(st.session_state.search_index_status)
    if st.session_state.search_backend_status:
        st.caption(st.session_state.search_backend_status)
    if st.session_state.upload_notice:
        st.markdown('<div class="notice-wrap">', unsafe_allow_html=True)
        st.success(st.session_state.upload_notice)
        st.markdown("</div>", unsafe_allow_html=True)
    if st.session_state.upload_error:
        st.markdown('<div class="notice-wrap">', unsafe_allow_html=True)
        st.error(st.session_state.upload_error)
        st.markdown("</div>", unsafe_allow_html=True)


def render_sidebar():
    library_files = get_library_files()
    filter_options = load_question_filter_options(str(QUESTION_BANK_DB_PATH.resolve()))
    with st.sidebar:
        st.header(LABEL_PROFILE)
        with st.expander(LABEL_HISTORY, expanded=False):
            st.markdown(
                f'<div class="doc-list-label">{LABEL_DOC_ITEM_ICON} {LABEL_HISTORY}</div>',
                unsafe_allow_html=True,
            )
            if library_files:
                for index, file_name in enumerate(library_files):
                    if st.button(
                        f"{LABEL_DOC_ITEM_ICON} {file_name}",
                        key=f"doc_select_{index}",
                        width="stretch",
                    ):
                        st.session_state.selected_document = file_name
            else:
                st.markdown(f'<div class="doc-empty">{LABEL_EMPTY_DOCS}</div>', unsafe_allow_html=True)
        with st.expander("筛选条件", expanded=True):
            question_type_options = [""] + filter_options.get("question_types", [])
            st.text_input(
                LABEL_SUBJECT,
                key="filter_subject",
                placeholder="例如：语文、数学",
            )
            st.text_input(
                LABEL_GRADE,
                key="filter_grade",
                placeholder="例如：九年级",
            )
            st.selectbox(
                LABEL_QUESTION_TYPE,
                question_type_options,
                key="filter_question_type",
                format_func=lambda value: value or "全部",
            )
            st.text_input(
                LABEL_KNOWLEDGE_POINT,
                key="filter_knowledge_point",
                placeholder="例如：整式、病句修改",
            )
        with st.expander(LABEL_THEME, expanded=False):
            st.color_picker(LABEL_COLOR, st.session_state.theme_color, key="theme_color")
            if st.button(LABEL_BG_BUTTON):
                st.session_state.show_bg_uploader = not st.session_state.show_bg_uploader
            if st.session_state.show_bg_uploader:
                st.markdown('<div class="sidebar-uploader">', unsafe_allow_html=True)
                bg_upload = st.file_uploader(
                    LABEL_BG_UPLOAD,
                    type=["png", "jpg", "jpeg", "webp"],
                    key="bg_upload",
                )
                st.markdown("</div>", unsafe_allow_html=True)
                if bg_upload is not None:
                    data = base64.b64encode(bg_upload.getvalue()).decode("utf-8")
                    st.session_state.bg_image = {"data": data, "mime": bg_upload.type}


def render_search_header(top_search=False):
    title_class = "title-wrap top-search" if top_search else "title-wrap"
    st.markdown('<div class="search-wrap">', unsafe_allow_html=True)
    st.markdown(
        f'<div class="{title_class}"><div class="cute-title">{LABEL_APP}</div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="search-wrap">', unsafe_allow_html=True)
    s_col, b_col = st.columns([5, 1], gap="small", vertical_alignment="center")
    with s_col:
        st.markdown('<div class="search-box">', unsafe_allow_html=True)
        st.text_input(
            "搜索关键词",
            placeholder=LABEL_SEARCH_PLACEHOLDER,
            key="query",
            on_change=handle_search,
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)
    with b_col:
        st.markdown('<div class="search-btn">', unsafe_allow_html=True)
        if st.button("\U0001f50d", key=f"search_button_{'top' if top_search else 'home'}"):
            handle_search()
        st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)


def render_home():
    render_search_header(top_search=False)
    _, mid, _ = st.columns([1, 1, 1])
    with mid:
        st.markdown('<div class="update-btn">', unsafe_allow_html=True)
        if st.button(LABEL_UPDATE_BUTTON, key="toggle_update"):
            st.session_state.update_open = not st.session_state.update_open
        st.markdown("</div>", unsafe_allow_html=True)
        if st.session_state.update_open:
            st.markdown('<div class="uploader-wrap">', unsafe_allow_html=True)
            uploaded_file = st.file_uploader(
                LABEL_UPLOAD,
                type=UPLOAD_TYPES,
                key="resource_upload",
            )
            st.text_input(
                LABEL_SYNC_FOLDER,
                key="sync_folder",
                placeholder=LABEL_SYNC_HINT,
            )
            st.caption(LABEL_SYNC_NOTE)
            if st.button(LABEL_SYNC_BUTTON, key="sync_library_folder", width="stretch"):
                sync_library_folder()
            st.markdown("</div>", unsafe_allow_html=True)
            if uploaded_file is not None:
                save_uploaded_file(uploaded_file)


def render_mode_switch():
    st.markdown('<div class="mode-wrap">', unsafe_allow_html=True)
    left_col, right_col = st.columns(2, gap="medium")
    with left_col:
        if st.button(
            "\U0001f4c2  " + LABEL_DOCS,
            key="mode_docs",
            width="stretch",
            type="primary" if st.session_state.result_mode == LABEL_DOCS else "secondary",
        ):
            st.session_state.result_mode = LABEL_DOCS
    with right_col:
        if st.button(
            "\u2702\ufe0f  " + LABEL_EXTRACT,
            key="mode_extract",
            width="stretch",
            type="primary" if st.session_state.result_mode == LABEL_EXTRACT else "secondary",
        ):
            st.session_state.result_mode = LABEL_EXTRACT
            ensure_extract_results_ready()
    st.markdown("</div>", unsafe_allow_html=True)


def get_filtered_search_results():
    selected_bucket = st.session_state.get("result_bucket_filter", "全部")
    if selected_bucket == "全部":
        return list(st.session_state.search_results)
    return [
        item
        for item in st.session_state.search_results
        if (item.get("display_bucket_label") or "其他") == selected_bucket
    ]


def render_result_bucket_filter():
    if not st.session_state.search_results:
        return
    available_labels = {
        item.get("display_bucket_label") or "其他"
        for item in st.session_state.search_results
    }
    options = [option for option in RESULT_BUCKET_FILTER_OPTIONS if option == "全部" or option in available_labels]
    if st.session_state.get("result_bucket_filter", "全部") not in options:
        st.session_state.result_bucket_filter = "全部"
    st.radio(
        "题型筛选",
        options=options,
        key="result_bucket_filter",
        horizontal=True,
        label_visibility="collapsed",
    )


def get_filtered_search_results():
    selected_bucket = st.session_state.get("result_bucket_filter", "全部")
    if selected_bucket == "全部":
        return list(st.session_state.search_results)
    return [
        item
        for item in st.session_state.search_results
        if (item.get("display_bucket_label") or "其他") == selected_bucket
    ]


def render_result_bucket_filter():
    if not st.session_state.search_results:
        return
    available_labels = {
        item.get("display_bucket_label") or "其他"
        for item in st.session_state.search_results
    }
    options = [option for option in RESULT_BUCKET_FILTER_OPTIONS if option == "全部" or option in available_labels]
    if st.session_state.get("result_bucket_filter", "全部") not in options:
        st.session_state.result_bucket_filter = "全部"
    st.radio(
        "题型筛选",
        options=options,
        key="result_bucket_filter",
        horizontal=True,
        label_visibility="collapsed",
    )


def get_filtered_search_results():
    selected_bucket = st.session_state.get("result_bucket_filter", "全部")
    if selected_bucket == "全部":
        return list(st.session_state.search_results)
    return [
        item
        for item in st.session_state.search_results
        if (item.get("display_bucket_label") or "其他") == selected_bucket
    ]


def render_result_bucket_filter():
    if not st.session_state.search_results:
        return
    counts = Counter((item.get("display_bucket_label") or "其他") for item in st.session_state.search_results)
    options = [option for option in RESULT_BUCKET_FILTER_OPTIONS if option == "全部" or counts.get(option, 0) > 0]
    if st.session_state.get("result_bucket_filter", "全部") not in options:
        st.session_state.result_bucket_filter = "全部"
    st.radio(
        "题型筛选",
        options=options,
        key="result_bucket_filter",
        horizontal=True,
        label_visibility="collapsed",
        format_func=lambda option: option if option == "全部" else f"{option} ({counts.get(option, 0)})",
    )


def render_related_documents():
    st.markdown('<div class="result-section">', unsafe_allow_html=True)
    st.subheader(LABEL_RELATED_RESULTS)
    visible_results = get_filtered_search_results()
    if not visible_results:
        if st.session_state.search_results:
            st.info("当前题型筛选下暂无结果，请切换到其他题型或返回“全部”。")
        else:
            st.info(LABEL_NO_RELATED_DOCS)
        st.markdown("</div>", unsafe_allow_html=True)
        return
    st.caption(f"当前显示 {len(visible_results)} / {len(st.session_state.search_results)} 条结果")
    for index, item in enumerate(visible_results):
        item = resolve_item_with_selected_source(item, scope="search")
        name_col, action_col, download_col = st.columns([4, 1.6, 1.6], gap="small", vertical_alignment="top")
        with name_col:
            st.markdown(
                f'<div class="result-card"><div class="result-card-title">{RESULT_FROM_TEMPLATE.format(file_name=item["file_name"])}</div><div class="result-card-body"><div class="result-card-line">{format_math_markup_to_html(item.get("snippet") or item.get("content") or "")}</div></div></div>',
                unsafe_allow_html=True,
            )
            if item.get("display_bucket_label"):
                st.caption(f"题型：{item['display_bucket_label']}")
            source_count = int(item.get("source_count") or 1)
            if source_count > 1:
                st.caption(f"共 {source_count} 个来源文件，当前展示代表题。")
                with st.expander("查看来源列表", expanded=False):
                    item = render_source_selector(item, scope="search")
                    for source in item.get("sources", []):
                        file_name = source.get("file_name") or "未知来源"
                        source_ref = source.get("source_ref") or ""
                        suffix = f" · 题号 {source_ref}" if source_ref else ""
                        st.write(f"{file_name}{suffix}")
        with action_col:
            added_count = count_extract_results_for_source(item.get("source_path", ""))
            button_label = "加入待选区" if added_count == 0 else f"继续加入 ({added_count})"
            if st.button(button_label, key=f"extract_single_{index}", width="stretch"):
                load_detailed_results_for_item(item)
                st.rerun()
        with download_col:
            source_path = Path(item.get("source_path", ""))
            if source_path.exists() and source_path.is_file():
                st.download_button(
                    label=LABEL_DOWNLOAD_FULL,
                    data=source_path.read_bytes(),
                    file_name=source_path.name,
                    mime="application/octet-stream",
                    key=f"download_full_{index}_{source_path.name}",
                    width="stretch",
                )
    st.markdown("</div>", unsafe_allow_html=True)


def render_extract_mode():
    ensure_extract_results_ready()
    st.markdown('<div class="result-section">', unsafe_allow_html=True)
    st.subheader(LABEL_EXTRACT_RESULTS)
    if st.session_state.extract_source_labels:
        st.caption(f"当前已加入资料：{'、'.join(st.session_state.extract_source_labels)}")
    if st.session_state.extract_errors:
        st.warning(LABEL_READ_ERROR)
        if Document is None:
            st.warning(LABEL_DOCX_MISSING)
    if st.session_state.search_results and not st.session_state.extract_results:
        st.info("当前搜索结果里还没有可筛选题目，请先返回继续检索。")
        st.markdown("</div>", unsafe_allow_html=True)
        return
    if not st.session_state.extract_results:
        st.info(LABEL_NO_MATCH)
    st.markdown("</div>", unsafe_allow_html=True)

    visible_count = min(st.session_state.visible_extract_count, len(st.session_state.extract_results))
    visible_results = st.session_state.extract_results[:visible_count]

    st.markdown('<div class="archive-wrap">', unsafe_allow_html=True)
    if st.session_state.extract_results:
        action_col, _ = st.columns([1.2, 4])
        with action_col:
            if st.button("清空待选区", key="clear_extract_results", width="stretch"):
                clear_extract_selection()
                st.rerun()
    current_file_name = None
    current_group_count = 0
    group_counts = {}
    for item in visible_results:
        group_counts[item["file_name"]] = group_counts.get(item["file_name"], 0) + 1
    for item in visible_results:
        if item["file_name"] != current_file_name:
            current_file_name = item["file_name"]
            current_group_count = group_counts.get(current_file_name, 0)
            st.markdown(
                f'<div class="doc-list-label">{LABEL_DOC_ITEM_ICON} {html.escape(current_file_name)} · {current_group_count} 题</div>',
                unsafe_allow_html=True,
            )
        render_result_card(item)

    if visible_count < len(st.session_state.extract_results):
        if st.button(LABEL_LOAD_MORE, key="load_more_extract", width="stretch"):
            st.session_state.visible_extract_count = min(
                len(st.session_state.extract_results),
                st.session_state.visible_extract_count + 5,
            )

    if st.button(LABEL_GENERATE_ARCHIVE, key="generate_archive"):
        selected_items = get_selected_results()
        if not selected_items:
            st.warning(LABEL_NO_SELECTION)
        else:
            merged_content = []
            for item in selected_items:
                merged_content.append(f"{RESULT_FROM_TEMPLATE.format(file_name=item['file_name'])}\n{item['content']}")
            st.session_state.archive_content = "\n\n".join(merged_content)
            st.session_state.generated_answers = generate_reference_answers(selected_items)
            try:
                st.session_state.archive_bytes = build_archive_document(selected_items)
                st.balloons()
            except Exception as exc:
                st.session_state.archive_bytes = b""
                st.error(str(exc))

    if st.session_state.archive_content:
        st.success(LABEL_ARCHIVE_READY)
        st.text_area(
            LABEL_ARCHIVE_PREVIEW,
            value=st.session_state.archive_content,
            height=220,
        )
        st.text_area(
            LABEL_ANSWER_SECTION,
            value=st.session_state.generated_answers,
            height=220,
        )
        if st.session_state.archive_bytes:
            st.download_button(
                label=LABEL_DOWNLOAD_ARCHIVE,
                data=st.session_state.archive_bytes,
                file_name=ARCHIVE_FILENAME,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
    st.markdown("</div>", unsafe_allow_html=True)


def render_results():
    render_search_header(top_search=True)
    render_mode_switch()
    render_result_bucket_filter()
    if st.session_state.result_mode == LABEL_DOCS:
        render_related_documents()
    else:
        render_extract_mode()


def render_selected_document_notice():
    if st.session_state.selected_document:
        st.info(SELECTED_DOC_TEMPLATE.format(file_name=st.session_state.selected_document))


def fetch_shared_search_candidates(query, limit=24):
    query_text = query.strip()
    if not query_text:
        return []

    request_params = {
        "q": query_text,
        "page": 1,
        "page_size": limit,
        "subject": st.session_state.get("filter_subject", "").strip(),
        "grade": st.session_state.get("filter_grade", "").strip(),
        "question_type": st.session_state.get("filter_question_type", "").strip(),
        "knowledge_point": st.session_state.get("filter_knowledge_point", "").strip(),
    }
    request_url = f"{SHARED_SEARCH_API_URL.rstrip('/')}/search?{urlencode(request_params)}"
    try:
        with urlopen(request_url, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except URLError as exc:
        raise RuntimeError(f"题库服务不可用：{exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"题库服务返回异常：{exc}") from exc

    if not payload.get("ok", False):
        raise RuntimeError(payload.get("error", "共享题库服务未成功返回结果"))

    return [format_question_result(item, index) for index, item in enumerate(payload.get("results", []))]


def get_search_candidates(query):
    errors = []
    try:
        candidates = fetch_shared_search_candidates(query)
        st.session_state.search_backend_status = "当前搜索：题库 API"
        st.session_state.search_backend_shared = True
        return candidates, errors
    except Exception as exc:
        errors.append(str(exc))

    try:
        candidates = query_question_bank_locally(query)
        st.session_state.search_backend_status = "当前搜索：本地题库"
        st.session_state.search_backend_shared = False
        return candidates, errors
    except Exception as exc:
        errors.append(str(exc))

    st.session_state.search_backend_status = "当前搜索：不可用"
    st.session_state.search_backend_shared = False
    return [], errors


def build_summary_results(candidates):
    return list(candidates)


def search_documents(query):
    results, errors = get_search_candidates(query)
    return build_summary_results(results), errors


def build_archive_document(selected_items):
    if Document is None:
        raise RuntimeError(LABEL_DOCX_MISSING)
    if not selected_items:
        raise RuntimeError(LABEL_NO_SELECTION)

    document = Document()
    document.add_heading(LABEL_ARCHIVE_BOOK_TITLE, level=1)
    intro = document.add_paragraph()
    set_export_paragraph_style(intro, space_after_pt=6)
    style_export_run(intro.add_run(f"{LABEL_RESULTS_TITLE}: {st.session_state.query.strip()}"), font_size=11)

    for index, item in enumerate(selected_items, start=1):
        export_item = dict(item)
        raw_text = (item.get("raw_content") or item.get("content") or "").strip()
        export_item["lines"] = [line for line in raw_text.splitlines() if line.strip()]
        export_item["line_items"] = [{"text": line, "images": []} for line in export_item["lines"]]
        add_renumbered_question_block(document, export_item, index)

    if any((item.get("answer") or "").strip() or (item.get("analysis") or "").strip() for item in selected_items):
        document.add_heading(LABEL_ANSWER_SECTION, level=2)
        for index, item in enumerate(selected_items, start=1):
            answer_text = (item.get("answer") or "").strip()
            analysis_text = (item.get("analysis") or "").strip()
            if not answer_text and not analysis_text:
                continue
            paragraph = document.add_paragraph()
            set_export_paragraph_style(paragraph, space_after_pt=2)
            style_export_run(paragraph.add_run(f"{index}. "), bold=True)
            if answer_text:
                style_export_run(paragraph.add_run(f"答案：{answer_text}"))
            if analysis_text:
                detail = document.add_paragraph()
                set_export_paragraph_style(detail, space_after_pt=6)
                style_export_run(detail.add_run(f"解析：{analysis_text}"))

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_archive_document(selected_items):
    if Document is None:
        raise RuntimeError(LABEL_DOCX_MISSING)
    if not selected_items:
        raise RuntimeError(LABEL_NO_SELECTION)

    document = Document()
    document.add_heading(LABEL_ARCHIVE_BOOK_TITLE, level=1)
    intro = document.add_paragraph()
    set_export_paragraph_style(intro, space_after_pt=6)
    style_export_run(intro.add_run(f"{LABEL_RESULTS_TITLE}: {st.session_state.query.strip()}"), font_size=11)

    for index, item in enumerate(selected_items, start=1):
        export_item = dict(item)
        raw_text = normalize_math_text((item.get("raw_content") or item.get("content") or "").strip())
        export_item["lines"] = [line for line in raw_text.splitlines() if line.strip()]
        export_item["line_items"] = [{"text": line, "images": []} for line in export_item["lines"]]
        add_renumbered_question_block(document, export_item, index)

    if any((item.get("answer") or "").strip() or (item.get("analysis") or "").strip() for item in selected_items):
        document.add_heading(LABEL_ANSWER_SECTION, level=2)
        for index, item in enumerate(selected_items, start=1):
            answer_text = normalize_math_text((item.get("answer") or "").strip())
            analysis_text = normalize_math_text((item.get("analysis") or "").strip())
            if not answer_text and not analysis_text:
                continue

            paragraph = document.add_paragraph()
            set_export_paragraph_style(paragraph, space_after_pt=2)
            style_export_run(paragraph.add_run(f"{index}. "), bold=True)
            if answer_text:
                style_export_run(paragraph.add_run("答案："))
                style_export_run(paragraph.add_run(answer_text))
            if analysis_text:
                detail = document.add_paragraph()
                set_export_paragraph_style(detail, space_after_pt=6)
                style_export_run(detail.add_run("解析："))
                style_export_run(detail.add_run(analysis_text))

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def load_detailed_results_for_current_query():
    if not st.session_state.search_results:
        return
    st.session_state.extract_results = merge_extract_results(
        st.session_state.extract_results,
        st.session_state.search_results,
    )
    st.session_state.extract_errors = []
    st.session_state.extract_source_label = "当前搜索结果"
    source_labels = list(st.session_state.extract_source_labels)
    if "当前搜索结果" not in source_labels:
        source_labels.append("当前搜索结果")
    st.session_state.extract_source_labels = source_labels
    st.session_state.search_results_detailed = True
    st.session_state.result_mode = LABEL_EXTRACT


def load_detailed_results_for_item(item):
    source_label = item.get("file_name", "题目")
    st.session_state.extract_results = merge_extract_results(st.session_state.extract_results, [item])
    st.session_state.extract_errors = []
    st.session_state.extract_source_label = source_label
    source_labels = list(st.session_state.extract_source_labels)
    if source_label not in source_labels:
        source_labels.append(source_label)
    st.session_state.extract_source_labels = source_labels
    st.session_state.search_results_detailed = True
    st.session_state.result_mode = LABEL_EXTRACT


init_state()
render_styles()
render_sidebar()
render_notice()

if st.session_state.searched:
    render_results()
else:
    render_home()

render_selected_document_notice()
