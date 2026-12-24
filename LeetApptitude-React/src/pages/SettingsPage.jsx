import React, { useEffect, useState } from 'react';
import { Bell, Moon, Settings, Shield, Sun } from 'lucide-react';
import { SkeletonBlock, apiJson, applyTheme } from '../components/SharedUI';

export default function SettingsPage({ onNotify }) {
  const [prefs, setPrefs] = useState({ theme: 'system', reduced_motion: false, preferred_difficulty: 'adaptive' });
  const [notifPrefs, setNotifPrefs] = useState(null);
  const [privacy, setPrivacy] = useState({ public_profile: true, anonymous_leaderboard: false, anonymous_alias: '' });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    Promise.all([
      apiJson('preferences'),
      apiJson('notifications/preferences'),
      apiJson('profile'),
    ])
      .then(([p, np, prof]) => {
        setPrefs(p);
        setNotifPrefs(np);
        if (prof?.profile) {
          setPrivacy({
            public_profile: Boolean(prof.profile.public_profile),
            anonymous_leaderboard: Boolean(prof.profile.anonymous_leaderboard),
            anonymous_alias: prof.profile.anonymous_alias || '',
          });
        }
      })
      .catch((e) => onNotify?.(e.message, 'err'))
      .finally(() => setLoading(false));
  }, []);

  async function saveAppearance(next) {
    setPrefs(next);
    applyTheme(next.theme, next.reduced_motion);
    try {
      await apiJson('preferences', { method: 'PUT', body: next });
      onNotify?.('Appearance preferences saved.', 'good');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function toggleNotif(key) {
    const next = { ...notifPrefs, [key]: !notifPrefs[key] };
    setNotifPrefs(next);
    try {
      await apiJson('notifications/preferences', { method: 'PUT', body: { [key]: next[key] } });
      onNotify?.('Notification preference updated.', 'good');
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function savePrivacy(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await apiJson('profile', { method: 'PUT', body: privacy });
      onNotify?.('Privacy settings saved.', 'good');
    } catch (err) {
      onNotify?.(err.message, 'err');
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <SkeletonBlock rows={4} />;

  return (
    <div>
      <h1 style={{ margin: '0 0 14px', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Settings size={24} /> Settings & Preferences
      </h1>

      <section className="sheet">
        <h2 style={{ marginTop: 0 }}>Appearance & Accessibility</h2>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
          {[
            ['light', 'Light Mode', Sun],
            ['dark', 'Dark Mode', Moon],
            ['system', 'System Default', Settings],
          ].map(([k, lbl, Icon]) => (
            <button
              key={k}
              type="button"
              className={`btn ${prefs.theme === k ? 'primary' : ''}`}
              onClick={() => saveAppearance({ ...prefs, theme: k })}
            >
              <Icon size={15} /> {lbl}
            </button>
          ))}
        </div>

        <label className="row" style={{ gap: 8, cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={prefs.reduced_motion}
            onChange={(e) => saveAppearance({ ...prefs, reduced_motion: e.target.checked })}
          />
          <span>Reduce motion and disable floating background animations</span>
        </label>
      </section>

      <section className="sheet">
        <h2 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Shield size={18} /> Leaderboard & Profile Privacy
        </h2>
        <form onSubmit={savePrivacy} style={{ display: 'grid', gap: 10 }}>
          <label className="row" style={{ gap: 8, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={privacy.public_profile}
              onChange={(e) => setPrivacy((p) => ({ ...p, public_profile: e.target.checked }))}
            />
            <span>Show my profile in public rankings</span>
          </label>
          <label className="row" style={{ gap: 8, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={privacy.anonymous_leaderboard}
              onChange={(e) => setPrivacy((p) => ({ ...p, anonymous_leaderboard: e.target.checked }))}
            />
            <span>Use an anonymous display name on the Global Leaderboard</span>
          </label>
          {privacy.anonymous_leaderboard && (
            <label>
              Anonymous Alias (optional)
              <input
                className="field"
                maxLength={40}
                placeholder="e.g. CrystalScholar"
                value={privacy.anonymous_alias}
                onChange={(e) => setPrivacy((p) => ({ ...p, anonymous_alias: e.target.value }))}
              />
            </label>
          )}
          <div><button type="submit" className="btn primary" disabled={saving}>{saving ? 'Saving…' : 'Save Privacy Settings'}</button></div>
        </form>
      </section>

      {notifPrefs && (
        <section className="sheet">
          <h2 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Bell size={18} /> Notification Preferences
          </h2>
          <div style={{ display: 'grid', gap: 8 }}>
            {[
              ['weekly_reminders', 'Weekly Challenge reminders'],
              ['battle_updates', 'Live Battle updates & results'],
              ['achievements_enabled', 'Achievement badge unlocks'],
              ['feedback_replies', 'Administrator feedback replies'],
              ['revision_reminders', 'Spaced revision reminders'],
              ['announcements_enabled', 'Platform announcements'],
              ['email_notifications', 'Email notifications (when SMTP is configured)'],
            ].map(([k, lbl]) => (
              <label key={k} className="row" style={{ gap: 8, cursor: 'pointer' }}>
                <input type="checkbox" checked={Boolean(notifPrefs[k])} onChange={() => toggleNotif(k)} />
                <span>{lbl}</span>
              </label>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
