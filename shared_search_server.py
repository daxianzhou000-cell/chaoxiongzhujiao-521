import json
import re
import threading
from datetime import datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

try:
    from docx import Document
except ImportError:
    Document = None


PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
SEARCH_INDEX_PATH = PROJECT_ROOT / "shared_search_index.json"
SEARCHABLE_SUFFIXES = {".txt", ".docx"}
HOST = "0.0.0.0"
PORT = 8765

INDEX_LOCK = threading.Lock()
INDEX_STATE = {"snapshot": "", "documents": [], "updated_at": ""}
QUERY_SYNONYMS = {
    "9年级": ["九年级", "初三"],
    "九年级": ["9年级", "初三"],
    "初三": ["九年级", "9年级"],
    "阅读": ["群文阅读", "现代文阅读", "阅读理解"],
    "文言文": ["课内文言文", "古文", "文言文阅读"],
    "病句修改": ["修改病句", "病句", "辨析修改病句"],
    "修改病句": ["病句修改", "病句", "辨析修改病句"],
}


def get_known_query_terms():
    terms = set(QUERY_SYNONYMS.keys())
    for values in QUERY_SYNONYMS.values():
        terms.update(values)
    return sorted(terms, key=len, reverse=True)


KNOWN_QUERY_TERMS = get_known_query_terms()
GENERIC_SUFFIXES = ["题目", "题型", "题", "训练", "练习", "专项", "专练"]


def iter_library_files():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(
        [path for path in DATA_DIR.rglob("*") if path.is_file() and path.suffix.lower() in SEARCHABLE_SUFFIXES],
        key=lambda path: str(path).lower(),
    )


def read_txt_file(file_path):
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            return file_path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return file_path.read_text(encoding="utf-8", errors="ignore")


def read_docx_file(file_path):
    if Document is None:
        raise RuntimeError("当前环境未安装 python-docx，无法读取 docx 文件。")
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


def load_file_content(file_path):
    suffix = file_path.suffix.lower()
    if suffix == ".txt":
        return read_txt_file(file_path)
    if suffix == ".docx":
        return read_docx_file(file_path)
    raise RuntimeError(f"不支持的文件类型：{suffix}")


def build_snapshot(file_paths):
    parts = []
    for path in file_paths:
        stat = path.stat()
        parts.append(f"{path}|{stat.st_mtime_ns}|{stat.st_size}")
    return sha256("\n".join(parts).encode("utf-8")).hexdigest()


