import React, { useEffect, useRef, useState } from 'react';
import { Copy, Play, RefreshCw, Swords, Trophy, Users, Zap } from 'lucide-react';
import { topics } from '../topicsMeta';
import { apiJson } from '../components/SharedUI';
import { sanitizeSvg } from '../utils/sanitize';

export default function BattlePage({ user, onNotify }) {
  const [tab, setTab] = useState('create');
  const [selectedTopics, setSelectedTopics] = useState([0, 10, 11, 12, 16, 17]);
  const [qCount, setQCount] = useState(10);
  const [difficulty, setDifficulty] = useState('medium');
  const [timePerQ, setTimePerQ] = useState(45);
  const [visibility, setVisibility] = useState('private');
  const [joinCode, setJoinCode] = useState('');
  const [busy, setBusy] = useState(false);

  const [room, setRoom] = useState(null);
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [lockedPick, setLockedPick] = useState({});
  const [timeLeft, setTimeLeft] = useState(0);
  const [wsStatus, setWsStatus] = useState('disconnected');

  const wsRef = useRef(null);
  const reconnectRef = useRef(null);

  useEffect(() => {
    apiJson('battle/history').then(setHistory).catch(() => {});
    const hash = location.hash;
    const match = hash.match(/room=([^&]+)/);
    if (match?.[1]) {
      apiJson(`battle/rooms/${encodeURIComponent(match[1])}`)
        .then((r) => {
          setRoom(r);
          if (r.result) setResult(r.result);
        })
        .catch(() => {});
    }
  }, []);

  // WebSocket connection & auto-reconnect
  useEffect(() => {
    if (!room?.id || room.status === 'finished') return undefined;
    let alive = true;

    function connectWs() {
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(`${proto}//${location.host}/ws/battle/${encodeURIComponent(room.id)}`);
      wsRef.current = ws;
      setWsStatus('connecting');

      ws.onopen = () => {
        if (alive) setWsStatus('connected');
      };
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'state' && msg.state) {
            setRoom(msg.state);
          } else if (msg.type === 'battle_finished' && msg.result) {
            setResult(msg.result);
            setRoom((prev) => (prev ? { ...prev, status: 'finished' } : prev));
            apiJson('battle/history').then(setHistory).catch(() => {});
          }
        } catch {
          // ignore malformed frame
        }
      };
      ws.onclose = () => {
        if (!alive) return;
        setWsStatus('reconnecting');
        reconnectRef.current = setTimeout(connectWs, 1500);
      };
    }

    connectWs();
    return () => {
      alive = false;
      clearTimeout(reconnectRef.current);
      if (wsRef.current) wsRef.current.close();
    };
  }, [room?.id, room?.status]);

  // Synchronized countdown timer
  useEffect(() => {
    if (!room || room.status !== 'active') {
      setTimeLeft(0);
      return undefined;
    }
    const offset = (room.server_now || Date.now() / 1000) - Date.now() / 1000;
    const updateTimer = () => {
      const serverNow = Date.now() / 1000 + offset;
      const elapsed = Math.max(0, serverNow - (room.question_started_at || serverNow));
      setTimeLeft(Math.max(0, Math.ceil((room.time_per_question || 45) - elapsed)));
    };
    updateTimer();
    const id = setInterval(updateTimer, 250);
    return () => clearInterval(id);
  }, [room?.status, room?.current_index, room?.question_started_at]);

  function toggleTopic(tid) {
    setSelectedTopics((prev) =>
      prev.includes(tid) ? (prev.length > 1 ? prev.filter((x) => x !== tid) : prev) : [...prev, tid]
    );
  }

  async function handleCreate(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await apiJson('battle/rooms', {
        method: 'POST',
        body: {
          topics: selectedTopics,
          question_count: Number(qCount),
          difficulty,
          time_per_question: Number(timePerQ),
          visibility,
        },
      });
      setResult(null);
      setLockedPick({});
      setRoom(res);
    } catch (err) {
      onNotify?.(err.message || 'Could not create battle room.', 'err');
    } finally {
      setBusy(false);
    }
  }

  async function handleJoin(e) {
    e.preventDefault();
    if (!joinCode.trim()) return;
    setBusy(true);
    try {
      const res = await apiJson('battle/rooms/join', {
        method: 'POST',
        body: { room_code: joinCode.trim().toUpperCase() },
      });
      setResult(res.result || null);
      setLockedPick({});
      setRoom(res);
    } catch (err) {
      onNotify?.(err.message || 'Could not join room.', 'err');
    } finally {
      setBusy(false);
    }
  }

  async function handleQuickMatch() {
    setBusy(true);
    try {
      const res = await apiJson('battle/quick-match', {
        method: 'POST',
        body: { difficulty, topics: selectedTopics, question_count: Number(qCount), time_per_question: Number(timePerQ) },
      });
      setResult(null);
      setLockedPick({});
      setRoom(res.room);
      onNotify?.(res.matched ? 'Opponent found! Get ready.' : 'Waiting for an opponent with matching difficulty...', 'good');
    } catch (err) {
      onNotify?.(err.message || 'Quick match failed.', 'err');
    } finally {
      setBusy(false);
    }
  }

  function sendReady(val) {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'ready', ready: val }));
    }
  }

  function submitAnswer(opt) {
    if (!room?.current_question || lockedPick[room.current_index]) return;
    if (wsRef.current?.readyState !== WebSocket.OPEN) {
      onNotify?.('Reconnecting to battle server…', 'warn');
      return;
    }
    setLockedPick((prev) => ({ ...prev, [room.current_index]: opt }));
    wsRef.current.send(JSON.stringify({ type: 'submit_answer', q_index: room.current_index, answer: opt }));
  }

  function copyInvite() {
    if (!room) return;
    const link = `${location.origin}/#battle?room=${room.id}`;
    navigator.clipboard?.writeText(`Room Code: ${room.room_code}\nJoin Link: ${link}`).then(() => {
      onNotify?.('Room code and invite link copied!', 'good');
    });
  }

  // RESULT VIEW
  if (result) {
    const winner = result.players?.find((p) => p.uid === result.winner_uid);
    const iWon = result.winner_uid === user.id;
    return (
      <div>
        <section className="sheet" style={{ textAlign: 'center' }}>
          <Trophy size={42} color="#F59E0B" style={{ marginBottom: 8 }} />
          <h1 style={{ margin: '0 0 6px' }}>
            {result.is_draw ? 'Battle Ended in a Draw!' : iWon ? 'Victory! You Won the Battle!' : `${winner?.name || 'Opponent'} Won!`}
          </h1>
          <p className="sub">Scoring: 100 pts per correct answer + up to 20 speed bonus</p>

          <div className="u-grid-2" style={{ marginTop: 18, textAlign: 'left' }}>
            {(result.players || []).map((p) => (
              <div key={p.uid} className="u-stat-card" style={{ borderColor: p.uid === result.winner_uid ? 'var(--u-primary)' : undefined }}>
                <div className="row spread">
                  <strong>{p.name} {p.uid === user.id ? '(You)' : ''}</strong>
                  <span className="u-pill primary num">{p.score} pts</span>
                </div>
                <div className="sub num" style={{ marginTop: 8 }}>
                  Accuracy: {p.accuracy}% · Correct: {p.correct_count} · Wrong: {p.wrong_count} · Avg: {p.avg_time_sec}s
                </div>
              </div>
            ))}
          </div>

          <div className="row" style={{ justifyContent: 'center', marginTop: 18, gap: 10 }}>
            <button type="button" className="btn primary" onClick={() => { setRoom(null); setResult(null); }}>
              <RefreshCw size={15} /> Rematch / New Battle
            </button>
            <button type="button" className="btn" data-action="go:home">Return to Home</button>
          </div>
        </section>

        <section className="sheet">
          <h2 style={{ marginTop: 0 }}>Worked Solutions</h2>
          {(result.solutions || []).map((sol) => (
            <div key={sol.id} style={{ padding: '12px 0', borderBottom: '1px solid var(--u-border)' }}>
              <div className="row spread">
                <strong>Q{sol.index + 1} · {sol.topic_name}</strong>
                <span className="u-pill good">Answer: {sol.correct_answer}</span>
              </div>
              <p style={{ margin: '6px 0' }}>{sol.text}</p>
              {(sol.solution || []).filter(Boolean).map((line, i) => (
                <p key={i} className="sub" style={{ margin: '2px 0' }}>{line}</p>
              ))}
            </div>
          ))}
        </section>
      </div>
    );
  }

  // ACTIVE OR WAITING ROOM VIEW
  if (room) {
    const me = room.players?.find((p) => p.uid === user.id);
    const cq = room.current_question;
    const myPick = lockedPick[room.current_index];

    return (
      <div>
        <div className="row spread" style={{ marginBottom: 14 }}>
          <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Swords size={22} /> Live Battle · {room.room_code}
          </h1>
          <div className="row" style={{ gap: 8 }}>
            <span className={`u-pill ${wsStatus === 'connected' ? 'good' : 'warn'}`}>{wsStatus}</span>
            <button type="button" className="btn" onClick={() => setRoom(null)}>Leave View</button>
          </div>
        </div>

        <div className="u-grid-2" style={{ marginBottom: 16 }}>
          {(room.players || []).map((p) => (
            <div key={p.uid} className="u-stat-card">
              <div className="row spread">
                <strong>{p.name} {p.uid === user.id ? '(You)' : ''}</strong>
                <span className="u-pill primary num">{p.score} pts</span>
              </div>
              <div className="row spread sub" style={{ marginTop: 8, fontSize: 12 }}>
                <span>{p.connected ? 'Online' : 'Connecting…'} · {p.ready ? 'Ready ✓' : 'Not Ready'}</span>
                <span className="num">{p.correct_count} / {room.question_count} correct</span>
              </div>
            </div>
          ))}
          {room.players?.length < 2 && (
            <div className="u-stat-card">
              <div className="u-stat-label">Opponent Slot</div>
              <div className="sub" style={{ marginTop: 6 }}>Waiting for second student to join…</div>
            </div>
          )}
        </div>

        {room.status === 'waiting' ? (
          <section className="sheet">
            <h2 style={{ marginTop: 0 }}>Battle Lobby</h2>
            <p className="sub">
              {room.question_count} questions · {room.difficulty} · {room.time_per_question}s/question · Topics: {(room.topic_names || []).join(', ')}
            </p>
            <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
              <button type="button" className="btn" onClick={copyInvite}>
                <Copy size={15} /> Copy Code ({room.room_code})
              </button>
              <button type="button" className={`btn ${me?.ready ? '' : 'primary'}`} onClick={() => sendReady(!me?.ready)}>
                <Play size={15} /> {me?.ready ? 'Cancel Ready' : 'I am Ready'}
              </button>
            </div>
          </section>
        ) : cq ? (
          <section className="sheet">
            <div className="row spread" style={{ marginBottom: 10 }}>
              <span className="u-pill primary">Question {cq.index + 1} / {cq.total} · {cq.topic_name}</span>
              <span className={`u-pill num ${timeLeft <= 10 ? 'err' : 'warn'}`}>⏱ {timeLeft}s</span>
            </div>
            {cq.chart_svg && <div className="chart" dangerouslySetInnerHTML={{ __html: sanitizeSvg(cq.chart_svg) }} />}
            <p className="q">{cq.text}</p>
            <div className="answers">
              {Object.entries(cq.options || {}).sort().map(([k, v]) => (
                <button
                  key={k}
                  type="button"
                  className="opt"
                  disabled={Boolean(myPick)}
                  aria-pressed={myPick === k}
                  onClick={() => submitAnswer(k)}
                >
                  <b>{k}</b> <span>{v}</span>
                </button>
              ))}
            </div>
            {myPick && <p className="good" style={{ marginTop: 10 }}>Answer {myPick} locked in! Waiting for opponent or timer…</p>}
          </section>
        ) : (
          <section className="sheet"><p className="sub">Loading next question…</p></section>
        )}
      </div>
    );
  }

  // LOBBY / CREATE / JOIN / QUICK MATCH
  return (
    <div>
      <h1 style={{ margin: '0 0 6px', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Swords size={24} /> Live 1 vs 1 Aptitude Battle
      </h1>
      <p className="sub" style={{ marginTop: 0 }}>
        Compete head-to-head in real time with synchronized timers and authoritative server scoring.
      </p>

      <div className="row" style={{ gap: 8, marginBottom: 16, flexWrap: 'wrap' }}>
        <button type="button" className={`btn ${tab === 'create' ? 'primary' : ''}`} onClick={() => setTab('create')}>Create Room</button>
        <button type="button" className={`btn ${tab === 'join' ? 'primary' : ''}`} onClick={() => setTab('join')}>Join Room</button>
        <button type="button" className={`btn ${tab === 'quick' ? 'primary' : ''}`} onClick={() => setTab('quick')}><Zap size={15} /> Quick Match</button>
      </div>

      {tab === 'create' && (
        <form className="sheet" onSubmit={handleCreate}>
          <h2 style={{ marginTop: 0 }}>Create Battle Room</h2>
          <div className="u-grid-4" style={{ marginBottom: 14 }}>
            <label>Questions
              <select className="field" value={qCount} onChange={(e) => setQCount(Number(e.target.value))}>
                {[5, 10, 15, 20, 25].map((n) => <option key={n} value={n}>{n} Questions</option>)}
              </select>
            </label>
            <label>Difficulty
              <select className="field" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </label>
            <label>Time / Question
              <select className="field" value={timePerQ} onChange={(e) => setTimePerQ(Number(e.target.value))}>
                {[30, 45, 60, 90].map((s) => <option key={s} value={s}>{s} seconds</option>)}
              </select>
            </label>
            <label>Visibility
              <select className="field" value={visibility} onChange={(e) => setVisibility(e.target.value)}>
                <option value="private">Private (Code only)</option>
                <option value="public">Public (Quick Match)</option>
              </select>
            </label>
          </div>

          <div style={{ marginBottom: 14 }}>
            <strong style={{ display: 'block', marginBottom: 8 }}>Select Topics ({selectedTopics.length} selected)</strong>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 190, overflowY: 'auto' }}>
              {topics.map(([name], tid) => (
                <button
                  key={tid}
                  type="button"
                  className={`btn ${selectedTopics.includes(tid) ? 'primary' : ''}`}
                  style={{ fontSize: 12, padding: '6px 10px' }}
                  onClick={() => toggleTopic(tid)}
                >
                  {name}
                </button>
              ))}
            </div>
          </div>

          <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Creating…' : 'Create Battle Room'}</button>
        </form>
      )}

      {tab === 'join' && (
        <form className="sheet" onSubmit={handleJoin}>
          <h2 style={{ marginTop: 0 }}>Join Room by Code</h2>
          <div className="row" style={{ gap: 10 }}>
            <input
              className="field"
              style={{ maxWidth: 260, textTransform: 'uppercase' }}
              placeholder="Enter 8-character code..."
              value={joinCode}
              onChange={(e) => setJoinCode(e.target.value)}
              required
            />
            <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Joining…' : 'Join Battle'}</button>
          </div>
        </form>
      )}

      {tab === 'quick' && (
        <section className="sheet">
          <h2 style={{ marginTop: 0 }}>Quick Matchmaking</h2>
          <p className="sub">Matches you with an available student at the same difficulty (never pairs you with yourself or bots).</p>
          <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
            <select className="field" style={{ width: 'auto' }} value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
            <button type="button" className="btn primary" disabled={busy} onClick={handleQuickMatch}>
              <Users size={15} /> {busy ? 'Searching…' : 'Find Opponent'}
            </button>
          </div>
        </section>
      )}

      {history.length > 0 && (
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Recent Battle History</h3>
          <div className="u-table-wrap">
            <table className="u-table">
              <thead>
                <tr><th>Room</th><th>Difficulty</th><th>Score</th><th>Outcome</th><th>Date</th></tr>
              </thead>
              <tbody>
                {history.map((h) => (
                  <tr key={h.room_id}>
                    <td className="num">{h.room_code}</td>
                    <td>{h.difficulty}</td>
                    <td className="num">{h.score} ({h.correct_count}/{h.question_count})</td>
                    <td><span className={`u-pill ${h.outcome === 'win' ? 'good' : h.outcome === 'draw' ? 'warn' : ''}`}>{h.outcome.toUpperCase()}</span></td>
                    <td className="sub">{h.finished_at ? new Date(h.finished_at * 1000).toLocaleDateString() : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
