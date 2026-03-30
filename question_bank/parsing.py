import hashlib
import re


QUESTION_START_PATTERN = re.compile(r"^\s*(?:\d+[\.、\s\)]|\(\d+\)|（\d+）)")
SPECIAL_PREFIX_PATTERN = re.compile(r"^[|•·▪◆◇○●※]+")
NUMBER_PREFIX_PATTERN = re.compile(r"^(\s*(?:\d+[\.、\s\)]|\(\d+\)|（\d+）))")
ANSWER_MARKER_PATTERN = re.compile(r"^\s*(?:答案|参考答案)[:：]?\s*(.*)$")
ANALYSIS_MARKER_PATTERN = re.compile(r"^\s*(?:解析|答案解析|思路点拨)[:：]?\s*(.*)$")
KNOWLEDGE_MARKER_PATTERN = re.compile(r"^\s*(?:知识点|考点)[:：]?\s*(.*)$")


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
        if is_question_start(records[index]["normalized"]):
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
    }


def extract_all_question_blocks(content_text):
    records = build_line_records(content_text)
    blocks = []
    for index, record in enumerate(records):
        if not is_question_start(record["normalized"]):
            continue
        block = capture_atomic_block(records, index)
        if block:
            blocks.append(block)
    return blocks


def strip_number_prefix(line):
    match = NUMBER_PREFIX_PATTERN.match(line or "")
    if not match:
        return (line or "").strip()
    return line[len(match.group(1)) :].lstrip()


def classify_question_type(lines):
    text = "\n".join(lines)
    compact = text.replace(" ", "")
    if re.search(r"(^|\n)\s*[A-DＡ-Ｄ][\.\)、:：]", text):
        return "objective"
    if "____" in text or "___" in text or "填空" in compact:
        return "fill_blank"
    if any(keyword in compact for keyword in ("解答", "计算", "证明", "说明理由", "作图", "求值", "求证")):
        return "subjective"
    return "unknown"


def split_question_fields(lines):
    stem_lines = []
    answer_lines = []
    analysis_lines = []
    knowledge_point = ""
    section = "stem"

    for line in lines:
        answer_match = ANSWER_MARKER_PATTERN.match(line)
        analysis_match = ANALYSIS_MARKER_PATTERN.match(line)
        knowledge_match = KNOWLEDGE_MARKER_PATTERN.match(line)

        if answer_match:
            section = "answer"
            value = answer_match.group(1).strip()
            if value:
                answer_lines.append(value)
            continue
        if analysis_match:
            section = "analysis"
            value = analysis_match.group(1).strip()
            if value:
                analysis_lines.append(value)
            continue
        if knowledge_match:
            knowledge_point = knowledge_match.group(1).strip()
            continue

        if section == "answer":
            answer_lines.append(line)
        elif section == "analysis":
            analysis_lines.append(line)
        else:
            stem_lines.append(line)

    return {
        "stem": "\n".join(stem_lines).strip(),
        "answer": "\n".join(answer_lines).strip(),
        "analysis": "\n".join(analysis_lines).strip(),
        "knowledge_point": knowledge_point,
    }


def question_to_record(block, file_id, subject="", grade="", chapter="", section="", difficulty="", source_page=""):
    fields = split_question_fields(block["lines"])
    stem = fields["stem"] or block["content"]
    normalized_for_hash = re.sub(r"\s+", "", stem + "\n" + fields["answer"])
    dedup_hash = hashlib.sha256(normalized_for_hash.encode("utf-8")).hexdigest()
    return {
        "file_id": file_id,
        "subject": subject or "",
        "grade": grade or "",
        "chapter": chapter or "",
        "section": section or "",
        "knowledge_point": fields["knowledge_point"] or "",
        "question_type": classify_question_type(block["lines"]),
        "stem": stem,
        "answer": fields["answer"] or "",
        "analysis": fields["analysis"] or "",
        "difficulty": difficulty or "",
        "source_page": source_page or "",
        "source_ref": block.get("source_ref", ""),
        "dedup_hash": dedup_hash,
    }
