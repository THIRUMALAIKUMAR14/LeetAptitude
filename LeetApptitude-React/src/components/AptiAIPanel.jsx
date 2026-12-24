import React, { useState } from 'react';
import {
  Bot,
  Check,
  Copy,
  Flag,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
} from 'lucide-react';
import { MathText, apiJson } from './SharedUI';

const MODES = [
  ['explain', 'Explain this question'],
  ['simple_english', 'Simple English'],
  ['tamil', 'Tamil'],
  ['tanglish', 'Tanglish'],
  ['hint', 'Give me a hint'],
  ['shortcut', 'Shortcut method'],
  ['formula', 'Explain the formula'],
  ['mistake', 'Explain my mistake'],
  ['similar_example', 'Similar example'],
  ['beginner', 'Beginner mode'],
  ['alternative', 'Alternative method'],
];

const LANGUAGES = [
  ['english', 'English'],
  ['tamil', 'தமிழ் (Tamil)'],
  ['tanglish', 'Tanglish'],
];

const VALIDATION_BADGES = {
  DETERMINISTICALLY_VERIFIED: { label: 'Verified Math', cls: 'good' },
  ADMIN_APPROVED: { label: 'Admin Approved', cls: 'good' },
  ANSWER_MATCH_ONLY: { label: 'Answer Matched', cls: 'primary' },
  NEEDS_REVIEW: { label: 'Pending Review', cls: 'warn' },
  CONFLICTING_ANSWER: { label: 'Flagged for Review', cls: 'warn' },
  REJECTED: { label: 'Flagged', cls: 'warn' },
};

function safeStudentError(msg) {
  if (!msg) return 'AI assistance is temporarily unavailable. You can continue with the original solution.';
  const lower = String(msg).toLowerCase();
  if (lower.includes('battle') || lower.includes('weekly') || lower.includes('assessment') || lower.includes('disabled')) {
    return msg;
  }
  if (lower.includes('429') || lower.includes('500') || lower.includes('api key') || lower.includes('json') || lower.includes('traceback')) {
    return 'AI assistance is temporarily unavailable. You can continue with the original solution.';
  }
  return msg;
}

