import React, { useEffect, useRef, useState } from 'react';
import { Check, Copy, Download, Eye, EyeOff, Fingerprint, KeyRound, ShieldCheck } from 'lucide-react';
import { adminApi, isWebAuthnSupported, loginPasskeyFlow } from './webauthn';

export function OtpCodeInput({ value, onChange, disabled, autoFocus = true }) {
  const inputsRef = useRef([]);
  const [slots, setSlots] = useState(() =>
    Array.from({ length: 6 }, (_, i) => (value && value[i] ? value[i] : ''))
  );

  useEffect(() => {
    const joined = slots.join('');
    if ((value || '') !== joined) {
      setSlots(Array.from({ length: 6 }, (_, i) => (value && value[i] ? value[i] : '')));
    }
  }, [value]);

  useEffect(() => {
    if (autoFocus && inputsRef.current[0]) {
      inputsRef.current[0].focus();
    }
  }, [autoFocus]);

  function commitSlots(next) {
    setSlots(next);
    onChange(next.join(''));
  }

  function handleChange(index, e) {
    const raw = e.target.value.replace(/\D/g, '');
    if (!raw) {
      const next = [...slots];
      next[index] = '';
      commitSlots(next);
      return;
    }
    if (raw.length > 1) {
      const pasted = raw.slice(0, 6).split('');
      const next = Array.from({ length: 6 }, (_, i) => pasted[i] || '');
      commitSlots(next);
      const focusIdx = Math.min(5, pasted.length - 1);
      inputsRef.current[focusIdx]?.focus();
      return;
    }
    const next = [...slots];
    next[index] = raw;
    commitSlots(next);
    if (index < 5) {
      inputsRef.current[index + 1]?.focus();
    }
  }

  function handleKeyDown(index, e) {
    if (e.key === 'Backspace') {
      const next = [...slots];
      if (next[index]) {
        next[index] = '';
        commitSlots(next);
      } else if (index > 0) {
        next[index - 1] = '';
        commitSlots(next);
        inputsRef.current[index - 1]?.focus();
      }
      e.preventDefault();
    } else if (e.key === 'ArrowLeft' && index > 0) {
      inputsRef.current[index - 1]?.focus();
    } else if (e.key === 'ArrowRight' && index < 5) {
      inputsRef.current[index + 1]?.focus();
    }
  }

  function handlePaste(e) {
    const pasted = (e.clipboardData?.getData('text') || '').replace(/\D/g, '').slice(0, 6);
    if (!pasted) return;
    e.preventDefault();
    const next = Array.from({ length: 6 }, (_, i) => pasted[i] || '');
    commitSlots(next);
    const focusIdx = Math.min(5, pasted.length - 1);
    inputsRef.current[focusIdx]?.focus();
  }

  return (
    <div className="otp-grid" role="group" aria-label="Six-digit Google Authenticator code">
      {slots.map((d, i) => (
        <input
          key={i}
          ref={(el) => {
            inputsRef.current[i] = el;
          }}
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          maxLength={6}
          autoComplete={i === 0 ? 'one-time-code' : 'off'}
          aria-label={`Digit ${i + 1} of 6`}
          className={`otp-box${d ? ' is-filled' : ''}`}
          value={d}
          disabled={disabled}
          onChange={(e) => handleChange(i, e)}
          onKeyDown={(e) => handleKeyDown(i, e)}
          onPaste={handlePaste}
          onFocus={(e) => e.target.select()}
        />
      ))}
    </div>
  );
}

