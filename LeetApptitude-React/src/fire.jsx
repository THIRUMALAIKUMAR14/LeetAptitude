import React, { useEffect, useState } from 'react';
import { ArrowLeft, CheckCircle2, ChevronRight, X } from 'lucide-react';
import { CHARTS, topics } from './bank';
import { Game } from './game';

export function FireModal({ lookup, onSolvedChange, onClose }) {
  const g = React.useContext(Game);
  const [activeId, setActiveId] = useState(null);
  const [pick, setPick] = useState('');
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const items = (g?.fire_items || [])
    .map((id) => ({ id, r: lookup.get(id) }))
    .filter((item) => item.r);
  const solvedSet = new Set(g?.fire_solved || []);
  const streak = g?.fire_streak ?? 0;
  const activeItem = activeId ? items.find((item) => item.id === activeId) : null;

  async function submitAnswer() {
    if (!activeItem || !pick || busy) return;
    setBusy(true);
    setFeedback(null);
    try {
      const res = await fetch('/api/fire/answer', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: activeItem.id, answer: pick }),
      });
      const data = await res.json();
      if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Could not check answer.');
      onSolvedChange(data.fire_solved, data.fire_streak);
      if (data.correct) {
        setFeedback({
          ok: true,
          text: data.completed
            ? 'Correct! All 3 solved today — daily streak updated.'
            : 'Correct! Question marked as solved.',
        });
      } else {
        setFeedback({ ok: false, text: 'Incorrect. Try another answer.' });
      }
    } catch (e) {
      setFeedback({ ok: false, text: e.message || 'Could not submit answer.' });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="profile-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <section
        className="profile-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="fire-title"
      >
        <div className="profile-head">
          <div>
            <h2 id="fire-title">🔥 Daily Streak · <span className="num">{streak}</span> {streak === 1 ? 'day' : 'days'}</h2>
            <p className="sub num" style={{ margin: 0 }}>{solvedSet.size} of 3 solved today</p>
          </div>
          <button
            type="button"
            className="profile-close"
            aria-label="Close daily streak"
            onClick={onClose}
          >
            <X size={18} strokeWidth={1.75} />
          </button>
        </div>

        <progress className="thin-bar" max="3" value={solvedSet.size} />

        {activeItem ? (
          <div style={{ marginTop: 14 }}>
            <button
              type="button"
              className="btn btn-pill-sm"
              onClick={() => {
                setActiveId(null);
                setPick('');
                setFeedback(null);
              }}
            >
              <ArrowLeft size={15} strokeWidth={1.75} />
              <span>Back to 3 questions</span>
            </button>
            <p className="sub" style={{ margin: '12px 0 8px' }}>
              {topics[activeItem.r.c][0]} · Set {activeItem.r.s + 1} · Q{activeItem.r.n}
            </p>
            <div className="glass-card" style={{ padding: 18, marginBottom: 0 }}>
              {activeItem.r.d.context && (
                <div className="chart" dangerouslySetInnerHTML={{ __html: CHARTS[activeItem.r.d.context] }} />
              )}
              <p className="q" style={{ marginTop: 0 }}>{activeItem.r.d.text}</p>
              <div className="answers">
                {Object.entries(activeItem.r.d.options)
                  .sort()
                  .map(([k, v]) => (
                    <button
                      type="button"
                      key={k}
                      className="opt"
                      aria-pressed={pick === k}
                      onClick={() => {
                        setPick(k);
                        setFeedback(null);
                      }}
                    >
                      <b>{k}</b> <span>{v}</span>
                    </button>
                  ))}
              </div>
              <button
                type="button"
                className="btn primary"
                disabled={!pick || busy}
                onClick={submitAnswer}
              >
                Submit answer
              </button>
              {feedback && (
                <p role="status" className={feedback.ok ? 'good' : 'warn'} style={{ marginTop: 10 }}>
                  {feedback.text}
                </p>
              )}
            </div>
          </div>
        ) : (
          <div className="fire-list">
            {solvedSet.size === 3 && (
              <p className="good" style={{ margin: '4px 0' }}>
                All 3 questions solved today! A new set arrives at midnight IST.
              </p>
            )}
            {items.map(({ id, r }, idx) => {
              const solved = solvedSet.has(id);
              return (
                <button
                  type="button"
                  key={id}
                  className={`fire-item ${solved ? 'is-solved' : ''}`}
                  onClick={() => {
                    setActiveId(id);
                    setPick('');
                    setFeedback(null);
                  }}
                >
                  <span>
                    <strong>Question {idx + 1}</strong>
                    <small>{topics[r.c][0]}</small>
                  </span>
                  <span className="fire-status row">
                    {solved ? <><CheckCircle2 size={16} strokeWidth={2} /> Solved</> : <>Solve <ChevronRight size={16} strokeWidth={1.75} /></>}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
