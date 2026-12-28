import React, { useEffect, useState } from 'react';
import { Award, Medal, Search, Trophy } from 'lucide-react';
import { topics } from '../topicsMeta';
import { SkeletonBlock, apiJson } from '../components/SharedUI';

const MODES = [
  ['all_time', 'All-Time'],
  ['daily', 'Daily'],
  ['weekly', 'Weekly'],
  ['monthly', 'Monthly'],
  ['battle', 'Live Battle'],
  ['weekly_challenge', 'Weekly Challenge'],
  ['topic', 'Topic-Wise'],
];

export default function LeaderboardPage() {
  const [mode, setMode] = useState('all_time');
  const [topicId, setTopicId] = useState('0');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      setLoading(true);
      setErr('');
      const qs = new URLSearchParams({
        mode,
        page: String(page),
        page_size: '20',
        ...(mode === 'topic' ? { topic_id: topicId } : {}),
        ...(search.trim() ? { q: search.trim() } : {}),
      });
      apiJson(`leaderboard?${qs.toString()}`)
        .then((res) => { if (live) setData(res); })
        .catch((e) => { if (live) setErr(e.message || 'Could not load leaderboard.'); })
        .finally(() => { if (live) setLoading(false); });
    }, 180);
    return () => { live = false; clearTimeout(t); };
  }, [mode, topicId, search, page]);

  const podium = data?.podium || [];

  return (
    <div>
      <h1 style={{ margin: '0 0 6px', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Trophy size={24} /> Global Leaderboard
      </h1>
      <p className="sub" style={{ marginTop: 0 }}>
        {data?.scoring_rules || 'Rankings calculated in Asia/Kolkata timezone with anti-farming protection.'}
      </p>

      <section className="sheet">
        <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
          {MODES.map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              className={`btn ${mode === k ? 'primary' : ''}`}
              onClick={() => { setMode(k); setPage(1); }}
            >
              {lbl}
            </button>
          ))}
        </div>

        <div className="row" style={{ flexWrap: 'wrap', gap: 10, marginTop: 12 }}>
          {mode === 'topic' && (
            <select className="field" style={{ width: 'auto' }} value={topicId} onChange={(e) => { setTopicId(e.target.value); setPage(1); }}>
              {topics.map(([name], idx) => <option key={idx} value={String(idx)}>{name}</option>)}
            </select>
          )}
          <div className="row" style={{ flex: 1, minWidth: 200 }}>
            <Search size={16} />
            <input
              className="field"
              placeholder="Search student display name..."
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            />
          </div>
        </div>
      </section>

      {podium.length > 0 && (
        <div className="u-podium" aria-label="Top 3 Podium">
          {podium.map((p, idx) => {
            const medalColor = idx === 0 ? '#F59E0B' : idx === 1 ? '#94A3B8' : '#B45309';
            return (
              <div key={p.uid} className={`u-podium-slot rank-${idx + 1}`}>
                <Medal size={28} color={medalColor} />
                <div style={{ fontWeight: 700, fontSize: 16, marginTop: 6 }}>{p.display_name}</div>
                <div className="u-pill primary num" style={{ marginTop: 6 }}>{p.ranking_score} pts</div>
                <div className="sub num" style={{ fontSize: 12, marginTop: 6 }}>
                  {p.unique_solved} solved · {p.accuracy}% acc · 🔥{p.streak}d
                </div>
              </div>
            );
          })}
        </div>
      )}

      {data?.my_entry && (
        <section className="sheet" style={{ borderColor: 'var(--u-primary)' }}>
          <div className="row spread">
            <span><strong>Your Rank: #{data.my_entry.rank}</strong> ({data.my_entry.display_name})</span>
            <span className="u-pill primary num">{data.my_entry.ranking_score} pts · {data.my_entry.accuracy}% accuracy</span>
          </div>
        </section>
      )}

      {loading && !data ? (
        <SkeletonBlock rows={5} />
      ) : err ? (
        <section className="sheet"><p className="warn">{err}</p></section>
      ) : (
        <section className="sheet">
          <div className="u-table-wrap">
            <table className="u-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Student</th>
                  <th>Score</th>
                  <th>Unique Solved</th>
                  <th>Accuracy</th>
                  <th>Battles</th>
                  <th>Streak</th>
                  <th>Badges</th>
                </tr>
              </thead>
              <tbody>
                {(data?.items || []).map((row) => (
                  <tr key={row.uid} className={row.is_me ? 'me' : ''}>
                    <td className="num">#{row.rank}</td>
                    <td>{row.display_name} {row.is_me ? '(You)' : ''}</td>
                    <td className="num"><strong>{row.ranking_score}</strong></td>
                    <td className="num">{row.unique_solved}</td>
                    <td className="num">{row.accuracy}%</td>
                    <td className="num">{row.battle_wins}W</td>
                    <td className="num">🔥 {row.streak}d</td>
                    <td>
                      <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                        {(row.badges || []).slice(0, 2).map((b) => (
                          <span key={b} className="u-pill" style={{ fontSize: 11 }}><Award size={11} /> {b}</span>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data && data.total > data.page_size && (
            <div className="row spread" style={{ marginTop: 14 }}>
              <button type="button" className="btn" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
              <span className="sub num">Page {page} of {Math.ceil(data.total / data.page_size)}</span>
              <button type="button" className="btn" disabled={page * data.page_size >= data.total} onClick={() => setPage((p) => p + 1)}>Next</button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
