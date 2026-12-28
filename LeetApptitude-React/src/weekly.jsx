import React, { useEffect, useState } from 'react';
import { ArrowLeft, Calendar, RefreshCw, Trophy } from 'lucide-react';
import { topics } from './topicsMeta';
import { getCookie } from './webauthn';
import { sanitizeSvg } from './utils/sanitize';

async function request(path, body) {
  const headers = body ? { 'Content-Type': 'application/json' } : {};
  if (body) {
    const csrf = getCookie('leet_csrf');
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  const res = await fetch('/api/' + path, body ? { method: 'POST', headers, body: JSON.stringify(body) } : {});
  const v = await res.json();
  if (!res.ok) throw Error(typeof v.detail === 'string' ? v.detail : 'Please check your entry and try again.');
  return v;
}

const Back = () => (
  <button type="button" className="back" data-action="go:home">
    <ArrowLeft size={16} strokeWidth={1.75} /> Home
  </button>
);

export function Weekly() {
  const [data, setData] = useState(null);
  const [index, setIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [clock, setClock] = useState(Date.now());
  const [confirm, setConfirm] = useState(false);

  async function load() {
    try {
      setData(await request('weekly'));
      setError('');
    } catch (e) {
      setError(e.message);
    }
  }

  useEffect(() => {
    load();
    const timer = setInterval(() => setClock(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const edge = data && (data.live ? data.end : data.closed ? data.start + 7 * 86400 : data.start);
  useEffect(() => {
    if (!edge) return;
    const timer = setTimeout(load, Math.max(1000, edge * 1000 - Date.now() + 500));
    return () => clearTimeout(timer);
  }, [edge, data?.week]);

  async function save(answers, finish = false) {
    setBusy(true);
    setError('');
    try {
      await request('weekly', { week: data.week, answers, finish });
      await load();
      setConfirm(false);
    } catch (e) {
      await load();
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const q = data?.questions?.length ? data.questions[index] : null;
  const seconds = data ? Math.max(0, Math.ceil(data.end - clock / 1000)) : 0;
  const count = Object.keys(data?.answers || {}).length;

  return (
    <>
      <Back />
      <h1>Weekly Challenge</h1>

      <section className="quest" style={{ background: 'linear-gradient(135deg, rgba(205, 230, 242, 0.72), rgba(255, 255, 255, 0.88))' }}>
        <div>
          <small className="row" style={{ gap: 6 }}>
            <Calendar size={14} strokeWidth={2} /> SUNDAY ASSESSMENT
          </small>
          <h2 style={{ marginTop: 6 }}>25 questions · 25 topics</h2>
          <p className="sub" style={{ margin: 0 }}>Every Sunday, 7–8 PM IST. Everyone gets the same weekly paper.</p>
        </div>
        {data && (
          <div className="profile-stat-box" style={{ margin: 0 }}>
            <span className="sub">Attendance streak</span>
            <strong className="num">{data.streak} {data.streak === 1 ? 'week' : 'weeks'}</strong>
          </div>
        )}
      </section>

      {error && (
        <p className="warn" role="alert">
          {error}{' '}
          <button type="button" className="btn btn-pill-sm" onClick={load}>
            <RefreshCw size={14} strokeWidth={1.75} /> Refresh
          </button>
        </p>
      )}

      {data && (
        <>
          {data.live && !data.finished && q ? (
            <section className="sheet">
              <div className="row spread">
                <b>{topics[q.topic_id]?.[0] || q.topic_name}</b>
                <span id="clock">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')} left</span>
              </div>
              <p className="sub num" style={{ marginTop: 8 }}>Question {index + 1} / 25 · {count} saved</p>
              <progress className="thin-bar" value={count} max={25} />
              {q.chart_svg && <div className="chart" dangerouslySetInnerHTML={{ __html: sanitizeSvg(q.chart_svg) }} />}
              <p className="q">{q.text}</p>
              <div className="answers">
                {Object.entries(q.options || {}).map(([k, v]) => (
                  <button
                    key={k}
                    disabled={busy}
                    className="opt"
                    aria-pressed={data.answers[q.id] === k}
                    onClick={() => save({ [q.id]: k })}
                  >
                    <b>{k}</b> <span>{v}</span>
                  </button>
                ))}
              </div>
              <div className="row space">
                <button className="btn" disabled={busy || index === 0} onClick={() => setIndex(index - 1)}>Previous</button>
                <button className="btn" disabled={busy || index === 24} onClick={() => setIndex(index + 1)}>Next</button>
                <button className="btn primary" disabled={busy || !count} onClick={() => setConfirm(true)}>Finish</button>
              </div>
              {confirm && (
                <p className="row space">
                  Submit {count} saved answers?{' '}
                  <button className="btn primary btn-pill-sm" disabled={busy} onClick={() => save({}, true)}>Submit now</button>
                  <button className="btn btn-pill-sm" onClick={() => setConfirm(false)}>Continue assessment</button>
                </p>
              )}
              <p className="sub" style={{ margin: 0 }}>Answers save as you go. At 8 PM your saved answers count automatically.</p>
            </section>
          ) : (
            <section className="sheet">
              <h2>{data.finished ? 'Assessment submitted' : data.closed ? 'This week’s assessment has closed' : 'Next assessment'}</h2>
              <p className="num" style={{ fontSize: '1.1rem', margin: 0 }}>
                {data.score !== null
                  ? `Your score · ${data.score} / 25`
                  : `${new Date((data.start + (data.closed ? 7 * 86400 : 0)) * 1000).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long' })} · 7 PM IST`}
              </p>
            </section>
          )}

          <section className="sheet">
            <div className="row" style={{ gap: 8, marginBottom: 6 }}>
              <Trophy size={20} strokeWidth={1.75} aria-hidden="true" />
              <h2 style={{ margin: 0 }}>Weekly podium</h2>
            </div>
            <p className="sub">{data.boardWeek} · Equal scores share a badge. Rankings become final at 8 PM IST.</p>
            {data.board.length ? (
              <ul className="profile-badge-list">
                {data.board.map((r) => (
                  <li key={r.player} className={`profile-badge-row badge-${r.badge.toLowerCase()}`}>
                    <span className="badge-medal">{r.badge}</span>
                    <strong>{r.player}</strong>
                    <span className="num sub" style={{ marginLeft: 'auto' }}>{r.score}/25</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="sub">No ranked attempts for this week.</p>
            )}
          </section>

          <section className="sheet">
            <h2>Your challenge history</h2>
            {data.history.length ? (
              <ul className="profile-badge-list">
                {data.history.map((r) => (
                  <li key={r.week} className={`profile-badge-row ${r.badge ? `badge-${r.badge.toLowerCase()}` : ''}`}>
                    {r.badge && <span className="badge-medal">{r.badge}</span>}
                    <span className="num">{r.week} · {r.score}/25 · Rank {r.rank}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="sub">Answer at least one question to earn attendance. Your result appears here after the challenge closes.</p>
            )}
          </section>
        </>
      )}
    </>
  );
}
