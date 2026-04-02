import hashlib
import re


QUESTION_START_PATTERN = re.compile(r"^\s*(?:\d+[\.、\s\)]|\(\d+\)|（\d+）)")
SPECIAL_PREFIX_PATTERN = re.compile(r"^[|·•■□◆◇●○※]+")
NUMBER_PREFIX_PATTERN = re.compile(r"^(\s*(?:\d+[\.、\s\)]|\(\d+\)|（\d+）))")
ANSWER_MARKER_PATTERN = re.compile(r"^\s*(?:答案|参考答案|【答案】)[:：]?\s*(.*)$")
ANALYSIS_MARKER_PATTERN = re.compile(r"^\s*(?:解析|答案解析|思路点拨|【解析】|【详解】)[:：]?\s*(.*)$")
KNOWLEDGE_MARKER_PATTERN = re.compile(r"^\s*(?:知识点|考点)[:：]?\s*(.*)$")

INLINE_ANSWER_MARKER_PATTERN = re.compile(r"(?:【答案】|参考答案|答案)[:：]?\s*")
INLINE_ANALYSIS_MARKER_PATTERN = re.compile(r"(?:【解析】|【详解】|答案解析|解析|思路点拨)[:：]?\s*")
OPTION_ANSWER_PATTERN = re.compile(
    r"(?:故选|故答案为|故答案是|答案为|答案是|答案|参考答案为|参考答案是|参考答案)[:：]?\s*([A-DＡ-Ｄ])\b"
)
ANSWER_ONLY_LINE_PATTERN = re.compile(r"^\s*(\d+)\.\s*([A-DＡ-Ｄ])\s*$")
ANSWER_HINT_LINE_PATTERN = re.compile(
    r"^\s*(?:故选|故答案为|故答案是|答案为|答案是|答案|参考答案为|参考答案是|参考答案)[:：]?\s*[A-DＡ-Ｄ]\b"
)
NUMBER_ONLY_STEM_PATTERN = re.compile(r"^\s*\d+[\.、]?\s*$")
NUMBER_FRAGMENT_WORD_PATTERN = re.compile(
    r"^\s*\d+[\.、]?\s*(?:故|答|答案|解析|详解|分析|点评|注|例|为)\s*$"
)
TEACHING_PLAN_KEYWORDS = (
    "教师活动",
    "学生活动",
    "设计意图",
    "教学目标",
    "教学过程",
    "板书设计",
    "导入新课",
    "课堂小结",
    "教学反思",
)
QUESTION_SIGNAL_KEYWORDS = (
    "下列",
    "阅读",
    "作文",
    "解答",
    "求",
    "已知",
    "填空",
    "完成下面",
    "请根据",
)

# 语文类资料常见的大题边界。遇到这些结构时，上一题应当立刻截断。
SECTION_TITLE_PATTERN = re.compile(r"^\s*[一二三四五六七八九十]+、")
READING_PROMPT_PATTERN = re.compile(r"^\s*阅读(?:下面|下文|以下|材料|选文)")
SECTION_KEYWORD_PATTERN = re.compile(r"^\s*(?:现代文阅读|文言文阅读|作文)(?:$|[：:（(])")
READING_SECTION_KEYWORD_PATTERN = re.compile(r"^\s*(?:现代文阅读|文言文阅读)(?:$|[：:（(])")
READING_INLINE_HINT_PATTERN = re.compile(r"(?:阅读(?:下面|下文|以下|材料|选文)|现代文阅读|文言文阅读)")
MATERIAL_HEADING_PATTERN = re.compile(
    r"^\s*(?:【?材料[一二三四五六七八九十0-9]+】?|材料[一二三四五六七八九十0-9]+[：:]?)\s*$"
)
MAX_CONTEXT_LINES = 4


def normalize_line_text(line):
    normalized = (line or "").replace("\u3000", " ")
    normalized = normalized.replace("\uff0e", ".").replace("\uff09", ")")
    normalized = re.sub(r"[ \t]+", " ", normalized).strip()
    normalized = SPECIAL_PREFIX_PATTERN.sub("", normalized).strip()
    return normalized


def build_line_records(content_text):
    records = []
    for raw_line in str(content_text or "").splitlines():
        records.append({"raw": raw_line.rstrip(), "normalized": normalize_line_text(raw_line)})
    while records and not records[0]["normalized"]:
        records.pop(0)
    while records and not records[-1]["normalized"]:
        records.pop()
    return records


def is_question_start(line):
    return bool(line and QUESTION_START_PATTERN.match(line))


