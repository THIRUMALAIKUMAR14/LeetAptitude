import React, { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  Check,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Settings,
  ShieldAlert,
  Square,
  X,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { topics } from '../topicsMeta';
import { MathText, SkeletonBlock, apiJson } from '../components/SharedUI';

const AI_TABS = [
  ['overview', 'Overview', Bot],
  ['providers', 'Provider Settings', Settings],
  ['library', 'Explanation Library', BookOpen],
  ['generation', 'Background Generation', Play],
  ['reviews', 'Review Queue', ShieldAlert],
  ['errors', 'AI Error Logs', Activity],
  ['analytics', 'Usage Analytics', BarChart3],
];

const PIE_COLORS = ['#6366f1', '#14b8a6', '#f59e0b', '#ec4899', '#8b5cf6'];

export default function AdminAIManagement({ onNotify }) {
  const [subTab, setSubTab] = useState('overview');
  const [loading, setLoading] = useState(false);
  const [overview, setOverview] = useState(null);
  const [providers, setProviders] = useState(null);
  const [settingsForm, setSettingsForm] = useState(null);
  const [testResult, setTestResult] = useState(null);
  const [explanations, setExplanations] = useState([]);
  const [libFilter, setLibFilter] = useState({ topic_id: '', language: '', provider: '', validation_status: '' });
  const [reviews, setReviews] = useState([]);
  const [editing, setEditing] = useState(null);
  const [genStatus, setGenStatus] = useState(null);
  const [genForm, setGenForm] = useState({
    topic_id: '0',
    mode: 'explain',
    language: 'english',
    provider: 'ollama',
    limit: 10,
    missing_only: true,
  });
  const [analytics, setAnalytics] = useState(null);

  async function load(t = subTab) {
    setLoading(true);
    try {
      if (t === 'overview' || t === 'errors') {
        setOverview(await apiJson('admin/ai/overview'));
      } else if (t === 'providers') {
        const res = await apiJson('admin/ai/providers');
        setProviders(res);
        setSettingsForm(res.settings);
      } else if (t === 'library') {
        const q = new URLSearchParams();
        Object.entries(libFilter).forEach(([k, v]) => {
          if (v !== '') q.set(k, v);
        });
        setExplanations((await apiJson(`admin/ai/explanations?${q.toString()}`)).items || []);
      } else if (t === 'reviews') {
        setReviews((await apiJson('admin/ai/reviews')).items || []);
      } else if (t === 'generation') {
        setGenStatus(await apiJson('admin/ai/generation/status'));
      } else if (t === 'analytics') {
        setAnalytics(await apiJson('admin/ai/analytics'));
      }
    } catch (err) {
      onNotify?.(err.message || 'Could not load AI Management data.', 'err');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load(subTab);
  }, [subTab]);

  async function saveSettings(e) {
    e.preventDefault();
    if (!settingsForm) return;
    try {
      const payload = {
        ai_enabled: Boolean(settingsForm.ai_enabled),
        provider_mode: settingsForm.provider_mode,
        gemini_enabled: Boolean(settingsForm.gemini_enabled),
        gemini_model: settingsForm.gemini_model === 'auto' ? '' : settingsForm.gemini_model,
        gemini_daily_request_budget: Number(settingsForm.gemini_daily_request_budget),
        ollama_enabled: Boolean(settingsForm.ollama_enabled),
        ollama_model: settingsForm.ollama_model,
        ollama_max_concurrent_requests: Number(settingsForm.ollama_max_concurrent_requests),
        background_provider: settingsForm.background_provider,
        batch_size: Number(settingsForm.batch_size),
        user_hourly_limit: Number(settingsForm.user_hourly_limit),
        user_daily_limit: Number(settingsForm.user_daily_limit),
        cache_enabled: Boolean(settingsForm.cache_enabled),
        math_verification: Boolean(settingsForm.math_verification),
      };
      await apiJson('admin/ai/settings', { method: 'PUT', body: payload });
      onNotify?.('AI provider settings saved.', 'good');
      load('providers');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function testProvider(provider) {
    setTestResult({ provider, status: 'Testing…' });
    try {
      const res = await apiJson('admin/ai/providers/test', { method: 'POST', body: { provider } });
      setTestResult({ provider, ...res });
      onNotify?.(`${provider} check: ${res.status || (res.ok ? 'OK' : 'Unavailable')}`, res.ok ? 'good' : 'warn');
    } catch (err) {
      setTestResult({ provider, ok: false, status: 'Error', message: err.message });
    }
  }

  async function reviewAction(id, action, note = '') {
    try {
      await apiJson(`admin/ai/reviews/${id}/${action}`, { method: 'POST', body: { note } });
      onNotify?.(`Explanation ${action}d.`, 'good');
      load(subTab);
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function saveEdit(e) {
    e.preventDefault();
    if (!editing) return;
    try {
      await apiJson(`admin/ai/explanations/${editing.id}`, {
        method: 'PUT',
        body: {
          explanation_content: editing.explanation_content,
          final_answer: editing.final_answer || '',
          note: editing.note || 'Edited in AI Management',
          approve: Boolean(editing.approve),
        },
      });
      setEditing(null);
      onNotify?.('Explanation updated with revision history.', 'good');
      load(subTab);
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function startGeneration(e) {
    e.preventDefault();
    try {
      const res = await apiJson('admin/ai/generation/start', {
        method: 'POST',
        body: {
          topic_id: genForm.topic_id === 'all' ? null : Number(genForm.topic_id),
          modes: [genForm.mode],
          languages: [genForm.language],
          provider: genForm.provider,
          missing_only: Boolean(genForm.missing_only),
          limit: Number(genForm.limit),
        },
      });
      onNotify?.(`Enqueued ${res.enqueued} job(s) (skipped ${res.skipped}).`, 'good');
      load('generation');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function genControl(action) {
    try {
      await apiJson(`admin/ai/generation/${action}`, { method: 'POST', body: {} });
      onNotify?.(`Generation action '${action}' completed.`, 'good');
      load('generation');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="row spread" style={{ flexWrap: 'wrap', gap: 8 }}>
        <div className="row" style={{ gap: 8 }}>
          <Bot size={20} />
          <h3 style={{ margin: 0 }}>AI Management</h3>
        </div>
        <button type="button" className="btn" onClick={() => load(subTab)} disabled={loading}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        {AI_TABS.map(([id, label, Icon]) => (
          <button
            key={id}
            type="button"
            className={`btn ${subTab === id ? 'primary' : ''}`}
            style={{ fontSize: 12, padding: '6px 10px' }}
            onClick={() => setSubTab(id)}
          >
            <Icon size={13} /> {label}
          </button>
        ))}
      </div>

      {loading && !overview && !providers && <SkeletonBlock rows={4} />}

      {subTab === 'overview' && overview && (
        <div className="u-grid-3">
          <div className="u-stat-card"><div className="u-stat-label">Total AI Requests</div><div className="u-stat-val num">{overview.total_requests}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Gemini Requests</div><div className="u-stat-val num">{overview.gemini_requests}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Ollama Requests</div><div className="u-stat-val num">{overview.ollama_requests}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Cached Responses</div><div className="u-stat-val num">{overview.cached_responses}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Cache Hit %</div><div className="u-stat-val num">{overview.cache_hit_percentage}%</div></div>
          <div className="u-stat-card"><div className="u-stat-label">API Calls Avoided</div><div className="u-stat-val num">{overview.api_calls_avoided}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Total Eligible Questions</div><div className="u-stat-val num">{overview.total_questions}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Verified Explanations</div><div className="u-stat-val num">{overview.verified_explanations}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Pending Generations</div><div className="u-stat-val num">{overview.pending_explanations}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Failed Generations</div><div className="u-stat-val num">{overview.failed_generations}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Awaiting Review</div><div className="u-stat-val num">{overview.awaiting_review}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Avg Response Time</div><div className="u-stat-val num">{overview.avg_response_time_ms} ms</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Gemini Daily Remaining</div><div className="u-stat-val num">{overview.gemini_daily_remaining} / {overview.gemini_daily_budget}</div></div>
          <div className="u-stat-card"><div className="u-stat-label">Ollama Status</div><div className="u-stat-val">{overview.ollama_status}</div></div>
        </div>
      )}

      {subTab === 'providers' && providers && settingsForm && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div className="u-grid-3">
            <div className="u-stat-card">
              <div className="u-stat-label">Gemini API</div>
              <div className="u-stat-val">{providers.gemini.status}</div>
              <div className="sub">Model: {providers.gemini.model} · Remaining: {providers.gemini.remaining_today}/{providers.gemini.daily_budget}</div>
              <button type="button" className="btn" style={{ marginTop: 8 }} onClick={() => testProvider('gemini')}>Test Gemini</button>
            </div>
            <div className="u-stat-card">
              <div className="u-stat-label">Local Ollama</div>
              <div className="u-stat-val">{providers.ollama.status}</div>
              <div className="sub">Model: {providers.ollama.configured_model} · Installed: {providers.ollama.installed ? 'Yes' : 'No'}</div>
              <button type="button" className="btn" style={{ marginTop: 8 }} onClick={() => testProvider('ollama')}>Test Ollama</button>
            </div>
          </div>

          {testResult && (
            <div className="sheet" style={{ margin: 0, padding: 12 }}>
              <strong>{testResult.provider} test:</strong> {testResult.status} {testResult.message ? `— ${testResult.message}` : ''}
              {testResult.model ? ` (model: ${testResult.model})` : ''}
            </div>
          )}

          <form className="sheet" style={{ margin: 0, padding: 14, display: 'grid', gap: 10 }} onSubmit={saveSettings}>
            <h4 style={{ margin: 0 }}>Provider & Fair-Use Settings</h4>
            <p className="sub" style={{ margin: 0 }}>
              Secret API keys are read strictly from backend <code>.env</code> and are never exposed or edited here. Auto-billing is permanently disabled.
            </p>
            <div className="row" style={{ flexWrap: 'wrap', gap: 12 }}>
              <label><input type="checkbox" checked={Boolean(settingsForm.ai_enabled)} onChange={(e) => setSettingsForm({ ...settingsForm, ai_enabled: e.target.checked })} /> AI Enabled</label>
              <label><input type="checkbox" checked={Boolean(settingsForm.gemini_enabled)} onChange={(e) => setSettingsForm({ ...settingsForm, gemini_enabled: e.target.checked })} /> Gemini Enabled</label>
              <label><input type="checkbox" checked={Boolean(settingsForm.ollama_enabled)} onChange={(e) => setSettingsForm({ ...settingsForm, ollama_enabled: e.target.checked })} /> Ollama Enabled</label>
              <label><input type="checkbox" checked={Boolean(settingsForm.cache_enabled)} onChange={(e) => setSettingsForm({ ...settingsForm, cache_enabled: e.target.checked })} /> Cache Enabled</label>
              <label><input type="checkbox" checked={Boolean(settingsForm.math_verification)} onChange={(e) => setSettingsForm({ ...settingsForm, math_verification: e.target.checked })} /> Math Verification</label>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10 }}>
              <label>Preferred Mode
                <select className="field" value={settingsForm.provider_mode} onChange={(e) => setSettingsForm({ ...settingsForm, provider_mode: e.target.value })}>
                  <option value="hybrid">Hybrid (Cache → Gemini → Ollama → Local)</option>
                  <option value="gemini">Gemini Only (+ Cache & Local)</option>
                  <option value="ollama">Ollama Only (+ Cache & Local)</option>
                  <option value="local_only">Original Solutions Only</option>
                </select>
              </label>
              <label>Gemini Model (blank/auto)
                <input className="field" value={settingsForm.gemini_model || ''} onChange={(e) => setSettingsForm({ ...settingsForm, gemini_model: e.target.value })} placeholder="auto" />
              </label>
              <label>Ollama Model
                <input className="field" value={settingsForm.ollama_model || 'qwen3:1.7b'} onChange={(e) => setSettingsForm({ ...settingsForm, ollama_model: e.target.value })} />
              </label>
              <label>Gemini Daily Budget
                <input type="number" min={0} max={10000} className="field" value={settingsForm.gemini_daily_request_budget} onChange={(e) => setSettingsForm({ ...settingsForm, gemini_daily_request_budget: e.target.value })} />
              </label>
              <label>Student Hourly Limit
                <input type="number" min={1} max={500} className="field" value={settingsForm.user_hourly_limit} onChange={(e) => setSettingsForm({ ...settingsForm, user_hourly_limit: e.target.value })} />
              </label>
              <label>Student Daily Limit
                <input type="number" min={1} max={2000} className="field" value={settingsForm.user_daily_limit} onChange={(e) => setSettingsForm({ ...settingsForm, user_daily_limit: e.target.value })} />
              </label>
              <label>Ollama Concurrency
                <input type="number" min={1} max={4} className="field" value={settingsForm.ollama_max_concurrent_requests} onChange={(e) => setSettingsForm({ ...settingsForm, ollama_max_concurrent_requests: e.target.value })} />
              </label>
              <label>Batch Size
                <input type="number" min={1} max={50} className="field" value={settingsForm.batch_size} onChange={(e) => setSettingsForm({ ...settingsForm, batch_size: e.target.value })} />
              </label>
            </div>
            <div>
              <button type="submit" className="btn primary">Save AI Settings</button>
            </div>
          </form>
        </div>
      )}

      {subTab === 'library' && (
        <div className="sheet" style={{ margin: 0, padding: 14 }}>
          <div className="row" style={{ flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
            <select className="field" style={{ width: 180 }} value={libFilter.topic_id} onChange={(e) => setLibFilter({ ...libFilter, topic_id: e.target.value })}>
              <option value="">All Topics</option>
              {topics.map((t, i) => <option key={i} value={i}>{t}</option>)}
            </select>
            <select className="field" style={{ width: 130 }} value={libFilter.language} onChange={(e) => setLibFilter({ ...libFilter, language: e.target.value })}>
              <option value="">All Languages</option>
              <option value="english">English</option>
              <option value="tamil">Tamil</option>
              <option value="tanglish">Tanglish</option>
            </select>
            <select className="field" style={{ width: 130 }} value={libFilter.provider} onChange={(e) => setLibFilter({ ...libFilter, provider: e.target.value })}>
              <option value="">All Providers</option>
              <option value="gemini">Gemini</option>
              <option value="ollama">Ollama</option>
            </select>
            <button type="button" className="btn primary" onClick={() => load('library')}>Filter</button>
          </div>
          {explanations.length === 0 ? (
            <p className="sub">No stored explanations match this filter yet.</p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="u-table">
                <thead>
                  <tr><th>ID</th><th>Question</th><th>Topic</th><th>Mode / Lang</th><th>Provider</th><th>Validation</th><th>Review</th><th>Uses</th><th>Actions</th></tr>
                </thead>
                <tbody>
                  {explanations.map((ex) => (
                    <tr key={ex.id}>
                      <td>{ex.id}</td>
                      <td>{ex.question_id}</td>
                      <td>{ex.topic_name}</td>
                      <td>{ex.explanation_type} / {ex.language}</td>
                      <td>{ex.provider}</td>
                      <td><span className="u-pill">{ex.validation_status}</span></td>
                      <td>{ex.admin_review_status}{ex.is_outdated ? ' (outdated)' : ''}</td>
                      <td>{ex.usage_count}</td>
                      <td className="row" style={{ gap: 4 }}>
                        <button type="button" className="btn" style={{ padding: '4px 8px' }} onClick={() => reviewAction(ex.id, 'approve')} title="Approve"><Check size={12} /></button>
                        <button type="button" className="btn" style={{ padding: '4px 8px' }} onClick={() => reviewAction(ex.id, 'reject')} title="Reject"><X size={12} /></button>
                        <button type="button" className="btn" style={{ padding: '4px 8px' }} onClick={() => setEditing({ ...ex, approve: true, note: '' })}>Edit</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {subTab === 'generation' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <form className="sheet" style={{ margin: 0, padding: 14, display: 'grid', gap: 10 }} onSubmit={startGeneration}>
            <h4 style={{ margin: 0 }}>Start Gradual Background Generation</h4>
            <p className="sub" style={{ margin: 0 }}>
              Bulk generation never starts automatically. Defaults to local Ollama (concurrency = 1) to protect 8GB RAM and avoid paid API charges.
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 10 }}>
              <label>Topic
                <select className="field" value={genForm.topic_id} onChange={(e) => setGenForm({ ...genForm, topic_id: e.target.value })}>
                  <option value="all">All Topics</option>
                  {topics.map((t, i) => <option key={i} value={i}>{t}</option>)}
                </select>
              </label>
              <label>Mode
                <select className="field" value={genForm.mode} onChange={(e) => setGenForm({ ...genForm, mode: e.target.value })}>
                  <option value="explain">Explain</option>
                  <option value="beginner">Beginner</option>
                  <option value="simple_english">Simple English</option>
                  <option value="tamil">Tamil</option>
                  <option value="tanglish">Tanglish</option>
                  <option value="formula">Formula</option>
                  <option value="shortcut">Shortcut</option>
                  <option value="alternative">Alternative</option>
                </select>
              </label>
              <label>Language
                <select className="field" value={genForm.language} onChange={(e) => setGenForm({ ...genForm, language: e.target.value })}>
                  <option value="english">English</option>
                  <option value="tamil">Tamil</option>
                  <option value="tanglish">Tanglish</option>
                </select>
              </label>
              <label>Provider
                <select className="field" value={genForm.provider} onChange={(e) => setGenForm({ ...genForm, provider: e.target.value })}>
                  <option value="ollama">Local Ollama (Default)</option>
                  <option value="gemini">Gemini (Uses daily budget)</option>
                </select>
              </label>
              <label>Batch Limit
                <input type="number" min={1} max={500} className="field" value={genForm.limit} onChange={(e) => setGenForm({ ...genForm, limit: e.target.value })} />
              </label>
            </div>
            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              <button type="submit" className="btn primary"><Play size={14} /> Queue & Start</button>
              <button type="button" className="btn" onClick={() => genControl('pause')}><Pause size={14} /> Pause</button>
              <button type="button" className="btn" onClick={() => genControl('resume')}><Play size={14} /> Resume</button>
              <button type="button" className="btn" onClick={() => genControl('cancel')}><Square size={14} /> Cancel</button>
              <button type="button" className="btn" onClick={() => genControl('retry-failed')}><RotateCcw size={14} /> Retry Failed</button>
            </div>
          </form>

          {genStatus && (
            <div className="sheet" style={{ margin: 0, padding: 14 }}>
              <div className="row spread" style={{ marginBottom: 8 }}>
                <strong>Queue Status</strong>
                <span className="u-pill">{genStatus.paused ? 'Paused' : genStatus.worker_running ? 'Running' : 'Idle'}</span>
              </div>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                {Object.entries(genStatus.counts || {}).map(([k, v]) => (
                  <span key={k} className="u-pill">{k}: {v}</span>
                ))}
              </div>
              {(genStatus.recent || []).length === 0 ? (
                <p className="sub">No generation jobs queued yet.</p>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table className="u-table">
                    <thead><tr><th>ID</th><th>Question</th><th>Mode/Lang</th><th>Provider</th><th>Status</th><th>Attempts</th><th>Error</th></tr></thead>
                    <tbody>
                      {genStatus.recent.map((j) => (
                        <tr key={j.id}>
                          <td>{j.id}</td>
                          <td>{j.question_id}</td>
                          <td>{j.explanation_type}/{j.language}</td>
                          <td>{j.provider}</td>
                          <td>{j.status}</td>
                          <td>{j.attempts}</td>
                          <td className="sub">{j.error_message || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {subTab === 'reviews' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {reviews.length === 0 ? (
            <div className="sheet" style={{ margin: 0, padding: 14 }}><p className="sub">Review queue is empty.</p></div>
          ) : reviews.map((r) => (
            <div key={r.id} className="sheet" style={{ margin: 0, padding: 14 }}>
              <div className="row spread" style={{ flexWrap: 'wrap', gap: 8 }}>
                <strong>Q: {r.question_id} · {r.topic_name} ({r.explanation_type} / {r.language})</strong>
                <div className="row" style={{ gap: 6 }}>
                  <span className="u-pill">{r.provider}</span>
                  <span className="u-pill warn">{r.validation_status}</span>
                </div>
              </div>
              <p style={{ marginTop: 8 }}><strong>Question:</strong> {r.question_text}</p>
              <p className="sub"><strong>Official Answer:</strong> {r.official_answer} · <strong>AI Extracted:</strong> {r.final_answer || '—'}</p>
              <div className="sheet" style={{ margin: '8px 0', padding: 10, whiteSpace: 'pre-wrap' }}>
                <MathText text={r.explanation_content} />
              </div>
              {r.error_message && <p className="warn">{r.error_message}</p>}
              <div className="row" style={{ gap: 8 }}>
                <button type="button" className="btn primary" onClick={() => reviewAction(r.id, 'approve')}><Check size={14} /> Approve</button>
                <button type="button" className="btn" onClick={() => reviewAction(r.id, 'reject')}><X size={14} /> Reject</button>
                <button type="button" className="btn" onClick={() => setEditing({ ...r, approve: true, note: '' })}>Edit</button>
              </div>
            </div>
          ))}
        </div>
      )}

      {subTab === 'errors' && overview && (
        <div className="sheet" style={{ margin: 0, padding: 14 }}>
          <h4 style={{ marginTop: 0 }}>Recent AI Error Logs</h4>
          {(overview.recent_errors || []).length === 0 ? (
            <p className="sub">No AI errors recorded.</p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="u-table">
                <thead><tr><th>Provider</th><th>Code</th><th>Question</th><th>Message</th></tr></thead>
                <tbody>
                  {overview.recent_errors.map((err) => (
                    <tr key={err.id}>
                      <td>{err.provider}</td>
                      <td>{err.error_code}</td>
                      <td>{err.question_id || '—'}</td>
                      <td>{err.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {subTab === 'analytics' && analytics && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 14 }}>
          <div className="sheet" style={{ margin: 0, padding: 14 }}>
            <h4 style={{ marginTop: 0 }}>Daily Requests vs Cached</h4>
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={analytics.daily_requests || []}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" />
                <YAxis />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="requests" stroke="#6366f1" name="Total" />
                <Line type="monotone" dataKey="cached" stroke="#14b8a6" name="Cached" />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="sheet" style={{ margin: 0, padding: 14 }}>
            <h4 style={{ marginTop: 0 }}>Provider Distribution</h4>
            <ResponsiveContainer width="100%" height={240}>
              <PieChart>
                <Pie data={analytics.provider_distribution || []} dataKey="count" nameKey="provider" outerRadius={80} label>
                  {(analytics.provider_distribution || []).map((_, idx) => (
                    <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="sheet" style={{ margin: 0, padding: 14 }}>
            <h4 style={{ marginTop: 0 }}>Most Requested Topics</h4>
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={analytics.top_topics || []}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="topic_name" hide />
                <YAxis />
                <Tooltip />
                <Bar dataKey="requests" fill="#6366f1" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {editing && (
        <div className="u-modal-backdrop" role="dialog" aria-modal="true">
          <form className="u-modal-card" style={{ maxWidth: 680 }} onSubmit={saveEdit}>
            <h3 style={{ marginTop: 0 }}>Edit Explanation #{editing.id} ({editing.question_id})</h3>
            <label>Explanation Content
              <textarea
                className="field"
                rows={10}
                value={editing.explanation_content}
                onChange={(e) => setEditing({ ...editing, explanation_content: e.target.value })}
                required
              />
            </label>
            <div className="row" style={{ gap: 10, marginTop: 10 }}>
              <label style={{ flex: 1 }}>Final Answer
                <input className="field" value={editing.final_answer || ''} onChange={(e) => setEditing({ ...editing, final_answer: e.target.value })} />
              </label>
              <label style={{ flex: 2 }}>Admin Note
                <input className="field" value={editing.note || ''} onChange={(e) => setEditing({ ...editing, note: e.target.value })} />
              </label>
            </div>
            <label style={{ display: 'block', marginTop: 8 }}>
              <input type="checkbox" checked={Boolean(editing.approve)} onChange={(e) => setEditing({ ...editing, approve: e.target.checked })} /> Approve immediately after saving
            </label>
            <div className="row" style={{ justifyContent: 'flex-end', marginTop: 14 }}>
              <button type="button" className="btn" onClick={() => setEditing(null)}>Cancel</button>
              <button type="submit" className="btn primary">Save Revision</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
