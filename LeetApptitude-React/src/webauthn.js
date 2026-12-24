export function getCookie(name) {
  const prefix = name + '=';
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return '';
}

export async function adminApi(path, options = {}) {
  const method = (options.method || (options.body ? 'POST' : 'GET')).toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (options.body !== undefined && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (method !== 'GET' && method !== 'HEAD') {
    const csrf = getCookie('leet_csrf');
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  const response = await fetch('/api/' + path, {
    method,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = null;
  }
  if (!response.ok) {
    const msg =
      typeof data?.detail === 'string'
        ? data.detail
        : text && text.length < 200
          ? text
          : `Request failed (HTTP ${response.status}).`;
    const err = new Error(msg);
    err.status = response.status;
    throw err;
  }
  return data ?? {};
}

export function isWebAuthnSupported() {
  return (
    typeof window !== 'undefined' &&
    typeof window.PublicKeyCredential !== 'undefined' &&
    typeof navigator !== 'undefined' &&
    typeof navigator.credentials !== 'undefined'
  );
}

function b64urlToBuf(b64url) {
  const pad = '='.repeat((4 - (b64url.length % 4)) % 4);
  const b64 = (b64url + pad).replace(/-/g, '+').replace(/_/g, '/');
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

function bufToB64url(buf) {
  const bytes = new Uint8Array(buf);
  let bin = '';
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export async function registerPasskeyFlow(passkeyName) {
  if (!isWebAuthnSupported()) {
    throw new Error('Passkeys are not supported in this browser or device.');
  }
  const { challenge_token, options } = await adminApi('admin/passkeys/register/options', {
    method: 'POST',
    body: {},
  });
  const publicKey = {
    ...options,
    challenge: b64urlToBuf(options.challenge),
    user: {
      ...options.user,
      id: b64urlToBuf(options.user.id),
    },
    excludeCredentials: (options.excludeCredentials || []).map((c) => ({
      ...c,
      id: b64urlToBuf(c.id),
    })),
  };
  const cred = await navigator.credentials.create({ publicKey });
  if (!cred) throw new Error('Passkey creation was cancelled.');

  const payload = {
    id: cred.id,
    rawId: bufToB64url(cred.rawId),
    type: cred.type,
    response: {
      attestationObject: bufToB64url(cred.response.attestationObject),
      clientDataJSON: bufToB64url(cred.response.clientDataJSON),
      transports: typeof cred.response.getTransports === 'function' ? cred.response.getTransports() : [],
    },
    clientExtensionResults: typeof cred.getClientExtensionResults === 'function' ? cred.getClientExtensionResults() : {},
  };

  return adminApi('admin/passkeys/register/verify', {
    method: 'POST',
    body: {
      challenge_token,
      name: passkeyName || 'Security Key',
      credential: payload,
    },
  });
}

export async function loginPasskeyFlow(email) {
  if (!isWebAuthnSupported()) {
    throw new Error('Passkeys are not supported in this browser or device.');
  }
  const { challenge_token, options } = await adminApi('admin/passkeys/login/options', {
    method: 'POST',
    body: { email },
  });
  const publicKey = {
    ...options,
    challenge: b64urlToBuf(options.challenge),
    allowCredentials: (options.allowCredentials || []).map((c) => ({
      ...c,
      id: b64urlToBuf(c.id),
    })),
  };
  const cred = await navigator.credentials.get({ publicKey });
  if (!cred) throw new Error('Passkey sign-in was cancelled.');

  const payload = {
    id: cred.id,
    rawId: bufToB64url(cred.rawId),
    type: cred.type,
    response: {
      authenticatorData: bufToB64url(cred.response.authenticatorData),
      clientDataJSON: bufToB64url(cred.response.clientDataJSON),
      signature: bufToB64url(cred.response.signature),
      userHandle: cred.response.userHandle ? bufToB64url(cred.response.userHandle) : null,
    },
    clientExtensionResults: typeof cred.getClientExtensionResults === 'function' ? cred.getClientExtensionResults() : {},
  };

  return adminApi('admin/passkeys/login/verify', {
    method: 'POST',
    body: {
      challenge_token,
      credential: payload,
    },
  });
}
