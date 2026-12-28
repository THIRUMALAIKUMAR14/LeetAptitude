"""Live 1v1 Aptitude Battle (WebSockets + REST) and Global Leaderboard."""

from __future__ import annotations

import asyncio
import json
import random
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from question_bank import TOPIC_NAMES, get_correct_answer, get_question, list_eligible_questions

INDIA_TZ = timezone(timedelta(hours=5, minutes=30))
ROOM_TTL = 3600  # 1 hour for unstarted rooms


class CreateRoomRequest(BaseModel):
    topics: list[int] = Field(min_length=1, max_length=39)
    question_count: int = Field(default=10)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    time_per_question: int = Field(default=45, ge=15, le=180)
    visibility: str = Field(default="private", pattern="^(public|private)$")


class JoinRoomRequest(BaseModel):
    room_code: str = Field(min_length=4, max_length=16)


class QuickMatchRequest(BaseModel):
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    topics: list[int] = Field(default_factory=list, max_length=39)
    question_count: int = Field(default=10)
    time_per_question: int = Field(default=45, ge=15, le=180)


class BattleHub:
    """In-memory WebSocket connection registry and room task coordinator."""

    def __init__(self) -> None:
        self.connections: dict[str, dict[int, WebSocket]] = {}
        self.timers: dict[str, asyncio.Task] = {}

    async def connect(self, room_id: str, uid: int, ws: WebSocket) -> None:
        await ws.accept()
        self.connections.setdefault(room_id, {})[uid] = ws

    def disconnect(self, room_id: str, uid: int, ws: WebSocket) -> None:
        conns = self.connections.get(room_id)
        if conns and conns.get(uid) is ws:
            conns.pop(uid, None)
            if not conns:
                self.connections.pop(room_id, None)

    async def broadcast(self, room_id: str, payload: dict[str, Any]) -> None:
        conns = list(self.connections.get(room_id, {}).items())
        for uid, ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(room_id, uid, ws)


def _generate_room_code(db: sqlite3.Connection) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        code = "".join(secrets.choice(alphabet) for _ in range(8))
        if not db.execute("SELECT 1 FROM battle_rooms WHERE room_code=?", (code,)).fetchone():
            return code
    return secrets.token_hex(4).upper()


def _select_battle_questions(topics: list[int], difficulty: str, count: int, db: sqlite3.Connection) -> list[str]:
    pool = list(dict.fromkeys(list_eligible_questions(topics, difficulty, db=db)))
    if len(pool) < count:
        # Fallback to all difficulties in selected topics if strict tier has fewer questions
        pool = list(dict.fromkeys(list_eligible_questions(topics, None, db=db)))
    if len(pool) < count:
        pool = list(dict.fromkeys(list_eligible_questions(None, None, db=db)))
    rng = random.SystemRandom()
    return rng.sample(pool, min(count, len(pool)))


def _player_display_name(row: tuple) -> str:
    # row: (uid, name, picture, username, anonymous_leaderboard, anonymous_alias)
    uid, name, _pic, username, anon, alias = row
    if anon:
        return alias.strip() or f"Scholar #{uid}"
    return (name or "").strip() or (username or "").strip() or f"Student {uid}"


