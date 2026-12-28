import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, MessageSquare, RefreshCw, Send } from 'lucide-react';
import { getCookie } from './webauthn';

function makeClientId() {
  return '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
    (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16)
  );
}

const FEEDBACK_CATEGORIES = [
  'Bug Report',
  'Question Error',
  'Feature Request',
  'General Suggestion',
  'Account Issue',
];

export function Feedback({ selectedThreadId, onSubmitted }) {
  const [message, setMessage] = useState('');
  const [category, setCategory] = useState('General Suggestion');
  const [status, notify] = useState('');
  const [busy, lock] = useState(false);
  const [clientId, setClientId] = useState(makeClientId);
  const [threads, setThreads] = useState(null);
  const [loadError, setLoadError] = useState('');
  const threadRefs = useRef(new Map());

  async function loadMine() {
    try {
      const r = await fetch('/api/feedback/mine');
      if (!r.ok) throw Error();
      setThreads(await r.json());
      setLoadError('');
    } catch {
      setLoadError('Could not load your feedback.');
    }
  }

  useEffect(() => {
    loadMine();
  }, [selectedThreadId]);

  useEffect(() => {
    if (!selectedThreadId || !threads) return;
    const el = threadRefs.current.get(Number(selectedThreadId));
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [selectedThreadId, threads]);

  async function submit(e) {
    e.preventDefault();
    if (busy || !message.trim()) return;
    lock(true);
    try {
      const headers = { 'Content-Type': 'application/json' };
      const csrf = getCookie('leet_csrf');
      if (csrf) headers['X-CSRF-Token'] = csrf;
      const r = await fetch('/api/feedback', {
        method: 'POST',
        headers,
        body: JSON.stringify({ message, category, client_id: clientId }),
      });
      if (!r.ok) throw Error();
      setMessage('');
      setClientId(makeClientId());
      notify('Sent to the admin inbox.');
      await loadMine();
      onSubmitted?.();
    } catch {
      notify('Could not send feedback. Please try again.');
    } finally {
      lock(false);
    }
  }

  return (
    <>
      <button type="button" className="back" data-action="go:home">
        <ArrowLeft size={16} strokeWidth={1.75} /> Home
      </button>
      <h1>Feedback</h1>
      <form className="sheet feedback" onSubmit={submit}>
        <label>
          Category
          <select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
            {FEEDBACK_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label>
          Your message
          <textarea
            className="field"
            rows="5"
            required
            maxLength={5000}
            placeholder="Share a suggestion, report an issue, or ask a question…"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
          />
        </label>
        <div className="row">
          <button className="btn primary" disabled={busy || !message.trim()}>
            <Send size={15} strokeWidth={1.75} /> Send feedback
          </button>
          {status && <span role="status" className="good">{status}</span>}
        </div>
      </form>

      <section className="sheet">
        <div className="row spread">
          <div className="row" style={{ gap: 8 }}>
            <MessageSquare size={20} strokeWidth={1.75} aria-hidden="true" />
            <h2 style={{ margin: 0 }}>My Feedback</h2>
          </div>
          <button type="button" className="btn btn-pill-sm" onClick={loadMine}>
            <RefreshCw size={14} strokeWidth={1.75} /> Refresh
          </button>
        </div>
        {loadError ? (
          <p className="warn" role="alert">{loadError}</p>
        ) : threads === null ? (
          <p className="sub">Loading…</p>
        ) : threads.length === 0 ? (
          <p className="sub">You have not submitted any feedback yet.</p>
        ) : (
          <div className="thread-list">
            {threads.map((t) => {
              const active = Number(selectedThreadId) === t.id;
              return (
                <article
                  key={t.id}
                  ref={(el) => {
                    if (el) threadRefs.current.set(t.id, el);
                    else threadRefs.current.delete(t.id);
                  }}
                  className={`thread-card${active ? ' is-highlighted' : ''}`}
                >
                  <div className="thread-meta">
                    <strong>Submitted</strong> · <time>{new Date(t.time * 1000).toLocaleString()}</time>
                  </div>
                  <p className="thread-text">{t.message}</p>
                  {t.replies.length > 0 && (
                    <div className="reply-list">
                      {t.replies.map((rep) => (
                        <div key={rep.id} className="reply-item">
                          <div className="thread-meta">
                            <strong>Admin reply</strong> · <time>{new Date(rep.time * 1000).toLocaleString()}</time>
                          </div>
                          <p className="thread-text">{rep.message}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </>
  );
}

export function Inbox({ selectedThreadId, onReplied }) {
  const [rows, setRows] = useState(null);
  const [error, notify] = useState('');
  const [drafts, setDrafts] = useState({});
  const [replyClientIds, setReplyClientIds] = useState({});
  const [busyId, setBusyId] = useState(null);
  const [replyErrors, setReplyErrors] = useState({});
  const threadRefs = useRef(new Map());

  async function load() {
    try {
      const r = await fetch('/api/admin/feedback');
      if (!r.ok) throw Error();
      setRows(await r.json());
      notify('');
    } catch {
      notify('Could not load the inbox.');
    }
  }

  useEffect(() => {
    load();
  }, [selectedThreadId]);

  useEffect(() => {
    if (!selectedThreadId || !rows) return;
    const el = threadRefs.current.get(Number(selectedThreadId));
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [selectedThreadId, rows]);

  async function sendReply(e, fid) {
    e.preventDefault();
    const text = (drafts[fid] || '').trim();
    if (!text || busyId === fid) return;
    const cid = replyClientIds[fid] || makeClientId();
    if (!replyClientIds[fid]) setReplyClientIds((prev) => ({ ...prev, [fid]: cid }));
    setBusyId(fid);
    setReplyErrors((prev) => ({ ...prev, [fid]: '' }));
    try {
      const headers = { 'Content-Type': 'application/json' };
      const csrf = getCookie('leet_csrf');
      if (csrf) headers['X-CSRF-Token'] = csrf;
      const r = await fetch(`/api/admin/feedback/${fid}/reply`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ message: text, client_id: cid }),
      });
      if (!r.ok) {
        let msg = `Reply failed (HTTP ${r.status}).`;
        try {
          const err = await r.json();
          if (typeof err.detail === 'string') msg = err.detail;
        } catch {}
        throw Error(msg);
      }
      setDrafts((prev) => ({ ...prev, [fid]: '' }));
      setReplyClientIds((prev) => ({ ...prev, [fid]: makeClientId() }));
      await load();
      onReplied?.();
    } catch (err) {
      setReplyErrors((prev) => ({ ...prev, [fid]: err?.message || 'Could not send reply. Please try again.' }));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <>
      <h1>Admin · Feedback inbox</h1>
      <section className="sheet">
        <div className="row spread">
          <p role="status" className="sub" style={{ margin: 0 }}>
            {error || (rows === null ? 'Loading…' : rows.length === 0 ? 'Your inbox is empty.' : `${rows.length} message${rows.length === 1 ? '' : 's'}`)}
          </p>
          <button type="button" className="btn btn-pill-sm" onClick={load}>
            <RefreshCw size={14} strokeWidth={1.75} /> Refresh inbox
          </button>
        </div>

        <div className="thread-list">
          {rows?.map((r) => {
            const active = Number(selectedThreadId) === r.id;
            return (
              <article
                key={r.id}
                ref={(el) => {
                  if (el) threadRefs.current.set(r.id, el);
                  else threadRefs.current.delete(r.id);
                }}
                className={`thread-card${active ? ' is-highlighted' : ''}`}
              >
                <div className="thread-meta">
                  <strong>{r.name ? `${r.name} (${r.email})` : r.email}</strong> ·{' '}
                  <time>{new Date(r.time * 1000).toLocaleString()}</time>
                </div>
                <p className="thread-text">{r.message}</p>

                {r.replies?.length > 0 && (
                  <div className="reply-list">
                    {r.replies.map((rep) => (
                      <div key={rep.id} className="reply-item">
                        <div className="thread-meta">
                          <strong>Admin reply</strong> · <time>{new Date(rep.time * 1000).toLocaleString()}</time>
                        </div>
                        <p className="thread-text">{rep.message}</p>
                      </div>
                    ))}
                  </div>
                )}

                <form className="reply-form" onSubmit={(e) => sendReply(e, r.id)}>
                  <textarea
                    className="field"
                    rows="2"
                    maxLength={5000}
                    placeholder="Write a reply to this student…"
                    value={drafts[r.id] || ''}
                    onChange={(e) => setDrafts((prev) => ({ ...prev, [r.id]: e.target.value }))}
                  />
                  <div className="row">
                    <button
                      className="btn primary btn-pill-sm"
                      disabled={busyId === r.id || !(drafts[r.id] || '').trim()}
                    >
                      <Send size={14} strokeWidth={1.75} /> Reply
                    </button>
                    {replyErrors[r.id] && <span className="warn" role="alert">{replyErrors[r.id]}</span>}
                  </div>
                </form>
              </article>
            );
          })}
        </div>
      </section>
    </>
  );
}
