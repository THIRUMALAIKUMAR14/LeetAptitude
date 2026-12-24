import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  ArrowLeft,
  Bell,
  CheckCircle2,
  Edit3,
  Fingerprint,
  History,
  KeyRound,
  Laptop,
  Lock,
  LogOut,
  Plus,
  RefreshCw,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Trash2,
} from 'lucide-react';
import { OtpCodeInput, RecoveryCodesPanel, downloadRecoveryCodesTxt } from './adminMfa';
import { adminApi, isWebAuthnSupported, registerPasskeyFlow } from './webauthn';

export function SecurityCenter({ onBackToInbox, onSessionExpired, onLogout }) {
  const [overview, setOverview] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [history, setHistory] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState({ msg: '', good: false });

  // Re-authentication state for sensitive actions
  const [reauthOpen, setReauthOpen] = useState(false);
  const [reauthPw, setReauthPw] = useState('');
  const [reauthCode, setReauthCode] = useState('');
  const [reauthBusy, setReauthBusy] = useState(false);

  // Passkey state
  const [pkName, setPkName] = useState('');
  const [pkBusy, setPkBusy] = useState(false);
  const [renamingId, setRenamingId] = useState(null);
  const [renameVal, setRenameVal] = useState('');

  // Recovery codes regeneration
  const [rcPassword, setRcPassword] = useState('');
  const [rcBusy, setRcBusy] = useState(false);
  const [newRecoveryCodes, setNewRecoveryCodes] = useState(null);
  const [rcCopied, setRcCopied] = useState(false);

  // Change password state
  const [pwForm, setPwForm] = useState({ current: '', next: '', confirm: '', code: '' });
  const [pwBusy, setPwBusy] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      const [ov, sess, hist, notifs] = await Promise.all([
        adminApi('admin/security/overview'),
        adminApi('admin/security/sessions'),
        adminApi('admin/security/history'),
        adminApi('notifications'),
      ]);
      setOverview(ov);
      setSessions(sess.sessions || []);
      setHistory(hist.events || []);
      setNotifications((notifs.items || []).filter((n) => n.kind === 'security'));
    } catch (err) {
      if (err?.status === 401) {
        onSessionExpired?.();
        return;
      }
      setBanner({ msg: err?.message || 'Could not load security center data.', good: false });
    } finally {
      setLoading(false);
    }
  }, [onSessionExpired]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  function notify(msg, good = false) {
    setBanner({ msg, good });
  }

  async function handleReauth(e) {
    e.preventDefault();
    setReauthBusy(true);
    try {
      await adminApi('admin/security/reauth', {
        method: 'POST',
        body: { password: reauthPw, totp_code: reauthCode },
      });
      setReauthOpen(false);
      setReauthPw('');
      setReauthCode('');
      notify('Identity verified for sensitive security actions.', true);
      await loadAll();
    } catch (err) {
      if (err?.status === 401 && err?.message?.toLowerCase().includes('expired')) {
        onSessionExpired?.();
        return;
      }
      notify(err?.message || 'Verification failed.', false);
    } finally {
      setReauthBusy(false);
    }
  }

  async function handleAddPasskey(e) {
    e.preventDefault();
    setPkBusy(true);
    try {
      await registerPasskeyFlow(pkName.trim() || 'Windows Hello / Security Key');
      setPkName('');
      notify('Passkey registered successfully.', true);
      await loadAll();
    } catch (err) {
      if (err?.status === 403 && err?.message?.toLowerCase().includes('recent strong')) {
        setReauthOpen(true);
      }
      notify(err?.message || 'Could not register passkey.', false);
    } finally {
      setPkBusy(false);
    }
  }

  async function handleRenamePasskey(id) {
    if (!renameVal.trim()) return;
    try {
      await adminApi(`admin/passkeys/${id}`, {
        method: 'PATCH',
        body: { name: renameVal.trim() },
      });
      setRenamingId(null);
      setRenameVal('');
      notify('Passkey renamed.', true);
      await loadAll();
    } catch (err) {
      if (err?.status === 403 && err?.message?.toLowerCase().includes('recent strong')) setReauthOpen(true);
      notify(err?.message || 'Could not rename passkey.', false);
    }
  }

  async function handleDeletePasskey(id) {
    try {
      await adminApi(`admin/passkeys/${id}`, { method: 'DELETE' });
      notify('Passkey removed.', true);
      await loadAll();
    } catch (err) {
      if (err?.status === 403 && err?.message?.toLowerCase().includes('recent strong')) setReauthOpen(true);
      notify(err?.message || 'Could not remove passkey.', false);
    }
  }

  async function handleRevokeSession(mode, sessionId = null) {
    try {
      const res = await adminApi('admin/security/sessions/revoke', {
        method: 'POST',
        body: { mode, session_id: sessionId },
      });
      if (res.logged_out_current) {
        onLogout?.();
        return;
      }
      notify(
        mode === 'others'
          ? `Logged out ${res.revoked ?? 0} other device(s).`
          : 'Selected session logged out.',
        true
      );
      await loadAll();
    } catch (err) {
      if (err?.status === 403 && err?.message?.toLowerCase().includes('recent strong')) setReauthOpen(true);
      notify(err?.message || 'Could not revoke session.', false);
    }
  }

  async function handleRegenerateRecovery(e) {
    e.preventDefault();
    setRcBusy(true);
    try {
      const res = await adminApi('admin/security/recovery-codes/regenerate', {
        method: 'POST',
        body: { password: rcPassword },
      });
      setNewRecoveryCodes(res.recovery_codes || []);
      setRcPassword('');
      notify('Generated 10 new recovery codes. Previous codes are now invalid.', true);
      await loadAll();
    } catch (err) {
      if (err?.status === 403 && err?.message?.toLowerCase().includes('recent strong')) setReauthOpen(true);
      notify(err?.message || 'Could not regenerate recovery codes.', false);
    } finally {
      setRcBusy(false);
    }
  }

  async function handleChangePassword(e) {
    e.preventDefault();
    if (pwForm.next.length < 12) {
      notify('New administrator password must be at least 12 characters.', false);
      return;
    }
    if (pwForm.next !== pwForm.confirm) {
      notify('New passwords do not match.', false);
      return;
    }
    if (pwForm.code.length !== 6) {
      notify('Enter the 6-digit Google Authenticator code.', false);
      return;
    }
    setPwBusy(true);
    try {
      await adminApi('admin/security/password', {
        method: 'POST',
        body: {
          current_password: pwForm.current,
          new_password: pwForm.next,
          totp_code: pwForm.code,
        },
      });
      setPwForm({ current: '', next: '', confirm: '', code: '' });
      notify('Administrator password updated. Other active sessions were logged out.', true);
      await loadAll();
    } catch (err) {
      notify(err?.message || 'Could not update password.', false);
    } finally {
      setPwBusy(false);
    }
  }

  return (
    <div className="security-center">
      <div className="row spread" style={{ marginBottom: 16, flexWrap: 'wrap', gap: 12 }}>
        <button type="button" className="back" onClick={onBackToInbox} style={{ margin: 0 }}>
          <ArrowLeft size={16} strokeWidth={1.75} /> Back to Feedback Inbox
        </button>
        <div className="row" style={{ gap: 10 }}>
          {overview && !overview.recent_auth_valid && (
            <button type="button" className="btn" onClick={() => setReauthOpen(true)}>
              <Lock size={15} /> Verify Identity
            </button>
          )}
          <button type="button" className="btn btn-pill-sm" onClick={loadAll}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>

      <h1>Security Center</h1>
      <p className="sub" style={{ marginTop: -8, marginBottom: 20 }}>
        Administrator account protection, multi-factor authentication, passkeys, active devices, and audit logs.
      </p>

      {banner.msg && (
        <div
          role="status"
          className={`sheet ${banner.good ? 'sec-banner-good' : 'sec-banner-warn'}`}
          style={{ padding: '12px 18px', marginBottom: 18 }}
        >
          {banner.msg}
        </div>
      )}

      {reauthOpen && (
        <section className="sheet sec-reauth-card" style={{ marginBottom: 22 }}>
          <div className="row spread">
            <h2 style={{ margin: 0 }}>Verify Your Identity</h2>
            <button type="button" className="btn btn-pill-sm" onClick={() => setReauthOpen(false)}>
              Cancel
            </button>
          </div>
          <p className="sub">
            Sensitive security actions require recent strong authentication (within 10 minutes).
          </p>
          <form onSubmit={handleReauth} className="sec-form-grid">
            <label>
              Administrator Password
              <input
                className="field"
                type="password"
                value={reauthPw}
                onChange={(e) => setReauthPw(e.target.value)}
                required
              />
            </label>
            <div>
              <span className="sub" style={{ display: 'block', marginBottom: 6 }}>
                Google Authenticator (6-digit code)
              </span>
              <OtpCodeInput value={reauthCode} onChange={setReauthCode} disabled={reauthBusy} autoFocus={false} />
            </div>
            <div>
              <button className="btn primary" disabled={reauthBusy || reauthCode.length !== 6}>
                {reauthBusy ? 'Verifying…' : 'Confirm Identity'}
              </button>
            </div>
          </form>
        </section>
      )}

      {loading ? (
        <section className="sheet">
          <p className="sub">Loading Security Center…</p>
        </section>
      ) : (
        <>
          {/* 1. Security Overview */}
          <section className="sheet sec-section">
            <div className="sec-head">
              <ShieldCheck size={20} strokeWidth={1.85} />
              <h2>1. Security Overview</h2>
              <span className={`sec-pill ${overview?.totp_enabled ? 'is-good' : 'is-warn'}`}>
                {overview?.totp_enabled ? 'Protected' : 'Action Required'}
              </span>
            </div>
            <div className="sec-stats-grid">
              <div className="sec-stat-card">
                <span className="sub">Two-Factor Authentication</span>
                <strong>{overview?.totp_enabled ? 'Enabled' : 'Disabled'}</strong>
              </div>
              <div className="sec-stat-card">
                <span className="sub">Authenticator</span>
                <strong>{overview?.authenticator || 'Not configured'}</strong>
              </div>
              <div className="sec-stat-card">
                <span className="sub">Active Sessions</span>
                <strong className="num">{overview?.active_sessions ?? 0}</strong>
              </div>
              <div className="sec-stat-card">
                <span className="sub">Recovery Codes Remaining</span>
                <strong className="num">{overview?.recovery_codes_remaining ?? 0}</strong>
              </div>
              <div className="sec-stat-card">
                <span className="sub">Registered Passkeys</span>
                <strong className="num">{overview?.passkeys_count ?? 0}</strong>
              </div>
              <div className="sec-stat-card">
                <span className="sub">Last Successful Login</span>
                <strong style={{ fontSize: '0.92rem' }}>
                  {overview?.last_successful_login?.time_ist || 'No recorded logins'}
                </strong>
              </div>
            </div>
          </section>

          {/* 2. Two-Factor Authentication */}
          <section className="sheet sec-section">
            <div className="sec-head">
              <Shield size={20} strokeWidth={1.85} />
              <h2>2. Two-Factor Authentication</h2>
            </div>
            <div className="sec-kv-list">
              <div>
                <span className="sub">Method</span>
                <strong>Google Authenticator (30s TOTP, encrypted at rest)</strong>
              </div>
              <div>
                <span className="sub">Status</span>
                <strong className={overview?.totp_enabled ? 'good' : 'warn'}>
                  {overview?.totp_enabled ? 'Mandatory & Active' : 'Not Enrolled'}
                </strong>
              </div>
              <div>
                <span className="sub">Enrolled On (IST)</span>
                <strong>{overview?.enrolled_at_ist || '—'}</strong>
              </div>
              <div>
                <span className="sub">Recent Strong Verification</span>
                <strong>
                  {overview?.recent_auth_valid ? (
                    <span className="good">Verified (valid for sensitive actions)</span>
                  ) : (
                    <button type="button" className="btn btn-pill-sm" onClick={() => setReauthOpen(true)}>
                      Verify now
                    </button>
                  )}
                </strong>
              </div>
            </div>
          </section>

          {/* 3. Passkey Management */}
          <section className="sheet sec-section">
            <div className="sec-head">
              <Fingerprint size={20} strokeWidth={1.85} />
              <h2>3. Passkey Management</h2>
            </div>
            <p className="sub">
              Register Windows Hello, Touch ID, Face ID, device PIN, or a hardware security key as a strong passwordless sign-in option.
            </p>
            {!isWebAuthnSupported() ? (
              <p className="warn">WebAuthn passkeys are not supported in this browser.</p>
            ) : (
              <form onSubmit={handleAddPasskey} className="row" style={{ gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
                <input
                  className="field"
                  style={{ maxWidth: 280 }}
                  type="text"
                  placeholder="Passkey name (e.g. Windows Hello)"
                  value={pkName}
                  onChange={(e) => setPkName(e.target.value)}
                  maxLength={64}
                />
                <button className="btn primary" disabled={pkBusy}>
                  <Plus size={15} /> {pkBusy ? 'Waiting for device…' : 'Add Passkey'}
                </button>
              </form>
            )}

            {overview?.passkeys?.length === 0 ? (
              <p className="sub">No passkeys registered yet.</p>
            ) : (
              <div className="sec-list">
                {overview?.passkeys?.map((pk) => (
                  <div key={pk.id} className="sec-list-item">
                    <div>
                      {renamingId === pk.id ? (
                        <div className="row" style={{ gap: 8 }}>
                          <input
                            className="field"
                            value={renameVal}
                            onChange={(e) => setRenameVal(e.target.value)}
                            maxLength={64}
                          />
                          <button type="button" className="btn primary btn-pill-sm" onClick={() => handleRenamePasskey(pk.id)}>
                            Save
                          </button>
                          <button type="button" className="btn btn-pill-sm" onClick={() => setRenamingId(null)}>
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <>
                          <strong>{pk.name}</strong>
                          <div className="sub">
                            Added: {pk.created_at_ist}
                            {pk.last_used_at_ist ? ` · Last used: ${pk.last_used_at_ist}` : ' · Never used'}
                          </div>
                        </>
                      )}
                    </div>
                    <div className="row" style={{ gap: 8 }}>
                      <button
                        type="button"
                        className="btn btn-pill-sm"
                        onClick={() => {
                          setRenamingId(pk.id);
                          setRenameVal(pk.name);
                        }}
                      >
                        <Edit3 size={13} /> Rename
                      </button>
                      <button type="button" className="btn btn-pill-sm" onClick={() => handleDeletePasskey(pk.id)}>
                        <Trash2 size={13} /> Remove
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 4. Active Devices */}
          <section className="sheet sec-section">
            <div className="row spread" style={{ flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
              <div className="sec-head" style={{ marginBottom: 0 }}>
                <Laptop size={20} strokeWidth={1.85} />
                <h2>4. Active Devices & Sessions</h2>
              </div>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn btn-pill-sm"
                  disabled={sessions.length <= 1}
                  onClick={() => handleRevokeSession('others')}
                >
                  Logout all other devices
                </button>
                <button type="button" className="btn btn-pill-sm" onClick={() => handleRevokeSession('all')}>
                  <LogOut size={13} /> Logout all devices
                </button>
              </div>
            </div>
            <div className="sec-list">
              {sessions.map((s) => (
                <div key={s.session_id} className={`sec-list-item${s.is_current ? ' is-current' : ''}`}>
                  <div className="row" style={{ gap: 12 }}>
                    {s.device_type === 'Mobile' ? <Smartphone size={18} /> : <Laptop size={18} />}
                    <div>
                      <strong>
                        {s.browser} on {s.os} ({s.device_type})
                        {s.is_current && <span className="sec-pill is-good" style={{ marginLeft: 8 }}>Current session</span>}
                      </strong>
                      <div className="sub">
                        IP: {s.ip_address} · Method: {s.auth_method} · Last activity: {s.last_activity_ist}
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-pill-sm"
                    onClick={() => handleRevokeSession('single', s.session_id)}
                  >
                    Logout session
                  </button>
                </div>
              ))}
            </div>
          </section>

          {/* 5. Login History */}
          <section className="sheet sec-section">
            <div className="sec-head">
              <History size={20} strokeWidth={1.85} />
              <h2>5. Login History & Security Audit</h2>
            </div>
            {history.length === 0 ? (
              <p className="sub">No security events recorded yet.</p>
            ) : (
              <div className="sec-table-wrap">
                <table className="sec-table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Time (IST)</th>
                      <th>Event</th>
                      <th>Browser / OS</th>
                      <th>Device</th>
                      <th>IP Address</th>
                      <th>Method</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((ev) => (
                      <tr key={ev.id}>
                        <td>{ev.date_ist}</td>
                        <td className="num">{ev.time_ist}</td>
                        <td>{ev.event_type.replaceAll('_', ' ')}</td>
                        <td>{ev.browser} · {ev.os}</td>
                        <td>{ev.device_type}</td>
                        <td className="num">{ev.ip_address}</td>
                        <td>{ev.auth_method}</td>
                        <td>
                          <span className={`sec-pill ${ev.success ? 'is-good' : 'is-warn'}`}>
                            {ev.success ? 'Success' : 'Failed'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 6. Recovery Codes */}
          <section className="sheet sec-section">
            <div className="sec-head">
              <KeyRound size={20} strokeWidth={1.85} />
              <h2>6. Emergency Recovery Codes</h2>
            </div>
            <p className="sub">
              Remaining single-use recovery codes: <strong className="num">{overview?.recovery_codes_remaining ?? 0}</strong>
              {overview?.recovery_generated_at_ist ? ` · Last generated: ${overview.recovery_generated_at_ist}` : ''}
            </p>
            <form onSubmit={handleRegenerateRecovery} className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
              <input
                className="field"
                style={{ maxWidth: 260 }}
                type="password"
                placeholder="Confirm administrator password"
                value={rcPassword}
                onChange={(e) => setRcPassword(e.target.value)}
                required
              />
              <button className="btn" disabled={rcBusy}>
                {rcBusy ? 'Generating…' : 'Regenerate 10 Recovery Codes'}
              </button>
            </form>
            {newRecoveryCodes && (
              <div style={{ marginTop: 14 }}>
                <p className="warn" style={{ marginBottom: 8 }}>
                  Save these new codes now. Previous recovery codes have been invalidated.
                </p>
                <RecoveryCodesPanel
                  codes={newRecoveryCodes}
                  copied={rcCopied}
                  onCopy={() => {
                    navigator.clipboard?.writeText(newRecoveryCodes.join('\n')).then(() => {
                      setRcCopied(true);
                      setTimeout(() => setRcCopied(false), 2000);
                    });
                  }}
                  onDownload={() => downloadRecoveryCodesTxt(newRecoveryCodes)}
                />
              </div>
            )}
          </section>

          {/* 7. Security Notifications */}
          <section className="sheet sec-section">
            <div className="sec-head">
              <Bell size={20} strokeWidth={1.85} />
              <h2>7. Security Notifications</h2>
            </div>
            {notifications.length === 0 ? (
              <p className="sub">No security notifications yet.</p>
            ) : (
              <div className="sec-list">
                {notifications.map((n) => (
                  <div key={n.id} className="sec-list-item">
                    <div className="row" style={{ gap: 10 }}>
                      {n.meta?.status?.toLowerCase().includes('fail') || n.meta?.status?.toLowerCase().includes('block') ? (
                        <ShieldAlert size={18} />
                      ) : (
                        <CheckCircle2 size={18} />
                      )}
                      <div>
                        <strong>{n.meta?.event_type || n.title}</strong>
                        <div className="sub">
                          {n.meta?.time_ist || new Date(n.time * 1000).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })}
                          {n.meta?.browser ? ` · ${n.meta.browser} (${n.meta.os})` : ''}
                          {n.meta?.ip ? ` · IP: ${n.meta.ip}` : ''}
                        </div>
                      </div>
                    </div>
                    <span className="sec-pill is-good">{n.meta?.status || 'Recorded'}</span>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 8. Change Password */}
          <section className="sheet sec-section">
            <div className="sec-head">
              <Activity size={20} strokeWidth={1.85} />
              <h2>8. Change Administrator Password</h2>
            </div>
            <form onSubmit={handleChangePassword} className="sec-form-grid">
              <label>
                Current Password
                <input
                  className="field"
                  type="password"
                  value={pwForm.current}
                  onChange={(e) => setPwForm((p) => ({ ...p, current: e.target.value }))}
                  required
                />
              </label>
              <label>
                New Password (min 12 characters)
                <input
                  className="field"
                  type="password"
                  minLength={12}
                  value={pwForm.next}
                  onChange={(e) => setPwForm((p) => ({ ...p, next: e.target.value }))}
                  required
                />
              </label>
              <label>
                Confirm New Password
                <input
                  className="field"
                  type="password"
                  minLength={12}
                  value={pwForm.confirm}
                  onChange={(e) => setPwForm((p) => ({ ...p, confirm: e.target.value }))}
                  required
                />
              </label>
              <div>
                <span className="sub" style={{ display: 'block', marginBottom: 6 }}>
                  Google Authenticator Code
                </span>
                <OtpCodeInput
                  value={pwForm.code}
                  onChange={(code) => setPwForm((p) => ({ ...p, code }))}
                  disabled={pwBusy}
                  autoFocus={false}
                />
              </div>
              <div>
                <button className="btn primary" disabled={pwBusy}>
                  {pwBusy ? 'Updating…' : 'Update Password'}
                </button>
              </div>
            </form>
          </section>
        </>
      )}
    </div>
  );
}