def _build_room_state(db: sqlite3.Connection, room_id: str) -> dict[str, Any] | None:
    room = db.execute(
        """SELECT id, room_code, host_uid, visibility, topics_json, question_count, difficulty,
                  time_per_question, status, current_index, question_started_at, created_at, started_at, finished_at
           FROM battle_rooms WHERE id=?""",
        (room_id,),
    ).fetchone()
    if not room:
        return None
    players_rows = db.execute(
        """SELECT bp.uid, bp.role, bp.ready, bp.connected, bp.score, bp.correct_count, bp.total_time_ms,
                  u.name, u.picture, COALESCE(up.username, ''), COALESCE(up.anonymous_leaderboard, 0), COALESCE(up.anonymous_alias, '')
           FROM battle_players bp
           JOIN users u ON u.id=bp.uid
           LEFT JOIN user_profiles up ON up.uid=bp.uid
           WHERE bp.room_id=?
           ORDER BY bp.joined_at ASC""",
        (room_id,),
    ).fetchall()
    players = []
    for pr in players_rows:
        p_uid, role, ready, conn, sc, cor, tms, uname, pic, username, anon, alias = pr
        display = (alias.strip() or f"Scholar #{p_uid}") if anon else ((uname or "").strip() or username or f"Student {p_uid}")
        players.append({
            "uid": p_uid,
            "name": display,
            "picture": "" if anon else (pic or ""),
            "role": role,
            "ready": bool(ready),
            "connected": bool(conn),
            "score": sc,
            "correct_count": cor,
            "total_time_ms": tms,
        })

    q_count = room[5]
    status = room[8]
    cur_idx = room[9]
    q_started = room[10]
    tpq = room[7]
    current_question = None
    if status == "active" and cur_idx < q_count:
        qrow = db.execute(
            "SELECT question_id FROM battle_questions WHERE room_id=? AND q_index=?",
            (room_id, cur_idx),
        ).fetchone()
        if qrow:
            qd = get_question(qrow[0], db=db, include_answer=False)
            if qd:
                current_question = {
                    "index": cur_idx,
                    "total": q_count,
                    "id": qd["id"],
                    "topic_id": qd["topic_id"],
                    "topic_name": qd["topic_name"],
                    "difficulty": qd["difficulty"],
                    "text": qd["text"],
                    "options": qd["options"],
                    "chart_svg": qd.get("chart_svg"),
                }

    answered_uids = [
        r[0]
        for r in db.execute(
            "SELECT uid FROM battle_answers WHERE room_id=? AND q_index=?",
            (room_id, cur_idx),
        ).fetchall()
    ]

    topics_list = json.loads(room[4] or "[]")
    return {
        "id": room[0],
        "room_code": room[1],
        "host_uid": room[2],
        "visibility": room[3],
        "topics": topics_list,
        "topic_names": [TOPIC_NAMES[t] for t in topics_list if 0 <= t < len(TOPIC_NAMES)],
        "question_count": q_count,
        "difficulty": room[6],
        "time_per_question": tpq,
        "status": status,
        "current_index": cur_idx,
        "question_started_at": q_started,
        "server_now": time.time(),
        "players": players,
        "current_question": current_question,
        "answered_uids": answered_uids,
    }


