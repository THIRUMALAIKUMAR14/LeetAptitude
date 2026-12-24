import React, { useState } from 'react';
import { Bot, Sparkles, X } from 'lucide-react';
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

export function AptiAIPanel({ questionId, selectedAnswer = '', open, onClose }) {
  const [mode, setMode] = useState('explain');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  if (!open) return null;

  async function ask(selectedMode = mode) {
    if (!questionId) return;
    setMode(selectedMode);
    setLoading(true);
    setError('');
    try {
      const data = await apiJson('ai/explain', {
        method: 'POST',
        body: { question_id: questionId, mode: selectedMode, selected_answer: selectedAnswer || '' },
      });
      setResult(data);
    } catch (err) {
      setError(err.message || 'Could not load AptiAI explanation.');
    } finally {
      setLoading(false);
    }
  }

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
          Choose a tutoring mode below. Explanations are grounded in the verified question and formula bank.
        </p>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {MODES.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`btn ${mode === key && result ? 'primary' : ''}`}
              style={{ fontSize: 12, padding: '6px 10px' }}
              disabled={loading}
              onClick={() => ask(key)}
            >
              {label}
            </button>
          ))}
        </div>

        <button type="button" className="btn primary" disabled={loading || !questionId} onClick={() => ask(mode)}>
          <Sparkles size={15} /> {loading ? 'Thinking…' : 'Generate Explanation'}
        </button>

        {error && <p className="warn" role="status">{error}</p>}

        {result && (
          <div className="sheet" style={{ margin: 0, padding: 14 }}>
            <div className="row spread" style={{ marginBottom: 8 }}>
              <span className={`u-pill ${result.ai_generated ? 'primary' : 'warn'}`}>
                {result.ai_generated ? `AI Generated (${result.provider})` : 'Verified Local Solution (AI Unavailable)'}
              </span>
              {result.cached && <span className="sub">Cached</span>}
            </div>

            {result.message && <p className="sub">{result.message}</p>}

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
                    <p style={{ margin: '4px 0' }}>{result.hint}</p>
                  </div>
                )}
                {result.formulas?.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <strong>Formulas</strong>
                    <ul style={{ margin: '4px 0', paddingLeft: 18 }}>
                      {result.formulas.map((f, i) => <li key={i}>{f}</li>)}
                    </ul>
                  </div>
                )}
                {result.verified_solution?.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <strong>Verified Solution</strong>
                    {result.verified_solution.map((line, i) => <p key={i} style={{ margin: '4px 0' }}>{line}</p>)}
                  </div>
                )}
              </>
            )}

            {result.official_answer && (
              <p style={{ marginTop: 10, marginBottom: 0 }}>
                <strong>Official Answer:</strong> {result.official_answer}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
