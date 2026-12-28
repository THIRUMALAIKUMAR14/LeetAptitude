"""Idempotent, verbatim importer for the LeetApptitude question bank (Phase 2 Step 2.2).

Reads src/bank.js, keys.json, choices.json, and data/0.json..38.json without modifying
or deleting any source file, question_overrides, question_revisions, or student data.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from migrations import run_migrations  # noqa: E402
from question_bank import TOPIC_NAMES, TOPIC_PREREQUISITES, difficulty_tier  # noqa: E402


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "topic"


def _sha256_payload(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def import_into_db(db: sqlite3.Connection, root: Path = ROOT) -> dict[str, int]:
    run_migrations(db)
    now = int(time.time())

    bank_text = (root / "src" / "bank.js").read_text(encoding="utf-8")
    book_m = re.search(r"const BOOK=(\[.*?\]);\r?\n", bank_text)
    form_m = re.search(r"const FORM=(\[.*?\]);\r?\n", bank_text)
    vid_m = re.search(r"const VIDEOS=(\[.*?\]);\r?\n", bank_text)
    charts_m = re.search(r"const CHARTS=(\{.*?\});\r?\n", bank_text)

    if not book_m:
        raise RuntimeError("Could not locate BOOK definition in src/bank.js")

    book = json.loads(book_m.group(1))
    formulas = json.loads(form_m.group(1)) if form_m else []
    videos = json.loads(vid_m.group(1)) if vid_m else []
    charts = json.loads(charts_m.group(1)) if charts_m else {}
    keys = json.loads((root / "keys.json").read_text(encoding="utf-8"))

    # 1. Upsert all 39 canonical topics
    seen_slugs: set[str] = set()
    for tid in range(len(TOPIC_NAMES)):
        name = TOPIC_NAMES[tid]
        base_slug = _slugify(name)
        slug = base_slug if base_slug not in seen_slugs else f"{base_slug}-{tid}"
        seen_slugs.add(slug)
        t_formulas = formulas[tid] if tid < len(formulas) else []
        t_video = videos[tid] if tid < len(videos) else ["", ""]
        prereqs = TOPIC_PREREQUISITES.get(tid, [])
        db.execute(
            """INSERT INTO topics(
                   id, slug, name, description, formulas_json,
                   video_title, video_youtube_id, prerequisites_json, enabled, updated_at
               ) VALUES(?, ?, ?, '', ?, ?, ?, ?, 1, ?)
               ON CONFLICT(id) DO UPDATE SET
                   slug=excluded.slug,
                   name=excluded.name,
                   formulas_json=excluded.formulas_json,
                   video_title=excluded.video_title,
                   video_youtube_id=excluded.video_youtube_id,
                   prerequisites_json=excluded.prerequisites_json,
                   updated_at=excluded.updated_at""",
            (
                tid,
                slug,
                name,
                json.dumps(t_formulas, ensure_ascii=False),
                t_video[0] if len(t_video) > 0 else "",
                t_video[1] if len(t_video) > 1 else "",
                json.dumps(prereqs),
                now,
            ),
        )

    # 2. Load chapter worked solutions once per chapter
    chapter_solutions: dict[int, dict[str, Any]] = {}
    for c in range(len(book)):
        p = root / "data" / f"{c}.json"
        chapter_solutions[c] = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}

    stats = {
        "topics": len(TOPIC_NAMES),
        "total_questions": 0,
        "eligible": 0,
        "practice_ineligible": 0,
        "source_conflict": 0,
        "empty_stub": 0,
    }

    # 3. Upsert all 5,532 base questions (never touch question_overrides or question_revisions)
    for c, chapter in enumerate(book):
        # Match exact frontend is_practice rule (campus.jsx:644-646) over non-empty text rows
        non_empty_ids: list[str] = []
        for s_idx, qset in enumerate(chapter.get("sets", [])):
            for q_row in qset.get("questions", []):
                detail = q_row[-1] if isinstance(q_row[-1], dict) else {}
                if detail.get("text"):
                    non_empty_ids.append(f"{c}-{s_idx}-{q_row[0]}")
        k = round(len(non_empty_ids) * 0.6)
        practice_set = {
            qid
            for idx, qid in enumerate(non_empty_ids)
            if round((idx + 1) * k / len(non_empty_ids)) > round(idx * k / len(non_empty_ids))
        } if non_empty_ids else set()

        t_formulas = formulas[c] if c < len(formulas) else []
        default_formula = t_formulas[0] if t_formulas else ""
        sol_map = chapter_solutions.get(c, {})

        for s_idx, qset in enumerate(chapter.get("sets", [])):
            set_title = qset.get("title", "Exercise")
            for q_row in qset.get("questions", []):
                q_num = q_row[0]
                diff_val = q_row[3] if len(q_row) >= 5 else 0.5
                detail = q_row[-1] if isinstance(q_row[-1], dict) else {}
                qid = f"{c}-{s_idx}-{q_num}"
                text = detail.get("text", "")
                has_text = 1 if text else 0
                options = detail.get("options", {})
                sol_text = detail.get("solution", "")
                chart_key = detail.get("context")
                chart_svg = charts.get(chart_key) if chart_key else None
                hold = 1 if detail.get("hold") else 0
                conflict = 1 if detail.get("sourceConflict") else 0
                diff_f = float(diff_val) if diff_val is not None else 0.5
                tier = difficulty_tier(diff_f)
                is_practice = 1 if qid in practice_set else 0

                # Answer key policy: NEVER invent answers for unmatched questions.
                if qid in keys:
                    correct_ans = keys[qid][0]
                    flag_ineligible = bool(keys[qid][1])
                    eligible = 1 if (not hold and not conflict and not flag_ineligible) else 0
                    active = 1
                else:
                    correct_ans = None
                    eligible = 0
                    active = 1 if has_text else 0

                rec = sol_map.get(f"{s_idx}-{q_num}")
                if rec and not conflict and len(rec) >= 2 and rec[1]:
                    book_page = str(rec[0]) if rec[0] is not None else None
                    book_solution = rec[1]
                else:
                    book_page = None
                    book_solution = []

                content_hash = _sha256_payload({
                    "id": qid,
                    "topic_id": c,
                    "text": text,
                    "options": options,
                    "correct_answer": correct_ans,
                    "solution_text": sol_text,
                    "book_solution": book_solution,
                    "chart_key": chart_key,
                    "hold": hold,
                    "source_conflict": conflict,
                    "eligible": eligible,
                })

                db.execute(
                    """INSERT INTO questions(
                           id, topic_id, set_index, q_num, set_title, text, has_text,
                           options_json, correct_answer, solution_text, book_solution_json, book_page,
                           formula, difficulty_score, difficulty_tier, chart_key, chart_svg,
                           is_practice, hold, source_conflict, eligible, is_custom, active,
                           revision_no, content_sha256, updated_at
                       ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 1, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET
                           topic_id=excluded.topic_id,
                           set_index=excluded.set_index,
                           q_num=excluded.q_num,
                           set_title=excluded.set_title,
                           text=excluded.text,
                           has_text=excluded.has_text,
                           options_json=excluded.options_json,
                           correct_answer=excluded.correct_answer,
                           solution_text=excluded.solution_text,
                           book_solution_json=excluded.book_solution_json,
                           book_page=excluded.book_page,
                           formula=excluded.formula,
                           difficulty_score=excluded.difficulty_score,
                           difficulty_tier=excluded.difficulty_tier,
                           chart_key=excluded.chart_key,
                           chart_svg=excluded.chart_svg,
                           is_practice=excluded.is_practice,
                           hold=excluded.hold,
                           source_conflict=excluded.source_conflict,
                           eligible=excluded.eligible,
                           active=excluded.active,
                           content_sha256=excluded.content_sha256,
                           updated_at=excluded.updated_at
                       WHERE questions.is_custom = 0""",
                    (
                        qid,
                        c,
                        s_idx,
                        q_num,
                        set_title,
                        text,
                        has_text,
                        json.dumps(options, ensure_ascii=False),
                        correct_ans,
                        sol_text,
                        json.dumps(book_solution, ensure_ascii=False),
                        book_page,
                        default_formula,
                        diff_f,
                        tier,
                        chart_key,
                        chart_svg,
                        is_practice,
                        hold,
                        conflict,
                        eligible,
                        active,
                        content_hash,
                        now,
                    ),
                )

                stats["total_questions"] += 1
                if eligible:
                    stats["eligible"] += 1
                elif conflict:
                    stats["source_conflict"] += 1
                elif not has_text:
                    stats["empty_stub"] += 1
                else:
                    stats["practice_ineligible"] += 1

    db.commit()
    return stats


def main() -> None:
    import os

    db_file = os.environ.get("LEET_DB", str(ROOT / "accounts.sqlite3"))
    with closing(sqlite3.connect(db_file, timeout=10)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        stats = import_into_db(db, ROOT)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