def load_cached_index():
    if not SEARCH_INDEX_PATH.exists():
        return None
    try:
        return json.loads(SEARCH_INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_cached_index(payload):
    SEARCH_INDEX_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def rebuild_index():
    file_paths = iter_library_files()
    snapshot = build_snapshot(file_paths)
    cached = load_cached_index()
    if cached and cached.get("snapshot") == snapshot:
        INDEX_STATE["snapshot"] = snapshot
        INDEX_STATE["documents"] = cached.get("documents", [])
        INDEX_STATE["updated_at"] = cached.get("updated_at", "")
        return {"indexed": len(INDEX_STATE["documents"]), "updated": False}

    documents = []
    for path in file_paths:
        content_text = load_file_content(path)
        documents.append(
            {
                "file_name": path.name,
                "relative_name": str(path.relative_to(DATA_DIR)),
                "source_path": str(path),
                "content_text": content_text,
            }
        )

    updated_at = datetime.now().isoformat(timespec="seconds")
    payload = {
        "snapshot": snapshot,
        "updated_at": updated_at,
        "documents": documents,
    }
    save_cached_index(payload)
    INDEX_STATE["snapshot"] = snapshot
    INDEX_STATE["documents"] = documents
    INDEX_STATE["updated_at"] = updated_at
    return {"indexed": len(documents), "updated": True}


def ensure_index():
    with INDEX_LOCK:
        return rebuild_index()


def build_snippet(content_text, query, radius=90):
    if not content_text:
        return ""
    query_lower = query.lower()
    content_lower = content_text.lower()
    hit_index = content_lower.find(query_lower)
    if hit_index == -1:
        return content_text[: radius * 2].replace("\r", " ").replace("\n", " ").strip()
    start = max(0, hit_index - radius)
    end = min(len(content_text), hit_index + len(query) + radius)
    snippet = content_text[start:end].replace("\r", " ").replace("\n", " ").strip()
    if start > 0:
        snippet = "..." + snippet
    if end < len(content_text):
        snippet = snippet + "..."
    return snippet


def tokenize_query(query_text):
    raw_parts = re.split(r"[\s,，、;；/]+", query_text.strip())
    tokens = []
    for part in raw_parts:
        token = part.strip()
        if token:
            tokens.append(token)
            for suffix in GENERIC_SUFFIXES:
                if token.endswith(suffix):
                    trimmed = token[: -len(suffix)].strip()
                    if trimmed and trimmed not in tokens:
                        tokens.append(trimmed)
            for known_term in KNOWN_QUERY_TERMS:
                if known_term in token and known_term not in tokens:
                    tokens.append(known_term)
    return tokens


def expand_query_terms(query_text):
    terms = []
    seen = set()

    def add_term(term):
        normalized = term.strip().lower()
        if not normalized or normalized in seen:
            return
        seen.add(normalized)
        terms.append(term.strip())

    add_term(query_text)
    for suffix in GENERIC_SUFFIXES:
        if query_text.endswith(suffix):
            add_term(query_text[: -len(suffix)].strip())
    for known_term in KNOWN_QUERY_TERMS:
        if known_term in query_text:
            add_term(known_term)
    for token in tokenize_query(query_text):
        add_term(token)
        for synonym in QUERY_SYNONYMS.get(token, []):
            add_term(synonym)
        if "9年级" in token:
            add_term(token.replace("9年级", "九年级"))
            add_term(token.replace("9年级", "初三"))
        if "九年级" in token:
            add_term(token.replace("九年级", "9年级"))
            add_term(token.replace("九年级", "初三"))
        if "初三" in token:
            add_term(token.replace("初三", "九年级"))
            add_term(token.replace("初三", "9年级"))

    return terms


def build_query_groups(query_text):
    groups = []
    for known_term in KNOWN_QUERY_TERMS:
        if known_term in query_text and known_term not in tokenize_query(query_text):
            token_group = [known_term]
            token_group.extend(QUERY_SYNONYMS.get(known_term, []))
            cleaned = []
            seen = set()
            for variant in token_group:
                key = variant.strip().lower()
                if not key or key in seen:
                    continue
                seen.add(key)
                cleaned.append(variant.strip())
            if cleaned:
                groups.append(cleaned)
    for token in tokenize_query(query_text):
        if any(token.endswith(suffix) and token[: -len(suffix)].strip() for suffix in GENERIC_SUFFIXES):
            continue
        variants = [token]
        variants.extend(QUERY_SYNONYMS.get(token, []))
        if "9年级" in token:
            variants.extend([token.replace("9年级", "九年级"), token.replace("9年级", "初三")])
        if "九年级" in token:
            variants.extend([token.replace("九年级", "9年级"), token.replace("九年级", "初三")])
        if "初三" in token:
            variants.extend([token.replace("初三", "九年级"), token.replace("初三", "9年级")])

        cleaned = []
        seen = set()
        for variant in variants:
            key = variant.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            cleaned.append(variant.strip())
        if cleaned:
            groups.append(cleaned)
    return groups


def search_documents(query, limit=20):
    ensure_index()
    query_text = query.strip()
    if not query_text:
        return []

    search_terms = expand_query_terms(query_text)
    query_groups = build_query_groups(query_text)
    if not search_terms:
        return []

    scored = []
    for document in INDEX_STATE["documents"]:
        relative_name = document["relative_name"]
        content_text = document["content_text"] or ""
        relative_lower = relative_name.lower()
        content_lower = content_text.lower()
        matched_terms = []
        total_occurrences = 0
        best_index = -1
        file_name_hits = 0
        matched_group_count = 0
        for group in query_groups:
            if any(term.lower() in relative_lower or term.lower() in content_lower for term in group):
                matched_group_count += 1
        required_group_count = min(len(query_groups), 2) if query_groups else 1
        if matched_group_count < required_group_count:
            continue
        for term in search_terms:
            term_lower = term.lower()
            in_name = term_lower in relative_lower
            in_content = term_lower in content_lower
            if not in_name and not in_content:
                continue
            matched_terms.append(term)
            if in_name:
                file_name_hits += 1
            occurrence_count = content_lower.count(term_lower)
            total_occurrences += occurrence_count
            first_index = content_lower.find(term_lower)
            if first_index != -1 and (best_index == -1 or first_index < best_index):
                best_index = first_index
        if not matched_terms:
            continue
        start_bonus = max(0, 500 - best_index) if best_index != -1 else 0
        file_name_bonus = file_name_hits * 3000
        multi_term_bonus = len(matched_terms) * 1800
        group_bonus = matched_group_count * 3200
        score = total_occurrences * 1000 + start_bonus + file_name_bonus + multi_term_bonus + group_bonus
        scored.append(
            {
                "file_name": relative_name,
                "source_path": document["source_path"],
                "score": score,
                "snippet": build_snippet(content_text, matched_terms[0]),
            }
        )
    scored.sort(key=lambda item: (item["score"], item["file_name"]), reverse=True)
    return scored[:limit]


class SharedSearchHandler(BaseHTTPRequestHandler):
    server_version = "SharedSearch/0.2"

    def _send_json(self, payload, status_code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path.rstrip("/") or "/"
        params = parse_qs(parsed.query)
        try:
            if route == "/":
                self._send_json(
                    {
                        "name": "布丁助教共享检索接口",
                        "routes": ["/health", "/search?q=关键词", "/reindex"],
                    }
                )
                return
            if route == "/health":
                info = ensure_index()
                self._send_json(
                    {
                        "ok": True,
                        **info,
                        "updated_at": INDEX_STATE["updated_at"],
                    }
                )
                return
            if route == "/reindex":
                info = ensure_index()
                self._send_json(
                    {
                        "ok": True,
                        **info,
                        "updated_at": INDEX_STATE["updated_at"],
                    }
                )
                return
            if route == "/search":
                query = params.get("q", [""])[0]
                limit_text = params.get("limit", ["20"])[0]
                try:
                    limit = max(1, min(50, int(limit_text)))
                except ValueError:
                    limit = 20
                results = search_documents(query, limit=limit)
                self._send_json(
                    {
                        "ok": True,
                        "query": query,
                        "count": len(results),
                        "results": results,
                    }
                )
                return
            self._send_json({"ok": False, "error": "Not Found"}, status_code=404)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status_code=500)


def main():
    ensure_index()
    server = ThreadingHTTPServer((HOST, PORT), SharedSearchHandler)
    print(f"Shared search server is running at http://127.0.0.1:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
