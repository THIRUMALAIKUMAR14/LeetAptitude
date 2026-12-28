import React, { useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  Database,
  FileCheck,
  Flag,
  LayoutDashboard,
  Megaphone,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldCheck,
  Swords,
  Trophy,
  Users,
} from 'lucide-react';
import { topics } from '../topicsMeta';
import { Inbox } from '../feedback';
import { SecurityCenter } from '../SecurityCenter';
import AdminAIManagement from './AdminAIManagement';
import { ConfirmDialog, SkeletonBlock, apiJson } from '../components/SharedUI';

const TABS = [
  ['overview', 'Overview', LayoutDashboard],
  ['ai', 'AI Management', Bot],
  ['students', 'Students', Users],
  ['questions', 'Questions', Plus],
  ['topics', 'Topics', Activity],
  ['reports', 'Question Reports', Flag],
  ['feedback', 'Feedback', MessageSquare],
  ['weekly', 'Weekly Challenge', Trophy],
  ['battles', 'Battles', Swords],
  ['certificates', 'Certificates', FileCheck],
  ['announcements', 'Announcements', Megaphone],
  ['backups', 'Backup & Recovery', Database],
  ['health', 'System Health', Activity],
  ['security', 'Security Center', ShieldCheck],
];

export default function AdminDashboard({ user, activeFeedbackId, onNotify }) {
  const [tab, setTab] = useState(activeFeedbackId ? 'feedback' : 'overview');
  const [overview, setOverview] = useState(null);
  const [students, setStudents] = useState([]);
  const [studentQ, setStudentQ] = useState('');
  const [reports, setReports] = useState([]);
  const [questions, setQuestions] = useState([]);
  const [qSearch, setQSearch] = useState('');
  const [editingQ, setEditingQ] = useState(null);
  const [topicList, setTopicList] = useState([]);
  const [weeklyList, setWeeklyList] = useState([]);
  const [battles, setBattles] = useState([]);
  const [certs, setCerts] = useState([]);
  const [announcements, setAnnouncements] = useState([]);
  const [annForm, setAnnForm] = useState({ title: '', body: '', priority: 'normal' });
  const [backups, setBackups] = useState([]);
  const [health, setHealth] = useState(null);
  const [confirmState, setConfirmState] = useState(null);
  const [loading, setLoading] = useState(false);

  async function loadTab(t = tab) {
    setLoading(true);
    try {
      if (t === 'overview') setOverview(await apiJson('admin/overview'));
      else if (t === 'students') setStudents((await apiJson(`admin/students?q=${encodeURIComponent(studentQ)}`)).items || []);
      else if (t === 'reports') setReports((await apiJson('admin/reports?status=all')).items || []);
      else if (t === 'questions') setQuestions((await apiJson(`admin/questions/search?q=${encodeURIComponent(qSearch)}&limit=20`)).items || []);
      else if (t === 'topics') setTopicList((await apiJson('admin/topics')).items || []);
      else if (t === 'weekly') setWeeklyList((await apiJson('admin/weekly')).weeks || []);
      else if (t === 'battles') setBattles((await apiJson('admin/battles')).items || []);
      else if (t === 'certificates') setCerts((await apiJson('admin/certificates')).items || []);
      else if (t === 'announcements') setAnnouncements((await apiJson('admin/announcements')).items || []);
      else if (t === 'backups') setBackups((await apiJson('admin/backups')).items || []);
      else if (t === 'health') setHealth(await apiJson('admin/system-health'));
    } catch (err) {
      onNotify?.(err.message || 'Admin request failed.', 'err');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (tab !== 'feedback' && tab !== 'security' && tab !== 'ai') loadTab(tab);
  }, [tab]);

  async function toggleSuspend(s) {
    const action = s.status === 'suspended' ? 'reactivate' : 'suspend';
    try {
      await apiJson(`admin/students/${s.id}/${action}`, { method: 'POST', body: {} });
      onNotify?.(`Student ${action}d.`, 'good');
      loadTab('students');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function resolveReport(rid, status) {
    try {
      await apiJson(`admin/reports/${rid}/resolve`, {
        method: 'POST',
        body: { status, admin_note: `Marked ${status} by administrator.` },
      });
      onNotify?.('Report updated and student notified.', 'good');
      loadTab('reports');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function saveQuestionEdit(e) {
    e.preventDefault();
    if (!editingQ) return;
    try {
      const payload = {
        topic_id: Number(editingQ.topic_id),
        text: editingQ.text,
        options: editingQ.options,
        correct_answer: editingQ.correct_answer,
        solution: editingQ.solution || '',
        formula: editingQ.formula || '',
        difficulty: Number(editingQ.difficulty_score ?? 0.5),
        reason: editingQ.reason || 'Admin edit',
      };
      if (editingQ.isNew) {
        await apiJson('admin/questions', { method: 'POST', body: payload });
      } else {
        await apiJson(`admin/questions/${encodeURIComponent(editingQ.id)}`, { method: 'PUT', body: payload });
      }
      setEditingQ(null);
      onNotify?.('Question saved with revision history.', 'good');
      loadTab('questions');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function createBackup() {
    try {
      await apiJson('admin/backups/create', { method: 'POST', body: {} });
      onNotify?.('Database backup created and verified.', 'good');
      loadTab('backups');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function testRestore(filename) {
    try {
      const res = await apiJson('admin/backups/test-restore', {
        method: 'POST',
        body: { filename, confirm: true },
      });
      onNotify?.(`Isolated restore check: ${res.integrity_check} (${res.tables} tables, ${res.users} users)`, res.ok ? 'good' : 'err');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function createAnnouncement(e) {
    e.preventDefault();
    try {
      await apiJson('admin/announcements', { method: 'POST', body: annForm });
      setAnnForm({ title: '', body: '', priority: 'normal' });
      onNotify?.('Announcement published.', 'good');
      loadTab('announcements');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 14 }}>
        <h1 style={{ margin: 0 }}>Administrator Control Center</h1>
        <button type="button" className="btn" onClick={() => loadTab(tab)}><RefreshCw size={15} /> Refresh</button>
      </div>

      <div className="row" style={{ flexWrap: 'wrap', gap: 6, marginBottom: 16 }}>
        {TABS.map(([key, label, Icon]) => (
          <button
            key={key}
            type="button"
            className={`btn ${tab === key ? 'primary' : ''}`}
            style={{ fontSize: 13, padding: '7px 12px' }}
            onClick={() => setTab(key)}
          >
            <Icon size={14} /> {label}
          </button>
        ))}
      </div>

      {loading && tab !== 'feedback' && tab !== 'security' && <SkeletonBlock rows={3} />}

      {tab === 'overview' && overview && (
        <>
          <div className="u-grid-4" style={{ marginBottom: 16 }}>
            <div className="u-stat-card"><div className="u-stat-label">Registered Students</div><div className="u-stat-val num">{overview.metrics.total_students}</div></div>
            <div className="u-stat-card"><div className="u-stat-label">Active Today / Week</div><div className="u-stat-val num">{overview.metrics.active_today} / {overview.metrics.active_week}</div></div>
            <div className="u-stat-card"><div className="u-stat-label">Total Attempts / Avg Acc</div><div className="u-stat-val num">{overview.metrics.total_attempted} ({overview.metrics.avg_accuracy}%)</div></div>
            <div className="u-stat-card"><div className="u-stat-label">Open Feedback / Reports</div><div className="u-stat-val num">{overview.metrics.open_feedback} / {overview.metrics.open_reports}</div></div>
          </div>
          <section className="sheet">
            <h3 style={{ marginTop: 0 }}>Recent Security Events</h3>
            <div className="u-table-wrap">
              <table className="u-table">
                <thead><tr><th>Event</th><th>Status</th><th>IP</th><th>Details</th></tr></thead>
                <tbody>
                  {(overview.recent_security_events || []).map((ev, i) => (
                    <tr key={i}>
                      <td>{ev.event_type}</td>
                      <td><span className={`u-pill ${ev.success ? 'good' : 'err'}`}>{ev.success ? 'OK' : 'FAIL'}</span></td>
                      <td className="num">{ev.ip}</td>
                      <td className="sub">{ev.details}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {tab === 'students' && (
        <section className="sheet">
          <div className="row spread" style={{ marginBottom: 12, flexWrap: 'wrap', gap: 10 }}>
            <div className="row" style={{ gap: 8 }}>
              <input className="field" placeholder="Search name or email..." value={studentQ} onChange={(e) => setStudentQ(e.target.value)} />
              <button type="button" className="btn primary" onClick={() => loadTab('students')}>Search</button>
            </div>
            <a className="btn" href="/api/admin/students/export" target="_blank" rel="noopener">Export CSV</a>
          </div>
          <div className="u-table-wrap">
            <table className="u-table">
              <thead><tr><th>ID</th><th>Name</th><th>Email</th><th>Attempts / Solved</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {students.map((s) => (
                  <tr key={s.id}>
                    <td className="num">{s.id}</td>
                    <td>{s.name || '—'}</td>
                    <td className="sub">{s.email}</td>
                    <td className="num">{s.attempts} / {s.unique_solved}</td>
                    <td><span className={`u-pill ${s.status === 'suspended' ? 'err' : 'good'}`}>{s.status}</span></td>
                    <td>
                      <button
                        type="button"
                        className="btn"
                        onClick={() => setConfirmState({
                          title: s.status === 'suspended' ? 'Reactivate Student' : 'Suspend Student',
                          message: `Confirm ${s.status === 'suspended' ? 'reactivating' : 'suspending'} ${s.email}?`,
                          danger: s.status !== 'suspended',
                          onConfirm: () => { setConfirmState(null); toggleSuspend(s); },
                        })}
                      >
                        {s.status === 'suspended' ? 'Reactivate' : 'Suspend'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'questions' && (
        <section className="sheet">
          <div className="row spread" style={{ marginBottom: 12, flexWrap: 'wrap', gap: 10 }}>
            <div className="row" style={{ gap: 8 }}>
              <input className="field" placeholder="Search question text or ID..." value={qSearch} onChange={(e) => setQSearch(e.target.value)} />
              <button type="button" className="btn primary" onClick={() => loadTab('questions')}>Search</button>
            </div>
            <button
              type="button"
              className="btn primary"
              onClick={() => setEditingQ({ isNew: true, topic_id: 0, text: '', options: { A: '', B: '', C: '', D: '' }, correct_answer: 'A', solution: '', formula: '', difficulty_score: 0.5, reason: 'New question' })}
            >
              <Plus size={15} /> Add Question
            </button>
          </div>

          {editingQ && (
            <form onSubmit={saveQuestionEdit} className="sheet" style={{ borderColor: 'var(--u-primary)' }}>
              <h3 style={{ marginTop: 0 }}>{editingQ.isNew ? 'Create Question' : `Edit Question ${editingQ.id}`}</h3>
              <div className="u-grid-2">
                <label>Topic
                  <select className="field" value={editingQ.topic_id} onChange={(e) => setEditingQ((q) => ({ ...q, topic_id: Number(e.target.value) }))}>
                    {topics.map(([name], i) => <option key={i} value={i}>{name}</option>)}
                  </select>
                </label>
                <label>Correct Answer
                  <select className="field" value={editingQ.correct_answer} onChange={(e) => setEditingQ((q) => ({ ...q, correct_answer: e.target.value }))}>
                    {['A', 'B', 'C', 'D'].map((k) => <option key={k} value={k}>{k}</option>)}
                  </select>
                </label>
              </div>
              <label style={{ display: 'block', marginTop: 8 }}>Question Text<textarea className="field" rows={3} value={editingQ.text} onChange={(e) => setEditingQ((q) => ({ ...q, text: e.target.value }))} required /></label>
              <div className="u-grid-2" style={{ marginTop: 8 }}>
                {['A', 'B', 'C', 'D'].map((k) => (
                  <label key={k}>Option {k}<input className="field" value={editingQ.options?.[k] || ''} onChange={(e) => setEditingQ((q) => ({ ...q, options: { ...q.options, [k]: e.target.value } }))} required /></label>
                ))}
              </div>
              <label style={{ display: 'block', marginTop: 8 }}>Worked Solution<textarea className="field" rows={2} value={editingQ.solution} onChange={(e) => setEditingQ((q) => ({ ...q, solution: e.target.value }))} /></label>
              <label style={{ display: 'block', marginTop: 8 }}>Reason for Revision<input className="field" value={editingQ.reason || ''} onChange={(e) => setEditingQ((q) => ({ ...q, reason: e.target.value }))} /></label>
              <div className="row" style={{ marginTop: 10, gap: 8 }}>
                <button type="submit" className="btn primary">Save Question</button>
                <button type="button" className="btn" onClick={() => setEditingQ(null)}>Cancel</button>
              </div>
            </form>
          )}

          <div className="u-table-wrap">
            <table className="u-table">
              <thead><tr><th>ID</th><th>Topic</th><th>Question</th><th>Ans</th><th>Action</th></tr></thead>
              <tbody>
                {questions.map((q) => (
                  <tr key={q.id}>
                    <td className="num">{q.id}</td>
                    <td>{q.topic_name}</td>
                    <td>{q.text.slice(0, 90)}…</td>
                    <td className="num">{q.correct_answer}</td>
                    <td><button type="button" className="btn" onClick={() => setEditingQ({ ...q, reason: 'Admin correction' })}>Edit</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'topics' && (
        <section className="sheet">
          <div className="u-table-wrap">
            <table className="u-table">
              <thead><tr><th>ID</th><th>Topic</th><th>Questions</th><th>Status</th></tr></thead>
              <tbody>
                {topicList.map((t) => (
                  <tr key={t.id}>
                    <td className="num">{t.id}</td>
                    <td><strong>{t.name}</strong></td>
                    <td className="num">{t.question_count}</td>
                    <td><span className={`u-pill ${t.enabled ? 'good' : 'err'}`}>{t.enabled ? 'Enabled' : 'Disabled'}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'reports' && (
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Question Error Reports</h3>
          {reports.length === 0 ? <p className="sub">No question reports submitted yet.</p> : (
            <div className="u-table-wrap">
              <table className="u-table">
                <thead><tr><th>Question</th><th>Category</th><th>Description</th><th>Status</th><th>Action</th></tr></thead>
                <tbody>
                  {reports.map((r) => (
                    <tr key={r.id}>
                      <td className="num">{r.question_id} ({r.topic_name})</td>
                      <td>{r.category}</td>
                      <td className="sub">{r.description || '—'}</td>
                      <td><span className={`u-pill ${r.status === 'resolved' ? 'good' : r.status === 'open' ? 'warn' : ''}`}>{r.status}</span></td>
                      <td className="row" style={{ gap: 6 }}>
                        {r.status === 'open' && (
                          <>
                            <button type="button" className="btn primary" onClick={() => resolveReport(r.id, 'resolved')}>Resolve</button>
                            <button type="button" className="btn" onClick={() => resolveReport(r.id, 'dismissed')}>Dismiss</button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === 'feedback' && <Inbox activeId={activeFeedbackId} />}

      {tab === 'weekly' && (
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Weekly Challenge History</h3>
          <div className="u-table-wrap">
            <table className="u-table">
              <thead><tr><th>Week</th><th>Participants</th><th>Top Score</th><th>Avg Score</th></tr></thead>
              <tbody>
                {weeklyList.map((w) => (
                  <tr key={w.week}><td className="num">{w.week}</td><td className="num">{w.participants}</td><td className="num">{w.top_score}/25</td><td className="num">{w.avg_score}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'battles' && (
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Live Battle Monitoring</h3>
          <div className="u-table-wrap">
            <table className="u-table">
              <thead><tr><th>Room Code</th><th>Status</th><th>Difficulty</th><th>Questions</th><th>Players</th></tr></thead>
              <tbody>
                {battles.map((b) => (
                  <tr key={b.id}><td className="num">{b.room_code}</td><td><span className="u-pill">{b.status}</span></td><td>{b.difficulty}</td><td className="num">{b.question_count}</td><td className="num">{b.player_count}/2</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'certificates' && (
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Issued Certificates</h3>
          <div className="u-table-wrap">
            <table className="u-table">
              <thead><tr><th>ID</th><th>Student</th><th>Title</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {certs.map((c) => (
                  <tr key={c.id}>
                    <td className="num">{c.id}</td>
                    <td>{c.student_name}</td>
                    <td>{c.title}</td>
                    <td><span className={`u-pill ${c.revoked ? 'err' : 'good'}`}>{c.revoked ? 'Revoked' : 'Valid'}</span></td>
                    <td>
                      {!c.revoked && (
                        <button
                          type="button"
                          className="btn"
                          onClick={() => setConfirmState({
                            title: 'Revoke Certificate',
                            message: `Revoke certificate ${c.id}? Public verification will mark it revoked.`,
                            danger: true,
                            onConfirm: async () => {
                              setConfirmState(null);
                              try {
                                await apiJson(`admin/certificates/${encodeURIComponent(c.id)}/revoke`, { method: 'POST', body: { reason: 'Revoked by administrator' } });
                                onNotify?.('Certificate revoked.', 'good');
                                loadTab('certificates');
                              } catch (e) { onNotify?.(e.message, 'err'); }
                            },
                          })}
                        >
                          Revoke
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'announcements' && (
        <section className="sheet">
          <form onSubmit={createAnnouncement} style={{ display: 'grid', gap: 10, marginBottom: 18 }}>
            <h3 style={{ margin: 0 }}>Publish Platform Announcement</h3>
            <input className="field" placeholder="Announcement title" value={annForm.title} onChange={(e) => setAnnForm((a) => ({ ...a, title: e.target.value }))} required />
            <textarea className="field" rows={2} placeholder="Announcement details..." value={annForm.body} onChange={(e) => setAnnForm((a) => ({ ...a, body: e.target.value }))} required />
            <div><button type="submit" className="btn primary">Publish Announcement</button></div>
          </form>
          {announcements.map((a) => (
            <div key={a.id} style={{ padding: '10px 0', borderTop: '1px solid var(--u-border)' }}>
              <div className="row spread"><strong>{a.title}</strong><span className="u-pill">{a.active ? 'Active' : 'Archived'}</span></div>
              <p className="sub" style={{ margin: '4px 0 0' }}>{a.body}</p>
            </div>
          ))}
        </section>
      )}

      {tab === 'backups' && (
        <section className="sheet">
          <div className="row spread" style={{ marginBottom: 12 }}>
            <h3 style={{ margin: 0 }}>Database Backup & Recovery</h3>
            <button type="button" className="btn primary" onClick={createBackup}>Create Backup Now</button>
          </div>
          <div className="u-table-wrap">
            <table className="u-table">
              <thead><tr><th>Filename</th><th>Size</th><th>Integrity</th><th>Action</th></tr></thead>
              <tbody>
                {backups.map((b) => (
                  <tr key={b.id}>
                    <td className="num">{b.filename}</td>
                    <td className="num">{Math.round(b.size_bytes / 1024)} KB</td>
                    <td><span className={`u-pill ${b.integrity_ok ? 'good' : 'err'}`}>{b.integrity_ok ? 'OK' : 'FAIL'}</span></td>
                    <td><button type="button" className="btn" onClick={() => testRestore(b.filename)}>Test Isolated Restore</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'health' && health && (
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>System Health</h3>
          <div className="u-grid-3">
            <div className="u-stat-card"><div className="u-stat-label">SQLite DB Size</div><div className="u-stat-val num">{Math.round(health.db_size_bytes / 1024)} KB</div></div>
            <div className="u-stat-card"><div className="u-stat-label">Migration Version</div><div className="u-stat-val num">v{health.migration_version}</div></div>
            <div className="u-stat-card"><div className="u-stat-label">DB Integrity</div><div className="u-stat-val">{health.db_integrity}</div></div>
            <div className="u-stat-card"><div className="u-stat-label">AptiAI Provider</div><div className="u-stat-val">{health.ai_configured ? 'Configured' : 'Local Fallback'}</div></div>
            <div className="u-stat-card"><div className="u-stat-label">SMTP Mail</div><div className="u-stat-val">{health.smtp_configured ? 'Configured' : 'Optional / Off'}</div></div>
            <div className="u-stat-card"><div className="u-stat-label">Firebase Project</div><div className="u-stat-val">{health.firebase_project}</div></div>
          </div>
        </section>
      )}

      {tab === 'ai' && <section className="sheet"><AdminAIManagement onNotify={onNotify} /></section>}

      {tab === 'security' && <SecurityCenter user={user} />}

      <ConfirmDialog
        open={Boolean(confirmState)}
        title={confirmState?.title || ''}
        message={confirmState?.message || ''}
        danger={confirmState?.danger}
        onConfirm={confirmState?.onConfirm}
        onCancel={() => setConfirmState(null)}
      />
    </div>
  );
}
