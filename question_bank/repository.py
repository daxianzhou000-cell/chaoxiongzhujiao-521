from datetime import datetime, timezone
from pathlib import Path
from collections import Counter, OrderedDict

from .db import get_connection, initialize_database, rebuild_fts_index


def build_fts_query(query_text):
    tokens = []
    for raw in (query_text or "").replace("\u3000", " ").split():
        token = raw.strip().replace('"', "")
        if token:
            tokens.append(f'"{token}"')
    return " AND ".join(tokens)


QUERY_SYNONYM_GROUPS_V2 = (
    ("\u75c5\u53e5", "\u4fee\u6539\u75c5\u53e5", "\u8fa8\u6790\u75c5\u53e5", "\u8bed\u75c5"),
    ("\u540d\u8457", "\u540d\u8457\u9605\u8bfb"),
    ("\u6587\u8a00\u6587", "\u6587\u8a00", "\u53e4\u8bd7\u6587"),
    ("\u9605\u8bfb\u9898", "\u9605\u8bfb", "\u9605\u8bfb\u7406\u89e3", "\u73b0\u4ee3\u6587\u9605\u8bfb", "\u6587\u8a00\u6587\u9605\u8bfb"),
)

SUBJECT_TERMS = (
    "\u8bed\u6587",
    "\u6570\u5b66",
    "\u82f1\u8bed",
    "\u7269\u7406",
    "\u5316\u5b66",
    "\u751f\u7269",
    "\u5386\u53f2",
    "\u5730\u7406",
    "\u653f\u6cbb",
)

GRADE_NORMALIZATION = {
    "\u521d\u4e00": "\u4e03\u5e74\u7ea7",
    "\u521d\u4e8c": "\u516b\u5e74\u7ea7",
    "\u521d\u4e09": "\u4e5d\u5e74\u7ea7",
    "\u4e03\u4e0a": "\u4e03\u5e74\u7ea7",
    "\u4e03\u4e0b": "\u4e03\u5e74\u7ea7",
    "\u516b\u4e0a": "\u516b\u5e74\u7ea7",
    "\u516b\u4e0b": "\u516b\u5e74\u7ea7",
    "\u4e5d\u4e0a": "\u4e5d\u5e74\u7ea7",
    "\u4e5d\u4e0b": "\u4e5d\u5e74\u7ea7",
    "\u4e03\u5e74\u7ea7": "\u4e03\u5e74\u7ea7",
    "\u516b\u5e74\u7ea7": "\u516b\u5e74\u7ea7",
    "\u4e5d\u5e74\u7ea7": "\u4e5d\u5e74\u7ea7",
    "\u4e00\u5e74\u7ea7": "\u4e00\u5e74\u7ea7",
    "\u4e8c\u5e74\u7ea7": "\u4e8c\u5e74\u7ea7",
    "\u4e09\u5e74\u7ea7": "\u4e09\u5e74\u7ea7",
    "\u56db\u5e74\u7ea7": "\u56db\u5e74\u7ea7",
    "\u4e94\u5e74\u7ea7": "\u4e94\u5e74\u7ea7",
    "\u516d\u5e74\u7ea7": "\u516d\u5e74\u7ea7",
    "\u9ad8\u4e2d": "\u9ad8\u4e2d",
    "\u521d\u4e2d": "\u521d\u4e2d",
    "\u5c0f\u5b66": "\u5c0f\u5b66",
}

GRADE_VARIANTS = {
    "\u4e03\u5e74\u7ea7": ("\u4e03\u5e74\u7ea7", "\u521d\u4e00", "\u4e03\u4e0a", "\u4e03\u4e0b"),
    "\u516b\u5e74\u7ea7": ("\u516b\u5e74\u7ea7", "\u521d\u4e8c", "\u516b\u4e0a", "\u516b\u4e0b"),
    "\u4e5d\u5e74\u7ea7": ("\u4e5d\u5e74\u7ea7", "\u521d\u4e09", "\u4e5d\u4e0a", "\u4e5d\u4e0b"),
    "\u4e00\u5e74\u7ea7": ("\u4e00\u5e74\u7ea7",),
    "\u4e8c\u5e74\u7ea7": ("\u4e8c\u5e74\u7ea7",),
    "\u4e09\u5e74\u7ea7": ("\u4e09\u5e74\u7ea7",),
    "\u56db\u5e74\u7ea7": ("\u56db\u5e74\u7ea7",),
    "\u4e94\u5e74\u7ea7": ("\u4e94\u5e74\u7ea7",),
    "\u516d\u5e74\u7ea7": ("\u516d\u5e74\u7ea7",),
    "\u521d\u4e2d": ("\u521d\u4e2d",),
    "\u9ad8\u4e2d": ("\u9ad8\u4e2d",),
    "\u5c0f\u5b66": ("\u5c0f\u5b66",),
}