def _finalize_battle(db: sqlite3.Connection, room_id: str) -> dict[str, Any]:
    existing = db.execute("SELECT summary_json FROM battle_results WHERE room_id=?", (room_id,)).fetchone()
    if existing:
        return json.loads(existing[0])

    now = int(time.time())
    room = db.execute(
        "SELECT question_count, difficulty, topics_json FROM battle_rooms WHERE id=?",
        (room_id,),
    ).fetchone()
    q_count = room[0] if room else 0
    players = db.execute(
        """SELECT bp.uid, bp.score, bp.correct_count, bp.total_time_ms, u.name, u.picture,
                  COALESCE(up.anonymous_leaderboard, 0), COALESCE(up.anonymous_alias, '')
           FROM battle_players bp
           JOIN users u ON u.id=bp.uid
           LEFT JOIN user_profiles up ON up.uid=bp.uid
           WHERE bp.room_id=?""",
        (room_id,),
    ).fetchall()

    ranked = sorted(players, key=lambda r: (-r[1], -r[2], r[3]))
    winner_uid = None
    is_draw = 0
    if len(ranked) >= 2:
        p1, p2 = ranked[0], ranked[1]
        if (p1[1], p1[2], -p1[3]) == (p2[1], p2[2], -p2[3]):
            is_draw = 1
        else:
            winner_uid = p1[0]
    elif len(ranked) == 1:
        winner_uid = ranked[0][0]

    # Record answers into question_attempts & mistake_notebook now that battle is over
    from learning_features import record_attempt
    ans_rows = db.execute(
        "SELECT uid, q_index, question_id, selected_answer, is_correct, time_ms, submitted_at FROM battle_answers WHERE room_id=?",
        (room_id,),
    ).fetchall()
    for a_uid, _qi, qid, sel, is_cor, tms, sub_at in ans_rows:
        record_attempt(db, a_uid, qid, "battle", sel, bool(is_cor), tms, ts=int(sub_at))

    # Build worked solutions & weak topic suggestions
    q_rows = db.execute(
        "SELECT q_index, question_id FROM battle_questions WHERE room_id=? ORDER BY q_index ASC",
        (room_id,),
    ).fetchall()
    solutions = []
    for qi, qid in q_rows:
        qd = get_question(qid, db=db, include_answer=True)
        if qd:
            solutions.append({
                "index": qi,
                "id": qid,
                "topic_id": qd["topic_id"],
                "topic_name": qd["topic_name"],
                "text": qd["text"],
                "options": qd["options"],
                "correct_answer": qd["correct_answer"],
                "solution": qd.get("book_solution") or [qd.get("solution", "")],
            })

    player_summaries = []
    for r in ranked:
        p_uid, sc, cor, tms, uname, pic, anon, alias = r
        display = (alias.strip() or f"Scholar #{p_uid}") if anon else ((uname or "").strip() or f"Student {p_uid}")
        acc = round((cor / q_count) * 100, 1) if q_count else 0.0
        avg_ms = round(tms / max(1, q_count))
        player_summaries.append({
            "uid": p_uid,
            "name": display,
            "picture": "" if anon else (pic or ""),
            "score": sc,
            "correct_count": cor,
            "wrong_count": q_count - cor,
            "accuracy": acc,
            "avg_time_sec": round(avg_ms / 1000, 1),
        })

    summary = {
        "room_id": room_id,
        "winner_uid": winner_uid,
        "is_draw": bool(is_draw),
        "question_count": q_count,
        "players": player_summaries,
        "solutions": solutions,
    }
    db.execute(
        "UPDATE battle_rooms SET status='finished', finished_at=? WHERE id=?",
        (now, room_id),
    )
    db.execute(
        """INSERT OR IGNORE INTO battle_results(room_id, winner_uid, is_draw, summary_json, created_at)
           VALUES(?, ?, ?, ?, ?)""",
        (room_id, winner_uid, is_draw, json.dumps(summary), now),
    )

    # Notify participants
    for p in player_summaries:
        if is_draw:
            title = "Live Battle ended in a draw"
        elif winner_uid == p["uid"]:
            title = f"You won a Live Battle ({p['score']} pts)!"
        else:
            title = f"Live Battle completed ({p['score']} pts)"
        db.execute(
            """INSERT OR IGNORE INTO notifications(uid, kind, title, feedback_id, created_at, dedup_key, link)
               VALUES(?, 'battle', ?, 0, ?, ?, ?)""",
            (p["uid"], title, now, f"battle:{room_id}:{p['uid']}", f"#battle?room={room_id}"),
        )

    return summary


