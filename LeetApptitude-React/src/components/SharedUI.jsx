import React, { useEffect, useState } from 'react';
import katex from 'katex';
import 'katex/dist/katex.min.css';
import { AlertTriangle, CheckCircle2, Flag, Info, X } from 'lucide-react';
import { getCookie } from '../webauthn';
import { sanitizeKatex } from '../utils/sanitize';

export async function apiJson(path, { method = 'GET', body, timeoutMs = 15000 } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  const headers = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (method !== 'GET' && method !== 'HEAD') {
    const csrf = getCookie('leet_csrf');
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  try {
    const res = await fetch('/api/' + path.replace(/^\/+/, ''), {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = null;
    }
    if (!res.ok) {
      if(res.status===404 && data?.detail==='Not Found') throw new Error('Service unavailable. Check that the updated LeetApptitude server is running.');
      const msg =
        typeof data?.detail === 'string'
          ? data.detail
          : text && text.length < 220
            ? text
            : `Request failed (HTTP ${res.status}).`;
      throw new Error(msg);
    }
    if (data === null && text) throw new Error('Unexpected server response. Restart LeetApptitude from the updated folder.');
    return data ?? {};
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw new Error('Request timed out. Please check your connection and retry.');
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export function applyTheme(theme = 'system', reducedMotion = false) {
  try {
    localStorage.setItem('leet_theme', theme);
    localStorage.setItem('leet_reduced_motion', reducedMotion ? '1' : '0');
  } catch {
    // ignore storage errors
  }
  const dark =
    theme === 'dark' ||
    (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
  document.documentElement.classList.toggle('reduced-motion', Boolean(reducedMotion));
}

const SYMBOLS = [
  { ch: '∑', top: '12%', left: '6%', size: 32, delay: '0s' },
  { ch: 'π', top: '24%', left: '88%', size: 28, delay: '2s' },
  { ch: '√', top: '58%', left: '92%', size: 30, delay: '4s' },
  { ch: '∞', top: '76%', left: '8%', size: 34, delay: '1s' },
  { ch: '%', top: '42%', left: '4%', size: 24, delay: '3s' },
  { ch: 'Δ', top: '82%', left: '84%', size: 26, delay: '5s' },
];

export function FloatingMathLayer() {
  return (
    <div className="math-float-layer" aria-hidden="true">
      {SYMBOLS.map((s, i) => (
        <span
          key={i}
          className="math-sym"
          style={{ top: s.top, left: s.left, fontSize: s.size, animationDelay: s.delay }}
        >
          {s.ch}
        </span>
      ))}
    </div>
  );
}

export function AnimatedProgressRing({ value = 0, size = 76, stroke = 7, label }) {
  const pct = Math.max(0, Math.min(100, Number(value) || 0));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const offset = c - (pct / 100) * c;
  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-label={label || `${pct}%`}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--u-border)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="var(--u-primary)"
          strokeWidth={stroke}
          strokeDasharray={c}
          strokeDashoffset={offset}
          strokeLinecap="round"
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
          style={{ transition: 'stroke-dashoffset 0.5s ease' }}
        />
        <text
          x="50%"
          y="53%"
          textAnchor="middle"
          fontSize="14"
          fontWeight="700"
          fill="var(--u-text)"
        >
          {Math.round(pct)}%
        </text>
      </svg>
    </div>
  );
}

export function SkeletonBlock({ rows = 3 }) {
  return (
    <section className="sheet" aria-busy="true" aria-label="Loading">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {Array.from({ length: rows }).map((_, i) => (
          <div
            key={i}
            className="u-skeleton"
            style={{ width: i === 0 ? '45%' : i === rows - 1 ? '70%' : '100%', height: i === 0 ? 24 : 16 }}
          />
        ))}
      </div>
    </section>
  );
}

export function ToastStack({ toasts, onDismiss }) {
  if (!toasts?.length) return null;
  return (
    <div className="u-toast-stack" role="region" aria-label="Notifications">
      {toasts.map((t) => (
        <div key={t.id} className={`u-toast ${t.kind || 'good'}`}>
          {t.kind === 'err' ? (
            <AlertTriangle size={16} color="var(--u-error)" />
          ) : t.kind === 'warn' ? (
            <Info size={16} color="var(--u-warning)" />
          ) : (
            <CheckCircle2 size={16} color="var(--u-success)" />
          )}
          <span style={{ flex: 1 }}>{t.message}</span>
          <button
            type="button"
            className="pw-eye"
            style={{ position: 'static', transform: 'none' }}
            onClick={() => onDismiss(t.id)}
            aria-label="Dismiss notification"
          >
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = 'Confirm', danger = false, onConfirm, onCancel }) {
  if (!open) return null;
  return (
    <div className="u-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <div className="u-modal-card">
        <h3 id="confirm-title" style={{ marginTop: 0 }}>{title}</h3>
        <p className="sub">{message}</p>
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 16 }}>
          <button type="button" className="btn" onClick={onCancel}>Cancel</button>
          <button
            type="button"
            className={`btn ${danger ? '' : 'primary'}`}
            style={danger ? { background: 'var(--u-error)', color: '#fff', borderColor: 'transparent' } : undefined}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

export function MathText({ text }) {
  if (!text) return null;
  const parts = String(text).split(/(\$[^$\n]+\$)/g);
  return (
    <>
      {parts.map((part, idx) => {
        if (part.startsWith('$') && part.endsWith('$') && part.length > 2) {
          const expr = part.slice(1, -1);
          try {
            const html = katex.renderToString(expr, { throwOnError: false, displayMode: false });
            return <span key={idx} dangerouslySetInnerHTML={{ __html: sanitizeKatex(html) }} />;
          } catch {
            return <code key={idx}>{expr}</code>;
          }
        }
        return <span key={idx}>{part}</span>;
      })}
    </>
  );
}

const REPORT_CATEGORIES = [
  'Incorrect question',
  'Missing information',
  'Incorrect options',
  'Incorrect answer',
  'Incorrect explanation',
  'Formatting problem',
];

export function ReportQuestionModal({ questionId, open, onClose, onNotify }) {
  const [category, setCategory] = useState(REPORT_CATEGORIES[0]);
  const [description, setDescription] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (open) {
      setErr('');
      setDescription('');
    }
  }, [open, questionId]);

  if (!open || !questionId) return null;

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setErr('');
    try {
      await apiJson(`questions/${encodeURIComponent(questionId)}/report`, {
        method: 'POST',
        body: { category, description },
      });
      onNotify?.('Question report submitted for admin review.', 'good');
      onClose();
    } catch (error) {
      setErr(error.message || 'Could not submit report.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="u-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="rep-q-title">
      <form className="u-modal-card" onSubmit={submit}>
        <div className="row spread">
          <h3 id="rep-q-title" style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Flag size={18} /> Report Question ({questionId})
          </h3>
          <button type="button" className="btn" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <label style={{ display: 'block', marginTop: 14 }}>
          Issue Category
          <select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
            {REPORT_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label style={{ display: 'block', marginTop: 12 }}>
          Details (optional)
          <textarea
            className="field"
            rows={3}
            maxLength={2000}
            placeholder="Describe the issue clearly..."
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        {err && <p className="warn" role="status">{err}</p>}
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 14 }}>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Submitting…' : 'Submit Report'}</button>
        </div>
      </form>
    </div>
  );
}
