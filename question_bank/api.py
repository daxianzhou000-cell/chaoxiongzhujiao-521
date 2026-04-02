import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query

from .db import DEFAULT_DB_PATH, initialize_database
from .repository import QuestionRepository


DB_PATH = os.environ.get("PUDDING_QUESTION_DB", str(DEFAULT_DB_PATH))


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database(DB_PATH)
    yield


app = FastAPI(title="Pudding Question Bank API", lifespan=lifespan)


@app.get("/health")
def health():
    repository = QuestionRepository(DB_PATH)
    stats = repository.get_stats()
    return {"ok": True, **stats}


@app.get("/reindex")
def reindex():
    repository = QuestionRepository(DB_PATH)
    repository.rebuild_index()
    stats = repository.get_stats()
    return {"ok": True, **stats, "reindexed": True}


@app.get("/search")
def search(
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    subject: str = Query(default=""),
    grade: str = Query(default=""),
    question_type: str = Query(default=""),
    knowledge_point: str = Query(default=""),
):
    repository = QuestionRepository(DB_PATH)
    payload = repository.search_questions(
        query=q,
        subject=subject,
        grade=grade,
        question_type=question_type,
        knowledge_point=knowledge_point,
        page=page,
        page_size=page_size,
    )
    results = []
    for item in payload["results"]:
        results.append(
            {
                "question_id": item.get("question_id"),
                "block_id": item.get("block_id", item["id"]),
                "file_id": item["file_id"],
                "file_name": item["filename"],
                "source_path": item["file_path"],
                "score": item["score"],
                "snippet": item["snippet"],
                "stem": item["stem"],
                "raw_content": item.get("raw_content", item["stem"]),
                "answer": item["answer"],
                "analysis": item["analysis"],
                "knowledge_point": item["knowledge_point"],
                "subject": item["subject"],
                "grade": item["grade"],
                "question_type": item["question_type"],
                "source_page": item["source_page"],
                "source_ref": item["source_ref"],
                "dedup_hash": item.get("dedup_hash", ""),
                "source_count": item.get("source_count", 1),
                "sources": item.get("sources", []),
                "display_bucket": item.get("display_bucket", ""),
                "display_bucket_label": item.get("display_bucket_label", ""),
            }
        )
    return {
        "ok": True,
        "query": q,
        "count": len(results),
        "total": payload["total"],
        "page": payload["page"],
        "page_size": payload["page_size"],
        "results": results,
    }
