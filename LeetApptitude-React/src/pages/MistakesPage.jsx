import React, { useEffect, useState } from 'react';
import { BookMarked, Bookmark, Bot, CheckCircle2, Clock, Search } from 'lucide-react';
import { topics } from '../topicsMeta';
import { SkeletonBlock, apiJson } from '../components/SharedUI';

export default function MistakesPage({ onNotify, onAskAI }) {
  const [items, setItems] = useState([]);
  const [topicId, setTopicId] = useState('');
  const [difficulty, setDifficulty] = useState('');
  const [unresolvedOnly, setUnresolvedOnly] = useState(false);
  const [dueOnly, setDueOnly] = useState(false);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [picks, setPicks] = useState({});
  const [retryFeedback, setRetryFeedback] = useState({});
  const [shownSol, setShownSol] = useState({});
  const [notes, setNotes] = useState({});

  const [loadError,setLoadError]=useState("");
  async function loadMistakes() {
    setLoadError(""); setLoading(true);
    try {
      const qs = new URLSearchParams({
        ...(topicId !== '' ? { topic_id: topicId } : {}),
        ...(difficulty ? { difficulty } : {}),
        ...(unresolvedOnly ? { unresolved_only: 'true' } : {}),
        ...(dueOnly ? { due_only: 'true' } : {}),
        ...(search.trim() ? { q: search.trim() } : {}),
      });
      const res = await apiJson(`mistakes?${qs.toString()}`);
      setItems(res.items || []);
    } catch (err) {
      setLoadError(err.message || 'Could not retrieve saved data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const t = setTimeout(loadMistakes, 180);
    return () => clearTimeout(t);
  }, [topicId, difficulty, unresolvedOnly, dueOnly, search]);

  async function retryQuestion(qid) {
    const ans = picks[qid];
    if (!ans) return;
    try {
      const res = await apiJson(`mistakes/${encodeURIComponent(qid)}/retry`, {
        method: 'POST',
        body: { answer: ans, time_spent_ms: 0 },
      });
      setRetryFeedback((prev) => ({
        ...prev,
        [qid]: res.correct
          ? 'Correct! Spaced revision advanced.'
          : `Incorrect. Correct answer is ${res.correct_answer}.`,
      }));
      if (res.correct) {
        onNotify?.('Solved independently! Spaced revision schedule updated.', 'good');
        loadMistakes();
      }
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function toggleReviewed(item) {
    try {
      await apiJson(`mistakes/${encodeURIComponent(item.question_id)}`, {
        method: 'PUT',
        body: { reviewed: !item.reviewed },
      });
      loadMistakes();
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function saveNote(qid) {
    try {
      await apiJson(`mistakes/${encodeURIComponent(qid)}`, {
        method: 'PUT',
        body: { personal_note: notes[qid] ?? '' },
      });
      onNotify?.('Personal note saved.', 'good');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function bookmarkQuestion(qid) {
    try {
      await apiJson('bookmarks', { method: 'POST', body: { question_id: qid } });
      onNotify?.('Saved to Bookmarks.', 'good');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  return (
    <div>
      <h1 style={{ margin: '0 0 6px', display: 'flex', alignItems: 'center', gap: 10 }}>
        <BookMarked size={24} /> Smart Mistake Notebook
      </h1>
      <p className="sub" style={{ marginTop: 0 }}>
        Incorrect answers from Learn, Mock Tests, Daily Questions, Weekly Challenges, and Live Battles are saved here with spaced revision (1, 3, 7, 14, 30 days).
      </p>

      <section className="sheet">
        <div className="row" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div className="row" style={{ flex: 1, minWidth: 200 }}>
            <Search size={16} />
            <input
              className="field"
              placeholder="Search mistakes or notes..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select className="field" style={{ width: 'auto' }} value={topicId} onChange={(e) => setTopicId(e.target.value)}>
            <option value="">All topics</option>
            {topics.map(([name], idx) => <option key={idx} value={String(idx)}>{name}</option>)}
          </select>
          <select className="field" style={{ width: 'auto' }} value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
            <option value="">All difficulties</option>
            <option value="easy">Easy</option>
            <option value="medium">Medium</option>
            <option value="hard">Hard</option>
          </select>
        </div>

        <div className="row" style={{ marginTop: 10, gap: 16, flexWrap: 'wrap' }}>
          <label className="row" style={{ gap: 6, cursor: 'pointer' }}>
            <input type="checkbox" checked={unresolvedOnly} onChange={(e) => setUnresolvedOnly(e.target.checked)} />
            <span>Unresolved only</span>
          </label>
          <label className="row" style={{ gap: 6, cursor: 'pointer' }}>
            <input type="checkbox" checked={dueOnly} onChange={(e) => setDueOnly(e.target.checked)} />
            <span>Due for spaced revision</span>
          </label>
        </div>
      </section>

      {loading ? (
        <SkeletonBlock rows={4} />
      ) : loadError ? <section className="sheet" role="alert">{loadError} <button className="btn" onClick={loadMistakes}>Retry</button></section> : items.length === 0 ? (
        <section className="sheet">
          <p className="sub" style={{ textAlign: 'center', margin: '18px 0' }}>
            No mistakes matching your filters. Keep practicing!
          </p>
        </section>
      ) : (
        items.map((item) => {
          const q = item.question;
          const pick = picks[item.question_id];
          const fb = retryFeedback[item.question_id];
          const show = !!shownSol[item.question_id];
          return (
            <section className="sheet" key={item.question_id}>
              <div className="row spread" style={{ flexWrap: 'wrap', gap: 8 }}>
                <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                  <span className="u-pill primary">{item.topic_name}</span>
                  <span className="u-pill">{item.difficulty}</span>
                  <span className="u-pill warn">Wrong {item.incorrect_count}x · Source: {item.source}</span>
                  {item.due_now && <span className="u-pill err"><Clock size={12} /> Revision Due</span>}
                  {item.resolved_independently && <span className="u-pill good"><CheckCircle2 size={12} /> Resolved</span>}
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <button type="button" className="btn" onClick={() => bookmarkQuestion(item.question_id)} aria-label="Bookmark">
                    <Bookmark size={15} />
                  </button>
                  <button type="button" className="btn" onClick={() => onAskAI?.(item.question_id, item.selected_answer)}>
                    <Bot size={15} /> AptiAI
                  </button>
                  <button type="button" className="btn" onClick={() => toggleReviewed(item)}>
                    {item.reviewed ? 'Reviewed ✓' : 'Mark Reviewed'}
                  </button>
                </div>
              </div>

              <p className="q" style={{ marginTop: 12 }}>{q.text}</p>
              <p className="sub" style={{ margin: '0 0 10px' }}>
                Your previous answer: <strong>{item.selected_answer}</strong> · Attempted {new Date(item.last_attempted_at * 1000).toLocaleDateString()}
              </p>

              <div className="answers">
                {Object.entries(q.options || {}).sort().map(([k, v]) => (
                  <button
                    key={k}
                    type="button"
                    className="opt"
                    aria-pressed={pick === k}
                    onClick={() => setPicks((p) => ({ ...p, [item.question_id]: k }))}
                  >
                    <b>{k}</b> <span>{v}</span>
                  </button>
                ))}
              </div>

              <div className="row" style={{ marginTop: 10, gap: 8, flexWrap: 'wrap' }}>
                <button type="button" className="btn primary" disabled={!pick} onClick={() => retryQuestion(item.question_id)}>
                  Retry Question
                </button>
                <button type="button" className="btn" onClick={() => setShownSol((s) => ({ ...s, [item.question_id]: !s[item.question_id] }))}>
                  {show ? 'Hide Explanation' : 'Show Explanation'}
                </button>
                {fb && <span className={fb.startsWith('Correct') ? 'good' : 'warn'}>{fb}</span>}
              </div>

              {show && (
                <div className="work working" style={{ marginTop: 12 }}>
                  <strong>Answer · {q.correct_answer} — {q.options?.[q.correct_answer]}</strong>
                  {q.formula && <p style={{ margin: '6px 0' }}><em>Formula:</em> {q.formula}</p>}
                  {(q.book_solution || [q.solution]).filter(Boolean).map((line, idx) => (
                    <p key={idx} style={{ margin: '4px 0' }}>{line}</p>
                  ))}
                </div>
              )}

              <div className="row" style={{ marginTop: 12, gap: 8 }}>
                <input
                  className="field"
                  style={{ flex: 1 }}
                  placeholder="Add personal revision note..."
                  value={notes[item.question_id] ?? item.personal_note ?? ''}
                  onChange={(e) => setNotes((n) => ({ ...n, [item.question_id]: e.target.value }))}
                />
                <button type="button" className="btn" onClick={() => saveNote(item.question_id)}>Save Note</button>
              </div>
            </section>
          );
        })
      )}
    </div>
  );
}
