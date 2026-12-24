"""Backend Question Bank loader and helper for LeetApptitude."""

from __future__ import annotations

import json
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


def get_question(qid: str, db: sqlite3.Connection | None = None, include_answer: bool = True) -> dict[str, Any] | None:
    assets = _load_bank_assets()
    base = assets["questions"].get(qid)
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
            "context": base.get("context") if base else None,
            "chart_svg": base.get("chart_svg") if base else None,
            "eligible": True,
            "revision_no": rev_no,
        }
    elif base:
        item = dict(base)
        sol_map = _load_chapter_solutions(base["topic_id"])
        rec = sol_map.get(f"{base['set_index']}-{base['q_num']}")
        if rec and not base.get("source_conflict") and rec[1]:
            item["book_solution"] = rec[1]
            item["book_page"] = rec[0]
        formulas = assets["formulas"][base["topic_id"]] if base["topic_id"] < len(assets["formulas"]) else []
        item["formula"] = formulas[0] if formulas else ""
    else:
        return None

    if not include_answer:
        item.pop("correct_answer", None)
        item.pop("solution", None)
        item.pop("book_solution", None)
    return item


def get_correct_answer(qid: str, db: sqlite3.Connection | None = None) -> str | None:
    if db is not None:
        row = db.execute(
            "SELECT correct_answer, active FROM question_overrides WHERE question_id=?",
            (qid,),
        ).fetchone()
        if row:
            return row[0] if row[1] else None
    assets = _load_bank_assets()
    k = assets["keys"].get(qid)
    return k[0] if k else None


def list_eligible_questions(
    topics: list[int] | None = None,
    difficulty: str | None = None,
    db: sqlite3.Connection | None = None,
) -> list[str]:
    assets = _load_bank_assets()
    target_topics = topics if topics else list(range(len(TOPIC_NAMES)))
    result: list[str] = []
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


def total_eligible_by_topic() -> list[int]:
    assets = _load_bank_assets()
    return [len(assets["by_topic"].get(c, [])) for c in range(len(TOPIC_NAMES))]