def is_section_boundary(line):
    if not line:
        return False
    return bool(
        SECTION_TITLE_PATTERN.match(line)
        or READING_PROMPT_PATTERN.match(line)
        or SECTION_KEYWORD_PATTERN.match(line)
    )


def is_reading_group_trigger(line):
    if not line:
        return False
    return bool(
        READING_PROMPT_PATTERN.match(line)
        or READING_SECTION_KEYWORD_PATTERN.match(line)
        or (SECTION_TITLE_PATTERN.match(line) and READING_INLINE_HINT_PATTERN.search(line))
    )


def is_context_heading(line):
    if not line:
        return False
    return bool(is_section_boundary(line) or MATERIAL_HEADING_PATTERN.match(line))


def extract_question_number(line):
    match = re.match(r"^\s*(?:\(|（)?(\d+)", line or "")
    if match:
        return match.group(1)
    return ""


def join_record_lines(records):
    return "\n".join(record["normalized"] for record in records if record["normalized"]).strip()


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
        current_line = records[index]["normalized"]
        if is_question_start(current_line) or is_section_boundary(current_line):
            end_index = index
            break

    block_records = records[start_index:end_index]
    content = join_record_lines(block_records)
    if not content:
        return None
    return {
        "content": content,
        "lines": [record["normalized"] for record in block_records if record["normalized"]],
        "source_ref": extract_question_number(block_records[0]["normalized"]),
        "source_ref_start": extract_question_number(block_records[0]["normalized"]),
        "source_ref_end": extract_question_number(block_records[0]["normalized"]),
        "block_type": "question",
    }


def capture_reading_group(records, hit_index, context_lines):
    end_index = len(records)
    for index in range(hit_index + 1, len(records)):
        current_line = records[index]["normalized"]
        if is_section_boundary(current_line):
            end_index = index
            break

    block_records = records[hit_index:end_index]
    block_lines = [record["normalized"] for record in block_records if record["normalized"]]
    merged_lines = [line for line in context_lines if line] + block_lines
    if not merged_lines:
        return None, hit_index + 1
    return (
        {
            "content": "\n".join(merged_lines).strip(),
            "lines": merged_lines,
            "source_ref": extract_question_number(block_records[0]["normalized"]),
            "source_ref_start": extract_question_number(block_records[0]["normalized"]),
            "source_ref_end": extract_question_number(block_records[-1]["normalized"]),
            "block_type": "reading_group",
        },
        end_index,
    )


def prepend_context_lines(block, context_lines):
    lines = [line for line in context_lines if line]
    if not lines:
        return block
    merged_lines = lines + block["lines"]
    return {
        **block,
        "content": "\n".join(merged_lines).strip(),
        "lines": merged_lines,
    }


def extract_all_question_blocks(content_text):
    records = build_line_records(content_text)
    blocks = []
    pending_context = []
    reading_context = []
    reading_group_active = False
    index = 0
    while index < len(records):
        record = records[index]
        normalized = record["normalized"]
        if not normalized:
            index += 1
            continue

        if is_reading_group_trigger(normalized):
            seed_context = [line for line in pending_context if line]
            if not reading_group_active:
                reading_context = seed_context
            if not reading_context or reading_context[-1] != normalized:
                reading_context.append(normalized)
            reading_group_active = True
            pending_context = []
            index += 1
            continue

        if reading_group_active and not is_question_start(normalized):
            if is_section_boundary(normalized):
                reading_context = []
                reading_group_active = False
                pending_context = [normalized] if is_context_heading(normalized) else []
                index += 1
                continue
            reading_context.append(normalized)
            index += 1
            continue

        if is_context_heading(normalized):
            pending_context.append(normalized)
            pending_context = pending_context[-MAX_CONTEXT_LINES:]
            index += 1
            continue
        if not is_question_start(normalized):
            index += 1
            continue

        if reading_group_active:
            block, next_index = capture_reading_group(records, index, reading_context)
            reading_context = []
            reading_group_active = False
            pending_context = []
            if block:
                blocks.append(block)
            index = next_index
            continue

        block = capture_atomic_block(records, index)
        if block:
            if pending_context:
                block = prepend_context_lines(block, pending_context)
                pending_context = []
            blocks.append(block)
        index += 1
    return blocks