QUERY_SYNONYM_GROUPS = (
    ("病句", "修改病句", "辨析病句", "语病"),
    ("名著", "名著阅读"),
    ("文言文", "文言", "古诗文"),
)


class QuestionRepository:
    def __init__(self, db_path=None):
        self.db_path = db_path
        initialize_database(db_path)

    def _connect(self):
        return get_connection(self.db_path)

    @staticmethod
    def _utc_now_text():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def _expand_query_terms(query_text):
        base = (query_text or "").strip()
        if not base:
            return []
        expanded = [base]
        for group in QUERY_SYNONYM_GROUPS_V2:
            if base in group:
                for term in group:
                    if term not in expanded:
                        expanded.append(term)
        return expanded

    @staticmethod
    def _normalize_grade_term(value):
        return GRADE_NORMALIZATION.get((value or "").strip(), (value or "").strip())

    @staticmethod
    def _grade_variants(value):
        normalized = QuestionRepository._normalize_grade_term(value)
        return GRADE_VARIANTS.get(normalized, (normalized,)) if normalized else ()

    @staticmethod
    def _subject_variants(value):
        subject = (value or "").strip()
        return (subject,) if subject else ()

    @classmethod
    def _extract_structured_query(cls, query_text, subject="", grade=""):
        raw_query = (query_text or "").strip()
        matched_subject = (subject or "").strip()
        matched_grade = cls._normalize_grade_term(grade)
        residual_query = raw_query

        if not matched_grade:
            for candidate in sorted(GRADE_NORMALIZATION.keys(), key=len, reverse=True):
                if candidate and candidate in residual_query:
                    matched_grade = cls._normalize_grade_term(candidate)
                    residual_query = residual_query.replace(candidate, " ", 1)
                    break

        if not matched_subject:
            for candidate in sorted(SUBJECT_TERMS, key=len, reverse=True):
                if candidate and candidate in residual_query:
                    matched_subject = candidate
                    residual_query = residual_query.replace(candidate, " ", 1)
                    break

        residual_query = " ".join(residual_query.replace("\u3000", " ").split())
        return {
            "query": residual_query,
            "subject": matched_subject,
            "grade": matched_grade,
            "subject_variants": cls._subject_variants(matched_subject),
            "grade_variants": cls._grade_variants(matched_grade),
        }

    def upsert_file(self, file_path, file_type, file_size, modified_ns, content_hash, parse_status="pending", parse_error=""):
        file_name = Path(file_path).name
        imported_at = self._utc_now_text()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO files(
                    filename, file_path, file_type, file_size, modified_ns, content_hash,
                    imported_at, parse_status, parse_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET
                    filename = excluded.filename,
                    file_type = excluded.file_type,
                    file_size = excluded.file_size,
                    modified_ns = excluded.modified_ns,
                    content_hash = excluded.content_hash,
                    imported_at = excluded.imported_at,
                    parse_status = excluded.parse_status,
                    parse_error = excluded.parse_error
                """,
                (
                    file_name,
                    str(file_path),
                    file_type,
                    int(file_size),
                    int(modified_ns),
                    content_hash,
                    imported_at,
                    parse_status,
                    parse_error,
                ),
            )
            row = connection.execute("SELECT * FROM files WHERE file_path = ?", (str(file_path),)).fetchone()
            return dict(row)

    def mark_file_status(self, file_id, parse_status, parse_error=""):
        with self._connect() as connection:
            connection.execute(
                "UPDATE files SET parse_status = ?, parse_error = ?, imported_at = ? WHERE id = ?",
                (parse_status, parse_error, self._utc_now_text(), file_id),
            )

    def replace_questions_for_file(self, file_id, question_records):
        now = self._utc_now_text()
        with self._connect() as connection:
            connection.execute("DELETE FROM questions WHERE file_id = ?", (file_id,))
            for record in question_records:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO questions(
                        file_id, block_id, subject, grade, chapter, section, knowledge_point,
                        question_type, stem, answer, analysis, difficulty,
                        source_page, source_ref, dedup_hash, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        file_id,
                        record.get("block_id"),
                        record["subject"],
                        record["grade"],
                        record["chapter"],
                        record["section"],
                        record["knowledge_point"],
                        record["question_type"],
                        record["stem"],
                        record["answer"],
                        record["analysis"],
                        record["difficulty"],
                        record["source_page"],
                        record["source_ref"],
                        record["dedup_hash"],
                        now,
                        now,
                    ),
                )

    def replace_question_blocks_for_file(self, file_id, block_records):
        now = self._utc_now_text()
        stored_blocks = []
        with self._connect() as connection:
            connection.execute("DELETE FROM question_blocks WHERE file_id = ?", (file_id,))
            for record in block_records:
                cursor = connection.execute(
                    """
                    INSERT INTO question_blocks(
                        file_id, block_index, block_type, subject, grade,
                        source_ref_start, source_ref_end, raw_content,
                        parse_status, parse_error, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        file_id,
                        int(record["block_index"]),
                        record.get("block_type", "question"),
                        record.get("subject", ""),
                        record.get("grade", ""),
                        record.get("source_ref_start", ""),
                        record.get("source_ref_end", ""),
                        record["raw_content"],
                        record.get("parse_status", "success"),
                        record.get("parse_error", ""),
                        now,
                        now,
                    ),
                )
                stored_blocks.append(
                    {
                        **record,
                        "id": cursor.lastrowid,
                        "file_id": file_id,
                        "parse_status": record.get("parse_status", "success"),
                        "parse_error": record.get("parse_error", ""),
                        "created_at": now,
                        "updated_at": now,
                    }
                )
        return stored_blocks

    def list_question_blocks_for_file(self, file_id):
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM question_blocks
                WHERE file_id = ?
                ORDER BY block_index, id
                """,
                (file_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def mark_question_block_status(self, block_id, parse_status, parse_error=""):
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE question_blocks
                SET parse_status = ?, parse_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (parse_status, parse_error, self._utc_now_text(), block_id),
            )

    def get_file_by_path(self, file_path):
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM files WHERE file_path = ?", (str(file_path),)).fetchone()
            return dict(row) if row else None

    def list_files(self):
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM files ORDER BY id").fetchall()
            return [dict(row) for row in rows]

    def file_needs_metadata_refresh(self, file_id):
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT COUNT(*)
                FROM questions
                WHERE file_id = ?
                  AND (trim(subject) = '' OR trim(grade) = '')
                """,
                (file_id,),
            ).fetchone()
            return bool(row[0]) if row else False

    def file_blocks_need_metadata_refresh(self, file_id):
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT COUNT(*)
                FROM question_blocks
                WHERE file_id = ?
                  AND (trim(subject) = '' OR trim(grade) = '')
                """,
                (file_id,),
            ).fetchone()
            return bool(row[0]) if row else False

    def fill_missing_metadata(self, file_id, subject="", grade=""):
        summary = {"questions_subject_filled": 0, "questions_grade_filled": 0, "blocks_subject_filled": 0, "blocks_grade_filled": 0}
        with self._connect() as connection:
            if subject:
                cursor = connection.execute(
                    "UPDATE questions SET subject = ? WHERE file_id = ? AND trim(subject) = ''",
                    (subject, file_id),
                )
                summary["questions_subject_filled"] = cursor.rowcount or 0
                cursor = connection.execute(
                    "UPDATE question_blocks SET subject = ? WHERE file_id = ? AND trim(subject) = ''",
                    (subject, file_id),
                )
                summary["blocks_subject_filled"] = cursor.rowcount or 0
            if grade:
                cursor = connection.execute(
                    "UPDATE questions SET grade = ? WHERE file_id = ? AND trim(grade) = ''",
                    (grade, file_id),
                )
                summary["questions_grade_filled"] = cursor.rowcount or 0
                cursor = connection.execute(
                    "UPDATE question_blocks SET grade = ? WHERE file_id = ? AND trim(grade) = ''",
                    (grade, file_id),
                )
                summary["blocks_grade_filled"] = cursor.rowcount or 0
        return summary

    def rebuild_index(self):
        with self._connect() as connection:
            rebuild_fts_index(connection)

    def get_stats(self):
        with self._connect() as connection:
            file_count = connection.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            question_count = connection.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
            parsed_count = connection.execute("SELECT COUNT(*) FROM files WHERE parse_status = 'success'").fetchone()[0]
            return {"files": file_count, "questions": question_count, "parsed_files": parsed_count}

    def get_filter_options(self):
        with self._connect() as connection:
            subjects = [
                row[0]
                for row in connection.execute(
                    "SELECT DISTINCT subject FROM questions WHERE trim(subject) <> '' ORDER BY subject"
                ).fetchall()
            ]
            grades = [
                row[0]
                for row in connection.execute(
                    "SELECT DISTINCT grade FROM questions WHERE trim(grade) <> '' ORDER BY grade"
                ).fetchall()
            ]
            question_types = [
                row[0]
                for row in connection.execute(
                    "SELECT DISTINCT question_type FROM questions WHERE trim(question_type) <> '' ORDER BY question_type"
                ).fetchall()
            ]
            knowledge_points = [
                row[0]
                for row in connection.execute(
                    """
                    SELECT DISTINCT knowledge_point
                    FROM questions
                    WHERE trim(knowledge_point) <> ''
                    ORDER BY knowledge_point
                    LIMIT 200
                    """
                ).fetchall()
            ]
        return {
            "subjects": subjects,
            "grades": grades,
            "question_types": question_types,
            "knowledge_points": knowledge_points,
        }

    @staticmethod
    def _dedup_group_key(item):
        dedup_hash = (item.get("dedup_hash") or "").strip()
        return dedup_hash or f"question:{item.get('id')}"

    @staticmethod
    def _build_source_entry(item):
        return {
            "question_id": item.get("id"),
            "file_id": item.get("file_id"),
            "file_name": item.get("filename", ""),
            "source_path": item.get("file_path", ""),
            "source_ref": item.get("source_ref", ""),
            "source_page": item.get("source_page", ""),
        }

    @staticmethod
    def _infer_display_bucket(item):
        text = "\n".join(
            value
            for value in (
                item.get("filename", ""),
                item.get("knowledge_point", ""),
                item.get("stem", ""),
            )
            if value
        )
        question_type = (item.get("question_type") or "").strip()

        if any(keyword in text for keyword in ("作文", "写作")):
            return "writing", "作文"
        if any(keyword in text for keyword in ("修改病句", "病句")):
            return "sentence", "病句"
        if any(keyword in text for keyword in ("名著阅读", "名著")):
            return "classic", "名著"
        if any(keyword in text for keyword in ("古诗", "文言", "古代诗文", "默写", "诗歌")):
            return "classical", "古诗文"
        if any(
            keyword in text
            for keyword in (
                "阅读下面",
                "阅读下文",
                "阅读材料",
                "现代文阅读",
                "文言文阅读",
                "群文阅读",
                "选文",
                "文章",
                "材料一",
                "材料二",
                "材料三",
            )
        ):
            return "reading", "阅读"
        if question_type == "objective" or any(keyword in text for keyword in ("下列", "正确的一项", "错误的一项", "选择")):
            return "objective", "选择"
        if question_type == "fill_blank" or "填空" in text:
            return "fill_blank", "填空"
        if question_type == "subjective":
            return "subjective", "解答"
        return "other", "其他"

    @staticmethod
    def _interleave_lists(grouped_items):
        merged = []
        pending = True
        while pending:
            pending = False
            for items in grouped_items:
                if items:
                    merged.append(items.pop(0))
                    pending = True
        return merged

    def _diversify_by_file(self, items):
        file_groups = OrderedDict()
        for item in items:
            file_key = item.get("filename") or f"file:{item.get('file_id')}"
            file_groups.setdefault(file_key, []).append(item)
        return self._interleave_lists(list(file_groups.values()))

    @staticmethod
    def _infer_display_bucket_v2(item):
        text = "\n".join(
            value
            for value in (
                item.get("filename", ""),
                item.get("knowledge_point", ""),
                item.get("stem", ""),
            )
            if value
        )
        question_type = (item.get("question_type") or "").strip()

        if any(keyword in text for keyword in ("作文", "写作")):
            return "writing", "作文"
        if any(keyword in text for keyword in ("修改病句", "病句")):
            return "sentence", "病句"
        if any(
            keyword in text
            for keyword in (
                "名著阅读",
                "名著",
                "红星照耀中国",
                "水浒",
                "简·爱",
                "鲁滨逊漂流记",
                "儒林外史",
                "西游记",
                "骆驼祥子",
                "钢铁是怎样炼成的",
                "艾青诗选",
                "保尔",
                "奥斯特洛夫斯基",
                "吴用",
                "孙悟空",
                "林冲",
            )
        ):
            return "classic", "名著"
        if any(
            keyword in text
            for keyword in (
                "综合性学习",
                "主题班会",
                "实践活动",
                "语文活动",
                "活动设计",
                "活动主题",
                "宣传语",
                "倡议书",
                "海报",
                "采访",
                "口语交际",
                "故事会",
                "访谈录",
            )
        ):
            return "practice", "综合实践"
        if any(
            keyword in text
            for keyword in (
                "语言文字运用",
                "词性",
                "短语",
                "复句",
                "朗读",
                "修辞",
                "标点",
                "句式",
                "仿写",
                "补写",
                "栏目名称",
                "命名缘由",
                "读书摘抄卡",
                "摘抄卡",
                "调查图表",
                "图表",
                "语段",
            )
        ):
            return "language", "语言运用"
        if any(
            keyword in text
            for keyword in (
                "古诗",
                "文言",
                "古代诗文",
                "默写",
                "诗歌",
                "元曲",
                "通假字",
                "一词多义",
                "倒装句",
                "句子翻译",
                "现代汉语",
                "加点词",
                "解释文中",
                "翻译下面句子",
                "【甲】",
                "【乙】",
                "（甲）",
                "（乙）",
            )
        ):
            return "classical", "古诗文"
        if any(
            keyword in text
            for keyword in (
                "阅读下面",
                "阅读下文",
                "阅读材料",
                "现代文阅读",
                "文言文阅读",
                "群文阅读",
                "选文",
                "文章",
                "材料一",
                "材料二",
                "材料三",
            )
        ):
            return "reading", "阅读"
        if question_type == "objective" or any(keyword in text for keyword in ("下列", "正确的一项", "错误的一项", "选择")):
            return "objective", "选择"
        if question_type == "fill_blank" or "填空" in text:
            return "fill_blank", "填空"
        if question_type == "subjective":
            return "subjective", "解答"
        return "other", "其他"

    def _diversify_clustered_results(self, items, query_text=""):
        if not items:
            return []

        for item in items:
            bucket, label = self._infer_display_bucket_v2(item)
            item["display_bucket"] = bucket
            item["display_bucket_label"] = label

        if not query_text or len(items) <= 10:
            return items

        window = items[: min(20, len(items))]
        bucket_counts = Counter(item["display_bucket"] for item in window)
        file_counts = Counter(item.get("filename", "") for item in window)
        dominant_bucket_ratio = max(bucket_counts.values()) / len(window) if window else 0
        dominant_file_ratio = max(file_counts.values()) / len(window) if window else 0
        if dominant_bucket_ratio < 0.45 and dominant_file_ratio < 0.35:
            return items

        bucket_groups = OrderedDict()
        for item in items:
            bucket_groups.setdefault(item["display_bucket"], []).append(item)
        diversified_buckets = [self._diversify_by_file(bucket_items) for bucket_items in bucket_groups.values()]
        return self._interleave_lists(diversified_buckets)

    def _cluster_search_rows(self, rows):
        grouped = {}
        ordered_groups = []
        for row in rows:
            item = dict(row)
            item["score"] = float(
                (item.get("filename_hit", 0) * 1000000)
                + (item.get("metadata_hit", 0) * 100000)
                - float(item.get("best_rank", 0.0) or 0.0)
            )
            item["snippet"] = (item.get("snippet") or item.get("stem") or "").strip()
            group_key = self._dedup_group_key(item)
            cluster = grouped.get(group_key)
            if cluster is None:
                cluster = {
                    **item,
                    "dedup_hash": item.get("dedup_hash", ""),
                    "source_count": 0,
                    "sources": [],
                    "source_file_names": [],
                }
                grouped[group_key] = cluster
                ordered_groups.append(cluster)
            source_entry = self._build_source_entry(item)
            cluster["sources"].append(source_entry)
            cluster["source_count"] += 1

        for cluster in ordered_groups:
            cluster["source_file_names"] = [source["file_name"] for source in cluster["sources"] if source["file_name"]]
        return ordered_groups

    def _search_question_rows(
        self,
        query="",
        subject="",
        grade="",
        question_type="",
        knowledge_point="",
    ):
        filters = []
        params = []

        if subject:
            filters.append("q.subject = ?")
            params.append(subject)
        if grade:
            filters.append("q.grade = ?")
            params.append(grade)
        if question_type:
            filters.append("q.question_type = ?")
            params.append(question_type)
        if knowledge_point:
            filters.append("q.knowledge_point LIKE ?")
            params.append(f"%{knowledge_point}%")

        query_text = (query or "").strip()
        query_terms = self._expand_query_terms(query_text)
        where_sql = (" WHERE " + " AND ".join(filters)) if filters else ""

        with self._connect() as connection:
            if query_text:
                filter_clause = (" AND " + " AND ".join(filters)) if filters else ""
                fts_terms = [build_fts_query(term) for term in query_terms if build_fts_query(term)]
                fts_selects = [
                    f"""
                        SELECT
                            q.id AS question_id,
                            bm25(questions_fts, 10.0, 4.0, 3.0, 2.0) AS fts_rank,
                            0 AS filename_hit,
                            0 AS metadata_hit
                        FROM questions_fts
                        JOIN questions q ON q.id = questions_fts.rowid
                        WHERE questions_fts MATCH ?{filter_clause}
                    """
                    for _ in fts_terms
                ]
                if not fts_selects:
                    fts_selects = [
                        f"""
                        SELECT
                            q.id AS question_id,
                            bm25(questions_fts, 10.0, 4.0, 3.0, 2.0) AS fts_rank,
                            0 AS filename_hit,
                            0 AS metadata_hit
                        FROM questions_fts
                        JOIN questions q ON q.id = questions_fts.rowid
                        WHERE 1 = 0
                        """
                    ]

                like_values = [f"%{term}%" for term in query_terms]
                filename_hit_sql = " OR ".join("f.filename LIKE ?" for _ in like_values) or "0"
                metadata_hit_sql = (
                    " OR ".join(
                        "(q.subject LIKE ? OR q.grade LIKE ? OR q.question_type LIKE ? OR q.knowledge_point LIKE ?)"
                        for _ in like_values
                    )
                    or "0"
                )
                content_match_sql = (
                    " OR ".join(
                        "(f.filename LIKE ? OR q.subject LIKE ? OR q.grade LIKE ? OR q.question_type LIKE ? OR q.knowledge_point LIKE ? OR q.stem LIKE ? OR q.answer LIKE ? OR q.analysis LIKE ?)"
                        for _ in like_values
                    )
                    or "0"
                )
                ranked_match_params = []
                for fts_term in fts_terms:
                    ranked_match_params.extend([fts_term, *params])
                for like_value in like_values:
                    ranked_match_params.append(like_value)
                for like_value in like_values:
                    ranked_match_params.extend([like_value, like_value, like_value, like_value])
                for like_value in like_values:
                    ranked_match_params.extend(
                        [like_value, like_value, like_value, like_value, like_value, like_value, like_value, like_value]
                    )
                ranked_match_params.extend(params)
                rows = connection.execute(
                    f"""
                    WITH ranked_matches AS (
                        {" UNION ALL ".join(fts_selects)}

                        UNION ALL

                        SELECT
                            q.id AS question_id,
                            NULL AS fts_rank,
                            CASE WHEN {filename_hit_sql} THEN 1 ELSE 0 END AS filename_hit,
                            CASE WHEN {metadata_hit_sql} THEN 1 ELSE 0 END AS metadata_hit
                        FROM questions q
                        JOIN files f ON f.id = q.file_id
                        WHERE ({content_match_sql}){filter_clause}
                    ),
                    merged_matches AS (
                        SELECT
                            question_id,
                            MIN(COALESCE(fts_rank, 1e9)) AS best_rank,
                            MAX(filename_hit) AS filename_hit,
                            MAX(metadata_hit) AS metadata_hit
                        FROM ranked_matches
                        GROUP BY question_id
                    )
                    SELECT
                        q.*,
                        f.filename,
                        f.file_path,
                        substr(q.stem, 1, 160) AS snippet,
                        merged_matches.best_rank,
                        merged_matches.filename_hit,
                        merged_matches.metadata_hit
                    FROM merged_matches
                    JOIN questions q ON q.id = merged_matches.question_id
                    JOIN files f ON f.id = q.file_id
                    ORDER BY
                        merged_matches.filename_hit DESC,
                        merged_matches.metadata_hit DESC,
                        merged_matches.best_rank ASC,
                        q.updated_at DESC,
                        q.id DESC
                    """,
                    ranked_match_params,
                ).fetchall()
            else:
                rows = connection.execute(
                    f"""
                    SELECT
                        q.*,
                        f.filename,
                        f.file_path,
                        substr(q.stem, 1, 160) AS snippet,
                        0.0 AS best_rank,
                        0 AS filename_hit,
                        0 AS metadata_hit
                    FROM questions q
                    JOIN files f ON f.id = q.file_id
                    {where_sql}
                    ORDER BY q.updated_at DESC, q.id DESC
                    """,
                    params,
                ).fetchall()
        return rows

    def _search_block_rows(
        self,
        query="",
        subject="",
        grade="",
        question_type="",
        knowledge_point="",
        subject_variants=None,
        grade_variants=None,
    ):
        filters = []
        params = []
        subject_variants = tuple(subject_variants or ())
        grade_variants = tuple(grade_variants or ())

        if subject:
            subject_filename_sql = " OR ".join("f.filename LIKE ?" for _ in subject_variants) or "0"
            filters.append(f"(qb.subject = ? OR q.subject = ? OR {subject_filename_sql})")
            params.extend([subject, subject])
            params.extend([f"%{value}%" for value in subject_variants])
        if grade:
            grade_filename_sql = " OR ".join("f.filename LIKE ?" for _ in grade_variants) or "0"
            filters.append(f"(qb.grade = ? OR q.grade = ? OR {grade_filename_sql})")
            params.extend([grade, grade])
            params.extend([f"%{value}%" for value in grade_variants])
        if question_type:
            filters.append("q.question_type = ?")
            params.append(question_type)
        if knowledge_point:
            filters.append("q.knowledge_point LIKE ?")
            params.append(f"%{knowledge_point}%")

        query_text = (query or "").strip()
        query_terms = self._expand_query_terms(query_text)
        where_sql = (" AND " + " AND ".join(filters)) if filters else ""

        with self._connect() as connection:
            if query_terms:
                like_values = [f"%{term}%" for term in query_terms]
                filename_hit_sql = " OR ".join("f.filename LIKE ?" for _ in like_values) or "0"
                metadata_hit_sql = (
                    " OR ".join(
                        "(qb.subject LIKE ? OR qb.grade LIKE ? OR q.subject LIKE ? OR q.grade LIKE ? OR q.knowledge_point LIKE ?)"
                        for _ in like_values
                    )
                    or "0"
                )
                content_match_sql = (
                    " OR ".join(
                        "("
                        "qb.raw_content LIKE ? OR f.filename LIKE ? OR qb.subject LIKE ? OR qb.grade LIKE ? "
                        "OR COALESCE(q.knowledge_point, '') LIKE ? OR COALESCE(q.stem, '') LIKE ? "
                        "OR COALESCE(q.answer, '') LIKE ? OR COALESCE(q.analysis, '') LIKE ?"
                        ")"
                        for _ in like_values
                    )
                    or "0"
                )
                block_params = []
                for like_value in like_values:
                    block_params.append(like_value)
                for like_value in like_values:
                    block_params.extend([like_value, like_value, like_value, like_value, like_value])
                for like_value in like_values:
                    block_params.extend(
                        [like_value, like_value, like_value, like_value, like_value, like_value, like_value, like_value]
                    )
                block_params.extend(params)
                rows = connection.execute(
                    f"""
                    SELECT
                        qb.id AS id,
                        q.id AS question_id,
                        qb.id AS block_id,
                        qb.file_id,
                        f.filename,
                        f.file_path,
                        COALESCE(NULLIF(q.subject, ''), qb.subject, '') AS subject,
                        COALESCE(NULLIF(q.grade, ''), qb.grade, '') AS grade,
                        COALESCE(q.question_type, '') AS question_type,
                        COALESCE(q.knowledge_point, '') AS knowledge_point,
                        COALESCE(NULLIF(q.stem, ''), qb.raw_content) AS stem,
                        COALESCE(q.answer, '') AS answer,
                        COALESCE(q.analysis, '') AS analysis,
                        COALESCE(q.source_page, '') AS source_page,
                        COALESCE(
                            NULLIF(q.source_ref, ''),
                            CASE
                                WHEN trim(COALESCE(qb.source_ref_start, '')) <> '' AND trim(COALESCE(qb.source_ref_end, '')) <> ''
                                     AND qb.source_ref_start <> qb.source_ref_end
                                THEN qb.source_ref_start || '-' || qb.source_ref_end
                                ELSE COALESCE(qb.source_ref_start, '')
                            END
                        ) AS source_ref,
                        COALESCE(q.dedup_hash, '') AS dedup_hash,
                        qb.raw_content,
                        qb.block_type,
                        substr(COALESCE(NULLIF(q.stem, ''), qb.raw_content), 1, 160) AS snippet,
                        0.0 AS best_rank,
                        CASE WHEN {filename_hit_sql} THEN 1 ELSE 0 END AS filename_hit,
                        CASE WHEN {metadata_hit_sql} THEN 1 ELSE 0 END AS metadata_hit,
                        qb.updated_at
                    FROM question_blocks qb
                    JOIN files f ON f.id = qb.file_id
                    LEFT JOIN questions q ON q.block_id = qb.id
                    WHERE ({content_match_sql}){where_sql}
                    ORDER BY
                        filename_hit DESC,
                        metadata_hit DESC,
                        qb.updated_at DESC,
                        qb.id DESC
                    """,
                    block_params,
                ).fetchall()
            else:
                rows = connection.execute(
                    f"""
                    SELECT
                        qb.id AS id,
                        q.id AS question_id,
                        qb.id AS block_id,
                        qb.file_id,
                        f.filename,
                        f.file_path,
                        COALESCE(NULLIF(q.subject, ''), qb.subject, '') AS subject,
                        COALESCE(NULLIF(q.grade, ''), qb.grade, '') AS grade,
                        COALESCE(q.question_type, '') AS question_type,
                        COALESCE(q.knowledge_point, '') AS knowledge_point,
                        COALESCE(NULLIF(q.stem, ''), qb.raw_content) AS stem,
                        COALESCE(q.answer, '') AS answer,
                        COALESCE(q.analysis, '') AS analysis,
                        COALESCE(q.source_page, '') AS source_page,
                        COALESCE(
                            NULLIF(q.source_ref, ''),
                            CASE
                                WHEN trim(COALESCE(qb.source_ref_start, '')) <> '' AND trim(COALESCE(qb.source_ref_end, '')) <> ''
                                     AND qb.source_ref_start <> qb.source_ref_end
                                THEN qb.source_ref_start || '-' || qb.source_ref_end
                                ELSE COALESCE(qb.source_ref_start, '')
                            END
                        ) AS source_ref,
                        COALESCE(q.dedup_hash, '') AS dedup_hash,
                        qb.raw_content,
                        qb.block_type,
                        substr(COALESCE(NULLIF(q.stem, ''), qb.raw_content), 1, 160) AS snippet,
                        0.0 AS best_rank,
                        0 AS filename_hit,
                        0 AS metadata_hit,
                        qb.updated_at
                    FROM question_blocks qb
                    JOIN files f ON f.id = qb.file_id
                    LEFT JOIN questions q ON q.block_id = qb.id
                    WHERE 1 = 1 {where_sql}
                    ORDER BY qb.updated_at DESC, qb.id DESC
                    """,
                    params,
                ).fetchall()
        return rows

    def search_questions(
        self,
        query="",
        subject="",
        grade="",
        question_type="",
        knowledge_point="",
        page=1,
        page_size=20,
    ):
        offset = max(0, (max(page, 1) - 1) * max(page_size, 1))
        limit = max(1, min(page_size, 100))
        parsed_query = self._extract_structured_query(query, subject=subject, grade=grade)
        attempts = []

        def add_attempt(query_text, subject_text, grade_text):
            attempt_key = ((query_text or "").strip(), (subject_text or "").strip(), (grade_text or "").strip())
            if attempt_key in attempts:
                return
            attempts.append(attempt_key)

        add_attempt(parsed_query["query"], parsed_query["subject"], parsed_query["grade"])

        inferred_from_query = not subject and not grade and ((parsed_query["subject"] or "") or (parsed_query["grade"] or ""))
        if inferred_from_query:
            if parsed_query["subject"]:
                add_attempt(parsed_query["query"], parsed_query["subject"], "")
            if parsed_query["grade"]:
                add_attempt(parsed_query["query"], "", parsed_query["grade"])
            if parsed_query["query"]:
                add_attempt(parsed_query["query"], "", "")
            if not parsed_query["query"] and (query or "").strip():
                add_attempt((query or "").strip(), "", "")

        rows = []
        for attempt_query, attempt_subject, attempt_grade in attempts:
            rows = self._search_block_rows(
                query=attempt_query,
                subject=attempt_subject,
                grade=attempt_grade,
                question_type=question_type,
                knowledge_point=knowledge_point,
                subject_variants=self._subject_variants(attempt_subject),
                grade_variants=self._grade_variants(attempt_grade),
            )
            if rows:
                break

        clustered_results = self._cluster_search_rows(rows)
        clustered_results = self._diversify_clustered_results(clustered_results, query_text=(parsed_query["query"] or query or "").strip())
        total = len(clustered_results)
        results = clustered_results[offset : offset + limit]
        return {"total": total, "page": page, "page_size": limit, "results": results}

    def get_questions_by_ids(self, question_ids):
        ids = [int(value) for value in question_ids if str(value).isdigit()]
        if not ids:
            return []
        placeholders = ", ".join("?" for _ in ids)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT q.*, f.filename, f.file_path
                FROM questions q
                JOIN files f ON f.id = q.file_id
                WHERE q.id IN ({placeholders})
                ORDER BY q.id
                """,
                ids,
            ).fetchall()
            return [dict(row) for row in rows]