export function AdminMfaVerify({ challenge, onSuccess, onBack }) {
  const [mode, setMode] = useState('totp'); // 'totp' | 'recovery'
  const [code, setCode] = useState('');
  const [recoveryPassword, setRecoveryPassword] = useState('');
  const [recoveryCode, setRecoveryCode] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submitTotp(e) {
    e.preventDefault();
    if (code.length !== 6) {
      setError('Enter all 6 digits from your Google Authenticator app.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const user = await adminApi('admin/mfa/verify', {
        method: 'POST',
        body: { challenge_token: challenge.challenge_token, code },
      });
      onSuccess(user);
    } catch (err) {
      setError(err?.message || 'Verification failed.');
      setCode('');
    } finally {
      setBusy(false);
    }
  }

  async function submitRecovery(e) {
    e.preventDefault();
    if (!recoveryPassword || !recoveryCode.trim()) {
      setError('Enter your administrator password and a recovery code.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const user = await adminApi('admin/mfa/recovery', {
        method: 'POST',
        body: {
          challenge_token: challenge.challenge_token,
          password: recoveryPassword,
          recovery_code: recoveryCode.trim(),
        },
      });
      onSuccess(user);
    } catch (err) {
      setError(err?.message || 'Recovery verification failed.');
    } finally {
      setBusy(false);
    }
  }

  async function handlePasskeySignIn() {
    setBusy(true);
    setError('');
    try {
      const user = await loginPasskeyFlow(challenge.email);
      onSuccess(user);
    } catch (err) {
      setError(err?.message || 'Passkey verification failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="sheet auth-card mfa-card">
      <div className="mfa-badge-icon" aria-hidden="true">
        <ShieldCheck size={28} strokeWidth={1.75} />
      </div>

      {mode === 'totp' ? (
        <form onSubmit={submitTotp}>
          <h2>Verify your identity</h2>
          <p className="sub">Enter the six-digit code from your Google Authenticator app.</p>

          <OtpCodeInput value={code} onChange={setCode} disabled={busy} />

          {error && (
            <p role="alert" className="warn" style={{ textAlign: 'center', marginTop: 12 }}>
              {error}
            </p>
          )}

          <button className="btn primary auth-submit" disabled={busy || code.length !== 6}>
            {busy ? 'Verifying…' : 'Verify and Continue'}
          </button>

          {challenge.has_passkey && isWebAuthnSupported() && (
            <button
              type="button"
              className="btn auth-submit"
              style={{ marginTop: 10 }}
              disabled={busy}
              onClick={handlePasskeySignIn}
            >
              <Fingerprint size={17} strokeWidth={1.75} />
              <span>Sign in using Passkey</span>
            </button>
          )}

          <div className="mfa-links">
            <button
              type="button"
              className="crumb"
              disabled={busy}
              onClick={() => {
                setMode('recovery');
                setError('');
              }}
            >
              Use a recovery code
            </button>
            <button type="button" className="crumb" disabled={busy} onClick={onBack}>
              Back to login
            </button>
          </div>
        </form>
      ) : (
        <form onSubmit={submitRecovery}>
          <h2>Emergency recovery</h2>
          <p className="sub">
            Verify your administrator password and enter one of your single-use recovery codes.
          </p>

          <label>
            Administrator Password
            <div className="pw-wrap">
              <input
                className="field"
                type={showPw ? 'text' : 'password'}
                value={recoveryPassword}
                onChange={(e) => setRecoveryPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="pw-eye"
                aria-label={showPw ? 'Hide password' : 'Show password'}
                onClick={() => setShowPw((s) => !s)}
              >
                {showPw ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </label>

          <label>
            Recovery Code
            <input
              className="field num"
              type="text"
              placeholder="XXXX-XXXX-XXXX"
              value={recoveryCode}
              onChange={(e) => setRecoveryCode(e.target.value.toUpperCase())}
              required
            />
          </label>

          {error && (
            <p role="alert" className="warn" style={{ marginTop: 10 }}>
              {error}
            </p>
          )}

          <button className="btn primary auth-submit" disabled={busy}>
            {busy ? 'Verifying…' : 'Verify Recovery Code'}
          </button>

          <div className="mfa-links">
            <button
              type="button"
              className="crumb"
              disabled={busy}
              onClick={() => {
                setMode('totp');
                setError('');
              }}
            >
              Use Google Authenticator
            </button>
            <button type="button" className="crumb" disabled={busy} onClick={onBack}>
              Back to login
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

export function RecoveryCodesPanel({ codes, onCopy, onDownload, copied }) {
  return (
    <div className="recovery-box">
      <div className="recovery-grid">
        {codes.map((c) => (
          <code key={c} className="recovery-code-pill num">
            {c}
          </code>
        ))}
      </div>
      <div className="row" style={{ marginTop: 14, gap: 10, flexWrap: 'wrap' }}>
        <button type="button" className="btn" onClick={onCopy}>
          {copied ? <Check size={15} /> : <Copy size={15} />}
          <span>{copied ? 'Copied' : 'Copy all codes'}</span>
        </button>
        <button type="button" className="btn primary" onClick={onDownload}>
          <Download size={15} />
          <span>Download (.txt)</span>
        </button>
      </div>
    </div>
  );
}

export function downloadRecoveryCodesTxt(codes, accountEmail = '') {
  const content = [
    'LeetApptitude Administrator Emergency Recovery Codes',
    `Account: ${accountEmail || 'Administrator'}`,
    `Generated (IST): ${new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })}`,
    '',
    'Store these single-use recovery codes in a secure offline location.',
    'Each code can only be used once.',
    '',
    ...codes,
    '',
  ].join('\n');
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'leetapptitude-admin-recovery-codes.txt';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function AdminMfaEnroll({ email, initialPassword = '', onSuccess, onBack }) {
  const [step, setStep] = useState('authorize'); // 'authorize' | 'scan' | 'recovery'
  const [enrollEmail, setEnrollEmail] = useState(email || '');
  const [password, setPassword] = useState(initialPassword);
  const [enrollToken, setEnrollToken] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [showManual, setShowManual] = useState(false);
  const [qrData, setQrData] = useState(null);
  const [code, setCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState([]);
  const [pendingUser, setPendingUser] = useState(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function startEnroll(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await adminApi('admin/mfa/enroll/start', {
        method: 'POST',
        body: {
          email: enrollEmail.trim().toLowerCase(),
          password,
          enrollment_token: enrollToken.trim(),
        },
      });
      setQrData(res);
      setStep('scan');
    } catch (err) {
      setError(err?.message || 'Could not start authenticator enrollment.');
    } finally {
      setBusy(false);
    }
  }

  async function verifyEnroll(e) {
    e.preventDefault();
    if (busy) return;
    if (code.length !== 6) {
      setError('Enter the 6-digit code from Google Authenticator.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const res = await adminApi('admin/mfa/enroll/verify', {
        method: 'POST',
        body: { enroll_challenge: qrData.enroll_challenge, code },
      });
      setPendingUser(res.user);
      setRecoveryCodes(res.recovery_codes || []);
      setStep('recovery');
    } catch (err) {
      setError(err?.message || 'Verification failed.');
      setCode('');
    } finally {
      setBusy(false);
    }
  }

  function handleCopy() {
    navigator.clipboard?.writeText(recoveryCodes.join('\n')).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  return (
    <div className="sheet auth-card mfa-card" style={{ maxWidth: 480 }}>
      <div className="mfa-badge-icon" aria-hidden="true">
        <KeyRound size={26} strokeWidth={1.75} />
      </div>

      {step === 'authorize' && (
        <form onSubmit={startEnroll}>
          <h2>Administrator 2FA Setup</h2>
          <p className="sub">
            Google Authenticator two-factor authentication is mandatory for{' '}
            <strong>{enrollEmail || 'the administrator account'}</strong>. Enter your password and
            the single-use enrollment authorization code generated on the server.
          </p>

          {!email && (
            <label>
              Administrator Email
              <input
                className="field"
                type="email"
                value={enrollEmail}
                onChange={(e) => setEnrollEmail(e.target.value)}
                autoComplete="username"
                required
              />
            </label>
          )}

          <label>
            Administrator Password
            <div className="pw-wrap">
              <input
                className="field"
                type={showPw ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="pw-eye"
                aria-label={showPw ? 'Hide password' : 'Show password'}
                onClick={() => setShowPw((s) => !s)}
              >
                {showPw ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </label>

          <label>
            Local Enrollment Authorization Code
            <input
              className="field num"
              type="text"
              placeholder="Run: python setup_admin.py --enroll-token"
              value={enrollToken}
              onChange={(e) => setEnrollToken(e.target.value)}
              required
            />
          </label>

          {error && (
            <p role="alert" className="warn" style={{ marginTop: 10 }}>
              {error}
            </p>
          )}

          <button className="btn primary auth-submit" disabled={busy}>
            {busy ? 'Authorizing…' : 'Generate Authenticator QR Code'}
          </button>

          <div className="mfa-links">
            <button type="button" className="crumb" disabled={busy} onClick={onBack}>
              Back to login
            </button>
          </div>
        </form>
      )}

      {step === 'scan' && qrData && (
        <form onSubmit={verifyEnroll}>
          <h2>Scan QR Code</h2>
          <p className="sub">
            Open <strong>Google Authenticator</strong> and scan this QR code for{' '}
            <strong>{qrData.issuer}</strong> ({qrData.account}).
          </p>

          <div className="qr-frame">
            <img src={qrData.qr_data_url} alt="Google Authenticator QR Code for LeetApptitude" />
          </div>

          <div style={{ textAlign: 'center', marginBottom: 14 }}>
            <button
              type="button"
              className="crumb"
              onClick={() => setShowManual((s) => !s)}
            >
              {showManual ? 'Hide setup key' : 'Can’t scan? Show setup key'}
            </button>
            {showManual && (
              <div className="manual-key num" style={{ marginTop: 8 }}>
                {qrData.manual_key}
              </div>
            )}
          </div>

          <p className="sub" style={{ marginBottom: 8 }}>
            Enter the 6-digit code shown in Google Authenticator to activate 2FA:
          </p>
          <OtpCodeInput value={code} onChange={setCode} disabled={busy} />

          {error && (
            <p role="alert" className="warn" style={{ textAlign: 'center', marginTop: 10 }}>
              {error}
            </p>
          )}

          <button className="btn primary auth-submit" disabled={busy || code.length !== 6}>
            {busy ? 'Activating 2FA…' : 'Verify & Activate 2FA'}
          </button>
        </form>
      )}

      {step === 'recovery' && (
        <div>
          <h2>Save Emergency Recovery Codes</h2>
          <p className="sub">
            Two-factor authentication is now active. Save these 10 single-use recovery codes now —
            they will <strong>not</strong> be shown again.
          </p>

          <RecoveryCodesPanel
            codes={recoveryCodes}
            copied={copied}
            onCopy={handleCopy}
            onDownload={() => downloadRecoveryCodesTxt(recoveryCodes)}
          />

          <button
            type="button"
            className="btn primary auth-submit"
            style={{ marginTop: 18 }}
            onClick={() => onSuccess(pendingUser)}
          >
            I have saved my recovery codes — Continue
          </button>
        </div>
      )}
    </div>
  );
}
