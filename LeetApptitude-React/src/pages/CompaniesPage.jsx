import React, { useEffect, useState } from 'react';
import { ArrowLeft, Briefcase, ExternalLink, FileCheck, Play, Timer } from 'lucide-react';
import { SkeletonBlock, apiJson } from '../components/SharedUI';
import { sanitizeSvg } from '../utils/sanitize';

export default function CompaniesPage({ onNotify }) {
  const [companies, setCompanies] = useState([]);
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [assessment, setAssessment] = useState(null);
  const [answers, setAnswers] = useState({});
  const [startedAt, setStartedAt] = useState(0);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);

  const [error,setError]=useState('');
  function loadCompanies(){
    setLoading(true); setError('');
    apiJson('companies')
      .then((res) => setCompanies(res.items || []))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }
  useEffect(loadCompanies, []);

  async function openCompany(slug) {
    setSelected(slug);
    setResult(null);
    setAssessment(null);
    try {
      const res = await apiJson(`companies/${encodeURIComponent(slug)}`);
      setDetail(res);
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function startAssessment(count = 15) {
    try {
      const res = await apiJson(`companies/${encodeURIComponent(selected)}/assessment/start`, {
        method: 'POST',
        body: { question_count: count },
      });
      setAssessment(res);
      setAnswers({});
      setResult(null);
      setStartedAt(Date.now());
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function submitAssessment() {
    if (!assessment) return;
    try {
      const res = await apiJson(`companies/${encodeURIComponent(selected)}/assessment/submit`, {
        method: 'POST',
        body: {
          assessment_id: assessment.assessment_id,
          answers,
          time_spent_ms: Math.max(0, Date.now() - startedAt),
        },
      });
      setResult(res);
      setAssessment(null);
      openCompany(selected);
    } catch (err) {
      onNotify?.(err.message, 'err');
    }
  }

  async function claimCert() {
    try {
      await apiJson('certificates/claim', {
        method: 'POST',
        body: { cert_type: 'company_milestone', reference_key: selected },
      });
      onNotify?.('Company preparation certificate issued! Check My Profile.', 'good');
    } catch (err) {
      onNotify?.(err.message, 'warn');
    }
  }

  if (loading) return <SkeletonBlock rows={4} />;

  if (assessment) {
    return (
      <div>
        <div className="row spread" style={{ marginBottom: 14 }}>
          <div>
            <span className="u-pill primary">{assessment.label}</span>
            <h1 style={{ margin: '6px 0 0' }}>{detail?.name} Preparation Test</h1>
          </div>
          <button type="button" className="btn primary" onClick={submitAssessment}>
            Submit Assessment ({Object.keys(answers).length}/{assessment.total})
          </button>
        </div>

        {(assessment.questions || []).map((q, idx) => (
          <section className="sheet" key={q.id}>
            <div className="row spread">
              <strong>Q{idx + 1} · {q.topic_name}</strong>
              <span className="u-pill">{q.difficulty}</span>
            </div>
            {q.chart_svg && <div className="chart" dangerouslySetInnerHTML={{ __html: sanitizeSvg(q.chart_svg) }} />}
            <p className="q">{q.text}</p>
            <div className="answers">
              {Object.entries(q.options || {}).sort().map(([k, v]) => (
                <button
                  key={k}
                  type="button"
                  className="opt"
                  aria-pressed={answers[q.id] === k}
                  onClick={() => setAnswers((a) => ({ ...a, [q.id]: k }))}
                >
                  <b>{k}</b> <span>{v}</span>
                </button>
              ))}
            </div>
          </section>
        ))}
      </div>
    );
  }

  if (selected && detail) {
    return (
      <div>
        <button type="button" className="back" onClick={() => { setSelected(null); setDetail(null); setResult(null); }}>
          <ArrowLeft size={16} /> All Companies
        </button>

        <section className="sheet">
          <div className="row spread" style={{ flexWrap: 'wrap', gap: 10 }}>
            <div>
              <span className="u-pill primary">{detail.assessment_label}</span>
              <h1 style={{ margin: '8px 0 4px' }}>{detail.name}</h1>
              <p className="sub" style={{ margin: 0 }}>{detail.tagline}</p>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn primary" onClick={() => startAssessment(15)}>
                <Play size={15} /> Start 15-Q Assessment
              </button>
              <button type="button" className="btn" onClick={claimCert}>
                <FileCheck size={15} /> Claim Certificate
              </button>
            </div>
          </div>

          <p style={{ marginTop: 14 }}>{detail.overview}</p>
          <p className="sub" style={{ fontSize: 12 }}>
            Reference: {detail.source_note}{' '}
            {detail.source_url && (
              <a href={detail.source_url} target="_blank" rel="noopener">
                Official Portal <ExternalLink size={12} />
              </a>
            )}{' '}
            · Last updated: {detail.last_updated}
          </p>
        </section>

        {result && (
          <section className="sheet" style={{ borderColor: 'var(--u-primary)' }}>
            <h2 style={{ marginTop: 0 }}>Assessment Result: {result.score} / {result.total} ({result.accuracy}%)</h2>
            {(result.review || []).map((r, i) => (
              <div key={r.id} style={{ padding: '10px 0', borderBottom: '1px solid var(--u-border)' }}>
                <div className="row spread">
                  <strong>Q{i + 1} · {r.topic_name}</strong>
                  <span className={`u-pill ${r.is_correct ? 'good' : 'err'}`}>
                    {r.is_correct ? 'Correct' : `Selected ${r.selected_answer || '—'} · Answer ${r.correct_answer}`}
                  </span>
                </div>
                <p style={{ margin: '6px 0' }}>{r.text}</p>
                {(r.solution || []).filter(Boolean).map((line, k) => (
                  <p key={k} className="sub" style={{ margin: '2px 0' }}>{line}</p>
                ))}
              </div>
            ))}
          </section>
        )}

        <section className="sheet">
          <h2 style={{ marginTop: 0 }}>Recommended Topic Roadmap</h2>
          <div className="u-grid-3">
            {(detail.roadmap || []).map((t) => (
              <div key={t.topic_id} className="u-stat-card">
                <div style={{ fontWeight: 700 }}>{t.name}</div>
                <div className="sub num" style={{ margin: '6px 0 10px' }}>
                  {t.attempted > 0 ? `${t.unique_solved} solved · ${t.accuracy}% accuracy` : 'Not practiced yet'}
                </div>
                <button type="button" className="btn" data-action={`go:learn/${t.topic_id}/0`}>
                  Practice Topic
                </button>
              </div>
            ))}
          </div>
        </section>
      </div>
    );
  }

  return (
    <div>
      <h1 style={{ margin: '0 0 6px', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Briefcase size={24} /> Company-Wise Placement Preparation
      </h1>
      <p className="sub" style={{ marginTop: 0 }}>
        Structured aptitude preparation tracks and company-style preparation assessments built from the verified question bank.
      </p>

      <div className="u-grid-3">
        {!companies.length && <section className="sheet">{error || 'No active tracks available.'} <button className="btn" onClick={loadCompanies}>Retry</button></section>}
        {companies.map((c) => (
          <div key={c.slug} className="u-stat-card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: 10 }}>
            <div>
              <div className="row spread">
                <h3 style={{ margin: 0 }}>{c.name}</h3>
                {c.progress?.best_accuracy != null && (
                  <span className="u-pill good num">{c.progress.best_accuracy}% best</span>
                )}
              </div>
              <p className="sub" style={{ margin: '6px 0', fontSize: 13 }}>{c.tagline}</p>
              <div className="sub" style={{ fontSize: 12 }}>
                {c.topics?.length || 0} core topics · Updated {c.last_updated}
              </div>
            </div>
            <button type="button" className="btn primary" onClick={() => openCompany(c.slug)}>
              <Timer size={15} /> Open Track
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
