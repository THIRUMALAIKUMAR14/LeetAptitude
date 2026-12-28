import json
import os
import random
import smtplib
import ssl
import threading
import time
import logging
from contextlib import closing
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from game import INDIA, KEYS

CHOICES=json.loads(Path(__file__).with_name("choices.json").read_text())
ADMIN = os.getenv('ADMIN_EMAIL', '').strip().lower()
if not ADMIN:
    if os.getenv('APP_ENV', 'local').strip().lower() == 'production':
        raise RuntimeError('ADMIN_EMAIL must be configured when APP_ENV=production.')
    ADMIN = 'thirumalaikumarc.9489@gmail.com'
BADGES = ['Gold', 'Silver', 'Bronze']

def now():
    return datetime.now(INDIA)

def window(clock):
    start=(clock+timedelta(days=6-clock.weekday())).replace(hour=19,minute=0,second=0,microsecond=0)
    return start,start+timedelta(hours=1)

def paper(db,week):
    row=db.execute('select items from weekly_papers where week=?',(week,)).fetchone()
    if row:return json.loads(row[0])
    pools={}
    for key in KEYS:
        pools.setdefault(key.split('-')[0],[]).append(key)
    rng=random.SystemRandom()
    items=[rng.choice(pools[c]) for c in rng.sample(list(pools),25)]
    db.execute('insert or ignore into weekly_papers values (?,?)',(week,json.dumps(items)))
    return json.loads(db.execute('select items from weekly_papers where week=?',(week,)).fetchone()[0])

class Entry(BaseModel):
    week:str
    answers:dict[str,str]
    finish:bool=False

def queue(db,key,to,subject,body,expires=None):
    db.execute('insert or ignore into mail_jobs(id,recipient,subject,body,expires) values(?,?,?,?,?)',(key,to,subject,body,expires))

def mail_tick(connect):
    clock=now();start,end=window(clock);week=start.date().isoformat()
    with closing(connect()) as db,db:
        if start-timedelta(minutes=15)<=clock<end:
            for uid,email in db.execute('select id,email from users'):
                link=os.getenv('LEET_PUBLIC_URL','').rstrip('/')
                queue(db,f'weekly:{week}:{uid}',email,'LeetApptitude weekly challenge · Sunday 7–8 PM IST',
                      f'The {week} assessment opens at 7 PM and closes at 8 PM India time. Answer 25 questions to enter the weekly ranking.\n'+(link+'/#weekly' if link else 'Open LeetApptitude and select Weekly Challenge.'),end.timestamp())
    if not os.getenv('SMTP_HOST') or not os.getenv('SMTP_FROM'):return
    for _ in range(100):
        stamp=time.time()
        with closing(connect()) as db,db:
            db.execute('begin immediate')
            job=db.execute('select id,recipient,subject,body from mail_jobs where sent=0 and retry<=? and (expires is null or expires>?) order by rowid limit 1',(stamp,stamp)).fetchone()
            if not job:return
            db.execute('update mail_jobs set retry=? where id=?',(stamp+300,job[0]))
        msg=EmailMessage();msg['From']=os.environ['SMTP_FROM'];msg['To']=job[1];msg['Subject']=job[2];msg.set_content(job[3])
        try:
            with smtplib.SMTP(os.environ['SMTP_HOST'],int(os.getenv('SMTP_PORT','587')),timeout=12) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if os.getenv('SMTP_USER'):smtp.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
                smtp.send_message(msg)
        except Exception:
            logging.exception('Mail delivery pending')
            return
        with closing(connect()) as db,db:db.execute('update mail_jobs set sent=1 where id=?',(job[0],))

