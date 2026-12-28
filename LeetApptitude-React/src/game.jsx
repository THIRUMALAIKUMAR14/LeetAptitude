import React from 'react';
import {
  BarChart3,
  BookOpen,
  Calculator,
  Clock,
  Compass,
  Percent,
  PieChart,
  TrendingUp,
} from 'lucide-react';
import { topics } from './topicsMeta';

export const Game = React.createContext(null);
export const qid = (r) => [r.c, r.s, r.n].join('-');

const ICONS = [Calculator, Percent, TrendingUp, Clock, Compass, BarChart3, PieChart, BookOpen];
const TONES = ['var(--pastel-mint)', 'var(--pastel-lavender)', 'var(--pastel-peach)', 'var(--pastel-sky)'];

export function TopicIcon({ c }) {
  const Icon = ICONS[c % ICONS.length];
  const bg = TONES[c % TONES.length];
  return (
    <span className="topic-icon" style={{ background: bg }} aria-hidden="true">
      <Icon size={18} strokeWidth={1.75} />
    </span>
  );
}

export function Planet({ c }) {
  const g = React.useContext(Game);
  const solved = g ? g.counts[c] || 0 : 0;
  const total = g?.totals[c] ?? 0;
  const pct = total ? Math.round((solved / total) * 100) : 0;
  return (
    <>
      <div className="topic-top">
        <TopicIcon c={c} />
        <span className="topic-title">{topics[c][0]}</span>
      </div>
      <div className="topic-meta">
        <span className="num">{g ? `${solved} / ${total} solved` : 'Loading…'}</span>
        <span className="num">{pct}%</span>
      </div>
      <progress className="thin-bar" max={total || 1} value={solved} />
    </>
  );
}