def finalize_question_block(block, block_index, subject="", grade=""):
    lines = [line for line in block.get("lines", []) if line]
    source_ref = block.get("source_ref", "")
    source_ref_start = block.get("source_ref_start", source_ref)
    source_ref_end = block.get("source_ref_end", source_ref_start)
    block_type = block.get("block_type") or ("reading_group" if len(lines) > 1 and any(is_reading_group_trigger(line) for line in lines[:2]) else "question")
    return {
        "block_index": int(block_index),
        "block_type": block_type,
        "subject": subject or "",
        "grade": grade or "",
        "source_ref_start": source_ref_start or "",
        "source_ref_end": source_ref_end or source_ref_start or "",
        "raw_content": block.get("content", "").strip(),
        "lines": lines,
        "source_ref": source_ref or source_ref_start or "",
    }


def extract_question_blocks(content_text, subject="", grade=""):
    raw_blocks = extract_all_question_blocks(content_text)
    blocks = []
    for index, block in enumerate(raw_blocks):
        finalized = finalize_question_block(block, block_index=index, subject=subject, grade=grade)
        if finalized["raw_content"]:
            blocks.append(finalized)
    return blocks


def strip_number_prefix(line):
    match = NUMBER_PREFIX_PATTERN.match(line or "")
    if not match:
        return (line or "").strip()
    return line[len(match.group(1)) :].lstrip()


def classify_question_type(lines):
    text = "\n".join(lines)
    compact = text.replace(" ", "")
    if re.search(r"(^|\n)\s*[A-DＡ-Ｄ][\.\)）、:：]", text):
        return "objective"
    if "____" in text or "___" in text or "填空" in compact:
        return "fill_blank"
    if any(keyword in compact for keyword in ("解答", "计算", "证明", "说明理由", "作图", "求值", "求证")):
        return "subjective"
    return "unknown"


def append_unique(target, value):
    cleaned = (value or "").strip()
    if not cleaned:
        return
    if cleaned not in target:
        target.append(cleaned)


def split_inline_segments(line):
    normalized = (line or "").strip()
    if not normalized:
        return {"stem": "", "answer": "", "analysis": ""}

    answer_match = INLINE_ANSWER_MARKER_PATTERN.search(normalized)
    analysis_match = INLINE_ANALYSIS_MARKER_PATTERN.search(normalized)

    split_points = []
    if answer_match:
        split_points.append(("answer", answer_match.start(), answer_match.end()))
    if analysis_match:
        split_points.append(("analysis", analysis_match.start(), analysis_match.end()))

    if not split_points:
        return {"stem": normalized, "answer": "", "analysis": ""}

    split_points.sort(key=lambda item: item[1])
    stem_part = normalized[: split_points[0][1]].rstrip("：: ")
    answer_part = ""
    analysis_part = ""

    for index, (kind, start, end) in enumerate(split_points):
        next_start = split_points[index + 1][1] if index + 1 < len(split_points) else len(normalized)
        value = normalized[end:next_start].strip()
        if kind == "answer":
            answer_part = value
        else:
            analysis_part = value

    return {"stem": stem_part, "answer": answer_part, "analysis": analysis_part}


def extract_choice_answer(text):
    match = OPTION_ANSWER_PATTERN.search(text or "")
    if match:
        return match.group(1)
    return ""


def normalize_extracted_stem(stem_lines, original_lines):
    stem = "\n".join(line for line in stem_lines if line).strip()
    if stem:
        return stem

    # 如果这一块只剩答案/解析，不再回退成原始脏内容。
    meaningful_lines = []
    for line in original_lines:
        compact = (line or "").strip()
        if not compact:
            continue
        if ANSWER_MARKER_PATTERN.match(compact) or ANALYSIS_MARKER_PATTERN.match(compact):
            continue
        if ANSWER_ONLY_LINE_PATTERN.match(compact):
            continue
        meaningful_lines.append(compact)
    return "\n".join(meaningful_lines).strip()


