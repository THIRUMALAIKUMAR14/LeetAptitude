"""Automated parity verifier for the canonical question bank (Phase 2 Step 2.2)."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def verify_db(db: sqlite3.Connection, root: Path = ROOT) -> dict:
    errors: list[str] = []

    topics_cnt = db.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
    if topics_cnt != 39:
        errors.append(f"Expected 39 topics, found {topics_cnt}")

    total_q = db.execute("SELECT COUNT(*) FROM questions WHERE is_custom=0").fetchone()[0]
    eligible_q = db.execute("SELECT COUNT(*) FROM questions WHERE is_custom=0 AND eligible=1").fetchone()[0]
    conflict_ids = [
        r[0] for r in db.execute("SELECT id FROM questions WHERE is_custom=0 AND source_conflict=1 ORDER BY id").fetchall()
    ]
    empty_ids = [
        r[0] for r in db.execute("SELECT id FROM questions WHERE is_custom=0 AND has_text=0 ORDER BY id").fetchall()
    ]
    practice_inelig = db.execute(
        "SELECT COUNT(*) FROM questions WHERE is_custom=0 AND eligible=0 AND source_conflict=0 AND has_text=1"
    ).fetchone()[0]

    if total_q != 5532:
        errors.append(f"Expected 5532 base questions, found {total_q}")
    if eligible_q != 2203:
        errors.append(f"Expected 2203 eligible questions, found {eligible_q}")
    if practice_inelig != 3310:
        errors.append(f"Expected 3310 practice/ineligible questions, found {practice_inelig}")
    if conflict_ids != ["10-0-372", "23-0-206", "36-0-30"]:
        errors.append(f"Unexpected source_conflict IDs: {conflict_ids}")
    if len(empty_ids) != 16:
        errors.append(f"Expected 16 empty-text stub rows, found {len(empty_ids)}")
    if eligible_q + practice_inelig + len(conflict_ids) + len(empty_ids) != total_q:
        errors.append("Parity equation failed: buckets do not sum to total_q")

    # Verify exact match with keys.json (zero mismatches, zero invented answers)
    keys = json.loads((root / "keys.json").read_text(encoding="utf-8"))
    db_keys = dict(db.execute("SELECT id, correct_answer FROM questions WHERE is_custom=0").fetchall())
    key_mismatches = 0
    for qid, val in keys.items():
        if qid not in db_keys or db_keys[qid] != val[0]:
            key_mismatches += 1
    if key_mismatches:
        errors.append(f"Found {key_mismatches} key mismatches against keys.json")

    unmatched_with_answer = [
        qid for qid, ans in db_keys.items() if qid not in keys and ans is not None
    ]
    if unmatched_with_answer:
        errors.append(f"Unmatched questions must have NULL correct_answer: {unmatched_with_answer}")

    # Verify every chart SVG referenced by questions is preserved verbatim
    bank_text = (root / "src" / "bank.js").read_text(encoding="utf-8")
    charts_m = re.search(r"const CHARTS=(\{.*?\});\r?\n", bank_text)
    charts = json.loads(charts_m.group(1)) if charts_m else {}
    db_charts = dict(
        db.execute("SELECT DISTINCT chart_key, chart_svg FROM questions WHERE chart_key IS NOT NULL").fetchall()
    )
    unreferenced_charts = sorted(k for k in charts if k not in db_charts)
    bad_charts = [k for k, v in db_charts.items() if charts.get(k) != v]
    if bad_charts:
        errors.append(f"Chart SVG mismatch: altered={len(bad_charts)}")

    # Verify integrity & FK cleanliness
    chk = db.execute("PRAGMA integrity_check").fetchone()[0]
    fk_v = db.execute("PRAGMA foreign_key_check").fetchall()
    if chk != "ok":
        errors.append(f"integrity_check failed: {chk}")
    if fk_v:
        errors.append(f"foreign_key_check found {len(fk_v)} violations")

    # Verify no broken references from existing student tables
    ref_tables = [
        ("mastery", "q"),
        ("learn_solves", "q"),
        ("fire_solves", "q"),
        ("question_attempts", "question_id"),
        ("bookmarks", "question_id"),
        ("mistake_notebook", "question_id"),
        ("battle_questions", "question_id"),
    ]
    broken_refs = {}
    for tbl, col in ref_tables:
        cnt = db.execute(
            f"SELECT COUNT(*) FROM {tbl} WHERE {col} NOT IN (SELECT id FROM questions) "
            f"AND {col} NOT IN (SELECT question_id FROM question_overrides)"
        ).fetchone()[0]
        if cnt:
            broken_refs[tbl] = cnt
    if broken_refs:
        errors.append(f"Broken references in student tables: {broken_refs}")

    return {
        "ok": len(errors) == 0,
        "topics": topics_cnt,
        "total_questions": total_q,
        "eligible": eligible_q,
        "practice_ineligible": practice_inelig,
        "source_conflict": len(conflict_ids),
        "empty_stubs": len(empty_ids),
        "keys_matched": len(keys) - key_mismatches,
        "charts_verified": len(db_charts),
        "charts_unreferenced_in_book": len(unreferenced_charts),
        "integrity_check": chk,
        "fk_violations": len(fk_v),
        "errors": errors,
    }


def main() -> None:
    db_file = os.environ.get("LEET_DB", str(ROOT / "accounts.sqlite3"))
    with closing(sqlite3.connect(db_file, timeout=10)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        report = verify_db(db, ROOT)
    print(json.dumps(report, indent=2))
    if not report["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
