import React, { useEffect, useState } from 'react';
import { Award } from 'lucide-react';
import { SkeletonBlock, apiJson } from './SharedUI';

const PALETTE = {
  emerald: ['#10B981', '#065F46'],
  teal: ['#14B8A6', '#115E59'],
  indigo: ['#6366F1', '#3730A3'],
  amber: ['#F59E0B', '#92400E'],
  orange: ['#F97316', '#9A3412'],
  crimson: ['#EF4444', '#991B1B'],
  gold: ['#FBBF24', '#B45309'],
  violet: ['#8B5CF6', '#5B21B6'],
  royal: ['#3B82F6', '#1E40AF'],
  cyan: ['#06B6D4', '#155E75'],
  rose: ['#F43F5E', '#9F1239'],
  sky: ['#0EA5E9', '#075985'],
  purple: ['#A855F7', '#6B21A8'],
};

function Badge3DSvg({ color = 'teal', unlocked = false }) {
  const [c1, c2] = PALETTE[color] || PALETTE.teal;
  return (
    <svg width="52" height="52" viewBox="0 0 64 64" aria-hidden="true" style={{ opacity: unlocked ? 1 : 0.35, filter: unlocked ? 'drop-shadow(0 6px 10px rgba(0,0,0,0.18))' : 'grayscale(1)' }}>
      <defs>
        <linearGradient id={`bg-${color}`} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor={c1} />
          <stop offset="100%" stopColor={c2} />
        </linearGradient>
      </defs>
      <polygon points="32,4 56,18 56,46 32,60 8,46 8,18" fill={`url(#bg-${color})`} stroke="rgba(255,255,255,0.5)" strokeWidth="2" />
      <polygon points="32,10 50,21 50,43 32,54 14,43 14,21" fill="none" stroke="rgba(255,255,255,0.28)" strokeWidth="1.5" />
      <path d="M32 19 L36 27 L45 28 L38.5 34 L40 43 L32 38.5 L24 43 L25.5 34 L19 28 L28 27 Z" fill="#FFFFFF" opacity="0.95" />
    </svg>
  );
}

export function AchievementGallery() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  useEffect(() => {
    let live = true;
    apiJson('achievements')
      .then((res) => { if (live) setItems(res.items || []); })
      .catch((e) => { if (live) setErr(e.message || 'Could not load achievements.'); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, []);

  if (loading) return <SkeletonBlock rows={3} />;
  if (err) return <section className="sheet"><p className="warn">{err}</p></section>;

  const unlockedCount = items.filter((i) => i.unlocked).length;

  return (
    <section className="sheet">
      <div className="row spread" style={{ marginBottom: 12 }}>
        <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Award size={18} /> Achievement Badges
        </h2>
        <span className="u-pill primary">{unlockedCount} / {items.length} unlocked</span>
      </div>

      <div className="u-grid-3">
        {items.map((b) => {
          const pct = Math.min(100, Math.round(((b.progress || 0) / Math.max(1, b.threshold || 1)) * 100));
          return (
            <div key={b.code} className="u-stat-card" style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
              <Badge3DSvg color={b.color} unlocked={b.unlocked} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 700, fontSize: 15 }}>{b.title}</div>
                <p className="sub" style={{ margin: '3px 0 8px', fontSize: 12 }}>{b.description}</p>
                {b.unlocked ? (
                  <span className="u-pill good">
                    Unlocked {b.earned_at ? new Date(b.earned_at * 1000).toLocaleDateString() : ''}
                  </span>
                ) : (
                  <div>
                    <progress className="thin-bar" max={b.threshold} value={b.progress} />
                    <div className="sub num" style={{ fontSize: 11, marginTop: 3 }}>
                      {b.progress} / {b.threshold} ({pct}%)
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
