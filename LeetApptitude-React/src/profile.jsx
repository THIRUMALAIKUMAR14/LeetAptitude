import React, { useEffect, useState } from 'react';
import { ArrowLeft, ArrowUpRight, Award, Download, ExternalLink, FileCheck, LogOut, Menu, ShieldCheck } from 'lucide-react';
import { topics } from './topicsMeta';
import { Game } from './game';
import { NotificationBell } from './notifications';
import { ActivityHeatmap } from './components/ActivityHeatmap';
import { AchievementGallery } from './components/AchievementBadges';
import { apiJson } from './components/SharedUI';

function Avatar({ user, large = false }) {
  const [imgFailed, setImgFailed] = React.useState(false);
  const initial = (user?.name?.trim()?.[0] || user?.email?.trim()?.[0] || 'S').toUpperCase();
  const cls = large ? 'avatar avatar-lg' : 'avatar';
  if (user?.picture && !imgFailed) {
    return (
      <img
        className={`${cls} avatar-img`}
        src={user.picture}
        alt=""
        referrerPolicy="no-referrer"
        onError={() => setImgFailed(true)}
      />
    );
  }
  return <span className={cls} aria-hidden="true">{initial}</span>;
}

export function TopNav({ user, fireOpen, onOpenFire, onSelectThread, notifRefresh, logout, activeMock, onToggleSidebar }) {
  const g = React.useContext(Game);
  const fireStreak = g?.fire_streak ?? 0;

  return (
    <header className="site-header">
      <nav className="top-nav" aria-label="Main navigation">
        <div className="row" style={{ gap: 8 }}>
          {!activeMock && onToggleSidebar && (
            <button
              type="button"
              className="btn u-mobile-menu-btn"
              style={{ padding: '7px 10px' }}
              onClick={onToggleSidebar}
              aria-label="Toggle navigation menu"
            >
              <Menu size={18} />
            </button>
          )}
          <button
            type="button"
            className="brand-link"
            data-action={user.admin || activeMock ? undefined : 'go:home'}
          >
            <span className="logo-mark" aria-hidden="true">∑</span>
            <span className="brand-name">LeetApptitude</span>
          </button>
        </div>

        {!activeMock && (
          <div className="nav-actions">
            {!user.admin && (
              <button
                type="button"
                className="btn fire-btn"
                onClick={onOpenFire}
                aria-haspopup="dialog"
                aria-expanded={fireOpen}
                aria-label={`Daily streak: ${fireStreak}`}
              >
                <span aria-hidden="true">🔥</span>
                <span className="num">{fireStreak}</span>
              </button>
            )}
            {user.admin && (
              <>
                <button type="button" className="btn btn-pill-sm" data-action="go:admin">
                  <ShieldCheck size={15} strokeWidth={1.75} aria-hidden="true" />
                  <span>Admin Dashboard</span>
                </button>
                <button type="button" className="btn btn-pill-sm" data-action="go:security">
                  <ShieldCheck size={15} strokeWidth={1.75} aria-hidden="true" />
                  <span>Security Center</span>
                </button>
              </>
            )}
            <NotificationBell onSelectThread={onSelectThread} refreshSignal={notifRefresh} />
            {!user.admin && (
              <button type="button" aria-label="My Profile" className="btn profile-btn" data-action="go:profile">
                <Avatar user={user} />
                <span>My Profile</span>
              </button>
            )}
            <button type="button" aria-label="Log out" className="btn btn-pill-sm" onClick={logout}>
              <LogOut size={15} strokeWidth={1.75} aria-hidden="true" />
              <span>Log out</span>
            </button>
          </div>
        )}
      </nav>
    </header>
  );
}

