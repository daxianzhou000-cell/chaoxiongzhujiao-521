import os
import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = Path(os.environ.get("PUDDING_QUESTION_DB", PROJECT_ROOT / "question_bank.sqlite3"))


def get_connection(db_path=None):
    database_path = Path(db_path or DEFAULT_DB_PATH)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


def initialize_database(db_path=None):
    with get_connection(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL UNIQUE,
                file_type TEXT NOT NULL,
                file_size INTEGER NOT NULL DEFAULT 0,
                modified_ns INTEGER NOT NULL DEFAULT 0,
                content_hash TEXT NOT NULL DEFAULT '',
                imported_at TEXT NOT NULL,
                parse_status TEXT NOT NULL DEFAULT 'pending',
                parse_error TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_id INTEGER NOT NULL,
                block_id INTEGER,
                subject TEXT NOT NULL DEFAULT '',
                grade TEXT NOT NULL DEFAULT '',
                chapter TEXT NOT NULL DEFAULT '',
                section TEXT NOT NULL DEFAULT '',
                knowledge_point TEXT NOT NULL DEFAULT '',
                question_type TEXT NOT NULL DEFAULT '',
                stem TEXT NOT NULL,
                answer TEXT NOT NULL DEFAULT '',
                analysis TEXT NOT NULL DEFAULT '',
                difficulty TEXT NOT NULL DEFAULT '',
                source_page TEXT NOT NULL DEFAULT '',
                source_ref TEXT NOT NULL DEFAULT '',
                dedup_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS question_blocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_id INTEGER NOT NULL,
                block_index INTEGER NOT NULL,
                block_type TEXT NOT NULL DEFAULT 'question',
                subject TEXT NOT NULL DEFAULT '',
                grade TEXT NOT NULL DEFAULT '',
                source_ref_start TEXT NOT NULL DEFAULT '',
                source_ref_end TEXT NOT NULL DEFAULT '',
                raw_content TEXT NOT NULL,
                parse_status TEXT NOT NULL DEFAULT 'pending',
                parse_error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_questions_file_id
            ON questions(file_id);

            CREATE INDEX IF NOT EXISTS idx_questions_subject_grade_type
            ON questions(subject, grade, question_type);

            CREATE INDEX IF NOT EXISTS idx_questions_knowledge_point
            ON questions(knowledge_point);

            CREATE INDEX IF NOT EXISTS idx_questions_block_id
            ON questions(block_id);

            CREATE INDEX IF NOT EXISTS idx_question_blocks_file_index
            ON question_blocks(file_id, block_index);

            CREATE INDEX IF NOT EXISTS idx_question_blocks_subject_grade
            ON question_blocks(subject, grade);

            CREATE VIRTUAL TABLE IF NOT EXISTS questions_fts
            USING fts5(
                stem,
                answer,
                analysis,
                knowledge_point,
                content='questions',
                content_rowid='id',
                tokenize='unicode61'
            );

            CREATE TRIGGER IF NOT EXISTS questions_ai AFTER INSERT ON questions BEGIN
                INSERT INTO questions_fts(rowid, stem, answer, analysis, knowledge_point)
                VALUES (new.id, new.stem, new.answer, new.analysis, new.knowledge_point);
            END;

            CREATE TRIGGER IF NOT EXISTS questions_ad AFTER DELETE ON questions BEGIN
                INSERT INTO questions_fts(questions_fts, rowid, stem, answer, analysis, knowledge_point)
                VALUES ('delete', old.id, old.stem, old.answer, old.analysis, old.knowledge_point);
            END;

            CREATE TRIGGER IF NOT EXISTS questions_au AFTER UPDATE ON questions BEGIN
                INSERT INTO questions_fts(questions_fts, rowid, stem, answer, analysis, knowledge_point)
                VALUES ('delete', old.id, old.stem, old.answer, old.analysis, old.knowledge_point);
                INSERT INTO questions_fts(rowid, stem, answer, analysis, knowledge_point)
                VALUES (new.id, new.stem, new.answer, new.analysis, new.knowledge_point);
            END;
            """
        )
        ensure_column(connection, "questions", "block_id", "INTEGER")
        ensure_question_dedup_indexes(connection)


def rebuild_fts_index(connection):
    connection.execute("INSERT INTO questions_fts(questions_fts) VALUES('rebuild')")


def ensure_column(connection, table_name, column_name, column_definition):
    existing_columns = {
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in existing_columns:
        connection.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}")


def ensure_question_dedup_indexes(connection):
    connection.execute("DROP INDEX IF EXISTS idx_questions_dedup_hash")
    connection.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_questions_file_dedup_hash
        ON questions(file_id, dedup_hash)
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_questions_dedup_hash
        ON questions(dedup_hash)
        """
    )
