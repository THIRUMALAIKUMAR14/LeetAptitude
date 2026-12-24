import React, { useEffect, useState } from 'react';
import { CheckCircle2, ShieldAlert } from 'lucide-react';
import { SkeletonBlock, apiJson } from '../components/SharedUI';

export default function VerifyCertificatePage({ certId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  useEffect(() => {
    setLoading(true);
    setErr('');
    apiJson(`verify-certificate/${encodeURIComponent(certId)}`)
      .then(setData)
      .catch((e) => setErr(e.message || 'Certificate not found.'))
      .finally(() => setLoading(false));
  }, [certId]);

  if (loading) return <SkeletonBlock rows={3} />;

  return (
    <section className="sheet" style={{ maxWidth: 640, margin: '24px auto' }}>
      {err ? (
        <div style={{ textAlign: 'center' }}>
          <ShieldAlert size={40} color="var(--u-error)" />
          <h2>Certificate Verification Failed</h2>
          <p className="warn">{err}</p>
        </div>
      ) : data ? (
        <div>
          <div className="row" style={{ gap: 10 }}>
            {data.valid ? <CheckCircle2 size={28} color="var(--u-success)" /> : <ShieldAlert size={28} color="var(--u-error)" />}
            <div>
              <h2 style={{ margin: 0 }}>{data.valid ? 'Verified LeetApptitude Certificate' : 'Certificate Revoked'}</h2>
              <span className="sub num">ID: {data.certificate_id}</span>
            </div>
          </div>
          <div style={{ marginTop: 16 }}>
            <p><strong>Recipient:</strong> {data.holder_name}</p>
            <p><strong>Achievement:</strong> {data.title}</p>
            {data.details && <p><strong>Details:</strong> {data.details}</p>}
            <p><strong>Issued:</strong> {new Date(data.issued_at * 1000).toLocaleDateString()}</p>
            {data.revoked && <p className="warn"><strong>Revocation Reason:</strong> {data.revoked_reason}</p>}
            <p className="sub" style={{ fontSize: 12, marginTop: 16 }}>{data.issuer_note}</p>
          </div>
        </div>
      ) : null}
    </section>
  );
}