export function ProfilePage({ user, weekly, weeklyLoading, weeklyError, onRetryWeekly, onNotify }) {
  const g = React.useContext(Game);
  const fireStreak = g?.fire_streak ?? 0;
  const weeklyStreak = weekly?.streak ?? 0;
  const badges = (weekly?.history || []).filter((item) => item.badge);

  const [profileData, setProfileData] = useState(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ name: user?.name || '', username: '', college_name: '', department: '', graduation_year: '', bio: '' });
  const [saving, setSaving] = useState(false);

  async function loadProfile() {
    try {
      const res = await apiJson('profile');
      setProfileData(res);
      setForm({
        name: res.user?.name || user?.name || '',
        username: res.profile?.username || '',
        college_name: res.profile?.college_name || '',
        department: res.profile?.department || '',
        graduation_year: res.profile?.graduation_year ? String(res.profile.graduation_year) : '',
        bio: res.profile?.bio || '',
      });
    } catch {
      // keep fallback
    }
  }

  useEffect(() => {
    loadProfile();
  }, []);

  async function saveProfile(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiJson('profile', {
        method: 'PUT',
        body: {
          name: form.name,
          username: form.username,
          college_name: form.college_name,
          department: form.department,
          graduation_year: form.graduation_year ? Number(form.graduation_year) : null,
          bio: form.bio,
        },
      });
      setEditing(false);
      onNotify?.('Profile updated.', 'good');
      loadProfile();
    } catch (err) {
      onNotify?.(err.message || 'Could not update profile.', 'err');
    } finally {
      setSaving(false);
    }
  }

  async function claimRoadmapCert() {
    try {
      await apiJson('certificates/claim', {
        method: 'POST',
        body: { cert_type: 'roadmap_complete', reference_key: 'all' },
      });
      onNotify?.('Roadmap certificate issued!', 'good');
      loadProfile();
    } catch (err) {
      onNotify?.(err.message, 'warn');
    }
  }

  const learnCounts = {};
  for (const id of g?.learn_solved || []) {
    const c = Number(id.split('-')[0]);
    learnCounts[c] = (learnCounts[c] || 0) + 1;
  }
  const learnTopics = topics
    .map(([name], c) => {
      const solved = learnCounts[c] || 0;
      const total = g?.totals?.[c] || 0;
      const pct = total ? Math.round((solved / total) * 100) : 0;
      return { c, name, solved, total, pct };
    })
    .filter((item) => item.solved >= 1 && item.total > 0);

  const totalLearnSolved = (g?.learn_solved || []).length;
  const totalEligible = (g?.totals || []).reduce((sum, n) => sum + n, 0);
  const overallPct = totalEligible ? Math.round((totalLearnSolved / totalEligible) * 100) : 0;
  const pStats = profileData?.stats || {};
  const certs = profileData?.certificates || [];

  return (
    <>
      <button type="button" className="back" data-action="go:home">
        <ArrowLeft size={16} strokeWidth={1.75} /> Home
      </button>
      <div className="row spread" style={{ marginBottom: 12 }}>
        <h1 style={{ margin: 0 }}>My Profile</h1>
        <button type="button" className="btn" onClick={() => setEditing((v) => !v)}>
          {editing ? 'Cancel' : 'Edit Profile'}
        </button>
      </div>

      <section className="sheet">
        <div className="profile-identity">
          <Avatar user={user} large />
          <div>
            <h2>{profileData?.user?.name || user.name || 'Student account'}</h2>
            {profileData?.profile?.username && <div className="u-pill">@{profileData.profile.username}</div>}
            <p className="sub" style={{ margin: '4px 0 0', overflowWrap: 'anywhere' }}>{user.email}</p>
            {(profileData?.profile?.college_name || profileData?.profile?.department) && (
              <p className="sub" style={{ margin: '4px 0 0' }}>
                {[profileData.profile.college_name, profileData.profile.department, profileData.profile.graduation_year].filter(Boolean).join(' · ')}
              </p>
            )}
          </div>
        </div>

        {editing && (
          <form onSubmit={saveProfile} style={{ marginTop: 16, display: 'grid', gap: 10 }}>
            <div className="u-grid-2">
              <label>Full Name<input className="field" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} /></label>
              <label>Username<input className="field" value={form.username} placeholder="e.g. arjun_2027" onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))} /></label>
              <label>College Name<input className="field" value={form.college_name} onChange={(e) => setForm((f) => ({ ...f, college_name: e.target.value }))} /></label>
              <label>Department<input className="field" value={form.department} onChange={(e) => setForm((f) => ({ ...f, department: e.target.value }))} /></label>
              <label>Graduation Year<input className="field" type="number" min="1990" max="2040" value={form.graduation_year} onChange={(e) => setForm((f) => ({ ...f, graduation_year: e.target.value }))} /></label>
            </div>
            <label>Bio<textarea className="field" rows={2} value={form.bio} onChange={(e) => setForm((f) => ({ ...f, bio: e.target.value }))} /></label>
            <div><button type="submit" className="btn primary" disabled={saving}>{saving ? 'Saving…' : 'Save Profile'}</button></div>
          </form>
        )}

        <div className="profile-page-stats" style={{ marginTop: 16 }}>
          <div className="profile-stat-box">
            <span className="sub">Daily 🔥 streak</span>
            <strong className="num">{fireStreak}d (Best {pStats.longest_streak ?? fireStreak}d)</strong>
          </div>
          <div className="profile-stat-box">
            <span className="sub">Overall accuracy</span>
            <strong className="num">{pStats.overall_accuracy ?? 0}%</strong>
          </div>
          <div className="profile-stat-box">
            <span className="sub">Unique solved</span>
            <strong className="num">{pStats.unique_solved ?? totalLearnSolved} / {totalEligible}</strong>
          </div>
          <div className="profile-stat-box">
            <span className="sub">Live Battles</span>
            <strong className="num">{pStats.battle_wins ?? 0}W / {pStats.battles_played ?? 0}P</strong>
          </div>
          <div className="profile-stat-box">
            <span className="sub">Weekly streak</span>
            <strong className="num">
              {weeklyLoading && !weekly ? 'Loading…' : `${weeklyStreak} ${weeklyStreak === 1 ? 'week' : 'weeks'}`}
            </strong>
          </div>
          <div className="profile-stat-box">
            <span className="sub">Learn completion</span>
            <strong className="num">{overallPct}%</strong>
          </div>
        </div>
      </section>

      <ActivityHeatmap />

      <AchievementGallery />

      <section className="sheet">
        <div className="row spread" style={{ marginBottom: 10 }}>
          <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <FileCheck size={18} /> Certificates
          </h2>
          <button type="button" className="btn" onClick={claimRoadmapCert}>Claim Roadmap Certificate</button>
        </div>
        {certs.length === 0 ? (
          <p className="sub">Complete 20+ topics or win a Weekly Challenge / Company milestone to earn verifiable PDF certificates.</p>
        ) : (
          <div className="u-grid-2">
            {certs.map((c) => (
              <div key={c.id} className="u-stat-card">
                <div style={{ fontWeight: 700 }}>{c.title}</div>
                <p className="sub" style={{ margin: '4px 0' }}>{c.details}</p>
                <div className="sub" style={{ fontSize: 12 }}>ID: {c.id} · {c.revoked ? 'Revoked' : 'Valid'}</div>
                <div className="row" style={{ marginTop: 10, gap: 8 }}>
                  {!c.revoked && (
                    <a className="btn primary" href={`/api/certificates/${encodeURIComponent(c.id)}/pdf`} target="_blank" rel="noopener">
                      <Download size={14} /> PDF
                    </a>
                  )}
                  <button type="button" className="btn" data-action={`go:verify-certificate/${c.id}`}>
                    <ExternalLink size={14} /> Verify
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="sheet">
        <h2>Started Topic Progress</h2>
        {learnTopics.length === 0 ? (
          <div className="row spread">
            <p className="sub" style={{ margin: 0 }}>Solve a question in Learn to see your topic progress.</p>
            <button type="button" className="btn primary" data-action="go:learn">
              Open Learn <ArrowUpRight size={16} strokeWidth={1.75} />
            </button>
          </div>
        ) : (
          <ul className="profile-learn-list">
            {learnTopics.map((item) => (
              <li key={item.c} className="profile-learn-item">
                <div className="row spread">
                  <span>
                    <strong>{item.name}</strong> · <span className="num">{item.solved} of {item.total} solved · {item.pct}%</span>
                  </span>
                  <button type="button" className="btn btn-pill-sm" data-action={`go:learn/${item.c}/0`}>
                    Open lesson <ArrowUpRight size={14} strokeWidth={1.75} />
                  </button>
                </div>
                <progress className="thin-bar" max={item.total} value={item.solved} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="sheet">
        <div className="row" style={{ gap: 8, marginBottom: 6 }}>
          <Award size={20} strokeWidth={1.75} aria-hidden="true" />
          <h2 style={{ margin: 0 }}>Earned weekly badges</h2>
        </div>
        {weeklyLoading && !weekly ? (
          <p className="sub">Loading weekly badges…</p>
        ) : weeklyError ? (
          <p className="warn" role="alert">
            {weeklyError}{' '}
            <button type="button" className="btn btn-pill-sm" onClick={onRetryWeekly}>Retry</button>
          </p>
        ) : badges.length === 0 ? (
          <p className="sub">No weekly badges earned yet. Participate in a Sunday Weekly Challenge to earn Gold, Silver, or Bronze badges.</p>
        ) : (
          <ul className="profile-badge-list">
            {badges.map((item) => (
              <li key={item.week} className={`profile-badge-row badge-${item.badge.toLowerCase()}`}>
                <span className="badge-medal">{item.badge}</span>
                <span className="num">{item.week} · {item.score}/25 · Rank {item.rank}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
