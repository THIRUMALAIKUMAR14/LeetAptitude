import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  PolarAngleAxis,
  PolarGrid,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BarChart3, Compass, Sparkles } from 'lucide-react';
import { ActivityHeatmap } from '../components/ActivityHeatmap';
import { SkeletonBlock, apiJson } from '../components/SharedUI';

export default function AnalyticsPage({ onNotify }) {
  const [range, setRange] = useState('30d');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [data, setData] = useState(null);
  const [recs, setRecs] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  async function loadAnalytics() {
    setLoading(true);
    setErr('');
    try {
      const params = new URLSearchParams({ range });
      if (range === 'custom' && fromDate && toDate) {
        params.set('from_date', fromDate);
        params.set('to_date', toDate);
      }
      const [aRes, rRes] = await Promise.all([
        apiJson(`analytics?${params.toString()}`),
        apiJson('recommendations').catch(()=>null),
      ]);
      setData(aRes);
      setRecs(rRes);
    } catch (e) {
      setErr(e.message || 'Could not load analytics.');
      if(data) onNotify?.(e.message, 'err');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (range !== 'custom' || (fromDate && toDate)) {
      loadAnalytics();
    }
  }, [range, fromDate, toDate]);

  if (loading && !data) return <SkeletonBlock rows={5} />;
  if (err && !data) return <section className="sheet"><p className="warn">{err}</p><button className="btn" onClick={loadAnalytics}>Retry</button></section>;

  const s = data?.summary || {};
  const charts = data?.charts || {};
  const donutData = [
    { name: 'Correct', value: s.correct_answers || 0, color: '#16A34A' },
    { name: 'Incorrect', value: s.incorrect_answers || 0, color: '#DC2626' },
  ];
  const radarData = (charts.topic_analysis || []).slice(0, 6).map((t) => ({
    topic: t.name.length > 14 ? `${t.name.slice(0, 12)}…` : t.name,
    accuracy: t.accuracy,
  }));

  return (
    <div>
      <div className="row spread" style={{ flexWrap: 'wrap', gap: 12, marginBottom: 16 }}>
        <div>
          <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 10 }}>
            <BarChart3 size={24} /> Performance Analytics
          </h1>
          <p className="sub" style={{ margin: '4px 0 0' }}>
            Real-time metrics computed from your verified attempts, battles, and weekly challenges.
          </p>
        </div>

        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          {[
            ['7d', 'Last 7 days'],
            ['30d', 'Last 30 days'],
            ['90d', 'Last 90 days'],
            ['all', 'All time'],
            ['custom', 'Custom'],
          ].map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              className={`btn ${range === k ? 'primary' : ''}`}
              onClick={() => setRange(k)}
            >
              {lbl}
            </button>
          ))}
          {range === 'custom' && (
            <div className="row" style={{ gap: 6 }}>
              <input type="date" className="field" style={{ width: 'auto' }} value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
              <input type="date" className="field" style={{ width: 'auto' }} value={toDate} onChange={(e) => setToDate(e.target.value)} />
            </div>
          )}
        </div>
      </div>

      {recs && (
        <section className="sheet">
          <h2 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Sparkles size={18} /> Adaptive Learning Recommendation
          </h2>
          <p style={{ margin: '4px 0 10px' }}>{recs.reason}</p>
          <div className="row" style={{ flexWrap: 'wrap', gap: 10 }}>
            <span className="u-pill primary">Next Topic: {recs.recommended_topic?.name}</span>
            <span className="u-pill">Recommended Level: {recs.suitable_difficulty}</span>
            <button
              type="button"
              className="btn primary"
              data-action={`go:learn/${recs.recommended_topic?.id ?? 0}/0`}
            >
              <Compass size={15} /> Practice {recs.recommended_topic?.name}
            </button>
          </div>
        </section>
      )}

      {data?.insights?.length > 0 && (
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Personalized Insights</h3>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {data.insights.map((ins, i) => <li key={i}>{ins}</li>)}
          </ul>
        </section>
      )}

      <div className="u-grid-4" style={{ marginBottom: 16 }}>
        <div className="u-stat-card"><div className="u-stat-label">Overall Accuracy</div><div className="u-stat-val num">{s.overall_accuracy ?? 0}%</div></div>
        <div className="u-stat-card"><div className="u-stat-label">Attempted</div><div className="u-stat-val num">{s.total_attempted ?? 0}</div></div>
        <div className="u-stat-card"><div className="u-stat-label">Unique Solved</div><div className="u-stat-val num">{s.unique_solved ?? 0}</div></div>
        <div className="u-stat-card"><div className="u-stat-label">Correct / Incorrect</div><div className="u-stat-val num">{s.correct_answers ?? 0} / {s.incorrect_answers ?? 0}</div></div>
        <div className="u-stat-card"><div className="u-stat-label">Avg Solving Time</div><div className="u-stat-val num">{s.avg_solving_time_sec ?? 0}s</div></div>
        <div className="u-stat-card"><div className="u-stat-label">Topic Completion</div><div className="u-stat-val num">{s.topic_completion_pct ?? 0}%</div></div>
        <div className="u-stat-card"><div className="u-stat-label">Battle Win Rate</div><div className="u-stat-val num">{s.battle_win_pct ?? 0}%</div></div>
        <div className="u-stat-card"><div className="u-stat-label">Streak (Current / Best)</div><div className="u-stat-val num">{s.current_streak ?? 0}d / {s.longest_streak ?? 0}d</div></div>
      </div>

      <div className="u-grid-2">
        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Accuracy Trend (%)</h3>
          <div style={{ width: '100%', height: 240 }}>
            <ResponsiveContainer>
              <LineChart data={charts.daily_trend || []}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Line type="monotone" dataKey="accuracy" stroke="var(--u-primary)" strokeWidth={2.5} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Correct vs Incorrect</h3>
          <div style={{ width: '100%', height: 240 }}>
            <ResponsiveContainer>
              <PieChart>
                <Pie data={donutData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={85} paddingAngle={3}>
                  {donutData.map((entry, idx) => <Cell key={idx} fill={entry.color} />)}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Daily Activity (Questions)</h3>
          <div style={{ width: '100%', height: 240 }}>
            <ResponsiveContainer>
              <BarChart data={charts.daily_trend || []}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="attempted" fill="var(--u-secondary)" radius={[6, 6, 0, 0]} />
                <Bar dataKey="correct" fill="var(--u-primary)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="sheet">
          <h3 style={{ marginTop: 0 }}>Solving Speed Trend (sec) & Difficulty</h3>
          <div style={{ width: '100%', height: 240 }}>
            <ResponsiveContainer>
              <BarChart data={charts.difficulty_performance || []}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                <XAxis dataKey="difficulty" tick={{ fontSize: 12 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="accuracy" fill="var(--u-accent)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        {radarData.length >= 3 && (
          <section className="sheet">
            <h3 style={{ marginTop: 0 }}>Topic Strength Radar</h3>
            <div style={{ width: '100%', height: 250 }}>
              <ResponsiveContainer>
                <RadarChart data={radarData}>
                  <PolarGrid />
                  <PolarAngleAxis dataKey="topic" tick={{ fontSize: 11 }} />
                  <Radar name="Accuracy %" dataKey="accuracy" stroke="var(--u-primary)" fill="var(--u-primary)" fillOpacity={0.35} />
                  <Tooltip />
                </RadarChart>
              </ResponsiveContainer>
            </div>
          </section>
        )}

        {(charts.weekly_comparison || []).length > 0 && (
          <section className="sheet">
            <h3 style={{ marginTop: 0 }}>Weekly Challenge Performance</h3>
            <div style={{ width: '100%', height: 250 }}>
              <ResponsiveContainer>
                <BarChart data={charts.weekly_comparison}>
                  <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                  <XAxis dataKey="week" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 25]} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="score" fill="var(--u-primary)" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>
        )}
      </div>

      <section className="sheet">
        <h3 style={{ marginTop: 0 }}>Topic Mastery Classification</h3>
        {(charts.topic_analysis || []).length === 0 ? (
          <p className="sub">Attempt questions in Learn or Mock Test to see topic-by-topic accuracy classification.</p>
        ) : (
          <div className="u-table-wrap">
            <table className="u-table">
              <thead>
                <tr>
                  <th>Topic</th>
                  <th>Attempted</th>
                  <th>Unique Solved</th>
                  <th>Accuracy</th>
                  <th>Completion</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {charts.topic_analysis.map((t) => (
                  <tr key={t.topic_id}>
                    <td><strong>{t.name}</strong></td>
                    <td className="num">{t.attempted}</td>
                    <td className="num">{t.unique_solved}</td>
                    <td className="num">{t.accuracy}%</td>
                    <td className="num">{t.completion_pct}%</td>
                    <td>
                      <span className={`u-pill ${t.classification === 'Strong' ? 'good' : t.classification === 'Moderate' ? 'warn' : t.classification === 'Needs improvement' ? 'err' : ''}`}>
                        {t.classification}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ActivityHeatmap />
    </div>
  );
}