def install_weekly(app,connect,user):

    stop=threading.Event()
    def loop():
        while not stop.is_set():
            try:mail_tick(connect)
            except Exception:logging.exception('Weekly notification worker')
            stop.wait(30)
    @app.on_event('startup')
    def start_worker():
        stop.clear();threading.Thread(target=loop,daemon=True).start()
    @app.on_event('shutdown')
    def stop_worker():stop.set()
    @app.get('/api/weekly')
    def status(request:Request):
        uid=user(request)['id'];clock=now();start,end=window(clock);week=start.date().isoformat()
        live=start<=clock<end
        with closing(connect()) as db,db:
            items=paper(db,week) if live else []
            live_questions=[]
            if live and items:
                from question_bank import get_question
                for qid in items:
                    qd=get_question(qid,db=db,include_answer=False)
                    if qd:
                        for forbidden in ('correct_answer','solution','solution_text','book_solution','book_page'):
                            qd.pop(forbidden,None)
                        live_questions.append(qd)
            row=db.execute('select answers,score,finished from weekly_entries where week=? and uid=?',(week,uid)).fetchone()
            cutoff=week if clock>=end else (start.date()-timedelta(days=7)).isoformat()
            history=[];board=[];participated=set()
            for w,player,score,rank,uname,pub,anon,alias in db.execute("""
                SELECT we.week, we.uid, we.score,
                       dense_rank() OVER (PARTITION BY we.week ORDER BY we.score DESC),
                       COALESCE(u.name, ''),
                       COALESCE(up.public_profile, 1),
                       COALESCE(up.anonymous_leaderboard, 0),
                       COALESCE(up.anonymous_alias, '')
                FROM weekly_entries we
                LEFT JOIN users u ON u.id = we.uid
                LEFT JOIN user_profiles up ON up.uid = we.uid
                WHERE we.week <= ? AND we.answers != '{}'
                ORDER BY we.week DESC, we.score DESC, we.uid
            """, (cutoff,)):
                badge=BADGES[rank-1] if rank<=3 else None
                if player==uid:
                    history.append(dict(week=w,score=score,rank=rank,badge=badge));participated.add(w)
                if rank<=3 and w==cutoff:
                    if anon or not pub:
                        display = alias.strip() or f'Scholar #{player}'
                    else:
                        display = uname.strip() or f'Student {player}'
                    board.append(dict(player=display,score=score,badge=badge))
            if row and json.loads(row[0]):participated.add(week)
            day=start.date()
            if week not in participated and clock<end:day-=timedelta(days=7)
            streak=0
            while day.isoformat() in participated:streak+=1;day-=timedelta(days=7)
        return dict(week=week,start=start.timestamp(),end=end.timestamp(),live=live,closed=clock>=end,items=items,
                    questions=live_questions,
                    answers=json.loads(row[0]) if row else {},finished=bool(row and row[2]),score=row[1] if row and (row[2] or clock>=end) else None,
                    history=history,board=board,boardWeek=cutoff,streak=streak)
    @app.post('/api/weekly')
    def save(entry:Entry,request:Request):
        uid=user(request)['id']
        with closing(connect()) as db,db:
            db.execute('begin immediate')
            clock=now();start,end=window(clock)
            if entry.week!=start.date().isoformat() or not start<=clock<end:raise HTTPException(409,'This assessment has closed.')
            items=paper(db,entry.week)
            if any(k not in items or len(v)!=1 or v not in CHOICES[k] for k,v in entry.answers.items()):raise HTTPException(422,'Invalid answer.')
            row=db.execute('select answers,finished from weekly_entries where week=? and uid=?',(entry.week,uid)).fetchone()
            if row and row[1]:raise HTTPException(409,'Assessment already submitted.')
            answers=json.loads(row[0]) if row else {}
            answers.update(entry.answers)
            if not answers:raise HTTPException(422,'Answer at least one question.')
            score=sum(KEYS[k][0]==v for k,v in answers.items())
            db.execute('insert or replace into weekly_entries values(?,?,?,?,?)',(entry.week,uid,json.dumps(answers),score,entry.finish))
        return {'saved':True}
