"""Backend Question Bank loader and helper for LeetApptitude."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent

TOPIC_NAMES: list[str] = [
    "Number System",
    "H.C.F. and L.C.M.",
    "Decimal Fractions",
    "Simplification",
    "Square Roots and Cube Roots",
    "Average",
    "Problems on Numbers",
    "Problems on Ages",
    "Surds and Indices",
    "Logarithms",
    "Percentage",
    "Profit and Loss",
    "Ratio and Proportion",
    "Partnership",
    "Chain Rule",
    "Pipes and Cisterns",
    "Time and Work",
    "Time and Distance",
    "Boats and Streams",
    "Problems on Trains",
    "Alligation or Mixture",
    "Simple Interest",
    "Compound Interest",
    "Area",
    "Volume and Surface Area",
    "Races and Games of Skill",
    "Calendar",
    "Clocks",
    "Stocks and Shares",
    "Permutations and Combinations",
    "Probability",
    "True Discount",
    "Banker’s Discount",
    "Heights and Distances",
    "Odd Man Out and Series",
    "Tabulation",
    "Bar Graphs",
    "Pie Chart",
    "Line Graphs",
]

TOPIC_PREREQUISITES: dict[int, list[int]] = {
    11: [10],       # Profit and Loss -> Percentage
    21: [10],       # Simple Interest -> Percentage
    22: [10, 21],   # Compound Interest -> Percentage, Simple Interest
    13: [12],       # Partnership -> Ratio and Proportion
    16: [12, 14],   # Time and Work -> Ratio, Chain Rule
    15: [16],       # Pipes and Cisterns -> Time and Work
    18: [17],       # Boats and Streams -> Time and Distance
    19: [17],       # Problems on Trains -> Time and Distance
    20: [5, 12],    # Alligation or Mixture -> Average, Ratio
    30: [29],       # Probability -> Permutations and Combinations
    31: [21],       # True Discount -> Simple Interest
    32: [21, 31],   # Banker's Discount -> Simple Interest, True Discount
}


def difficulty_tier(score: float) -> str:
    if score < 0.35:
        return "easy"
    if score < 0.68:
        return "medium"
    return "hard"


@lru_cache(maxsize=1)
def _load_bank_assets() -> dict[str, Any]:
    bank_text = (ROOT / "src" / "bank.js").read_text(encoding="utf-8")
    book_m = re.search(r"const BOOK=(\[.*?\]);\r?\n", bank_text)
    form_m = re.search(r"const FORM=(\[.*?\]);\r?\n", bank_text)
    vid_m = re.search(r"const VIDEOS=(\[.*?\]);\r?\n", bank_text)
    charts_m = re.search(r"const CHARTS=(\{.*?\});\r?\n", bank_text)

    book = json.loads(book_m.group(1)) if book_m else []
    formulas = json.loads(form_m.group(1)) if form_m else []
    videos = json.loads(vid_m.group(1)) if vid_m else []
    charts = json.loads(charts_m.group(1)) if charts_m else {}
    keys = json.loads((ROOT / "keys.json").read_text(encoding="utf-8"))
    choices = json.loads((ROOT / "choices.json").read_text(encoding="utf-8"))

    questions: dict[str, dict[str, Any]] = {}
    by_topic: dict[int, list[str]] = {c: [] for c in range(len(book))}
    by_topic_diff: dict[tuple[int, str], list[str]] = {}

    for c, chapter in enumerate(book):
        for s_idx, qset in enumerate(chapter.get("sets", [])):
            for q_row in qset.get("questions", []):
                q_num = q_row[0]
                ans_key = q_row[2] if len(q_row) >= 4 else None
                diff_val = q_row[3] if len(q_row) >= 5 else 0.5
                detail = q_row[-1] if isinstance(q_row[-1], dict) else {}
                qid = f"{c}-{s_idx}-{q_num}"
                diff_f = float(diff_val) if diff_val is not None else 0.5
                tier = difficulty_tier(diff_f)
                hold = bool(detail.get("hold"))
                conflict = bool(detail.get("sourceConflict"))
                eligible = (qid in keys) and not hold and not conflict and not (keys[qid][1] if qid in keys else False)
                item = {
                    "id": qid,
                    "topic_id": c,
                    "topic_name": TOPIC_NAMES[c] if c < len(TOPIC_NAMES) else f"Topic {c}",
                    "set_index": s_idx,
                    "set_title": qset.get("title", "Exercise"),
                    "q_num": q_num,
                    "text": detail.get("text", ""),
                    "options": detail.get("options", {}),
                    "correct_answer": keys[qid][0] if qid in keys else ans_key,
                    "solution": detail.get("solution", ""),
                    "difficulty_score": diff_f,
                    "difficulty": tier,
                    "context": detail.get("context"),
                    "chart_svg": charts.get(detail["context"]) if detail.get("context") else None,
                    "hold": hold,
                    "source_conflict": conflict,
                    "eligible": eligible,
                    "revision_no": 1,
                }
                questions[qid] = item
                if eligible:
                    by_topic.setdefault(c, []).append(qid)
                    by_topic_diff.setdefault((c, tier), []).append(qid)

    return {
        "questions": questions,
        "by_topic": by_topic,
        "by_topic_diff": by_topic_diff,
        "formulas": formulas,
        "videos": videos,
        "charts": charts,
        "keys": keys,
        "choices": choices,
    }


@lru_cache(maxsize=64)
def _load_chapter_solutions(chapter: int) -> dict[str, Any]:
    path = ROOT / "data" / f"{chapter}.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def get_topic_info(topic_id: int) -> dict[str, Any]:
    assets = _load_bank_assets()
    name = TOPIC_NAMES[topic_id] if 0 <= topic_id < len(TOPIC_NAMES) else f"Topic {topic_id}"
    formulas = assets["formulas"][topic_id] if 0 <= topic_id < len(assets["formulas"]) else []
    video = assets["videos"][topic_id] if 0 <= topic_id < len(assets["videos"]) else None
    eligible_ids = assets["by_topic"].get(topic_id, [])
    return {
        "id": topic_id,
        "name": name,
        "formulas": formulas,
        "video": {"title": video[0], "youtube_id": video[1]} if video else None,
        "eligible_count": len(eligible_ids),
        "prerequisites": TOPIC_PREREQUISITES.get(topic_id, []),
    }


def _use_db_source(db: sqlite3.Connection | None) -> bool:
    """Use canonical DB tables when populated unless LEET_BANK_SOURCE=legacy is set for rollback."""
    if os.getenv("LEET_BANK_SOURCE", "db").strip().lower() == "legacy":
        return False
    if db is None:
        return False
    try:
        row = db.execute("SELECT 1 FROM questions WHERE is_custom=0 LIMIT 1").fetchone()
        return row is not None
    except sqlite3.OperationalError:
        return False


def get_question(qid: str, db: sqlite3.Connection | None = None, include_answer: bool = True) -> dict[str, Any] | None:
    override = None
    if db is not None:
        override = db.execute(
            """SELECT topic_id, text, options_json, correct_answer, solution, formula, difficulty, revision_no, active
               FROM question_overrides WHERE question_id=?""",
            (qid,),
        ).fetchone()

    if override:
        topic_id, text, options_json, correct_ans, sol, formula, diff_f, rev_no, active = override
        if not active:
            return None
        base_ctx = None
        base_svg = None
        if _use_db_source(db):
            brow = db.execute("SELECT chart_key, chart_svg FROM questions WHERE id=?", (qid,)).fetchone()
            if brow:
                base_ctx, base_svg = brow
        else:
            base = _load_bank_assets()["questions"].get(qid)
            if base:
                base_ctx, base_svg = base.get("context"), base.get("chart_svg")
        item = {
            "id": qid,
            "topic_id": topic_id,
            "topic_name": TOPIC_NAMES[topic_id] if 0 <= topic_id < len(TOPIC_NAMES) else f"Topic {topic_id}",
            "text": text,
            "options": json.loads(options_json),
            "correct_answer": correct_ans,
            "solution": sol,
            "formula": formula,
            "difficulty_score": float(diff_f),
            "difficulty": difficulty_tier(float(diff_f)),
            "context": base_ctx,
            "chart_svg": base_svg,
            "eligible": True,
            "revision_no": rev_no,
        }
    elif _use_db_source(db):
        row = db.execute(
            """SELECT id, topic_id, set_index, q_num, set_title, text, options_json,
                      correct_answer, solution_text, book_solution_json, book_page,
                      formula, difficulty_score, difficulty_tier, chart_key, chart_svg,
                      is_practice, hold, source_conflict, eligible, revision_no, active
               FROM questions WHERE id=?""",
            (qid,),
        ).fetchone()
        if not row or not row[21]:
            return None
        book_sol = json.loads(row[9] or "[]")
        item = {
            "id": row[0],
            "topic_id": row[1],
            "topic_name": TOPIC_NAMES[row[1]] if 0 <= row[1] < len(TOPIC_NAMES) else f"Topic {row[1]}",
            "set_index": row[2],
            "set_title": row[4],
            "q_num": row[3],
            "text": row[5],
            "options": json.loads(row[6] or "{}"),
            "correct_answer": row[7],
            "solution": row[8],
            "formula": row[11],
            "difficulty_score": float(row[12]),
            "difficulty": row[13],
            "context": row[14],
            "chart_svg": row[15],
            "is_practice": bool(row[16]),
            "hold": bool(row[17]),
            "source_conflict": bool(row[18]),
            "eligible": bool(row[19]),
            "revision_no": row[20],
        }
        if book_sol and not item["source_conflict"]:
            item["book_solution"] = book_sol
            item["book_page"] = row[10]
    else:
        assets = _load_bank_assets()
        base = assets["questions"].get(qid)
        if not base:
            return None
        item = dict(base)
        sol_map = _load_chapter_solutions(base["topic_id"])
        rec = sol_map.get(f"{base['set_index']}-{base['q_num']}")
        if rec and not base.get("source_conflict") and rec[1]:
            item["book_solution"] = rec[1]
            item["book_page"] = rec[0]
        formulas = assets["formulas"][base["topic_id"]] if base["topic_id"] < len(assets["formulas"]) else []
        item["formula"] = formulas[0] if formulas else ""

    if not include_answer:
        item.pop("correct_answer", None)
        item.pop("solution", None)
        item.pop("book_solution", None)
        item.pop("book_page", None)
    return item


def get_correct_answer(qid: str, db: sqlite3.Connection | None = None) -> str | None:
    if db is not None:
        row = db.execute(
            "SELECT correct_answer, active FROM question_overrides WHERE question_id=?",
            (qid,),
        ).fetchone()
        if row:
            return row[0] if row[1] else None
    if _use_db_source(db):
        row = db.execute("SELECT correct_answer, active FROM questions WHERE id=?", (qid,)).fetchone()
        if row and row[1]:
            return row[0]
        return None
    assets = _load_bank_assets()
    k = assets["keys"].get(qid)
    return k[0] if k else None


def list_eligible_questions(
    topics: list[int] | None = None,
    difficulty: str | None = None,
    db: sqlite3.Connection | None = None,
) -> list[str]:
    target_topics = topics if topics else list(range(len(TOPIC_NAMES)))
    result: list[str] = []
    if _use_db_source(db):
        placeholders = ",".join("?" for _ in target_topics)
        params: list[Any] = list(target_topics)
        sql = f"SELECT id FROM questions WHERE is_custom=0 AND active=1 AND eligible=1 AND topic_id IN ({placeholders})"
        if difficulty in ("easy", "medium", "hard"):
            sql += " AND difficulty_tier=?"
            params.append(difficulty)
        sql += " ORDER BY topic_id, set_index, q_num"
        result.extend(r[0] for r in db.execute(sql, tuple(params)).fetchall())
    else:
        assets = _load_bank_assets()
        for c in target_topics:
            if difficulty in ("easy", "medium", "hard"):
                result.extend(assets["by_topic_diff"].get((c, difficulty), []))
            else:
                result.extend(assets["by_topic"].get(c, []))
    if db is not None:
        custom_rows = db.execute(
            "SELECT question_id, topic_id, difficulty FROM question_overrides WHERE is_custom=1 AND active=1"
        ).fetchall()
        for qid, tid, diff_f in custom_rows:
            if tid in target_topics:
                if difficulty in ("easy", "medium", "hard") and difficulty_tier(float(diff_f)) != difficulty:
                    continue
                result.append(qid)
    return result


def list_topics_summary(db: sqlite3.Connection) -> list[dict[str, Any]]:
    totals = total_eligible_by_topic(db)
    if _use_db_source(db):
        rows = db.execute(
            "SELECT id, slug, name, formulas_json, video_title, video_youtube_id, prerequisites_json, enabled FROM topics ORDER BY id"
        ).fetchall()
        return [
            {
                "id": r[0],
                "slug": r[1],
                "name": r[2],
                "formulas": json.loads(r[3] or "[]"),
                "video": {"title": r[4], "youtube_id": r[5]} if r[5] else None,
                "prerequisites": json.loads(r[6] or "[]"),
                "enabled": bool(r[7]),
                "eligible_count": totals[r[0]] if r[0] < len(totals) else 0,
            }
            for r in rows
        ]
    return [get_topic_info(i) for i in range(len(TOPIC_NAMES))]


def list_topic_questions_meta(db: sqlite3.Connection, topic_id: int, limit: int = 200, offset: int = 0) -> dict[str, Any]:
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    if _use_db_source(db):
        total = db.execute(
            "SELECT COUNT(*) FROM questions WHERE topic_id=? AND active=1 AND has_text=1",
            (topic_id,),
        ).fetchone()[0]
        rows = db.execute(
            """SELECT id, set_index, q_num, set_title, difficulty_tier, difficulty_score,
                      is_practice, hold, source_conflict, eligible
               FROM questions
               WHERE topic_id=? AND active=1 AND has_text=1
               ORDER BY set_index ASC, q_num ASC
               LIMIT ? OFFSET ?""",
            (topic_id, limit, offset),
        ).fetchall()
        items = [
            {
                "id": r[0],
                "set_index": r[1],
                "q_num": r[2],
                "set_title": r[3],
                "difficulty": r[4],
                "difficulty_score": float(r[5]),
                "is_practice": bool(r[6]),
                "hold": bool(r[7]),
                "source_conflict": bool(r[8]),
                "eligible": bool(r[9]),
            }
            for r in rows
        ]
        return {"topic_id": topic_id, "total": total, "offset": offset, "limit": limit, "items": items}
    assets = _load_bank_assets()
    all_q = [q for q in assets["questions"].values() if q["topic_id"] == topic_id and q["text"]]
    all_q.sort(key=lambda x: (x["set_index"], x["q_num"]))
    sliced = all_q[offset:offset + limit]
    return {
        "topic_id": topic_id,
        "total": len(all_q),
        "offset": offset,
        "limit": limit,
        "items": [
            {
                "id": q["id"],
                "set_index": q["set_index"],
                "q_num": q["q_num"],
                "set_title": q["set_title"],
                "difficulty": q["difficulty"],
                "difficulty_score": q["difficulty_score"],
                "is_practice": False,
                "hold": q["hold"],
                "source_conflict": q["source_conflict"],
                "eligible": q["eligible"],
            }
            for q in sliced
        ],
    }


def total_eligible_by_topic(db: sqlite3.Connection | None = None) -> list[int]:
    if _use_db_source(db):
        counts = [0] * len(TOPIC_NAMES)
        for tid, cnt in db.execute(
            "SELECT topic_id, COUNT(*) FROM questions WHERE is_custom=0 AND active=1 AND eligible=1 GROUP BY topic_id"
        ).fetchall():
            if 0 <= tid < len(counts):
                counts[tid] = cnt
        return counts
    assets = _load_bank_assets()
    return [len(assets["by_topic"].get(c, [])) for c in range(len(TOPIC_NAMES))]
