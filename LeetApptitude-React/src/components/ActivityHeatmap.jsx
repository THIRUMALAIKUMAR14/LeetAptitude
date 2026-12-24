import React, { useEffect, useState } from 'react';
import { Calendar, Flame } from 'lucide-react';
import { SkeletonBlock, apiJson } from './SharedUI';

export function ActivityHeatmap() {
  const [year, setYear] = useState('');
  const [data, setData] = useState(null);
  const [hoverDay, setHoverDay] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  useEffect(() => {
    let live = true;
    setLoading(true);
    setErr('');
    const q = year ? `heatmap?year=${encodeURIComponent(year)}` : 'heatmap';
    apiJson(q)
      .then((res) => { if (live) setData(res); })
      .catch((e) => { if (live) setErr(e.message || 'Could not load activity heatmap.'); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [year]);

  if (loading && !data) return <SkeletonBlock rows={4} />;
  if (err) return <section className="sheet"><p className="warn">{err}</p></section>;
  if (!data) return null;

  const s = data.summary || {};

  return (
    <section className="sheet">
      <div className="row spread" style={{ marginBottom: 12 }}>
        <div>
          <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Calendar size={18} /> Learning Activity Heatmap
          </h2>
          <p className="sub" style={{ margin: '4px 0 0' }}>
            {data.start_date} to {data.end_date} (Asia/Kolkata)
          </p>
        </div>
        <select
          className="field"
          style={{ width: 'auto' }}
          aria-label="Select heatmap year"
          value={year}
          onChange={(e) => setYear(e.target.value)}
        >
          <option value="">Last 365 days</option>
          {(data.available_years || []).map((y) => (
            <option key={y} value={String(y)}>{y}</option>
          ))}
        </select>
      </div>

      <div className="u-grid-4" style={{ marginBottom: 14 }}>
        <div className="u-stat-card">
          <div className="u-stat-label">Active Days</div>
          <div className="u-stat-val num">{s.total_active_days ?? 0}</div>
        </div>
        <div className="u-stat-card">
          <div className="u-stat-label">Current Streak</div>
          <div className="u-stat-val num" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Flame size={20} color="#F59E0B" /> {s.current_streak ?? 0}d
          </div>
        </div>
        <div className="u-stat-card">
          <div className="u-stat-label">Longest Streak</div>
          <div className="u-stat-val num">{s.longest_streak ?? 0}d</div>
        </div>
        <div className="u-stat-card">
          <div className="u-stat-label">Questions Solved</div>
          <div className="u-stat-val num">{s.total_questions_solved ?? 0}</div>
        </div>
      </div>

      <div className="u-heatmap-wrap">
        <div className="u-heatmap-grid" role="grid" aria-label="365-day learning activity">
          {data.days.map((d) => (
            <div
              key={d.date}
              className={`u-hm-cell ${d.level ? `l${d.level}` : ''}`}
              title={`${d.date}: ${d.attempted} attempted, ${d.correct} correct (${d.accuracy}%)`}
              onMouseEnter={() => setHoverDay(d)}
              onFocus={() => setHoverDay(d)}
              tabIndex={0}
            />
          ))}
        </div>
      </div>

      <div className="row spread" style={{ marginTop: 10, fontSize: 12, color: 'var(--u-muted)' }}>
        <div>
          {hoverDay ? (
            <span>
              <strong>{hoverDay.date}</strong> · {hoverDay.attempted} attempted · {hoverDay.correct} correct ({hoverDay.accuracy}%)
              {hoverDay.learning_time_sec > 0 ? ` · ${hoverDay.learning_time_sec}s` : ''}
              {hoverDay.topics?.length ? ` · Topics: ${hoverDay.topics.slice(0, 3).join(', ')}` : ''}
            </span>
          ) : (
            <span>Hover or focus any day cell to inspect details.</span>
          )}
        </div>
        <div className="row" style={{ gap: 4 }}>
          <span>Less</span>
          <span className="u-hm-cell" />
          <span className="u-hm-cell l1" />
          <span className="u-hm-cell l2" />
          <span className="u-hm-cell l3" />
          <span className="u-hm-cell l4" />
          <span>More</span>
        </div>
      </div>

      <div className="row" style={{ marginTop: 12, gap: 10, flexWrap: 'wrap' }}>
        {s.most_productive_day && (
          <span className="u-pill">
            Most productive: {s.most_productive_day.date} ({s.most_productive_day.attempted} Qs)
          </span>
        )}
        {s.most_studied_topic && (
          <span className="u-pill">
            Top topic: {s.most_studied_topic.name} ({s.most_studied_topic.count} Qs)
          </span>
        )}
      </div>
    </section>
  );
}
