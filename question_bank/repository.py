from datetime import datetime, timezone
from pathlib import Path

from .db import get_connection, initialize_database, rebuild_fts_index


def build_fts_query(query_text):
    tokens = []
    for raw in (query_text or "").replace("\u3000", " ").split():
        token = raw.strip().replace('"', "")
        if token:
            tokens.append(f'"{token}"')
    return " AND ".join(tokens)


class QuestionRepository:
    def __init__(self, db_path=None):
        self.db_path = db_path
        initialize_database(db_path)

    def _connect(self):
        return get_connection(self.db_path)

    @staticmethod
    def _utc_now_text():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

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
                        file_id, subject, grade, chapter, section, knowledge_point,
                        question_type, stem, answer, analysis, difficulty,
                        source_page, source_ref, dedup_hash, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        file_id,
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

    def get_file_by_path(self, file_path):
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM files WHERE file_path = ?", (str(file_path),)).fetchone()
            return dict(row) if row else None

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

        offset = max(0, (max(page, 1) - 1) * max(page_size, 1))
        limit = max(1, min(page_size, 100))
        query_text = (query or "").strip()
        fts_query = build_fts_query(query_text)
        where_sql = (" WHERE " + " AND ".join(filters)) if filters else ""

        with self._connect() as connection:
            if query_text:
                filter_clause = (" AND " + " AND ".join(filters)) if filters else ""
                like_value = f"%{query_text}%"
                rows = connection.execute(
                    f"""
                    WITH ranked_matches AS (
                        SELECT
                            q.id AS question_id,
                            bm25(questions_fts, 10.0, 4.0, 3.0, 2.0) AS fts_rank,
                            0 AS filename_hit,
                            0 AS metadata_hit
                        FROM questions_fts
                        JOIN questions q ON q.id = questions_fts.rowid
                        WHERE questions_fts MATCH ?{filter_clause}

                        UNION ALL

                        SELECT
                            q.id AS question_id,
                            NULL AS fts_rank,
                            CASE WHEN f.filename LIKE ? THEN 1 ELSE 0 END AS filename_hit,
                            CASE
                                WHEN q.subject LIKE ? OR q.grade LIKE ? OR q.question_type LIKE ? OR q.knowledge_point LIKE ?
                                THEN 1 ELSE 0
                            END AS metadata_hit
                        FROM questions q
                        JOIN files f ON f.id = q.file_id
                        WHERE (
                            f.filename LIKE ?
                            OR q.subject LIKE ?
                            OR q.grade LIKE ?
                            OR q.question_type LIKE ?
                            OR q.knowledge_point LIKE ?
                            OR q.stem LIKE ?
                            OR q.answer LIKE ?
                            OR q.analysis LIKE ?
                        ){filter_clause}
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
                    LIMIT ? OFFSET ?
                    """,
                    [
                        fts_query,
                        *params,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        *params,
                        limit,
                        offset,
                    ],
                ).fetchall()
                total = connection.execute(
                    f"""
                    WITH ranked_matches AS (
                        SELECT q.id AS question_id
                        FROM questions_fts
                        JOIN questions q ON q.id = questions_fts.rowid
                        WHERE questions_fts MATCH ?{filter_clause}

                        UNION

                        SELECT q.id AS question_id
                        FROM questions q
                        JOIN files f ON f.id = q.file_id
                        WHERE (
                            f.filename LIKE ?
                            OR q.subject LIKE ?
                            OR q.grade LIKE ?
                            OR q.question_type LIKE ?
                            OR q.knowledge_point LIKE ?
                            OR q.stem LIKE ?
                            OR q.answer LIKE ?
                            OR q.analysis LIKE ?
                        ){filter_clause}
                    )
                    SELECT COUNT(*) FROM ranked_matches
                    """,
                    [
                        fts_query,
                        *params,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        like_value,
                        *params,
                    ],
                ).fetchone()[0]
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
                    LIMIT ? OFFSET ?
                    """,
                    [*params, limit, offset],
                ).fetchall()
                total = connection.execute(f"SELECT COUNT(*) FROM questions q {where_sql}", params).fetchone()[0]

        results = []
        for row in rows:
            item = dict(row)
            item["score"] = float(
                (item.get("filename_hit", 0) * 1000000)
                + (item.get("metadata_hit", 0) * 100000)
                - float(item.get("best_rank", 0.0) or 0.0)
            )
            item["snippet"] = (item.get("snippet") or item.get("stem") or "").strip()
            results.append(item)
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