export function AptiAIPanel({ questionId, selectedAnswer = '', source = 'learn', open, onClose }) {
  const [mode, setMode] = useState('explain');
  const [language, setLanguage] = useState('english');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [feedbackSent, setFeedbackSent] = useState(null);
  const [reportOpen, setReportOpen] = useState(false);
  const [reportReason, setReportReason] = useState('');
  const [reportMsg, setReportMsg] = useState('');

  if (!open) return null;

  async function ask(selectedMode = mode, selectedLang = language, forceRefresh = false) {
    if (!questionId) return;
    const effLang = selectedMode === 'tamil' ? 'tamil' : selectedMode === 'tanglish' ? 'tanglish' : selectedLang;
    setMode(selectedMode);
    setLanguage(effLang);
    setLoading(true);
    setError('');
    setCopied(false);
    setFeedbackSent(null);
    setReportMsg('');
    try {
      const data = await apiJson('ai/explain', {
        method: 'POST',
        timeoutMs: 95000,
        body: {
          question_id: questionId,
          mode: selectedMode,
          language: effLang,
          selected_answer: selectedAnswer || '',
          source,
          force_refresh: forceRefresh,
        },
      });
      setResult(data);
    } catch (err) {
      setError(safeStudentError(err.message));
    } finally {
      setLoading(false);
    }
  }

  async function copyExplanation() {
    const text = result?.explanation || (result?.verified_solution || []).join('\n');
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // clipboard unavailable
    }
  }

  async function sendFeedback(helpful) {
    if (!result) return;
    try {
      await apiJson('ai/feedback', {
        method: 'POST',
        body: {
          explanation_id: result.explanation_id || null,
          question_id: questionId,
          mode,
          language,
          helpful,
        },
      });
      setFeedbackSent(helpful ? 'up' : 'down');
    } catch {
      // ignore non-critical feedback error
    }
  }

  async function submitReport(e) {
    e.preventDefault();
    if (!reportReason.trim()) return;
    try {
      await apiJson('ai/report', {
        method: 'POST',
        body: {
          explanation_id: result?.explanation_id || null,
          question_id: questionId,
          mode,
          language,
          reason: reportReason.trim(),
        },
      });
      setReportMsg('Thank you. This explanation has been reported for review.');
      setReportReason('');
      setReportOpen(false);
    } catch (err) {
      setReportMsg(safeStudentError(err.message));
    }
  }

  const badge = result
    ? VALIDATION_BADGES[result.validation_status] || { label: 'Solution', cls: 'primary' }
    : null;

  return (
    <div className="u-drawer-backdrop" role="dialog" aria-modal="true" aria-label="AptiAI Tutor">
      <div className="u-drawer">
        <div className="row spread">
          <div className="row" style={{ gap: 10 }}>
            <span className="u-pill primary"><Bot size={15} /> AptiAI Tutor</span>
            <span className="sub">Q: {questionId}</span>
          </div>
          <button type="button" className="btn" onClick={onClose} aria-label="Close AptiAI"><X size={16} /></button>
        </div>

        <p className="sub" style={{ margin: 0 }}>
          Choose a tutoring mode and language. Verified explanations are grounded in the question and formula bank.
        </p>

        <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className="sub" style={{ fontSize: 12 }}>Language:</span>
          {LANGUAGES.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`btn ${language === key ? 'primary' : ''}`}
              style={{ fontSize: 12, padding: '4px 10px' }}
              disabled={loading}
              onClick={() => setLanguage(key)}
            >
              {label}
            </button>
          ))}
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {MODES.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`btn ${mode === key && result ? 'primary' : ''}`}
              style={{ fontSize: 12, padding: '6px 10px' }}
              disabled={loading}
              onClick={() => ask(key, language)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="row" style={{ gap: 8 }}>
          <button
            type="button"
            className="btn primary"
            style={{ flex: 1 }}
            disabled={loading || !questionId}
            onClick={() => ask(mode, language)}
          >
            <Sparkles size={15} /> {loading ? 'Preparing explanation…' : 'Generate Explanation'}
          </button>
          {result && (
            <button
              type="button"
              className="btn"
              disabled={loading}
              onClick={() => ask(mode, language, true)}
              title="Retry explanation"
              aria-label="Retry explanation"
            >
              <RefreshCw size={15} />
            </button>
          )}
        </div>

        {error && <p className="warn" role="status">{error}</p>}

        {result && (
          <div className="sheet" style={{ margin: 0, padding: 14 }}>
            <div className="row spread" style={{ marginBottom: 8, flexWrap: 'wrap', gap: 6 }}>
              <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                <span className={`u-pill ${result.ai_generated ? 'primary' : 'warn'}`}>
                  {result.ai_generated
                    ? `AI Tutor (${result.provider === 'ollama' ? 'Local Qwen3' : result.provider})`
                    : 'Original Verified Solution'}
                </span>
                {badge && (
                  <span className={`u-pill ${badge.cls}`} style={{ fontSize: 11 }}>
                    <ShieldCheck size={12} /> {badge.label}
                  </span>
                )}
              </div>
              <div className="row" style={{ gap: 6 }}>
                {result.cached && <span className="sub" style={{ fontSize: 11 }}>Cached</span>}
                <button
                  type="button"
                  className="btn"
                  style={{ fontSize: 11, padding: '4px 8px' }}
                  onClick={copyExplanation}
                >
                  {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? 'Copied' : 'Copy'}
                </button>
              </div>
            </div>

            {result.message && <p className="sub" style={{ marginTop: 0 }}>{result.message}</p>}

            {result.explanation && (
              <div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.6, fontSize: 14 }}>
                <MathText text={result.explanation} />
              </div>
            )}

            {!result.ai_generated && (
              <>
                {result.hint && (
                  <div style={{ marginTop: 8 }}>
                    <strong>Hint</strong>
                    <p style={{ margin: '4px 0' }}><MathText text={result.hint} /></p>
                  </div>
                )}
                {result.formulas?.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <strong>Formulas</strong>
                    <ul style={{ margin: '4px 0', paddingLeft: 18 }}>
                      {result.formulas.map((f, i) => <li key={i}><MathText text={f} /></li>)}
                    </ul>
                  </div>
                )}
                {result.verified_solution?.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <strong>Worked Solution</strong>
                    {result.verified_solution.map((line, i) => (
                      <p key={i} style={{ margin: '4px 0' }}><MathText text={line} /></p>
                    ))}
                  </div>
                )}
              </>
            )}

            {result.official_answer && mode !== 'hint' && (
              <p style={{ marginTop: 10, marginBottom: 0 }}>
                <strong>Official Answer:</strong> {result.official_answer}
              </p>
            )}

            <div className="row spread" style={{ marginTop: 12, paddingTop: 10, borderTop: '1px solid var(--u-border)', flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 6 }}>
                <span className="sub" style={{ fontSize: 12 }}>Helpful?</span>
                <button
                  type="button"
                  className={`btn ${feedbackSent === 'up' ? 'primary' : ''}`}
                  style={{ fontSize: 12, padding: '4px 8px' }}
                  onClick={() => sendFeedback(true)}
                  aria-label="Helpful"
                >
                  <ThumbsUp size={13} />
                </button>
                <button
                  type="button"
                  className={`btn ${feedbackSent === 'down' ? 'primary' : ''}`}
                  style={{ fontSize: 12, padding: '4px 8px' }}
                  onClick={() => sendFeedback(false)}
                  aria-label="Not helpful"
                >
                  <ThumbsDown size={13} />
                </button>
              </div>
              <button
                type="button"
                className="btn"
                style={{ fontSize: 12, padding: '4px 8px' }}
                onClick={() => setReportOpen((v) => !v)}
              >
                <Flag size={13} /> Report Explanation
              </button>
            </div>

            {reportMsg && <p className="sub" style={{ marginTop: 8 }}>{reportMsg}</p>}

            {reportOpen && (
              <form onSubmit={submitReport} style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 6 }}>
                <textarea
                  className="field"
                  rows={2}
                  maxLength={1000}
                  placeholder="Briefly describe what looks incorrect..."
                  value={reportReason}
                  onChange={(e) => setReportReason(e.target.value)}
                  required
                />
                <div className="row" style={{ justifyContent: 'flex-end', gap: 6 }}>
                  <button type="button" className="btn" onClick={() => setReportOpen(false)}>Cancel</button>
                  <button type="submit" className="btn primary">Submit Report</button>
                </div>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
