import React, { useEffect, useState } from 'react';
import { Bookmark, Bot, FolderPlus, Pencil, Search, Trash2 } from 'lucide-react';
import { topics } from '../topicsMeta';
import { SkeletonBlock, apiJson } from '../components/SharedUI';

export default function BookmarksPage({ onNotify, onAskAI }) {
  const [collections, setCollections] = useState([]);
  const [items, setItems] = useState([]);
  const [activeCol, setActiveCol] = useState('');
  const [topicId, setTopicId] = useState('');
  const [difficulty, setDifficulty] = useState('');
  const [search, setSearch] = useState('');
  const [newColName, setNewColName] = useState('');
  const [loading, setLoading] = useState(true);
  const [revealed, setRevealed] = useState({});
  const [picks, setPicks] = useState({});
  const [editingNote, setEditingNote] = useState({});

  const [loadError,setLoadError]=useState("");
  async function loadAll() {
    setLoadError(""); setLoading(true);
    try {
      const [cols, bms] = await Promise.all([
        apiJson('bookmark-collections'),
        apiJson(
          `bookmarks?${new URLSearchParams({
            ...(activeCol ? { collection_id: activeCol } : {}),
            ...(topicId !== '' ? { topic_id: topicId } : {}),
            ...(difficulty ? { difficulty } : {}),
            ...(search.trim() ? { q: search.trim() } : {}),
          }).toString()}`
        ),
      ]);
      setCollections(cols || []);
      setItems(bms.items || []);
    } catch (err) {
      setLoadError(err.message || 'Could not retrieve saved data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const t = setTimeout(loadAll, 180);
    return () => clearTimeout(t);
  }, [activeCol, topicId, difficulty, search]);

  async function createCol(e) {
    e.preventDefault();
    if (!newColName.trim()) return;
    try {
      await apiJson('bookmark-collections', { method: 'POST', body: { name: newColName.trim() } });
      setNewColName('');
      onNotify?.('Collection created.', 'good');
      loadAll();
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function renameCol(col) {
    const next = window.prompt('Rename collection:', col.name);
    if (!next || !next.trim() || next.trim() === col.name) return;
    try {
      await apiJson(`bookmark-collections/${col.id}`, { method: 'PUT', body: { name: next.trim() } });
      onNotify?.('Collection renamed.', 'good');
      loadAll();
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function removeBookmark(qid) {
    try {
      await apiJson(`bookmarks/${encodeURIComponent(qid)}`, { method: 'DELETE' });
      setItems((prev) => prev.filter((x) => x.question_id !== qid));
      onNotify?.('Bookmark removed.', 'good');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function saveNote(qid) {
    try {
      await apiJson(`bookmarks/${encodeURIComponent(qid)}`, {
        method: 'PUT',
        body: { note: editingNote[qid] ?? '' },
      });
      onNotify?.('Personal note saved.', 'good');
      loadAll();
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 16 }}>
        <div>
          <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 10 }}>
            <Bookmark size={24} /> Bookmarks & Collections
          </h1>
          <p className="sub" style={{ margin: '4px 0 0' }}>
            Organize important questions, add personal notes, and reattempt anytime.
          </p>
        </div>
      </div>

      <section className="sheet">
        <div className="row" style={{ flexWrap: 'wrap', gap: 10 }}>
          <form onSubmit={createCol} className="row" style={{ gap: 8 }}>
            <input
              className="field"
              style={{ width: 200 }}
              placeholder="New collection name..."
              value={newColName}
              onChange={(e) => setNewColName(e.target.value)}
            />
            <button type="submit" className="btn primary"><FolderPlus size={15} /> Create</button>
          </form>
        </div>

        <div className="row" style={{ flexWrap: 'wrap', gap: 8, marginTop: 12 }}>
          <button
            type="button"
            className={`btn ${activeCol === '' ? 'primary' : ''}`}
            onClick={() => setActiveCol('')}
          >
            All Saved
          </button>
          {collections.map((c) => (
            <div key={c.id} className="row" style={{ gap: 4 }}>
              <button
                type="button"
                className={`btn ${String(activeCol) === String(c.id) ? 'primary' : ''}`}
                onClick={() => setActiveCol(String(c.id))}
              >
                {c.name} ({c.count})
              </button>
              <button type="button" className="btn" style={{ padding: '8px' }} onClick={() => renameCol(c)} aria-label={`Rename ${c.name}`}>
                <Pencil size={13} />
              </button>
            </div>
          ))}
        </div>

        <div className="row" style={{ flexWrap: 'wrap', gap: 10, marginTop: 14 }}>
          <div className="row" style={{ flex: 1, minWidth: 200 }}>
            <Search size={16} />
            <input
              className="field"
              placeholder="Search saved questions or notes..."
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
      </section>

      {loading ? (
        <SkeletonBlock rows={4} />
      ) : loadError ? <section className="sheet" role="alert">{loadError} <button className="btn" onClick={loadAll}>Retry</button></section> : items.length === 0 ? (
        <section className="sheet">
          <p className="sub" style={{ textAlign: 'center', margin: '18px 0' }}>
            No bookmarked questions match your filter. Use the Bookmark icon while solving in Learn to save questions here.
          </p>
        </section>
      ) : (
        items.map((item) => {
          const q = item.question;
          const pick = picks[item.question_id];
          const isShown = !!revealed[item.question_id];
          return (
            <section className="sheet" key={item.question_id}>
              <div className="row spread">
                <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <span className="u-pill primary">{item.topic_name}</span>
                  <span className="u-pill">{item.difficulty}</span>
                  <span className="u-pill">{item.collection_name}</span>
                </div>
                <div className="row" style={{ gap: 8 }}>
                  <button type="button" className="btn" onClick={() => onAskAI?.(item.question_id, pick || '')}>
                    <Bot size={15} /> AptiAI
                  </button>
                  <button type="button" className="btn" onClick={() => removeBookmark(item.question_id)} aria-label="Remove bookmark">
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>

              <p className="q" style={{ marginTop: 12 }}>{q.text}</p>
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

              <div className="row" style={{ marginTop: 10 }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setRevealed((r) => ({ ...r, [item.question_id]: !r[item.question_id] }))}
                >
                  {isShown ? 'Hide Solution' : 'Check & Show Solution'}
                </button>
                {pick && (
                  <span className={pick === q.correct_answer ? 'good' : 'warn'}>
                    {pick === q.correct_answer ? 'Correct!' : `Selected ${pick} · Answer is ${q.correct_answer}`}
                  </span>
                )}
              </div>

              {isShown && (
                <div className="work working" style={{ marginTop: 12 }}>
                  <strong>Answer · {q.correct_answer} — {q.options?.[q.correct_answer]}</strong>
                  {(q.book_solution || [q.solution]).filter(Boolean).map((line, idx) => (
                    <p key={idx} style={{ margin: '6px 0 0' }}>{line}</p>
                  ))}
                </div>
              )}

              <div className="row" style={{ marginTop: 12, gap: 8 }}>
                <input
                  className="field"
                  style={{ flex: 1 }}
                  placeholder="Add personal note..."
                  value={editingNote[item.question_id] ?? item.note ?? ''}
                  onChange={(e) => setEditingNote((n) => ({ ...n, [item.question_id]: e.target.value }))}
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