def install_battle(app, connect, current_user, token_hash_fn) -> None:
    hub = BattleHub()
    router = APIRouter()

    def _cleanup_expired(db: sqlite3.Connection) -> None:
        now = int(time.time())
        db.execute("DELETE FROM battle_rooms WHERE status='waiting' AND expires_at<=?", (now,))

    async def _advance_or_finish(room_id: str) -> None:
        payload = None
        finished_summary = None
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            room = db.execute(
                "SELECT status, current_index, question_count, time_per_question FROM battle_rooms WHERE id=?",
                (room_id,),
            ).fetchone()
            if not room or room[0] != "active":
                return
            cur_idx, q_count, tpq = room[1], room[2], room[3]
            next_idx = cur_idx + 1
            if next_idx >= q_count:
                finished_summary = _finalize_battle(db, room_id)
            else:
                db.execute(
                    "UPDATE battle_rooms SET current_index=?, question_started_at=? WHERE id=?",
                    (next_idx, time.time(), room_id),
                )
                payload = _build_room_state(db, room_id)

        if finished_summary is not None:
            await hub.broadcast(room_id, {"type": "battle_finished", "result": finished_summary})
            t = hub.timers.pop(room_id, None)
            if t and t is not asyncio.current_task():
                t.cancel()
        elif payload is not None:
            await hub.broadcast(room_id, {"type": "state", "state": payload})
            _schedule_timer(room_id, payload["time_per_question"])

    def _schedule_timer(room_id: str, seconds: int) -> None:
        old = hub.timers.pop(room_id, None)
        if old and not old.done():
            old.cancel()

        async def _wait_and_advance() -> None:
            try:
                await asyncio.sleep(seconds + 0.5)
                await _advance_or_finish(room_id)
            except asyncio.CancelledError:
                pass

        try:
            loop = asyncio.get_running_loop()
            hub.timers[room_id] = loop.create_task(_wait_and_advance())
        except RuntimeError:
            pass

    @router.post("/api/battle/rooms", status_code=201)
    def create_room(body: CreateRoomRequest, request: Request):
        user = current_user(request)
        uid = user["id"]
        if body.question_count not in (5, 10, 15, 20, 25):
            raise HTTPException(422, "Question count must be 5, 10, 15, 20, or 25.")
        topics = sorted({t for t in body.topics if 0 <= t < len(TOPIC_NAMES)})
        if not topics:
            raise HTTPException(422, "Select at least one valid aptitude topic.")

        now = int(time.time())
        room_id = secrets.token_urlsafe(12)
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _cleanup_expired(db)
            code = _generate_room_code(db)
            q_ids = _select_battle_questions(topics, body.difficulty, body.question_count, db)
            db.execute(
                """INSERT INTO battle_rooms(
                       id, room_code, host_uid, visibility, topics_json, question_count,
                       difficulty, time_per_question, status, current_index, question_started_at,
                       created_at, expires_at
                   ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'waiting', 0, 0, ?, ?)""",
                (room_id, code, uid, body.visibility, json.dumps(topics), len(q_ids), body.difficulty, body.time_per_question, now, now + ROOM_TTL),
            )
            db.execute(
                """INSERT INTO battle_players(room_id, uid, role, ready, connected, joined_at, last_seen_at)
                   VALUES(?, ?, 'host', 0, 0, ?, ?)""",
                (room_id, uid, now, now),
            )
            for idx, qid in enumerate(q_ids):
                db.execute(
                    "INSERT INTO battle_questions(room_id, q_index, question_id) VALUES(?, ?, ?)",
                    (room_id, idx, qid),
                )
            state = _build_room_state(db, room_id)
        return state

    @router.post("/api/battle/rooms/join")
    def join_room(body: JoinRoomRequest, request: Request):
        user = current_user(request)
        uid = user["id"]
        code = body.room_code.strip().upper()
        now = int(time.time())
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _cleanup_expired(db)
            room = db.execute(
                "SELECT id, status FROM battle_rooms WHERE room_code=?",
                (code,),
            ).fetchone()
            if not room:
                raise HTTPException(404, "Battle room not found or expired.")
            room_id, status = room
            already = db.execute(
                "SELECT 1 FROM battle_players WHERE room_id=? AND uid=?",
                (room_id, uid),
            ).fetchone()
            if already:
                return _build_room_state(db, room_id)
            if status != "waiting":
                raise HTTPException(409, "This battle has already started.")
            count = db.execute("SELECT COUNT(*) FROM battle_players WHERE room_id=?", (room_id,)).fetchone()[0]
            if count >= 2:
                raise HTTPException(409, "This battle room is already full.")
            db.execute(
                """INSERT INTO battle_players(room_id, uid, role, ready, connected, joined_at, last_seen_at)
                   VALUES(?, ?, 'guest', 0, 0, ?, ?)""",
                (room_id, uid, now, now),
            )
            state = _build_room_state(db, room_id)
        return state

    @router.post("/api/battle/quick-match")
    def quick_match(body: QuickMatchRequest, request: Request):
        user = current_user(request)
        uid = user["id"]
        now = int(time.time())
        if body.question_count not in (5, 10, 15, 20, 25):
            raise HTTPException(422, "Question count must be 5, 10, 15, 20, or 25.")

        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _cleanup_expired(db)
            # Find a waiting public room with matching difficulty not hosted by this user
            candidate = db.execute(
                """SELECT br.id
                   FROM battle_rooms br
                   WHERE br.status='waiting' AND br.visibility='public' AND br.difficulty=?
                     AND br.host_uid != ?
                     AND (SELECT COUNT(*) FROM battle_players bp WHERE bp.room_id=br.id) = 1
                     AND NOT EXISTS (SELECT 1 FROM battle_players bp2 WHERE bp2.room_id=br.id AND bp2.uid=?)
                   ORDER BY br.created_at ASC LIMIT 1""",
                (body.difficulty, uid, uid),
            ).fetchone()
            if candidate:
                room_id = candidate[0]
                db.execute(
                    """INSERT INTO battle_players(room_id, uid, role, ready, connected, joined_at, last_seen_at)
                       VALUES(?, ?, 'guest', 0, 0, ?, ?)""",
                    (room_id, uid, now, now),
                )
                return {"matched": True, "room": _build_room_state(db, room_id)}

            # Otherwise create a waiting public room
            topics = sorted({t for t in body.topics if 0 <= t < len(TOPIC_NAMES)}) or [0, 10, 11, 12, 16, 17]
            room_id = secrets.token_urlsafe(12)
            code = _generate_room_code(db)
            q_ids = _select_battle_questions(topics, body.difficulty, body.question_count, db)
            db.execute(
                """INSERT INTO battle_rooms(
                       id, room_code, host_uid, visibility, topics_json, question_count,
                       difficulty, time_per_question, status, current_index, question_started_at,
                       created_at, expires_at
                   ) VALUES(?, ?, ?, 'public', ?, ?, ?, ?, 'waiting', 0, 0, ?, ?)""",
                (room_id, code, uid, json.dumps(topics), len(q_ids), body.difficulty, body.time_per_question, now, now + ROOM_TTL),
            )
            db.execute(
                """INSERT INTO battle_players(room_id, uid, role, ready, connected, joined_at, last_seen_at)
                   VALUES(?, ?, 'host', 0, 0, ?, ?)""",
                (room_id, uid, now, now),
            )
            for idx, qid in enumerate(q_ids):
                db.execute("INSERT INTO battle_questions(room_id, q_index, question_id) VALUES(?, ?, ?)", (room_id, idx, qid))
            return {"matched": False, "room": _build_room_state(db, room_id)}

    @router.get("/api/battle/rooms/{room_id}")
    def get_room(room_id: str, request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db:
            member = db.execute("SELECT 1 FROM battle_players WHERE room_id=? AND uid=?", (room_id, uid)).fetchone()
            if not member:
                raise HTTPException(403, "You are not a participant in this battle room.")
            state = _build_room_state(db, room_id)
            if not state:
                raise HTTPException(404, "Battle room not found.")
            res = db.execute("SELECT summary_json FROM battle_results WHERE room_id=?", (room_id,)).fetchone()
            if res:
                state["result"] = json.loads(res[0])
        return state

    @router.get("/api/battle/history")
    def battle_history(request: Request):
        uid = current_user(request)["id"]
        with closing(connect()) as db:
            rows = db.execute(
                """SELECT br.id, br.room_code, br.difficulty, br.question_count, br.finished_at,
                          bres.winner_uid, bres.is_draw, bp.score, bp.correct_count
                   FROM battle_players bp
                   JOIN battle_rooms br ON br.id=bp.room_id
                   LEFT JOIN battle_results bres ON bres.room_id=br.id
                   WHERE bp.uid=? AND br.status='finished'
                   ORDER BY br.finished_at DESC LIMIT 25""",
                (uid,),
            ).fetchall()
        return [
            {
                "room_id": r[0],
                "room_code": r[1],
                "difficulty": r[2],
                "question_count": r[3],
                "finished_at": r[4],
                "outcome": "draw" if r[6] else ("win" if r[5] == uid else "loss"),
                "score": r[7],
                "correct_count": r[8],
            }
            for r in rows
        ]

    @router.websocket("/ws/battle/{room_id}")
    async def battle_ws(websocket: WebSocket, room_id: str):
        tok = websocket.cookies.get("leet_session", "")
        if not tok:
            await websocket.close(code=4401)
            return
        tok_h = token_hash_fn(tok)
        now = int(time.time())
        with closing(connect()) as db, db:
            row = db.execute(
                """SELECT users.id, COALESCE(users.status, 'active'), sessions.expires
                   FROM sessions JOIN users ON users.id=sessions.user_id
                   WHERE sessions.token=?""",
                (tok_h,),
            ).fetchone()
            if not row or row[1] == "suspended" or now >= row[2]:
                await websocket.close(code=4401)
                return
            uid = row[0]
            member = db.execute("SELECT 1 FROM battle_players WHERE room_id=? AND uid=?", (room_id, uid)).fetchone()
            if not member:
                await websocket.close(code=4403)
                return
            db.execute(
                "UPDATE battle_players SET connected=1, last_seen_at=? WHERE room_id=? AND uid=?",
                (now, room_id, uid),
            )
            state = _build_room_state(db, room_id)

        await hub.connect(room_id, uid, websocket)
        if state:
            await hub.broadcast(room_id, {"type": "state", "state": state})

        try:
            while True:
                msg = await websocket.receive_json()
                mtype = msg.get("type")
                if mtype == "ready":
                    ready_val = 1 if msg.get("ready", True) else 0
                    started_now = False
                    tpq_val = 45
                    with closing(connect()) as db, db:
                        db.execute("BEGIN IMMEDIATE")
                        room = db.execute("SELECT status, time_per_question FROM battle_rooms WHERE id=?", (room_id,)).fetchone()
                        if not room or room[0] != "waiting":
                            continue
                        tpq_val = room[1]
                        db.execute("UPDATE battle_players SET ready=? WHERE room_id=? AND uid=?", (ready_val, room_id, uid))
                        p_rows = db.execute("SELECT ready FROM battle_players WHERE room_id=?", (room_id,)).fetchall()
                        if len(p_rows) == 2 and all(r[0] == 1 for r in p_rows):
                            t_now = time.time()
                            db.execute(
                                "UPDATE battle_rooms SET status='active', current_index=0, question_started_at=?, started_at=? WHERE id=?",
                                (t_now, int(t_now), room_id),
                            )
                            started_now = True
                        new_state = _build_room_state(db, room_id)
                    if new_state:
                        await hub.broadcast(room_id, {"type": "state", "state": new_state})
                    if started_now:
                        _schedule_timer(room_id, tpq_val)

                elif mtype == "submit_answer":
                    q_index = msg.get("q_index")
                    answer = str(msg.get("answer", "")).upper()
                    if answer not in ("A", "B", "C", "D", "E"):
                        continue
                    both_answered = False
                    new_state = None
                    with closing(connect()) as db, db:
                        db.execute("BEGIN IMMEDIATE")
                        room = db.execute(
                            "SELECT status, current_index, question_started_at, time_per_question FROM battle_rooms WHERE id=?",
                            (room_id,),
                        ).fetchone()
                        if not room or room[0] != "active" or room[1] != q_index:
                            continue
                        q_started, tpq = room[2], room[3]
                        already = db.execute(
                            "SELECT 1 FROM battle_answers WHERE room_id=? AND uid=? AND q_index=?",
                            (room_id, uid, q_index),
                        ).fetchone()
                        if already:
                            continue
                        qrow = db.execute(
                            "SELECT question_id FROM battle_questions WHERE room_id=? AND q_index=?",
                            (room_id, q_index),
                        ).fetchone()
                        if not qrow:
                            continue
                        qid = qrow[0]
                        correct_key = get_correct_answer(qid, db=db)
                        t_now = time.time()
                        elapsed = max(0.0, t_now - q_started)
                        time_ms = int(min(elapsed, tpq) * 1000)
                        is_cor = 1 if answer == correct_key else 0
                        speed_bonus = round(20 * max(0.0, (tpq - elapsed) / tpq)) if is_cor else 0
                        pts = (100 + speed_bonus) if is_cor else 0
                        db.execute(
                            """INSERT INTO battle_answers(room_id, uid, q_index, question_id, selected_answer, is_correct, points, time_ms, submitted_at)
                               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (room_id, uid, q_index, qid, answer, is_cor, pts, time_ms, t_now),
                        )
                        db.execute(
                            """UPDATE battle_players
                               SET score=score+?, correct_count=correct_count+?, total_time_ms=total_time_ms+?
                               WHERE room_id=? AND uid=?""",
                            (pts, is_cor, time_ms, room_id, uid),
                        )
                        ans_count = db.execute(
                            "SELECT COUNT(*) FROM battle_answers WHERE room_id=? AND q_index=?",
                            (room_id, q_index),
                        ).fetchone()[0]
                        both_answered = ans_count >= 2
                        new_state = _build_room_state(db, room_id)

                    if new_state:
                        await hub.broadcast(room_id, {"type": "state", "state": new_state})
                    if both_answered:
                        await _advance_or_finish(room_id)

        except WebSocketDisconnect:
            hub.disconnect(room_id, uid, websocket)
            with closing(connect()) as db, db:
                db.execute(
                    "UPDATE battle_players SET connected=0, last_seen_at=? WHERE room_id=? AND uid=?",
                    (int(time.time()), room_id, uid),
                )
                new_state = _build_room_state(db, room_id)
            if new_state:
                await hub.broadcast(room_id, {"type": "state", "state": new_state})

    # ---------- GLOBAL LEADERBOARD ----------
    @router.get("/api/leaderboard")
    def get_leaderboard(
        request: Request,
        mode: str = "all_time",
        topic_id: int | None = None,
        q: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ):
        me = current_user(request)
        my_uid = me["id"]
        now_ist = datetime.now(INDIA_TZ)
        today_d = now_ist.date()

        if mode == "daily":
            since_date = today_d.isoformat()
        elif mode == "weekly":
            since_date = (today_d - timedelta(days=today_d.weekday())).isoformat()
        elif mode == "monthly":
            since_date = today_d.replace(day=1).isoformat()
        else:
            since_date = None

        with closing(connect()) as db:
            # Exclude administrators and suspended accounts
            users_rows = db.execute(
                """SELECT u.id, u.name, u.picture,
                          COALESCE(up.username, ''), COALESCE(up.public_profile, 1),
                          COALESCE(up.anonymous_leaderboard, 0), COALESCE(up.anonymous_alias, '')
                   FROM users u
                   LEFT JOIN user_profiles up ON up.uid=u.id
                   WHERE COALESCE(u.status, 'active')='active'
                     AND NOT EXISTS (SELECT 1 FROM administrators a WHERE a.uid=u.id)"""
            ).fetchall()

            from game import compute_streak

            # Batch-aggregated maps (replaces 5xN per-user queries with constant O(1) SQL queries)
            bwins_map = {
                r[0]: r[1]
                for r in db.execute(
                    "SELECT winner_uid, COUNT(*) FROM battle_results WHERE winner_uid IS NOT NULL GROUP BY winner_uid"
                ).fetchall()
            }
            fire_days_map: dict[int, set[str]] = {}
            for f_uid, f_day in db.execute("SELECT uid, day FROM fire_days").fetchall():
                fire_days_map.setdefault(f_uid, set()).add(f_day)
            badges_map: dict[int, list[str]] = {}
            for b_uid, b_title in db.execute(
                """SELECT ua.uid, a.title FROM user_achievements ua
                   JOIN achievements a ON a.code=ua.achievement_code
                   ORDER BY ua.earned_at DESC"""
            ).fetchall():
                bl = badges_map.setdefault(b_uid, [])
                if len(bl) < 3:
                    bl.append(b_title)

            battle_stats_map: dict[int, tuple[int, int, int, int]] = {}
            weekly_map: dict[int, tuple[int, int]] = {}
            qa_map: dict[int, tuple[int, int, int]] = {}
            learn_solves_map: dict[int, int] = {}

            if mode == "battle":
                for r in db.execute(
                    """SELECT bp.uid, COUNT(*),
                              SUM(CASE WHEN br.winner_uid=bp.uid THEN 1 ELSE 0 END),
                              COALESCE(SUM(bp.score), 0),
                              COALESCE(SUM(bp.correct_count), 0)
                       FROM battle_players bp
                       JOIN battle_results br ON br.room_id=bp.room_id
                       GROUP BY bp.uid"""
                ).fetchall():
                    battle_stats_map[r[0]] = (r[1] or 0, r[2] or 0, r[3] or 0, r[4] or 0)
            elif mode == "weekly_challenge":
                for r in db.execute(
                    "SELECT uid, COALESCE(SUM(score), 0), COUNT(*) FROM weekly_entries WHERE answers!='{}' GROUP BY uid"
                ).fetchall():
                    weekly_map[r[0]] = (r[1] or 0, r[2] or 0)
            else:
                clauses: list[str] = []
                params: list[Any] = []
                if since_date:
                    clauses.append("attempt_date>=?")
                    params.append(since_date)
                if mode == "topic" and topic_id is not None:
                    clauses.append("topic_id=?")
                    params.append(topic_id)
                where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
                for r in db.execute(
                    f"""SELECT uid, COUNT(*), COALESCE(SUM(is_correct), 0),
                               COUNT(DISTINCT CASE WHEN is_correct=1 THEN question_id END)
                        FROM question_attempts {where_sql} GROUP BY uid""",
                    tuple(params),
                ).fetchall():
                    qa_map[r[0]] = (r[1] or 0, r[2] or 0, r[3] or 0)
                if mode == "all_time":
                    for r in db.execute("SELECT uid, COUNT(*) FROM learn_solves GROUP BY uid").fetchall():
                        learn_solves_map[r[0]] = r[1] or 0

            entries = []
            for u_row in users_rows:
                uid, name, pic, username, pub, anon, alias = u_row
                if not pub and uid != my_uid:
                    continue

                if mode == "battle":
                    battles, wins, b_score, b_cor = battle_stats_map.get(uid, (0, 0, 0, 0))
                    if battles == 0 and uid != my_uid:
                        continue
                    ranking_score = wins * 150 + b_score // 10
                    unique_solves = b_cor
                    accuracy = round((wins / battles) * 100, 1) if battles else 0.0
                elif mode == "weekly_challenge":
                    w_score, w_cnt = weekly_map.get(uid, (0, 0))
                    if w_cnt == 0 and uid != my_uid:
                        continue
                    ranking_score = w_score * 20
                    unique_solves = w_score
                    accuracy = round((w_score / (w_cnt * 25)) * 100, 1) if w_cnt else 0.0
                else:
                    att, cor, uniq = qa_map.get(uid, (0, 0, 0))
                    if mode == "all_time":
                        uniq = max(uniq, learn_solves_map.get(uid, 0))
                    if att == 0 and uniq == 0 and uid != my_uid:
                        continue
                    accuracy = round((cor / att) * 100, 1) if att else (100.0 if uniq > 0 else 0.0)
                    bwins = bwins_map.get(uid, 0)
                    # Anti-farming: score based on unique solves + accuracy bonus + battle wins
                    ranking_score = int(uniq * 10 + (accuracy * 0.5 if att >= 10 else 0) + bwins * 25)
                    unique_solves = uniq

                streak = compute_streak(fire_days_map.get(uid, set()), today_d)
                bwins_total = bwins_map.get(uid, 0)
                badges = badges_map.get(uid, [])
                display = (alias.strip() or f"Scholar #{uid}") if anon else ((name or "").strip() or username or f"Student {uid}")
                entries.append({
                    "uid": uid,
                    "display_name": display,
                    "picture": "" if anon else (pic or ""),
                    "accuracy": accuracy,
                    "unique_solved": unique_solves,
                    "battle_wins": bwins_total,
                    "streak": streak,
                    "badges": badges,
                    "ranking_score": ranking_score,
                    "is_me": uid == my_uid,
                })

        # Deterministic tie-breaking
        entries.sort(key=lambda e: (-e["ranking_score"], -e["unique_solved"], -e["accuracy"], -e["streak"], e["uid"]))
        for idx, e in enumerate(entries, start=1):
            e["rank"] = idx

        search_q = (q or "").strip().lower()
        filtered = [e for e in entries if search_q in e["display_name"].lower()] if search_q else entries
        total = len(filtered)
        p_size = max(5, min(page_size, 50))
        p_num = max(1, page)
        start_i = (p_num - 1) * p_size
        page_items = filtered[start_i:start_i + p_size]
        my_entry = next((e for e in entries if e["is_me"]), None)

        return {
            "mode": mode,
            "timezone": "Asia/Kolkata",
            "scoring_rules": "Rankings count unique solved questions (10 pts each, preventing repeat farming), accuracy bonus, and Live Battle wins (25 pts each). Deterministic tie-break: score -> unique solves -> accuracy -> streak.",
            "podium": entries[:3],
            "items": page_items,
            "my_entry": my_entry,
            "total": total,
            "page": p_num,
            "page_size": p_size,
        }

    app.include_router(router)