def split_question_fields(lines):
    stem_lines = []
    answer_lines = []
    analysis_lines = []
    knowledge_point = ""
    section = "stem"

    for raw_line in lines:
        line = (raw_line or "").strip()
        if not line:
            continue

        answer_only_match = ANSWER_ONLY_LINE_PATTERN.match(line)
        if answer_only_match:
            section = "answer"
            append_unique(answer_lines, answer_only_match.group(2))
            continue

        answer_match = ANSWER_MARKER_PATTERN.match(line)
        analysis_match = ANALYSIS_MARKER_PATTERN.match(line)
        knowledge_match = KNOWLEDGE_MARKER_PATTERN.match(line)

        if answer_match:
            section = "answer"
            value = answer_match.group(1).strip()
            if value:
                append_unique(answer_lines, value)
            continue
        if analysis_match:
            section = "analysis"
            value = analysis_match.group(1).strip()
            if value:
                append_unique(analysis_lines, value)
                inferred_answer = extract_choice_answer(value)
                if inferred_answer:
                    append_unique(answer_lines, inferred_answer)
            continue
        if knowledge_match:
            knowledge_point = knowledge_match.group(1).strip()
            continue

        if ANSWER_HINT_LINE_PATTERN.match(line):
            append_unique(answer_lines, extract_choice_answer(line))
            section = "answer"
            continue

        inline_parts = split_inline_segments(line)
        if inline_parts["stem"] != line or inline_parts["answer"] or inline_parts["analysis"]:
            if inline_parts["stem"]:
                stem_lines.append(inline_parts["stem"])
            if inline_parts["answer"]:
                append_unique(answer_lines, inline_parts["answer"])
            if inline_parts["analysis"]:
                append_unique(analysis_lines, inline_parts["analysis"])
                inferred_answer = extract_choice_answer(inline_parts["analysis"])
                if inferred_answer:
                    append_unique(answer_lines, inferred_answer)
            if inline_parts["answer"] or inline_parts["analysis"]:
                section = "analysis" if inline_parts["analysis"] else "answer"
            continue

        inferred_answer = extract_choice_answer(line)
        if section == "answer":
            append_unique(answer_lines, line)
        elif section == "analysis":
            append_unique(analysis_lines, line)
            if inferred_answer:
                append_unique(answer_lines, inferred_answer)
        else:
            stem_lines.append(line)

    stem = normalize_extracted_stem(stem_lines, lines)
    answer = "\n".join(answer_lines).strip()
    analysis = "\n".join(analysis_lines).strip()
    return {
        "stem": stem,
        "answer": answer,
        "analysis": analysis,
        "knowledge_point": knowledge_point,
    }


def structure_question_block(block, file_id, subject="", grade="", chapter="", section="", difficulty="", source_page="", block_id=None):
    lines = block.get("lines") or [line for line in str(block.get("raw_content", "")).splitlines() if line.strip()]
    fields = split_question_fields(lines)
    stem = fields["stem"]
    if not stem and not fields["answer"] and not fields["analysis"]:
        stem = (block.get("raw_content") or block.get("content") or "").strip()
    normalized_for_hash = re.sub(r"\s+", "", stem + "\n" + fields["answer"])
    dedup_hash = hashlib.sha256(normalized_for_hash.encode("utf-8")).hexdigest()
    return {
        "file_id": file_id,
        "block_id": block_id,
        "subject": subject or block.get("subject", "") or "",
        "grade": grade or block.get("grade", "") or "",
        "chapter": chapter or "",
        "section": section or "",
        "knowledge_point": fields["knowledge_point"] or "",
        "question_type": classify_question_type(lines),
        "stem": stem,
        "answer": fields["answer"] or "",
        "analysis": fields["analysis"] or "",
        "difficulty": difficulty or "",
        "source_page": source_page or "",
        "source_ref": block.get("source_ref", "") or block.get("source_ref_start", ""),
        "dedup_hash": dedup_hash,
    }


def question_to_record(block, file_id, subject="", grade="", chapter="", section="", difficulty="", source_page=""):
    return structure_question_block(
        block,
        file_id=file_id,
        subject=subject,
        grade=grade,
        chapter=chapter,
        section=section,
        difficulty=difficulty,
        source_page=source_page,
        block_id=block.get("id"),
    )


def should_keep_question_record(record):
    stem = (record.get("stem") or "").strip()
    answer = (record.get("answer") or "").strip()
    analysis = (record.get("analysis") or "").strip()

    if not stem:
        return False

    if NUMBER_ONLY_STEM_PATTERN.match(stem):
        return False

    if NUMBER_FRAGMENT_WORD_PATTERN.match(stem):
        return False

    teaching_hits = [keyword for keyword in TEACHING_PLAN_KEYWORDS if keyword in stem]
    if teaching_hits:
        has_choice_options = any(token in stem for token in ("A.", "B.", "C.", "D.", "A、", "B、", "C、", "D、"))
        has_question_signal = any(token in stem for token in QUESTION_SIGNAL_KEYWORDS) or has_choice_options
        if len(teaching_hits) >= 2 and not has_question_signal:
            return False

    # 这类残片已经不再保留为题目，即使拆出了 answer/analysis，也不单独入库。
    if not stem and (answer or analysis):
        return False

    return True
