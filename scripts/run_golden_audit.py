import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.golden_audit import DEFAULT_DB_PATH, MANIFEST_PATH, audit_database


def main():
    db_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_DB_PATH
    report = audit_database(db_path=db_path, manifest_path=MANIFEST_PATH)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    issue_count = 0
    for sample in report["samples"]:
        issue_count += len(sample["block_bad_examples"])
        issue_count += len(sample["question_bad_examples"])
        issue_count += len(sample["missing_question_blocks"])
    raise SystemExit(1 if issue_count else 0)


if __name__ == "__main__":
    main()
