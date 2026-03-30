from datetime import date
from io import BytesIO

from docx import Document

from .repository import QuestionRepository


def build_docx_from_question_ids(question_ids, query_text="", db_path=None, include_answer=True, include_analysis=True):
    repository = QuestionRepository(db_path)
    questions = repository.get_questions_by_ids(question_ids)

    document = Document()
    document.add_heading("超熊助教-精选习题集", level=1)
    document.add_paragraph(f"搜索词: {query_text}")
    document.add_paragraph(f"Date: {date.today().isoformat()}")

    for index, question in enumerate(questions, start=1):
        document.add_paragraph(f"{index}. {question['stem']}")
        if include_answer and question.get("answer"):
            document.add_paragraph(f"答案：{question['answer']}")
        if include_analysis and question.get("analysis"):
            document.add_paragraph(f"解析：{question['analysis']}")
        document.add_paragraph("")

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue(), questions
