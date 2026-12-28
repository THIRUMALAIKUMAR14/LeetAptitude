import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from contextlib import closing
from uuid import UUID
from typing import Literal
from fastapi import Request, HTTPException
from pydantic import BaseModel, Field

KEYS=json.loads(Path(__file__).with_name("keys.json").read_text())
ALL_KEYS=sorted(KEYS.keys())
INDIA=timezone(timedelta(hours=5,minutes=30))
def today():
    return datetime.now(INDIA).date()
def daily_fire_items(day):
    rng=random.Random(f"fire:{day.isoformat()}")
    return rng.sample(ALL_KEYS,3)

class Run(BaseModel):
    id: UUID
    mode: Literal['mock']
    level: Literal['easy','medium','hard']
    topics: list[int]
    ids: list[str]=Field(max_length=10000)
    answers: list[str]
    times_ms: list[int] | None = None

class QuestionAnswer(BaseModel):
    id: str
    answer: str
    time_spent_ms: int = 0

def compute_streak(days_set, day):
    cursor=day if day.isoformat() in days_set else day-timedelta(days=1)
    streak=0
    while cursor.isoformat() in days_set:
        streak+=1
        cursor-=timedelta(days=1)
    return streak

def install(app,connect,user):

    @app.get('/api/game')
    def profile(request:Request):
        uid=user(request)['id'];day=today();date=day.isoformat()
        fire_items=daily_fire_items(day)
        with closing(connect()) as db:
            solved=[r[0] for r in db.execute('select q from mastery where uid=?',(uid,))]
            days={r[0] for r in db.execute('select distinct day from runs where uid=?',(uid,))}
            fire_solved=[r[0] for r in db.execute('select q from fire_solves where uid=? and day=?',(uid,date))]
            fire_days={r[0] for r in db.execute('select day from fire_days where uid=?',(uid,))}
            learn_solved=[r[0] for r in db.execute('select q from learn_solves where uid=?',(uid,))]
        streak=compute_streak(days,day)
        fire_streak=compute_streak(fire_days,day)
        return dict(solved=solved,streak=streak,
                    fire_items=fire_items,fire_solved=fire_solved,fire_streak=fire_streak,
                    learn_solved=learn_solved)
    @app.post('/api/fire/answer')
    def fire_answer(body:QuestionAnswer,request:Request):
        from learning_features import record_attempt
        uid=user(request)['id'];day=today();date=day.isoformat()
        items=daily_fire_items(day)
        if body.id not in items or body.answer not in ('A','B','C','D','E'):
            raise HTTPException(422,'Invalid question or answer.')
        correct=(body.answer==KEYS[body.id][0])
        with closing(connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            record_attempt(db, uid, body.id, 'daily_fire', body.answer, correct, body.time_spent_ms)
            if correct:
                db.execute('insert or ignore into fire_solves values(?,?,?)',(uid,date,body.id))
            fire_solved=[r[0] for r in db.execute('select q from fire_solves where uid=? and day=?',(uid,date))]
            if correct and len(fire_solved)==len(items):
                db.execute('insert or ignore into fire_days values(?,?)',(uid,date))
            fire_days={r[0] for r in db.execute('select day from fire_days where uid=?',(uid,))}
        return dict(correct=correct,fire_solved=fire_solved,fire_streak=compute_streak(fire_days,day),completed=len(fire_solved)==len(items))
    @app.post('/api/learn/solve')
    def learn_solve(body:QuestionAnswer,request:Request):
        from learning_features import record_attempt
        uid=user(request)['id']
        if body.id not in KEYS or body.answer not in ('A','B','C','D','E'):
            raise HTTPException(422,'Invalid question or answer.')
        correct=(body.answer==KEYS[body.id][0])
        with closing(connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            record_attempt(db, uid, body.id, 'learn', body.answer, correct, body.time_spent_ms)
            if correct:
                db.execute('insert or ignore into learn_solves values(?,?)',(uid,body.id))
            learn_solved=[r[0] for r in db.execute('select q from learn_solves where uid=?',(uid,))]
        return dict(correct=correct,learn_solved=learn_solved)
    @app.post('/api/game/run')
    def record(run:Run,request:Request):
        from learning_features import record_attempt
        uid=user(request)['id'];day=today();date=day.isoformat();rid=str(run.id)
        if not run.ids or len(set(run.ids))!=len(run.ids) or len(run.ids)!=len(run.answers) or any(k not in KEYS for k in run.ids):
            raise HTTPException(422,'Invalid questions.')
        topics=sorted(set(run.topics))
        if not topics or any(c<0 or c>=39 for c in topics) or any(int(k.split('-')[0]) not in topics or KEYS[k][1] for k in run.ids):
            raise HTTPException(422,'Invalid topic or question pool.')
        if any(a not in ('','A','B','C','D','E') for a in run.answers):
            raise HTTPException(422,'Invalid answers.')
        signature=json.dumps([topics,run.level,len(run.ids)])
        with closing(connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('select receipt from runs where uid=? and id=?',(uid,rid)).fetchone()
            if old:return json.loads(old[0])
            best=db.execute('select max(score) from runs where uid=? and signature=?',(uid,signature)).fetchone()[0]
            score=0
            times=run.times_ms or [0]*len(run.ids)
            review=[]
            for idx,(q,a) in enumerate(zip(run.ids,run.answers)):
                correct_key=KEYS[q][0]
                is_cor=(a==correct_key)
                if is_cor:
                    score+=1
                    db.execute('insert or ignore into mastery values(?,?)',(uid,q))
                if a:
                    t_ms=times[idx] if idx<len(times) else 0
                    record_attempt(db, uid, q, 'mock', a, is_cor, t_ms)
                review.append(dict(id=q,correct=is_cor,correct_answer=correct_key))
            receipt=dict(previous=best,score=score,review=review)
            db.execute('insert into runs values(?,?,?,?,?,?)',(uid,rid,signature,score,date,json.dumps(receipt)))
            try:
                from questions_api import release_user_mock_locks
                release_user_mock_locks(db, uid=uid)
            except Exception:
                pass
            return receipt
