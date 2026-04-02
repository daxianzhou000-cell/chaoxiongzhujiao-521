from datetime import date
from io import BytesIO

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Pt

from .repository import QuestionRepository
from .text_utils import normalize_math_text


def _style_paragraph(paragraph, space_after_pt=4):
    paragraph.paragraph_format.space_before = 0
    paragraph.paragraph_format.space_after = Pt(space_after_pt)
    paragraph.paragraph_format.line_spacing = 1.2
    paragraph.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT


def _style_run(run, *, bold=False, font_size=11):
    run.bold = bold
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(font_size)


def build_docx_from_question_ids(question_ids, query_text="", db_path=None, include_answer=True, include_analysis=True):
    repository = QuestionRepository(db_path)
    questions = repository.get_questions_by_ids(question_ids)

    document = Document()
    document.add_heading("超熊助教-精选习题集", level=1)
    meta = document.add_paragraph()
    _style_paragraph(meta, space_after_pt=2)
    _style_run(meta.add_run(f"搜索词：{normalize_math_text(query_text)}"), font_size=11)
    meta2 = document.add_paragraph()
    _style_paragraph(meta2, space_after_pt=6)
    _style_run(meta2.add_run(f"Date: {date.today().isoformat()}"), font_size=10)

    for index, question in enumerate(questions, start=1):
        paragraph = document.add_paragraph()
        _style_paragraph(paragraph)
        _style_run(paragraph.add_run(f"{index}. "), bold=True)
        _style_run(paragraph.add_run(normalize_math_text(question["stem"] or question.get("raw_content") or "")))

        if include_answer and question.get("answer"):
            answer_paragraph = document.add_paragraph()
            _style_paragraph(answer_paragraph, space_after_pt=2)
            _style_run(answer_paragraph.add_run("答案："))
            _style_run(answer_paragraph.add_run(normalize_math_text(question["answer"])))

        if include_analysis and question.get("analysis"):
            analysis_paragraph = document.add_paragraph()
            _style_paragraph(analysis_paragraph, space_after_pt=6)
            _style_run(analysis_paragraph.add_run("解析："))
            _style_run(analysis_paragraph.add_run(normalize_math_text(question["analysis"])))

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue(), questions
